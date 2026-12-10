#!/usr/bin/env python3
"""What an agent's tool call changed and proved, read from the call itself.

A write is a file created, replaced or edited through the agent's file
tools: Edit and Write in Claude Code, apply_patch in Codex. A proof is a
result line a command printed, recognised by its wording (Bazel, Flutter,
pytest, unittest, Cargo, go test, Jest). What an agent changes through a
shell command is not seen.

  {"kind": "write", "path", "added", "removed", "new", "touched", "before", "after"}
  {"kind": "proof", "what": "tests" | "build" | "lint", "ok", "line"}
"""

import difflib
import os
import re

KEPT = 1200  # characters of code kept on each side of a change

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
        "touched": sorted(set(names(before, document)) | set(names(after, document)))[:60],
        "before": before[:KEPT],
        "after": after[:KEPT],
    }


PATCHED = re.compile(r"^\*\*\* (Add|Update) File: (.+)$")


def patched(patch: str, root: str = "") -> list[dict]:
    """The writes of a patch in Codex's apply_patch form, a file each. A file
    the patch deletes is not among them."""
    files = []  # (path, new, before lines, after lines)
    for line in patch.splitlines():
        found = PATCHED.match(line)
        if found:
            path = found.group(2).strip()
            files.append((path if os.path.isabs(path) else os.path.join(root, path), found.group(1) == "Add", [], []))
        elif line.startswith("***"):
            if not line.startswith("*** Move to:") and not line.startswith("*** End of File"):
                files.append(None)  # a file deleted, or the patch's own first and last lines
        elif files and files[-1] and not line.startswith("@@"):
            _, _, before, after = files[-1]
            if not line.startswith("+"):
                before.append(line[1:])
            if not line.startswith("-"):
                after.append(line[1:])
    return [change(path, "\n".join(before), "\n".join(after), new) for path, new, before, after in filter(None, files)]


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
