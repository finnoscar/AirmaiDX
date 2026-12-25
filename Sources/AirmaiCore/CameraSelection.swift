import Foundation

/// Camera choices are local to this Mac and to one game installation.
public struct CameraSelection: Equatable {
    public enum Role: String, Hashable { case player, qr }
    public static let shared = "@player"
    public static func key(_ role: Role, game: String) -> String {
        "gameCamera.\(game).\(role.rawValue)"
    }

    public let player: String
    public let qr: String
    public init(game: String, defaults: UserDefaults = .standard) {
        player = defaults.string(forKey: Self.key(.player, game: game))
            ?? defaults.string(forKey: "selectedVideoDevice") ?? ""
        qr = defaults.string(forKey: Self.key(.qr, game: game)) ?? Self.shared
    }

    public var sharesDevice: Bool { qr == Self.shared || qr == player }
    public func device(for role: Role) -> String {
        role == .player || sharesDevice ? player : qr
    }
}
