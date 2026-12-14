#!/usr/bin/env python3
"""Hooks that put an agent's work on its map and make it show each part:
Claude Code's, and Codex's, which have the same form.

  aiviz_hook.py started   when a session starts (SessionStart): it gets its
                          stage, is told how the map is kept (the server's
                          own instructions), and the person gets the page's
                          address with its key, or is told that another
                          program holds the page's port
  aiviz_hook.py prompt    on a human turn (UserPromptSubmit): quiet one
                          unambiguous choice and deliver pending replies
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
import aiviz_usage

# The server's and the page's modules are loaded only when a session starts: this hook
# runs before every tool, and their imports (the HTTP server among them) would double its cost.

LIVE = aiviz_stage.LIVE
ENOUGH = 3  # changed files on no part that make a map too short to go on with
STALE = 24 * 3600.0  # seconds after which what a session left without ever drawing is removed
START = "Keep aiviz current without being asked. Call show before multi-step work and before you propose such a change. Add only missing outcomes."
SHOW = "one outcome, or same for verified unchanged behaviour"


def says(stage, event: str, message: str = "", **fields) -> None:
    words = fields.get("additionalContext") or fields.get("permissionDecisionReason")
    if words:
        aiviz_usage.record(stage, event, words)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}, **({"systemMessage": message} if message else {})}))


def missing_files(paths):
    """One short reminder even when a patch added hundreds of files."""
    count = len(paths)
    prefix = "A file you changed is" if count == 1 else f"{count} files you changed are"
    sample = ", ".join(path if len(path) <= 96 else "…" + path[-95:] for path in paths[-ENOUGH:])
    more = f" (+{count - ENOUGH} more)" if count > ENOUGH else ""
    return f"{prefix} on no part of the map: {sample}{more}. Use aiviz update to map the files or folder."


def part_list(parts):
    """Keep every ID. File lists are optional hints for a new agent."""
    labels = []
    for part in parts:
        names = (part.get("files") or []) + (part.get("names") or [])
        labels.append(f"{part['id']} ({part['label']}: {', '.join(names) or 'no files named'})")
    listed = "; ".join(labels)
    if len(listed) <= 640:
        return listed
    return "; ".join(f"{part['id']} ({part['label']})" for part in parts)


def answers(stage: pathlib.Path, who, inside, scope="") -> list[str]:
    """The person's replies for this agent, told once."""
    told = []
    for file in sorted((stage / "asks").glob("*.json")):
        ask, replies = aiviz_choices.hand(stage, file, waiting=False, who=who, inside=inside, scope=scope)
        for given in replies:
            if given.get("says"):
                told.append(f"Question {ask['id']}. The person wrote about \"{ask['question']}\": \"{given['says']}\". Reply in chat.")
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


def command_of(given):
    command = given.get("command") or given.get("cmd")
    return command.strip() if isinstance(command, str) else ""


def signature(root, given):
    """Only equality matters. The command and its environment never enter the journal."""
    command = command_of(given)
    if not command:
        return ""
    return aiviz_stage.file_id(json.dumps([root, command, given.get("env")], sort_keys=True))[:24]


def reads_output(command):
    """Reading a test log, diff or example must not verify the current work."""
    parts = words(command)
    if not parts:
        return False
    name = os.path.basename(parts[0])
    return name in {"cat", "head", "tail", "less", "more", "rg", "grep", "echo", "printf", "sed", "awk", "bat", "zcat"} or (
        name == "git" and parts[1:2] in (["show"], ["log"], ["diff"], ["grep"])
    )


