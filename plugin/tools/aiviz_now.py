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


def told(stage: pathlib.Path) -> dict:
    """What the journal tells: its title, its first and last times, the latest
    result of each kind, the last write, and, since agents record a focus
    before each call and idle when they end, when each agent's open focus began
    (0 once it ended); `open` is None in a journal that records no focus."""
    found = {"title": "", "first": 0, "changed": 0, "results": {}, "write": None, "open": None}
    with open(stage / "journal.jsonl", "rb") as journal:
        for line in journal:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            when = stamp(event.get("t"))
            found["first"] = found["first"] or when
            found["changed"] = when or found["changed"]
            if event.get("kind") in ("focus", "idle"):
                found["open"] = {**(found["open"] or {}), event.get("who", ""): when if event["kind"] == "focus" else 0}
            if event.get("inside"):
                continue
            kind = event.get("kind")
            if kind == "picture":
                found["title"] = (event.get("view") or {}).get("title", found["title"])
            elif kind == "proof" and event.get("what") in KINDS:
                found["results"][event["what"]] = {"ok": bool(event.get("ok")), "what": event["what"], "line": event.get("line", ""), "time": when}
            elif kind == "write":
                found["write"] = {"time": when, "who": event.get("who", ""), "as": event.get("as", "")}
    return found


def journal(stage: pathlib.Path, cache: dict) -> dict:
    """told(), read again only when the journal changed."""
    held = os.stat(stage / "journal.jsonl")
    mark = (held.st_ino, held.st_size, held.st_mtime_ns)
    kept = cache.get(str(stage))
    if not kept or kept[0] != mark:
        kept = cache[str(stage)] = (mark, told(stage))
    return kept[1]


def choices(stage: pathlib.Path) -> list[dict]:
    found = []
    for file in sorted((stage / "asks").glob("*.json")):
        asked = aiviz_stage.read(file)
        if asked:
            answered = aiviz_stage.read(stage / "answers" / file.name) or {}
            found.append({"id": asked.get("id", file.stem), "question": asked.get("question", ""), "leaning": bool(asked.get("leaning")), "waited": bool(asked.get("waited")), "answered": answered.get("choice")})
    return found


def changed(path: pathlib.Path) -> int:
    try:
        return path.stat().st_mtime_ns // 1_000_000
    except OSError:
        return 0


def state(stage: dict, now: int) -> str:
    if any(choice["answered"] is None for choice in stage["choices"]):
        return "needs you"
    if any(not result["ok"] for result in stage["results"].values()):
        return "tests failing"
    waiting = any(choice["waited"] and now - int(choice["id"]) // 1_000_000 < WAIT * 1000 for choice in stage["choices"] if str(choice["id"]).isdigit())
    if stage["open"] is None:
        busy = now - stage["active"] < WORKING * 1000
    else:  # an agent is at work from its focus until it ends: through a long command, and not after its turn
        busy = not stage["ended"] and any(began and now - began < STALE * 1000 for began in stage["open"].values())
    return "working" if busy or waiting else "quiet"


def summary(live: pathlib.Path, now: int, cache: dict) -> dict:
    stages = []
    for stage in sorted(live.iterdir()) if live.is_dir() else []:
        if stage.name.startswith(".") or not stage.is_dir() or stage.is_symlink() or not (stage / "view.json").is_file():
            continue
        try:
            read = journal(stage, cache)
        except OSError:
            continue
        alive = changed(stage / "alive")
        found = {"name": stage.name, **read, "ended": not alive or now - alive > ENDED * 1000, "active": max(changed(stage / name) for name in ACTIVE), "choices": choices(stage)}
        found["state"] = state(found, now)
        del found["open"]
        stages.append(found)
    needing = [stage for stage in stages if stage["state"] == "needs you"]
    first = max(needing or stages, key=lambda stage: stage["active"], default=None)
    # The token follows what a reader shows, and the moments a stage stops counting as working.
    shown = [{**stage, "recent": now - stage["active"] < WORKING * 1000} for stage in stages]
    token = hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:16]
    return {"now": now, "token": token, "look": first and first["name"], "stages": stages}
