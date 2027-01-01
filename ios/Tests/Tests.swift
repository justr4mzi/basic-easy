import XCTest
@testable import BasicEasy

/// Lien fabriqué par BasicEasy.exe pour un compte fictif.
let pcLink = "https://justr4mzi.github.io/basic-easy/#s.WlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlpaWlo.HU4VX2gih7t8h-byB8LKcyLpbbgCu0gfibpu3P0L-95WTQsWbnKhzFFQfFpq17m37er74lULUPkMBvm88-QTSZMWsxCACo-mPVGq2N0_jdGPstuC9cC1-F0C6wOeRXdNcl7-bZ7-Y24GdaMZNWfGvw6YYDCoJXzT9JZb_DrIaSsZHCaIokHg3KQdxqJjD8KflaIk2vlzsauPR3p5h-f0F_1Rk9tpQ5GkesgWwWFEEpIKcanF1LpGPPMopWPc1VRLF-fhamOAcdhYzpOG4qFHXq5n9xjT1fC6"
let pcHash = "B0BEF714"

/// Faux Basic-Fit : aucun essai ne sort de la machine.
final class Fake: URLProtocol {
    nonisolated(unsafe) static var answers: [String: (Int, String)] = [:]
    nonisolated(unsafe) static var calls: [(String, [String: String])] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}
    override func startLoading() {
        let path = request.url!.path
        Self.calls.append((path, request.allHTTPHeaderFields ?? [:]))
        let (status, text) = Self.answers[path] ?? (404, "{}")
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(text.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }

    static func count(_ path: String) -> Int { calls.filter { $0.0 == path }.count }
}

