#if DEBUG
import Foundation

/// Comptes fictifs pour les essais et les captures : aucun échange avec Basic-Fit.
@MainActor
enum Demo {
    static var wanted: Bool { ProcessInfo.processInfo.arguments.contains("-demo") }

    static func store() -> Store {
        let folder = FileManager.default.temporaryDirectory.appending(path: "essai-" + UUID().uuidString)
        let vault = Vault(folder: folder, service: "basiceasy.essai")
        var list: [Account] = []
        let names: [String] = ProcessInfo.processInfo.arguments.contains("-vide") ? [] : ["Camille", "Sacha"]
        for (i, name) in names.enumerated() {
            var a = Account(label: name, member: "M\(i)")
            a.pass = Pass(name: name, plan: i == 0 ? "Ultimate" : "Premium", club: "Basic-Fit Lyon Rue Garibaldi", card: "V00482\(i)", device: "J" + String(repeating: "a", count: 36),
                          since: "2024-01-01", updated: Day.now(), visits: visits(i))
            a.qr = i == 0 ? QRState.active : QRState.lost
            a.added = Calendar.current.date(byAdding: .day, value: i == 0 ? -9 : -26, to: Date())!
            a.invite = "https://member.basic-fit.com/friends/essai"
            a.friends = [Friend(id: "1", name: "Léa Fontaine", link: "https://member.basic-fit.com/friends/v/1"), Friend(id: "2", name: "Max Durand")]
            a.friendsAt = Date()
            list.append(a)
        }
        if !list.isEmpty {
            try? vault.save(list)
            vault.keep(Tokens(refresh: "essai", access: "essai", expires: 9e9), for: list[0].id)
        }
        let store = Store(vault: vault)
        store.offline = true
        return store
    }

    private static func visits(_ seed: Int) -> [Visit] {
        (0..<150).filter { ($0 * 7 + seed) % 5 < 2 }.map {
            Visit(day: Day.text(Calendar.current.date(byAdding: .day, value: -$0 - 1, to: Date())!), hour: "18:\(10 + $0 % 45)", club: "Basic-Fit Lyon Rue Garibaldi")
        }
    }
}
#endif
