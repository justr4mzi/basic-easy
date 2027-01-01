import AuthenticationServices
import SwiftUI

/// Question posée à l'écran avant une action importante.
struct Question: Identifiable {
    let id = UUID()
    var title: String
    var text: String
    var action: String
    var danger = false
    var run: () -> Void
}

struct Toast: Equatable {
    var id = UUID()
    var text: String
    var good: Bool
}

/// Tous les comptes et toutes les actions. L'écran ne fait qu'afficher cet état.
@MainActor
@Observable
final class Store {
    private(set) var accounts: [Account] = []
    /// Action en cours pour chaque compte ; une seule à la fois, car les jetons changent à chaque usage.
    private(set) var busy: [UUID: String] = [:]
    private(set) var friendsState: [UUID: String] = [:]
    var adding = false
    var opened: UUID?
    var question: Question?
    var toast: Toast?

    @ObservationIgnored private var clients: [UUID: Client] = [:]
    @ObservationIgnored private var checked: [UUID: Date] = [:]
    @ObservationIgnored private var warned: Set<UUID> = []
    @ObservationIgnored let session: URLSession
    @ObservationIgnored let vault: Vault
    @ObservationIgnored private let web = WebLogin()
    @ObservationIgnored var offline = false
    @ObservationIgnored private var left: Date?

    init(vault: Vault = Vault(), session: URLSession? = nil) {
        self.vault = vault
        let setup = URLSessionConfiguration.ephemeral
        setup.httpShouldSetCookies = false
        setup.httpCookieAcceptPolicy = .never
        self.session = session ?? URLSession(configuration: setup)
        do { accounts = try vault.load() } catch { say(t("Tes comptes sont illisibles. Ils ont été mis de côté."), good: false) }
    }

    /// On revient toujours sur la liste des comptes, sauf après un aller-retour rapide dans une autre application.
    func leave(at now: Date = Date()) { left = now }

    func comeBack(at now: Date = Date()) {
        if let left, now.timeIntervalSince(left) >= 60 { opened = nil }
        left = nil
    }

    // MARK: - Comptes

    subscript(_ id: UUID) -> Account? { accounts.first { $0.id == id } }

    func connected(_ id: UUID) -> Bool { client(id)?.tokens != nil }

    func edit(_ id: UUID, _ change: (inout Account) -> Void) {
        guard let i = accounts.firstIndex(where: { $0.id == id }) else { return }
        var next = accounts[i]
        change(&next)
        guard next != accounts[i] else { return }
        accounts[i] = next
        persist()
    }

    private func persist() {
        do { try vault.save(accounts) } catch { say(t("Enregistrement impossible : libère un peu de place sur ton iPhone."), good: false) }
    }

    func say(_ text: String, good: Bool = true) { toast = Toast(text: text, good: good) }

    private func fail(_ error: Error) {
        if error as? Problem == .cancelled || error is CancellationError { return }
        say((error as? Problem)?.errorDescription ?? t("Ça n’a pas marché. Vérifie ta connexion et réessaie."), good: false)
    }

    private func client(_ id: UUID) -> Client? {
        guard let account = self[id] else { return nil }
        if let known = clients[id], known.device == account.pass.device { return known }
        let made = Client(tokens: vault.tokens(id), device: account.pass.device, secure: account.secure, session: session)
        made.save = { [vault] in vault.keep($0, for: id) }
        clients[id] = made
        return made
    }

    private func freeName(_ name: String) -> String {
        let base = name.isEmpty ? "Basic-Fit" : name
        var next = base, n = 2
        while accounts.contains(where: { $0.title.caseInsensitiveCompare(next) == .orderedSame }) {
            next = "\(base) \(n)"
            n += 1
        }
        return next
    }

    /// Attend que l'action en cours sur ce compte se termine.
    private func turn(_ id: UUID) async {
        for _ in 0..<125 where busy[id] != nil { try? await Task.sleep(for: .milliseconds(200)) }
    }

