"""A summary of every session, for a page or an app that follows several at once.

summary(live, now, cache) reads the stages in the live folder and says, for
each one with a map: its title, when it began and last changed, whether it has
ended, its choices, its latest test, build and lint results, who wrote last,
and one state the person can read at a glance: needs you, tests failing,
working (an agent is at a call, or, in a journal from before agents recorded
their focus, something changed in the last 90 seconds) or quiet. It also says which stage to
look at first, and a token that changes whenever any of that does.

What it decides here is decided once, for every reader: a page drawing tiles
and an app playing a sound for a choice see the same state.
"""

import datetime
import hashlib
import json
import os
import pathlib

import aiviz_choices
import aiviz_stage

WORKING = 90  # seconds since a session last did anything within which it counts as working, in a journal with no focus
STALE = 600  # seconds after which an agent's focus with nothing after it no longer counts, as on the page
ENDED = 180  # seconds without its server marking it alive after which a session has ended
WAIT = 600  # seconds a choice the agent waits on keeps its session working
KINDS = ("tests", "build", "lint")
ACTIVE = ("journal.jsonl", "agents", "asks", "answers", "view.json", "inside")  # what changes when a session acts


def stamp(given: str) -> int:
    """A journal time in milliseconds, or 0 for one that cannot be read."""
    try:
        return int(datetime.datetime.fromisoformat(given.replace("Z", "+00:00")).timestamp() * 1000)
    except (AttributeError, ValueError):
        return 0


def tell(found, event, offset):
    when, kind = stamp(event.get("t")), event["kind"]
    found["first"] = found["first"] or when
    found["changed"] = when or found["changed"]
    inside, part = event.get("inside") or "", event.get("part")
    if kind in ("focus", "idle"):
        found["open"] = {**(found["open"] or {}), event.get("who", ""): when if kind == "focus" else 0}
    if kind == "picture":
        view = event.get("view") or {}
        found["labels"][inside] = {item["id"]: item.get("label", item["id"]) for item in view.get("parts", [])}
        if not inside:
            found["title"] = view.get("title", found["title"])
    elif kind in ("write", "placed", "result"):
        for key in [part, *(event.get("also") or [])]:
            found["changes"].setdefault((inside, key), {})["write"] = offset
        if not inside and kind == "write":
            found["write"] = {"time": when, "who": event.get("who", ""), "as": event.get("as", "")}
    elif kind == "proof" and event.get("what") in KINDS:
        what, ok = event["what"], bool(event.get("ok"))
        checks = found["changes"].setdefault((inside, part), {}).setdefault("checks", {})
        if what not in checks or checks[what]["ok"] != ok:
            checks[what] = {"at": offset, "ok": ok}
        if not inside:
            found["results"][what] = {"ok": ok, "what": what, "line": event.get("line", ""), "time": when}


def journal(stage: pathlib.Path, cache: dict) -> dict:
    """Fold complete lines once per journal generation."""
    path = stage / "journal.jsonl"
    def mark(stat):
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    prior, found = cache.get(str(stage), (None, None))
    if mark(path.stat()) == prior:
        return found
    with open(path, "rb") as journal:
        held = os.fstat(journal.fileno())
        identity = aiviz_stage.generation(journal, held)
        if not prior or not identity or found["generation"] != identity or held.st_size <= prior[2]:
            found = {"title": "", "first": 0, "changed": 0, "results": {}, "write": None, "open": None,
                     "offset": 0, "generation": identity, "labels": {}, "changes": {}}
        journal.seek(found["offset"])
        while line := journal.readline():
            if not line.endswith(b"\n"):
                break
            found["offset"] += len(line)
            if event := aiviz_stage.event(line):
                tell(found, event, found["offset"])
        cache[str(stage)] = (mark(held), found)
        return found


def choices(stage: pathlib.Path) -> list[dict]:
    return [{key: ask.get(key) for key in ("id", "question", "leaning", "waited", "answered", "reply")} for ask in aiviz_choices.listed(stage)]


def changed(path: pathlib.Path) -> int:
    try:
        return path.stat().st_mtime_ns // 1_000_000
    except OSError:
        return 0


def state(stage: dict, now: int) -> str:
    if any(choice["answered"] is None and not choice.get("reply") for choice in stage["choices"]):
        return "needs you"
    if any(not result["ok"] for result in stage["results"].values()):
        return "tests failing"
    waiting = any(choice["waited"] and not choice.get("reply") and now - int(choice["id"]) // 1_000_000 < WAIT * 1000 for choice in stage["choices"] if str(choice["id"]).isdigit())
    if stage["open"] is None:
        busy = now - stage["active"] < WORKING * 1000
    else:  # an agent is at work from its focus until it ends: through a long command, and not after its turn
        busy = not stage["ended"] and any(began and now - began < STALE * 1000 for began in stage["open"].values())
    return "working" if busy or waiting else "quiet"


def summary(live: pathlib.Path, now: int, cache: dict, *, updates: bool = False) -> dict:
    stages = []
    for stage in sorted(live.iterdir()) if live.is_dir() else []:
        if stage.name.startswith(".") or not stage.is_dir() or stage.is_symlink() or not (stage / "view.json").is_file():
            continue
        try:
            read = journal(stage, cache)
        except OSError:
            continue
        alive = changed(stage / "alive")
        active = max(changed(stage / name) for name in ACTIVE)
        found = {"name": stage.name, **{key: read[key] for key in ("title", "first", "changed", "results", "write", "open")},
                 "ended": now - (alive or active) > ENDED * 1000, "active": active, "choices": choices(stage)}
        found["results"] = dict(found["results"])
        found["state"] = state(found, now)
        del found["open"]
        if updates:
            found["review"] = {
                "generation": read["generation"], "offset": read["offset"],
                "parts": [{"inside": inside, "part": part, "label": read["labels"].get(inside, {}).get(part),
                           "write": change.get("write", 0), "checks": dict(change.get("checks", {}))}
                          for (inside, part), change in read["changes"].items()],
            }
        stages.append(found)
    for missing in cache.keys() - {str(live / stage["name"]) for stage in stages}:
        del cache[missing]
    needing = [stage for stage in stages if stage["state"] == "needs you"]
    # First a session that needs the person, then one still running, then any: the latest of them.
    running = [stage for stage in stages if not stage["ended"]]
    first = max(needing or running or stages, key=lambda stage: stage["active"], default=None)
    # The token follows what a reader shows, and the moments a stage stops counting as working.
    shown = [{**stage, "recent": now - stage["active"] < WORKING * 1000} for stage in stages]
    token = hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:16]
    return {"now": now, "token": token, "look": first and first["name"], "stages": stages}
