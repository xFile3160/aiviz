#!/usr/bin/env python3
"""Writes a live folder with every kind of stage, for checking the page by eye or by script.

  python3 aiviz_fixture.py <folder>

Serve it with AIVIZ_LIVE=<folder> python3 aiviz_page.py. It holds:

  results~fixture1   a part showing each kind of result, a written file, an inner map,
                     and two agents at work
  choices~fixture2   three choices: one the agent goes ahead on, one it waits on,
                     one whose wait ran out, and words written on one of them
  quiet~fixture3     a session alive and idle for ten minutes
  ended~fixture4     a session that ended
  wide~fixture5      fourteen parts in five columns
  same~fixturea/b    two sessions started in one folder
  board~fixture7     independent pieces with no links, drawn as a board, one shown as a live preview
  story~fixture8     an investigation (shape story): findings with charts, a lead ruled out
  and one stage in the archive.
"""

import datetime
import json
import os
import pathlib
import struct
import sys
import tempfile
import time
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_mcp
import aiviz_stage

PARTS = [
    {"id": "parse", "label": "parse.py", "files": ["lib/parse.py"], "note": "reads the invoice lines", "to": ["total"]},
    {"id": "total", "label": "total()", "files": ["lib/total.py"], "note": "sums once, rounds once", "to": ["tests"]},
    {"id": "rounding", "label": "rounding", "plan": "change", "note": "half-up on the subtotal", "to": ["total"]},
    {"id": "tests", "label": "tests", "files": ["tests/"], "note": "invoice cases"},
]
OPTIONS = [
    {"label": "Half-up", "why": "matches the paper invoices", "shows": {"type": "table", "columns": ["", "this option"], "rows": [["2.665", "2.67"], ["2.675", "2.68"]]}, "parts": [{"id": "rounding", "plan": "change", "shows": {"type": "snippet", "before": "return round(t, 2)", "after": "return t.quantize(CENT, ROUND_HALF_UP)"}}]},
    {"label": "Banker's", "why": "fewer drifts over many lines", "shows": {"type": "table", "columns": ["", "this option"], "rows": [["2.665", "2.66"], ["2.675", "2.68"]]}, "parts": [{"id": "rounding", "plan": "change"}, {"id": "total", "plan": "change"}]},
    {"label": "Truncate", "why": "simplest", "shows": {"type": "table", "columns": ["", "this option"], "rows": [["2.665", "2.66"], ["2.675", "2.67"]]}, "parts": [{"id": "rounding", "plan": "remove"}]},
]