    /// Lance une action sur un compte, si aucune autre n'y est en cours. iOS laisse le temps de finir si on quitte l'application.
    private func job(_ id: UUID, _ text: String, quiet: Bool = false, _ action: @escaping () async throws -> Void) async {
        guard !offline else { return }
        if !quiet { await turn(id) } // une vérification silencieuse ne doit pas faire ignorer un appui
        guard busy[id] == nil else { return quiet ? () : say(t("Une action est déjà en cours sur ce compte."), good: false) }
        busy[id] = text
        let time = UIApplication.shared.beginBackgroundTask()
        defer {
            busy[id] = nil
            UIApplication.shared.endBackgroundTask(time)
        }
        do { try await action() } catch {
            if error as? Problem == .expired { friendsState[id] = "expired" }
            if !quiet { fail(error) }
        }
    }

    // MARK: - Connexion

    /// Ouvre la page de connexion officielle. `target` : compte déjà présent à reconnecter.
    func signIn(_ target: UUID? = nil) async {
        let login = Login()
        do {
            let address = try await web.open(login.url)
            try await finish(login, address, target)
        } catch { fail(error) }
    }

    func finish(_ login: Login, _ address: URL, _ target: UUID?) async throws {
        let code = try login.code(from: address)
        let wait = target ?? UUID()
        guard busy[wait] == nil else { throw Problem.text("Une action est déjà en cours sur ce compte.") }
        busy[wait] = t("Connexion")
        let time = UIApplication.shared.beginBackgroundTask()
        defer {
            busy[wait] = nil
            UIApplication.shared.endBackgroundTask(time)
        }
        var account = target.flatMap { self[$0] } ?? Account()
        if account.pass.device.isEmpty { account.pass.device = Device.newDevice() }
        var guest = Client(tokens: nil, device: account.pass.device, secure: account.secure, session: session)
        try await guest.exchange(code: code, verifier: login.verifier)
        var info = try await guest.info()

        let same = accounts.first { (!$0.member.isEmpty && $0.member == info.member) || (!$0.pass.card.isEmpty && $0.pass.card == info.card) }
        if let target, let known = self[target], known.id != same?.id, known.hasCode || !known.member.isEmpty {
            throw Problem.text("Ce n’est pas le même compte Basic-Fit. Utilise « Ajouter un compte ».")
        }
        let isNew = same == nil && self[account.id] == nil // le compte a pu être supprimé pendant la connexion
        if let same, same.id != account.id { // déjà importé du PC : on garde son appareil, donc le même QR
            account = same
            guest = Client(tokens: guest.tokens, device: same.pass.device, secure: same.secure, session: session)
            info = try await guest.info()
        }
        let id = account.id
        if id != wait {
            await turn(id)
            busy[id] = t("Connexion")
        }
        defer { busy[id] = nil }
        if isNew {
            account.label = freeName(info.name)
            accounts.append(account)
        }
        clients[id]?.save = { _ in } // l'ancienne connexion ne doit plus rien enregistrer
        vault.keep(guest.tokens!, for: id)
        guest.save = { [vault] in vault.keep($0, for: id) }
        clients[id] = guest
        friendsState[id] = nil
        apply(info, to: id)
        // Nouveau compte : il faut un appareil actif pour avoir un QR. Sinon on ne prend jamais la main sans demander.
        if isNew, info.active != true { edit(id) { $0.qr = .pending } ; try? await takeOver(id, guest) }
        adding = false
        opened = id
        checked[id] = Date()
        do { try await history(id, guest) } catch { say(t("Compte ajouté. Tes séances arriveront à la prochaine actualisation."), good: false); return }
        say(isNew ? t("Compte ajouté") : t("Compte connecté"))
        Task { await friends(id, quiet: true) }
    }

    private func apply(_ info: Info, to id: UUID) {
        edit(id) {
            $0.member = info.member
            if !info.card.isEmpty { $0.pass.card = info.card }
            $0.pass.name = info.name
            $0.pass.plan = info.plan
            $0.pass.club = info.club
            $0.pass.since = info.since
            if let pause = info.pause { $0.pause = pause }
            if let active = info.active { $0.qr = active ? .active : .lost }
            $0.source = nil // connecté directement : plus besoin de suivre le PC
        }
    }

