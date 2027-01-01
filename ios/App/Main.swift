import SwiftUI

@main
struct BasicEasyApp: App {
    @State private var store: Store
    @AppStorage("langue") private var lang = ""
    @AppStorage("theme") private var theme = ""
    @Environment(\.scenePhase) private var phase

    init() {
        UNUserNotificationCenter.current().delegate = Notices.shared
        #if DEBUG
        _store = State(initialValue: Demo.wanted ? Demo.store() : Store())
        #else
        _store = State(initialValue: Store())
        #endif
        let store = _store.wrappedValue
        Notices.shared.open = { id in if store[id] != nil { store.opened = id } }
    }

    var body: some Scene {
        WindowGroup {
            Root().environment(store).id(lang)
                .preferredColorScheme(theme == "dark" ? .dark : theme == "light" ? .light : nil)
                .environment(\.locale, Locale(identifier: Words.locale)).tint(Color.accent)
                .onOpenURL { address in
                    store.question = Question(title: t("Importer ce compte ?"), text: t("Un lien demande à ajouter un compte dans Basic Easy."),
                                              action: t("Importer")) { Task { await store.bring(address.absoluteString) } }
                }
                .onChange(of: phase) { old, _ in
                    if phase == .background { store.leave() } else if old == .background { store.comeBack() }
                    if phase == .active, let id = store.opened { Task { await store.check(id, every: 60) } }
                }
        }
    }
}

struct Root: View {
    @Environment(Store.self) private var store

    var body: some View {
        @Bindable var store = store
        ZStack {
            Color.back.ignoresSafeArea()
            if let id = store.opened, store[id] != nil {
                AccountView(id: id).id(id).transition(.move(edge: .trailing))
            } else if store.accounts.isEmpty {
                Welcome().transition(.opacity)
            } else {
                Accounts().transition(.move(edge: .leading))
            }
        }
        .animation(.snappy(duration: 0.28), value: store.opened)
        .overlay(alignment: .bottom) { ToastView() }
        .sheet(isPresented: $store.adding) { AddSheet().modifier(Asking()) }
        .modifier(Asking(active: !store.adding))
    }
}

/// Affiche les questions par-dessus l'écran visible, feuille ouverte ou non.
struct Asking: ViewModifier {
    @Environment(Store.self) private var store
    var active = true

    func body(content: Content) -> some View {
        content.alert(store.question?.title ?? "", isPresented: Binding(get: { active && store.question != nil }, set: { if !$0 { store.question = nil } }),
                      presenting: store.question) { ask in
            Button(ask.action, role: ask.danger ? .destructive : nil) { ask.run() }
            Button(t("Annuler"), role: .cancel) {}
        } message: { ask in
            if !ask.text.isEmpty { Text(ask.text) }
        }
    }
}

struct ToastView: View {
    @Environment(Store.self) private var store

    var body: some View {
        ZStack {
            if let toast = store.toast {
                Label(toast.text, systemImage: toast.good ? "checkmark" : "exclamationmark.triangle").font(.be(15, 560))
                    .foregroundStyle(Color.back).padding(.horizontal, 18).padding(.vertical, 13)
                    .background(Color.ink, in: .rect(cornerRadius: 16, style: .continuous))
                    .padding(.horizontal, 20).padding(.bottom, 84).transition(.move(edge: .bottom).combined(with: .opacity))
                    .onTapGesture { store.toast = nil }
                    .task(id: toast.id) {
                        UIAccessibility.post(notification: .announcement, argument: toast.text)
                        try? await Task.sleep(for: .seconds(toast.good ? 2.5 : 5))
                        if !Task.isCancelled { store.toast = nil }
                    }
            }
        }
        .animation(.snappy, value: store.toast)
    }
}

struct Welcome: View {
    @Environment(Store.self) private var store

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Image("Wordmark").resizable().scaledToFit().frame(height: 30).accessibilityLabel("Basic Easy")
            Spacer()
            Text(t("Tous tes QR Basic-Fit au même endroit")).font(.be(34, 760, wide: 115)).foregroundStyle(Color.ink)
            Text(t("Ajoute ton compte, ouvre-le, scanne. Ton QR marche même sans réseau.")).font(.be(17)).foregroundStyle(Color.mute)
            Spacer()
            Button(t("Ajouter un compte")) { store.adding = true }.buttonStyle(.wideMain)
            Text(t("Projet indépendant, sans lien avec Basic-Fit.")).font(.be(13)).foregroundStyle(Color.mute).frame(maxWidth: .infinity)
        }
        .padding(24)
    }
}

struct Accounts: View {
    @Environment(Store.self) private var store
    @Environment(\.scenePhase) private var phase
    @State private var settings = false
    @State private var renaming: UUID?
    @State private var name = ""

    var body: some View {
        VStack(spacing: 0) {
            TopBar {
                Image("Wordmark").resizable().scaledToFit().frame(height: 25).accessibilityLabel("Basic Easy")
            } right: {
                Round(icon: "gearshape", label: t("Réglages")) { settings = true }
                Round(icon: "plus", label: t("Ajouter un compte")) { store.adding = true }
            }
            List {
                ForEach(store.accounts) { account in
                    Button { store.opened = account.id } label: { row(account) }.buttonStyle(.plain)
                        .listRowInsets(EdgeInsets(top: 5, leading: 20, bottom: 5, trailing: 20))
                        .listRowSeparator(.hidden).listRowBackground(Color.clear)
                        .contextMenu {
                            Button(t("Renommer"), systemImage: "pencil") {
                                name = account.title
                                renaming = account.id
                            }
                            Button(t("Supprimer"), systemImage: "trash", role: .destructive) { store.askRemove(account.id) }
                        }
                }
                .onMove { store.move(from: $0, to: $1) }
            }
            .listStyle(.plain).scrollContentBackground(.hidden)
        }
        .sheet(isPresented: $settings) { SettingsView() }
        .alert(t("Renommer"), isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } }), presenting: renaming) { id in
            TextField(t("Nom affiché"), text: $name)
            Button(t("Enregistrer")) { store.rename(id, name) }
            Button(t("Annuler"), role: .cancel) {}
        }
        .task(id: phase) { if phase == .active { await store.checkAll() } }
    }

    private func row(_ account: Account) -> some View {
        TimelineView(.everyMinute) { now in
            HStack(spacing: 14) {
                Face(name: account.title, size: 48)
                VStack(alignment: .leading, spacing: 3) {
                    Text(account.title).font(.be(19, 700, wide: 108)).foregroundStyle(Color.ink)
                    Text([account.pass.plan, account.pass.club].filter { !$0.isEmpty }.joined(separator: " · "))
                        .font(.be(14)).foregroundStyle(Color.mute).lineLimit(1)
                    Text(account.lifetime(now: now.date)).font(.be(14, 600)).foregroundStyle(account.daysLeft(now: now.date) <= 3 ? Color.bad : .mute)
                    if account.qr == .lost {
                        Text(t("QR inactif")).font(.be(14, 600)).foregroundStyle(Color.bad)
                    } else if let next = account.nextEntry(now: now.date) {
                        Text(t("Prochaine entrée à {0}", Words.hour(next))).font(.be(14, 600)).foregroundStyle(Color.accent)
                    }
                }
                Spacer(minLength: 4)
                Image(systemName: "qrcode").font(.system(size: 24)).foregroundStyle(Color.ink)
            }
            .card(16).contentShape(.rect)
        }
    }
}