def did(tool: str, given: dict, response, root: str) -> list[dict]:
    """What a tool call did, as the journal keeps it. Claude Code writes
    files with Edit and Write; Codex with apply_patch, whose patch is its
    command."""
    answered = response if isinstance(response, dict) else {}
    if tool == "Bash":
        if reads_output(command_of(given)):
            return []
        output = response if isinstance(response, str) else "\n".join(str(answered.get(key, "")) for key in ("stdout", "stderr", "output"))
        proofs = aiviz_changes.proofs(output)
        code = answered.get("exit_code", answered.get("exitCode"))
        if isinstance(code, int) and code:
            # A passing summary in a failed pipeline cannot attest to this run.
            return [proof for proof in proofs if not proof["ok"]]
        return proofs + aiviz_changes.observations(output, command_of(given))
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
    results = set()
    # Avoid asking for a second illustration when the page can already show the outcome.
    seen, edits, failures = set(), {}, {}
    for event in events:
        at = event.get("inside") or "", event.get("part")
        if event["kind"] == "write":
            edits[at] = event["t"]
            if event.get("sections"):
                results.add(at)
        if event["kind"] == "proof" and event.get("check"):
            run = at, event["what"], event["check"]
            if not event["ok"]:
                failures[run] = event["t"]
            elif run in failures and failures[run] < edits.get(at, "") <= event.get("started", ""):
                results.add(at)
        if event["kind"] == "metric" and event.get("check") and (not event.get("started") or event["started"] >= edits.get(at, "")):
            series = at, event["check"], event["label"], event["unit"]
            if series in seen:
                results.add(at)
            seen.add(series)
        if event["kind"] == "result":
            results.add(at)
    return [
        where for where, writes in aiviz_stage.written(events).items()
        if where[1] and where not in results and shown(stage, *where) and any(by == who and first for _, by, first in writes)
    ]


def sweep(live: pathlib.Path) -> None:
    """Removes what the sessions that never drew a map left: their hooks' notes, once a day old."""
    for pending in (live / ".sessions").glob("*.usage"):
        try:
            if time.time() - pending.stat().st_mtime > STALE:
                pending.unlink(missing_ok=True)
        except OSError:
            pass
    for stage in live.glob("*~*"):
        if not re.fullmatch(r".+~[0-9A-Za-z]{8}", stage.name) or stage.is_symlink() or not stage.is_dir() or (stage / "view.json").exists():
            continue
        if time.time() - max(path.stat().st_mtime for path in [stage, *stage.rglob("*")]) > STALE:
            shutil.rmtree(stage, ignore_errors=True)


def drawing(response):
    """Read one successful MCP text block, including hosts that serialize the envelope."""
    for _ in range(8):  # Bound nested JSON wrappers.
        if isinstance(response, dict):
            if response.get("isError") or response.get("error") or response.get("success") is False:
                return None
            response = next((response[k] for k in ("result", "content", "text", "output") if k in response), None)
        elif isinstance(response, list) and len(response) == 1:
            response = response[0]
        elif isinstance(response, str):
            text = response.strip()
            if text == "Drawn.":
                return ""  # Older server, no stage in its reply.
            try:
                if text.startswith("Drawn. Stage: "):
                    name = json.loads(text.removeprefix("Drawn. Stage: "))
                    return name if isinstance(name, str) and name else None
                response = json.loads(text)
            except ValueError:
                return None
        else:
            return None
    return None


