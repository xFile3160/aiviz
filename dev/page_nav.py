#!/usr/bin/env python3
"""How well the page lets you move about a session, in a real browser
(headless Chrome), for the page at a base commit and the page in the
working tree.

  python3 dev/page_nav.py [--base REF] [--out DIR]

Each page is served from its own copy of the code, on its own port, over a
session of its own in a temporary live folder (three maps, the last wide,
with a map inside one of its parts): a page you have open, and its key, are
not touched. Printed for each page, as JSON:

  history_one_click    a single click reveals earlier maps without pausing live updates
  clicks_to_past_map   clicks from the live map to the session's first map
  zoom_handler_p95_ms  time the page takes for one zoom or pan step
  frame_p95_ms         time between frames while zooming and panning
  back_works           Back returns from a part's own map to the map it is in
  follow_in_view       share of the time the part the agent works on is in view,
                       zoomed in on the wide map, while the agent moves about
  follow_to_view_p95_ms  from the agent moving to its part being in view
  follow_off_in_view   the same share with follow turned off, for comparison
  done_p95_ms          from an agent stopping to its ✓ on the page
  agent_colours        distinct colours of four agents at work together
  errors               script errors the page raised

The working tree's page must reach the targets in TARGETS, or this exits 1.
Screenshots of each are left in DIR.
"""
import argparse, base64, datetime, json, pathlib, random, statistics, subprocess, sys, tempfile, time, urllib.parse, urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import page_latency  # noqa: E402  the DevTools client

REPO = pathlib.Path(__file__).resolve().parent.parent
TARGETS = {"history_one_click": True, "clicks_to_past_map": 2, "zoom_handler_p95_ms": 8, "back_works": True, "live_one_click": True, "follow_to_view_p95_ms": 500, "follow_in_view": 0.9, "done_p95_ms": 1000, "agent_colours": 4, "errors": 0}
SMALL = [{"id": f"s{i}", "label": f"Step {i}", "to": [f"s{i + 1}"] if i < 4 else []} for i in range(5)]
WIDE = [{"id": f"p{i}", "label": f"Part {i}", "note": "a part of the wide map", "to": [f"p{i + 1}"] if i < 13 else []} for i in range(14)]
INNER = [{"id": f"in{i}", "label": f"Inner {i}", "to": [f"in{i + 1}"] if i < 3 else []} for i in range(4)]


def session(tools, live):
    calls = [("show", {"title": "Research: options", "parts": SMALL}), ("show", {"title": "Design v2", "parts": SMALL[:3] + [{"id": "s3", "label": "Step 3"}]}),
             ("show", {"title": "Build phase 0", "parts": WIDE}), ("show", {"title": "Escalation steps", "inside": "p3", "parts": INNER})]
    code = f"import sys, pathlib; sys.path.insert(0, {str(tools)!r}); import aiviz_mcp\nfor name, given in {calls!r}:\n    text, refused = aiviz_mcp.call(name, given, live=pathlib.Path({str(live)!r}), name='s')\n    assert not refused, text"
    subprocess.run([sys.executable, "-c", code], env={"AIVIZ_LIVE": str(live), "AIVIZ_OPEN": "0", "PATH": "/usr/bin:/bin"}, check=True)


def record(live, event):
    with open(live / "s" / "journal.jsonl", "a") as f:
        f.write(json.dumps({"t": datetime.datetime.now(datetime.timezone.utc).isoformat(), "inside": "", "also": [], "as": "", **event}) + "\n")


def focus(live, who, part, kind=""):
    record(live, {"kind": "focus", "part": part, "who": who, "as": kind, "tool": "Read", "what": f"Read {part}"})


ERRORS = "window.__errs = []; addEventListener('error', e => __errs.push(String(e.message))); addEventListener('unhandledrejection', e => __errs.push(String(e.reason)));"
# One zoom or pan step after another, a frame apart: how long each takes, and the frames between.
STEPS = """new Promise(done => { setTimeout(() => done({took: [], frames: []}), 8000);
  const map = document.getElementById('map'), r = map.getBoundingClientRect(), took = [], frames = [];
  let i = 0, last = performance.now();
  const step = now => {
    frames.push(now - last); last = now;
    const t = performance.now();
    if (i < 60) map.dispatchEvent(new WheelEvent('wheel', {ctrlKey: true, deltaY: i < 30 ? -8 : 8, clientX: r.left + 200, clientY: r.top + 80, bubbles: true, cancelable: true}));
    else if (i === 60) map.dispatchEvent(new PointerEvent('pointerdown', {pointerId: 7, clientX: r.left + 300, clientY: r.top + 60, bubbles: true}));
    else map.dispatchEvent(new PointerEvent('pointermove', {pointerId: 7, clientX: r.left + 300 - (i - 60) * 4, clientY: r.top + 60, bubbles: true}));
    took.push(performance.now() - t);
    if (++i < 120) requestAnimationFrame(step);
    else { map.dispatchEvent(new PointerEvent('pointerup', {pointerId: 7, bubbles: true})); done({took, frames: frames.slice(2)}); }
  };
  requestAnimationFrame(step);
})"""
# Every 40 ms: whether at least half the part lit is inside the map's box.
WATCH = """window.__seen = []; clearInterval(window.__watch);
window.__watch = setInterval(() => {
  const map = document.getElementById('map').getBoundingClientRect(), lit = document.querySelector('.part.active');
  if (!lit) return __seen.push([Date.now(), null, false]);
  const r = lit.getBoundingClientRect(), w = Math.max(0, Math.min(r.right, map.right) - Math.max(r.left, map.left)), h = Math.max(0, Math.min(r.bottom, map.bottom) - Math.max(r.top, map.top));
  __seen.push([Date.now(), lit.dataset.id, w * h >= 0.5 * r.width * r.height]);
}, 40); true"""


