"""Generate an offline review of the plugin, using only the examples below."""
import argparse
import base64
import datetime
import json
import math
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "tools"))
import aiviz_choices
from aiviz_fixture import call, line, png
import aiviz_changes
import aiviz_usage
import aiviz_mcp
import aiviz_now
import aiviz_page
import aiviz_stage


def storefront(live):
    """Use both versions of the same shop code for the preview and the diff."""
    name = "ClayLane"
    call(live, name, "show", title="Fix the cart subtotal when quantity changes", parts=[
        {"id": "quantity", "label": "Quantity picker", "note": "Change the number of mugs", "to": ["cart"]},
        {"id": "cart", "label": "Cart subtotal", "note": "Include each item’s quantity",
         "files": ["cart.js"], "to": ["checkout"]},
        {"id": "checkout", "label": "Checkout", "note": "Show the updated subtotal"},
    ])
    fixtures = Path(__file__).parent / "fixtures"
    after = (fixtures / "cart.js").read_text()
    before = after.replace(" * item.quantity", "")
    preview = (fixtures / "cart.html").read_text().replace("/* BEFORE */", before).replace("/* AFTER */", after)
    check = dict(kind="proof", who="main", part="cart", what="tests", check="cart.test.js")
    line(live, name, **check, ok=False, line="1 failed · Two mugs")
    line(live, name, who="main", part="cart", **aiviz_changes.change("cart.js", before, after, False))
    line(live, name, **check, ok=True, line="3 passed", started=aiviz_stage.timestamp())
    call(live, name, "update", id="checkout", result={"type": "preview", "html": preview, "height": 242})
    line(live, name, kind="idle", who="main")


def sampler():
    beats = [0, 4, 8, 12]
    return {
        "question": "Where should we cut the drum loop?", "part": "slice", "recommend": "At each hit", "wait": False,
        "common": {"type": "timeline", "focus": "Beat", "caption": "Pick a beat to see which slices play during it. Time in sixteenth notes."},
        "options": [
            {"label": "One loop", "why": "Keeps the groove but gives you just one pad.", "sketch": True,
             "shows": {"tracks": {"Beat": beats, "Slice": [0, 12]}}, "parts": [{"id": "pads"}]},
            {"label": "At each hit", "why": "Each pad starts on a drum hit, even between beats.", "sketch": True,
             "shows": {"tracks": {"Beat": beats, "Slice": [0, 3, 5, 7, 10, 12]}},
             "parts": [{"id": "hits"}, {"id": "slice"}, {"id": "pads"}]},
            {"label": "On the beat", "why": "Equal lengths, but a cut may split a ringing drum.", "sketch": True,
             "shows": {"tracks": {"Beat": beats, "Slice": beats}},
             "parts": [{"id": "slice"}, {"id": "pads"}]},
        ],
    }


def examples():
    yield "Sampler", "Drum loop slicer", [
        {"id": "loop", "label": "Loop", "to": ["hits"], "note": "Three beats"},
        {"id": "hits", "label": "Hit detector", "to": ["slice"], "note": "Find drum attacks"},
        {"id": "slice", "label": "Slicer", "to": ["pads"], "note": "Set cut points"},
        {"id": "pads", "label": "Pad bank", "note": "Trigger samples"},
    ], sampler()
    yield "Tickets", "Missing concert tickets", [
        {"id": "order", "label": "Box office", "to": ["pdf"], "note": "Mark paid orders"},
        {"id": "pdf", "label": "Ticket PDF", "to": ["mail"], "note": "Create admission codes"},
        {"id": "mail", "label": "Mail queue", "note": "Send tickets"},
    ], {
        "question": "How far did the order get?", "recommend": "Trace delivery",
        "options": [
            {"label": "Check payment", "why": "Confirms the sale only.", "sketch": True,
             "shows": {"type": "trace", "steps": [["Order", "Confirmed", "ok"], ["Payment", "Paid", "ok"]]},
             "parts": [{"id": "order"}]},
            {"label": "Trace delivery", "why": "Find the first failed step before retrying the order.", "sketch": True,
             "shows": {"type": "trace", "steps": [["Payment", "Paid", "ok"], ["Ticket PDF", "Missing font", "fail"],
                                                   ["Email", "No receipt", "unknown"]]},
             "parts": [{"id": "pdf"}, {"id": "mail"}]},
        ],
    }
    yield "Bakery", "Weekend preorders", [
        {"id": "cart", "label": "Basket", "to": ["price"], "note": "Four rolls at $3 each"},
        {"id": "price", "label": "Discount", "to": ["bill"], "note": "Weekend offer"},
        {"id": "bill", "label": "Receipt", "note": "Amount due"},
    ], {
        "question": "Which discount should apply?", "recommend": "Fourth roll free",
        "common": {"type": "table", "columns": ["Rolls", "Subtotal", "Saving", "Total"]},
        "options": [
            {"label": "10% off", "why": "Every order qualifies.", "sketch": True,
             "shows": {"rows": [[4, "$12", "$1.20", "$10.80"]]}, "parts": [{"id": "price"}]},
            {"label": "Fourth roll free", "why": "The customer saves more on a box of four.", "sketch": True,
             "shows": {"rows": [[4, "$12", "$3", "$9"]]}, "parts": [{"id": "price"}, {"id": "bill"}]},
        ],
    }


