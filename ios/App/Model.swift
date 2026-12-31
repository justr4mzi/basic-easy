import Foundation

/// Une entrée en salle, écrite [jour, heure, club] dans les liens, comme sur le PC.
struct Visit: Codable, Hashable {
    var day: String
    var hour: String
    var club: String

    init(day: String, hour: String, club: String) {
        self.day = day
        self.hour = hour
        self.club = club
    }

    init(from decoder: Decoder) throws {
        var box = try decoder.unkeyedContainer()
        day = try box.decode(String.self)
        hour = try box.decode(String.self)
        club = try box.decode(String.self)
    }

    func encode(to encoder: Encoder) throws {
        var box = encoder.unkeyedContainer()
        try box.encode(day)
        try box.encode(hour)
        try box.encode(club)
    }

    /// Moment exact du passage, si l'heure est connue.
    var date: Date? { hour.isEmpty ? nil : Day.moment(day, hour) }
}

/// Contenu d'un lien privé : même format que BasicEasy.exe et la page web.
struct Pass: Codable, Equatable {
    var name = ""
    var plan = ""
    var club = ""
    var card = ""
    var device = ""
    var since = ""
    var updated = ""
    /// Jour où le compte a été ajouté ; vide dans les liens des anciennes versions.
    var added = ""
    var visits: [Visit] = []

    init(name: String = "", plan: String = "", club: String = "", card: String = "", device: String = "",
         since: String = "", updated: String = "", visits: [Visit] = []) {
        self.name = name
        self.plan = plan
        self.club = club
        self.card = card
        self.device = device
        self.since = since
        self.updated = updated
        self.visits = visits
    }

    init(from decoder: Decoder) throws {
        let box = try decoder.container(keyedBy: CodingKeys.self)
        func text(_ key: CodingKeys) -> String { (try? box.decode(String.self, forKey: key)) ?? "" }
        name = text(.name)
        plan = text(.plan)
        club = text(.club)
        card = text(.card)
        device = text(.device)
        since = text(.since)
        updated = text(.updated)
        added = text(.added)
        visits = try box.decode([Visit].self, forKey: .visits)
    }
}

struct Friend: Codable, Equatable, Identifiable {
    var id: String
    var name: String
    var link = ""
}

struct Tokens: Codable, Equatable {
    var refresh: String
    var access: String
    var expires: Double
}

enum QRState: String, Codable {
    case active, lost, pending
    /// Compte importé : seul Basic-Fit sait si son QR est actif, et il faut être connecté pour le demander.
    case unknown
}

struct Account: Codable, Identifiable, Equatable {
    var id = UUID()
    var label = ""
    var member = ""
    /// Clé de chiffrement du lien privé (32 octets, base64url).
    var key = Link.newKey()
    var secure = Device.newSecure()
    var pass = Pass()
    var qr = QRState.unknown
    /// Minutes entre deux entrées.
    var pause = 180
    /// Lien « #g. » d'un compte importé qui suit le PC.
    var source: String?
    var invite = ""
    var friends: [Friend] = []
    var friendsAt: Date?
    var entered: Date?
    var drank: Date?
    /// Un compte dure 4 semaines à partir de cette date.
    var added = Date()

    static let days = 28

    /// Jours restants : 0 le dernier jour, négatif une fois expiré.
    func daysLeft(now: Date = Date()) -> Int {
        let c = Day.calendar
        return Self.days - (c.dateComponents([.day], from: c.startOfDay(for: added), to: c.startOfDay(for: now)).day ?? 0)
    }

    /// Trois jours avant la fin, à 10 h.
    var endNotice: Date? {
        let c = Day.calendar
        return c.date(byAdding: .day, value: Self.days - 3, to: c.startOfDay(for: added)).flatMap { c.date(byAdding: .hour, value: 10, to: $0) }
    }

    func lifetime(now: Date = Date()) -> String {
        switch daysLeft(now: now) {
        case ..<0: t("Expiré")
        case 0: t("Expire aujourd’hui")
        case 1: t("Expire demain")
        case let left: t("Expire dans {0} jours", String(left))
        }
    }

    var title: String { label.isEmpty ? (pass.name.isEmpty ? "Basic-Fit" : pass.name) : label }
    var hasCode: Bool { !pass.card.isEmpty && !pass.device.isEmpty }
    var updatedAt: Date? { Day.stamp(pass.updated) }

    /// Fin de l'attente avant de pouvoir rentrer à nouveau, ou nil.
    func nextEntry(now: Date = Date()) -> Date? {
        let seen = pass.visits.prefix(5).compactMap(\.date).filter { $0 <= now }.max()
        guard let start = [seen, entered].compactMap({ $0 }).filter({ $0 <= now }).max() else { return nil }
        let end = start.addingTimeInterval(Double(pause) * 60)
        return end > now ? end : nil
    }

    func nextDrink(now: Date = Date()) -> Date? {
        guard let drank, drank <= now else { return nil }
        let end = drank.addingTimeInterval(15 * 60)
        return end > now ? end : nil
    }
}

enum Device {
    static func newDevice() -> String {
        "J" + Data.random(18).map { String(format: "%02x", $0) }.joined()
    }

    static func newSecure() -> String { "X" + UUID().uuidString.lowercased() }
}

extension Data {
    static func random(_ count: Int) -> Data {
        Data((0..<count).map { _ in UInt8.random(in: .min ... .max) })
    }
}

func initials(_ name: String) -> String {
    let words = name.split(separator: " ")
    guard let first = words.first?.first else { return "?" }
    return (String(first) + (words.count > 1 ? String(words.last!.first!) : "")).uppercased()
}

/// Dates écrites « 2026-12-31 » et « 18:05 », à l'heure du téléphone.
enum Day {
    static func formatter(_ format: String) -> DateFormatter {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.dateFormat = format
        return f
    }

    private static let days = formatter("yyyy-MM-dd")
    private static let moments = formatter("yyyy-MM-dd HH:mm")
    private static let hours = formatter("HH:mm")

    static func text(_ date: Date) -> String { days.string(from: date) }
    static func hour(_ date: Date) -> String { hours.string(from: date) }
    static func date(_ text: String) -> Date? { days.date(from: String(text.prefix(10))) }
    static func moment(_ day: String, _ hour: String) -> Date? { moments.date(from: day + " " + hour) }

    /// Date ISO complète, avec ou sans fraction de seconde (Python en écrit six chiffres).
    static func stamp(_ text: String) -> Date? {
        let plain = text.replacingOccurrences(of: #"\.\d+"#, with: "", options: .regularExpression)
        return ISO8601DateFormatter().date(from: plain)
    }

    static func now() -> String { ISO8601DateFormatter().string(from: Date()) }

    static var calendar: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.firstWeekday = 2
        return c
    }

    /// Semaines d'affilée avec au moins une séance ; la semaine en cours ne casse pas la série.
    static func streak(_ done: Set<String>, today: Date = Date()) -> Int {
        let c = calendar
        guard var monday = c.dateInterval(of: .weekOfYear, for: today)?.start else { return 0 }
        func active(_ start: Date) -> Bool {
            (0..<7).contains { done.contains(text(c.date(byAdding: .day, value: $0, to: start)!)) }
        }
        var count = active(monday) ? 1 : 0
        while true {
            monday = c.date(byAdding: .day, value: -7, to: monday)!
            guard active(monday) else { return count }
            count += 1
        }
    }
}