def p95(values):
    return round(sorted(values)[int(0.95 * (len(values) - 1))], 1) if values else None


def measure(name, tools, port, cdp, out):
    live = pathlib.Path(tempfile.mkdtemp(prefix="live", dir=out))
    session(tools, live)
    server = subprocess.Popen([sys.executable, "-c", f"import sys, pathlib; sys.path.insert(0, {str(tools)!r}); import aiviz_page; aiviz_page.serve(pathlib.Path({str(live)!r}), {port}).serve_forever()"], env={"AIVIZ_LIVE": str(live), "AIVIZ_OPEN": "0", "PATH": "/usr/bin:/bin"})
    for _ in range(100):  # until the page server answers
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/proof?nonce=x", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    url = f"http://127.0.0.1:{port}/#key={(live / '.key').read_text().strip()}&stage=s"
    tab = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{cdp}/json/new?about:blank", method="PUT")).read())
    ws = page_latency.WS(tab["webSocketDebuggerUrl"])
    ws.call("Page.enable")
    ws.call("Runtime.enable")
    ws.call("Page.bringToFront")
    ws.call("Emulation.setFocusEmulationEnabled", enabled=True)
    ws.call("Page.addScriptToEvaluateOnNewDocument", source=ERRORS)
    for _ in range(3):  # a browser just started can drop its first navigation
        ws.call("Page.navigate", url=url)
        for _ in range(50):
            time.sleep(0.1)
            if ws.js("!!document.querySelector('#fit .part')"):
                break
        else:
            continue
        break
    time.sleep(1)
    got = {"page": name}
    shot = lambda what: (out / f"{name.replace('/', '-')}-{what}.png").write_bytes(base64.b64decode(ws.call("Page.captureScreenshot", format="png")["data"]))
    title = lambda: ws.js("document.getElementById('title').textContent")
    # Measure the disclosure separately from selecting an earlier map.
    got["map_top_px"] = round(ws.js("document.getElementById('map').getBoundingClientRect().top"))
    folded = ws.js("!!document.querySelector('[data-map-history][aria-expanded=false]')")
    if folded:
        ws.js("document.querySelector('[data-map-history]').click(); true")
    got["history_one_click"] = bool(folded and ws.js(
        "!!document.querySelector('#earlierMaps [data-tab]') && S.cursor == null && document.getElementById('replay').hidden"))
    maps = "#tabs [data-tab], #rail .maps [data-tab]"
    tabs = ws.js(f"document.querySelectorAll('{maps}').length") or 0
    got["tabs"] = tabs
    if tabs:
        ws.js("""document.querySelector('#tabs [data-tab="0"], #rail .maps [data-tab="0"]').click(); true""")
        time.sleep(0.4)
        got["clicks_to_past_map"] = 1 + int(folded) if title() == "Research: options" else None
        shot("past-map")
        bar = ws.js("(() => { const b = document.querySelector('#past [data-live], #tabs .then button'); if (!b) return null; const r = b.getBoundingClientRect(); return {seen: r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth, w: r.width, h: r.height}; })()")
        got["live_button"] = bar
        if bar:
            ws.js("document.querySelector('#past [data-live], #tabs .then button').click(); true")
            time.sleep(0.4)
        got["live_one_click"] = bool(bar and bar["seen"]) and title() == "Build phase 0" and not ws.js("document.querySelector('#past [data-live], #tabs .then button')")
        if not folded:
            ws.js(f"(q => q[q.length - 1]?.click())(document.querySelectorAll('{maps}')); true")
        time.sleep(0.4)
    else:
        got["clicks_to_past_map"] = None
    # Zoom and pan.
    steps = ws.js(STEPS)
    zoomable = ws.js("document.getElementById('map').classList.contains('zoomed')")
    got["zoom_handler_p95_ms"] = p95(steps["took"]) if zoomable else None
    got["frame_p95_ms"] = p95(steps["frames"])
    ws.js("document.querySelector('[data-zoom=fit]')?.click(); true")
    time.sleep(0.5)
    # A part's own map, and Back.
    ws.js("const c = document.querySelector('.part[data-id=\"p3\"]'); c && c.dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true")
    time.sleep(0.8)
    inside = "› Part 3" in (title() or "") and "inside=p3" in ws.js("location.hash")
    if inside:  # on a page that did not go in, Back would leave the page
        ws.js("history.back(); true")
        time.sleep(0.8)
    got["back_works"] = bool(inside and title() == "Build phase 0" and "inside=" not in ws.js("location.hash"))
    if not got["back_works"]:
        got["back_detail"] = {"went_in": inside, "title": title(), "hash": ws.js("location.hash")[-30:]}
    # Follow: zoomed in on the wide map while the agent moves from part to part, with follow on, then off.
    order = [f"p{i}" for i in (0, 9, 2, 13, 5, 11, 1, 7, 12, 4)]
    for on in (True, False):
        if ws.js("typeof zoomAt === 'function'"):
            ws.js(f"S.views[S.stage + '\\u0000'] = {{z: 1, x: 0, y: 0}}; zoomAt(0, 0, 2.2); S.follow = {str(on).lower()}; S.followed = ''; true")
        elif not on:
            break
        ws.js(WATCH)
        moves = []
        for part in (order if on else order[::-1]):
            moves.append((time.time() * 1000, part))
            focus(live, "main", part)
            time.sleep(1.5)
        seen = ws.js("clearInterval(window.__watch); __seen")
        lit = [s for s in seen if s[1]]
        share = round(sum(1 for s in lit if s[2]) / len(lit), 3) if lit else 0
        if not on:
            got["follow_off_in_view"] = share
            continue
        got["follow_in_view"] = share
        delays = []
        for at, part in moves:
            first = next((s[0] for s in seen if s[0] >= at and s[1] == part and s[2]), None)
            delays.append(first - at if first is not None and first - at < 1500 else 1500)
        got["follow_to_view_p95_ms"] = p95(delays)
    ws.js("S.follow = true; true")
    # Agents in colour, then each one's ✓ when it stops.
    for i, who in enumerate(("a1", "a2", "a3")):
        focus(live, who, order[i + 1], "Explore")
    time.sleep(1.2)
    got["agent_colours"] = ws.js("new Set([...document.querySelectorAll('.who:not(.away)')].map(c => getComputedStyle(c).backgroundColor)).size")
    shot("agents")
    done = []
    for i in range(5):
        who = f"d{i}"
        focus(live, who, order[i], "general-purpose")
        time.sleep(0.6)
        stopped = time.time() * 1000
        record(live, {"kind": "idle", "who": who})
        seen = None
        for _ in range(150):
            if ws.js(f"!!document.querySelector('.who.done[data-who=\"{who}\"]')"):
                seen = time.time() * 1000
                break
            time.sleep(0.01)
        done.append(seen - stopped if seen else None)
    got["done_p95_ms"] = p95([d for d in done]) if all(d is not None for d in done) else None
    shot("done")
    got["errors"] = len(ws.js("window.__errs") or [])
    if got["errors"]:
        got["error_text"] = ws.js("window.__errs")[:3]
    server.terminate()
    return got


