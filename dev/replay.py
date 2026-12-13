"""Read-only replay of a journal folder. Print aggregate counters, never content or identifiers."""
import argparse
import datetime
import json
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

from review import aiviz_choices, aiviz_page, aiviz_stage, aiviz_usage, call


def structure(path):
    """Map identifiers to integers locally. Omit text, result bodies, URLs and command output."""
    ids = {}
    origin = None

    def alias(value):
        if not value:
            return ""
        return str(ids.setdefault(str(value), len(ids)+1))

    def when(value):
        nonlocal origin
        try:
            moment = datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (AttributeError, TypeError, ValueError, OverflowError):
            moment = origin or 0
        if origin is None:
            origin = moment
        return datetime.datetime.fromtimestamp(moment-origin, datetime.timezone.utc).isoformat()

    with path.open("rb") as lines:
        for line in lines:
            if not line.endswith(b"\n"):
                break
            raw = aiviz_stage.event(line)
            if not raw or raw["kind"] not in ("picture","write","placed","focus","idle","finish",
                                               "proof","metric","progress","result"):
                continue
            kind = raw["kind"]
            e = {"kind":kind, "t":when(raw.get("t"))}
            for name in ("inside","part","who","batch","run","check","path","label","unit"):
                if raw.get(name):
                    e[name] = alias(raw[name])
            if raw.get("started"):
                e["started"] = when(raw["started"])
            if raw.get("also"):
                e["also"] = [alias(i) for i in raw["also"]]
            if kind == "picture":
                parts = []
                for p in raw["view"]["parts"]:
                    item = dict(id=alias(p["id"]))
                    if p.get("plan") in ("new","change","remove"):
                        item["plan"] = p["plan"]
                    for key in ("to","to_before"):
                        if key in p:
                            item[key] = [alias(t) for t in p[key]]
                    parts.append(item)
                e["view"] = {"parts":parts}
            elif kind == "proof":
                e.update(what=alias(raw.get("what")),ok=bool(raw.get("ok")))
            elif kind == "write":
                if raw.get("by") == "command":
                    e["by"] = "command"
                if raw.get("sections"):
                    e["sections"] = [1]
            elif kind == "metric":
                e["value"] = 1
            elif kind == "result":
                e["result"] = {}
            yield e


def evaluator():
    """Run the same pure selection and folding functions as the page without its transport or DOM."""
    page = aiviz_page.PAGE.read_text()

    def extract(begin, end):
        return page[page.index(begin):page.index(end, page.index(begin))]

    return """input => {
    const events = JSON.parse(input);
    const BURST=500, STALE=600000, WARM=90000;
    """ + extract("const key = (inside, part)", "const memory =") + extract("function inBatch", "// Columns by") + extract("const changedSince", "const TAGS") + """
    const counts = {events:events.length, frames:0, switches:0, focusEvents:0, focusTargetsChanged:0,
                    focusSwitchedResult:0, outcomes:0, stalePromoted:0, staleSuppressed:0, batchSteps:0};
    let F, previous, focus;
    for (let i=0;i<events.length;) {
      const next = nextFrame(events,i), e=events[next-1];
      F = fold(events,next,F,i);
      if (next > i+1) counts.batchSteps++;
      i = next;
      const item = attention(F,'',F.now);
      const id = item ? key(item.inside,item.part?.id) : null;
      counts.frames++;
      if (previous && id && id !== previous) counts.switches++;
      if (e.kind==='focus' && e.part && !e.run) {
        const at = key(e.inside,e.part);
        counts.focusEvents++;
        if (focus && focus!==at) counts.focusTargetsChanged++;
        if (previous && id && id!==previous) counts.focusSwitchedResult++;
        focus=at;
      }
      previous=id;
      if (!['write','proof','metric','progress','result'].includes(e.kind)) continue;
      counts.outcomes++;
      const mode = 'shown_'+(item?.kind || 'none');
      counts[mode]=(counts[mode]||0)+1;
      if (item?.previous) counts.staleSuppressed++;
      if (item?.kind==='failure' && item.e.index !== i-1 && e.part !== item.part?.id) {
        counts.otherWorkBehindFailure=(counts.otherWorkBehindFailure || 0)+1;
        if (F.now-Date.parse(item.e.t) > WARM) {
          counts.behindOlderFailure=(counts.behindOlderFailure || 0)+1;
          const current=evidence(F.on[key(e.inside,e.part ?? null)]);
          const reason = !F.maps[e.inside || '']?.parts.some(p => p.id===e.part) ? 'notOnMap'
            : !current || current.e.index !== e.index ? 'priorOrInvalidated' : 'other';
          counts['behind_'+reason]=(counts['behind_'+reason]||0)+1;
        }
      }
      if (item?.alert) counts.olderFailureVisible=(counts.olderFailureVisible || 0)+1;
      if (item?.slot && ['metric','comparison','check','retest','result','failure'].includes(item.kind)
          && changedSince(item.e,item.slot.write)) counts.stalePromoted++;
    }
    return {...counts, automatic:F?.automatic || 0, agentResults:F?.supplied || 0};
    }"""


