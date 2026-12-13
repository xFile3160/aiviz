"""Choice replies and delivery receipts, stored with the choice."""

import contextlib
import json
import os
import re
import time
import uuid

import aiviz_stage

MAX_TEXT = 2000


@contextlib.contextmanager
def locked(stage):
    archived = stage.parent.name == ".archive"
    root = stage.parent.parent if archived else stage.parent
    name = stage.name.rpartition("~")[0] if archived else stage.name
    locks = root / ".choice-locks"
    locks.mkdir(parents=True, exist_ok=True)
    with open(locks / aiviz_stage.file_id(name), "a+b") as file:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(file.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(file.fileno(), fcntl.LOCK_EX)
        yield


def messages(file, asked):
    saved = asked.get("messages", [])
    if any("choice" in reply for reply in saved):
        return saved
    # An older page server may still be serving this stage during a plugin update.
    try:
        with open(file.parent.parent / "answers" / file.name) as old:
            legacy = json.load(old)
            request = f"legacy-{os.fstat(old.fileno()).st_mtime_ns}"
    except (OSError, ValueError):
        return saved
    if not isinstance(legacy, dict) or not (legacy.get("choice") or legacy.get("says")):
        return saved
    if "messages" not in asked:
        return [legacy]
    if any(reply.get("request") == request for reply in saved):
        return saved
    return [*saved, {**legacy, "request": request, "received": False}]


CLOSED = ("handled", "withdrawn", "superseded")


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]{1,30}", value)


def owner(asked, who, scope):
    return asked.get("agent", "main") == who and asked.get("_scope", "") == scope


def waiting(file, asked):
    return (asked.get("status") not in CLOSED and
            all(item.get("received") and "choice" not in item for item in messages(file, asked)))


def finish(stage, file, asked, state):
    asked.update(status=state, waited=False)
    aiviz_stage.write(file, asked, parents=False)
    try:
        (stage / "receipts").mkdir(exist_ok=True)
        file.replace(stage / "receipts" / file.name)
    except OSError:
        pass  # Still terminal if moving a durable receipt failed.


def publish(stage, asked, replaces):
    with locked(stage):
        if replaces is not None:
            if not valid_id(replaces):
                return False
            previous = stage / "asks" / f"{replaces}.json"
            old = aiviz_stage.read(previous)
            if not old or not owner(old, asked["agent"], asked["_scope"]) or old.get("inside", "") != asked["inside"] or not waiting(previous, old):
                return False
        aiviz_stage.write(stage / "asks" / f"{asked['id']}.json", asked)
        if replaces is not None:
            finish(stage, previous, old, "superseded")
        return True


def continued(stage, scope, turn):
    """One human turn may quiet an unambiguous question. Never infer an answer."""
    if not (stage / "asks").is_dir():
        return ""
    with locked(stage):
        open_questions = []
        for file in sorted((stage / "asks").glob("*.json")):
            asked = aiviz_stage.read(file)
            if not asked or not owner(asked, "main", scope) or not waiting(file, asked):
                continue
            if asked.get("status") or (asked.get("messages") and not asked.get("reopened")):
                continue
            open_questions.append((file, asked))
        if not open_questions:
            return ""
        if turn:
            seen = stage / ".prompt"
            if aiviz_stage.read(seen) == turn:
                return ""
            aiviz_stage.write(seen, turn, parents=False)
        ids = []
        for file, asked in open_questions:
            if len(open_questions) == 1:
                asked.update(status="chat", waited=False)
            elif asked.get("_discussed"):
                continue
            asked["_discussed"] = True
            aiviz_stage.write(file, asked, parents=False)
            ids.append(asked["id"])
        if len(open_questions) == 1:
            return f"aiviz {ids[0]} folded. resolve handled if answered, pending if unrelated. No option selected."
        if ids:
            return f"aiviz open: {', '.join(ids)}. resolve handled only the question answered in chat."
        return ""


def resolve(stage, name, state, who, scope):
    if not valid_id(name) or state not in ("pending", "handled", "withdrawn"):
        return False
    with locked(stage):
        file = stage / "asks" / f"{name}.json"
        asked = aiviz_stage.read(file)
        if not asked:
            receipt = aiviz_stage.read(stage / "receipts" / file.name)
            return bool(receipt and owner(receipt, who, scope) and receipt.get("status") == state)
        if not owner(asked, who, scope) or not waiting(file, asked):
            return False
        if state == "pending":
            if asked.get("status") == "dismissed":
                return False  # Only the person may undo a dismissal.
            reopen(file, asked)
        else:
            if state == "handled" and not (asked.get("_discussed") or messages(file, asked)):
                return False
            finish(stage, file, asked, state)
        return True


def reopen(file, asked):
    asked.pop("status", None)
    asked.pop("_discussed", None)
    asked["reopened"] = True
    aiviz_stage.write(file, asked, parents=False)


