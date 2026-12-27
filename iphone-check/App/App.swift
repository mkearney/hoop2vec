import SwiftUI
import WebKit

// A page in the iPhone's own browser engine, starting right under the status bar, like a Home Screen app.
// It writes down where every wide, short layer sits on the screen while the page scrolls: the menu, the tabs, the column names.
final class Watch: NSObject {
    let web: WKWebView, path: String
    var link: CADisplayLink!, seen: [CALayer] = [], n = 0, last = "", out = ""
    init(_ web: WKWebView, _ path: String) {
        self.web = web; self.path = path
        super.init()
        link = CADisplayLink(target: self, selector: #selector(tick)); link.add(to: .main, forMode: .common)
    }
    func find(_ layer: CALayer, _ into: inout [CALayer], _ depth: Int = 0) {
        let s = layer.bounds.size
        if depth > 3, s.width >= 380, s.width <= 400, s.height >= 24, s.height <= 200, !layer.isHidden { into.append(layer) }
        for sub in layer.sublayers ?? [] { find(sub, &into, depth + 1) }
    }
    @objc func tick() {
        guard let window = web.window else { return }
        n += 1
        if n % 20 == 1 {
            var now: [CALayer] = []; find(web.scrollView.layer, &now)
            if now.count != seen.count || zip(now, seen).contains(where: { $0 !== $1 }) {
                seen = now
                out += "# " + seen.map { "\(Int($0.bounds.width))x\(Int($0.bounds.height))" }.joined(separator: " ") + "\n"
            }
        }
        let line = String(format: "%.0f |", web.scrollView.contentOffset.y) + seen.prefix(14).map { String(format: " %.0f", $0.convert($0.bounds, to: window.layer).minY) }.joined()
        if line != last { out += String(format: "%.3f ", CACurrentMediaTime()) + line + "\n"; last = line }
        if n % 60 == 0 { try? out.write(toFile: path, atomically: true, encoding: .utf8) }
    }
}
struct Web: UIViewRepresentable {
    final class Keep { var watch: Watch? }
    func makeCoordinator() -> Keep { Keep() }
    func makeUIView(context: Context) -> WKWebView {
        let env = ProcessInfo.processInfo.environment, web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.isInspectable = true
        web.load(URLRequest(url: URL(string: env["PAGE"] ?? "about:blank")!))
        context.coordinator.watch = Watch(web, "/tmp/out/\(env["NAME"] ?? "x").log")
        return web
    }
    func updateUIView(_ web: WKWebView, context: Context) {}
}
@main struct PinApp: App {
    var body: some Scene { WindowGroup { Web().ignoresSafeArea(edges: .bottom).persistentSystemOverlays(.hidden) } }
}