def analyze(live):
    totals = Counter()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        view = browser.new_page(offline=True)
        view.route("**/*", lambda route: route.abort())
        run = evaluator()
        for root in (live,live/".archive"):
            for file in sorted(root.glob("*/journal.jsonl")):
                stage = file.parent
                if root.is_symlink() or file.is_symlink() or stage.is_symlink() or stage.name.startswith("."):
                    continue
                try:
                    items = list(structure(file))
                except FileNotFoundError:
                    continue
                totals["archives" if root != live else "live"] += 1
                totals.update(view.evaluate(run,json.dumps(items, separators=(",", ":"))))
                for q in aiviz_choices.listed(stage):
                    totals["needsReply" if q["needsReply"] else "quietQuestions"] += 1
                usage = aiviz_usage.summary(stage)["totals"]
                if usage:
                    totals["metered"] += 1
                    totals["estimatedTokens"] += sum(v["arguments"]+v["context"] for v in usage.values())
        browser.close()
    return dict(sorted(totals.items()))


def stress(count):
    """Measure catch-up, history and one live update on an isolated, synthetic stage."""
    if count < 80:
        raise ValueError("Use at least 80 edits for two pages of file rows")
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        live, name = Path(folder), "Large"
        call(live, name, "show", title="Large change",
             parts=[dict(id="a",label="Samples",to=["b"]),dict(id="b",label="Export")])
        journal = live/name/"journal.jsonl"
        with journal.open("a") as stream:
            for i in range(count):
                event = dict(kind="write", t="2026-01-01T00:00:15.000000+00:00", part="a", who="main",
                             inside="", by="command", path=f"set-{i//2000}/sample{i}.bin", batch=str(i//1500),
                             new=True, added=None, removed=None)
                stream.write(json.dumps(event)+"\n")
        browser = pw.chromium.launch(channel="chrome",args=["--disable-gpu"])
        tab = browser.new_page(viewport={"width":1250,"height":850})
        errors = []
        tab.set_default_timeout(30000)
        tab.on("pageerror", lambda _:errors.append(True))
        tab.add_init_script("""window.__long=[];
          new PerformanceObserver(l => window.__long.push(...l.getEntries().map(e=>Math.round(e.duration))))
            .observe({entryTypes:['longtask']});""")
        with aiviz_page.serve(live,0) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                now = time.monotonic()
                tab.goto(aiviz_page.address(live,name,server.server_address[1]))
                tab.wait_for_function(f"S.folded==={count+1} && !S.catching")
                info = dict(loadMs=round((time.monotonic()-now)*1000),events=tab.evaluate("S.events.length"))
                tab.locator(".part[data-id=a]").click()
                info["files"] = tab.locator(".file").count()
                tab.locator("[data-more-files]").click()
                info["more"] = tab.locator(".file").count()
                tab.locator("#history").click()
                tab.locator("#scrub").press("Home")
                tab.locator("#play").click()
                tab.wait_for_function(f"S.cursor==={min(count,1500)+1}")
                tab.locator("#live").click()
                now = time.monotonic()
                call(live,name,"update",id="b",result={"type":"case","in":"Export","out":"Done"})
                tab.wait_for_function(f"S.folded==={count+2}")
                info.update(tailMs=round((time.monotonic()-now)*1000),longTasksMs=tab.evaluate("__long"),errors=len(errors))
            finally:
                browser.close()
                server.shutdown()
        return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("folder", nargs="?", type=Path)
    mode.add_argument("--stress", type=int, metavar="EDITS")
    args = parser.parse_args()
    print(json.dumps(analyze(args.folder) if args.folder else stress(args.stress),indent=2))
