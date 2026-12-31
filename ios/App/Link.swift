import Compression
import CryptoKit
import Foundation

/// Liens privés, compatibles avec BasicEasy.exe et la page web :
/// #s.clé.données (copie) ou #g.clé.gist (copie qui suit le PC).
enum Link {
    static let site = "https://justr4mzi.github.io/basic-easy/"

    static func encode(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }

    static func decode(_ text: String) -> Data? {
        var plain = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        plain += String(repeating: "=", count: (4 - plain.count % 4) % 4)
        return Data(base64Encoded: plain)
    }

    static func newKey() -> String { encode(.random(32)) }

    static func seal(_ pass: Pass, key: String) throws -> String {
        guard let raw = decode(key), raw.count == 32 else { throw Problem.link }
        let packed = try Gzip.pack(JSONEncoder().encode(pass))
        guard let box = try AES.GCM.seal(packed, using: SymmetricKey(data: raw)).combined else { throw Problem.link }
        return encode(box)
    }

    static func open(_ body: String, key: String) throws -> Pass {
        guard body.count < 1_500_000, let raw = decode(key), raw.count == 32, let box = decode(body),
              let packed = try? AES.GCM.open(AES.GCM.SealedBox(combined: box), using: SymmetricKey(data: raw)),
              let pass = try? JSONDecoder().decode(Pass.self, from: Gzip.unpack(packed)),
              !pass.updated.isEmpty, !pass.card.isEmpty, !pass.device.isEmpty else { throw Problem.link }
        return pass
    }

    /// Lien complet à ouvrir sur un autre appareil. `limit` retire d'anciennes visites pour tenir dans un code à scanner.
    static func make(_ account: Account, limit: Int? = nil) -> String? {
        var pass = account.pass
        pass.added = Day.text(account.added)
        while true {
            guard let body = try? seal(pass, key: account.key) else { return nil }
            let link = site + "#s." + account.key + "." + body
            guard let limit, link.count > limit, !pass.visits.isEmpty else { return link }
            pass.visits = Array(pass.visits.prefix(pass.visits.count * 2 / 3))
        }
    }

    struct Parts: Equatable {
        var gist: Bool
        var key: String
        var body: String
        var fragment: String { (gist ? "g." : "s.") + key + "." + body }
    }

    /// Accepte l'adresse complète de la page web ou la même en basiceasy://
    static func parts(_ text: String) -> Parts? {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard text.hasPrefix(site + "#") || text.hasPrefix("basiceasy:"), let hash = text.firstIndex(of: "#") else { return nil }
        let bits = text[text.index(after: hash)...].split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard bits.count == 3, ["s", "g"].contains(bits[0]), bits[1].count == 43, !bits[2].isEmpty else { return nil }
        if bits[0] == "g", bits[2].range(of: "^[a-f0-9]{32}$", options: .regularExpression) == nil { return nil }
        return Parts(gist: bits[0] == "g", key: bits[1], body: bits[2])
    }

    static func load(_ parts: Parts, session: URLSession) async throws -> Pass {
        guard parts.gist else { return try open(parts.body, key: parts.key) }
        var request = URLRequest(url: URL(string: "https://api.github.com/gists/" + parts.body)!, timeoutInterval: 15)
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, answer) = try? await session.data(for: request) else { throw Problem.offline }
        guard (answer as? HTTPURLResponse)?.statusCode == 200,
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let files = json["files"] as? [String: [String: Any]],
              let content = files["carnet.enc"]?["content"] as? String else { throw Problem.link }
        return try open(content, key: parts.key)
    }
}

/// Code d'entrée GM2, le même que l'application officielle.
enum Entry {
    static func guid() -> String {
        String((0..<3).map { _ in "ABCDEFGHIJKLMNOPQRSTUVWXYZ".randomElement()! })
    }

    static func code(card: String, device: String, guid: String, at date: Date = Date()) -> String {
        let iat = Int(date.timeIntervalSince1970) - 3
        let hash = SHA256.hash(data: Data((card + guid + String(iat) + device).utf8))
            .map { String(format: "%02X", $0) }.joined()
        return "GM2:\(card):\(guid):\(iat):\(hash.suffix(8))"
    }
}

enum Gzip {
    static func pack(_ data: Data) throws -> Data {
        var out = Data([0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 0xff])
        out.append(try (data as NSData).compressed(using: .zlib) as Data)
        for value in [crc(data), UInt32(truncatingIfNeeded: data.count)] {
            withUnsafeBytes(of: value.littleEndian) { out.append(contentsOf: $0) }
        }
        return out
    }

    static func unpack(_ data: Data) throws -> Data {
        let bytes = [UInt8](data)
        guard bytes.count > 18, bytes[0] == 0x1f, bytes[1] == 0x8b, bytes[2] == 8 else { throw Problem.link }
        var start = 10
        let flags = bytes[3]
        if flags & 4 != 0 { start += 2 + Int(bytes[10]) + Int(bytes[11]) << 8 }
        for flag: UInt8 in [8, 16] where flags & flag != 0 {
            while start < bytes.count, bytes[start] != 0 { start += 1 }
            start += 1
        }
        if flags & 2 != 0 { start += 2 }
        guard start < bytes.count - 8 else { throw Problem.link }
        let plain = try (Data(bytes[start..<(bytes.count - 8)]) as NSData).decompressed(using: .zlib) as Data
        let sum = bytes[(bytes.count - 8)..<(bytes.count - 4)].reversed().reduce(UInt32(0)) { $0 << 8 | UInt32($1) }
        guard plain.count < 8_000_000, crc(plain) == sum else { throw Problem.link }
        return plain
    }

    static func crc(_ data: Data) -> UInt32 {
        var value: UInt32 = 0xffff_ffff
        for byte in data {
            value ^= UInt32(byte)
            for _ in 0..<8 { value = value & 1 == 1 ? value >> 1 ^ 0xedb8_8320 : value >> 1 }
        }
        return ~value
    }
}
