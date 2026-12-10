#!/usr/bin/env python3
"""The MCP server an agent draws its work with (stdio).

  show     the map of the thing being worked on: its parts, what each
           feeds, where each lives, and what is planned for each
  update   one part: added, changed, or shown working with a result
  ask      a choice put to the person, answered on the page

What it draws goes to the session's stage (aiviz_stage.py). While it runs it
also serves the page the person watches (aiviz_page.py).

  {"mcpServers": {"aiviz": {"command": "python3", "args": ["<this file>"]}}}
"""

import json
import math
import os
import pathlib
import shutil
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_choices
import aiviz_page
import aiviz_stage

LIVE = aiviz_stage.LIVE
WAIT = float(os.environ.get("AIVIZ_WAIT", 600))  # seconds an ask waits for its answer
PLANS = ["new", "change", "remove"]
MOST_PARTS = 14
MOST_FILES = 8
LONGEST = {"title": 80, "label": 30, "note": 70}
DISPLAYS = ["case", "same", "number", "pictures", "table", "snippet", "chart", "preview"]
SHAPES = ["map", "board", "story"]
SERIES = (2, 200)  # values in a chart's series, fewest and most
LINES = 4  # series in a chart, at most
KEPT = 1200  # characters kept on each side of a snippet
SHORT = 300  # characters of each side of a case
LARGEST = 6000  # characters of a result
PAGE = 60_000  # characters of a preview's HTML
TALL = (60, 720)  # pixels of a preview's height, least and most
HEAVIEST = 20_000_000  # bytes of a picture
PICTURES = [(b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF87a", ".gif"), (b"GIF89a", ".gif")]

INSTRUCTIONS = """\
The person follows this session on a page, by looking, not by reading your messages. \
Keep one picture of the thing you are working on current there, without being asked.

- Before you change anything in a task of more than a few steps, and before you propose such \
a change and wait for the person's word, call `show` with a map of \
the thing as it is: its parts as the person would name them (modules, files, stages, sections), \
`to` for what each feeds or is used by, `files` for where each lives (its source and its tests), \
and `names` when a part is a function or a class inside a file. \
On each part you intend to touch give `plan` (new, change or remove) and a note of a few words \
saying how. Draw the parts you will touch and their neighbours: not the whole repository, and \
not your steps.
- Your changes land on the map by themselves, by file, and so do test results. Do not report them.
- When a part works, show it: `update` with a `result`, in the same message as your next action. \
One real case through it (what goes in, what comes out, and what came out before if that \
changed), or a number before and after, or a picture before and after. When a part changed \
shape but not behaviour, the result is `same`, once its tests have passed.
- Show a thing as it looks when the person would look at it: a page, a screen or a game is a \
`preview` (its HTML, drawn live; the person can click it) or a picture. What code does is one \
real case; a measure is a number or a chart; a snippet or a table only when the thing is code \
or data.
- A file you change that is on no part means the map is short: add the part with `update`, or \
give the file to the part it belongs to.
- When the work needs the person's decision, call `ask` with the options; do not put the \
question in your message. Show every option, the ones you would not take as much as the one you \
recommend: `shows` with what it gives, on a case where the options differ (a preview of each, \
one real case through it, a number, a picture), `parts` with what it changes on the map. Mark as `sketch` what you have not run or built. \
Give no option for "something else" or "let me ask first": the page lets the person write back \
on any choice, and you get their words at once. A plain go-ahead with nothing to compare \
(commit, continue, yes or no) is not a choice for the page: end your message with it.
- Use the real names of things. A label is a few words, at most 30 characters; a note or a \
caption is one line, at most 70 and 80. No prose.
- If you start subagents, tell each which part is theirs. Their changes land on the map as \
yours do, and each shows its own part with `update`. A part too large for one box gets its own \
map: `show` with `inside` set to its id.
"""

PART = {
    "type": "object",
    "required": ["id", "label"],
    "properties": {
        "id": {"type": "string", "description": "A short name to update it by, e.g. parser."},
        "label": {"type": "string", "description": f"Its real name, in a few words: at most {LONGEST['label']} characters."},
        "files": {"type": "array", "items": {"type": "string"}, "description": f"Where it lives: files or folders, its tests included; at most {MOST_FILES}, name a folder for more. Changes to them land on this part."},
        "names": {"type": "array", "items": {"type": "string"}, "description": f"The functions or classes it is, when it is finer than a file; at most {MOST_FILES}. Changes to them land on this part."},
        "plan": {"type": "string", "enum": PLANS, "description": "What you intend for it; leave out for a part you will not touch."},
        "note": {"type": "string", "description": f"How it will change, or what it is, in one line: at most {LONGEST['note']} characters."},
        "to": {"type": "array", "items": {"type": "string"}, "description": "Ids of the parts it feeds or is used by, as the thing will be."},
        "to_before": {"type": "array", "items": {"type": "string"}, "description": "The same as the thing is now, when your work changes it."},
    },
}
INSIDE = {"type": "string", "description": "The id of the part whose own map this is about."}
RESULT = {
    "type": "object",
    "description": (
        "What the person looks at to see that this part works, in place of words. One of: "
        '{"type": "case", "in": "<what goes in>", "out": "<what comes out>", "was": "<what came out before, if it changed>", "refused": true when the part rightly turns the input down}; '
        '{"type": "same", "caption": "<what stays as it was>"} for a part whose shape changed and behaviour did not, once its tests have passed; '
        '{"type": "number", "unit": "ms", "bars": [{"label": "Before", "value": 48, "tone": "before"}, {"label": "After", "value": 24, "tone": "after"}]}; '
        '{"type": "pictures", "after": "<image file: PNG, JPEG, GIF or WebP>", "before": "<image file, optional>"}; '
        '{"type": "table", "columns": ["", "A", "B"], "rows": [["first", 11, {"before": 10, "after": 11}]]}; '
        '{"type": "preview", "html": "<a small page: its HTML, CSS and script in one>", "height": <pixels, 60 to 720>} or {"type": "preview", "file": "<an HTML file>"} '
        "for what is seen: a page, a screen, a game, drawn live in a frame the person can click, about 260 pixels wide in a choice; it reaches no network and no file, so keep it whole in itself; "
        '{"type": "snippet", "after": "<a few lines>", "before": "<optional>"}; '
        '{"type": "chart", "unit": "ms", "series": [{"label": "before", "values": [180, 905, 930]}, {"label": "after", "values": [930, 240, 181]}], "mark": <optional index of the moment that matters>} for a measure over time. '
        'Any of them may have a "caption", at most 80 characters. Not for files changed or test results: those are recorded by themselves.'
    ),
}
TOOLS = [
    {
        "name": "show",
        "description": "Draws the map the person watches, replacing the last one: the parts of the thing being worked on, what each feeds, where each lives, and what you plan for each. Call it before starting a task of more than a few steps.",
        "inputSchema": {
            "type": "object",
            "required": ["title", "parts"],
            "properties": {
                "title": {"type": "string", "description": f"What is being done, in a line: at most {LONGEST['title']} characters."},
                "parts": {"type": "array", "items": PART, "description": f"At most {MOST_PARTS}."},
                "shape": {
                    "type": "string",
                    "enum": SHAPES,
                    "description": (
                        "How the parts are best seen: map when they feed each other (code, architecture, a pipeline); "
                        "board when they are independent pieces (the sections of a page, slides, the files of a sweep); "
                        "story when the work is an investigation: one part per finding, in order, plan remove on a lead you ruled out. "
                        "Leave it out and the page draws a map when parts link, a board when they do not."
                    ),
                },
                "inside": INSIDE,
            },
        },
    },
    {
        "name": "update",
        "description": "One part of the map: shows it working with a result, changes what is drawn of it, or adds it (a new id with a label). Send it in the same message as your next action.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "result": RESULT,
                **{key: PART["properties"][key] for key in ("label", "files", "names", "plan", "note", "to", "to_before")},
                "gone": {"type": "boolean", "description": "True to take a part drawn by mistake off the map."},
                "inside": INSIDE,
            },
        },
    },
    {
        "name": "ask",
        "description": "Puts a choice to the person, who answers it on the page, looking at what each option shows. With wait (the default) it returns the option chosen, or, after a while with no answer, says so: go on with what does not depend on it, the answer reaches you when it comes. Without wait you go ahead with the option you recommend and are told if the person changes it.",
        "inputSchema": {
            "type": "object",
            "required": ["question", "options", "recommend"],
            "properties": {
                "question": {"type": "string", "description": "The decision, in a line."},
                "options": {
                    "type": "array",
                    "description": "Two to four.",
                    "items": {
                        "type": "object",
                        "required": ["label", "why"],
                        "properties": {
                            "label": {"type": "string", "description": "A few words."},
                            "why": {"type": "string", "description": "What it gives and costs, in a line."},
                            "shows": {
                                "type": "object",
                                "description": "What the person looks at for this option, as a result is given to update: a preview, a case, a number, a chart, a snippet, a table or pictures (not same). Give one to every option, in the same kind where you can and on a case where they differ, so they compare side by side.",
                            },
                            "parts": {
                                "type": "array",
                                "description": "What this option changes on the map, shown when the person points at it: for a part that is there, its id and a plan (change or remove); for one it adds, a new id, a label and what it leads to.",
                                "items": {
                                    "type": "object",
                                    "required": ["id"],
                                    "properties": {
                                        "id": {"type": "string"},
                                        "label": {"type": "string", "description": f"For a part this option adds: at most {LONGEST['label']} characters."},
                                        "plan": {"type": "string", "enum": PLANS, "description": "For a part that is on the map: change (the default) or remove."},
                                        "note": {"type": "string", "description": f"How, in one line: at most {LONGEST['note']} characters."},
                                        "to": {"type": "array", "items": {"type": "string"}, "description": "What it leads to with this option."},
                                        "shows": {"type": "object", "description": "What this part shows with this option, as a result is given to update (not same): drawn inside its card while the option is selected, e.g. its code or what comes out of it."},
                                    },
                                },
                            },
                            "sketch": {"type": "boolean", "description": "True when what this option shows is not run or built: a mock-up, an expected value."},
                        },
                    },
                },
                "recommend": {"type": "string", "description": "The label of the option you would take."},
                "part": {"type": "string", "description": "The id of the part it is about."},
                "wait": {"type": "boolean", "description": "False when you go ahead with your recommendation meanwhile."},
                "inside": INSIDE,
            },
        },
    },
]