    private func takeOver(_ id: UUID, _ client: Client) async throws {
        let done = try await client.activate()
        edit(id) { $0.qr = done ? .active : .pending }
        if !done { throw Problem.text("Basic-Fit n’a pas confirmé cet appareil. Réessaie plus tard.") }
        warned.remove(id)
    }

    private func history(_ id: UUID, _ client: Client) async throws {
        let visits = try await client.allVisits()
        edit(id) {
            $0.pass.visits = visits
            $0.pass.updated = Day.now()
        }
        remind(id)
    }

    // MARK: - Import depuis le PC ou la page web

    func bring(_ text: String) async {
        guard let parts = Link.parts(text) else { return fail(Problem.link) }
        do {
            let pass = try await Link.load(parts, session: session)
            if let known = accounts.first(where: { $0.pass.card == pass.card }) {
                if known.pass.device == pass.device { return merge(pass, parts, into: known.id) }
                question = Question(title: t("Remplacer le QR de {0} ?", known.title),
                                    text: t("Ce lien contient un autre QR pour ce compte. Un seul peut être actif à la fois."),
                                    action: t("Remplacer")) { [weak self] in self?.merge(pass, parts, into: known.id) }
                return
            }
            var account = Account(label: freeName(pass.name), key: parts.key, pass: pass)
            account.source = parts.gist ? parts.fragment : nil
            account.added = Day.date(pass.added) ?? Date()
            accounts.append(account)
            persist()
            adding = false
            opened = account.id
            say(t("Compte importé"))
            remind(account.id)
        } catch { fail(error) }
    }

    private func merge(_ pass: Pass, _ parts: Link.Parts, into id: UUID) {
        edit(id) {
            if $0.pass.device != pass.device { $0.qr = .unknown }
            let visits = Set($0.pass.visits).union(pass.visits)
            $0.pass = pass
            $0.pass.visits = visits.sorted { ($0.day, $0.hour) > ($1.day, $1.hour) }
            $0.key = parts.key
            $0.source = parts.gist ? parts.fragment : nil
            if let added = Day.date(pass.added) { $0.added = added }
        }
        adding = false
        opened = id
        say(t("Compte mis à jour"))
        remind(id)
        checked[id] = nil
        Task { await check(id) }
    }

    // MARK: - Actualisation

    /// Lecture seule : aucun appareil n'est activé.
    func check(_ id: UUID, every seconds: Double = 0) async {
        guard let account = self[id], seconds == 0 || Date().timeIntervalSince(checked[id] ?? .distantPast) > seconds else { return }
        if !connected(id) {
            guard account.source != nil else { return }
            checked[id] = Date()
            return await follow(id, quiet: true)
        }
        checked[id] = Date()
        await job(id, "", quiet: true) { [self] in
            guard let client = client(id) else { return }
            let info = try await client.info()
            apply(info, to: id)
            let from = Calendar.current.date(byAdding: .day, value: -7, to: Date())!
            let known = Set((self[id]?.pass.visits ?? []).map { $0.day + $0.hour })
            let fresh = Set(try await client.visits(from: from)).filter { !known.contains($0.day + $0.hour) }
            if !fresh.isEmpty {
                edit(id) {
                    $0.pass.visits = ($0.pass.visits + fresh).sorted { ($0.day, $0.hour) > ($1.day, $1.hour) }
                    $0.pass.updated = Day.now()
                }
                remind(id)
            }
            if friendsState[id] == "expired" { friendsState[id] = nil }
        }
        warn(id)
    }

    /// Depuis la liste : l'état de chaque QR est vérifié, un compte après l'autre.
    func checkAll() async {
        for id in accounts.map(\.id) where !Task.isCancelled { await check(id, every: 600) }
    }

    func refresh(_ id: UUID) async {
        if !connected(id) { return await follow(id, quiet: false) }
        await job(id, t("Actualisation")) { [self] in
            guard let client = client(id) else { return }
            apply(try await client.info(), to: id)
            try await history(id, client)
            checked[id] = Date()
            say(t("À jour"))
        }
        warned.remove(id)
        warn(id)
    }

