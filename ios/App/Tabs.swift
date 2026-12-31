import SwiftUI

struct Heading: View {
    var text: String
    var body: some View { Text(text).font(.heading).foregroundStyle(Color.ink).frame(maxWidth: .infinity, alignment: .leading).accessibilityAddTraits(.isHeader) }
}

struct VisitsTab: View {
    var account: Account

    var body: some View {
        let visits = account.pass.visits, today = Day.text(Date()), done = Set(visits.map(\.day)), weeks = Day.streak(done)
        Heading(text: t("Séances"))
        HStack(alignment: .top, spacing: 0) {
            figure(visits.filter { $0.day.hasPrefix(today.prefix(7)) }.count, t("ce mois-ci"))
            figure(weeks, weeks > 1 ? t("semaines d’affilée") : t("semaine d’affilée"))
            figure(visits.count, t("au total"))
        }
        .card()
        VStack(alignment: .leading, spacing: 12) {
            Text(t("16 dernières semaines")).font(.be(17, 690)).foregroundStyle(Color.ink)
            grid(done, today)
        }
        .card()
        VStack(alignment: .leading, spacing: 0) {
            Text(t("Dernières visites")).font(.be(17, 690)).foregroundStyle(Color.ink).padding(.bottom, 6)
            if visits.isEmpty {
                Text(t("Ta première séance apparaîtra ici.")).font(.be(15)).foregroundStyle(Color.mute)
            }
            ForEach(Array(visits.prefix(30).enumerated()), id: \.offset) { i, visit in
                if i > 0 { Color.line.frame(height: 1) }
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(Day.date(visit.day).map { Words.day($0) } ?? visit.day).font(.be(16, 590)).foregroundStyle(Color.ink)
                        Text(visit.club.isEmpty ? t("Club non précisé") : visit.club).font(.be(14)).foregroundStyle(Color.mute)
                    }
                    Spacer()
                    Text(visit.hour).font(.be(16, 560)).monospacedDigit().foregroundStyle(Color.ink)
                }
                .padding(.vertical, 11).accessibilityElement(children: .combine)
            }
        }
        .card()
        if let at = account.updatedAt {
            Text(t("Actualisé le {0}", Words.moment(at))).font(.be(13)).foregroundStyle(Color.mute)
        }
    }

    private func figure(_ number: Int, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(String(number)).font(.be(32, 760, wide: 115)).foregroundStyle(Color.ink)
            Text(text).font(.be(14)).foregroundStyle(Color.mute)
        }
        .frame(maxWidth: .infinity, alignment: .leading).accessibilityElement(children: .combine)
    }

    private func grid(_ done: Set<String>, _ today: String) -> some View {
        let c = Day.calendar, monday = c.dateInterval(of: .weekOfYear, for: Date())!.start
        return HStack(spacing: 4) {
            ForEach(0..<16, id: \.self) { week in
                VStack(spacing: 4) {
                    ForEach(0..<7, id: \.self) { day in
                        let key = Day.text(c.date(byAdding: .day, value: (week - 15) * 7 + day, to: monday)!)
                        RoundedRectangle(cornerRadius: 4).fill(done.contains(key) ? Color.brand : .cell)
                            .overlay { if key == today { RoundedRectangle(cornerRadius: 4).strokeBorder(Color.ink, lineWidth: 1.5) } }
                            .opacity(key > today ? 0.35 : 1).aspectRatio(1, contentMode: .fit)
                    }
                }
            }
        }
        .accessibilityHidden(true)
    }
}

struct Page: Identifiable {
    let url: URL
    var id: String { url.absoluteString }
}

struct FriendsTab: View {
    var account: Account
    @Environment(Store.self) private var store
    @State private var manage: Page?
    @State private var friend: Page?
    @State private var opening = false

    var body: some View {
        let state = store.friendsState[account.id]
        Heading(text: t("Amis"))
        if !store.connected(account.id) {
            VStack(alignment: .leading, spacing: 10) {
                Text(t("Connecte ce compte")).font(.be(18, 690)).foregroundStyle(Color.ink)
                Text(t("Il vient d’un lien : son QR marche, mais Basic-Fit demande une connexion pour voir les amis. Ton QR ne changera pas.")).font(.be(15)).foregroundStyle(Color.mute)
                Button(t("Se connecter à Basic-Fit")) { Task { await store.signIn(account.id) } }.buttonStyle(.wideMain)
            }
            .card()
        } else {
            status(state)
            if let invite = URL(string: account.invite), !account.invite.isEmpty {
                ShareLink(item: invite) { Label(t("Inviter un ami"), systemImage: "square.and.arrow.up") }.buttonStyle(.wideMain)
            }
            VStack(alignment: .leading, spacing: 0) {
                if account.friends.isEmpty {
                    Text(state == "loading" ? t("Lecture de ta liste") : t("Personne pour l’instant")).font(.be(17, 690)).foregroundStyle(Color.ink)
                    Text(t("Envoie ton invitation : ton pote apparaîtra ici dès son inscription.")).font(.be(15)).foregroundStyle(Color.mute).padding(.top, 6)
                }
                ForEach(Array(account.friends.enumerated()), id: \.element.id) { i, person in
                    if i > 0 { Color.line.frame(height: 1) }
                    row(person)
                }
            }
            .card()
            VStack(alignment: .leading, spacing: 8) {
                Text(t("Comment ça marche")).font(.be(17, 690)).foregroundStyle(Color.ink)
                Text(t("Ton ami s’inscrit avec ton invitation. Tu entres en premier, puis il scanne son QR dans les 15 minutes.")).font(.be(15)).foregroundStyle(Color.mute)
            }
            .card()
            Button(t("Gérer ou supprimer un ami")) {
                Task {
                    opening = true
                    if let url = await store.friendsPage(account.id) { manage = Page(url: url) }
                    opening = false
                }
            }
            .buttonStyle(.widePlain).disabled(opening)
            .sheet(item: $manage, onDismiss: { Task { await store.friends(account.id) } }) { WebSheet(title: t("Amis"), page: $0) }
            .sheet(item: $friend) { WebSheet(title: t("QR de ton ami"), page: $0) }
        }
    }