def faults(view: dict) -> list[str]:
    """What keeps a map from being one: too much of it, or words in place of names."""
    found = []
    parts = view.get("parts") or []
    if not parts:
        found.append("a map has parts")
    if len(parts) > MOST_PARTS:
        found.append(f"{len(parts)} parts: draw at most {MOST_PARTS}, the ones you touch and their neighbours")
    ids = [part.get("id") for part in parts]
    if len(set(ids)) != len(ids):
        found.append("two parts share an id")
    for where, value in [("title", view.get("title", ""))] + [
        (f"{key} of {part.get('id')}", part.get(key) or "") for part in parts for key in ("label", "note")
    ]:
        most = LONGEST[where.split(" ")[0]]
        if len(value) > most:
            found.append(f"the {where} is {len(value)} characters: at most {most}")
    for part in parts:
        if part.get("plan") not in [None, *PLANS]:
            found.append(f"the plan of {part.get('id')} is one of {', '.join(PLANS)}, or left out")
        if len(part.get("files") or []) > MOST_FILES:
            found.append(f"{part.get('id')} names {len(part['files'])} files: at most {MOST_FILES}, name the folder")
        if len(part.get("names") or []) > MOST_FILES:
            found.append(f"{part.get('id')} names {len(part['names'])} functions: at most {MOST_FILES}, split the part")
        for key in ("to", "to_before"):
            for after in part.get(key) or []:
                if after not in ids:
                    found.append(f"{part.get('id')} leads to {after}, which is not a part")
    return found


