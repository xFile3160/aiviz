#!/usr/bin/env python3
"""What an agent's tool call changed and proved, read from the call itself.

A write is a file created, replaced or edited through the agent's file
tools: Edit and Write in Claude Code, apply_patch in Codex. A proof is a
result line a command printed, recognised by its wording (Bazel, Flutter,
pytest, unittest, Cargo, go test, Jest).

What a shell command made, changed or removed is a write too ("by":
"command"), found on disk: the files of the map are compared with how they
were when last looked at. Of each is kept when it was written, its size and,
for a text that is not long, its lines as a number each: enough to count the
lines a command put in and took out, not to read them. Such a write keeps
the lines put in ("after") and nothing of what was there ("before" is
empty); a file that is not text, or is long, has no count (None). A file
removed is a write with "gone".

  {"kind": "write", "path", "added", "removed", "new", "touched", "before", "after"}
  {"kind": "proof", "what": "tests" | "build" | "lint", "ok", "line"}
"""

import difflib
import math
import os
import re
import zlib

KEPT = 1200  # characters of code kept on each side of a change
FOLLOWED = 1500  # files of the map whose state is kept, to find what a command changed
LONG = 2000  # lines of a file past which they are not counted
COUNTED = 60000  # lines kept in all, as a number each
ASIDE = {"node_modules", "__pycache__"}  # folders a tool keeps for itself, with the ones whose name starts with a dot

DEFINITION = re.compile(
    r"^[ \t]*(?:(?:pub(?:\([a-z]+\))?|export|static|inline|async|final|const|abstract|virtual|"
    r"public|private|protected)\s+)*"
    r"(?:def|class|struct|enum|fn|func|function|interface|trait|typedef|mixin|extension)\s+"
    r"([A-Za-z_]\w*)",
    re.M,
)
FUNCTION = re.compile(r"^[ \t]{0,4}[A-Za-z_][\w:<>,*&?\[\] ]*?\b([A-Za-z_]\w*)\s*\([^;{}]*\)[^;{}]*\{", re.M)
HEADING = re.compile(r"^#{1,4}\s+(\S.*?)\s*$", re.M)
COLOUR = re.compile(r"\x1b\[[0-9;]*m")
NOT_NAMES = {"if", "for", "while", "switch", "return", "else", "catch", "do", "sizeof", "defined"}

# A result line a command prints, by its wording: (what, pattern, whether it passed).
PROOFS = [
    ("tests", re.compile(r"^Executed \d+ out of \d+ tests?: (?!.*\bfail).*pass.*$", re.M), True),
    ("tests", re.compile(r"^Executed \d+ out of \d+ tests?: .*\bfail.*$", re.M), False),
    ("tests", re.compile(r"^.*All tests passed!.*$", re.M), True),
    ("tests", re.compile(r"^.*Some tests failed\..*$", re.M), False),
    ("tests", re.compile(r"^=+ (?!.*failed).*\d+ passed.* in [\d.]+s.*$", re.M), True),
    ("tests", re.compile(r"^=+ .*\d+ failed.* in [\d.]+s.*$", re.M), False),
    ("tests", re.compile(r"^Ran \d+ tests? in [\d.]+s\s+OK.*$", re.M), True),
    ("tests", re.compile(r"^FAILED \((?:failures|errors)=.*$", re.M), False),
    ("tests", re.compile(r"^test result: ok\. .*$", re.M), True),
    ("tests", re.compile(r"^test result: FAILED\. .*$", re.M), False),
    ("tests", re.compile(r"^ok\s+\S+\s+(?:\(cached\)|[\d.]+s).*$", re.M), True),
    ("tests", re.compile(r"^FAIL\s+\S+\s+(?:\[build failed\]|[\d.]+s).*$", re.M), False),
    ("tests", re.compile(r"^Tests:\s+(?!.*\bfailed)\d+ passed.*\d+ total.*$", re.M), True),
    ("tests", re.compile(r"^Tests:\s+\d+ failed.*\d+ total.*$", re.M), False),
    ("build", re.compile(r"^.*Build completed successfully.*$", re.M), True),
    ("build", re.compile(r"^.*Build did NOT complete successfully.*$", re.M), False),
    ("build", re.compile(r"^✓ Built .*$", re.M), True),
    ("lint", re.compile(r"^No issues found!.*$", re.M), True),
    ("lint", re.compile(r"^\d+ issues? found\..*$", re.M), False),
]


def names(text: str, document: bool) -> list[str]:
    """The definitions in a piece of code, or a document's headings, found by
    their first words, not by parsing."""
    if document:
        return list(dict.fromkeys(m.group(1) for m in HEADING.finditer(text)))
    found = [m.group(1) for m in DEFINITION.finditer(text)]
    found += [m.group(1) for m in FUNCTION.finditer(text) if m.group(1) not in NOT_NAMES]
    return list(dict.fromkeys(found))


def counts(before: str, after: str) -> tuple[int, int]:
    added = removed = 0
    for line in difflib.ndiff(before.splitlines(), after.splitlines()):
        added += line.startswith("+ ")
        removed += line.startswith("- ")
    return added, removed


