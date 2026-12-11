#!/usr/bin/env python3
"""A stage: the folder that holds one session's picture.

It is live/<name>/: the live folder is AIVIZ_LIVE, or ~/.aiviz/live; <name>
is AIVIZ_NAME, or the name of the folder the session works in.

  view.json             the map as it stands
  inside/<part>.json    the map drawn inside a part
  journal.jsonl         everything that happened, a line each: what the page reads
  agents/<agent>.json   what the hooks remember of each agent
  seen.json             the files of the map as they were when last looked at:
                        what a command changed is found against it
  asks/<id>.json        a choice put to the person
  answers/<id>.json     the person's answer to it
  kept/                 the pictures that results and options show, as they were

The live folder is readable by its owner only. It holds .key, the key the
page's address carries, good for as long as the page's port is held without
a break.

The journal's lines, each with its time "t" and the map it is about
("inside": "" for the session's map, or the id of the part whose own map it
is):

  {"kind": "picture", "view": {"title", "parts"}}       a map drawn or changed
  {"kind": "result",  "part", "result": {a display}}    a part shown working
  {"kind": "write",   "part", "also", "who", "as", "path", "added", "removed", "new", "touched", "before", "after"}
                      a command's has "by": "command", and "gone" for a file it removed
  {"kind": "proof",   "part", "who", "as", "what", "ok", "line"}
  {"kind": "placed",  "part", "path"}                   a file given to a part after it was written
"""

import contextlib
import datetime
import json
import os
import pathlib
import re
import secrets
import time

MANIFEST = pathlib.Path(__file__).parent.parent / ".claude-plugin" / "plugin.json"
VERSION = json.loads(MANIFEST.read_text())["version"]  # of this copy of the plugin
LIVE = pathlib.Path(os.environ.get("AIVIZ_LIVE") or pathlib.Path.home() / ".aiviz" / "live")


def home(folder) -> str:
    """The folder a session started in, when the app says it; else the one given. A session
    and the agents it starts may work in another folder later: a repository below, a worktree."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or str(folder)


def name(folder, session: str = "") -> str:
    """The name of a session's stage: the name of the folder it started in and, when the app
    says which session it is, the start of the session's id, so that each session started in
    a folder has its own picture. `AIVIZ_NAME` names it outright."""
    if os.environ.get("AIVIZ_NAME"):
        return os.environ["AIVIZ_NAME"]
    mark = re.sub(r"[^0-9A-Za-z]", "", session)[:8]
    return pathlib.Path(home(folder)).name + (f"~{mark}" if mark else "")


def private(live: pathlib.Path) -> None:
    """Makes the live folder, for its owner's eyes only: it holds code."""
    live.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(live, 0o700)
    except OSError:
        pass


def key(live: pathlib.Path) -> str:
    """The key the page asks for, kept in the live folder."""
    try:
        return (live / ".key").read_text().strip()
    except OSError:
        return renew(live)


def renew(live: pathlib.Path) -> str:
    """Puts a new key in place of the one before, and returns it."""
    private(live)
    secret(live / ".key", secrets.token_urlsafe(16))
    return key(live)


def secret(path: pathlib.Path, text: str) -> None:
    """Writes a file for its owner's eyes only, whole or not at all."""
    beside = path.with_name(f"{path.name}.{os.getpid()}")
    with os.fdopen(os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as made:
        made.write(text)
    beside.replace(path)


def write(path: pathlib.Path, value) -> None:
    # Written beside and moved in, so the page never reads half a file.
    path.parent.mkdir(parents=True, exist_ok=True)
    beside = path.with_suffix(".part")
    beside.write_text(json.dumps(value))
    beside.replace(path)


def read(path: pathlib.Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


@contextlib.contextmanager
def alone(stage: pathlib.Path, what: str, patience: float = 3.0):
    """One hook at a time reads and writes [what] of a stage: the others wait their turn. A
    hook that ended without giving its turn back is waited for no longer than [patience]."""
    stage.mkdir(parents=True, exist_ok=True)
    turn, until = stage / f"{what}.turn", time.monotonic() + patience
    while True:
        try:
            os.close(os.open(turn, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            if time.monotonic() > until:
                break
            time.sleep(0.01)
    try:
        yield
    finally:
        turn.unlink(missing_ok=True)


def record(stage: pathlib.Path, event: dict) -> None:
    """Adds one line to the stage's journal, with the time."""
    stage.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(stage / "journal.jsonl", "a") as journal:
        journal.write(json.dumps({"t": now, **event}) + "\n")


def journal(stage: pathlib.Path) -> list[dict]:
    try:
        return [json.loads(line) for line in (stage / "journal.jsonl").read_text().splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError):
        return []


def written(events: list[dict]) -> dict:
    """Where each write landed: (inside, part) to the places in the journal
    of its writes, as (index, who, whether it is the part the write is
    recorded on, not one that only names a function it touched). A file
    placed later counts where it was placed."""
    placed = {event["path"]: event for event in events if event["kind"] == "placed"}
    found = {}
    for index, event in enumerate(events):
        if event["kind"] != "write":
            continue
        at = event if event.get("part") is not None else placed.get(event.get("path"), event)
        for part in [at.get("part"), *(at.get("also") or [])]:
            found.setdefault((at.get("inside") or "", part), []).append((index, event.get("who"), part == at.get("part")))
    return found


def picture(stage: pathlib.Path, inside) -> pathlib.Path:
    return stage / "inside" / (re.sub(r"[^\w.-]", "-", inside) + ".json") if inside else stage / "view.json"