def pictured(head: bytes):
    """The kind of picture a file is, by how it starts: its suffix, or None."""
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return next((suffix for start, suffix in PICTURES if head.startswith(start)), None)


def kept(stage: pathlib.Path, path: str) -> str:
    """Copies a picture a result shows into the stage, so it stays as it was;
    its name there. Only a picture is copied: the page serves what is kept,
    so no other file of the machine may be put there."""
    source = pathlib.Path(path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"no file {path}")
    with open(source, "rb") as file:
        suffix = pictured(file.read(12))
    if not suffix:
        raise ValueError(f"{path} is not a picture: PNG, JPEG, GIF or WebP")
    if source.stat().st_size > HEAVIEST:
        raise ValueError(f"{path} is over {HEAVIEST // 1_000_000} MB")
    name = f"{time.time_ns()}{suffix}"
    (stage / "kept").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, stage / "kept" / name)
    return f"kept/{name}"


def proven(stage: pathlib.Path, inside: str, part: str) -> None:
    """A part that says it behaves as before has changed, and tests have passed since; ValueError otherwise."""
    events = aiviz_stage.journal(stage)
    writes = aiviz_stage.written(events).get((inside, part))
    if not writes:
        raise ValueError(f"nothing has changed on {part}, so there is nothing to call the same")
    if not any(event["kind"] == "proof" and event.get("ok") for event in events[writes[-1][0] :]):
        raise ValueError(f"no passing test result is recorded since {part} last changed: run its tests first")