    /// Compte importé avec la mise à jour automatique du PC.
    private func follow(_ id: UUID, quiet: Bool) async {
        guard let source = self[id]?.source, let parts = Link.parts(Link.site + "#" + source) else {
            if !quiet { say(t("Connecte ce compte pour l’actualiser depuis ton iPhone."), good: false) }
            return
        }
        await job(id, quiet ? "" : t("Actualisation"), quiet: quiet) { [self] in
            let pass = try await Link.load(parts, session: session)
            guard pass.card == self[id]?.pass.card else { throw Problem.link }
            edit(id) {
                if $0.pass.device != pass.device { $0.qr = .unknown }
                $0.pass = pass
            }
            remind(id)
            if !quiet { say(t("À jour")) }
        }
    }

    /// Une seule fois par compte, tant que le QR n'est pas redevenu actif.
    private func warn(_ id: UUID) {
        guard let account = self[id], account.qr == .lost, opened == id, question == nil, !warned.contains(id) else { return }
        warned.insert(id)
        askTakeOver(id)
    }

    func askTakeOver(_ id: UUID) {
        guard connected(id) else {
            return say(t("Connecte ce compte pour réactiver son QR."), good: false)
        }
        question = Question(title: t("Ton QR n’est plus actif"),
                            text: t("L’appli officielle ou un autre appareil a sans doute pris le relais. Une fois réactivé ici, n’ouvre plus l’appli officielle : Basic-Fit limite le nombre de changements d’appareil."),
                            action: t("Réactiver")) { [weak self] in
            Task {
                await self?.job(id, t("Activation du QR")) {
                    guard let self, let client = self.client(id) else { return }
                    try await self.takeOver(id, client)
                    self.say(t("QR actif"))
                }
            }
        }
    }

    // MARK: - Amis

    func friends(_ id: UUID, quiet: Bool = false) async {
        guard connected(id), friendsState[id] != "loading" else { return }
        if quiet, friendsState[id] == "expired" { return }
        if quiet, let at = self[id]?.friendsAt, Date().timeIntervalSince(at) < 120 { return }
        // Une vérification peut être en cours : on attend son tour.
        for _ in 0..<100 where busy[id] != nil { try? await Task.sleep(for: .milliseconds(200)) }
        guard busy[id] == nil, !offline else { return }
        friendsState[id] = "loading"
        var page: URL?
        await job(id, "", quiet: true) { [self] in page = try await client(id)?.friendsPage() }
        guard let page else {
            if friendsState[id] == "loading" { friendsState[id] = "error" }
            return
        }
        do {
            let found = try await FriendsReader().read(page, known: self[id]?.friends ?? [])
            edit(id) {
                if !found.invite.isEmpty { $0.invite = found.invite }
                $0.friends = found.friends
                $0.friendsAt = Date()
            }
            friendsState[id] = nil
        } catch {
            friendsState[id] = "error"
        }
    }

    /// Adresse de la page officielle, pour gérer ses amis soi-même.
    func friendsPage(_ id: UUID) async -> URL? {
        var page: URL?
        for _ in 0..<50 where busy[id] != nil { try? await Task.sleep(for: .milliseconds(200)) }
        await job(id, "") { [self] in page = try await client(id)?.friendsPage() }
        return page
    }

    // MARK: - Rappels

    func press(_ kind: Reminder.Kind, _ id: UUID) {
        guard let account = self[id] else { return }
        let start = { [weak self] in
            self?.edit(id) {
                if kind == .entry { $0.entered = Date() } else { $0.drank = Date() }
            }
            Task {
                await Reminder.allow()
                self?.remind(id)
            }
        }
        let running = kind == .entry ? account.nextEntry() : account.nextDrink()
        guard running != nil else { return start() }
        question = Question(title: t("Recommencer le compte à partir de maintenant ?"), text: "", action: t("Recommencer")) { start() }
    }

    private func remind(_ id: UUID) {
        guard !offline, let account = self[id] else { return }
        Reminder.set(.entry, account, at: account.nextEntry(), several: accounts.count > 1)
        Reminder.set(.drink, account, at: account.nextDrink(), several: accounts.count > 1)
        Reminder.set(.end, account, at: account.endNotice, several: true)
    }

