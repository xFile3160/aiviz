#!/usr/bin/env python3
"""Hooks that put an agent's work on its map and make it show each part:
Claude Code's, and Codex's, which have the same form.

  aiviz_hook.py started   when a session starts (SessionStart): it gets its
                          stage, is told how the map is kept (the server's
                          own instructions), and the person gets the page's
                          address with its key, or is told that another
                          program holds the page's port
  aiviz_hook.py agent     when the session starts another agent
                          (SubagentStart): that agent is told the parts of
                          the map and how to show its own
  aiviz_hook.py before    before every tool (PreToolUse): once there is a
                          map, the part the call is about to work on is
                          recorded as the agent's focus, so the page lights
                          it while the work happens. Before a file is
                          written (Edit, Write, Codex's apply_patch): with
                          no map drawn, or three changed files on no part
                          of it, the write is held once and the agent is
                          told why. Before a drawing call (the aiviz
                          tools): the session's id is added to it
  aiviz_hook.py changed   after a tool (PostToolUse on Edit, Write,
                          apply_patch, Bash and the aiviz tools): a file
                          written lands on the part whose files name it and
                          on the parts that name a function it touches, a
                          test result on the part the agent is at; after a
                          command, what it made, changed or removed among
                          the files of the map lands the same way; the
                          agent is told when a file is on no part, when it
                          moves on from a part that shows nothing, and the
                          person's answers to its choices
  aiviz_hook.py stop      when an agent is about to end (Stop,
                          SubagentStop): it is given answers still to be
                          told, or told once which parts it changed show
                          nothing yet and which files are on no part; when
                          it ends, its focus is recorded as gone (idle)

Each agent has its own state, live/<name>/agents/<agent>.json: the part it
is at, the files it changed that are on no part, the map it drew inside a
part, the files a file tool of its is writing. <name> and the live folder are found as the server finds them, from
the folder the hook's input names.

  {"hooks": {
     "SessionStart": [{"hooks": [{"type": "command", "command": "python3 <this file> started"}]}],
     "SubagentStart": [{"hooks": [{"type": "command", "command": "python3 <this file> agent"}]}],
     "PreToolUse": [{"hooks": [{"type": "command", "command": "python3 <this file> before"}]}],
     "PostToolUse": [{"matcher": "Edit|Write|apply_patch|Bash", "hooks": [{"type": "command", "command": "python3 <this file> changed"}]},
                     {"matcher": "mcp__.*aiviz.*", "hooks": [{"type": "command", "command": "python3 <this file> changed"}]}],
     "Stop": [{"hooks": [{"type": "command", "command": "python3 <this file> stop"}]}],
     "SubagentStop": [{"hooks": [{"type": "command", "command": "python3 <this file> stop"}]}]}}
"""

import json
import os
import pathlib
import re
import shlex
import shutil
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_changes
import aiviz_choices
import aiviz_stage

# The server's and the page's modules are loaded only when a session starts: this hook
# runs before every tool, and their imports (the HTTP server among them) would double its cost.

LIVE = aiviz_stage.LIVE
ENOUGH = 3  # changed files on no part that make a map too short to go on with
STALE = 24 * 3600.0  # seconds after which what a session left without ever drawing is removed
SHOW = (
    "one real case through it (`in`, `out`, and `was` if what comes out changed), a number or a picture "
    "before and after, or `same` when only its shape changed and its tests have passed"
)


def says(event: str, message: str = "", **fields) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}, **({"systemMessage": message} if message else {})}))


def answers(stage: pathlib.Path, who, inside) -> list[str]:
    """The person's replies for this agent, told once."""
    told = []
    for file in sorted((stage / "asks").glob("*.json")):
        ask, replies = aiviz_choices.hand(stage, file, waiting=False, who=who, inside=inside)
        for given in replies:
            if given.get("says"):
                told.append(f"The person wrote about \"{ask['question']}\": \"{given['says']}\". Answer them in your message.")
            else:
                kept = "" if given["choice"] != ask.get("recommend") else ", as you recommended"
                told.append(f"The person answered \"{ask['question']}\": {given['choice']}{kept}.")
    return told


