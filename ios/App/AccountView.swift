import SwiftUI

struct AccountView: View {
    enum Tab: String, CaseIterable {
        case code, visits, friends, settings
        var icon: String { ["code": "qrcode", "visits": "chart.bar", "friends": "person.2", "settings": "person.crop.circle"][rawValue]! }
        var title: String {
            switch self {
            case .code: t("Mon QR")
            case .visits: t("Séances")
            case .friends: t("Amis")
            case .settings: t("Compte")
            }
        }
    }

    let id: UUID
    @Environment(Store.self) private var store
    @Environment(\.scenePhase) private var phase
    @State private var tab = Tab.code

    var body: some View {
        if let account = store[id] {
            VStack(spacing: 0) {
                TopBar {
                    Round(icon: "chevron.left", label: t("Tous les comptes")) { store.opened = nil }
                    Text(account.title).font(.be(20, 730, wide: 112)).foregroundStyle(Color.ink).lineLimit(1)
                } right: {
                    if store.busy[id] != nil { ProgressView().accessibilityLabel(t("En cours")) }
                }
                ScrollView {
                    VStack(spacing: 14) {
                        switch tab {
                        case .code: CodeTab(account: account)
                        case .visits: VisitsTab(account: account)
                        case .friends: FriendsTab(account: account)
                        case .settings: AccountTab(account: account)
                        }
                    }
                    .padding(.horizontal, 20).padding(.top, 6).padding(.bottom, 24)
                }
                .id(tab).scrollDismissesKeyboard(.interactively)
                .refreshable { if tab == .friends { await store.friends(id) } else { await store.refresh(id) } }
                bar
            }
            .simultaneousGesture(DragGesture(minimumDistance: 30).onEnded { // retour en glissant depuis le bord gauche
                if $0.startLocation.x < 28, $0.translation.width > 80 { store.opened = nil }
            })
            .task(id: phase) { // à l'ouverture, puis tant que l'écran reste affiché
                guard phase == .active else { return }
                await store.check(id, every: 60)
                await store.friends(id, quiet: true)
                while !Task.isCancelled {
                    try? await Task.sleep(for: .seconds(180))
                    if !Task.isCancelled { await store.check(id, every: 120) }
                }
            }
        }
    }

    private var bar: some View {
        HStack(spacing: 0) {
            ForEach(Tab.allCases, id: \.self) { item in
                Button { tab = item } label: {
                    VStack(spacing: 4) {
                        Image(systemName: item.icon).font(.system(size: 20, weight: .medium)).frame(height: 24)
                        Text(item.title).font(.system(size: 11, weight: .semibold))
                    }
                    .foregroundStyle(tab == item ? Color.accent : .mute).frame(maxWidth: .infinity).padding(.top, 9).padding(.bottom, 4).contentShape(.rect)
                }
                .buttonStyle(.plain).accessibilityAddTraits(tab == item ? .isSelected : [])
            }
        }
        .background { Color.card.ignoresSafeArea() }
        .overlay(alignment: .top) { Color.line.frame(height: 1) }
    }
}

struct CodeTab: View {
    var account: Account
    @Environment(Store.self) private var store
    @State private var full = false

    var body: some View {
        if account.hasCode {
            if account.qr == .lost || account.qr == .pending {
                VStack(alignment: .leading, spacing: 10) {
                    Text(t("Ton QR n’est plus actif")).font(.be(17, 690)).foregroundStyle(Color.bad)
                    Text(t("Le portique risque de le refuser.")).font(.be(15)).foregroundStyle(Color.mute)
                    Button(t("Réactiver")) { store.askTakeOver(account.id) }.buttonStyle(.main)
                }
                .card()
            }
            Button { full = true } label: {
                VStack(spacing: 12) {
                    LiveCode(account: account)
                    HStack(spacing: 6) {
                        if account.qr == .active { Circle().fill(Color.good).frame(width: 8, height: 8); Text(t("QR actif")) }
                        Text(t("Carte {0}", account.pass.card)).lineLimit(1).minimumScaleFactor(0.7)
                    }
                    .font(.be(14, 560)).foregroundStyle(Color(0x555555, 0x555555))
                }
                .padding(18).frame(maxWidth: .infinity).background(.white, in: .rect(cornerRadius: 26, style: .continuous))
                .overlay { RoundedRectangle(cornerRadius: 26, style: .continuous).strokeBorder(Color.line, lineWidth: 1) }
            }
            .buttonStyle(.plain).accessibilityLabel(t("Mon QR d’entrée")).accessibilityHint(t("Touche pour l’afficher en plein écran"))
            .modifier(Bright()).fullScreenCover(isPresented: $full) { FullCode(account: account) }
            TimelineView(.periodic(from: .now, by: 5)) { now in
                VStack(alignment: .leading, spacing: 12) {
                    Text(t("Après ton passage")).font(.be(17, 690)).foregroundStyle(Color.ink)
                    pause(.entry, "figure.walk", t("Je suis entré"), "Prochaine entrée à {0}", account.nextEntry(now: now.date))
                    pause(.drink, "drop", t("Gourde remplie"), "Prochaine gourde à {0}", account.nextDrink(now: now.date))
                    Text(t("Ton iPhone te prévient quand tu peux rescanner.")).font(.be(14)).foregroundStyle(Color.mute)
                }
                .card()
            }
            Life(account: account)
        } else {
            VStack(alignment: .leading, spacing: 10) {
                Text(t("Ton QR n’est pas encore prêt")).font(.be(18, 690)).foregroundStyle(Color.ink)
                Text(t("Actualise ton compte pour le récupérer.")).font(.be(15)).foregroundStyle(Color.mute)
                Button(t("Actualiser")) { Task { await store.refresh(account.id) } }.buttonStyle(.main)
            }
            .card()
        }
    }

