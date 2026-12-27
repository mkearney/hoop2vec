import XCTest

// Reads /tmp/plan.txt, one page a line: name | app or safari | address | steps
final class PinTests: XCTestCase {
    @MainActor func testPlan() throws {
        continueAfterFailure = true
        let board = XCUIApplication(bundleIdentifier: "com.apple.springboard"), t0 = Date()
        func at(_ x: Double, _ y: Double) -> XCUICoordinate { board.coordinate(withNormalizedOffset: CGVector(dx: x, dy: y)) }
        for line in try String(contentsOfFile: "/tmp/plan.txt", encoding: .utf8).split(separator: "\n") where !line.hasPrefix("#") {
            let f = line.split(separator: "|").map { $0.trimmingCharacters(in: .whitespaces) }
            guard f.count == 4, let url = URL(string: f[2]) else { continue }
            let app: XCUIApplication
            if f[1] == "safari" {
                app = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari"); app.launch(); app.open(url)
            } else {
                app = XCUIApplication(); app.launchEnvironment = ["PAGE": f[2], "NAME": f[0]]; app.launch()
            }
            for s in f[3].split(separator: " ") {
                let a = s.split(separator: ":").map(String.init), v = a.dropFirst().compactMap(Double.init)
                print("MARK \(f[0]) \(s) \(String(format: "%.2f", Date().timeIntervalSince(t0)))")
                switch a[0] {
                case "wait": Thread.sleep(forTimeInterval: v[0])
                case "tap": at(v[0], v[1]).tap()
                case "drag": at(0.5, v[0]).press(forDuration: 0.03, thenDragTo: at(0.5, v[1]), withVelocity: .default, thenHoldForDuration: v[2])
                case "flick": at(0.5, 0.8).press(forDuration: 0.01, thenDragTo: at(0.5, 0.3), withVelocity: .fast, thenHoldForDuration: 0)
                case "back": at(0.5, 0.3).press(forDuration: 0.01, thenDragTo: at(0.5, 0.8), withVelocity: .fast, thenHoldForDuration: 0)
                case "shot": try? XCUIScreen.main.screenshot().pngRepresentation.write(to: URL(fileURLWithPath: "/tmp/out/\(f[0])-\(a[1]).png"))
                case "tree": try? app.debugDescription.write(toFile: "/tmp/out/\(f[0])-tree.txt", atomically: true, encoding: .utf8)
                default: break
                }
            }
            app.terminate()
        }
    }
}