def owner(parts: list[dict], path: str, roots: tuple):
    """The id of the part a file belongs to: the one whose files name it, or
    the folder it is in, most closely; None when none does. A part names its
    files from one of [roots]: the folder the session started in, or the one
    it works in."""
    target, best = os.path.normpath(os.path.join(roots[-1], path)), (0, None)
    for part in parts:
        for named in part.get("files") or []:
            for root in roots:
                at = os.path.normpath(os.path.join(root, named))
                if (target == at or target.startswith(at + os.sep)) and len(at) > best[0]:
                    best = (len(at), part["id"])
    return best[1]


def owners(parts: list[dict], path: str, touched: list[str], roots: tuple) -> list[str]:
    """The ids of the parts a change belongs to, first the one it is recorded
    on: the part whose files name the file, and the parts that name a
    function or class the change touches."""
    by_file = owner(parts, path, roots)
    by_name = [part["id"] for part in parts if set(part.get("names") or []) & set(touched) and (not part.get("files") or owner([part], path, roots))]
    # A part that is some functions of a file does not take a change to others of them.
    finer = by_name and any(part["id"] == by_file and part.get("names") for part in parts)
    return ([by_file] if by_file and by_file not in by_name and not finer else []) + by_name


def within(path: str, roots: tuple) -> bool:
    """Whether a file is in one of [roots]: the folder the session started in, or the one it works in."""
    return any(path == os.path.normpath(root) or path.startswith(os.path.normpath(root).rstrip(os.sep) + os.sep) for root in roots)


def place(stage: pathlib.Path, agent: dict, path: str, touched: list[str], roots: tuple) -> tuple[str, list[str]]:
    """Where on the map a change is: in the map the agent drew inside a part the page still has, or in the session's."""
    for inside in ([agent["inside"]] if agent["inside"] and shown(stage, "", agent["inside"]) else []) + [""]:
        view = aiviz_stage.read(aiviz_stage.picture(stage, inside)) or {}
        found = owners(view.get("parts") or [], path, touched, roots)
        if found:
            return inside, found
    return "", []


def shown(stage: pathlib.Path, inside: str, part) -> bool:
    """Whether the page has a part: on the session's map, or on the map inside a part the session's map has.
    A map drawn inside a part stays on disk when the part is taken off; the page no longer shows it."""
    def ids(at: str) -> set:
        return {each["id"] for each in (aiviz_stage.read(aiviz_stage.picture(stage, at)) or {}).get("parts") or []}
    return part in ids(inside) and (not inside or inside in ids(""))


def drew(stage: pathlib.Path, tool: str, given: dict, agent: dict, roots: tuple) -> None:
    """An agent drew: files that were on no part may be on one now, and it says where it is."""
    agent["held"] = False
    if tool.endswith("show"):
        agent["inside"] = given.get("inside") or ""
    elif tool.endswith("update"):
        agent["at_inside"], agent["at"] = given.get("inside") or "", given.get("id")
    still = []
    for path in agent["off"]:
        inside, parts = place(stage, agent, path, [], roots)
        if parts:
            aiviz_stage.record(stage, {"kind": "placed", "inside": inside, "part": parts[0], "path": path})
        else:
            still.append(path)
    agent["off"] = still


WRITERS = ("Edit", "Write", "apply_patch")
WRITING = 600.0  # seconds a file is left to the file tool that said it would write it


def patch(given: dict) -> str:
    return str(given.get("patch") or given.get("command") or "")


def written_by(tool: str, given: dict, root: str) -> list[str]:
    """The files a file tool's call writes."""
    paths = [change["path"] for change in aiviz_changes.patched(patch(given), root)] if tool == "apply_patch" else [given.get("file_path")]
    return [os.path.normpath(os.path.join(root, path)) for path in paths if isinstance(path, str) and path]


