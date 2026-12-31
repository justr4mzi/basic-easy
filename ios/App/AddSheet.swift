import AVFoundation
import SwiftUI

struct AddSheet: View {
    @Environment(Store.self) private var store
    @State private var scanning = false
    @State private var link = ""
    @State private var working = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text(t("Ajouter un compte")).font(.heading).foregroundStyle(Color.ink)
                    Spacer()
                    Round(icon: "xmark", label: t("Fermer")) { store.adding = false }
                }
                VStack(alignment: .leading, spacing: 10) {
                    Text(t("Déjà sur ton PC ?")).font(.be(18, 690))
                    Text(t("Dans Basic Easy sur le PC, ouvre Téléphone et scanne le code. Ton QR reste le même, et il marche sur les deux.")).font(.be(15)).foregroundStyle(Color.mute)
                    Button(t("Scanner le code du PC"), systemImage: "qrcode.viewfinder") { scan() }.buttonStyle(.widePlain)
                    HStack {
                        SecureField(t("Ou colle ton lien privé"), text: $link).font(.be(16)).textContentType(.none).autocorrectionDisabled()
                            .textInputAutocapitalization(.never).padding(.horizontal, 14).frame(height: 46)
                            .background(Color.back, in: .rect(cornerRadius: 14, style: .continuous)).accessibilityIdentifier("lien")
                        Button(t("Importer")) { bring(link) }.buttonStyle(.plainBox).disabled(link.isEmpty || working)
                    }
                }
                .foregroundStyle(Color.ink).card()
                VStack(alignment: .leading, spacing: 10) {
                    Text(t("Avec ton e-mail et ton mot de passe")).font(.be(18, 690))
                    Text(t("Tu te connectes sur la page officielle de Basic-Fit. Basic Easy ne voit jamais ton mot de passe.")).font(.be(15)).foregroundStyle(Color.mute)
                    Button {
                        Task { working = true; await store.signIn(); working = false }
                    } label: {
                        if working { ProgressView().tint(Color.onBrand) } else { Text(t("Se connecter à Basic-Fit")) }
                    }
                    .buttonStyle(.wideMain).disabled(working)
                    Text(t("Un compte a un seul QR actif à la fois : celui de l’appli officielle s’arrêtera. Ajoute seulement ton compte, ou celui de quelqu’un qui est d’accord.")).font(.be(13)).foregroundStyle(Color.mute)
                }
                .foregroundStyle(Color.ink).card()
            }
            .padding(20)
        }
        .background(Color.back).interactiveDismissDisabled(working).overlay(alignment: .bottom) { ToastView() }
        .fullScreenCover(isPresented: $scanning) {
            Scanner { text in
                scanning = false
                bring(text)
            }
            .ignoresSafeArea()
            .overlay(alignment: .bottom) {
                VStack(spacing: 16) {
                    Text(t("Vise le code affiché dans Téléphone, sur ton PC")).font(.be(17, 600)).foregroundStyle(.white).multilineTextAlignment(.center)
                    Button(t("Annuler")) { scanning = false }.buttonStyle(.plainBox)
                }
                .padding(24)
            }
        }
    }

    private func bring(_ text: String) {
        Task {
            working = true
            await store.bring(text)
            working = false
            link = ""
        }
    }

    private func scan() {
        Task {
            if await AVCaptureDevice.requestAccess(for: .video) { scanning = true } else {
                store.say(t("Autorise l’appareil photo dans Réglages, ou colle ton lien."), good: false)
            }
        }
    }
}