def drawing_stage(project, session, receipt, inside):
    """Remember the actual drawing per full hook session, never per working folder."""
    own = LIVE / aiviz_stage.name(project, session)
    route = LIVE / ".sessions" / (aiviz_stage.file_id(session) + ".stage") if session else None

    def existing(name, part=""):
        if (not isinstance(name, str) or not name or name.startswith(".") or len(name.encode("utf-8", "replace")) > 255
                or any(c in name for c in ("/", "\\", "\0")) or not name.isprintable()):
            return None
        path = LIVE / name
        if path.is_symlink() or (path / "view.json").is_symlink() or not (path / "view.json").is_file():
            return None
        return path if not part or aiviz_stage.picture(path, part).is_file() else None

    previous = aiviz_stage.read(route) if route else None
    fixed = os.environ.get("AIVIZ_NAME")
    if receipt == "":
        # A legacy reply gives no reason to switch to the folder's old map.
        receipt = own.name if fixed else previous or own.name
    target = existing(receipt, inside) if receipt and (not fixed or receipt == own.name) else None
    if target:
        if route and not fixed and previous != target.name:
            aiviz_stage.write(route, target.name)
        (own / "unsent").unlink(missing_ok=True)
        return target, True
    remembered = existing(previous) if previous and not fixed else None
    return remembered or own, False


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
    receipt = None
    if argv[0] == "changed" and tool in ("mcp__aiviz__show", "mcp__aiviz__update",
                                         "mcp__plugin_aiviz_aiviz__show", "mcp__plugin_aiviz_aiviz__update"):
        receipt = drawing(given.get("tool_response"))
    stage, drawn = drawing_stage(project, session, receipt, args.get("inside") or "")
    name = stage.name
    who = given.get("agent_id") or "main"
    scope = aiviz_stage.file_id(session) if session else ""
    if argv[0] == "prompt":
        # A user turn is a signal only. Never persist or forward the words.
        prompt = given.get("prompt")
        if (scope and who == "main" and isinstance(prompt, str) and prompt.strip()
                and not prompt.lstrip().startswith("/") and not given.get("isMeta")):
            turn = aiviz_stage.file_id(str(given["turn_id"])) if given.get("turn_id") else ""
            notice = aiviz_choices.continued(stage, scope, turn)
            # A choice may outlive the turn that asked it. Deliver before new work begins.
            replies = answers(stage, who, "", scope)
            if notice or replies:
                says(stage, "UserPromptSubmit", additionalContext=" ".join(filter(None, [notice, *replies])))
        return 0
    file = stage / "agents" / f"{who}.json"
    # The session draws the map; an agent it started draws one only inside a part, if it does.
    agent = {"held": False, "off": [], "at": None, "at_inside": "", "nudged": [], "writing": {}, "inside": "" if who == "main" else None, **(aiviz_stage.read(file) or {})}
    mapped = (stage / "view.json").exists()
    call = given.get("tool_use_id")
    run = stage / ".runs" / (aiviz_stage.file_id(f"{who}\0{call}") + ".json") if tool == "Bash" and call else None
    if argv[0] in ("before", "drawing"):
        if mapped:
            # What the agent is about to work on, recorded before it starts: the page lights it now.
            inside, parts, what = aimed(stage, tool, args, agent, roots)
            when = aiviz_stage.timestamp()
            tracked = {"run": run.stem[:24]} if run else {}
            aiviz_stage.record(stage, {"kind": "focus", "inside": inside, "part": parts[0] if parts else None,
                                       "also": parts[1:], "who": who, "as": given.get("agent_type") or "",
                                       "tool": tool, "what": what, "t": when, **tracked})
            if run:
                aiviz_stage.write(run, {"started": when, "ran": what, "inside": inside,
                                        "part": parts[0] if parts else None, "check": signature(root, args), **tracked})
        if "aiviz" in tool:
            # Clients without Codex's MCP metadata get their session from the hook. Claude Code tells its
            # server the session itself: there the call is left as it is (auto mode refuses a call a hook
            # changed), unless a subagent asks, as only the hook knows which agent that is.
            asks = tool.endswith(("__ask", "__resolve")) and who != "main"
            if session and (asks or os.environ.get("CLAUDE_CODE_SESSION_ID") != session):
                routed = {**args, "session": session}
                if tool.endswith(("__ask", "__resolve")):
                    routed["agent"] = who
                says(stage, "PreToolUse", updatedInput=routed)
            return 0
        if tool and tool not in WRITERS:
            return 0  # only a write is held
        if mapped:
            # Until its record is made, the file is this tool's: a command that ends meanwhile leaves it.
            agent["writing"].update(dict.fromkeys(written_by(tool, args, root), time.time()))
            aiviz_stage.write(file, agent)
    if argv[0] == "started":
        import aiviz_page

        aiviz_stage.private(LIVE)
        sweep(LIVE)
        # The address is given with the key of the server that serves the page, and only when one of ours does.
        held = aiviz_page.settled(LIVE)
        says(
            stage, "SessionStart",
            message={
                "ours": f"aiviz: this session's picture is at {aiviz_page.address(LIVE, name)}",
                "other": f"aiviz: port {aiviz_page.PORT} is held by another program, so this session has no page. Start it with AIVIZ_PORT set to a free port.",
                "free": f"aiviz: the page is not up yet. Once it is, this prints its address: python3 {pathlib.Path(aiviz_page.__file__).resolve()}",
            }[held],
            additionalContext=START,
        )
        return 0
    if argv[0] == "agent":
        parts = (aiviz_stage.read(stage / "view.json") or {}).get("parts") or []
        if parts:
            says(
                stage, "SubagentStart",
                additionalContext=f"aiviz parts: {part_list(parts)}. Edits and tests appear automatically. Use update on your part for missing files or {SHOW}.",
            )
        return 0
    if argv[0] in ("before", "drawing"):
        if agent["held"] or (mapped and len(agent["off"]) < ENOUGH):
            return 0
        agent["held"] = True
        aiviz_stage.write(file, agent)
        says(
            stage, "PreToolUse",
            permissionDecision="deny",
            permissionDecisionReason=(
                missing_files(agent["off"]) + " Retry the write."
                if mapped
                else "aiviz: there is no map yet. Call show with parts, files, links and plans, then retry the write."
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
                writes = commanded(stage, agent, roots)
                if len(writes) > 1:
                    batch = evidence.get("run") or str(time.time_ns())
                    for write in writes:
                        write["batch"] = batch
                events += writes
            elif mapped and tool in WRITERS:
                # As its tool left it: the next command finds it as the journal has it.
                for path in written_by(tool, args, root):
                    followed(stage, lambda seen: aiviz_changes.saw(seen, named(stage, agent, roots), path))
                    agent["writing"].pop(path, None)
            off_count = len(agent["off"])
            left_parts = {}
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
                    elif left != (inside, part):
                        # It moved on: the part it left should show that it works.
                        if left[1] and left[1] not in agent["nudged"]:
                            left_parts[left] = left[1]
                        agent["at_inside"], agent["at"] = inside, part
                else:
                    inside, part, also = evidence.get("inside", agent["at_inside"]), evidence.get("part", agent["at"]), []
                    if not evidence:
                        target, parts, description = aimed(stage, tool, args, agent, roots)
                        if parts:
                            inside, part = target, parts[0]
                    event["ran"] = evidence["ran"] if evidence else description
                    check = evidence.get("check") or signature(root, args)
                    if check:
                        event["check"] = check
                    if evidence:
                        event.update(started=evidence["started"], run=evidence["run"])
                    # The agent may be at a part since drawn away: a result is on no part, not on one the page lacks.
                    if part is not None and not shown(stage, inside, part):
                        inside, part = "", None
                aiviz_stage.record(stage, {**event, "inside": inside, "part": part, "also": also, "who": who, "as": given.get("agent_type") or ""})
            if mapped and any(i % ENOUGH == 0 for i in range(off_count, len(agent["off"]))):
                told.append(missing_files(agent["off"]))
            if left_parts:
                unshown = set(bare(stage, who))
                parts = [part for key, part in left_parts.items() if key in unshown]
                if parts:
                    agent["nudged"].extend(parts)
                    told.append(f"You moved on from {', '.join(parts)}. Next action, aiviz update with {SHOW}.")
            if evidence.get("run"):
                aiviz_stage.record(stage, {"kind": "finish", "run": evidence["run"], "who": who})
        aiviz_stage.write(file, agent)
        told += answers(stage, who, agent["inside"], scope)
        if told:
            says(stage, "PostToolUse", additionalContext=" ".join(told))
        return 0
    told = answers(stage, who, agent["inside"], scope)
    if not told and not given.get("stop_hook_active"):
        if not mapped and agent["off"]:
            told.append("aiviz: you have drawn nothing. Call show with parts, files and links. Update missing outcomes, then finish.")
        elif mapped:
            parts = [part for _, part in bare(stage, who)]
            if parts:
                told.append(f"These parts show nothing the person can look at: {', '.join(parts)}. Use aiviz update with {SHOW}.")
            if agent["off"]:
                told.append(missing_files(agent["off"]))
    if told:
        aiviz_usage.record(stage, "Stop", " ".join(told))
        print(json.dumps({"decision": "block", "reason": " ".join(told)}))
    elif mapped:
        # It ends: the page stops showing it at work.
        aiviz_stage.record(stage, {"kind": "idle", "who": who, "as": given.get("agent_type") or ""})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