def result(stage: pathlib.Path, given: dict, inside: str = "", part: str = "") -> dict:
    """A result as the page shows it, its files kept; ValueError says what is wrong with it."""
    shown = dict(given)
    kind = shown.get("type")
    if kind not in DISPLAYS:
        raise ValueError(f"a result's type is one of {', '.join(DISPLAYS)}")
    if len(shown.get("caption") or "") > LONGEST["title"]:
        raise ValueError(f"the caption is at most {LONGEST['title']} characters")
    if kind == "case":
        if "in" not in shown or "out" not in shown:
            raise ValueError('a case needs "in" and "out"')
        for side in ("in", "out", "was"):
            if side in shown:
                shown[side] = str(shown[side])
                if len(shown[side]) > SHORT:
                    raise ValueError(f'the "{side}" of a case is at most {SHORT} characters: pick a small real case')
    elif kind == "same":
        if not shown.get("caption"):
            raise ValueError('same needs a "caption": what stays as it was')
        proven(stage, inside, part)
    elif kind == "pictures":
        if not shown.get("after"):
            raise ValueError('pictures need "after", an image file')
        for side in ("before", "after"):
            if shown.get(side):
                shown[side] = kept(stage, shown[side])
    elif kind == "snippet":
        for side in ("before", "after"):
            if shown.get(side):
                shown[side] = str(shown[side])[:KEPT]
    elif kind == "number" and not shown.get("bars"):
        raise ValueError('a number needs "bars": [{"label", "value"}]')
    elif kind == "table" and not (shown.get("columns") and shown.get("rows")):
        raise ValueError('a table needs "columns" and "rows"')
    elif kind == "chart":
        charted(shown)
    elif kind == "preview":
        previewed(shown)
    if kind != "preview" and len(json.dumps(shown)) > LARGEST:
        raise ValueError(f"a result is at most {LARGEST} characters: show the part of it that matters")
    return shown


def previewed(shown: dict) -> None:
    """A preview's page, read from its file when it names one, and checked; ValueError says what is wrong."""
    if shown.get("file"):
        source = pathlib.Path(str(shown["file"])).expanduser().resolve()
        if not source.is_file():
            raise ValueError(f"no file {shown['file']}")
        if source.suffix.lower() not in (".html", ".htm"):
            raise ValueError(f"{shown['file']} is not an HTML file")
        if source.stat().st_size > 4 * PAGE:
            raise ValueError(f"a preview's HTML is at most {PAGE} characters")
        shown["html"], shown["file"] = source.read_text(errors="replace"), source.name
    if not isinstance(shown.get("html"), str) or not shown["html"].strip():
        raise ValueError('a preview needs "html", the page to draw, or "file", an HTML file')
    if len(shown["html"]) > PAGE:
        raise ValueError(f"a preview's HTML is at most {PAGE} characters: draw the part that matters")
    tall = shown.get("height", TALL[0])
    if not isinstance(tall, int) or isinstance(tall, bool) or not TALL[0] <= tall <= TALL[1]:
        raise ValueError(f"a preview's height is a number of pixels from {TALL[0]} to {TALL[1]}")


