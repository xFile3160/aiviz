"""Generate an offline review of the plugin, using only the examples below."""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "tools"))
import aiviz_choices
from aiviz_fixture import call, line
import aiviz_mcp
import aiviz_now
import aiviz_page
import aiviz_stage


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


# The renderer and controls are those of the product. Replace the transport only.
OFFLINE = """
const cases = EXAMPLES;
S.stages = Object.values(cases).map(c => c.summary);
S.summaries = new Map(S.stages.map(stage => [stage.name, stage]));
S.opened = S.online = true;
$('build').textContent = 'Demo vVERSION';
$('rail').insertAdjacentHTML('beforebegin', '<style>#rail .dots{display:none}#demo{display:flex;gap:12px;align-items:center;justify-content:space-between;max-width:980px;margin:0 0 14px;font-size:12px;color:var(--soft)}</style>');
$('session').insertAdjacentHTML('beforebegin', '<div id="demo"><span>Offline examples · Replies are simulated</span><button id="reset" class="icon"></button></div>');
setIcon($('reset'), 'reset', 'Reset examples');
$('reset').onclick = () => location.reload();
stored = (kind, stage, id) => memory.get(JSON.stringify([kind,stage,id])) || {};
keep = (kind, stage, id, value) => memory.set(JSON.stringify([kind,stage,id]),value);
tick = () => {
  const c = cases[S.stage];
  if (!c) return;
  S.events = c.events;
  S.asks = c.asks;
  render();
};
sendReply = (stage, id, reply) => {
  endVoice();
  const c = cases[stage], a = c.asks.find(item => item.id === id);
  if (!a || a.answered) return;
  if (reply.says) { a.said.push(reply.says); a.reply = 'received'; }
  if (reply.choice) a.answered = reply.choice;
  a.messages.push({...reply, received:true});
  Object.assign(c.summary.choices.find(item => item.id === id), {answered:a.answered, reply:a.reply});
  keep('draft',stage,id,{});
  clearPreview();
  tick();
};
choose(Object.hasOwn(cases, named('stage')) ? named('stage') : 'Sampler');
"""


def export():
    with tempfile.TemporaryDirectory() as folder:
        live = Path(folder)
        populate(live)
        stages = aiviz_now.summary(live, int(time.time()*1000), {})["stages"]
        data = {}
        for stage in stages:
            name = stage["name"]
            events = [json.loads(line) for line in (live / name / "journal.jsonl").read_text().splitlines()]
            for index, event in enumerate(events):
                event["t"] = f"2000-01-01T12:00:{index * 4:02d}Z"
            data[name] = {"summary": stage, "events": events, "asks": aiviz_choices.listed(live / name)}
    boot = OFFLINE.replace("VERSION", aiviz_stage.VERSION).replace("EXAMPLES", json.dumps(data).replace("<", "\\u003c"))
    page, marker, rest = aiviz_page.PAGE.read_text().partition("setInterval(() => APP || tick(),")
    if not marker or "</script>" not in rest:
        raise RuntimeError("Page bootstrap changed")
    return page + boot + "</script></body></html>\n"


def illustrate(file, destination):
    """Capture the documentation illustrations in an isolated browser."""
    from playwright.sync_api import sync_playwright

    destination.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1230, "height": 695}, color_scheme="dark",
                                reduced_motion="reduce", timezone_id="UTC", locale="en-US")
        page.route("http*://**/*", lambda route: route.abort())
        page.goto(file.resolve().as_uri())
        page.locator('[data-interval="1"]').click()
        page.screenshot(path=destination / "sampler.png", animations="disabled", full_page=True)
        page.locator("#history").click()
        page.locator("#eventList").select_option("7")
        page.locator('[data-id="hits"]').first.click()
        page.locator("[data-file]").first.click()
        page.screenshot(path=destination / "history.png", animations="disabled", full_page=True)
        page.locator("#live").click()
        page.locator('[data-stage="Tickets"]').click()
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 1160, "height": 700})
        page.screenshot(path=destination / "tickets.png", animations="disabled", full_page=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--images", type=Path, help="Also illustrate the examples in this directory")
    args = parser.parse_args()
    args.output.write_text(export())
    if args.images:
        illustrate(args.output, args.images)