    private func pause(_ kind: Reminder.Kind, _ icon: String, _ label: String, _ active: String, _ end: Date?) -> some View {
        Button { store.press(kind, account.id) } label: {
            Label(end.map { t(active, Words.hour($0)) } ?? label, systemImage: icon).font(.be(16, end == nil ? 570 : 680))
                .foregroundStyle(end == nil ? Color.ink : .accent).frame(maxWidth: .infinity, minHeight: 48)
                .background(end == nil ? Color.back : .tint, in: .rect(cornerRadius: 14, style: .continuous))
        }
        .buttonStyle(.plain)
    }
}

/// Temps restant sur les 4 semaines du compte.
struct Life: View {
    var account: Account

    var body: some View {
        TimelineView(.everyMinute) { now in
            let left = account.daysLeft(now: now.date), low = left <= 3
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(account.lifetime(now: now.date)).font(.be(17, 690)).foregroundStyle(low ? Color.bad : .ink)
                    Spacer()
                    Text(t("Ajouté le {0}", Words.day(account.added))).font(.be(14)).foregroundStyle(Color.mute)
                }
                GeometryReader { box in
                    Capsule().fill(Color.cell)
                    Capsule().fill(low ? Color.bad : .brand)
                        .frame(width: box.size.width * CGFloat(min(max(left, 0), Account.days)) / CGFloat(Account.days))
                }
                .frame(height: 6)
            }
            .card().accessibilityElement(children: .combine)
        }
    }
}

struct LiveCode: View {
    var account: Account
    @State private var guid = Entry.guid()

    var body: some View {
        TimelineView(.periodic(from: .now, by: 5)) { now in
            VStack(spacing: 12) {
                Code(text: Entry.code(card: account.pass.card, device: account.pass.device, guid: guid)).accessibilityIdentifier("code")
                Shrink().id(now.date)
            }
        }
    }

    /// Barre qui se vide jusqu'au code suivant.
    private struct Shrink: View {
        @State private var full = true

        var body: some View {
            Capsule().fill(Color.black.opacity(0.08)).frame(height: 5)
                .overlay { Capsule().fill(Color.brand).scaleEffect(x: full ? 1 : 0, anchor: .leading) }.clipShape(.capsule)
                .onAppear { withAnimation(.linear(duration: 5)) { full = false } }.accessibilityHidden(true)
        }
    }
}

struct FullCode: View {
    var account: Account
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 24) {
            Spacer()
            Text(account.title).font(.be(26, 740, wide: 115)).foregroundStyle(.black)
            LiveCode(account: account)
            Spacer()
            Button(t("Fermer")) { dismiss() }.buttonStyle(.plainBox).environment(\.colorScheme, .light)
        }
        .padding(20).frame(maxWidth: .infinity, maxHeight: .infinity).background(.white).contentShape(.rect)
        .onTapGesture { dismiss() }.modifier(Bright()).statusBarHidden()
    }
}

/// Luminosité au maximum et écran toujours allumé tant que le QR est visible.
struct Bright: ViewModifier {
    @Environment(\.scenePhase) private var phase
    @MainActor private static var before: CGFloat?
    @MainActor private static var users = 0

    func body(content: Content) -> some View {
        content.onAppear { Self.users += 1; Self.update(true) }
            .onDisappear { Self.users -= 1; Self.update(true) }
            .onChange(of: phase) { Self.update(phase == .active) }
    }

    @MainActor private static func update(_ active: Bool) {
        guard let screen = UIApplication.shared.connectedScenes.compactMap({ ($0 as? UIWindowScene)?.screen }).first else { return }
        let on = active && users > 0
        UIApplication.shared.isIdleTimerDisabled = on
        if on, before == nil {
            before = screen.brightness
            screen.brightness = 1
        } else if !on, let old = before {
            screen.brightness = old
            before = nil
        }
    }
}
