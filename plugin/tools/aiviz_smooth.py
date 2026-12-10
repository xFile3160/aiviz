#!/usr/bin/env python3
"""How closely the page follows what the agents do: a session's actions,
from its transcript, scored against what the page lights from its journal.

  python3 aiviz_smooth.py <transcript.jsonl> [<stage folder>]

The stage folder is the session's, ~/.aiviz/live/<folder>~<first 8 of the
session's id>, found from the transcript's name when it is not given.

An action is one tool call: when it was made, when its result came back, who
made it (the session, or an agent it started), and the part of the session's
map it works on: the part whose files name the file it reads, searches or
writes, or that its command names, on the map as it stood then. A call that
names no file of the map is not scored: nothing says which part it is about.

The page is modelled two ways from the same journal:

  focus    what the page shows since focus is recorded: a part is lit from
           the focus an agent records as a call starts until that agent's
           next focus, its end, or ten minutes with nothing after it; calls
           an agent makes together (focus within half a second of its last)
           are lit together, until the agent moves on
  writes   what it showed before: a part is lit for 90 seconds after a
           write lands on it

and scored the same way:

  right    the share of the time actions ran during which their part was lit
  reaction from an action's start to its part lit for it: by that agent's
           focus, or switched on after the action began, not left on from
           before; median and 95th percentile, of the actions not missed
  missed   actions whose part was never lit for them while they ran
  blind    the longest time an action ran with its part not lit

A score is about the journal, not about the page's own delay in hearing of
it: that is measured apart (the page follows the journal as it is written).
"""

import datetime
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_changes
import aiviz_hook
import aiviz_stage

WARM = 90.0  # seconds a part stayed lit after a write, before focus was recorded
STALE = 600.0  # seconds a focus counts with nothing after it
BURST = 0.5  # seconds within which an agent's calls are made together, as the page groups them


def moment(text: str) -> float:
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def files(tool: str, given: dict, root: str) -> list[str]:
    """The files a call names, as the hook reads them."""
    found = [given[key] for key in ("file_path", "notebook_path", "path") if isinstance(given.get(key), str) and given[key]]
    if tool == "apply_patch":
        found += [change["path"] for change in aiviz_changes.patched(str(given.get("command", "")), root)]
    elif isinstance(given.get("command"), str):
        found += aiviz_hook.words(given["command"])
    return [os.path.normpath(os.path.join(root, path)) for path in found]


def actions(transcript: pathlib.Path) -> list[dict]:
    """The tool calls of a session and of the agents it started: {t, end, who, tool, input, cwd}."""
    calls, done = {}, {}
    sources = [transcript] + sorted((transcript.parent / transcript.stem / "subagents").glob("*.jsonl"))
    for source in sources:
        for line in source.read_text().splitlines():
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict) or not message.get("timestamp"):
                continue
            content = (message.get("message") or {}).get("content")
            who = (message.get("agentId") if message.get("isSidechain") else None) or "main"
            for piece in content if isinstance(content, list) else []:
                if not isinstance(piece, dict):
                    continue
                if piece.get("type") == "tool_use":
                    calls[piece.get("id")] = {"t": moment(message["timestamp"]), "who": who, "tool": piece.get("name", ""), "input": piece.get("input") or {}, "cwd": message.get("cwd") or ""}
                elif piece.get("type") == "tool_result":
                    done[piece.get("tool_use_id")] = moment(message["timestamp"])
    found = []
    for key, call in calls.items():
        if key in done and done[key] > call["t"]:
            found.append({**call, "end": done[key]})
    return sorted(found, key=lambda call: call["t"])


def expect(calls: list[dict], events: list[dict], home: str) -> list[dict]:
    """The calls that name a file of the session's map as it stood when they were made, each with its part."""
    pictures = [(moment(event["t"]), event["view"]["parts"]) for event in events if event["kind"] == "picture" and not event.get("inside")]
    scored = []
    for call in calls:
        drawn = [parts for at, parts in pictures if at <= call["t"]]
        if not drawn:
            continue
        roots = (home, call["cwd"] or home)
        for path in files(call["tool"], call["input"], roots[-1]):
            part = aiviz_hook.owner(drawn[-1], path, roots)
            if part:
                scored.append({**call, "part": part})
                break
    return scored


