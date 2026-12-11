#!/usr/bin/env python3
"""python3 tools/aiviz_live_test.py

How closely and how fast the page follows what the agents do, in numbers:

  where     each call lights the part it works on, as it starts: the part of
            the file it reads, searches or writes, or that its command names
  KPIs      a scripted session of two agents, run through the real hooks and
            server on a simulated clock, scored as aiviz_smooth scores a real
            one: right block lit, reaction, missed actions, longest blind
            stretch; for the page as it is, and as it was (lit for 90 s after
            a write), from the same journal
  push      a page waiting on the journal hears of a new line within LAG
  cost      the hook that runs before every call loads no server, and takes
            under BUDGET seconds

AIVIZ_KPI=1 prints the numbers measured.
"""

import datetime
import io
import json
import os
import pathlib
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_page
import aiviz_smooth
import aiviz_stage
from aiviz_mcp_test import Stage, edit

TOOLS = pathlib.Path(__file__).parent
LAG = 0.15  # seconds at most from a line written to a waiting page having it
BUDGET = 0.3  # seconds the hook before a call may take, at the median
SAY = os.environ.get("AIVIZ_KPI") == "1"
PARTS = [
    {"id": "parse", "label": "Parser", "files": ["lib/parse.py"], "to": ["total"]},
    {"id": "tax", "label": "Tax", "files": ["lib/tax.py"], "to": ["total"]},
    {"id": "total", "label": "Total", "files": ["lib/total.py"], "to": ["render"]},
    {"id": "render", "label": "Render", "files": ["lib/render.py"]},
    {"id": "tests", "label": "Tests", "files": ["tests"], "to": ["total"]},
]
BASE = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)


def told(name, text):
    if SAY:
        print(f"\n[{name}]\n{text}", file=sys.stderr)


class Live(Stage):
    def setUp(self):
        super().setUp()
        self.call("show", title="Invoice", parts=PARTS)

    def before(self, tool, agent=None, **given):
        """The hook before a call, as the app runs it; what it told the app."""
        return self.hook("before", tool_name=tool, tool_input=given, **({"agent_id": agent, "agent_type": "Explore"} if agent else {}))

    def focus(self):
        found = self.journal("focus")
        self.assertTrue(found, "no focus recorded")
        return found[-1]