def missed(got):
    out = []
    for name, want in TARGETS.items():
        value = got.get(name)
        ok = value == want if isinstance(want, bool) or name in ("clicks_to_past_map", "agent_colours", "errors") else value is not None and (value >= want if name == "follow_in_view" else value <= want)
        if not ok:
            out.append(f"{name}: {value} (target {'≥' if name == 'follow_in_view' else '' if isinstance(want, bool) or name in ('clicks_to_past_map', 'agent_colours', 'errors') else '≤'}{want})")
    return out


def main():
    given = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    given.add_argument("--base", default="HEAD", help="the commit whose page is compared (default HEAD)")
    given.add_argument("--out", default="", help="where the screenshots go (default: a temporary folder)")
    args = given.parse_args()
    out = pathlib.Path(args.out or tempfile.mkdtemp(prefix="aiviz-nav-"))
    out.mkdir(parents=True, exist_ok=True)
    old = pathlib.Path(tempfile.mkdtemp(dir=out))
    archive = subprocess.run(["git", "-C", str(REPO), "archive", args.base, "plugin"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(old)], input=archive, check=True)
    cdp = 9334
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", f"--remote-debugging-port={cdp}", "--window-size=1300,820", f"--user-data-dir={tempfile.mkdtemp(dir=out)}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    try:
        print(json.dumps(measure(f"base-{args.base}", old / "plugin" / "tools", 8393, cdp, out)))
        now = measure("working-tree", REPO / "plugin" / "tools", 8394, cdp, out)
        print(json.dumps(now))
    finally:
        chrome.terminate()
    print(f"screenshots in {out}")
    short = missed(now)
    for line in short:
        print("MISSED", line)
    sys.exit(1 if short else 0)


if __name__ == "__main__":
    main()
