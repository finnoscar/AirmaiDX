import XCTest
@testable import AirmaiCore

final class CameraSelectionTests: XCTestCase {
    func testLegacySelectionAndIndependentGameChoices() throws {
        let name = "AirmaiDX.camera.tests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: name))
        defer { defaults.removePersistentDomain(forName: name) }
        func read(_ game: String = "a") -> CameraSelection {
            CameraSelection(game: game, defaults: defaults)
        }
        XCTAssertEqual(read().device(for: .qr), "")
        defaults.set("phone", forKey: "selectedVideoDevice")
        XCTAssertEqual(read().player, "phone")
        XCTAssertEqual(read().device(for: .qr), "phone")
        defaults.set("", forKey: CameraSelection.key(.player, game: "a"))
        XCTAssertEqual(read().device(for: .qr), "")
        defaults.set("phone", forKey: CameraSelection.key(.qr, game: "a"))
        XCTAssertFalse(read().sharesDevice)
        XCTAssertEqual(read().device(for: .qr), "phone")
        XCTAssertEqual(read("b").player, "phone")
        XCTAssertTrue(read("b").sharesDevice)
        defaults.set("phone", forKey: CameraSelection.key(.player, game: "a"))
        XCTAssertTrue(read().sharesDevice)
        defaults.set("", forKey: CameraSelection.key(.qr, game: "a"))
        XCTAssertFalse(read().sharesDevice)
        XCTAssertEqual(read().device(for: .qr), "")
        defaults.set(CameraSelection.shared, forKey: CameraSelection.key(.qr, game: "a"))
        XCTAssertEqual(read().device(for: .qr), "phone")
    }
}
