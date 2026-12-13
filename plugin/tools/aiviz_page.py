#!/usr/bin/env python3
"""The page the person watches, and the small server behind it.

  python3 aiviz_page.py    serves the page until stopped, to look at runs
                           when no session is open

The agent's server (aiviz_mcp.py) serves it too, for as long as a session
runs. It listens on this machine only, 127.0.0.1, on AIVIZ_PORT or 8377.
With several sessions open, on Linux each serves on the same port; elsewhere
one of them serves and the others stand by.

The page's address carries a key after the #, where no server is sent it.
The page sends it with its requests, and only to a server that has shown it
knows it: another user of the machine, who can reach the port or take it
when it is free, reads nothing and is given nothing. A key is good for as
long as the port is held without a break, and no longer.

  /                         the page (page/index.html)
  /api/proof?nonce=         shows that this server knows the key, without
                            giving it: how a session tells the page's own
                            server from another program on the port
  /api/stages               the stages that have a map, newest first
  /api/<stage>/journal      the stage's journal from byte ?from=, whole lines;
                            with ?wait=<seconds> (at most 25) it answers as
                            soon as there is a new line, or when the wait ends
  /api/<stage>/usage        estimates by hook and tool, and observed versions
  /api/<stage>/asks         decisions and their delivery status
  /api/<stage>/answer       POST {"id", "choice"}: the person's answer
  /kept/<stage>/<file>      a picture a result shows
  /api/<stage>/archive      POST: puts the stage away, off the list
  /api/<stage>/delete       POST: removes the stage for good
  /api/archive              the stages put away, newest first
  /api/archive/<stage>/...  journal and delete as above, and restore
  /kept/archive/<stage>/<file>

All but the first two ask for the key, in the X-Aiviz-Key header.
"""

import hashlib
import hmac
import http.server
import json
import mimetypes
import os
import pathlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_choices
import aiviz_now
import aiviz_stage
import aiviz_usage

PORT = int(os.environ.get("AIVIZ_PORT", 8377))
PAGE = pathlib.Path(__file__).parent.parent / "page" / "index.html"
NAMED = re.compile(r"[\w][\w.~-]*")
ARCHIVE = ".archive"  # in the live folder: the stages put away, each as <name>~<date>-<time>


SHARED = sys.platform == "linux"  # there a port is shared only among one user's processes
BEAT = 5.0  # seconds between two looks at who else serves the page
LOOKS = 4  # how many times a look asks
SETTLE = 2.0  # seconds after which sessions that start together have one key between them
AGAIN = 30.0  # seconds within which the page is opened again once, however many sessions start
WATCHED = 90.0  # seconds since a page last asked for news within which one counts as open: a tab out of sight asks once a minute
OPEN = os.environ.get("AIVIZ_OPEN", "1") != "0"  # whether a session's first map opens the page for the person
PATIENCE = 3.0  # seconds a starting session's server is given to take the port
HOLD = 25.0  # seconds at most a page's request for news is held until there is some
LOOK = 0.02  # seconds between two looks at a held journal
GLANCE = 0.2  # seconds between two summaries while a read of /api/now is held: a summary looks at every stage


def address(live: pathlib.Path, name: str = "", port=None) -> str:
    """Where the person opens the page: the key, then the stage to show,
    both after the #, which a browser keeps to itself."""
    at = f"http://127.0.0.1:{PORT if port is None else port}/#key={aiviz_stage.key(live)}"
    return at + (f"&stage={urllib.parse.quote(name)}" if name else "")


def proof(live: pathlib.Path, nonce: str) -> str:
    return hmac.new(aiviz_stage.key(live).encode(), nonce.encode(), hashlib.sha256).hexdigest()


def holder(live: pathlib.Path, port=None) -> str:
    """Who holds the page's port: "free", "ours" (a session of this live
    folder serves the page there) or "other" (another program, to which the
    key must not be sent)."""
    return serving(live, port)[0]


def serving(live: pathlib.Path, port=None) -> tuple:
    """Who holds the page's port, as holder says it, and the version of the
    plugin that answered when it is ours. Where sessions share the port,
    one of them answers, not always the same."""
    nonce = secrets.token_hex(8)
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(f"http://127.0.0.1:{PORT if port is None else port}/api/proof?nonce={nonce}", timeout=2) as answer:
            shown = json.loads(answer.read())
    except urllib.error.HTTPError:
        return "other", ""
    except urllib.error.URLError as fault:
        return ("free" if isinstance(fault.reason, ConnectionRefusedError) else "other"), ""
    except (OSError, ValueError):
        return "other", ""
    if isinstance(shown, dict) and hmac.compare_digest(str(shown.get("proof")), proof(live, nonce)):
        return "ours", str(shown.get("version", ""))
    return "other", ""