    private func row(_ person: Friend) -> some View {
        HStack(spacing: 12) {
            Face(name: person.name, size: 42)
            VStack(alignment: .leading, spacing: 2) {
                Text(person.name).font(.be(16, 610)).foregroundStyle(Color.ink)
                Text(person.link.isEmpty ? t("Inscrit, QR en attente") : t("Peut entrer avec toi")).font(.be(14)).foregroundStyle(Color.mute)
            }
            Spacer(minLength: 4)
            if let url = URL(string: person.link), !person.link.isEmpty {
                Round(icon: "qrcode", label: t("Voir le QR de {0}", person.name)) { friend = Page(url: url) }
                ShareLink(item: url) {
                    Image(systemName: "square.and.arrow.up").font(.system(size: 17, weight: .semibold)).foregroundStyle(Color.ink).frame(width: 44, height: 44)
                }
                .accessibilityLabel(t("Envoyer son QR à {0}", person.name))
            }
        }
        .padding(.vertical, 9)
    }

    @ViewBuilder private func status(_ state: String?) -> some View {
        HStack(spacing: 8) {
            switch state {
            case "loading":
                ProgressView()
                Text(t("Mise à jour de la liste"))
            case "expired":
                Text(t("Session expirée")).foregroundStyle(Color.bad)
                Spacer()
                Button(t("Se reconnecter")) { Task { await store.signIn(account.id) } }.buttonStyle(.plainBox)
            case "error":
                Text(t("Liste non mise à jour")).foregroundStyle(Color.bad)
                Spacer()
                Button(t("Réessayer")) { Task { await store.friends(account.id) } }.buttonStyle(.plainBox)
            default:
                if let at = account.friendsAt { Text(t("À jour, vérifié le {0}", Words.moment(at))) }
            }
        }
        .font(.be(15)).foregroundStyle(Color.mute).frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct WebSheet: View {
    var title: String
    var page: Page
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text(title).font(.be(19, 700)).foregroundStyle(Color.ink)
                Spacer()
                Round(icon: "xmark", label: t("Fermer")) { dismiss() }
            }
            .padding(16)
            WebPage(url: page.url).ignoresSafeArea(edges: .bottom)
        }
        .background(Color.back)
    }
}

struct AccountTab: View {
    var account: Account
    @Environment(Store.self) private var store
    @State private var name = ""
    @State private var share = false
    @FocusState private var typing: Bool