class WhereTest(Live):
    def test_a_call_lights_the_part_it_works_on_as_it_starts(self):
        cases = [
            ("Read", {"file_path": "/w/s/lib/parse.py"}, "parse", "Read parse.py"),
            ("Grep", {"pattern": "rate", "path": "lib/tax.py"}, "tax", "Grep tax.py"),
            ("Glob", {"pattern": "*.py", "path": "tests"}, "tests", "Glob tests"),
            ("Edit", {"file_path": "/w/s/lib/total.py", "old_string": "a", "new_string": "b"}, "total", "Edit total.py"),
            ("Bash", {"command": "python3 -m pytest tests/test_tax.py -q"}, "tests", "Bash test_tax.py"),
            ("Bash", {"command": "cat lib/render.py | head"}, "render", "Bash render.py"),
            ("Bash", {"command": "make check"}, None, "Bash"),
            ("apply_patch", {"command": "*** Begin Patch\n*** Update File: lib/tax.py\n@@\n-a\n+b\n*** End Patch"}, "tax", "apply_patch tax.py"),
            ("mcp__aiviz__update", {"id": "render", "note": "x"}, "render", "update render"),
            ("mcp__aiviz__ask", {"question": "q", "part": "tax"}, "tax", "ask tax"),
            ("Grep", {"pattern": "subtotal"}, None, "Grep subtotal"),
            ("Read", {"file_path": "/elsewhere/notes.md"}, None, "Read notes.md"),
            ("WebSearch", {"query": "x"}, None, "WebSearch"),
            ("mcp__aiviz__update", {"id": "nothing", "note": "x"}, None, "update nothing"),
        ]
        for tool, given, part, what in cases:
            self.before(tool, **given)
            seen = self.focus()
            self.assertEqual((seen["part"], seen["who"], seen["tool"], seen["what"]), (part, "main", tool, what), tool)
        self.assertEqual(len(self.journal("focus")), len(cases))

    def test_a_command_s_text_is_never_kept(self):
        # A secret on a command line stays off the journal and the page: only the tool and the file's name are kept.
        self.before("Bash", command='curl -H "Authorization: Bearer sk-SECRET" -d @lib/tax.py https://x.example')
        self.before("Bash", command="TOKEN=sk-SECRET make deploy")
        self.assertEqual([(e["part"], e["what"]) for e in self.journal("focus")], [(None, "Bash"), (None, "Bash")])
        self.before("Bash", command="API_KEY=sk-SECRET python3 lib/tax.py")
        self.assertEqual((self.focus()["part"], self.focus()["what"]), ("tax", "Bash tax.py"))
        self.assertNotIn("sk-SECRET", (self.stage / "journal.jsonl").read_text())

    def test_a_command_that_names_no_file_is_at_the_part_the_agent_is_at(self):
        self.before("Bash", command="make check")
        self.assertIsNone(self.focus()["part"])
        self.hook("changed", **edit("/w/s/lib/tax.py"))
        self.before("Bash", command="make check")
        self.assertEqual(self.focus()["part"], "tax")

    def test_each_agent_has_its_own_focus_and_it_ends_with_the_agent(self):
        self.before("Read", file_path="/w/s/lib/parse.py")
        self.before("Read", agent="x1", file_path="/w/s/lib/render.py")
        self.assertEqual([(e["who"], e.get("as"), e["part"]) for e in self.journal("focus")], [("main", "", "parse"), ("x1", "Explore", "render")])
        self.hook("stop", agent_id="x1")
        self.assertEqual([(e["who"]) for e in self.journal("idle")], ["x1"])
        # Sent back to show what it changed, the session has not ended: it is still at work.
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.assertIn("decision", self.hook("stop"))
        self.assertEqual(len(self.journal("idle")), 1)
        self.draws("update", id="parse", result={"type": "case", "in": "1", "out": "2"})
        self.assertEqual(self.hook("stop"), "")
        self.assertEqual([e["who"] for e in self.journal("idle")], ["x1", "main"])

    def test_a_drawing_call_still_carries_the_session_and_a_write_is_still_held(self):
        said = json.loads(self.hook("before", tool_name="mcp__aiviz__update", tool_input={"id": "tax"}, session_id="1234567890"))
        self.assertEqual(said["hookSpecificOutput"].get("updatedInput"), {"id": "tax", "session": "1234567890"})
        for n in range(3):
            self.hook("changed", **edit(f"/w/s/other/{n}.py"))
        self.assertIn("deny", self.before("Edit", file_path="/w/s/other/9.py"))
        self.assertEqual(self.before("Read", file_path="/w/s/other/9.py"), "")


class NoMapTest(Stage):
    def test_nothing_is_recorded_before_there_is_a_map(self):
        self.hook("before", tool_name="Read", tool_input={"file_path": "/w/s/lib/parse.py"})
        self.hook("stop")
        self.assertFalse((self.stage / "journal.jsonl").exists())


class Clock:
    def __init__(self):
        self.at = 0.0

    def now(self, zone=None):
        return BASE + datetime.timedelta(seconds=self.at)