def charted(shown: dict) -> None:
    """A chart's series, checked; ValueError says what is wrong."""
    series = shown.get("series")
    if not isinstance(series, list) or not series:
        raise ValueError('a chart needs "series": [{"label", "values": [numbers]}]')
    if len(series) > LINES:
        raise ValueError(f"a chart has at most {LINES} series")
    for line in series:
        values = line.get("values") if isinstance(line, dict) else None
        if not isinstance(values, list) or not SERIES[0] <= len(values) <= SERIES[1]:
            raise ValueError(f"each series of a chart has at least {SERIES[0]} and at most {SERIES[1]} values")
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
            raise ValueError("a chart's values are numbers")
        if not all(math.isfinite(value) for value in values):
            raise ValueError("a chart's values are finite numbers")
        if len(str(line.get("label") or "")) > LONGEST["label"]:
            raise ValueError(f"a series' label is at most {LONGEST['label']} characters")
    if len(str(shown.get("unit") or "")) > 12:
        raise ValueError("a chart's unit is at most 12 characters")
    longest = max(len(line["values"]) for line in series)
    if "mark" in shown and (not isinstance(shown["mark"], int) or isinstance(shown["mark"], bool) or not 0 <= shown["mark"] < longest):
        raise ValueError(f"a chart's mark is the index of a value, from 0 to {longest - 1}")


WORDS = set()  # the choices sent back once for showing nothing: (stage, question)


def changes(view, option: dict) -> list[dict]:
    """What an option changes on a map, checked against it; ValueError says what is wrong."""
    if view is None:
        raise ValueError("there is no map yet for an option to change: call show first")
    by = {part["id"]: part for part in view["parts"]}
    found, under = [], [dict(part) for part in view["parts"]]
    for given in option["parts"]:
        change = {key: given[key] for key in ("id", "label", "plan", "note", "to", "shows") if key in given}
        there = by.get(change.get("id"))
        if there is None:
            if not change.get("id") or not change.get("label"):
                raise ValueError(f"{option.get('label')} adds a part with no id or no label")
            change["plan"] = "new"
            under.append(change)
        else:
            change.setdefault("plan", "change")
            if change["plan"] not in ("change", "remove"):
                raise ValueError(f"{option.get('label')} names {change['id']}, which is on the map: it changes it or removes it")
            next(part for part in under if part["id"] == change["id"]).update(change)
        found.append(change)
    faulty = faults({"title": view.get("title", ""), "parts": under})
    if faulty:
        raise ValueError(f"with {option.get('label')}, " + "; ".join(faulty))
    return found


def ask(stage: pathlib.Path, given: dict, wait: float) -> tuple[str, bool]:
    options = [dict(option) for option in given.get("options") or []]
    labels = [option.get("label") for option in options]
    if not 2 <= len(options) <= 4:
        return "A choice has two to four options.", True
    if given.get("recommend") not in labels:
        return f"Recommend one of the options by its label: {', '.join(map(str, labels))}.", True
    # Every option is shown, or none is: the one recommended must not look better for being the only one drawn.
    bare = [str(option.get("label")) for option in options if not option.get("shows") and not option.get("parts")]
    told = (str(stage), given.get("question", ""))
    if bare and (len(bare) < len(options) or told not in WORDS):
        if len(bare) == len(options):
            WORDS.add(told)
        only = "No option shows" if len(bare) == len(options) else f"{', '.join(bare)} shows nothing, while the other options show"
        again = " If this choice is between words and there is nothing to look at, send it again as it is." if len(bare) == len(options) else ""
        return (
            f"Not asked: {only} something the person can look at. Give every option `shows` (a preview, one real case through it, "
            "a number, a snippet, a table or pictures, the same kind for each where you can) or `parts` (what it changes on the map), "
            f"and mark with `sketch` what you have not run or built.{again}"
        ), True
    looks = {}
    for option in options:
        if isinstance(option.get("shows"), dict):
            look = json.dumps({key: value for key, value in option["shows"].items() if key != "caption"}, sort_keys=True, default=str)
            looks.setdefault(look, []).append(str(option.get("label")))
    twins = next((same for same in looks.values() if len(same) > 1), None)
    if twins:
        return (
            f"Not asked: {' and '.join(twins)} show the same thing, so the person cannot tell them apart. Show each on a case "
            "where they differ (an input that comes out differently, a page that looks different); when nothing the person "
            "can see differs, give those options `parts` only, or no `shows`."
        ), True
    view = aiviz_stage.read(aiviz_stage.picture(stage, given.get("inside") or ""))
    try:
        for option in options:
            if option.get("parts"):
                option["parts"] = changes(view, option)
        for option in options:
            for shown in [option] + list(option.get("parts") or []):
                if shown.get("shows"):
                    if not isinstance(shown["shows"], dict):
                        raise ValueError("what an option or one of its parts shows is a result: an object with a type")
                    if shown["shows"].get("type") == "same":
                        raise ValueError("an option shows a case, a number, a snippet, a table, a chart or pictures, not same")
                    shown["shows"] = result(stage, shown["shows"])
    except ValueError as fault:
        return f"Not asked: {fault}.", True
    waits = given.get("wait", True)
    asked = {
        "id": str(time.time_ns()),
        "question": given.get("question", ""),
        "recommend": given["recommend"],
        "leaning": not waits,
        "options": options,
        "part": given.get("part"),
        "inside": given.get("inside") or "",
        "agent": given.get("agent") or "main",
        "waited": waits,
        "wait_until": time.time() + wait if waits else 0,
        "messages": [],
    }
    file = stage / "asks" / f"{asked['id']}.json"
    aiviz_stage.write(file, asked)
    if not waits:
        return f"Shown. Go ahead with {asked['recommend']}; you are told if the person changes it.", False
    until = time.monotonic() + wait
    while time.monotonic() < until:
        _, replies = aiviz_choices.hand(stage, file, waiting=True)
        if replies:
            return choice_reply(replies), False
        time.sleep(0.2)
    # From here the hooks carry the answer to the agent when it comes.
    _, replies = aiviz_choices.hand(stage, file, waiting=True, release=True)
    if replies:
        return choice_reply(replies), False
    return "No answer yet. Go on with what does not depend on it; the answer reaches you when it comes.", False