@MainActor
final class Tests: XCTestCase {
    private var folder: URL!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        UserDefaults.standard.set("fr", forKey: "langue")
        Fake.calls = []
        Fake.answers = ["/token": (200, #"{"access_token":"a.eyJleHAiOjk5OTk5OTk5OTl9.c","refresh_token":"r2"}"#),
                        "/api/member/info": (200, info()), "/api/activities": (200, #"{"activities":{}}"#), "/api/member/deviceInfo": (204, "")]
    }

    private func info(card: String = "V004821", member: String = "M1", active: Bool = true) -> String {
        #"{"member":{"name":"Zoé Test","membershipnumber":"\#(member)","cardnumber":"\#(card)","membershipType":"Ultimate","homeClub":"Orléans","restrictedEntryTime":180},"qrState":{"hasQrAccess":\#(active),"shouldSwap":\#(!active)}}"#
    }

    private func store() -> Store {
        let setup = URLSessionConfiguration.ephemeral
        setup.protocolClasses = [Fake.self]
        return Store(vault: Vault(folder: folder, service: "essai"), session: URLSession(configuration: setup))
    }

    private func signIn(_ store: Store, _ target: UUID? = nil) async throws {
        let login = Login()
        try await store.finish(login, URL(string: Login.redirect + "?code=abc&state=" + login.state)!, target)
    }

    func testOpensPcLink() throws {
        let parts = try XCTUnwrap(Link.parts(pcLink)), pass = try Link.open(parts.body, key: parts.key)
        XCTAssertEqual(pass.name, "Zoé")
        XCTAssertEqual(pass.visits.first, Visit(day: "2026-12-30", hour: "18:05", club: "Basic-Fit Orléans"))
        XCTAssertNotNil(Day.stamp(pass.updated))
        XCTAssertNil(Link.parts("https://exemple.fr/#s." + parts.key + ".x"))
        XCTAssertThrowsError(try Link.open(parts.body, key: Link.newKey()))
        var account = Account(key: parts.key, pass: pass)
        account.added = Day.date("2026-12-20")!
        let made = try XCTUnwrap(Link.make(account)), back = try XCTUnwrap(Link.parts(made))
        XCTAssertEqual(try Link.open(back.body, key: back.key).added, "2026-12-20")
        print("LIEN_IPHONE " + made)
        account.pass.visits = (0..<900).map { Visit(day: "2026-01-01", hour: "10:\(10 + $0 % 50)", club: "Club \($0 * 7919)") }
        XCTAssertLessThanOrEqual(try XCTUnwrap(Link.make(account, limit: 1000)).count, 1000)
    }

    func testEntryCode() {
        let code = Entry.code(card: "V004821", device: "J" + String(repeating: "a", count: 36), guid: "ABC", at: Date(timeIntervalSince1970: 1_700_000_003.6))
        XCTAssertEqual(code, "GM2:V004821:ABC:1700000000:" + pcHash)
        XCTAssertNotNil(Device.newDevice().range(of: "^J[0-9a-f]{36}$", options: .regularExpression))
    }

    func testPauses() {
        let now = Day.moment("2026-12-30", "19:00")!
        var a = Account(pass: Pass(visits: [Visit(day: "2026-12-30", hour: "18:05", club: "")]))
        XCTAssertEqual(a.nextEntry(now: now), Day.moment("2026-12-30", "21:05"))
        a.entered = Day.moment("2026-12-30", "18:30")
        XCTAssertEqual(a.nextEntry(now: now), Day.moment("2026-12-30", "21:30"))
        XCTAssertNil(a.nextEntry(now: Day.moment("2026-12-30", "22:00")!))
        a.drank = Day.moment("2026-12-30", "18:50")
        XCTAssertEqual(a.nextDrink(now: now), Day.moment("2026-12-30", "19:05"))
    }

    func testFourWeeks() {
        var a = Account()
        a.added = Day.moment("2026-10-20", "23:50")! // passe le changement d'heure
        XCTAssertEqual(a.daysLeft(now: Day.moment("2026-10-20", "23:55")!), 28)
        XCTAssertEqual(a.lifetime(now: Day.moment("2026-10-21", "00:05")!), "Expire dans 27 jours")
        XCTAssertEqual(a.lifetime(now: Day.moment("2026-11-16", "12:00")!), "Expire demain")
        XCTAssertEqual(a.lifetime(now: Day.moment("2026-11-17", "12:00")!), "Expire aujourd’hui")
        XCTAssertEqual(a.lifetime(now: Day.moment("2026-11-18", "00:01")!), "Expiré")
        XCTAssertEqual(a.endNotice, Day.moment("2026-11-14", "10:00"))
    }

    func testFriendsPage() {
        let page = #"<script>self.__next_f.push([1,"a:{\"initialFriends\":[{\"id\":7,\"name\":\"LÉA ] FONTAINE\"},{\"id\":\"x\""])</script><script>self.__next_f.push([1,",\"name\":\"max\"}],\"z\":1}"])</script>"#
        XCTAssertEqual(FriendsReader.list(page), [Friend(id: "7", name: "Léa ] Fontaine"), Friend(id: "x", name: "Max")])
        XCTAssertNil(FriendsReader.list("<html></html>"))
        XCTAssertEqual(FriendsReader.invite(#"{"url":"https://member.basic-fit.com/friends/abc"}"#), "https://member.basic-fit.com/friends/abc")
        XCTAssertEqual(FriendsReader.invite(#"{"url":"https://exemple.fr/friends/abc"}"#), "")
    }

    func testNewAccountIsActivatedOnce() async throws {
        Fake.answers["/api/member/info"] = (200, info(active: false))
        let store = store()
        store.adding = true
        try await signIn(store)
        XCTAssertEqual(store.accounts.count, 1)
        XCTAssertEqual(store.accounts[0].qr, .active)
        XCTAssertEqual(store.accounts[0].pass.name, "Zoé")
        XCTAssertEqual(store.accounts[0].daysLeft(), 28)
        XCTAssertEqual(Fake.count("/api/member/deviceInfo"), 1)
        XCTAssertEqual(store.vault.tokens(store.accounts[0].id)?.refresh, "r2")
        XCTAssertFalse(store.adding)
        try await signIn(store) // le même compte n'est pas ajouté deux fois
        XCTAssertEqual(store.accounts.count, 1)
        XCTAssertEqual(self.store().accounts, store.accounts) // relu après fermeture
    }

    func testImportedAccountKeepsItsCode() async throws {
        let store = store()
        await store.bring(pcLink)
        let id = try XCTUnwrap(store.accounts.first?.id), device = store.accounts[0].pass.device
        XCTAssertFalse(store.connected(id))
        Fake.answers["/api/member/info"] = (200, info(active: false))
        try await signIn(store) // « Ajouter un compte » reconnaît la carte
        XCTAssertEqual(store.accounts.count, 1)
        XCTAssertTrue(store.connected(id))
        XCTAssertEqual(store.accounts[0].pass.device, device)
        XCTAssertEqual(store.accounts[0].qr, .lost)
        XCTAssertEqual(Fake.count("/api/member/deviceInfo"), 0) // jamais activé sans demander
        XCTAssertEqual(Fake.calls.last { $0.0 == "/api/member/info" }?.1["Device-Id"], device)
        await store.bring(pcLink)
        XCTAssertEqual(store.accounts.count, 1)
    }

    func testWrongAccountIsRefused() async throws {
        let store = store()
        await store.bring(pcLink)
        let id = store.accounts[0].id
        Fake.answers["/api/member/info"] = (200, info(card: "V9", member: "M9"))
        do {
            try await signIn(store, id)
            XCTFail("un autre compte ne doit pas remplacer celui-ci")
        } catch { XCTAssertTrue(error is Problem) }
        XCTAssertFalse(store.connected(id))
        XCTAssertEqual(store.accounts[0].pass.card, "V004821")
        XCTAssertNil(store.busy[id])
    }

    func testCheckIsReadOnlyAndFindsVisits() async throws {
        let store = store()
        try await signIn(store)
        let id = store.accounts[0].id, today = Day.text(Date())
        Fake.answers["/api/activities"] = (200, #"{"activities":{"\#(today)":[{"type":"GYM_VISIT","startTime":"\#(today)T00:01:00","clubName":"Orléans"},{"type":"RUN"}]}}"#)
        Fake.answers["/api/member/info"] = (200, info(active: false))
        for _ in 0..<50 where store.busy[id] != nil || store.friendsState[id] == "loading" { try await Task.sleep(for: .milliseconds(20)) }
        await store.check(id)
        XCTAssertEqual(store.accounts[0].pass.visits, [Visit(day: today, hour: "00:01", club: "Orléans")])
        XCTAssertEqual(store.accounts[0].qr, .lost)
        XCTAssertEqual(store.question?.action, "Réactiver")
        XCTAssertEqual(Fake.count("/api/member/deviceInfo"), 0)
    }

    func testRenewKeepsOldCodeWhenRefused() async throws {
        let store = store()
        try await signIn(store)
        let id = store.accounts[0].id, before = store.accounts[0].pass.device
        for _ in 0..<50 where store.busy[id] != nil { try await Task.sleep(for: .milliseconds(20)) }
        Fake.answers["/api/member/deviceInfo"] = (500, "")
        await store.renew(id)
        XCTAssertEqual(store.accounts[0].pass.device, before)
        Fake.answers["/api/member/deviceInfo"] = (204, "")
        await store.renew(id)
        XCTAssertNotEqual(store.accounts[0].pass.device, before)
    }

    private func settle(_ store: Store) async throws {
        for _ in 0..<100 where !store.busy.isEmpty { try await Task.sleep(for: .milliseconds(20)) }
    }

    /// Deux comptes sur le même iPhone : appareils, connexions et données ne se mélangent jamais.
    func testTwoAccountsStayApart() async throws {
        let store = store()
        try await signIn(store)
        try await settle(store)
        Fake.answers["/token"] = (200, #"{"access_token":"b.eyJleHAiOjk5OTk5OTk5OTl9.c","refresh_token":"autre"}"#)
        Fake.answers["/api/member/info"] = (200, info(card: "V9", member: "M9", active: false))
        try await signIn(store)
        try await settle(store)
        XCTAssertEqual(store.accounts.map(\.title), ["Zoé", "Zoé 2"])
        let (a, b) = (store.accounts[0], store.accounts[1])
        XCTAssertNotEqual(a.pass.device, b.pass.device)
        XCTAssertNotEqual(a.secure, b.secure)
        XCTAssertNotEqual(a.key, b.key)
        XCTAssertEqual([a.pass.card, b.pass.card], ["V004821", "V9"])
        XCTAssertEqual([a.qr, b.qr], [.active, .active])
        XCTAssertEqual(store.vault.tokens(a.id)?.refresh, "r2")
        XCTAssertEqual(store.vault.tokens(b.id)?.refresh, "autre")
        XCTAssertEqual(Fake.calls.last { $0.0 == "/api/member/deviceInfo" }?.1["Device-Id"], b.pass.device)
        Fake.calls = []
        Fake.answers["/api/member/info"] = (200, info())
        await store.check(a.id)
        XCTAssertEqual(Fake.calls.last { $0.0 == "/api/member/info" }?.1["Device-Id"], a.pass.device)
        XCTAssertEqual(Fake.calls.last { $0.0 == "/api/member/info" }?.1["Authorization"], "Bearer a.eyJleHAiOjk5OTk5OTk5OTl9.c")
        store.remove(a.id)
        XCTAssertEqual(store.vault.tokens(b.id)?.refresh, "autre")
        XCTAssertEqual(self.store().accounts, store.accounts)
    }

    func testOpensOnTheListAndRenames() async throws {
        let first = store()
        await first.bring(pcLink)
        let store = store(), id = store.accounts[0].id
        XCTAssertNil(store.opened) // même avec un seul compte
        store.opened = id
        store.leave(at: Date(timeIntervalSinceNow: -20))
        store.comeBack()
        XCTAssertEqual(store.opened, id)
        store.leave(at: Date(timeIntervalSinceNow: -90))
        store.comeBack()
        XCTAssertNil(store.opened)
        store.rename(id, "  Salle  ")
        XCTAssertEqual(self.store().accounts[0].title, "Salle")
        store.rename(id, "   ")
        XCTAssertEqual(store.accounts[0].title, "Salle")
    }

    /// « Actualiser » pendant une vérification silencieuse attend son tour au lieu d'être ignoré.
    func testTapDuringSilentCheckIsNotLost() async throws {
        let store = store()
        try await signIn(store)
        try await settle(store)
        let id = store.accounts[0].id
        Fake.calls = []
        async let silent: Void = store.check(id)
        await Task.yield()
        await store.refresh(id)
        await silent
        XCTAssertGreaterThanOrEqual(Fake.count("/api/member/info"), 2)
        XCTAssertEqual(store.toast?.text, "À jour")
    }

    func testRemoveForgetsEverything() async throws {
        let store = store()
        try await signIn(store)
        let id = store.accounts[0].id
        store.remove(id)
        XCTAssertNil(store.vault.tokens(id))
        XCTAssertTrue(self.store().accounts.isEmpty)
    }

    func testUnreadableFileIsKeptAside() throws {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data("abîmé".utf8).write(to: folder.appending(path: "comptes.json"))
        XCTAssertTrue(store().accounts.isEmpty)
        XCTAssertTrue(FileManager.default.fileExists(atPath: folder.appending(path: "comptes-illisibles.json").path))
    }

    func testLoginAnswerMustMatch() {
        let login = Login()
        XCTAssertThrowsError(try login.code(from: URL(string: Login.redirect + "?code=abc&state=autre")!))
        XCTAssertThrowsError(try login.code(from: URL(string: "https://exemple.fr/?code=abc&state=" + login.state)!))
        XCTAssertTrue(login.url.absoluteString.hasPrefix("https://login.basic-fit.com/login?client_id="))
    }
}