A = lambda who, s, d, tool, given, part: {"who": who, "s": s, "d": d, "tool": tool, "input": given, "part": part}
# Two agents at work for 41 seconds, as the demo played it, the session's first two calls made together: the parts each call works on are
# given here, by hand, not worked out by the code under test.
SCRIPT = [
    A("main", 0, 2.5, "Read", {"file_path": "/w/s/lib/parse.py"}, "parse"),
    A("main", 0.02, 2.48, "Read", {"file_path": "/w/s/lib/tax.py"}, "tax"),  # made together with the one above
    A("main", 2.8, 1.2, "Grep", {"pattern": "subtotal"}, None),
    A("main", 4.2, 3, "Edit", {"file_path": "/w/s/lib/total.py"}, "total"),
    A("main", 7.5, 6, "Bash", {"command": "python3 -m pytest tests -q"}, "tests"),
    A("main", 14, 4, "Edit", {"file_path": "/w/s/lib/tax.py"}, "tax"),
    A("main", 18.3, 2, "Read", {"file_path": "/w/s/lib/total.py"}, "total"),
    A("main", 20.5, 3.5, "Edit", {"file_path": "/w/s/lib/total.py"}, "total"),
    A("main", 24.3, 7, "Bash", {"command": "python3 -m pytest tests -q"}, "tests"),
    A("main", 31.5, 1, "mcp__aiviz__update", {"id": "total", "result": {"type": "case", "in": "3 items", "out": "10.70"}}, "total"),
    A("main", 33, 3, "Edit", {"file_path": "/w/s/lib/render.py"}, "render"),
    A("main", 36.2, 5, "Bash", {"command": "python3 -m pytest tests -q"}, "tests"),
    A("x1", 6, 3, "Read", {"file_path": "/w/s/tests/test_tax.py"}, "tests"),
    A("x1", 9.2, 4.5, "Write", {"file_path": "/w/s/tests/test_tax.py"}, "tests"),
    A("x1", 14, 6, "Bash", {"command": "python3 -m pytest tests/test_tax.py"}, "tests"),
    A("x1", 20.5, 2.5, "Read", {"file_path": "/w/s/lib/tax.py"}, "tax"),
    A("x1", 23.2, 3, "Edit", {"file_path": "/w/s/lib/tax.py"}, "tax"),
    A("x1", 26.5, 5.5, "Bash", {"command": "python3 -m pytest tests/test_tax.py"}, "tests"),
    A("x1", 32.2, 1, "mcp__aiviz__update", {"id": "tax", "result": {"type": "case", "in": "10.00 at 7%", "out": "0.70"}}, "tax"),
]


class KpiTest(Live):
    """The scripted session through the real hooks and server, then scored."""

    def run_script(self):
        clock = Clock()
        self.enterContext(mock.patch.object(aiviz_stage, "datetime", types.SimpleNamespace(datetime=types.SimpleNamespace(now=clock.now), timezone=datetime.timezone)))
        steps = sorted([(a["s"], 1, a) for a in SCRIPT] + [(a["s"] + a["d"], 0, a) for a in SCRIPT], key=lambda step: (step[0], step[1]))
        for at, starts, a in steps:
            clock.at = at
            agent = None if a["who"] == "main" else a["who"]
            if starts:
                self.before(a["tool"], agent=agent, **a["input"])
            elif a["tool"] in ("Edit", "Write"):
                self.hook("changed", **edit(a["input"]["file_path"]), **({"agent_id": agent} if agent else {}))
            elif a["tool"] == "Bash":
                self.hook("changed", tool_name="Bash", tool_input=a["input"], tool_response={"stdout": "Ran 4 tests in 0.01s\n\nOK\n"}, **({"agent_id": agent} if agent else {}))
            elif a["tool"].startswith("mcp__aiviz__"):
                self.draws("update", agent=agent, **a["input"])
        clock.at = 41.5
        self.hook("stop")
        self.hook("stop", agent_id="x1")
        scored = [{"t": BASE.timestamp() + a["s"], "end": BASE.timestamp() + a["s"] + a["d"], "who": a["who"], "part": a["part"]} for a in SCRIPT if a["part"]]
        return aiviz_smooth.scores(scored, self.journal())

    def test_the_page_follows_the_agents_part_by_part(self):
        result = self.run_script()
        told("scripted session, 2 agents, 18 actions on a part", aiviz_smooth.table(result))
        now, was = result["focus"], result["writes"]
        self.assertEqual(now["actions"], 18)
        # The page as it is: every action's part lit for the whole of it, from its first instant.
        self.assertGreaterEqual(now["right"], 0.999)
        self.assertEqual(now["missed"], 0)
        self.assertEqual(now["reaction_p95"], 0.0)
        self.assertEqual(now["blind"], 0.0)
        # As it was, from the same journal: reads and tests never lit a part, a write only once done.
        self.assertLess(was["right"], 0.6)
        self.assertGreaterEqual(was["missed"], 8)
        self.assertGreater(was["blind"], 5.0)

    def test_the_scores_are_what_they_say(self):
        lit = [(2, 5, "p", "a"), (7, 12, "p", "b"), (15, 40, "q", "b")]
        scored = [{"t": 0, "end": 10, "who": "a", "part": "p"}, {"t": 20, "end": 30, "who": "a", "part": "q"}]
        result = aiviz_smooth.score(scored, lit)
        # 3 + 3 of the first ten seconds, all of the second ten; the second was lit before it began, by another agent.
        self.assertEqual(result, {"actions": 2, "right": 0.8, "reaction_p50": 2, "reaction_p95": 2, "missed": 1, "blind": 2})


