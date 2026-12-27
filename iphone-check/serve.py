# The live site on this machine, with a few lines of its styles added. One port for each change.
import http.server, re, threading, urllib.error, urllib.request

CHANGES = {
    "base": "",
    "iso": ".wt .body { isolation: isolate; }",
    "nosticky": ".wt :is(td.k, td.l, th.l, .pin) { position: static; }",
    "novt": ".top, .nav, .tabs, .wt .head { view-transition-name: none !important; }",
    "nohead": ".wt .head { position: static; }",
}
SITES = {"hoop": "https://hoop2vec.net", "hike": "https://hike2vec.com"}
kept, lock = {}, threading.Lock()


def fetch(url):
    with lock:
        if url in kept:
            return kept[url]
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            got = (r.status, r.headers.get("Content-Type", ""), r.read())
    except urllib.error.HTTPError as e:
        got = (e.code, e.headers.get("Content-Type", ""), e.read())
    with lock:
        kept[url] = got
    return got


def handler(site, extra):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            code, kind, body = fetch(SITES[site] + self.path)
            if "text/html" in kind:
                body = re.sub(rb"<script[^>]*cloudflareinsights[^>]*></script>", b"", body)   # keep this out of the site's visitor counts
            if self.path.startswith("/assets/style.css"):
                body += ("\n" + extra).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *a):
            pass
    return H


if __name__ == "__main__":
    port = 9000
    for site in SITES:
        for name, extra in CHANGES.items():
            print(port, site, name, flush=True)
            threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", port), handler(site, extra)).serve_forever).start()
            port += 1