def named(stage: pathlib.Path, agent: dict, roots: tuple) -> list[str]:
    """Where the parts live on the maps an agent's changes land on: each file or folder a
    part names, from the folder the session started in and from the one it works in."""
    found = []
    for inside in ([agent["inside"]] if agent["inside"] and shown(stage, "", agent["inside"]) else []) + [""]:
        for part in (aiviz_stage.read(aiviz_stage.picture(stage, inside)) or {}).get("parts") or []:
            found += [os.path.normpath(os.path.join(root, each)) for each in part.get("files") or [] for root in roots]
    return list(dict.fromkeys(found))


def followed(stage: pathlib.Path, act):
    """Reads what was last seen of the files of the map, lets [act] look again, and keeps
    what it then holds: one hook at a time, so a change is told once."""
    with aiviz_stage.alone(stage, "seen"):
        seen = aiviz_stage.read(stage / "seen.json") or {}
        was = json.dumps(seen)
        found = act(seen)
        if json.dumps(seen) != was:  # most commands change no file of the map
            aiviz_stage.write(stage / "seen.json", seen)
    return found


def commanded(stage: pathlib.Path, agent: dict, roots: tuple) -> list[dict]:
    """What a command made, changed or removed among the files of the map, as writes. A
    file a file tool is writing, whoever's, is left for that tool's own record."""
    now = time.time()
    busy = {
        path for file in (stage / "agents").glob("*.json")
        for path, since in ((aiviz_stage.read(file) or {}).get("writing") or {}).items() if now - since < WRITING
    }
    return followed(stage, lambda seen: aiviz_changes.look(seen, named(stage, agent, roots), busy))
WHAT = 80  # characters of the call a focus keeps: what the page shows the agent doing


def words(command: str) -> list[str]:
    """The words of a shell command that may name a file or a folder: not its options or settings."""
    try:
        said = shlex.split(command)
    except ValueError:
        said = command.split()
    return [word for word in said[:200] if word and not word.startswith("-") and "=" not in word and word not in ("&&", "||", "|", ";")]


def aimed(stage: pathlib.Path, tool: str, given: dict, agent: dict, roots: tuple) -> tuple[str, list[str], str]:
    """Where a call is about to work, and what it does, from the call alone:
    (the map it is on, the parts, a line). The part of a file it reads,
    searches or writes; of a file its command names, or, for a command that
    names none, the part the agent is at; the part a drawing call is about.
    The line is the tool and the name of the file: never a command's text,
    which may hold a secret."""
    root = roots[-1]
    if "aiviz" in tool:
        inside, part = given.get("inside") or "", given.get("id") or given.get("part")
        found = [part] if isinstance(part, str) and shown(stage, inside, part) else []
        return (inside if found else ""), found, " ".join(filter(None, [tool.rsplit("__", 1)[-1], part if isinstance(part, str) else ""]))
    paths = [given[key] for key in ("file_path", "notebook_path", "path") if isinstance(given.get(key), str) and given[key]]
    if tool == "apply_patch":
        paths += [change["path"] for change in aiviz_changes.patched(patch(given), root)]
    command = given.get("command") or given.get("cmd")
    command = command if tool != "apply_patch" and isinstance(command, str) else ""
    said = lambda path: " ".join(f"{tool} {os.path.basename(path.rstrip('/'))}".split())[:WHAT]
    # A file the call names outright, else what it looks for; a command's words only once they name a part.
    plain = said(paths[0]) if paths else " ".join(f"{tool} {given.get('pattern') or given.get('description') or ''}".split())[:WHAT]
    # The maps are read once: a command has many words.
    maps = [(inside, (aiviz_stage.read(aiviz_stage.picture(stage, inside)) or {}).get("parts") or []) for inside in ([agent["inside"]] if agent["inside"] else []) + [""]]
    for path in paths + (words(command) if command else []):
        for inside, parts in maps:
            found = owners(parts, os.path.normpath(os.path.join(root, path)), [], roots)
            if found and shown(stage, inside, found[0]):
                return inside, found, said(path)
    if command and agent["at"] and shown(stage, agent["at_inside"], agent["at"]):
        return agent["at_inside"], [agent["at"]], tool
    return "", [], tool if command else plain