class PushTest(Live):
    def setUp(self):
        super().setUp()
        self.server = aiviz_page.serve(self.live, 0)
        self.at = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.next = aiviz_page.since(self.stage, 0)["next"]

    def read(self, query):
        request = urllib.request.Request(f"{self.at}/api/s/journal?{query}", headers={"X-Aiviz-Key": aiviz_stage.key(self.live)})
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read())

    def lines(self, query):
        """What a read says of the journal's lines: where to ask from next, and what is new."""
        read = self.read(query)
        return {"next": read["next"], "events": read["events"]}

    def test_a_waiting_page_hears_of_a_line_as_it_is_written(self):
        lags = []
        for _ in range(10):
            got = {}
            asked = threading.Thread(target=lambda: got.update(read=self.read(f"from={self.next}&wait=5"), at=time.monotonic()))
            asked.start()
            time.sleep(0.2)
            self.assertNotIn("read", got)  # held: nothing new yet
            written = time.monotonic()
            aiviz_stage.record(self.stage, {"kind": "focus", "inside": "", "part": "tax", "who": "main"})
            asked.join(5)
            lags.append(got["at"] - written)
            self.assertEqual([e["part"] for e in got["read"]["events"]], ["tax"])
            self.next = got["read"]["next"]
        told("push: line written -> waiting page has it", f"p50 {statistics.median(lags) * 1000:.0f} ms, max {max(lags) * 1000:.0f} ms")
        self.assertLess(max(lags), LAG)

    def test_a_wait_with_no_news_ends_and_a_wait_is_bounded(self):
        started = time.monotonic()
        self.assertEqual(self.lines(f"from={self.next}&wait=0.4"), {"next": self.next, "events": []})
        self.assertTrue(0.35 < time.monotonic() - started < 2)
        with mock.patch.object(aiviz_page, "HOLD", 0.2, create=True):
            started = time.monotonic()
            self.read(f"from={self.next}&wait=999")
            self.assertLess(time.monotonic() - started, 2)
        for odd in ("abc", "-1", "1e9"):
            started = time.monotonic()
            self.read(f"from={self.next}&wait={odd}")
            self.assertLess(time.monotonic() - started, 0.3, odd)

    def test_a_journal_that_began_again_is_read_from_its_start_at_once(self):
        started = time.monotonic()
        self.assertEqual(self.lines(f"from={self.next + 10_000}&wait=5"), {"next": 0, "events": []})
        self.assertLess(time.monotonic() - started, 1)


class CostTest(Live):
    def run_hook(self, script):
        given = json.dumps({"cwd": "/w/s", "tool_name": "Read", "tool_input": {"file_path": "/w/s/lib/tax.py"}})
        return subprocess.run([sys.executable, "-c", script], input=given, capture_output=True, text=True, env={**os.environ, "AIVIZ_LIVE": str(self.live)}, cwd=TOOLS, check=True)

    def test_the_hook_before_a_call_loads_no_server(self):
        done = self.run_hook("import sys, aiviz_hook; aiviz_hook.main(['before']); print(sorted(m for m in ('aiviz_mcp', 'aiviz_page', 'http.server') if m in sys.modules))")
        self.assertEqual(done.stdout.strip(), "[]")
        self.assertEqual(self.focus()["part"], "tax")

    def test_the_hook_before_a_call_takes_little_time(self):
        took = []
        for _ in range(15):
            started = time.monotonic()
            self.run_hook("import runpy, sys; sys.argv = ['aiviz_hook.py', 'before']; runpy.run_path('aiviz_hook.py', run_name='__main__')")
            took.append(time.monotonic() - started)
        told("hook before a call (python start included)", f"p50 {statistics.median(took) * 1000:.0f} ms, max {max(took) * 1000:.0f} ms")
        self.assertLess(statistics.median(took), BUDGET)


if __name__ == "__main__":
    unittest.main()
