import XCTest
@testable import AirmaiCore

final class ControllerSettingsTests: XCTestCase {
    func testOlderLibrarySettingsKeepHDXChoiceAndDefaultADXConnection() throws {
        let settings = try JSONDecoder().decode(GameSettings.self, from: Data(#"{"hdxEnabled":false,"width":2160,"height":3840}"#.utf8))
        XCTAssertFalse(settings.hdxEnabled)
        XCTAssertTrue(settings.adxEnabled)
        XCTAssertTrue(settings.mouseEnabled)
        XCTAssertTrue(settings.networkEnabled)
        XCTAssertEqual(settings.width, 2160)
        XCTAssertEqual(settings.windowScale, 1)
        let saved = try JSONDecoder().decode(GameSettings.self, from: JSONEncoder().encode(settings))
        XCTAssertTrue(saved.adxEnabled)
    }
    func testADXOptOutPersistsAndInvalidSettingTypeIsRejected() throws {
        let settings = try JSONDecoder().decode(GameSettings.self, from: Data(#"{"adxEnabled":false}"#.utf8))
        XCTAssertFalse(settings.adxEnabled)
        XCTAssertThrowsError(try JSONDecoder().decode(GameSettings.self, from: Data(#"{"adxEnabled":"false"}"#.utf8)))
    }
    func testMouseAndNetworkingDefaultsAndExplicitChoicesRoundTrip() throws {
        XCTAssertTrue(GameSettings().mouseEnabled)
        XCTAssertTrue(GameSettings().networkEnabled)
        let data = Data(#"{"mouseEnabled":false,"networkEnabled":false}"#.utf8)
        let settings = try JSONDecoder().decode(GameSettings.self, from: data)
        let saved = try JSONDecoder().decode(GameSettings.self, from: JSONEncoder().encode(settings))
        XCTAssertFalse(saved.mouseEnabled); XCTAssertFalse(saved.networkEnabled)
        XCTAssertThrowsError(try JSONDecoder().decode(GameSettings.self, from: Data(#"{"mouseEnabled":"false"}"#.utf8)))
    }
    func testRenderSizeAndWindowScaleRemainIndependent() throws {
        let screen = DisplayChoice(id: "test", name: "Test", width: 2160, height: 3840, scale: 2, refresh: 60,
                                   frame: CGSize(width: 1080, height: 1920), visible: CGSize(width: 1008, height: 1532))
        var settings = GameSettings()
        settings.fillDisplay = false
        let cases: [(Int, Int, Double, Int, Int, Bool)] = [
            (1200, 800, 1.25, 1500, 1000, false), (1001, 777, 0.75, 751, 583, false),
            (901, 901, 0.5, 450, 450, false), (2400, 800, 1, 2000, 667, true),
            (800, 2400, 2, 1000, 3000, true)
        ]
        for (w, h, factor, outputW, outputH, reduced) in cases {
            settings.width = w; settings.height = h; settings.windowScale = factor
            let saved = try JSONDecoder().decode(GameSettings.self, from: JSONEncoder().encode(settings))
            XCTAssertEqual(saved, settings)
            let size = try XCTUnwrap(screen.outputSize(for: saved))
            XCTAssertEqual(size.width, outputW)
            XCTAssertEqual(size.height, outputH)
            XCTAssertEqual(size.reduced, reduced)
        }
        settings.windowScale = .infinity
        XCTAssertNil(screen.outputSize(for: settings))
        settings.fillDisplay = true
        XCTAssertEqual(screen.outputSize(for: settings)?.width, 2160)
        settings.width = .max
        XCTAssertFalse(settings.validRenderSize)
    }
}