def newer(version: str, than: str) -> bool:
    """Whether a version of the plugin is later than another; one that does not say is the earliest."""
    number = lambda text: tuple(int(part) for part in text.split(".")) if re.fullmatch(r"\d+(\.\d+)*", text) else ()
    return number(version) > number(than)


def watched(live: pathlib.Path) -> bool:
    """Whether a page is open in a browser: one asked for news not long ago."""
    try:
        return time.time() - (live / ".seen").stat().st_mtime < WATCHED
    except OSError:
        return False


def doorway(live: pathlib.Path, name: str = "", port=None) -> pathlib.Path:
    """Writes the file that leads a browser to the page, and says where it is.

    It carries the key, so it is for the person's eyes only, like the key's
    own file. What is handed to a browser, and so seen for a moment by the
    machine's other users, is this file's path and not the key. The browser
    reads it from the disk and goes on to the page's address, which keeps
    the key after its #."""
    at = json.dumps(address(live, name, port)).replace("<", "\\u003c")
    aiviz_stage.secret(live / "open.html", f'<!doctype html><meta charset="utf-8"><title>aiviz</title><script>location.replace({at})</script>\n')
    return live / "open.html"


def launch(file: pathlib.Path) -> bool:
    """Hands a file to the person's browser, when this machine has a screen of theirs to show it on."""
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return False
    try:
        if sys.platform == "win32":
            os.startfile(file)
            return True
        if sys.platform == "darwin":
            command = ["open", str(file)]
        elif (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and shutil.which("xdg-open"):
            command = ["xdg-open", str(file)]
        else:
            return False
        # Away from this process's streams: the agent's server speaks on them.
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def shows(live: pathlib.Path, name: str, port=None, launch=launch) -> bool:
    """Opens the page on a session's stage for the person, unless a page is
    open already, a setting says not to, or the port is not ours."""
    if not OPEN or watched(live) or holder(live, port) != "ours":
        return False
    file = doorway(live, name, port)
    (live / ".seen").touch()  # so that two sessions that start together open one page
    return launch(file)


def first(mark: pathlib.Path, within: float) -> bool:
    """Whether this process is the one, of those that try within a while, to do a thing once."""
    try:
        if time.time() - mark.stat().st_mtime >= within:
            mark.unlink()
    except OSError:
        pass
    try:
        os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except OSError:
        return False


def again(live: pathlib.Path, port=None, launch=launch) -> bool:
    """Opens the page again for a person whose open page has just lost its
    key: the port was let go while they watched (every session restarted
    at once, after an update), so the key is new and their page is shut.
    Once, however many sessions start together."""
    if not OPEN or holder(live, port) != "ours" or not first(live / ".again", AGAIN):
        return False
    file = doorway(live, port=port)
    (live / ".seen").touch()  # a session's first map does not open a second one
    return launch(file)


def stages(root: pathlib.Path) -> list[dict]:
    """The stages of a folder, the live one or its archive, newest first."""
    found = []
    for journal in root.glob("*/journal.jsonl"):
        view = aiviz_stage.read(journal.parent / "view.json")
        if view is None:
            continue  # a session that drew nothing has no picture
        try:
            found.append({"name": journal.parent.name, "title": view.get("title", ""), "changed": journal.stat().st_mtime})
        except FileNotFoundError:
            continue  # archived during the list read
    return sorted(found, key=lambda stage: -stage["changed"])


def archive(live: pathlib.Path, stage: pathlib.Path) -> bool:
    """Puts a stage away, whole, under its name and the moment: off the list,
    and a session that draws for the same folder afterwards starts afresh."""
    (live / ARCHIVE).mkdir(exist_ok=True)
    return moved(stage, live / ARCHIVE / f"{stage.name}~{time.strftime('%Y%m%d-%H%M%S')}")


def restore(live: pathlib.Path, stage: pathlib.Path) -> bool:
    """Brings an archived stage back under its name, unless a stage has that name by now."""
    return moved(stage, live / stage.name.rpartition("~")[0])


def moved(stage: pathlib.Path, to: pathlib.Path) -> bool:
    if to.exists():
        return False
    try:
        stage.rename(to)
    except OSError:
        return False
    return True


def delete(stage: pathlib.Path) -> bool:
    """Removes a stage for good: its maps, its journal, its pictures."""
    try:
        shutil.rmtree(stage)
    except OSError:
        return False
    return True


BATCH = 512 * 1024  # Bound catch-up responses without splitting an event.


def since(stage: pathlib.Path, start: int, wait: float = 0.0, stop: threading.Event | None = None, prior: str = "", *, batch=False) -> dict:
    """The journal's whole lines from a byte on, the byte to ask from next, and
    which journal it is: a stage drawn again after an archive starts a new one,
    with a new id, which tells it apart even when the new one is already longer.
    With [wait], held until there is a whole line from that byte on, for that
    many seconds, or until [stop] is set: a page asks again at once, and so
    hears of a line as it is written."""
    until = time.monotonic() + min(max(wait, 0.0), HOLD)
    pause = stop.wait if stop else time.sleep
    while time.monotonic() < until and news(stage, start, prior) is False:
        if pause(LOOK):
            break  # the server stops: it answers at once
    try:
        with open(stage / "journal.jsonl", "rb") as file:
            held = os.fstat(file.fileno())
            identity = {"id": held.st_ino, "generation": aiviz_stage.generation(file, held)}
            if start > held.st_size or (prior and identity["generation"] != prior):
                return {"next": 0, "events": [], **identity}
            file.seek(start)
            data = file.read(BATCH if batch else -1)
            if batch and data and b"\n" not in data:
                data += file.readline()
    except OSError:
        return {"next": 0, "events": [], "id": 0, "generation": ""}
    whole = data[: data.rfind(b"\n") + 1]
    events = [event for line in whole.split(b"\n") if (event := aiviz_stage.event(line))]
    end = start + len(whole)
    if batch and whole and end < held.st_size:
        identity["more"] = True
    return {"next": end, "events": events, **identity}


def waiting(given: str) -> float:
    """How long a read may be held, from its `wait`: none when it asks for none."""
    return min(float(given), HOLD) if re.fullmatch(r"\d{1,3}(\.\d{1,3})?", given) else 0.0


def now() -> int:
    """The server's clock, in milliseconds: clients measure ages by it, not by their own."""
    return int(time.time() * 1000)


def news(stage: pathlib.Path, start: int, prior: str = ""):
    """Whether the journal has a whole line from a byte on: None when it is
    shorter than that, which the page is told at once. A journal not yet
    written has nothing yet."""
    try:
        stat = (stage / "journal.jsonl").stat()
    except OSError:
        return None if prior else False
    if prior and not prior.startswith(f"{stat.st_dev}:{stat.st_ino}:"):
        return None
    size = stat.st_size
    if size < start:
        return None
    if size == start:
        return False
    try:
        with open(stage / "journal.jsonl", "rb") as file:
            file.seek(start)
            return file.readline().endswith(b"\n")
    except OSError:
        return None


def handler(live: pathlib.Path, hosts: set):

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):  # the agent's server speaks on the standard streams
            pass

        def send(self, status: int, body: bytes = b"", kind: str = "application/json", extra: dict | None = None) -> None:
            self.send_response(status)
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def placed(self, parts: list) -> tuple:
            """The folder a request is about, the live one or its archive, and the request without that."""
            if len(parts) == 4 and parts[1] == "archive":
                return live / ARCHIVE, [parts[0], *parts[2:]]
            return live, parts

        def stage(self, root: pathlib.Path, name: str):
            name = urllib.parse.unquote(name)
            return root / name if NAMED.fullmatch(name) and (root / name).is_dir() and not (root / name).is_symlink() else None

        def ours(self) -> bool:
            # Only this machine's own page: not another site's script, nor another name for this address.
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin.split("//")[-1] in hosts)

        def keyed(self) -> bool:
            return hmac.compare_digest((self.headers.get("X-Aiviz-Key") or "").encode(), aiviz_stage.key(live).encode())

        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            parts = [part for part in url.path.split("/") if part]
            query = urllib.parse.parse_qs(url.query)
            if not self.ours():
                return self.send(403)
            if not parts:
                body, nonce = PAGE.read_bytes(), query.get("nonce", [""])[0][:64]
                # An app that loads the page itself checks it came from the server that knows the key.
                signed = {"X-Aiviz-Page-Proof": proof(live, nonce + hashlib.sha256(body).hexdigest())} if nonce else {}
                return self.send(200, body, "text/html; charset=utf-8", signed)
            if parts == ["api", "proof"]:
                return self.send(200, json.dumps({"proof": proof(live, query.get("nonce", [""])[0][:64]), "version": self.server.version}).encode())
            if not self.keyed():
                return self.send(403)
            if self.headers.get("X-Aiviz-Client") != "app":  # an app on a device is not a page open on this machine
                self.server.seen()
            if parts == ["api", "stages"]:
                return self.send(200, json.dumps(stages(live)).encode())
            if parts == ["api", "archive"]:
                return self.send(200, json.dumps(stages(live / ARCHIVE)).encode())
            if parts == ["api", "now"]:
                behind = query.get("since", [""])[0]
                found, until = self.server.summary("updates" in query), time.monotonic() + waiting(query.get("wait", [""])[0])
                while found["token"] == behind and time.monotonic() < until and not self.server.stopping.wait(GLANCE):
                    found = self.server.summary("updates" in query)
                return self.send(200, json.dumps(found).encode())
            root, parts = self.placed(parts)
            stage = self.stage(root, parts[1]) if len(parts) == 3 else None
            if stage and parts[0] == "api" and parts[2] == "journal":
                start = query.get("from", ["0"])[0]
                prior = query.get("generation", [""])[0]
                read = since(stage, int(start) if re.fullmatch(r"[0-9]{1,18}", start) else 0,
                             waiting(query.get("wait", ["0"])[0]), self.server.stopping, prior, batch="batch" in query)
                if prior and not read["generation"]:
                    # A missing journal during a handoff is not a replacement.
                    return self.send(503)
                return self.send(200, json.dumps({**read, "now": now()}).encode())
            if stage and parts[0] == "api" and parts[2] == "usage":
                return self.send(200, json.dumps(aiviz_usage.summary(stage)).encode())
            if stage and parts[0] == "api" and parts[2] == "asks":
                return self.send(200, json.dumps(aiviz_choices.listed(stage, receipts="receipts" in query)).encode())
            if stage and parts[0] == "kept" and NAMED.fullmatch(parts[2]) and (stage / "kept" / parts[2]).is_file():
                kind = mimetypes.guess_type(parts[2])[0] or "application/octet-stream"
                return self.send(200, (stage / "kept" / parts[2]).read_bytes(), kind)
            return self.send(404)

        def do_POST(self):
            root, parts = self.placed([part for part in self.path.split("/") if part])
            away = root != live
            act = parts[2] if len(parts) == 3 and parts[0] == "api" else ""
            stage = self.stage(root, parts[1]) if act in (("restore", "delete") if away else ("answer", "archive", "delete")) else None
            if not self.ours() or not self.keyed() or not stage or self.headers.get("Content-Type") != "application/json":
                return self.send(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 8 * aiviz_choices.MAX_TEXT:
                    return self.send(400)
                given = json.loads(self.rfile.read(length))
            except ValueError:
                return self.send(400)
            if act == "answer":
                return self.send(200 if isinstance(given, dict) and aiviz_choices.submit(stage, given) else 400)
            try:
                with aiviz_choices.locked(stage):
                    if act == "archive" and isinstance(given, dict) and given.get("ifEnded") and not aiviz_now.can_fold(stage, now()):
                        return self.send(409)
                    done = {"archive": lambda: archive(live, stage), "restore": lambda: restore(live, stage), "delete": lambda: delete(stage)}[act]()
            except FileNotFoundError:
                done = False
            return self.send(200 if done else 409)

    return Handler


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 64  # Multiple tabs reconnect together after a server handoff.
    allow_reuse_address = sys.platform != "win32"  # there it would let another program take a port in use
    version = aiviz_stage.VERSION
    live = None
    look = 0.0  # when it next looks at who else serves
    told = 0.0  # when it last noted that a page is open
    back = None  # the timer that opens the page again, when a page lost its key to this start

    def summary(self, updates):
        with self.summary_lock:
            return aiviz_now.summary(self.live, now(), self.summaries, updates=updates)

    def __init__(self, *given, **named):
        self.stopping = threading.Event()  # held reads answer at once when it is set
        self.summaries = {}  # what each stage's journal told, until it changes
        self.summary_lock = threading.Lock()
        super().__init__(*given, **named)

    def shutdown(self):
        self.stopping.set()
        super().shutdown()

    def server_close(self):
        self.stopping.set()
        if self.back:
            self.back.cancel()
        super().server_close()

    def handle_error(self, request, client_address):
        # A page that went away mid-answer, as over a cable that was just reset, is no fault.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)

    def server_bind(self):
        if SHARED:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        super().server_bind()

    def service_actions(self):
        # Sessions that share the port may run different versions of the plugin, after an update.
        # Each looks now and then at who else answers, and leaves the page to a newer one.
        if SHARED and time.monotonic() >= self.look:
            self.look = time.monotonic() + BEAT
            threading.Thread(target=self.yields, daemon=True).start()

    def seen(self) -> None:
        """Notes, for every session, that a page is open: it has just asked with the key."""
        if time.monotonic() - self.told >= 1:
            self.told = time.monotonic()
            try:
                (self.live / ".seen").touch()
            except OSError:
                pass

    def yields(self) -> bool:
        """Stops serving when a newer version of the plugin serves the page too.
        It asks a few times: which of the servers on the port answers is the system's pick."""
        for _ in range(LOOKS):
            held, version = serving(self.live, self.server_address[1])
            if held == "ours" and newer(version, self.version):
                self.shutdown()
                return True
        return False


def serve(live: pathlib.Path, port: int = PORT) -> Server:
    """A server for the page on this machine only; OSError when the port is
    not ours to take.

    A key is good for as long as the port is held without a break, and no
    longer: a key that outlived its server could have been handed, by a
    page left open or an address opened late, to a program that took the
    port meanwhile. So a server that finds nobody of ours serving starts
    with a new key, and opens the page again if one was open with the key
    that ended. Where the system lets only one user's processes share a
    port, a session joins the session that serves and the key goes on;
    elsewhere one serves, the others stand by, and the one that takes over
    has a new key.

    Where the port is shared, it is taken first and who serves on it is
    asked after: from the moment it is taken no other user's program can
    have it, so a session found serving then has held it without a break.
    Elsewhere nothing is asked: to have the port is to know that nobody
    else holds it, and a server that has it and does not listen yet has
    nobody to answer for it."""
    hosts, left = set(), False
    aiviz_stage.private(live)
    server = Server(("127.0.0.1", port), handler(live, hosts), bind_and_activate=False)
    try:
        server.server_bind()
        held, version = serving(live, server.server_address[1]) if SHARED else ("free", "")
        if held == "other":
            raise OSError(f"port {server.server_address[1]} is held by another program")
        if held == "ours" and newer(version, server.version):
            raise OSError(f"version {version} of the plugin serves the page")
        if held != "ours":
            left = watched(live)  # a page is open with the key that ends here
            aiviz_stage.renew(live)
        server.server_activate()
    except BaseException:
        server.server_close()
        raise
    hosts.update(f"{name}:{server.server_address[1]}" for name in ("127.0.0.1", "localhost"))
    server.live, server.look = live, time.monotonic() + BEAT
    doorway(live, port=server.server_address[1])
    if left:
        # Not at once: sessions that start together each make a key, and the last one stays.
        server.back = threading.Timer(SETTLE, lambda: again(live, server.server_address[1]))
        server.back.daemon = True
        server.back.start()
    return server


def settled(live: pathlib.Path, port=None) -> str:
    """Who holds the page's port once a session that starts has had the
    time to take it: its address is given with the key its server has."""
    until = time.monotonic() + PATIENCE
    while True:
        held = holder(live, port)
        if held != "free" or time.monotonic() >= until:
            return held
        time.sleep(0.2)


def keep(live: pathlib.Path, port: int = PORT) -> None:
    """Serves the page, or stands by while the port is not ours to take, for as long as the process runs."""
    while True:
        try:
            with serve(live, port) as server:
                server.serve_forever()  # until a newer version serves the page
        except OSError:
            pass
        time.sleep(5)


def main() -> int:
    live = aiviz_stage.LIVE
    aiviz_stage.private(live)
    held = holder(live)
    if held == "ours":  # a session serves it: there is nothing to keep running here
        print(f"The page is already served at {address(live)}")
        return 0
    try:
        server = serve(live)
    except OSError:
        held = "other"
    if held == "other":
        print(f"Port {PORT} is held by another program. Set AIVIZ_PORT to a free port.")
        return 1
    print(f"The page is at {address(live)}", flush=True)
    try:
        with server:
            server.serve_forever()
        print("A session with a newer version of the plugin serves the page now.")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