def sections(before, after):
    """Headings of changed sections in the supplied text, never the rest of the file."""
    def outline(text):
        result, code = {}, None
        for line in text.splitlines():
            if fence := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
                if not code:
                    code = fence[1]
                elif fence[1].startswith(code):
                    code = None
            if not code and (match := HEADING.fullmatch(line)):
                label = match[1].strip("# ").strip()
                result.setdefault(label, [])
            elif result:
                result[next(reversed(result))].append(line)
        return result

    old, new = outline(before), outline(after)
    changes = [{"name": name[:80], "state": "added" if name not in old else "changed"}
               for name, lines in new.items() if lines != old.get(name)]
    changes += [{"name": name[:80], "state": "removed"} for name in old if name not in new]
    return changes[:24]


def change(path: str, before: str, after: str, new: bool) -> dict:
    """A write as an event: how much of the file it changed, and the
    definitions (or, in a document, the headings) it touches."""
    added, removed = counts(before, after)
    document = (path or "").lower().endswith((".md", ".markdown"))
    return {
        "kind": "write",
        "path": path,
        "added": added,
        "removed": removed,
        "new": new,
        **({"sections": sections(before, after)} if document else {}),
        "touched": sorted(set(names(before, document)) | set(names(after, document)))[:60],
        "before": before[:KEPT],
        "after": after[:KEPT],
    }


PATCHED = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)$")


def patched(patch: str, root: str = "") -> list[dict]:
    """The files a Codex patch adds, changes, moves or removes."""
    files = []
    current = None
    for line in patch.splitlines():
        found = PATCHED.match(line)
        if found:
            path = found.group(2).strip()
            current = {"path": os.path.join(root, path), "operation": found.group(1), "before": [], "after": []}
            files.append(current)
        elif current and line.startswith("*** Move to: "):
            current["move"] = os.path.join(root, line.removeprefix("*** Move to: ").strip())
        elif line.startswith("***"):
            if line != "*** End of File":
                current = None
        elif current and line.startswith(("+", "-", " ")):
            if not line.startswith("+"):
                current["before"].append(line[1:])
            if not line.startswith("-"):
                current["after"].append(line[1:])
    changes = []
    for file in files:
        path, operation, target = file["path"], file["operation"], file.get("move")
        if operation == "Delete" or target:
            changes.append({**change(path, "", "", False), "gone": True, "removed": None})
        if operation != "Delete":
            changes.append(change(target or path, "\n".join(file["before"]), "\n".join(file["after"]), bool(target) or operation == "Add"))
    return changes


def proofs(output: str) -> list[dict]:
    """The result of each kind in a command's output: its last failure, or,
    with none, its last pass. A command that prints a line a package says
    that way that one failed."""
    last = {}
    output = COLOUR.sub("", output)
    for what, pattern, ok in PROOFS:
        for match in pattern.finditer(output):
            found = (not ok, match.start())
            if what not in last or found > last[what][0]:
                last[what] = (found, ok, match.group(0).strip()[:160])
    return [{"kind": "proof", "what": what, "ok": ok, "line": line} for what, (_, ok, line) in last.items()]


# Conservative runner formats. A lone duration in arbitrary output is never a sample.
VALUE = r"([0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?\d{1,3})?)"
UNIT = r"(ns|us|µs|ms|s|ns/op|µs/op|us/op|ms/op|s/op|B/op|MB/s|MiB/s|ops/s|fps|Hz|%|B|KiB|MiB|GiB)"
GO = re.compile(r"(Benchmark[\w./:+-]{1,78})\s+\d+\s+" + VALUE + r"\s+(ns/op|µs/op|us/op|ms/op|s/op)(?:\s+.*)?")
GOOGLE = re.compile(r"(BM_[\w./:+-]{1,78})\s+" + VALUE + r"\s+(ns|us|ms|s)\s+[\d.]+\s+\3\s+\d+(?:\s+.*)?")
MARK = re.compile(r"aiviz metric ([\w./:+-]{1,64})\s+" + VALUE + r"\s+" + UNIT)
BENCH = re.compile(r"(latency|throughput|frame time|p50|p95|p99|mean|median)\s*[:=]\s*" + VALUE + r"\s*" + UNIT)
PROGRESS = re.compile(r"(?:aiviz progress |^\[)(\d{1,9})/(\d{1,9})(?:\] .+| [\w .-]{1,60})?")
RUNNERS = re.compile(r"(?:^|[\s/])(?:\w*bench(?:mark)?[\w.-]*|-+bench(?:mark)?)(?:$|[\s=])", re.I)


