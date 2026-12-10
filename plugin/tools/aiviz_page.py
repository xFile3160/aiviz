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
  /api/<stage>/journal      the stage's journal from byte ?from=, whole lines
  /api/<stage>/asks         the choices waiting for the person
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
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_stage

PORT = int(os.environ.get("AIVIZ_PORT", 8377))
PAGE = pathlib.Path(__file__).parent.parent / "page" / "index.html"
NAMED = re.compile(r"[\w][\w.~-]*")
ARCHIVE = ".archive"  # in the live folder: the stages put away, each as <name>~<date>-<time>


SHARED = sys.platform == "linux"  # there a port is shared only among one user's processes
BEAT = 5.0  # seconds between two looks at who else serves the page
LOOKS = 4  # how many times a look asks
PATIENCE = 3.0  # seconds a starting session's server is given to take the port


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


def stages(root: pathlib.Path) -> list[dict]:
    """The stages of a folder, the live one or its archive, newest first."""
    found = []
    for journal in root.glob("*/journal.jsonl"):
        title = (aiviz_stage.read(journal.parent / "view.json") or {}).get("title", "")
        found.append({"name": journal.parent.name, "title": title, "changed": journal.stat().st_mtime})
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


def since(stage: pathlib.Path, start: int) -> dict:
    """The journal's whole lines from a byte on, and the byte to ask from next."""
    try:
        with open(stage / "journal.jsonl", "rb") as file:
            file.seek(start)
            data = file.read()
    except OSError:
        return {"next": 0, "events": []}
    whole = data[: data.rfind(b"\n") + 1]
    events = []
    for line in whole.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return {"next": start + len(whole), "events": events}


def asks(stage: pathlib.Path) -> list[dict]:
    found = []
    for file in sorted((stage / "asks").glob("*.json")):
        asked = aiviz_stage.read(file)
        if asked:
            answered = aiviz_stage.read(stage / "answers" / file.name)
            found.append({**asked, "answered": answered["choice"] if answered else None})
    return found


def answer(stage: pathlib.Path, given: dict) -> bool:
    """Keeps the person's answer to a choice that is waiting, if it is one of its options."""
    name = str(given.get("id", ""))
    asked = aiviz_stage.read(stage / "asks" / f"{name}.json") if name.isdigit() else None
    if not asked or given.get("choice") not in [option.get("label") for option in asked["options"]]:
        return False
    aiviz_stage.write(stage / "answers" / f"{name}.json", {"id": name, "choice": given["choice"]})
    return True


def handler(live: pathlib.Path, hosts: set):

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):  # the agent's server speaks on the standard streams
            pass

        def send(self, status: int, body: bytes = b"", kind: str = "application/json") -> None:
            self.send_response(status)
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
                return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if parts == ["api", "proof"]:
                return self.send(200, json.dumps({"proof": proof(live, query.get("nonce", [""])[0][:64]), "version": self.server.version}).encode())
            if not self.keyed():
                return self.send(403)
            if parts == ["api", "stages"]:
                return self.send(200, json.dumps(stages(live)).encode())
            if parts == ["api", "archive"]:
                return self.send(200, json.dumps(stages(live / ARCHIVE)).encode())
            root, parts = self.placed(parts)
            stage = self.stage(root, parts[1]) if len(parts) == 3 else None
            if stage and parts[0] == "api" and parts[2] == "journal":
                start = query.get("from", ["0"])[0]
                return self.send(200, json.dumps(since(stage, int(start) if start.isdigit() else 0)).encode())
            if stage and parts[0] == "api" and parts[2] == "asks":
                return self.send(200, json.dumps(asks(stage)).encode())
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
                given = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)))
            except (ValueError, json.JSONDecodeError):
                return self.send(400)
            if act == "answer":
                return self.send(200 if isinstance(given, dict) and answer(stage, given) else 400)
            done = {"archive": lambda: archive(live, stage), "restore": lambda: restore(live, stage), "delete": lambda: delete(stage)}[act]()
            return self.send(200 if done else 409)

    return Handler


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"  # there it would let another program take a port in use
    version = aiviz_stage.VERSION
    live = None
    look = 0.0  # when it next looks at who else serves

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
    with a new key. Where the system lets only one user's processes share a
    port, a session joins the session that serves and the key goes on;
    elsewhere one serves, the others stand by, and the one that takes over
    has a new key.

    The port is taken first and who serves on it is asked after: from the
    moment it is taken no other user's program can have it, so a session
    found serving then has held it without a break."""
    hosts = set()
    aiviz_stage.private(live)
    server = Server(("127.0.0.1", port), handler(live, hosts), bind_and_activate=False)
    try:
        server.server_bind()
        held, version = serving(live, server.server_address[1])
        if held == "other":
            raise OSError(f"port {server.server_address[1]} is held by another program")
        if held == "ours" and newer(version, server.version):
            raise OSError(f"version {version} of the plugin serves the page")
        if held != "ours":
            aiviz_stage.renew(live)
        server.server_activate()
    except BaseException:
        server.server_close()
        raise
    hosts.update(f"{name}:{server.server_address[1]}" for name in ("127.0.0.1", "localhost"))
    server.live, server.look = live, time.monotonic() + BEAT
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
