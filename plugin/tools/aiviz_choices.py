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
        shown = {**asked, "waited": asked.get("waited", False) and time.time() < asked.get("wait_until", float("inf")),
                 "said": (asked.get("said") or []) + [reply["says"] for reply in replies if reply.get("says")], "answered": answer.get("choice")}
        if shown["said"] and not answer:
            shown["reply"] = "queued" if any(r.get("says") and not r.get("received") for r in replies) else "received"
        if "messages" in asked:
            shown["messages"] = replies
        if answer.get("received"):
            closed.append(shown)
        else:
            active.append(shown)
    return active + (closed[-5:] if receipts else [])


def submit(stage, given):
    name, request = str(given.get("id", "")), given.get("request")
    if not re.fullmatch(r"[0-9]{1,30}", name) or (request is not None and (not isinstance(request, str) or not re.fullmatch(r"[\w-]{1,80}", request, re.ASCII))):
        return False
    file = stage / "asks" / f"{name}.json"
    try:
        with locked(stage):
            asked = aiviz_stage.read(file)
            if asked is None:
                asked = aiviz_stage.read(stage / "receipts" / file.name)
            if not isinstance(asked, dict):
                return False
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
            if any("choice" in item for item in replies):
                return False
            asked["messages"].append({**reply, "request": request or uuid.uuid4().hex, "received": False})
            aiviz_stage.write(file, asked, parents=False)
            return True
    except FileNotFoundError:
        return False


def hand(stage, file, *, waiting, who=None, inside=None, release=False):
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
            if who is not None:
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
                aiviz_stage.write(file, asked, parents=False)
                if any("choice" in item for item in replies):
                    receipts = stage / "receipts"
                    try:
                        receipts.mkdir(exist_ok=True)
                        file.replace(receipts / file.name)
                    except OSError:
                        pass  # The receipt was already saved with the choice.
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
