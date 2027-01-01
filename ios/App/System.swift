import AVFoundation
import Security
import SwiftUI
import UserNotifications

/// Comptes enregistrés sur l'iPhone : les données dans un fichier chiffré par iOS, les jetons de connexion dans le trousseau.
final class Vault: @unchecked Sendable {
    private let file: URL
    private let service: String

    init(folder: URL = .applicationSupportDirectory, service: String = "basiceasy") {
        file = folder.appending(path: "comptes.json")
        self.service = service
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: file.path) { // le trousseau survit à une désinstallation
            SecItemDelete([kSecClass: kSecClassGenericPassword, kSecAttrService: service] as CFDictionary)
        }
    }

    func load() throws -> [Account] {
        guard FileManager.default.fileExists(atPath: file.path) else { return [] }
        let data = try Data(contentsOf: file)
        do { return try JSONDecoder().decode([Account].self, from: data) } catch {
            let aside = file.deletingLastPathComponent().appending(path: "comptes-illisibles.json")
            try? FileManager.default.removeItem(at: aside)
            try? FileManager.default.moveItem(at: file, to: aside)
            throw error
        }
    }

    func save(_ accounts: [Account]) throws {
        try JSONEncoder().encode(accounts).write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        var plain = URLResourceValues()
        plain.isExcludedFromBackup = true
        var url = file
        try? url.setResourceValues(plain)
    }

    private func query(_ id: UUID) -> [CFString: Any] {
        [kSecClass: kSecClassGenericPassword, kSecAttrService: service, kSecAttrAccount: id.uuidString]
    }

    func tokens(_ id: UUID) -> Tokens? {
        var found: CFTypeRef?
        let ask = query(id).merging([kSecReturnData: true]) { $1 }
        guard SecItemCopyMatching(ask as CFDictionary, &found) == errSecSuccess, let data = found as? Data else { return nil }
        return try? JSONDecoder().decode(Tokens.self, from: data)
    }

    func keep(_ tokens: Tokens, for id: UUID) {
        guard let data = try? JSONEncoder().encode(tokens) else { return }
        let values: [CFString: Any] = [kSecValueData: data, kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        if SecItemUpdate(query(id) as CFDictionary, values as CFDictionary) == errSecItemNotFound {
            SecItemAdd(query(id).merging(values) { $1 } as CFDictionary, nil)
        }
    }

    func forget(_ id: UUID) { SecItemDelete(query(id) as CFDictionary) }
}

/// Notifications de l'iPhone, programmées sur place : aucun serveur.
enum Reminder {
    enum Kind: String, CaseIterable { case entry, drink, end }

    @MainActor static func allow() async {
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
    }

    @MainActor static func set(_ kind: Kind, _ account: Account, at date: Date?, several: Bool) {
        let center = UNUserNotificationCenter.current(), id = kind.rawValue + account.id.uuidString
        center.removePendingNotificationRequests(withIdentifiers: [id])
        guard let date, date.timeIntervalSinceNow > 1 else { return }
        let note = UNMutableNotificationContent()
        note.title = switch kind {
        case .entry: t("Tu peux rentrer à nouveau")
        case .drink: t("Tu peux reprendre une gourde")
        case .end: t("Ce compte expire dans 3 jours")
        }
        if several { note.body = account.title }
        note.sound = .default
        center.add(UNNotificationRequest(identifier: id, content: note,
                                         trigger: UNTimeIntervalNotificationTrigger(timeInterval: date.timeIntervalSinceNow, repeats: false)))
    }

    static func clear(_ id: UUID) {
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: Kind.allCases.map { $0.rawValue + id.uuidString })
    }
}

/// Montre aussi les rappels quand l'application est ouverte.
final class Notices: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notices()

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }

    /// Toucher un rappel ouvre directement le bon compte.
    @MainActor var open: (UUID) -> Void = { _ in }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        guard let id = UUID(uuidString: String(response.notification.request.identifier.suffix(36))) else { return }
        await open(id)
    }
}

/// Appareil photo qui lit le code affiché par BasicEasy.exe.
struct Scanner: UIViewControllerRepresentable {
    var found: (String) -> Void

    func makeUIViewController(context: Context) -> Camera {
        let camera = Camera()
        camera.found = found
        return camera
    }

    func updateUIViewController(_ camera: Camera, context: Context) {}

    final class Camera: UIViewController, @preconcurrency AVCaptureMetadataOutputObjectsDelegate {
        var found: (String) -> Void = { _ in }
        private let session = AVCaptureSession()
        private let queue = DispatchQueue(label: "camera")
        private var layer: AVCaptureVideoPreviewLayer?

        override func viewDidLoad() {
            super.viewDidLoad()
            view.backgroundColor = .black
            guard let device = AVCaptureDevice.default(for: .video), let input = try? AVCaptureDeviceInput(device: device),
                  session.canAddInput(input) else { return }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            let preview = AVCaptureVideoPreviewLayer(session: session)
            preview.videoGravity = .resizeAspectFill
            view.layer.addSublayer(preview)
            layer = preview
        }

        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            layer?.frame = view.bounds
        }

        override func viewWillAppear(_ animated: Bool) {
            super.viewWillAppear(animated)
            queue.async { [session] in session.startRunning() }
        }

        override func viewDidDisappear(_ animated: Bool) {
            super.viewDidDisappear(animated)
            queue.async { [session] in session.stopRunning() }
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject], from connection: AVCaptureConnection) {
            guard let text = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue, Link.parts(text) != nil else { return }
            output.setMetadataObjectsDelegate(nil, queue: nil)
            UINotificationFeedbackGenerator().notificationOccurred(.success)
            found(text)
        }
    }
}
