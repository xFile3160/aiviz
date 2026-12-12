#!/usr/bin/env python3
"""How long the page takes to show what an agent does: from a line written to
the journal to the part lit on the page, in a real browser (headless Chrome),
for the page at a base commit and the page in the working tree.

  python3 dev/page_latency.py [--base REF] [--rounds 20] [--out DIR]

Each page is served from its own copy of the code, on its own port, over a
stage of its own in a temporary live folder: a page you have open, and its
key, are not touched. The base page is given writes (what lit a part then);
the working tree's is given focus (what lights one now). Each round waits a
random 0.3 to 1.3 s, so a page that looks now and then is caught anywhere in
between. Printed for each, as JSON: the delay's p50, p95 and max in ms, and
the long tasks (over 50 ms) the page ran meanwhile; a screenshot of each is
left in DIR, the working tree's with two agents at work.
"""
import argparse
import base64, datetime, json, os, pathlib, random, socket, statistics, struct, subprocess, sys, tempfile, time, urllib.parse, urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
PARTS = [
    {"id": "parse", "label": "Parser", "files": ["lib/parse.py"], "to": ["total"]},
    {"id": "tax", "label": "Tax", "files": ["lib/tax.py"], "to": ["total"]},
    {"id": "total", "label": "Total", "files": ["lib/total.py"], "to": ["render"]},
    {"id": "render", "label": "Render", "files": ["lib/render.py"]},
    {"id": "tests", "label": "Tests", "files": ["tests"], "to": ["total"]},
]


class WS:
    """Just enough of a websocket client for Chrome's DevTools protocol."""
    def __init__(self, url):
        host, rest = url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.send(f"GET /{rest} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.n = 0

    def _read(self, n):
        while len(self.rest) < n:
            self.rest += self.s.recv(65536)
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def recv(self):
        data = b""
        while True:
            b1, b2 = self._read(2)
            ln = b2 & 0x7F
            if ln == 126: ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127: ln = struct.unpack(">Q", self._read(8))[0]
            data += self._read(ln)
            if b1 & 0x80: return json.loads(data)

    def call(self, method, **params):
        self.n += 1
        body = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        head = bytes([0x81]) + (bytes([0x80 | len(body)]) if len(body) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(body)) if len(body) < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", len(body)))
        self.s.send(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        while True:
            m = self.recv()
            if m.get("id") == self.n: return m.get("result", m)

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")


def stage(tools, port):
    live = pathlib.Path(tempfile.mkdtemp(prefix="live", dir=OUT))
    env = {**os.environ, "AIVIZ_LIVE": str(live), "AIVIZ_OPEN": "0"}
    subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(tools)!r}); import aiviz_mcp, pathlib; (aiviz_mcp.call('show', {{'title': 'Invoice', 'parts': {PARTS!r}}}, live=pathlib.Path({str(live)!r}), name='s'))"], env=env, check=True)
    server = subprocess.Popen([sys.executable, "-c", f"import sys, pathlib; sys.path.insert(0, {str(tools)!r}); import aiviz_page; s = aiviz_page.serve(pathlib.Path({str(live)!r}), {port}); s.serve_forever()"], env=env)
    time.sleep(1.0)
    key = (live / ".key").read_text().strip()
    return live, server, f"http://127.0.0.1:{port}/#key={key}&stage=s"


def record(live, event):
    with open(live / "s" / "journal.jsonl", "a") as f:
        f.write(json.dumps({"t": datetime.datetime.now(datetime.timezone.utc).isoformat(), **event}) + "\n")


WATCH = """
window.__lit = [];
new MutationObserver(() => {
  for (const b of document.querySelectorAll('.part.active')) {
    const k = b.dataset.id + '|' + (b.querySelector('.tag').textContent);
    if (window.__last !== k) { window.__last = k; window.__lit.push([b.dataset.id, Date.now()]); }
  }
}).observe(document.body, {subtree: true, attributes: true, childList: true, attributeFilter: ['class']});
window.__long = 0;
try { new PerformanceObserver(l => { window.__long += l.getEntries().length; }).observe({entryTypes: ['longtask']}); } catch (e) {}
true
"""