def waveform(limited):
    """Two views of a synthetic drum waveform, using the same time and amplitude scales."""
    def pixel(x, y):
        amp = abs(100-y)
        phase = (x-16) % 175
        if x < 16 or x >= 716:
            return (25, 28, 36)
        if phase < 2 or y == 100:
            return (77, 82, 101)
        if amp in (61,62):
            return (100, 93, 126)
        if 6 < phase < 167 and x % 4 != 0:
            envelope = 99*math.exp(-(phase-6)/62)
            value = envelope * (0.81 + 0.19*math.sin((x//4)*1.45))
            if amp < (56*math.tanh(value/56) if limited else value):
                if amp > 61:
                    return (248, 131, 105)
                return (77, 212, 174) if limited else (174, 153, 246)
        return (36, 39, 48) if phase < 88 else (28, 31, 40)

    return png(732, 200, pixel)


def waveforms(folder):
    files = {}
    for side in ("before", "after"):
        path = Path(folder) / f"{side}.png"
        path.write_bytes(waveform(side == "after"))
        files[side] = str(path)
    return files


def demonstrations(live):
    def show(name, title, labels, shape="map"):
        parts = [dict(id=part, label=label, note=note,
                      to=[labels[i+1][0]] if shape == "map" and i+1 < len(labels) else [])
                 for i, (part, label, note) in enumerate(labels)]
        call(live, name, "show", title=title, shape=shape, parts=parts)

    show("Timing", "Audio · Render one buffer", [
        ("in", "48 kHz stereo", "512 samples per channel"),
        ("fx", "Room reverb", "Apply the same room preset"),
        ("out", "Output meter", "One buffer every 10.67 ms"),
    ])
    for duration in (12.5, 11, 11.5, 8.1, 7.5):
        metric, = aiviz_changes.observations(f"latency: {duration} ms", "bench audio")
        line(live, "Timing", part="fx", who="main", check="room-48k", **metric)
    line(live, "Timing", kind="idle", who="main")

    show("Recovery", "Store · Rounding at checkout", [
        ("cart", "Basket", "One item at $1.00"),
        ("tax", "Tax", "Round 7.5 cents to a whole cent"),
        ("bill", "Receipt", "Expected total $1.08"),
    ])
    line(live, "Recovery", kind="proof", who="main", part="tax", what="tests",
         ok=False, line="1 failed · Half-cent tax", check="tax")
    line(live, "Recovery", who="main", part="tax",
         **aiviz_changes.change("cart/tax.py", "round(tax, 2)", "round_half_up(tax, 2)", False))
    line(live, "Recovery", kind="proof", who="main", part="tax", what="tests",
         ok=True, line="12 passed", check="tax", started=aiviz_stage.timestamp())
    line(live, "Recovery", kind="idle", who="main")

    show("Limiter", "Audio · Protect the output", [
        ("drums", "Drum bus", "Four hits at different levels"),
        ("gain", "Peak limiter", "Soften the loudest transients"),
        ("mix", "Master", "Leave room below the ceiling"),
    ])
    with tempfile.TemporaryDirectory() as folder:
        call(live, "Limiter", "update", id="gain", result=dict(type="pictures", **waveforms(folder),
             caption="Drag to compare the same loop. Coral peaks cross the two guide lines."))

    show("Guide", "Manual · Exporting a track", [
        ("write", "Editing guide", "Describe the export settings"),
        ("publish", "Documentation site", "Update the table of contents"),
    ], shape="story")
    line(live, "Guide", who="main", part="write",
         **aiviz_changes.change("docs/export.md", "## Format\nStereo\n## Legacy player\nOpen file",
                                "## Format\nStereo or mono\n## Normalize\nChoose peak level", False))

    show("Routing", "Audio · Dry path", [
        ("in", "Input", "Stereo drum loop"),
        ("out", "Mix", "Original signal at full level"),
    ])
    call(live, "Routing", "show", title="Audio · Add a parallel effects bus", parts=[
        dict(id="in", label="Input", note="Stereo drum loop", to_before=["out"], to=["send"], plan="change"),
        dict(id="send", label="Effects send", note="Split into two paths", to=["dry","wet"], plan="new"),
        dict(id="dry", label="Dry signal", note="Original audio", to=["out"], plan="new"),
        dict(id="wet", label="Hall reverb", note="2.4 s tail", to=["out"], plan="new"),
        dict(id="out", label="Mix", note="80% dry · 20% reverb", plan="change"),
    ])

    call(live, "Routing", "show", inside="wet", title="Hall reverb", parts=[
        dict(id="delay", label="Pre-delay", note="Keep the first 20 ms clear", to=["tail"]),
        dict(id="tail", label="Room decay", note="2.4 s tail", to=["send"]),
        dict(id="send", label="Return", note="Send the reverb to the mix"),
    ])

    show("Workers", "Release · Prepare a build", [
        ("sign", "Sign the bundle", "After all three jobs finish"),
        ("app", "Player", "Bundle the playback controls"),
        ("web", "Browser tests", "Verify playback and seeking"),
        ("guide", "Guide", "Render the quick start"),
        ("lock", "Dependencies", "Check the pinned versions"),
    ], shape="board")
    line(live, "Workers", kind="proof", part="lock", who="main", what="build",
         ok=True, line="All versions verified")
    for age, part, who, task, description in [(18,"app","main","Build","Build player"),
                                                (12,"web","x","Tester","Run browser tests"),
                                                (5,"guide","y","Writer","Render guide")]:
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age)
        line(live, "Workers", kind="focus", part=part, who=who, run=part,
             what=description, tool="Bash", t=when.isoformat(), **{"as":task})

    show("Import", "Library · Index the samples", [
        ("open", "Read folder", "600 drum samples"),
        ("scan", "Index", "Measure each sample"),
        ("play", "Audition", "Listen to a sample in the library"),
    ])
    progress, = aiviz_changes.observations("aiviz progress 420/600 samples", "import")
    line(live, "Import", who="main", part="scan", **progress)
    for name in ("Timing","Recovery","Limiter","Guide","Routing","Workers","Import"):
        (live / name / "alive").touch()


def populate(live):
    for name, title, parts, choice in examples():
        call(live, name, "show", title=title, parts=parts)
        part = parts[1]["id"]
        if name == "Sampler":
            line(live, name, kind="focus", who="main", part=part, what="Inspect attacks", tool="Read")
            line(live, name, kind="proof", who="main", part=part, what="tests", ok=False, line="1 failed · soft hits")
            line(live, name, kind="write", who="main", part=part, path="src/hits.py", added=1, removed=1,
                 before="return peak > 0.5", after="return peak >= 0.5")
            call(live, name, "update", id=part, result={"type": "case", "in": "Peak 0.5", "was": "Miss", "out": "Hit"})
            line(live, name, kind="proof", who="main", part=part, what="tests", ok=True, line="8 passed")
            line(live, name, kind="idle", who="main")
        else:
            call(live, name, "update", id=part, note=parts[1]["note"], plan="change")
        call(live, name, "ask", **choice)
        (live / name / "alive").touch()
    demonstrations(live)


def views(live):
    """One selectable map per evidence rule or tool format, with real journal boundaries."""
    def scene(stage, title, part, label, *, planned=False):
        source, output = f"{part}_in", f"{part}_out"
        before = dict(plan="change", to_before=[output]) if planned else {}
        call(live, stage, "show", title=title, parts=[
            dict(id=source, label="Loop", note="Four drum hits", to=[part], **before),
            dict(id=part, label=label, to=[output], **({"plan": "new"} if planned else {})),
            dict(id=output, label="Master", note="Stereo output"),
        ])

    def auto(title, part, label, *events):
        scene("Automatic", title, part, label)
        for event in events:
            if event.get("ok") and event.get("check"):
                event = dict(event, started=aiviz_stage.timestamp())
            line(live, "Automatic", **{"who": "main", "part": part, **event})

    edit = aiviz_changes.change("audio/hits.py", "return peak > 0.5", "return peak >= 0.5", False)
    failed = dict(kind="proof", what="tests", check="hits", ok=False, line="1 failed · Hit at exactly 0.5")
    passed = dict(failed, ok=True, line="12 passed")
    auto("Passing check", "check", "Output tests", passed)
    auto("Failing check", "failure", "Hit detector", failed)
    auto("Code edit", "edit", "Hit detector", edit)
    auto("Document headings", "sections", "Drum guide",
         aiviz_changes.change("guide.md", "## Slicing\nManual", "## Slicing\nBy beat\n## Pads\nFour", False))
    auto("File batch", "batch", "Sample bank", *[
        dict(kind="write", path=f"samples/pad_{i}.wav", by="command", batch="export", new=True)
        for i in range(8)])
    readings = [dict(kind="metric", check="render", label="latency", unit="ms", value=ms)
                for ms in (12.5, 11, 11.5, 8.1, 7.5)]
    auto("One reading", "metric", "Room reverb", readings[0])
    auto("Repeated readings", "comparison", "Room reverb", *readings)
    auto("Reported progress", "progress", "Sample index", dict(kind="progress", done=42, total=60))
    scene("Automatic", "Planned links", "links", "Peak limiter", planned=True)
    run = dict(kind="focus", tool="Bash", run="mix", what="Render the loop")
    auto("One command", "running", "Mixdown", run,
         dict(kind="proof", part="running_in", what="tests", ok=True, line="Input checked"))
    auto("Parallel commands", "parallel", "Mixdown", dict(kind="idle"), run,
         {**run, "who": "meter", "part": "parallel_out", "as": "Meter", "run": "peak", "what": "Check peaks"},
         dict(kind="proof", part="parallel_in", what="tests", ok=True, line="Input checked"))
    auto("Fail → edit → pass", "retest", "Hit detector",
         dict(kind="idle"), dict(kind="idle", who="meter"), failed, edit, passed)

    def result(title, kind, label, **payload):
        scene("Agent", title, kind, label)
        if kind == "same":
            refactor = aiviz_changes.change("audio/hits.py", "return peak >= 0.5", "return peak >= THRESHOLD", False)
            line(live, "Agent", part=kind, who="main", **refactor)
            line(live, "Agent", part=kind, who="main", started=aiviz_stage.timestamp(), **passed)
        call(live, "Agent", "update", id=kind, result=dict(type=kind, **payload))

    result("Input and output", "case", "Hit detector", **{"in":"Peak 0.5", "was":"Miss", "out":"Hit"})
    result("Unchanged behavior", "same", "Hit detector", caption="All 12 reference loops still trigger the same pads.")
    result("Measurements", "number", "Room reverb", unit="ms",
           bars=[dict(label="Before", value=12.5, tone="before"), dict(label="After", value=7.5, tone="after")])
    result("Table", "table", "Mixer", columns=["Channel", "Gain", "Pan"],
           rows=[["Kick", "0 dB", "Center"], ["Snare", {"before":"0 dB", "after":"−3 dB"}, "Left"]])
    result("Code comparison", "snippet", "Hit detector", before=edit["before"], after=edit["after"])
    result("Chart", "chart", "Room reverb", unit="ms", mark=2,
           series=[dict(label="Latency", values=[r["value"] for r in readings])])
    result("Working preview", "preview", "Transport", height=88,
           html='<style>button{background:#392d87;color:white;border:0;border-radius:12px;padding:16px 24px}</style>'
                '<button onclick="this.textContent=this.textContent===\'Mute\'?\'Unmute\':\'Mute\'">Mute</button>',
           caption="Toggle the mute button in this silent mock-up.")
    result("Trace", "trace", "Audio export", steps=[
        ["Mix", "Rendered", "ok"], ["Encode", "Missing codec", "fail"], ["Save", "No output", "unknown"]])
    with tempfile.TemporaryDirectory() as folder:
        result("Image comparison", "pictures", "Peak limiter", caption="Drag to compare the peaks.", **waveforms(folder))
    result("Timeline", "timeline", "Slicer", tracks={"Beat":[0,4,8,12], "Slice":[0,3,5,7,10,12]},
           focus="Beat", caption="Select beat 2 to see which slices overlap.")


# The renderer and controls are those of the product. Replace the transport only.
OFFLINE = """
const cases = EXAMPLES;
S.stages = Object.values(cases).map(c => c.summary);
S.summaries = new Map(S.stages.map(stage => [stage.name, stage]));
S.opened = S.online = true;
$('build').textContent = 'Demo vVERSION';
$('rail').insertAdjacentHTML('beforebegin', '<style>#rail .dots{display:none}#demo{display:flex;gap:10px;align-items:center;max-width:980px;margin:0 0 14px;font-size:12px;color:var(--soft)}#demo span{flex:1}body:has(#replay:not([hidden])) #chat{display:none}#demo button{padding:4px 8px}#demo .icon{width:30px;height:30px}#demo .icon svg{width:16px}</style>');
$('session').insertAdjacentHTML('beforebegin', '<div id="demo"><span>DEMO_HINT</span><button id="chat">Reply in chat</button><button id="reset" class="icon"></button></div>');
setIcon($('reset'), 'reset', 'Reset examples');
$('reset').onclick = () => location.reload();
stored = (kind, stage, id) => memory.get(JSON.stringify([kind,stage,id])) || {};
keep = (kind, stage, id, value) => memory.set(JSON.stringify([kind,stage,id]),value);
loadUsage = async () => cases[S.stage].usage;
drawPictures = () => {
  for (const img of document.querySelectorAll('img[data-kept]:not([src])')) {
    const src = cases[S.stage]?.images[img.dataset.kept.split('/').pop()];
    if (src) img.src = 'data:image/png;base64,'+src;
  }
};
tick = () => {
  const c = cases[S.stage];
  if (!c) return;
  S.events = c.events;
  S.generation = c.summary.review.generation;
  S.skew = Date.parse('2000-01-01T12:00:30Z')-Date.now();
  S.asks = c.asks;
  $('chat').hidden = !S.asks.some(needsReply);
  render();
};
sendReply = (stage, id, reply) => {
  endVoice();
  const c = cases[stage], a = c.asks.find(item => item.id === id);
  if (!a || a.answered) return;
  a.status = {dismiss:'dismissed',chat:'chat'}[reply.action];
  if (reply.says) { a.said.push(reply.says); a.reply = 'received'; }
  if (reply.choice) { a.answered = reply.choice; a.status = 'selected'; }
  if (!reply.action) {
    a.messages.push({...reply, received:true});
    keep('draft',stage,id,{});
  }
  if (reply.action === 'reopen') a.reply = null;
  a.needsReply = !a.answered && !a.reply && !a.status;
  Object.assign(c.summary.choices.find(item => item.id === id), {answered:a.answered, reply:a.reply, status:a.status, needsReply:a.needsReply});
  clearPreview();
  if (reply.action === 'reopen') Object.assign(S,{review:id,lens:'follow',subject:null,mode:'now'});
  tick();
};
$('chat').onclick = () => {
  const a = S.asks.find(needsReply);
  if (a && S.cursor == null) sendReply(S.stage,a.id,{action:'chat'});
};
const first = cases.Sampler ? 'Sampler' : Object.keys(cases)[0];
choose(Object.hasOwn(cases, named('stage')) ? named('stage') : first);
"""


def export(*, gallery=False, demo=False):
    with tempfile.TemporaryDirectory() as folder:
        live = Path(folder)
        (storefront if demo else views if gallery else populate)(live)
        stages = aiviz_now.summary(live, int(time.time()*1000), {}, updates=True)["stages"]
        data = {}
        for stage in stages:
            name = stage["name"]
            events = [json.loads(line) for line in (live / name / "journal.jsonl").read_text().splitlines()]
            # Fixed times keep the examples independent of the reader's timezone and clock.
            for index, event in enumerate(events):
                seconds = (0, 4, 12, 18, 25)[index] if name == "Workers" else index * 4
                if gallery:
                    seconds = 24 - 4 * (len(events) - 1 - index)
                stamp = datetime.datetime(2000, 1, 1, 12, tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
                event["t"] = stamp.isoformat().replace("+00:00", "Z")
                if event.get("started"):
                    event["started"] = (stamp - datetime.timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
            images = {file.name: base64.b64encode(file.read_bytes()).decode() for file in (live/name/"kept").glob("*.png")}
            # Stable sample identifiers keep the export independent of host files.
            stage["review"]["generation"] = name
            data[name] = {"summary": stage, "events": events, "asks": aiviz_choices.listed(live / name),
                          "usage": aiviz_usage.summary(live/name), "images": images}
    boot = OFFLINE.replace("VERSION", aiviz_stage.VERSION).replace("EXAMPLES", json.dumps(data).replace("<", "\\u003c"))
    hint = "Offline demo · Change the quantity, then inspect Cart subtotal." if demo else "Offline examples · Simulated replies"
    boot = boot.replace("DEMO_HINT", hint)
    page, marker, rest = aiviz_page.PAGE.read_text().partition("setInterval(() => APP || tick(),")
    if not marker or "</script>" not in rest:
        raise RuntimeError("Page bootstrap changed")
    return page + boot + "</script></body></html>\n"


def illustrate(file, destination, icon=None, *, demo=False):
    """Capture the documentation illustrations in an isolated browser."""
    from playwright.sync_api import sync_playwright

    destination.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1230, "height": 695}, color_scheme="dark",
                                reduced_motion="reduce", timezone_id="UTC", locale="en-US")
        page.route("http*://**/*", lambda route: route.abort())
        page.goto(file.resolve().as_uri())
        if demo:
            page.set_viewport_size({"width": 1110, "height": 960})
            page.frame_locator("#spot iframe").get_by_text("$48.00").wait_for()
            page.locator('[data-id="cart"]').first.click()
            page.locator("[data-file]").first.click()
            page.locator("main").screenshot(path=destination / "cart.png", animations="disabled")
        else:
            page.locator('[data-stage="Tickets"]').click()
            page.emulate_media(color_scheme="light")
            page.set_viewport_size({"width": 1160, "height": 700})
            page.screenshot(path=destination / "tickets.png", animations="disabled", full_page=True)
        if icon:
            page.set_viewport_size({"width": 512, "height": 512})
            page.goto(page.locator('link[rel="icon"]').evaluate("link => link.href"))
            page.screenshot(path=icon, omit_background=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--images", type=Path, help="Write documentation screenshots in this directory")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--demo", action="store_true", help="Show only the Clay Lane storefront")
    output.add_argument("--views", action="store_true", help="Review every automatic view and agent result by map")
    parser.add_argument("--icon", type=Path, help="With --images, render the tab icon for a plugin listing")
    args = parser.parse_args()
    if args.views and args.images:
        parser.error("--images is unavailable for the gallery")
    if args.icon and not args.images:
        parser.error("--icon requires --images")
    args.output.write_text(export(gallery=args.views, demo=args.demo))
    if args.images:
        illustrate(args.output, args.images, args.icon, demo=args.demo)