def listed(stage, receipts=False):
    active, closed = [], []
    files = sorted((stage / "asks").glob("*.json"))
    if receipts:
        files += sorted((stage / "receipts").glob("*.json"))[-5:]
    for file in files:
        asked = aiviz_stage.read(file)
        if not isinstance(asked, dict):
            continue
        replies = messages(file, asked)
        answer = next((reply for reply in replies if "choice" in reply), {})
        shown = {**{key: value for key, value in asked.items() if not key.startswith("_")}, "waited": asked.get("waited", False) and time.time() < asked.get("wait_until", float("inf")),
                 "said": (asked.get("said") or []) + [reply["says"] for reply in replies if reply.get("says")], "answered": answer.get("choice")}
        if shown["said"] and not answer and not asked.get("reopened"):
            shown["reply"] = "queued" if any(r.get("says") and not r.get("received") for r in replies) else "received"
        if "messages" in asked:
            shown["messages"] = replies
        shown["needsReply"] = not (answer or shown.get("reply") or asked.get("status"))
        if answer.get("received") or asked.get("status") in CLOSED:
            closed.append(shown)
        else:
            active.append(shown)
    return active + (closed[-5:] if receipts else [])


def submit(stage, given):
    name, request = str(given.get("id", "")), given.get("request")
    if not valid_id(name) or (request is not None and (not isinstance(request, str) or not re.fullmatch(r"[\w-]{1,80}", request, re.ASCII))):
        return False
    file = stage / "asks" / f"{name}.json"
    try:
        with locked(stage):
            asked = aiviz_stage.read(file)
            if asked is None:
                asked = aiviz_stage.read(stage / "receipts" / file.name)
            if not isinstance(asked, dict):
                return False
            if given.get("action") is not None:
                if "choice" in given or "says" in given or not file.is_file() or not waiting(file, asked):
                    return False
                if request and request == asked.get("control"):
                    return asked.get("_action") == given["action"]
                if request:
                    asked.update(control=request, _action=given["action"])
                if given["action"] == "dismiss":
                    asked.update(status="dismissed", waited=False)
                    aiviz_stage.write(file, asked, parents=False)
                elif given["action"] == "reopen" and (asked.get("status") or messages(file, asked)):
                    reopen(file, asked)
                else:
                    return False
                return True
            says = given.get("says")
            if isinstance(says, str) and says.strip():
                reply = {"says": says.strip()[:MAX_TEXT]}
            elif given.get("choice") in [option.get("label") for option in asked["options"]]:
                reply = {"choice": given["choice"]}
            else:
                return False
            replies = messages(file, asked)
            if "messages" not in asked:
                if replies:
                    return all(replies[0].get(key) == value for key, value in reply.items())
                aiviz_stage.write(stage / "answers" / file.name, {"id": name, **reply})
                return True
            if request is not None:
                prior = next((item for item in replies if item.get("request") == request), None)
                if prior is not None:
                    return all(prior.get(key) == value for key, value in reply.items())
            if asked.get("status") in CLOSED or any("choice" in item for item in replies):
                return False
            asked.pop("status", None)
            asked.pop("reopened", None)
            asked["messages"].append({**reply, "request": request or uuid.uuid4().hex, "received": False})
            aiviz_stage.write(file, asked, parents=False)
            return True
    except FileNotFoundError:
        return False


def hand(stage, file, *, waiting, who=None, inside=None, release=False, scope="", cancel=None):
    """Take pending replies as one operation, or hand a timed-out choice to the hooks."""
    if not file.is_file():
        return {}, []
    try:
        with locked(stage):
            asked = aiviz_stage.read(file) or {}
            if not asked:
                return {}, []
            waited = bool(asked.get("waited"))
            still_waiting = waited and time.time() < asked.get("wait_until", float("inf"))
            if (waiting and not waited) or (not waiting and still_waiting):
                return {}, []
            if waiting and cancel is not None and cancel.is_set():
                # A host stopped listening. Leave any queued answers for its next hook.
                asked["waited"] = False
                aiviz_stage.write(file, asked, parents=False)
                return {}, []
            if who is not None:
                if asked.get("_scope") and asked["_scope"] != scope:
                    return {}, []
                owner = asked.get("agent")
                if (owner != who if owner is not None else asked.get("inside", "") != inside):
                    return {}, []
            messages_on_choice = messages(file, asked)
            replies = [item for item in messages_on_choice if not item.get("received")]
            if not (replies or release):
                return asked, []
            asked["waited"] = False
            if "messages" in asked:
                asked["messages"] = messages_on_choice
                for item in replies:
                    item["received"] = True
                if any("choice" in item for item in replies):
                    finish(stage, file, asked, "selected")
                else:
                    aiviz_stage.write(file, asked, parents=False)
            else:
                legacy = stage / "answers" / file.name
                if replies and "choice" in replies[0]:
                    file.unlink(missing_ok=True)
                else:
                    asked["said"] = (asked.get("said") or []) + [item["says"] for item in replies if item.get("says")]
                    aiviz_stage.write(file, asked, parents=False)
                legacy.unlink(missing_ok=True)
            return asked, replies
    except FileNotFoundError:
        return {}, []
