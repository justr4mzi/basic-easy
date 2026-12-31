import CryptoKit
import Foundation

enum Problem: LocalizedError, Equatable {
    case expired, offline, link, cancelled
    case text(String)

    var errorDescription: String? {
        switch self {
        case .expired: t("Ta session Basic-Fit a expiré. Reconnecte-toi.")
        case .offline: t("Basic-Fit ne répond pas. Vérifie ta connexion et réessaie.")
        case .link: t("Lien illisible. Copie-le en entier depuis Basic Easy.")
        case .cancelled: nil
        case .text(let text): t(text)
        }
    }
}

/// Connexion officielle : la page de Basic-Fit s'ouvre dans la fenêtre sécurisée d'iOS, l'application ne voit jamais le mot de passe.
struct Login {
    static let redirect = "com.basicfit.trainingapp:/oauthredirect"
    static let client = "hMN33iw3DpHNg5VQaeNKoRUQKmIIvQV5vxOKba8AnrM"

    let verifier = Link.encode(.random(48))
    let state = Link.encode(.random(24))
    let nonce = Link.encode(.random(24))

    var url: URL {
        var parts = URLComponents(string: "https://login.basic-fit.com/login")!
        let challenge = Link.encode(Data(SHA256.hash(data: Data(verifier.utf8))))
        parts.queryItems = [
            ("client_id", Self.client), ("redirect_uri", Self.redirect), ("response_type", "code"), ("state", state),
            ("nonce", nonce), ("code_challenge", challenge), ("code_challenge_method", "S256"), ("app", "true"),
            ("auto_login", "false")
        ].map { URLQueryItem(name: $0.0, value: $0.1) }
        return parts.url!
    }

    func code(from address: URL) throws -> String {
        let bits = address.absoluteString.split(separator: "?", maxSplits: 1).map(String.init)
        guard bits.count == 2, bits[0] == Self.redirect, address.fragment == nil,
              let items = URLComponents(string: "https://x/?" + bits[1])?.queryItems,
              items.filter({ $0.name == "state" }).map(\.value) == [state],
              let code = items.first(where: { $0.name == "code" })?.value, !code.isEmpty
        else { throw Problem.text("La connexion n’a pas abouti. Réessaie.") }
        return code
    }
}

/// Échanges avec Basic-Fit pour un seul compte. Les jetons changent à chaque usage : ils sont enregistrés aussitôt.
@MainActor
final class Client {
    static let api = "https://bfa.basic-fit.com/api"

    private(set) var tokens: Tokens?
    let device: String
    let secure: String
    let session: URLSession
    var save: (Tokens) -> Void = { _ in }
    private var refreshing: Task<String, Error>?

    init(tokens: Tokens?, device: String, secure: String, session: URLSession) {
        self.tokens = tokens
        self.device = device
        self.secure = secure
        self.session = session
    }