def measure(name, tools, port, cdp, kind, rounds=20):
    live, server, url = stage(tools, port)
    tab = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{cdp}/json/new?{urllib.parse.quote(url, safe="")}", method="PUT")).read())
    ws = WS(tab["webSocketDebuggerUrl"])
    ws.call("Runtime.enable")
    time.sleep(2.5)
    ws.js(WATCH)
    lags, order = [], ["parse", "tax", "total", "render", "tests"]
    for i in range(rounds):
        part = order[i % len(order)]
        time.sleep(random.uniform(0.3, 1.3))
        ws.js("window.__lit = []; window.__last = null; true")
        written = time.time() * 1000
        if kind == "focus":
            record(live, {"kind": "focus", "inside": "", "part": part, "also": [], "who": "main", "as": "", "tool": "Read", "what": f"Read {part}.py"})
        else:
            record(live, {"kind": "write", "inside": "", "part": part, "also": [], "who": "main", "as": "", "path": f"/w/s/lib/{part}.py", "added": 1, "removed": 1, "new": False, "touched": [], "before": "a", "after": "b"})
        seen = None
        for _ in range(300):
            hits = [t for p, t in (ws.js("window.__lit") or []) if p == part]
            if hits: seen = hits[0]; break
            time.sleep(0.01)
        lags.append(None if seen is None else seen - written)
    long = ws.js("window.__long")
    burst = None
    if kind == "focus":
        # Calls an agent makes together: all their parts lit, not the last alone.
        time.sleep(1.0)
        for part in ("parse", "render", "total"):
            record(live, {"kind": "focus", "inside": "", "part": part, "also": [], "who": "main", "as": "", "tool": "Read", "what": f"Read {part}.py"})
        time.sleep(0.5)
        burst = ws.js("[...document.querySelectorAll('.part.active')].map(b => b.dataset.id).sort().join(',')")
    ws.call("Page.enable")
    if kind == "focus":
        record(live, {"kind": "focus", "inside": "", "part": "tax", "also": [], "who": "a1", "as": "Explore", "tool": "Edit", "what": "Edit tax.py"})
        record(live, {"kind": "focus", "inside": "", "part": "tests", "also": [], "who": "main", "as": "", "tool": "Bash", "what": "python3 -m pytest tests -q"})
    time.sleep(1.5)
    shot = ws.call("Page.captureScreenshot", format="png")
    (OUT / f"{name.replace('/', '-')}.png").write_bytes(base64.b64decode(shot["data"]))
    server.terminate()
    got = [l for l in lags if l is not None]
    return {"page": name, "rounds": rounds, "lit": len(got), "p50_ms": round(statistics.median(got)) if got else None, "p95_ms": round(sorted(got)[int(0.95 * (len(got) - 1))]) if got else None, "max_ms": round(max(got)) if got else None, "long_tasks": long, **({"together_lit": burst} if burst is not None else {})}


def main():
    global OUT
    given = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    given.add_argument("--base", default="HEAD", help="the commit whose page is compared (default HEAD)")
    given.add_argument("--rounds", type=int, default=20)
    given.add_argument("--out", default="", help="where the screenshots go (default: a temporary folder)")
    args = given.parse_args()
    OUT = pathlib.Path(args.out or tempfile.mkdtemp(prefix="aiviz-latency-"))
    OUT.mkdir(parents=True, exist_ok=True)
    old = pathlib.Path(tempfile.mkdtemp(dir=OUT))
    archive = subprocess.run(["git", "-C", str(REPO), "archive", args.base, "plugin"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(old)], input=archive, check=True)
    cdp = 9333
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={cdp}", "--window-size=1300,800", f"--user-data-dir={tempfile.mkdtemp(dir=OUT)}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    try:
        print(json.dumps(measure(f"base-{args.base}", old / "plugin" / "tools", 8391, cdp, "write", args.rounds)))
        print(json.dumps(measure("working-tree", REPO / "plugin" / "tools", 8392, cdp, "focus", args.rounds)))
    finally:
        chrome.terminate()
    print(f"screenshots in {OUT}")


if __name__ == "__main__":
    main()