def png(width=8, height=8, pixel=None) -> bytes:
    """Draw a synthetic RGB test frame without an image library."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows.extend(pixel(x, y) if pixel else (40, 160, 120))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def call(live, name, tool, **given):
    text, refused = aiviz_mcp.call(tool, given, live=live, name=name, wait=0)
    if refused:
        raise RuntimeError(f"{name}: {tool} refused: {text}")


def line(live, name, **event):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(live / name / "journal.jsonl", "a") as journal:
        journal.write(json.dumps({"t": stamp, "inside": "", **event}) + "\n")


def age(stage: pathlib.Path, seconds: float, keep_alive: bool) -> None:
    when = time.time() - seconds
    for path in [stage, *stage.rglob("*")]:
        if path.name != "alive":
            os.utime(path, (when, when))
    if keep_alive:
        (stage / "alive").touch()


def write(live: pathlib.Path) -> None:
    aiviz_stage.private(live)
    name = "results~fixture1"
    call(live, name, "show", title="Invoice tax: round once on the subtotal", parts=PARTS)
    line(live, name, kind="write", part="total", who="main", **{"as": ""}, path="/w/invoice/lib/total.py", added=3, removed=1, new=False, touched=["total"], before="return round(t, 2)\n", after="return t.quantize(CENT, ROUND_HALF_UP)\n")
    line(live, name, kind="proof", part="total", who="main", **{"as": ""}, what="tests", ok=True, line="Ran 14 tests in 0.02s OK")
    with tempfile.TemporaryDirectory() as scratch:
        picture = pathlib.Path(scratch) / "after.png"
        picture.write_bytes(png())
        results = [
            ("parse", {"type": "case", "in": "2.675 at 8.25%", "out": "2.68", "was": "2.67"}),
            ("total", {"type": "same", "caption": "totals unchanged for the 14 cases"}),
            ("tests", {"type": "number", "unit": "ms", "bars": [{"label": "Before", "value": 48, "tone": "before"}, {"label": "After", "value": 24, "tone": "after"}]}),
            ("rounding", {"type": "pictures", "after": str(picture), "caption": "the receipt as printed"}),
            ("parse", {"type": "table", "columns": ["line", "before", "after"], "rows": [["1", "2.67", "2.68"], ["2", "1.00", "1.00"]]}),
            ("total", {"type": "snippet", "before": "round(t, 2)", "after": "t.quantize(CENT, ROUND_HALF_UP)"}),
        ]
        for part, shown in results:
            call(live, name, "update", id=part, result=shown)
    call(live, name, "show", inside="rounding", title="Inside rounding", parts=[{"id": "mode", "label": "mode", "to": ["apply"]}, {"id": "apply", "label": "apply()"}])
    line(live, name, kind="focus", part="parse", also=[], who="a1b2c3", **{"as": "Explore"}, tool="Read", what="Read parse.py")
    line(live, name, kind="focus", part="total", also=[], who="main", **{"as": ""}, tool="Bash", what="Bash tests")

    name = "choices~fixture2"
    call(live, name, "show", title="Pick how tax rounds", parts=PARTS)
    for question in ("How should tax round?", "Keep the old receipts?", "Split total()?"):
        call(live, name, "ask", question=question, options=OPTIONS, recommend="Half-up", part="rounding", wait=False)
    asked = sorted((live / name / "asks").glob("*.json"))
    shapes = [{"leaning": True, "waited": False}, {"leaning": False, "waited": True, "wait_until": time.time() + 600, "said": ["Why not both?"]}, {"leaning": False, "waited": False}]
    for file, shape in zip(asked, shapes):
        aiviz_stage.write(file, {**aiviz_stage.read(file), **shape})

    call(live, "quiet~fixture3", "show", title="Docs: one page per command", parts=PARTS)
    age(live / "quiet~fixture3", 600, keep_alive=True)
    call(live, "ended~fixture4", "show", title="Old session that ended", parts=PARTS)
    age(live / "ended~fixture4", 3600, keep_alive=False)

    columns = [3, 3, 3, 3, 2]
    ids = [[f"c{c}p{p}" for p in range(count)] for c, count in enumerate(columns)]
    wide = [{"id": part, "label": f"part {part}", "to": ids[c + 1] if c + 1 < len(ids) else []} for c, column in enumerate(ids) for part in column]
    call(live, "wide~fixture5", "show", title="A wide map: fourteen parts in five columns", parts=wide)

    call(live, "same~fixturea", "show", title="API: paginate the list endpoint", parts=PARTS)
    call(live, "same~fixtureb", "show", title="API: rate limits per key", parts=PARTS)

    name = "board~fixture7"
    call(live, name, "show", title="Pricing page refresh", parts=[{"id": "hero", "label": "Hero", "plan": "change"}, {"id": "plans", "label": "Plans", "plan": "change"}, {"id": "faq", "label": "FAQ", "plan": "change"}])
    with tempfile.TemporaryDirectory() as scratch:
        before, after = pathlib.Path(scratch) / "before.png", pathlib.Path(scratch) / "after.png"
        before.write_bytes(png())
        after.write_bytes(png())
        call(live, name, "update", id="hero", result={"type": "pictures", "before": str(before), "after": str(after)})
    plans = "<style>body{margin:0;font:13px system-ui;display:flex;gap:8px;padding:10px}div{flex:1;border:1px solid #ccd;border-radius:8px;padding:8px}b{display:block;font-size:18px}</style><div>Free<b>$0</b></div><div>Team<b>$12</b></div><div>Org<b>$30</b></div>"
    call(live, name, "update", id="plans", result={"type": "preview", "html": plans, "height": 90, "caption": "the plans row as it renders"})

    name = "story~fixture8"
    findings = [{"id": "spike", "label": "p95 jumped at 14:02"}, {"id": "db", "label": "Database is flat", "plan": "remove"}, {"id": "cache", "label": "Cache hits fell"}]
    call(live, name, "show", title="Why do checkouts time out?", parts=findings, shape="story")
    call(live, name, "update", id="spike", result={"type": "chart", "unit": "ms", "mark": 6, "series": [{"label": "p95", "values": [182, 178, 185, 180, 176, 183, 905, 930, 910]}]})
    call(live, name, "update", id="cache", result={"type": "chart", "unit": "%", "mark": 6, "series": [{"label": "hits", "values": [92, 93, 91, 92, 92, 93, 31, 30, 32]}]})

    call(live, "old~fixture6", "show", title="Archived long ago", parts=PARTS)
    (live / ".archive").mkdir(exist_ok=True)
    (live / "old~fixture6").rename(live / ".archive" / "old~fixture6~20261201-090000")

    for stage in live.iterdir():
        if stage.is_dir() and not stage.name.startswith(".") and stage.name != "ended~fixture4":
            (stage / "alive").touch()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    write(pathlib.Path(sys.argv[1]).expanduser().resolve())