    // MARK: - Réglages d'un compte

    func rename(_ id: UUID, _ name: String) {
        let name = String(name.trimmingCharacters(in: .whitespacesAndNewlines).prefix(20))
        guard !name.isEmpty else { return }
        if accounts.contains(where: { $0.id != id && $0.title.caseInsensitiveCompare(name) == .orderedSame }) { return say(t("Un autre compte porte déjà ce nom."), good: false) }
        edit(id) { $0.label = name }
    }

    /// Change la date d'ajout, donc la date d'expiration.
    func restart(_ id: UUID, from date: Date) {
        edit(id) { $0.added = date }
        remind(id)
    }

    func move(from: IndexSet, to: Int) {
        accounts.move(fromOffsets: from, toOffset: to)
        persist()
    }

    func askRemove(_ id: UUID) {
        guard let account = self[id] else { return }
        question = Question(title: t("Supprimer {0} de cet iPhone ?", account.title),
                            text: t("Ton compte Basic-Fit n’est pas touché. Les liens déjà envoyés restent lisibles."),
                            action: t("Supprimer"), danger: true) { [weak self] in self?.remove(id) }
    }

    func remove(_ id: UUID) {
        if opened == id { opened = nil }
        accounts.removeAll { $0.id == id }
        clients[id]?.save = { _ in } // une action en cours ne doit pas réenregistrer sa connexion
        clients[id] = nil
        checked[id] = nil
        friendsState[id] = nil
        vault.forget(id)
        Reminder.clear(id)
        persist()
    }

    func askRenew(_ id: UUID) {
        question = Question(title: t("Renouveler ton accès QR ?"),
                            text: t("Tes anciens liens ne marcheront plus, sur le PC et sur la page web aussi. Basic-Fit limite le nombre de changements d’appareil : fais-le seulement si ton lien a fuité."),
                            action: t("Renouveler"), danger: true) { [weak self] in
            Task { await self?.renew(id) }
        }
    }

    /// Nouvel identifiant d'appareil. Si Basic-Fit ne le confirme pas, l'ancien est conservé.
    func renew(_ id: UUID) async {
        await job(id, t("Renouvellement")) { [self] in
            guard let old = client(id) else { return }
            _ = try await old.access()
            let device = Device.newDevice(), secure = Device.newSecure()
            let next = Client(tokens: old.tokens, device: device, secure: secure, session: session)
            next.save = { [vault] in vault.keep($0, for: id) }
            let done: Bool
            do { done = try await next.activate() } catch {
                clients[id] = nil // les jetons ont pu changer : on relit les derniers enregistrés
                throw error
            }
            clients[id] = nil
            guard done else { throw Problem.text("Basic-Fit n’a pas confirmé le nouvel appareil. L’ancien est conservé.") }
            edit(id) {
                $0.pass.device = device
                $0.secure = secure
                $0.key = Link.newKey()
                $0.qr = .active
            }
            say(t("Accès QR renouvelé"))
        }
    }
}

/// Fenêtre de connexion sécurisée d'iOS, sans mémoire : chaque compte repart de zéro.
@MainActor
final class WebLogin: NSObject, ASWebAuthenticationPresentationContextProviding {
    private var session: ASWebAuthenticationSession?

    func open(_ url: URL) async throws -> URL {
        defer { session = nil }
        return try await withCheckedThrowingContinuation { done in
            let next = ASWebAuthenticationSession(url: url, callbackURLScheme: "com.basicfit.trainingapp") { address, error in
                if let address { return done.resume(returning: address) }
                let stopped = (error as? ASWebAuthenticationSessionError)?.code == .canceledLogin
                done.resume(throwing: stopped ? Problem.cancelled : Problem.text("La page de connexion ne s’ouvre pas. Réessaie."))
            }
            next.prefersEphemeralWebBrowserSession = true
            next.presentationContextProvider = self
            session = next
            next.start()
        }
    }

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first ?? ASPresentationAnchor()
    }
}