    private func send(_ method: String, _ address: String, body: [String: String]? = nil, bearer: String? = nil) async throws -> (Int, Data) {
        var request = URLRequest(url: URL(string: address)!, timeoutInterval: 20)
        request.httpMethod = method
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue(device, forHTTPHeaderField: "Device-Id")
        request.setValue(secure, forHTTPHeaderField: "Secure-Device-Id")
        if let bearer {
            request.setValue("Bearer " + bearer, forHTTPHeaderField: "Authorization")
            for (name, value) in ["User-Agent": "Basic Fit App/1.93.0 (android)", "bfa-version": "1.93.0", "app-os": "android",
                                  "os-version": "13", "locale": "nl-NL", "Accept": "application/json"] {
                request.setValue(value, forHTTPHeaderField: name)
            }
        }
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (data, answer) = try await session.data(for: request)
            return ((answer as? HTTPURLResponse)?.statusCode ?? 0, data)
        } catch {
            throw Problem.offline
        }
    }

    func exchange(code: String, verifier: String) async throws {
        try await grant(["grant_type": "authorization_code", "code": code, "code_verifier": verifier])
    }

    @discardableResult
    private func grant(_ extra: [String: String]) async throws -> String {
        let body = ["client_id": Login.client, "redirect_uri": Login.redirect].merging(extra) { $1 }
        let (status, data) = try await send("POST", "https://auth.basic-fit.com/token", body: body)
        let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
        guard status == 200, let access = json["access_token"] as? String, !access.isEmpty else {
            throw (400..<500).contains(status) && status != 429 ? Problem.expired : Problem.offline
        }
        guard let refresh = json["refresh_token"] as? String ?? tokens?.refresh else { throw Problem.expired }
        let fresh = Tokens(refresh: refresh, access: access, expires: Self.expiry(access))
        tokens = fresh
        save(fresh)
        return access
    }

    static func expiry(_ token: String) -> Double {
        let bits = token.split(separator: ".")
        guard bits.count > 1, let data = Link.decode(String(bits[1])),
              let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let exp = json["exp"] as? Double else { return 0 }
        return exp
    }

    func access(force: Bool = false) async throws -> String {
        if let refreshing { return try await refreshing.value }
        guard let tokens else { throw Problem.expired }
        if !force, tokens.expires - 60 > Date().timeIntervalSince1970 { return tokens.access }
        let task = Task { try await grant(["grant_type": "refresh_token", "refresh_token": tokens.refresh]) }
        refreshing = task
        defer { refreshing = nil }
        return try await task.value
    }

    func get(_ path: String) async throws -> [String: Any] {
        var (status, data) = try await send("GET", Self.api + path, bearer: access())
        if status == 401 {
            (status, data) = try await send("GET", Self.api + path, bearer: access(force: true))
        }
        if status == 401 { throw Problem.expired }
        guard status < 400, let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { throw Problem.offline }
        return json
    }

    func info() async throws -> Info {
        let raw = try await get("/member/info")
        guard let info = Info(raw) else { throw Problem.text("Données de membre indisponibles.") }
        return info
    }

    /// Fait de cet iPhone l'appareil actif. Basic-Fit en limite le nombre : jamais sans action de l'utilisateur.
    func activate() async throws -> Bool {
        let (status, _) = try await send("POST", Self.api + "/member/deviceInfo",
                                         body: ["deviceId": device, "deviceDescription": "Basic Easy"], bearer: access())
        return [200, 204, 424].contains(status)
    }

    func visits(from: Date, to: Date = Date()) async throws -> [Visit] {
        let raw = try await get("/activities?from=\(Day.text(from))&to=\(Day.text(to))")
        let days = raw["activities"] as? [String: Any] ?? [:]
        return days.flatMap { day, list in
            (list as? [[String: Any]] ?? []).filter { $0["type"] as? String == "GYM_VISIT" }.compactMap { Self.visit(day, $0) }
        }
    }

    /// Tout l'historique, année par année, jusqu'à une année vide.
    func allVisits() async throws -> [Visit] {
        var end = Date(), found = Set<Visit>()
        for _ in 0..<20 {
            let start = Calendar.current.date(byAdding: .day, value: -364, to: end)!
            let rows = try await visits(from: start, to: end)
            if rows.isEmpty { break }
            found.formUnion(rows)
            end = Calendar.current.date(byAdding: .day, value: -1, to: start)!
        }
        return found.sorted { ($0.day, $0.hour) > ($1.day, $1.hour) }
    }

    static func visit(_ day: String, _ row: [String: Any]) -> Visit? {
        let start = row["startTime"] as? String ?? "", club = String((row["clubName"] as? String ?? "").prefix(120))
        if start.range(of: #"^\d{4}-\d\d-\d\dT\d\d:\d\d"#, options: .regularExpression) != nil {
            if let date = Day.stamp(start) { return Visit(day: Day.text(date), hour: Day.hour(date), club: club) }
            return Visit(day: String(start.prefix(10)), hour: String(start.dropFirst(11).prefix(5)), club: club)
        }
        guard Day.date(day) != nil else { return nil }
        let hour = start.range(of: #"^([01]\d|2[0-3]):[0-5]\d"#, options: .regularExpression) != nil ? String(start.prefix(5)) : ""
        return Visit(day: String(day.prefix(10)), hour: hour, club: club)
    }

    /// Page Amis officielle, ouverte avec la session, comme dans l'application officielle.
    func friendsPage() async throws -> URL {
        var parts = URLComponents(string: "https://my.basic-fit.com/sso")!
        parts.queryItems = [URLQueryItem(name: "token", value: try await access()), URLQueryItem(name: "returl", value: "/friends?app=true")]
        return parts.url!
    }
}

/// Réponse de /member/info.
struct Info {
    var member, card, name, plan, club, since: String
    /// nil : réponse inattendue, on ne déclenche pas de fausse alerte.
    var active: Bool?
    var pause: Int?

    init?(_ raw: [String: Any]) {
        guard let row = raw["member"] as? [String: Any] else { return nil }
        func text(_ key: String) -> String {
            if let text = row[key] as? String { return text }
            return (row[key] as? NSNumber)?.stringValue ?? ""
        }
        member = text("membershipnumber")
        card = text("cardnumber")
        guard !member.isEmpty else { return nil }
        name = String((text("name").split(separator: " ").first ?? "").prefix(50))
        plan = text("membershipType")
        club = text("homeClub")
        since = Day.date(text("latestMembershipStartDate")) == nil ? "" : String(text("latestMembershipStartDate").prefix(10))
        if let state = raw["qrState"] as? [String: Any], let access = state["hasQrAccess"] as? Bool {
            active = access && state["shouldSwap"] as? Bool != true
        }
        if let minutes = row["restrictedEntryTime"] as? Int, (0...1440).contains(minutes) { pause = minutes }
    }
}