def did(tool: str, given: dict, response, root: str) -> list[dict]:
    """What a tool call did, as the journal keeps it. Claude Code writes
    files with Edit and Write; Codex with apply_patch, whose patch is its
    command."""
    answered = response if isinstance(response, dict) else {}
    if tool == "Bash":
        output = response if isinstance(response, str) else "\n".join(str(answered.get(key, "")) for key in ("stdout", "stderr", "output"))
        return aiviz_changes.proofs(output)
    if tool == "Edit":
        return [aiviz_changes.change(given.get("file_path"), given.get("old_string", ""), given.get("new_string", ""), False)]
    if tool == "Write":
        before = answered.get("originalFile") or ""
        return [aiviz_changes.change(given.get("file_path"), before, given.get("content", ""), answered.get("type") == "create")]
    if tool == "apply_patch":
        return aiviz_changes.patched(patch(given), root)
    return []


def bare(stage: pathlib.Path, who: str) -> list[tuple[str, str]]:
    """The parts this agent changed that show nothing yet and that the page still has, as (inside, part)."""
    events = aiviz_stage.journal(stage)
    results = {(event.get("inside") or "", event["part"]) for event in events if event["kind"] == "result"}
    return [
        where for where, writes in aiviz_stage.written(events).items()
        if where[1] and where not in results and shown(stage, *where) and any(by == who and first for _, by, first in writes)
    ]


def sweep(live: pathlib.Path) -> None:
    """Removes what the sessions that never drew a map left: their hooks' notes, once a day old."""
    for stage in live.glob("*~*"):
        if not re.fullmatch(r".+~[0-9A-Za-z]{8}", stage.name) or stage.is_symlink() or not stage.is_dir() or (stage / "view.json").exists():
            continue
        if time.time() - max(path.stat().st_mtime for path in [stage, *stage.rglob("*")]) > STALE:
            shutil.rmtree(stage, ignore_errors=True)