def choice_reply(replies: list[dict]) -> str:
    words = [f'They wrote on the page: "{reply["says"]}".' for reply in replies if reply.get("says")]
    chosen = next((reply["choice"] for reply in replies if "choice" in reply), None)
    if chosen is not None:
        return " ".join([*words, f"The person chose: {chosen}."])
    return " ".join(["The person has not chosen.", *words, "Answer them in your message. The choice stays on the page; their answer reaches you when it comes."])


DRAWING = threading.Lock()
SHOWN = threading.Event()  # this session has drawn its first map
STAGES = set()  # the stages this session has drawn to: kept alive while it runs
ALIVE_EVERY = 60  # seconds between two marks that a session is alive


def alive(live: pathlib.Path, names) -> None:
    """Marks that the session drawing to these stages still runs: the page tells
    a session that ended from one that is busy by this, not by its last change."""
    for name in list(names):
        if (live / name).is_dir():
            try:
                (live / name / "alive").touch()
            except OSError:
                pass


def heartbeat(live: pathlib.Path, names, every: float, stop: threading.Event) -> None:
    while not stop.wait(every):
        alive(live, names)


def call(tool: str, given: dict, live: pathlib.Path, name: str, wait: float = WAIT) -> tuple[str, bool]:
    """Does what a tool call asks; the text for the agent, and whether it was refused."""
    stage = live / name
    # One map is changed at a time; a choice waits outside.
    with DRAWING:
        text, refused = draw(tool, given, stage)
    return ask(stage, given, wait) if tool == "ask" and not refused else (text, refused)