def observations(output, command):
    """One sample per labelled series and command, plus its last reported count."""
    if not command:
        return []
    bench = bool(RUNNERS.search(command))
    samples, progress = {}, None
    for raw in COLOUR.sub("", output[-256_000:]).splitlines():
        line = raw.strip()
        if not line or len(line) > 512:
            continue
        # Ninja and an explicit progress line. Never use a test pass ratio as progress.
        if (line.startswith("aiviz progress ") or ("ninja" in command and line.startswith("["))) and (step := PROGRESS.fullmatch(line)):
            done, total = map(int, step.groups())
            if 0 <= done <= total and total:
                progress = {"kind": "progress", "done": done, "total": total}
            continue
        match = GO.fullmatch(line) or GOOGLE.fullmatch(line) or MARK.fullmatch(line) or (bench and BENCH.fullmatch(line))
        if match and len(samples) < 32:
            name, value, unit = match.groups()
            number = float(value)
            if math.isfinite(number):
                samples.setdefault((name, unit), []).append(number)
    # Repeated samples in one invocation aren't independent runs. Don't choose a winner.
    return [{"kind": "metric", "label": name, "value": values[0], "unit": unit}
            for (name, unit), values in samples.items() if len(values) == 1][:12] + ([progress] if progress else [])


def under(named: list[str]) -> list[str]:
    """The files that are, or are under, the files and folders named: at most
    FOLLOWED, and none in a folder a tool keeps for itself."""
    found = [at for at in named if os.path.isfile(at)]
    for at in named:
        for folder, folders, files in os.walk(at):
            folders[:] = sorted(name for name in folders if not name.startswith(".") and name not in ASIDE)
            found += [os.path.join(folder, name) for name in sorted(files)]
            if len(found) >= FOLLOWED:
                break
    return list(dict.fromkeys(found))[:FOLLOWED]


def state(path: str, room: int):
    """A file as it is: ([when it was written, its size, its lines as a
    number each], its lines). Its lines only for a text of at most LONG
    lines, while [room] lines are left to keep; None for a file that cannot
    be read."""
    try:
        at = os.stat(path)
        # A file too large to be LONG lines of text is not read.
        with open(path, "rb") as file:
            data = file.read() if at.st_size <= LONG * 400 else None
    except OSError:
        return None
    lines = None if data is None or b"\0" in data else data.decode("utf-8", "replace").splitlines()
    if lines is not None and len(lines) > min(LONG, room):
        lines = None
    return [at.st_mtime_ns, at.st_size, None if lines is None else [zlib.crc32(line.encode()) for line in lines]], lines


def room(files: dict) -> int:
    return COUNTED - sum(len(entry[2] or ()) for entry in files.values())


def within(path: str, named: list[str]) -> bool:
    return any(path == at or path.startswith(at.rstrip(os.sep) + os.sep) for at in named)


def settle(seen: dict, named: list[str]) -> None:
    """Takes the files under the names not followed yet as they are: what is
    there when a part is drawn is not a change."""
    files, known = seen.setdefault("files", {}), seen.setdefault("named", [])
    fresh = [at for at in named if at not in known]
    for path in under(fresh):
        found = path not in files and state(path, room(files))
        if found:
            files[path] = found[0]
    known += fresh


def saw(seen: dict, named: list[str], path: str) -> None:
    """Takes a file as it is now: one a file tool just wrote is in the journal already."""
    settle(seen, named)
    if within(path, named):
        files = seen["files"]
        files.pop(path, None)
        found = state(path, room(files))
        if found:
            files[path] = found[0]


def look(seen: dict, named: list[str], busy=()) -> list[dict]:
    """What a command made, changed or removed among the files of the map
    since they were last looked at, as writes; [seen] then holds them as
    they are. A file in [busy], which a file tool is writing, is left for
    its tool to record."""
    settle(seen, named)
    files, there, events = seen["files"], under(named), []
    for path in there:
        was = files.get(path)
        try:
            at = os.stat(path)
        except OSError:
            continue
        if path in busy or (was and was[:2] == [at.st_mtime_ns, at.st_size]):
            continue
        files.pop(path, None)
        found = state(path, room(files))
        if not found:
            continue
        files[path], lines = found
        now, before = found[0][2], was[2] if was else []
        if was and now is not None and now == before:
            continue  # written again as it was
        added = removed = None
        put = lines or []
        if now is not None and before is not None:
            steps = [step for step in difflib.SequenceMatcher(None, before, now, autojunk=False).get_opcodes() if step[0] != "equal"]
            added, removed = sum(j2 - j1 for _, _, _, j1, j2 in steps), sum(i2 - i1 for _, i1, i2, _, _ in steps)
            put = [line for _, _, _, j1, j2 in steps for line in lines[j1:j2]]
        document = path.lower().endswith((".md", ".markdown"))
        events.append({
            "kind": "write", "by": "command", "path": path, "added": added, "removed": removed, "new": was is None,
            "touched": sorted(names("\n".join(lines or []), document))[:60], "before": "", "after": "\n".join(put)[:KEPT],
        })
    for path in set(files) - set(there):
        if path in busy or os.path.exists(path) or not within(path, named):
            continue  # past the files followed, or of a part the map no longer has
        was = files.pop(path)
        events.append({
            "kind": "write", "by": "command", "path": path, "added": 0, "removed": None if was[2] is None else len(was[2]),
            "new": False, "gone": True, "touched": [], "before": "", "after": "",
        })
    return events