def main(argv: list[str]) -> int:
    given = json.load(sys.stdin)
    # The folder the agent is in now, which may not be the one the session started in: the
    # stage is the session's, wherever it works.
    root = given.get("cwd") or os.getcwd()
    session, tool = str(given.get("session_id") or ""), given.get("tool_name", "")
    tool = "Bash" if tool in ("exec_command", "shell_command") else tool
    if argv[0] == "started" or (argv[0] == "before" and "aiviz" in tool and given.get("turn_id")):
        aiviz_stage.remember_root(LIVE, session, root)
    project = aiviz_stage.session_root(LIVE, session, root)
    args = given.get("tool_input") or {}
    if isinstance(args, str):
        args = {"patch": args} if tool == "apply_patch" else {"command": args}
    working = args.get("workdir") if tool == "Bash" else None
    root = os.path.abspath(os.path.join(root, working)) if isinstance(working, str) and working else root
    roots = (project, root)
    own = LIVE / aiviz_stage.name(project, session)
    # An app that does not pass that on leaves the server drawing for the folder: the hooks follow it there.
    drawn = argv[0] == "changed" and "aiviz" in tool and "Drawn." in json.dumps(given.get("tool_response"))
    if drawn and not aiviz_stage.picture(own, args.get("inside") or "").exists():
        own.mkdir(parents=True, exist_ok=True)
        (own / "unsent").touch()
    stage = LIVE / aiviz_stage.name(project) if (own / "unsent").exists() else own
    name = stage.name
    who = given.get("agent_id") or "main"
    file = stage / "agents" / f"{who}.json"
    # The session draws the map; an agent it started draws one only inside a part, if it does.
    agent = {"held": False, "off": [], "at": None, "at_inside": "", "nudged": [], "writing": {}, "inside": "" if who == "main" else None, **(aiviz_stage.read(file) or {})}
    mapped = (stage / "view.json").exists()
    call = given.get("tool_use_id")
    run = stage / ".runs" / (aiviz_stage.file_id(f"{who}\0{call}") + ".json") if tool == "Bash" and call else None
    short = "{} you changed {} on no part of the map: {}. Add the part with the aiviz update tool (a new id, a label, its files), or give the file to the part it belongs to."
    if argv[0] in ("before", "drawing"):
        if mapped:
            # What the agent is about to work on, recorded before it starts: the page lights it now.
            inside, parts, what = aimed(stage, tool, args, agent, roots)
            aiviz_stage.record(stage, {"kind": "focus", "inside": inside, "part": parts[0] if parts else None, "also": parts[1:], "who": who, "as": given.get("agent_type") or "", "tool": tool, "what": what})
            if run:
                aiviz_stage.write(run, {"started": aiviz_stage.timestamp(), "ran": what})
        if "aiviz" in tool:
            # Clients without Codex's MCP metadata get their session from the hook. Claude Code tells its
            # server the session itself: there the call is left as it is (auto mode refuses a call a hook
            # changed), unless a subagent asks, as only the hook knows which agent that is.
            asks = tool.endswith("__ask") and who != "main"
            if session and (asks or os.environ.get("CLAUDE_CODE_SESSION_ID") != session):
                routed = {**args, "session": session}
                if tool.endswith("__ask"):
                    routed["agent"] = who
                says("PreToolUse", updatedInput=routed)
            return 0
        if tool and tool not in WRITERS:
            return 0  # only a write is held
        if mapped:
            # Until its record is made, the file is this tool's: a command that ends meanwhile leaves it.
            agent["writing"].update(dict.fromkeys(written_by(tool, args, root), time.time()))
            aiviz_stage.write(file, agent)
    if argv[0] == "started":
        import aiviz_mcp
        import aiviz_page

        aiviz_stage.private(LIVE)
        sweep(LIVE)
        # The address is given with the key of the server that serves the page, and only when one of ours does.
        held = aiviz_page.settled(LIVE)
        says(
            "SessionStart",
            message={
                "ours": f"aiviz: this session's picture is at {aiviz_page.address(LIVE, name)}",
                "other": f"aiviz: port {aiviz_page.PORT} is held by another program, so this session has no page. Start it with AIVIZ_PORT set to a free port.",
                "free": f"aiviz: the page is not up yet. Once it is, this prints its address: python3 {pathlib.Path(aiviz_page.__file__).resolve()}",
            }[held],
            additionalContext=f"{aiviz_mcp.INSTRUCTIONS}\nThe map is drawn with the aiviz tools: show, update, ask.",
        )
        return 0
    if argv[0] == "agent":
        parts = (aiviz_stage.read(stage / "view.json") or {}).get("parts") or []
        if parts:
            listed = "; ".join(f"{part['id']} ({part['label']}: {', '.join((part.get('files') or []) + (part.get('names') or [])) or 'no files named'})" for part in parts)
            says(
                "SubagentStart",
                additionalContext=f"The person follows this work on a page, by looking. The session that started you drew a map of the thing being worked on, with these parts: {listed}. The files you change land on it by themselves, and so do test results: do not report them. When the part you work on works, call the aiviz update tool with its id and a `result`: {SHOW}. A file you change that is on no part: add the part with update (a new id, a label, its files). A label is a few words, a note one line.",
            )
        return 0
    if argv[0] in ("before", "drawing"):
        if agent["held"] or (mapped and len(agent["off"]) < ENOUGH):
            return 0
        agent["held"] = True
        aiviz_stage.write(file, agent)
        says(
            "PreToolUse",
            permissionDecision="deny",
            permissionDecisionReason=(
                short.format(f"{len(agent['off'])} files", "are", ", ".join(agent["off"])) + " Then write the file again."
                if mapped
                else "The person watches this work on a page and there is no map yet. First call the aiviz show tool with the parts of the thing you are about to change and their neighbours: for each its files, what it feeds, and what you plan for it; then write the file again."
            ),
        )
        return 0
    if argv[0] == "changed":
        told = []
        if "aiviz" in tool:
            if drawn:
                drew(stage, tool, args, agent, roots)
                followed(stage, lambda seen: aiviz_changes.settle(seen, named(stage, agent, roots)))
        else:
            events = did(tool, args, given.get("tool_response"), root)
            evidence = (aiviz_stage.read(run) or {}) if run else {}
            if run:
                run.unlink(missing_ok=True)
            if mapped and tool == "Bash":
                events += commanded(stage, agent, roots)
            elif mapped and tool in WRITERS:
                # As its tool left it: the next command finds it as the journal has it.
                for path in written_by(tool, args, root):
                    followed(stage, lambda seen: aiviz_changes.saw(seen, named(stage, agent, roots), path))
                    agent["writing"].pop(path, None)
            for event in events:
                if event["kind"] == "write":
                    path = os.path.normpath(os.path.join(root, event["path"] or ""))
                    event = {**event, "path": path}
                    inside, parts = place(stage, agent, path, event.get("touched") or [], roots)
                    if not parts and not within(path, roots):
                        continue  # outside both folders and named by no part: the agent's own notes, not the work
                    part, also = (parts[0], parts[1:]) if parts else (None, [])
                    left = (agent["at_inside"], agent["at"])
                    if part is None:
                        if path not in agent["off"]:
                            agent["off"].append(path)
                            if mapped and len(agent["off"]) % ENOUGH == 1:
                                told.append(short.format("A file", "is", path))
                    elif left != (inside, part):
                        # It moved on: the part it left should show that it works.
                        if left[1] and left[1] not in agent["nudged"] and left in bare(stage, who):
                            agent["nudged"].append(left[1])
                            told.append(f"You moved on from {left[1]}, which shows nothing the person can look at yet. With your next action, send the aiviz update for it with a result: {SHOW}.")
                        agent["at_inside"], agent["at"] = inside, part
                else:
                    inside, part, also = agent["at_inside"], agent["at"], []
                    event.update({"ran": evidence.get("ran") or aimed(stage, tool, args, agent, roots)[2],
                                  **({"started": evidence["started"]} if "started" in evidence else {})})
                    # The agent may be at a part since drawn away: a result is on no part, not on one the page lacks.
                    if part is not None and not shown(stage, inside, part):
                        inside, part = "", None
                aiviz_stage.record(stage, {**event, "inside": inside, "part": part, "also": also, "who": who, "as": given.get("agent_type") or ""})
        aiviz_stage.write(file, agent)
        told += answers(stage, who, agent["inside"])
        if told:
            says("PostToolUse", additionalContext=" ".join(told))
        return 0
    told = answers(stage, who, agent["inside"])
    if not told and not given.get("stop_hook_active"):
        if not mapped and agent["off"]:
            told.append("The person watches this work on a page and you have drawn nothing: call the aiviz show tool with the parts of the thing you changed, their files and what each feeds, then show each part you changed with update and a result, then finish.")
        elif mapped:
            parts = [part for _, part in bare(stage, who)]
            if parts:
                told.append(f"These parts you changed show nothing the person can look at: {', '.join(parts)}. For each, send the aiviz update with a result: {SHOW}. Then finish.")
            if agent["off"]:
                told.append(short.format(f"{len(agent['off'])} files" if len(agent["off"]) > 1 else "A file", "are" if len(agent["off"]) > 1 else "is", ", ".join(agent["off"])))
    if told:
        print(json.dumps({"decision": "block", "reason": " ".join(told)}))
    elif mapped:
        # It ends: the page stops showing it at work.
        aiviz_stage.record(stage, {"kind": "idle", "who": who, "as": given.get("agent_type") or ""})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
