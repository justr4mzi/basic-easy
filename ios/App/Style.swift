import CoreImage.CIFilterBuiltins
import SwiftUI

extension Color {
    init(_ light: UInt32, _ dark: UInt32) {
        self.init(uiColor: UIColor { look in
            let hex = look.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(hex >> 16 & 255) / 255, green: CGFloat(hex >> 8 & 255) / 255, blue: CGFloat(hex & 255) / 255, alpha: 1)
        })
    }

    // Mêmes couleurs que l'application Windows et la page web.
    static let back = Color(0xf1f1f0, 0x0e0e0f)
    static let card = Color(0xffffff, 0x1a1a1c)
    static let ink = Color(0x1a1a1a, 0xededec)
    static let mute = Color(0x686866, 0xa0a09d)
    static let line = Color(0xe2e2e0, 0x2f2f31)
    static let brand = Color(0xfe7000, 0xfe7000)
    static let onBrand = Color(0x1c0d00, 0x1c0d00)
    static let accent = Color(0xb04a00, 0xff9a4d)
    static let tint = Color(0xffe6d1, 0x3a2110)
    static let cell = Color(0xe4e4e1, 0x2a2a2c)
    static let good = Color(0x1b7a43, 0x5fc98b)
    static let bad = Color(0xb3372a, 0xff8a7c)
}

extension Font {
    /// Archivo variable : épaisseur et largeur au choix, agrandie selon le réglage de l'iPhone.
    static func be(_ size: CGFloat, _ weight: CGFloat = 450, wide: CGFloat = 100) -> Font {
        let real = min(UIFontMetrics.default.scaledValue(for: size), size * 1.5)
        let axes: [Int: CGFloat] = [0x7767_6874: weight, 0x7764_7468: wide]
        let look = UIFontDescriptor(fontAttributes: [.name: "Archivo-SemiBold", UIFontDescriptor.AttributeName(rawValue: kCTFontVariationAttribute as String): axes])
        return Font(UIFont(descriptor: look, size: real))
    }

    static var heading: Font { be(28, 740, wide: 115) }
}

struct Card: ViewModifier {
    var padding: CGFloat = 18

    func body(content: Content) -> some View {
        content.padding(padding).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.card, in: .rect(cornerRadius: 20, style: .continuous))
            .overlay { RoundedRectangle(cornerRadius: 20, style: .continuous).strokeBorder(Color.line, lineWidth: 1) }
    }
}

extension View {
    func card(_ padding: CGFloat = 18) -> some View { modifier(Card(padding: padding)) }
}

struct Main: ButtonStyle {
    enum Kind { case main, plain, bad }
    var kind = Kind.plain
    var wide = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.be(16, kind == .main ? 660 : 570)).multilineTextAlignment(.center)
            .foregroundStyle(kind == .main ? Color.onBrand : kind == .bad ? .bad : .ink)
            .padding(.horizontal, 16).frame(maxWidth: wide ? .infinity : nil, minHeight: 46)
            .background(kind == .main ? Color.brand : .card, in: .rect(cornerRadius: 14, style: .continuous))
            .overlay { if kind != .main { RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Color.line, lineWidth: 1) } }
            .opacity(configuration.isPressed ? 0.6 : 1).contentShape(.rect)
    }
}

extension ButtonStyle where Self == Main {
    static var main: Main { Main(kind: .main) }
    static var wideMain: Main { Main(kind: .main, wide: true) }
    static var plainBox: Main { Main() }
    static var widePlain: Main { Main(wide: true) }
    static var bad: Main { Main(kind: .bad) }
}

struct Face: View {
    var name: String
    var size: CGFloat = 44

    var body: some View {
        Text(initials(name)).font(.system(size: size * 0.36, weight: .bold)).foregroundStyle(Color.accent)
            .frame(width: size, height: size).background(Color.tint, in: .circle).accessibilityHidden(true)
    }
}

/// Code QR net, toujours noir sur blanc : les lecteurs en ont besoin.
struct Code: View {
    var text: String
    var level = "M"

    var body: some View {
        if let image = Self.draw(text, level) {
            Image(uiImage: image).interpolation(.none).resizable().scaledToFit()
        }
    }

    private static let context = CIContext()

    static func draw(_ text: String, _ level: String) -> UIImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = level
        guard let image = filter.outputImage, let made = context.createCGImage(image, from: image.extent) else { return nil }
        return UIImage(cgImage: made)
    }
}

/// Bandeau du haut opaque : iOS n'y ajoute pas de flou.
struct TopBar<Left: View, Right: View>: View {
    @ViewBuilder var left: Left
    @ViewBuilder var right: Right

    var body: some View {
        HStack(spacing: 10) {
            left
            Spacer(minLength: 8)
            right
        }
        .padding(.horizontal, 20).frame(minHeight: 54).background(Color.back)
    }
}

struct Round: View {
    var icon: String
    var label: String
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: icon).font(.system(size: 17, weight: .semibold)).foregroundStyle(Color.ink)
                .frame(width: 44, height: 44).background(Color.card, in: .circle)
                .overlay { Circle().strokeBorder(Color.line, lineWidth: 1) }
        }
        .buttonStyle(.plain).accessibilityLabel(label)
    }
}