def spans(events: list[dict], model: str) -> list[tuple]:
    """When each part of the session's map is lit: (start, end, part, who)."""
    lit = []
    if model == "writes":
        for event in events:
            if event["kind"] == "write" and event.get("part") and not event.get("inside"):
                at = moment(event["t"])
                lit += [(at, at + WARM, part, event.get("who")) for part in [event["part"], *(event.get("also") or [])]]
        return lit
    group, latest = {}, {}  # who -> [(start, parts)] of the calls it made together; who -> its last focus

    def close(who, at):
        lit.extend((start, min(at, latest[who] + STALE), part, who) for start, parts in group.pop(who, []) for part in parts)

    for event in events:
        if event["kind"] not in ("focus", "idle"):
            continue
        at, who = moment(event["t"]), event.get("who")
        if not (event["kind"] == "focus" and who in latest and at - latest[who] <= BURST):
            if who in latest:
                close(who, at)
        if event["kind"] == "focus":
            latest[who] = at
            if event.get("part") and not event.get("inside"):
                group.setdefault(who, []).append((at, [event["part"], *(event.get("also") or [])]))
        else:
            latest.pop(who, None)
    for who in list(group):
        close(who, float("inf"))
    return lit


def covered(start: float, end: float, pieces: list[tuple]) -> list[tuple]:
    """The parts of [start, end) that [pieces] cover, joined, in order."""
    cut = sorted((max(a, start), min(b, end)) for a, b in pieces if b > start and a < end)
    joined = []
    for a, b in cut:
        if joined and a <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(joined[-1][1], b))
        else:
            joined.append((a, b))
    return joined


def percentile(values: list[float], share: float):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def score(scored: list[dict], lit: list[tuple]) -> dict:
    """The scores of one model of the page, for actions that each have a part."""
    ran = shown = blind = 0.0
    reactions, missed = [], 0
    for action in scored:
        start, end = action["t"], action["end"]
        on = [(a, b, who) for a, b, part, who in lit if part == action["part"]]
        joined = covered(start, end, [(a, b) for a, b, _ in on])
        ran += end - start
        shown += sum(b - a for a, b in joined)
        edges = [start] + [x for piece in joined for x in piece] + [end]
        blind = max([blind] + [edges[i + 1] - edges[i] for i in range(0, len(edges), 2)])
        # Lit for it: by the same agent, or switched on after it began.
        mine = covered(start, end, [(a, b) for a, b, who in on if who == action["who"] or a > start])
        if mine:
            reactions.append(mine[0][0] - start)
        else:
            missed += 1
    return {
        "actions": len(scored),
        "right": shown / ran if ran else None,
        "reaction_p50": percentile(reactions, 0.5),
        "reaction_p95": percentile(reactions, 0.95),
        "missed": missed,
        "blind": blind,
    }


def scores(scored: list[dict], events: list[dict]) -> dict:
    return {model: score(scored, spans(events, model)) for model in ("writes", "focus")}


def table(result: dict) -> str:
    seconds = lambda value: "never" if value is None else f"{value * 1000:.0f} ms" if value < 1 else f"{value:.1f} s"
    rows = [("", "before (writes)", "now (focus)")]
    rows.append(("right block lit", *(f"{result[m]['right'] * 100:.0f}%" if result[m]["right"] is not None else "-" for m in ("writes", "focus"))))
    rows.append(("reaction p50", *(seconds(result[m]["reaction_p50"]) for m in ("writes", "focus"))))
    rows.append(("reaction p95", *(seconds(result[m]["reaction_p95"]) for m in ("writes", "focus"))))
    rows.append(("missed", *(f"{result[m]['missed']} of {result[m]['actions']}" for m in ("writes", "focus"))))
    rows.append(("longest blind", *(seconds(result[m]["blind"]) for m in ("writes", "focus"))))
    width = [max(len(row[i]) for row in rows) for i in range(3)]
    return "\n".join("  ".join(cell.ljust(width[i]) if i == 0 else cell.rjust(width[i]) for i, cell in enumerate(row)) for row in rows)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    transcript = pathlib.Path(argv[0])
    calls = actions(transcript)
    if len(argv) > 1:
        stage = pathlib.Path(argv[1])
    else:
        found = sorted(aiviz_stage.LIVE.glob(f"*~{transcript.stem[:8]}"))
        if not found:
            print(f"No stage for session {transcript.stem[:8]} in {aiviz_stage.LIVE}: give its folder.")
            return 2
        stage = found[0]
    events = aiviz_stage.journal(stage)
    home = next((call["cwd"] for call in calls if call["cwd"]), os.getcwd())
    scored = expect(calls, events, home)
    print(f"{stage.name}: {len(calls)} calls, {len(scored)} on a part of the map")
    print(table(scores(scored, events)))
    if not any(event["kind"] == "focus" for event in events):
        print("This journal records no focus (written before 0.8.6): only the first column says what its page showed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
