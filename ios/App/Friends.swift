import SwiftUI
import WebKit

/// Lit la page Amis officielle dans une vue invisible. Chaque lecture a ses propres cookies : aucun compte ne déborde sur un autre.
@MainActor
final class FriendsReader {
    static let site = "https://member.basic-fit.com"
    private let web: WKWebView

    init() {
        let setup = WKWebViewConfiguration()
        setup.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: CGRect(x: 0, y: 0, width: 390, height: 760), configuration: setup)
        web.isUserInteractionEnabled = false
        web.accessibilityElementsHidden = true
    }

    private func wait(_ seconds: Double, _ test: (String) -> Bool) async throws -> Bool {
        let limit = Date().addingTimeInterval(seconds)
        while Date() < limit {
            try await Task.sleep(for: .milliseconds(200))
            let at = web.url?.absoluteString.split(separator: "?").first.map(String.init) ?? ""
            if test(at) { return true }
        }
        return false
    }

    private func fetch(_ path: String) async -> String {
        let answer = try? await web.callAsyncJavaScript(
            "const r=await fetch(path);return r.ok?await r.text():''", arguments: ["path": path], in: nil, contentWorld: .page)
        return answer as? String ?? ""
    }

    private func link(_ path: String) async -> String { Self.invite(await fetch(path)) }

    func read(_ page: URL, known: [Friend]) async throws -> (invite: String, friends: [Friend]) {
        // Rattachée à la fenêtre, derrière tout le reste : sinon iOS peut mettre la page en pause.
        UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first?.insertSubview(web, at: 0)
        defer {
            web.stopLoading()
            web.removeFromSuperview()
        }
        web.load(URLRequest(url: page))
        guard try await wait(25, { $0.hasSuffix("/friends") }) else { throw Problem.offline }
        try await Task.sleep(for: .seconds(1))
        let address = Self.site + "/friends/fr-FR/manage"
        web.load(URLRequest(url: URL(string: address)!))
        guard try await wait(15, { $0.hasPrefix(Self.site) }) else { throw Problem.offline }
        for _ in 0..<5 {
            if var rows = Self.list(await fetch(address)) {
                let links = Dictionary(known.map { ($0.id, $0.link) }, uniquingKeysWith: { a, _ in a })
                let invite = await link("/friends/api/manage/link/member")
                for i in rows.indices {
                    let id = rows[i].id.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
                    let saved = links[rows[i].id] ?? ""
                    rows[i].link = saved.isEmpty ? await link("/friends/api/manage/friends/\(id)/link") : saved
                }
                return (invite, rows)
            }
            try await Task.sleep(for: .seconds(1))
        }
        throw Problem.offline
    }

    nonisolated static func invite(_ answer: String) -> String {
        guard let json = (try? JSONSerialization.jsonObject(with: Data(answer.utf8))) as? [String: Any], let url = json["url"] as? String,
              url.range(of: #"^https://member\.basic-fit\.com/friends/[^\s"<>\\]{1,600}$"#, options: .regularExpression) != nil else { return "" }
        return url
    }

    /// Liste d'amis inscrite dans la page ; nil si elle est introuvable.
    nonisolated static func list(_ page: String) -> [Friend]? {
        let rule = try! NSRegularExpression(pattern: #"self\.__next_f\.push\((\[1,.*?\])\)</script>"#, options: .dotMatchesLineSeparators)
        let text = rule.matches(in: page, range: NSRange(page.startIndex..., in: page)).compactMap { match -> String? in
            guard let range = Range(match.range(at: 1), in: page) else { return nil }
            let row = (try? JSONSerialization.jsonObject(with: Data(page[range].utf8))) as? [Any]
            return row?.dropFirst().first as? String
        }.joined()
        guard let start = text.range(of: "\"initialFriends\":")?.upperBound, let array = firstArray(text[start...]),
              let rows = (try? JSONSerialization.jsonObject(with: Data(array.utf8))) as? [Any] else { return nil }
        return rows.prefix(50).compactMap { row in
            guard let row = row as? [String: Any], let name = row["name"] as? String else { return nil }
            let id = row["id"] as? String ?? (row["id"] as? NSNumber)?.stringValue ?? ""
            guard !id.isEmpty else { return nil }
            return Friend(id: String(id.prefix(80)), name: String(name.trimmingCharacters(in: .whitespaces).capitalized.prefix(60)))
        }
    }

    private nonisolated static func firstArray(_ text: Substring) -> Substring? {
        guard text.first == "[" else { return nil }
        var depth = 0, quoted = false, escaped = false
        for i in text.indices {
            let c = text[i]
            if escaped { escaped = false; continue }
            if quoted {
                if c == "\\" { escaped = true } else if c == "\"" { quoted = false }
                continue
            }
            if c == "\"" { quoted = true }
            if c == "[" || c == "{" { depth += 1 }
            if c == "]" || c == "}" {
                depth -= 1
                if depth == 0 { return text[...i] }
            }
        }
        return nil
    }
}

/// Page Amis officielle, visible, pour gérer ou supprimer un ami.
struct WebPage: UIViewRepresentable {
    let url: URL

    func makeUIView(context: Context) -> WKWebView {
        let setup = WKWebViewConfiguration()
        setup.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: setup)
        web.uiDelegate = context.coordinator
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}
    func makeCoordinator() -> Popups { Popups() }

    /// Les liens prévus pour un nouvel onglet s'ouvrent dans la même page.
    final class Popups: NSObject, WKUIDelegate {
        func webView(_ web: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            web.load(action.request)
            return nil
        }
    }
}
