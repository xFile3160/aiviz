"""Counts of plugin text. No model, tokenizer dependency, or copy of a payload."""

import json
import re

import aiviz_stage

# Exact compact reference, checked against the published tool schemas by dev/token_budget_test.py.
REGISTRATION = 1106
TOOLS = ("show", "update", "ask", "resolve")
HOOKS = ("SessionStart", "SubagentStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop")
PIECES = re.compile(r"[a-zA-Z]+|\d{1,3}|[^\w\s]+|_|[^\x00-\x7F]", re.UNICODE)


def estimate(text):
    """Approximate common words, numbers and compressed runs of JSON punctuation."""
    count = 0
    for match in PIECES.finditer(text):
        part = match[0]
        if not part.isascii():
            count += 2 if ord(part[0]) > 65535 else 1
        elif part.isalpha():
            count += 1 + (len(part) - 1) // 8
        elif part.isdigit():
            count += 1
        else:
            count += (len(part) + 2) // 3
    return count


def record(stage, kind, words, given=None):
    if kind not in TOOLS + HOOKS:
        return
    args = 0
    if given is not None:
        visible = {k: v for k, v in given.items() if k not in ("session", "agent")}
        args = estimate(json.dumps(visible, ensure_ascii=False, separators=(",", ":")))
    row = [kind, args, estimate(words), aiviz_stage.VERSION]
    try:
        # Session startup alone must not create a visible stage.
        deferred = stage.parent / ".sessions" / (aiviz_stage.file_id(stage.name) + ".usage")
        path = stage / "usage.jsonl"
        if kind == "SessionStart" and not stage.is_dir():
            path = deferred
        path.parent.mkdir(parents=True, exist_ok=True)
        if path != deferred and deferred.exists():
            try:
                with deferred.open("rb") as first:
                    header = first.read()
                deferred.unlink()
                with path.open("ab", buffering=0) as file:
                    file.write(header)
            except FileNotFoundError:
                pass
        with open(path, "ab", buffering=0) as file:
            file.write((json.dumps(row) + "\n").encode())
    except OSError:
        pass  # Measurement must never interrupt the work.


def summary(stage):
    """On demand only. Calling this never creates events or activity."""
    totals, versions, recent = {}, {}, []
    try:
        with open(stage / "usage.jsonl", "rb") as rows:
            for line in rows:
                try:
                    kind, args, context, version = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if (kind not in TOOLS + HOOKS or type(args) is not int or type(context) is not int
                        or not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version)):
                    continue
                versions["mcp" if kind in TOOLS else "hook"] = version
                item = totals.setdefault(kind, dict(count=0, arguments=0, context=0))
                item["count"] += 1
                item["arguments"] += args
                item["context"] += context
                if kind in TOOLS:
                    recent = [*recent[-7:], dict(tool=kind, arguments=args, context=context)]
    except OSError:
        pass
    return dict(registration=REGISTRATION, server=aiviz_stage.VERSION, versions=versions, totals=totals, recent=recent)