def draw(tool: str, given: dict, stage: pathlib.Path) -> tuple[str, bool]:
    inside = given.get("inside") or ""
    file = aiviz_stage.picture(stage, inside)
    if tool not in ("show", "update", "ask"):
        return f"No tool {tool}.", True
    if inside:
        ids = [part["id"] for part in (aiviz_stage.read(stage / "view.json") or {}).get("parts", [])]
        if not ids:
            return "The session has drawn no map yet, so there is no part to draw inside.", True
        if inside not in ids:
            return f"No part {inside} to draw inside. The parts are: {', '.join(ids)}.", True
    if tool == "show":
        view = {"title": given.get("title", ""), "parts": given.get("parts") or []}
        if "shape" in given:
            if given["shape"] not in SHAPES:
                return "Not drawn: a shape is one of map, board or story, or left out.", True
            view["shape"] = given["shape"]
        return keep(stage, inside, view, None, given)
    view = aiviz_stage.read(file)
    named = given.get("id") if tool == "update" else given.get("part")
    if tool == "ask" and not named:
        return "", False
    if view is None:
        return "There is no map yet: call show first.", True
    listed = ", ".join(part["id"] for part in view["parts"])
    part = next((part for part in view["parts"] if part["id"] == named), None)
    if tool == "ask":
        return ("", False) if part else (f"No part {named}. The parts are: {listed}.", True)
    if part is None:
        if not given.get("label") or given.get("gone"):
            return f"No part {named}. The parts are: {listed}. To add one, give it a label.", True
        part = {"id": named}
        view["parts"].append(part)
    if given.get("gone"):
        view["parts"].remove(part)
        for other in view["parts"]:
            for key in ("to", "to_before"):
                if named in (other.get(key) or []):
                    other[key] = [after for after in other[key] if after != named]
    else:
        part.update({key: given[key] for key in ("label", "files", "names", "plan", "note", "to", "to_before") if key in given})
    return keep(stage, inside, view, given.get("result"), given)


def keep(stage: pathlib.Path, inside: str, view: dict, shows, given: dict) -> tuple[str, bool]:
    """Keeps a map that is one, and the result that came with it."""
    found = faults(view)
    if found:
        return "Not drawn: " + "; ".join(found) + ".", True
    shown = None
    if shows:
        try:
            shown = result(stage, shows, inside, given["id"])
        except ValueError as fault:
            return f"Not drawn: {fault}.", True
    aiviz_stage.write(aiviz_stage.picture(stage, inside), view)
    aiviz_stage.record(stage, {"kind": "picture", "inside": inside, "view": view})
    if shown:
        aiviz_stage.record(stage, {"kind": "result", "inside": inside, "part": given["id"], "result": shown})
    return "Drawn.", False


def answer(message: dict):
    method = message.get("method")
    if method == "initialize":
        return {
            "protocolVersion": message.get("params", {}).get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "aiviz", "version": aiviz_stage.VERSION},
            "instructions": INSTRUCTIONS,
        }
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        params = message.get("params", {})
        given = dict(params.get("arguments") or {})
        # The session: as the hook adds it to the call, else as Claude Code tells its server.
        session = str(given.pop("session", "") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "")
        meta = params.get("_meta") or {}
        native, thread = meta.get("sessionId"), meta.get("threadId")
        if native and thread:
            session = str(native)
            given["agent"] = str(thread) if thread != native else "main"
        root = aiviz_stage.session_root(LIVE, session, "" if native and thread else pathlib.Path.cwd())
        if not root:
            return {"content": [{"type": "text", "text": "Trust the aiviz hooks with /hooks so aiviz can find your project."}], "isError": True}
        name = aiviz_stage.name(root, session)
        text, refused = call(params.get("name"), given, LIVE, name)
        STAGES.add(name)
        alive(LIVE, [name])
        if params.get("name") == "show" and not refused and not given.get("inside") and not SHOWN.is_set():
            SHOWN.set()  # once a session: a person who closed the page is not given it again
            aiviz_page.shows(LIVE, name)
        return {"content": [{"type": "text", "text": text}], "isError": refused}
    if method == "ping":
        return {}
    return None


def main() -> int:
    out = threading.Lock()
    threading.Thread(target=aiviz_page.keep, args=(LIVE,), daemon=True).start()
    threading.Thread(target=heartbeat, args=(LIVE, STAGES, ALIVE_EVERY, threading.Event()), daemon=True).start()

    def reply(message: dict) -> None:
        found = answer(message)
        sent = {"jsonrpc": "2.0", "id": message["id"]}
        if found is None:
            sent["error"] = {"code": -32601, "message": f"No method {message.get('method')}"}
        else:
            sent["result"] = found
        with out:
            sys.stdout.write(json.dumps(sent) + "\n")
            sys.stdout.flush()

    for line in sys.stdin:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in message:
            continue  # a notification
        if message.get("method") == "tools/call":
            # A choice waits for the person; the drawing goes on meanwhile.
            threading.Thread(target=reply, args=(message,), daemon=True).start()
        else:
            reply(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
