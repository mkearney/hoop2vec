import XCTest

// Reads /tmp/plan.txt, one page a line: name | app, safari, or home | address | steps
// home adds the page to the Home Screen from Safari and opens it from its icon, the way a reader would.
final class PinTests: XCTestCase {
    let t0 = Date(), board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    var name = ""

    @MainActor func say(_ s: String) { print("MARK \(name) \(s) \(String(format: "%.2f", Date().timeIntervalSince(t0)))") }
    @MainActor func shot(_ what: String) { try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "/tmp/out/\(name)-\(what).png")) }
    @MainActor func tree(_ app: XCUIApplication, _ what: String) { try? app.debugDescription.write(toFile: "/tmp/out/\(name)-\(what).txt", atomically: true, encoding: .utf8) }
    @MainActor func at(_ x: Double, _ y: Double) -> XCUICoordinate { board.coordinate(withNormalizedOffset: CGVector(dx: x, dy: y)) }

    // the first thing on screen with one of these names
    @MainActor func find(_ app: XCUIApplication, _ words: [String]) -> XCUIElement? {
        for w in words {
            let e = app.descendants(matching: .any).matching(NSPredicate(format: "label ==[c] %@ OR identifier ==[c] %@", w, w)).allElementsBoundByIndex.first { $0.isHittable }
            if let e { return e }
        }
        return nil
    }
    @MainActor func install(_ safari: XCUIApplication) -> Bool {
        tree(safari, "install-0"); shot("install-0")
        if let share = find(safari, ["ShareButton", "Share"]) { share.tap() } else {
            guard let more = find(safari, ["MoreMenuButton", "More", "PageMenuButton", "Page Menu", "PageFormatMenuButton", "TabOptionsButton"]) else { say("no menu"); return false }
            more.tap(); Thread.sleep(forTimeInterval: 1.5); tree(safari, "install-1"); shot("install-1")
            guard let share = find(safari, ["Share", "Share…", "ShareButton"]) else { say("no share"); return false }
            share.tap()
        }
        Thread.sleep(forTimeInterval: 3); tree(safari, "install-2"); shot("install-2")
        for i in 0..<6 {
            if let add = find(safari, ["Add to Home Screen"]) { add.tap(); break }
            if i == 0, let all = find(safari, ["View More", "More"]) { all.tap(); Thread.sleep(forTimeInterval: 1.5) } else { at(0.5, 0.85).press(forDuration: 0.05, thenDragTo: at(0.5, 0.35)); Thread.sleep(forTimeInterval: 1) }
            shot("install-3\(i)")
        }
        Thread.sleep(forTimeInterval: 3); tree(safari, "install-4"); shot("install-4")
        guard let add = find(safari, ["Add"]) else { say("no add"); return false }
        add.tap(); Thread.sleep(forTimeInterval: 3)
        XCUIDevice.shared.press(.home); Thread.sleep(forTimeInterval: 2); tree(board, "install-5"); shot("install-5")
        for _ in 0..<4 {
            if let icon = board.icons.allElementsBoundByIndex.last(where: { $0.isHittable && $0.label.lowercased().contains("2vec") }) { say("icon \(icon.label)"); icon.tap(); return true }
            board.swipeLeft(); Thread.sleep(forTimeInterval: 1)
        }
        say("no icon"); return false
    }

    @MainActor func testPlan() throws {
        continueAfterFailure = true
        for line in try String(contentsOfFile: "/tmp/plan.txt", encoding: .utf8).split(separator: "\n") where !line.hasPrefix("#") {
            let f = line.split(separator: "|").map { $0.trimmingCharacters(in: .whitespaces) }
            guard f.count == 4, let url = URL(string: f[2]) else { continue }
            name = f[0]; say("start")
            let app: XCUIApplication
            if f[1] == "app" {
                app = XCUIApplication(); app.launchEnvironment = ["PAGE": f[2], "NAME": name]; app.launch()
            } else {
                app = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari"); app.launch(); app.open(url); Thread.sleep(forTimeInterval: 6)
                if f[1] == "home", !install(app) { shot("install-failed"); continue }
            }
            for s in f[3].split(separator: " ") {
                let a = s.split(separator: ":").map(String.init), v = a.dropFirst().compactMap(Double.init)
                say(String(s))
                switch a[0] {
                case "wait": Thread.sleep(forTimeInterval: v[0])
                case "tap": at(v[0], v[1]).tap()
                case "drag": at(0.5, v[0]).press(forDuration: 0.03, thenDragTo: at(0.5, v[1]), withVelocity: .default, thenHoldForDuration: v[2])
                case "flick": at(0.5, 0.8).press(forDuration: 0.01, thenDragTo: at(0.5, 0.3), withVelocity: .fast, thenHoldForDuration: 0)
                case "back": at(0.5, 0.3).press(forDuration: 0.01, thenDragTo: at(0.5, 0.8), withVelocity: .fast, thenHoldForDuration: 0)
                case "slant": at(0.8, 0.7).press(forDuration: 0.01, thenDragTo: at(0.35, 0.45), withVelocity: .fast, thenHoldForDuration: 0)
                case "side": at(0.75, 0.5).press(forDuration: 0.01, thenDragTo: at(0.35, 0.5), withVelocity: .default, thenHoldForDuration: 0)
                case "leave": XCUIDevice.shared.press(.home); Thread.sleep(forTimeInterval: 2)
                case "return": app.activate(); Thread.sleep(forTimeInterval: 2)
                case "shot": shot(a[1])
                case "tree": tree(app, "tree")
                default: break
                }
            }
            if f[1] == "app" { app.terminate() } else { XCUIDevice.shared.press(.home) }
        }
    }
}