    var body: some View {
        Heading(text: t("Compte"))
        VStack(alignment: .leading, spacing: 12) {
            Text(t("Nom affiché")).font(.be(15, 600)).foregroundStyle(Color.ink)
            TextField(account.title, text: $name).font(.be(17)).focused($typing).submitLabel(.done).foregroundStyle(Color.ink)
                .padding(.horizontal, 14).frame(height: 46).background(Color.back, in: .rect(cornerRadius: 14, style: .continuous))
                .onAppear { name = account.title }.onSubmit { typing = false }
                .onChange(of: typing) { if !typing { store.rename(account.id, name); name = store[account.id]?.title ?? name } }
            fact(t("Formule"), account.pass.plan)
            fact(t("Club"), account.pass.club)
            fact(t("Carte"), account.pass.card)
            fact(t("Abonné depuis"), Day.date(account.pass.since).map { Words.day($0) } ?? "")
        }
        .card()
        Life(account: account)
        VStack(alignment: .leading, spacing: 12) {
            DatePicker(t("Ajouté le"), selection: Binding(get: { account.added }, set: { store.restart(account.id, from: $0) }),
                       in: ...Date(), displayedComponents: .date).font(.be(16, 590)).foregroundStyle(Color.ink)
            Text(t("Un compte dure 4 semaines à partir de cette date.")).font(.be(14)).foregroundStyle(Color.mute)
            Button(t("Repartir pour 4 semaines")) { store.restart(account.id, from: Date()) }.buttonStyle(.widePlain)
        }
        .card()
        VStack(alignment: .leading, spacing: 12) {
            Text(store.connected(account.id) ? t("Connecté à Basic-Fit") : account.source == nil ? t("Importé d’un lien") : t("Importé, suit ton PC"))
                .font(.be(17, 690)).foregroundStyle(Color.ink)
            if !store.connected(account.id) {
                Text(t("Connecte-le pour avoir les amis et les séances depuis ton iPhone. Ton QR ne changera pas.")).font(.be(15)).foregroundStyle(Color.mute)
            }
            Button(store.connected(account.id) ? t("Se reconnecter") : t("Se connecter à Basic-Fit")) { Task { await store.signIn(account.id) } }.buttonStyle(.widePlain)
            SwiftUI.Link(destination: URL(string: "https://my.basic-fit.com/")!) { Label(t("Ouvrir Mon Basic-Fit"), systemImage: "arrow.up.right") }.buttonStyle(.widePlain)
            if account.hasCode { Button(t("Ouvrir sur un autre appareil")) { share = true }.buttonStyle(.widePlain) }
        }
        .card().sheet(isPresented: $share) { ShareSheet(account: account) }
        VStack(spacing: 10) {
            if store.connected(account.id) { Button(t("Renouveler l’accès QR")) { store.askRenew(account.id) }.buttonStyle(.widePlain) }
            Button { store.askRemove(account.id) } label: { Text(t("Supprimer ce compte")).frame(maxWidth: .infinity) }.buttonStyle(.bad)
        }
    }

    @ViewBuilder private func fact(_ label: String, _ value: String) -> some View {
        if !value.isEmpty {
            HStack(alignment: .firstTextBaseline) {
                Text(label).foregroundStyle(Color.mute)
                Spacer()
                Text(value).foregroundStyle(Color.ink).multilineTextAlignment(.trailing).textSelection(.enabled)
            }
            .font(.be(15))
        }
    }
}

struct ShareSheet: View {
    var account: Account
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text(t("Sur un autre appareil")).font(.heading).foregroundStyle(Color.ink)
                    Spacer()
                    Round(icon: "xmark", label: t("Fermer")) { dismiss() }
                }
                Text(t("Scanne ce code avec l’autre téléphone. Ce code et ce lien ouvrent ton compte : ne les montre à personne d’autre.")).font(.be(15)).foregroundStyle(Color.mute)
                if let small = Link.make(account, limit: 1000) {
                    Code(text: small, level: "L").padding(14).background(.white, in: .rect(cornerRadius: 22, style: .continuous)).accessibilityLabel(t("Code à scanner"))
                }
                if let link = Link.make(account) {
                    Button(t("Copier le lien")) {
                        UIPasteboard.general.setItems([["public.utf8-plain-text": link]], options: [.localOnly: false, .expirationDate: Date().addingTimeInterval(600)])
                        dismiss()
                        store.say(t("Lien copié pour 10 minutes"))
                    }
                    .buttonStyle(.widePlain)
                }
            }
            .padding(20)
        }
        .background(Color.back)
    }
}

struct SettingsView: View {
    @AppStorage("langue") private var lang = ""
    @AppStorage("theme") private var theme = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text(t("Réglages")).font(.heading).foregroundStyle(Color.ink)
                    Spacer()
                    Round(icon: "xmark", label: t("Fermer")) { dismiss() }
                }
                VStack(alignment: .leading, spacing: 14) {
                    Text(t("Apparence")).font(.be(16, 650))
                    Picker(t("Apparence"), selection: $theme) {
                        Text(t("Auto")).tag("")
                        Text(t("Clair")).tag("light")
                        Text(t("Sombre")).tag("dark")
                    }
                    Text(t("Langue")).font(.be(16, 650))
                    Picker(t("Langue"), selection: $lang) {
                        Text(t("Auto")).tag("")
                        Text(verbatim: "Français").tag("fr")
                        Text(verbatim: "English").tag("en")
                    }
                }
                .pickerStyle(.segmented).foregroundStyle(Color.ink).card()
                VStack(alignment: .leading, spacing: 8) {
                    Text(t("Confidentialité")).font(.be(16, 650)).foregroundStyle(Color.ink)
                    Text(t("Tes comptes restent sur cet iPhone. L’application parle directement à Basic-Fit, et à GitHub seulement si un compte suit ton PC.")).font(.be(15)).foregroundStyle(Color.mute)
                }
                .card()
                SwiftUI.Link(destination: URL(string: "https://github.com/justr4mzi/basic-easy")!) { Label(t("Voir le projet sur GitHub"), systemImage: "arrow.up.right") }.buttonStyle(.widePlain)
                Text(t("Version {0} · Projet indépendant, sans lien avec Basic-Fit.", Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "")).font(.be(13)).foregroundStyle(Color.mute)
            }
            .padding(20)
        }
        .background(Color.back)
    }
}
