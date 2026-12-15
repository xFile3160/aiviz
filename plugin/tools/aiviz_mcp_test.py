#!/usr/bin/env python3
"""python3 tools/aiviz_mcp_test.py"""

import concurrent.futures
import hashlib
import hmac
import io
import os
import json
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_choices
import aiviz_hook
import aiviz_mcp
import aiviz_now
import aiviz_page
import aiviz_stage

PARTS = [
    {"id": "a", "label": "Parser", "files": ["lib/parse.py", "tests/parse_test.py"], "plan": "change", "to": ["b"]},
    {"id": "b", "label": "Formatter", "files": ["lib/fmt"]},
]
PNG = b"\x89PNG\r\n\x1a\n" + b"a picture"
PASSED = {"tool_name": "Bash", "tool_input": {}, "tool_response": {"stdout": "Ran 4 tests in 0.01s\n\nOK\n", "stderr": ""}}


def edit(path, old="def old():\n    pass\n", new="def old():\n    return 1\n"):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": old, "new_string": new}, "tool_response": {}}


class Stage(unittest.TestCase):
    def setUp(self):
        self.live = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stage = self.live / "s"
        # As outside any session, whoever runs the tests.
        self.enterContext(mock.patch.dict(os.environ))
        for named in ("CLAUDE_PROJECT_DIR", "AIVIZ_NAME", "CLAUDE_CODE_SESSION_ID"):
            os.environ.pop(named, None)
        # No test opens a browser: what a server would open again is noted.
        self.again, self.opened = aiviz_page.again, []
        self.enterContext(mock.patch.object(aiviz_page, "again", lambda *given: self.opened.append(given)))

    def call(self, tool, patience=0.0, scope="", **given):
        return aiviz_mcp.call(tool, given, live=self.live, name="s", wait=patience, scope=scope)

    def view(self, inside=None):
        return json.loads(aiviz_stage.picture(self.stage, inside).read_text())

    def journal(self, kind=None):
        return [line for line in aiviz_stage.journal(self.stage) if kind in (None, line["kind"])]

    def hook(self, event, **given):
        out = io.StringIO()
        with mock.patch.object(aiviz_hook, "LIVE", self.live), mock.patch("sys.stdin", io.StringIO(json.dumps({"cwd": "/w/s", **given}))), mock.patch("sys.stdout", out):
            aiviz_hook.main([event])
        return out.getvalue()

    def said(self, event, **given):
        """What a hook tells the agent, whichever way it says it."""
        out = self.hook(event, **given)
        return out and json.dumps(json.loads(out))

    def draws(self, tool, agent=None, **given):
        """A drawing call as the app makes it: the server, then the hook that saw it."""
        text, refused = self.call(tool, **given)
        seen = {"tool_name": f"mcp__aiviz__{tool}", "tool_input": given, "tool_response": [{"type": "text", "text": text}]}
        self.hook("changed", **seen, **({"agent_id": agent} if agent else {}))
        return text, refused


class ServerTest(Stage):
    def test_show_draws_the_map_and_update_changes_adds_and_takes_off_a_part(self):
        self.assertEqual(self.call("show", title="Fix the parser", parts=PARTS), ('Drawn. Stage: "s"', False))
        self.assertEqual(self.call("update", id="a", note="reads units once"), ('Drawn. Stage: "s"', False))
        self.assertEqual(self.view()["parts"][0], {**PARTS[0], "note": "reads units once"})
        # A part is not there until it is given a label; then it is on the map.
        text, refused = self.call("update", id="c", note="x")
        self.assertTrue(refused)
        self.assertIn("a, b. To add one", text)
        self.assertEqual(self.call("update", id="c", label="Units", files=["lib/units.py"], plan="new", to=["a"])[0], 'Drawn. Stage: "s"')
        self.call("update", id="b", to=["c"])
        self.assertEqual([part["id"] for part in self.view()["parts"]], ["a", "b", "c"])
        # Taken off, nothing leads to it any more.
        self.call("update", id="c", gone=True)
        self.assertEqual((len(self.view()["parts"]), self.view()["parts"][1]["to"]), (2, []))
        self.assertEqual([len(line["view"]["parts"]) for line in self.journal("picture")], [2, 2, 3, 3, 2])

    def test_a_map_that_is_not_one_is_refused(self):
        text, refused = self.call("show", title="t", parts=[{"id": str(n), "label": "x"} for n in range(15)])
        self.assertTrue(refused)
        self.assertIn("15 parts", text)
        text, refused = self.call("show", title="t", parts=[{"id": "a", "label": "x", "note": "n" * 200, "to": ["c"], "plan": "later", "files": ["f"] * 9}])
        for why in ("note of a is 200 characters", "leads to c", "plan of a is one of new, change, remove", "names 9 files"):
            self.assertIn(why, text)
        self.assertFalse((self.stage / "view.json").exists())
        self.assertEqual(self.call("update", id="a")[1], True)

    def test_a_part_has_its_own_map_inside(self):
        self.call("show", title="All", parts=PARTS)
        self.call("show", title="The parser", parts=[{"id": "x", "label": "Tokens"}], inside="a")
        self.call("update", id="x", note="split on units", inside="a")
        self.assertEqual(self.view("a")["parts"][0]["note"], "split on units")
        self.assertEqual(self.view()["title"], "All")
        self.assertEqual([line["inside"] for line in self.journal("picture")], ["", "a", "a"])
        text, refused = self.call("show", title="t", parts=PARTS, inside="zz")
        self.assertTrue(refused)
        self.assertIn("a, b", text)

    def test_a_part_is_shown_working_with_a_result(self):
        self.call("show", title="t", parts=PARTS)
        case = {"type": "case", "in": "1h30m", "out": "5400", "was": "error"}
        self.assertEqual(self.call("update", id="a", result=case)[0], 'Drawn. Stage: "s"')
        image = self.live / "out.png"
        image.write_bytes(PNG)
        self.assertEqual(self.call("update", id="b", result={"type": "pictures", "after": str(image), "caption": "The render"})[0], 'Drawn. Stage: "s"')
        first, second = self.journal("result")
        self.assertEqual((first["part"], first["result"], second["part"]), ("a", case, "b"))
        # The picture is kept in the stage, as it was when it was shown.
        image.unlink()
        self.assertEqual((self.stage / second["result"]["after"]).read_bytes(), PNG)
        # Only a picture is kept, whatever the file is called: the page serves what is kept.
        secret = self.live / "id.png"
        secret.write_text("a private key")
        text, refused = self.call("update", id="b", result={"type": "pictures", "after": str(secret)})
        self.assertTrue(refused)
        self.assertIn("is not a picture", text)
        self.assertEqual(len(list((self.stage / "kept").iterdir())), 1)
        for wrong, why in [
            ({"type": "graph"}, "one of case"),
            ({"type": "case", "in": "x"}, 'needs "in" and "out"'),
            ({"type": "case", "in": "x" * 301, "out": "y"}, "small real case"),
            ({"type": "pictures", "after": "/no/such.png"}, "no file"),
            ({"type": "snippet", "after": "x", "caption": "c" * 81}, "caption"),
            ({"type": "table", "columns": ["a"], "rows": [["x" * 7000]]}, "at most 6000"),
            ({"type": "same"}, "what stays as it was"),
        ]:
            text, refused = self.call("update", id="a", result=wrong)
            self.assertTrue(refused)
            self.assertIn(why, text)
        self.assertEqual(len(self.journal("result")), 2)

    def test_same_needs_a_change_and_tests_passed_since(self):
        self.draws("show", title="t", parts=PARTS)
        same = {"type": "same", "caption": "every duration parses as before"}
        self.assertIn("nothing has changed on a", self.call("update", id="a", result=same)[0])
        self.hook("changed", **PASSED)
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.assertIn("no passing test result is recorded since a last changed", self.call("update", id="a", result=same)[0])
        self.hook("changed", **PASSED)
        self.assertEqual(self.call("update", id="a", result=same), ('Drawn. Stage: "s"', False))

    def test_a_choice_waits_for_the_person_or_goes_ahead(self):
        self.call("show", title="t", parts=PARTS)
        options = [
            {"label": "Keep", "why": "nothing moves", "shows": {"type": "case", "in": "a.py", "out": "one file"}},
            {"label": "Split", "why": "two files", "shows": {"type": "pictures", "after": str(self.live / "none.png")}, "sketch": True},
        ]
        self.assertIn("no file", self.call("ask", question="Split it?", options=options, recommend="Keep")[0])
        (self.live / "none.png").write_bytes(PNG)
        self.assertIn("by its label", self.call("ask", question="Split it?", options=options, recommend="Maybe")[0])
        self.assertIn("No part zz", self.call("ask", question="Split it?", options=options, recommend="Keep", part="zz")[0])

        # The person answers while the agent waits: it gets the answer and the choice closes.
        def person():
            while not list((self.stage / "asks").glob("*.json")):
                time.sleep(0.01)
            asked = json.loads(next((self.stage / "asks").glob("*.json")).read_text())
            self.assertEqual((asked["part"], asked["leaning"]), ("a", False))
            self.assertEqual((self.stage / asked["options"][1]["shows"]["after"]).read_bytes(), PNG)
            self.assertEqual([option.get("sketch", False) for option in asked["options"]], [False, True])
            aiviz_choices.submit(self.stage, {"id": asked["id"], "choice": "Split"})

        threading.Thread(target=person).start()
        self.assertEqual(self.call("ask", patience=5, question="Split it?", options=options, recommend="Keep", part="a"), ("The person chose: Split.", False))
        self.assertEqual(list((self.stage / "asks").glob("*")) + list((self.stage / "answers").glob("*")), [])

        # No answer in time, and a choice the agent went ahead with: the hooks carry the answer later.
        self.assertIn("No answer yet", self.call("ask", question="Split it?", options=options, recommend="Keep")[0])
        self.assertIn("Go ahead with Keep", self.call("ask", question="Rename it?", options=options, recommend="Keep", wait=False)[0])
        self.assertEqual(self.said("changed", tool_name="Bash", tool_input={}, tool_response={}), "")
        for asked in (self.stage / "asks").glob("*.json"):
            choice = "Split" if "Split it" in asked.read_text() else "Keep"
            aiviz_choices.submit(self.stage, {"id": asked.stem, "choice": choice})
        # Another agent is not told; the one that asked is, once.
        self.assertEqual(self.said("stop", agent_id="x1"), "")
        self.assertEqual(self.said("changed", agent_id="x1", tool_name="Bash", tool_input={}, tool_response={}), "")
        told = self.said("changed", tool_name="Bash", tool_input={}, tool_response={})
        self.assertIn('Split it?\\": Split.', told)
        self.assertIn('Rename it?\\": Keep, as you recommended.', told)
        self.assertEqual(self.said("stop"), "")

    def test_every_option_of_a_choice_is_shown_or_none_is(self):
        self.call("show", title="t", parts=PARTS)
        ask = lambda *options, **given: self.call("ask", question=given.pop("question", "Round how?"), options=list(options), recommend=options[0]["label"], wait=False, **given)
        up = {"label": "Half-up", "why": "what the invoices say"}
        even = {"label": "Half-even", "why": "no drift over many lines"}
        case = lambda out: {"shows": {"type": "case", "in": "12.345", "out": out}}
        # The option recommended is not the only one drawn: this is sent back every time, naming the bare one.
        for _ in range(2):
            told, refused = ask({**up, **case("12.35")}, even)
            self.assertTrue(refused)
            self.assertIn("Half-even shows nothing, while the other options show", told)
        # A choice whose options all show nothing is sent back once; sent again as it is, it is between words.
        told, refused = ask(up, even)
        self.assertTrue(refused)
        self.assertIn("No option shows something the person can look at", told)
        self.assertIn("send it again as it is", told)
        self.assertEqual(list((self.stage / "asks").glob("*.json")), [])
        self.assertEqual(ask(up, even)[1], False)
        self.assertEqual(ask(up, even, question="Another?")[1], True)
        # Shown, each option is kept with what it shows, as a result is: checked, and its pictures copied.
        self.assertEqual(ask({**up, **case("12.35")}, {**even, **case("12.34"), "sketch": True})[1], False)
        kept = json.loads(sorted((self.stage / "asks").glob("*.json"))[-1].read_text())["options"]
        self.assertEqual([(option["shows"]["out"], option.get("sketch", False)) for option in kept], [("12.35", False), ("12.34", True)])
        self.assertIn('a case needs "in" and "out"', ask({**up, "shows": {"type": "case", "in": "1"}}, {**even, **case("2")})[0])
        self.assertIn("not same", ask({**up, "shows": {"type": "same", "caption": "x"}}, {**even, **case("2")})[0])
        # What an option changes on the map is checked against the map: a part that is there is
        # changed or removed, a part it adds has a label, and what a part leads to is a part.
        change = lambda *parts: {"parts": list(parts)}
        self.assertEqual(ask({**up, **change({"id": "a", "plan": "change", "note": "one rule"})}, {**even, **change({"id": "c", "label": "Rounding", "to": ["b"]}, {"id": "a", "plan": "change", "to": ["c"]})})[1], False)
        kept = json.loads(sorted((self.stage / "asks").glob("*.json"))[-1].read_text())["options"]
        self.assertEqual(kept[1]["parts"], [{"id": "c", "label": "Rounding", "to": ["b"], "plan": "new"}, {"id": "a", "plan": "change", "to": ["c"]}])
        self.assertEqual(self.view()["parts"], PARTS)  # the map itself is as it was
        # A part that is on the map and is only named changes.
        self.assertEqual(ask({**up, **change({"id": "a"})}, {**even, **case("2")}, question="Named only?")[1], False)
        self.assertEqual(json.loads(sorted((self.stage / "asks").glob("*.json"))[-1].read_text())["options"][0]["parts"], [{"id": "a", "plan": "change"}])
        for wrong, said in (
            ({"id": "a", "plan": "new"}, "which is on the map: it changes it or removes it"),
            ({"id": "c"}, "adds a part with no id or no label"),
            ({"id": "c", "label": "Rounding", "to": ["zz"]}, "c leads to zz, which is not a part"),
            ({"id": "c", "label": "A label that is far too long to be one"}, "at most 30"),
        ):
            told, refused = ask({**up, **change(wrong)}, {**even, **case("2")})
            self.assertTrue(refused and said in told, (wrong, told))

    def test_options_that_show_the_same_are_sent_back(self):
        self.call("show", title="t", parts=PARTS)
        ask = lambda *options: self.call("ask", question="Slug how?", options=list(options), recommend=options[0]["label"], wait=False)
        table = {"type": "table", "columns": ["", "slug"], "rows": [["Café menu", "cafe-menu"]]}
        keep = {"label": "Transliterate", "why": "readable"}
        drop = {"label": "Drop accents", "why": "shorter"}
        # The same thing under two options tells the person nothing, whatever the captions say.
        told, refused = ask({**keep, "shows": table}, {**drop, "shows": {**table, "caption": "drops them"}})
        self.assertTrue(refused)
        self.assertIn("Transliterate and Drop accents show the same", told)
        self.assertEqual(list((self.stage / "asks").glob("*.json")), [])
        # Shown on a case where they differ, it is asked.
        self.assertFalse(ask({**keep, "shows": table}, {**drop, "shows": {**table, "rows": [["Café menu", "caf-menu"]]}})[1])

    def test_timeline_and_trace_accept_only_drawable_facts(self):
        self.call("show", title="t", parts=PARTS)
        trace = {"type": "trace", "steps": [["Input", "v2", "ok"], ["Tab", "?", "unknown"]]}
        self.assertEqual(self.call("update", id="a", result=trace), ('Drawn. Stage: "s"', False))
        for edges in ([], [0], [1, 1], [1, 0], [0, True], [0, float("inf")], [0, float("nan")], list(range(34))):
            self.assertTrue(self.call("update", id="a", result={"type": "timeline", "tracks": {"A": edges}})[1])
        for steps in ([], ["one", "two"], [trace["steps"][0], ["Tab", "x", "maybe"]]):
            self.assertTrue(self.call("update", id="a", result={**trace, "steps": steps})[1])

    def test_common_fields_are_expanded_before_comparing_and_checking(self):
        self.call("show", title="t", parts=PARTS)
        common = {"type": "timeline", "tracks": {"A": [0, 3], "B": [0, 1, 2]}}
        def ask(other):
            return self.call("ask", question="Inspect?", recommend="A", wait=False, common=common,
                             options=[{"label": name, "why": "Timing", "shows": {"focus": track}}
                                      for name, track in (("A", "A"), ("B", other))])
        for options in ([{"label": "A", "why": "one"}]*2, [{"label": "A"}, {"label": "B", "why": "two"}]):
            self.assertTrue(self.call("ask", question="Which?", options=options, recommend="A", wait=False)[1])
        self.assertIn("same thing", ask("A")[0])
        self.assertIn("focus", ask("C")[0])
        self.assertFalse(ask("B")[1])
        options = aiviz_choices.listed(self.stage)[0]["options"]
        self.assertEqual(options[1]["shows"], {**common, "focus": "B"})

    def test_the_server_answers_the_protocol(self):
        first = aiviz_mcp.answer({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(first["protocolVersion"], "2025-06-18")
        self.assertIn("without being asked", first["instructions"])
        # What one looks at is shown as it looks: a page or a game as a preview, before any words.
        self.assertIn("as it looks", first["instructions"])
        self.assertIn("preview", first["instructions"])
        self.assertEqual([t["name"] for t in aiviz_mcp.answer({"id": 2, "method": "tools/list"})["tools"]], ["show", "update", "ask", "resolve"])
        self.assertIsNone(aiviz_mcp.answer({"id": 3, "method": "nothing/known"}))


class CanvasTest(Stage):
    def test_show_keeps_a_shape_and_refuses_an_unknown_one(self):
        self.assertEqual(self.call("show", title="t", parts=PARTS, shape="board")[0], 'Drawn. Stage: "s"')
        self.assertEqual(self.view()["shape"], "board")
        self.call("update", id="a", note="changed")
        self.assertEqual(self.view()["shape"], "board")
        text, refused = self.call("show", title="t", parts=PARTS, shape="grid")
        self.assertTrue(refused)
        self.assertIn("map, board or story", text)
        self.call("show", title="t", parts=PARTS)
        self.assertNotIn("shape", self.view())

    def test_a_chart_is_a_result_and_a_malformed_one_is_refused(self):
        self.call("show", title="t", parts=PARTS)
        chart = {"type": "chart", "unit": "ms", "mark": 2, "series": [{"label": "before", "values": [180, 182, 905, 930]}, {"label": "after", "values": [905, 540, 190, 181]}]}
        self.assertEqual(self.call("update", id="a", result=chart)[0], 'Drawn. Stage: "s"')
        self.assertEqual(self.journal("result")[-1]["result"], chart)
        for wrong, said in [
            ({"type": "chart"}, "series"),
            ({"type": "chart", "series": [{"label": "x", "values": [1]}]}, "at least 2"),
            ({"type": "chart", "series": [{"label": "x", "values": [1, "two"]}]}, "numbers"),
            ({"type": "chart", "series": [{"label": "x", "values": [1, 2]}] * 5}, "at most 4"),
            ({"type": "chart", "series": [{"label": "x" * 31, "values": [1, 2]}]}, "30 characters"),
        ]:
            text, refused = self.call("update", id="a", result=wrong)
            self.assertTrue(refused, wrong)
            self.assertIn(said, text)

    def test_a_preview_is_a_result_drawn_as_it_looks(self):
        self.call("show", title="t", parts=PARTS)
        board = {"type": "preview", "html": "<div class=board>1 2 F</div>", "height": 180, "caption": "a 4x4 board"}
        self.assertEqual(self.call("update", id="a", result=board)[0], 'Drawn. Stage: "s"')
        self.assertEqual(self.journal("result")[-1]["result"], board)
        # A page in a file is shown as it is when it is given: its HTML, and the file's name.
        page = self.live / "index.html"
        page.write_text("<!doctype html><title>Game</title><p>board</p>")
        self.assertEqual(self.call("update", id="a", result={"type": "preview", "file": str(page)})[0], 'Drawn. Stage: "s"')
        self.assertEqual(self.journal("result")[-1]["result"], {"type": "preview", "html": page.read_text(), "file": "index.html"})
        # An option shows one as well.
        options = [{"label": "Classic", "why": "w", "shows": board}, {"label": "Mono", "why": "w", "shows": {**board, "html": "<div>1 2</div>"}}]
        self.assertFalse(self.call("ask", question="Colours?", options=options, recommend="Classic", wait=False)[1])
        picture = self.live / "shot.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
        for wrong, said in [
            ({"type": "preview"}, '"html"'),
            ({"type": "preview", "html": "x" * (aiviz_mcp.PAGE + 1)}, f"at most {aiviz_mcp.PAGE}"),
            ({"type": "preview", "html": "<p>", "height": 5000}, "height"),
            ({"type": "preview", "html": "<p>", "height": "tall"}, "height"),
            ({"type": "preview", "file": str(self.live / "none.html")}, "no file"),
            ({"type": "preview", "file": str(picture)}, "is not an HTML file"),
        ]:
            text, refused = self.call("update", id="a", result=wrong)
            self.assertTrue(refused, wrong)
            self.assertIn(said, text)

    def test_an_option_can_show_what_each_part_it_changes_shows(self):
        self.call("show", title="t", parts=PARTS)
        options = [
            {"label": "Keep", "why": "nothing moves", "parts": [{"id": "a", "shows": {"type": "case", "in": "1", "out": "2", "was": "3"}}]},
            {"label": "Split", "why": "two files", "parts": [{"id": "c", "label": "Policy", "to": ["b"], "shows": {"type": "snippet", "after": "class Policy:"}}]},
        ]
        self.assertFalse(self.call("ask", question="Which?", options=options, recommend="Keep", wait=False)[1])
        (asked,) = [aiviz_stage.read(file) for file in (self.stage / "asks").glob("*.json")]
        shown = {part["id"]: part["shows"] for option in asked["options"] for part in option["parts"]}
        self.assertEqual(shown, {"a": {"type": "case", "in": "1", "out": "2", "was": "3"}, "c": {"type": "snippet", "after": "class Policy:"}})
        same = [{**options[0], "parts": [{"id": "a", "shows": {"type": "same", "caption": "x"}}]}, options[1]]
        text, refused = self.call("ask", question="Which again?", options=same, recommend="Keep", wait=False)
        self.assertTrue(refused)
        self.assertIn("not same", text)


class CanvasFaultsTest(Stage):
    def test_an_option_part_whose_shows_is_not_an_object_is_refused(self):
        self.call("show", title="t", parts=PARTS)
        options = [{"label": "Keep", "why": "x", "parts": [{"id": "a", "shows": "a sentence"}]}, {"label": "Split", "why": "y", "parts": [{"id": "b"}]}]
        text, refused = self.call("ask", question="Which?", options=options, recommend="Keep", wait=False)
        self.assertTrue(refused)
        self.assertIn("result", text)

    def test_a_chart_mark_and_values_must_make_sense(self):
        self.call("show", title="t", parts=PARTS)
        for wrong, said in [
            ({"type": "chart", "mark": 9, "series": [{"label": "x", "values": [1, 2, 3]}]}, "mark"),
            ({"type": "chart", "mark": "2", "series": [{"label": "x", "values": [1, 2, 3]}]}, "mark"),
            ({"type": "chart", "series": [{"label": "x", "values": [1, float("inf")]}]}, "finite"),
            ({"type": "chart", "series": [{"label": "x", "values": [1, float("nan")]}]}, "finite"),
        ]:
            text, refused = self.call("update", id="a", result=wrong)
            self.assertTrue(refused, wrong)
            self.assertIn(said, text)
        ok = {"type": "chart", "mark": 1, "series": [{"label": "delta", "values": [-200, 50, 10]}]}
        self.assertEqual(self.call("update", id="a", result=ok)[0], 'Drawn. Stage: "s"')


class AliveTest(Stage):
    def test_a_call_marks_its_stage_alive_at_once(self):
        os.environ["AIVIZ_NAME"] = "s"
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "show", "arguments": {"title": "t", "parts": PARTS}}}
        with mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_mcp, "STAGES", set()), mock.patch.object(aiviz_page, "shows", lambda *given: None):
            aiviz_mcp.answer(message)
            self.assertEqual(aiviz_mcp.STAGES, {"s"})
        self.assertTrue((self.stage / "alive").is_file())

    def test_the_heartbeat_keeps_its_stages_alive_until_it_stops(self):
        self.call("show", title="t", parts=PARTS)
        stop = threading.Event()
        beating = threading.Thread(target=aiviz_mcp.heartbeat, args=(self.live, {"s", "gone"}, 0.2, stop), daemon=True)
        beating.start()
        time.sleep(0.35)
        first = (self.stage / "alive").stat().st_mtime_ns
        time.sleep(0.5)
        self.assertGreater((self.stage / "alive").stat().st_mtime_ns, first)
        self.assertFalse((self.live / "gone").exists())  # a stage put away is not made again
        stop.set()
        beating.join(1)
        self.assertFalse(beating.is_alive())


class HookTest(Stage):
    def test_chat_quiets_only_its_own_decision_and_delivers_a_late_answer_once(self):
        os.environ["AIVIZ_NAME"] = "s"
        session = "session1-1000"
        self.assertEqual(aiviz_mcp.call("show", dict(title="Mix", parts=PARTS), self.live, "s"), ('Drawn. Stage: "s"', False))
        waiting = dict(question="Which tone?", recommend="Bright", wait=False, options=[
            {"label": "Bright", "why": "Clearer", "shows": {"type": "case", "in": "note", "out": "ring"}},
            {"label": "Warm", "why": "Softer", "shows": {"type": "case", "in": "note", "out": "glow"}},
        ])
        with mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_mcp, "STAGES", set()):
            result = aiviz_mcp.answer(dict(method="tools/call", params=dict(name="ask", arguments={**waiting, "session":session})))
            self.assertFalse(result["isError"])
        name = aiviz_choices.listed(self.stage)[0]["id"]
        def question():
            active = aiviz_choices.listed(self.stage)
            self.assertEqual(len(active), 1, "chat alone must never finalize an answer")
            return active[0]
        self.hook("prompt", session_id="session1-2000", prompt="Another session")
        self.hook("prompt", session_id=session, agent_id="helper", prompt="Child")
        self.assertFalse(question().get("status"))
        self.hook("prompt", session_id=session, prompt="Can you explain the difference?")
        self.assertEqual(question().get("status"), "chat")
        self.assertFalse(question().get("needsReply"))
        self.assertIsNone(question().get("answered"))
        self.assertTrue(aiviz_choices.submit(self.stage, dict(id=name, choice="Warm", request="late")))
        self.assertNotIn("Warm", self.hook("prompt", session_id="session1-2000", prompt="Continue"))
        self.assertIn("Warm", self.hook("prompt", session_id=session, prompt="Continue"))
        self.assertNotIn("Warm", self.hook("stop", session_id=session))

    def test_measures_use_the_command_target_and_never_store_command_text(self):
        self.draws("show", title="Mix", parts=PARTS)
        def run(cmd, value, **response):
            fields = dict(tool_name="exec_command", tool_use_id="a" + str(value), tool_input={"cmd": cmd})
            self.hook("before", **fields)
            self.hook("changed", tool_response={"output": f"latency: {value} ms", **response}, **fields)
        command = "bench tests/parse_test.py --secret=never-store"
        run(command, 22)
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        run(command, 18)
        self.assertNotIn("look at", self.said("stop"))
        run(command + " -v", 44)
        run(command, 1, exit_code=1)
        one, two, other = self.journal("metric")
        self.assertEqual(one["part"], "a")
        self.assertEqual(one["check"], two["check"])
        self.assertNotEqual(one["check"], other["check"])
        self.assertNotIn("never-store", json.dumps(self.journal()))
        self.assertEqual(len(self.journal("finish")), 4)

    def test_only_a_real_rerun_after_the_edit_satisfies_the_reminder(self):
        self.draws("show", title="Mix", parts=PARTS)
        def run(cmd, output):
            shell = dict(tool_name="Bash", tool_use_id="r", tool_input={"command": cmd})
            self.hook("before", **shell)
            self.hook("changed", **shell, tool_response=output)
        command = "pytest tests/parse_test.py"
        run(command, "FAILED (failures=1)")
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        run(command + " -k other", PASSED["tool_response"])
        self.assertEqual(aiviz_hook.bare(self.stage, "main"), [("", "a")])
        run(command, PASSED["tool_response"])
        self.assertFalse(aiviz_hook.bare(self.stage, "main"))
        self.assertNotIn("look at", self.said("stop"))

    def test_reading_an_old_log_does_not_verify_the_work(self):
        for command in ("cat bench.log", "/bin/grep tests out", "rg 'passed' data", "git diff", "echo test"):
            self.assertEqual(aiviz_hook.did("Bash", dict(command=command),
                "Ran 4 tests in 0.01s\n\nOK\naiviz metric latency 1 ms", "/"), [], command)

    def test_wait_settings_are_finite_and_a_zero_wait_returns_immediately(self):
        for value in (None, "-2", "nan", "inf", "invalid"):
            self.assertEqual(aiviz_mcp.wait_seconds(value), 25)
        self.assertEqual(aiviz_mcp.wait_seconds("0"), 0)
        self.assertEqual(aiviz_mcp.wait_seconds("1.5"), 1.5)

    def test_overlapping_checks_different_commands_and_stale_results(self):
        self.draws("show", title="Mix", parts=PARTS)
        shell = dict(tool_name="Bash", tool_use_id="r", tool_input={"command": "pytest tests/parse_test.py"})
        self.hook("before", **shell)
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.hook("changed", **shell, tool_response=PASSED["tool_response"])
        result = dict(type="same", caption="Identical")
        self.assertTrue(self.call("update", id="a", result=result)[1])
        self.hook("changed", **shell, tool_response="FAILED (failures=1)")
        self.hook("changed", **{**PASSED, "tool_input": {"command": "pytest tests/parse_test.py -k other"}})
        self.assertTrue(self.call("update", id="a", result=result)[1])
        summary = lambda: aiviz_now.summary(self.live, int(time.time() * 1000), {})["stages"][0]
        self.assertEqual(summary()["state"], "tests failing")
        self.hook("changed", **shell, tool_response=PASSED["tool_response"])
        self.assertFalse(self.call("update", id="a", result=result)[1])
        self.assertEqual(len(self.journal("picture")), 1)
        self.assertNotEqual(summary()["state"], "tests failing")
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.assertNotIn("tests", summary()["results"])

    def test_bulk_patch_keeps_every_file_but_only_one_short_reminder(self):
        self.draws("show", title="Mix", parts=PARTS)
        patch = "*** Begin Patch\n" + "".join(
            f"*** Add File: samples/track_{i}.txt\n+track {i}\n" for i in range(120)
        ) + "*** End Patch"
        told = self.said("changed", tool_name="apply_patch", tool_input={"patch": patch})
        self.assertEqual(len(self.journal("write")), 120)
        for text in (told, self.said("before"), self.said("stop")):
            self.assertEqual(text.count("on no part"), 1)
            self.assertIn("120 files", text)
            self.assertIn("track_119.txt", text)
            self.assertIn("+117 more", text)
            self.assertLess(len(text), 450)
        self.draws("update", id="clips", label="Samples", files=["samples"])
        self.assertEqual(len(self.journal("placed")), 120)

    def test_the_hooks_ask_for_a_map_first_and_for_the_files_on_no_part(self):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        # With no page yet, no address is given: its key is made by the server that takes the port.
        with mock.patch.object(aiviz_page, "PORT", port), mock.patch.object(aiviz_page, "PATIENCE", 0.3):
            started = json.loads(self.hook("started"))
            self.assertIn("without being asked", started["hookSpecificOutput"]["additionalContext"])
            self.assertIn("before you propose such a change", started["hookSpecificOutput"]["additionalContext"])
            self.assertIn("not up yet", started["systemMessage"])
            self.assertNotIn("key=", started["systemMessage"])
            # With the session's server up, the person gets the page's address with its key.
            server = aiviz_page.serve(self.live, port)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            started = json.loads(self.hook("started"))
        self.assertIn(f"http://127.0.0.1:{port}/#key={aiviz_stage.key(self.live)}&stage=s", started["systemMessage"])
        # The folder that holds code is the person's only.
        self.assertEqual(self.live.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.live / ".key").stat().st_mode & 0o777, 0o600)

        # The first write is held once, with no map; never twice. The end of the turn asks too.
        self.assertIn("there is no map yet", self.said("before"))
        self.assertEqual(self.hook("before"), "")
        self.assertEqual(self.hook("stop"), "")
        self.assertEqual(self.hook("changed", **edit("/w/s/lib/parse.py")), "")
        self.assertIn("you have drawn nothing", self.said("stop"))
        self.assertEqual(self.hook("agent"), "")

        # Mapped: the file written before is placed, and a write is not held.
        self.draws("show", title="t", parts=PARTS)
        self.assertEqual([(line["part"], line["path"]) for line in self.journal("placed")], [("a", "/w/s/lib/parse.py")])
        self.assertIn("a (Parser: lib/parse.py, tests/parse_test.py); b (Formatter: lib/fmt)", self.said("agent"))
        self.assertEqual(self.hook("before"), "")

        # A file on no part is told at once; three of them hold the next write, once.
        self.assertIn("A file you changed is on no part of the map: /w/s/lib/units.py", self.said("changed", **edit("/w/s/lib/units.py")))
        self.assertEqual(self.hook("changed", **edit("/w/s/lib/units.py")), "")
        self.assertEqual([self.hook("changed", **edit(f"/w/s/lib/{name}.py")) for name in ("x", "y")], ["", ""])
        self.assertIn("3 files you changed are on no part", self.said("before"))
        self.assertEqual(self.hook("before"), "")
        self.assertIn("3 files you changed are on no part", self.said("stop"))
        # A refused drawing changes nothing; a part added takes its files, and the rest still count.
        self.assertTrue(self.draws("update", id="zz")[1])
        self.draws("update", id="c", label="Units", files=["lib/units.py", "lib/x.py"])
        self.assertEqual([line["part"] for line in self.journal("placed")], ["a", "c", "c"])
        self.assertEqual(self.hook("before"), "")
        self.assertIn("A file you changed is on no part of the map: /w/s/lib/y.py", self.said("stop", stop_hook_active=False))

    def test_a_file_outside_the_folders_of_the_session_is_not_its_work(self):
        # The agent's own notes, kept outside the folder the session started in and the one it works in.
        self.draws("show", title="t", parts=[*PARTS, {"id": "n", "label": "Notes", "files": ["/home/p/notes/kept.md"]}])
        note = lambda name: {"tool_name": "Write", "tool_input": {"file_path": f"/home/p/.claude/memory/{name}.md", "content": "x\n"}, "tool_response": {"type": "create"}}
        self.assertEqual([self.hook("changed", **note(name)) for name in ("a", "b", "c")], ["", "", ""])
        self.assertEqual(self.hook("before"), "")
        self.assertEqual(self.hook("stop"), "")
        self.assertEqual(self.journal("write"), [])
        # A file elsewhere that a part names is that part's.
        self.hook("changed", tool_name="Write", tool_input={"file_path": "/home/p/notes/kept.md", "content": "x\n"}, tool_response={"type": "create"})
        self.assertEqual([(line["part"], line["path"]) for line in self.journal("write")], [("n", "/home/p/notes/kept.md")])

    def test_a_drawing_call_is_left_as_it_is_where_the_app_gives_the_server_its_session(self):
        session, name = "6b895f96-ef2c-433c-8927-0bfb190d8f3b", "mcp__plugin_aiviz_aiviz__show"
        shown = {"title": "Mine", "parts": PARTS}
        self.addCleanup(aiviz_mcp.SHOWN.clear)
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/w/s", "CLAUDE_CODE_SESSION_ID": session}):
            # Changed by a hook, the call would be refused in auto mode: the hook says nothing.
            self.assertEqual(self.hook("before", session_id=session, tool_name=name, tool_input=shown), "")
            with mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_page, "shows"):
                answered = aiviz_mcp.answer({"method": "tools/call", "params": {"name": "show", "arguments": dict(shown)}})
            self.hook("changed", session_id=session, tool_name=name, tool_input=shown, tool_response=answered["content"])
            # The map is the session's own, and the hooks work on it: no note that the server was not told.
            own = self.live / "s~6b895f96"
            self.assertTrue((own / "view.json").exists(), "the map is not on the session's own stage")
            self.assertEqual(json.loads((own / "view.json").read_text())["title"], "Mine")
            self.assertFalse((self.live / "s" / "view.json").exists())
            self.assertFalse((own / "unsent").exists())
            self.assertEqual(self.hook("before", session_id=session, tool_name="Read", tool_input={"file_path": "/w/s/lib/parse.py"}), "")
            self.assertEqual([line["part"] for line in aiviz_stage.journal(own) if line["kind"] == "focus"], ["a"])
            # Only the hook knows which subagent asks: that call still names it.
            asked = self.hook("before", session_id=session, agent_id="sub1", tool_name="mcp__plugin_aiviz_aiviz__ask", tool_input={"question": "Which?"})
            self.assertIn("updatedInput", asked)
            self.assertEqual(json.loads(asked)["hookSpecificOutput"]["updatedInput"]["agent"], "sub1")
        # An app that does not give its server the session still has the hook add it.
        said = self.hook("before", session_id=session, tool_name=name, tool_input=shown)
        self.assertIn("updatedInput", said)
        self.assertEqual(json.loads(said)["hookSpecificOutput"]["updatedInput"], {**shown, "session": session})

    def test_hooks_follow_the_reported_stage_even_with_a_stale_folder_and_session_map(self):
        session, server = "aaaaaaaa-resumed", "bbbbbbbb-original"
        own = self.live / "s~aaaaaaaa"
        actual = self.live / "s~bbbbbbbb"
        shown = {"title": "Current", "parts": PARTS}
        for stage in (self.stage, own):
            aiviz_stage.write(stage / "view.json", {"title": "Old", "parts": [{"id": "old", "label": "Old"}]})
        (own / "unsent").touch()
        edit = dict(session_id=session, tool_name="apply_patch",
                    tool_input={"patch": "*** Begin Patch\n*** Delete File: /w/s/lib/parse.py\n*** End Patch"},
                    tool_response="Success")
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/w/s", "CLAUDE_CODE_SESSION_ID": server}), \
                mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_page, "shows"), \
                mock.patch.object(aiviz_mcp, "STAGES", set()), mock.patch.object(aiviz_mcp, "SHOWN", threading.Event()):
            def draw(tool, args, target, wrap):
                reply = aiviz_mcp.answer({"method": "tools/call", "params": {
                    "name": tool, "arguments": {**args, "session": target}}})
                self.assertFalse(reply["isError"])
                self.hook("changed", session_id=session, tool_name="mcp__plugin_aiviz_aiviz__" + tool,
                          tool_input=args, tool_response=wrap(reply))
                return reply["content"][0]["text"]

            reply = draw("show", shown, server, lambda r: r["content"])
            self.hook("changed", **edit)
            writes = lambda stage: [e["part"] for e in aiviz_stage.journal(stage) if e["kind"] == "write"]
            self.assertEqual(writes(actual), ["a"])
            self.assertIn(actual.name, reply)
            self.assertEqual(writes(self.stage) + writes(own), [])
            self.assertIn("Parser", self.said("agent", session_id=session, agent_id="sub"))
            # An update reroutes even when it has a different reply envelope.
            draw("update", {"id": "old", "label": "Back"}, "aaaaaaaa-another-server", lambda r: {"result": r})
            self.hook("changed", **edit)
            self.assertEqual(writes(own), [None])
            draw("show", shown, server, lambda r: json.dumps(r["content"]))
            self.hook("changed", **edit)
            self.assertEqual(writes(actual), ["a", "a"])
            self.assertFalse((own / "unsent").exists())

    def test_a_fresh_server_resumes_the_hook_confirmed_map(self):
        session = "aaaaaaaa-resumed"
        actual, own = self.live / "s~bbbbbbbb", self.live / "s~aaaaaaaa"
        for stage in (actual, own, self.stage):
            aiviz_stage.write(stage / "view.json", {"title": stage.name, "parts": PARTS})
        aiviz_stage.remember_root(self.live, session, "/w/s")
        self.hook("changed", session_id=session, tool_name="mcp__aiviz__show",
                  tool_response='Drawn. Stage: "s~bbbbbbbb"')
        env = dict(os.environ, AIVIZ_LIVE=str(self.live), AIVIZ_OPEN="0", AIVIZ_PORT="0")

        def start(message, **extra):
            # Exercise the real stdio loop in a new process without starting an unrelated HTTP listener.
            script = "import aiviz_mcp as m; m.aiviz_page.keep = lambda live: None; raise SystemExit(m.main())"
            run = subprocess.run([sys.executable, "-B", "-c", script], env={**env, **extra},
                                 input=json.dumps(dict(message, id=1)) + "\n",
                                 cwd=pathlib.Path(aiviz_mcp.__file__).parent,
                                 capture_output=True, text=True, timeout=5, check=True)
            return json.loads(run.stdout)["result"]

        claude = dict(CLAUDE_CODE_SESSION_ID=session, CLAUDE_PROJECT_DIR="/other/project")
        start({"method":"initialize"}, **claude)
        self.assertTrue((actual / "alive").exists())
        self.assertFalse((own / "alive").exists())
        for note, meta, host in (("Claude", {}, claude),
                                 ("Codex", {"sessionId":session, "threadId":"child"}, {})):
            reply = start({"method":"tools/call", "params":{"name":"update", "_meta":meta,
                           "arguments":{"id":"a", "note":note}}}, **host)
            self.assertEqual(reply["content"][0]["text"], 'Drawn. Stage: "s~bbbbbbbb"')
            self.assertEqual(aiviz_stage.read(actual / "view.json")["parts"][0]["note"], note)
        # A waiting choice keeps its owner across another reconnect.
        question = {"question": "Which?", "wait": False, "recommend": "Keep",
                    "options": [{"label": label, "why": label, "parts": [{"id": part}]}
                                for label, part in (("Keep", "a"), ("Split", "b"))]}
        reply = start({"method":"tools/call", "params":{"name":"ask", "arguments":question}}, **claude)
        self.assertFalse(reply["isError"], reply)
        asked, = aiviz_choices.listed(actual)
        self.hook("prompt", session_id=session, prompt="Keep it.")
        reply = start({"method":"tools/call", "params":{"name":"resolve",
                       "arguments":{"session":session, "id":asked["id"], "state":"handled"}}})
        self.assertFalse(reply["isError"], reply)
        self.assertFalse(aiviz_choices.listed(actual))
        self.assertFalse(aiviz_stage.journal(own))
        self.assertFalse(self.journal())

    def test_reconnect_checks_the_full_session_and_current_destination(self):
        session = "aaaaaaaa-first"
        self.call("show", title="Confirmed", parts=PARTS)
        own = self.live / "s~aaaaaaaa"
        aiviz_stage.write(own / "view.json", {"title":"Other", "parts":PARTS})
        self.hook("changed", session_id=session, tool_name="mcp__aiviz__show", tool_response='Drawn. Stage: "s"')
        self.enterContext(mock.patch.object(aiviz_mcp, "LIVE", self.live))
        self.enterContext(mock.patch.object(aiviz_mcp, "STAGES", set()))
        self.enterContext(mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/w/s"}))

        def update(identity=session):
            reply = aiviz_mcp.answer({"method":"tools/call", "params":{"name":"update",
                                      "arguments":{"session":identity, "id":"a", "note":"New"}}})
            return reply["content"][0]["text"]

        self.assertEqual(update(), 'Drawn. Stage: "s"')
        self.assertEqual(update("aaaaaaaa-second"), 'Drawn. Stage: "s~aaaaaaaa"')
        with mock.patch.dict(os.environ, {"AIVIZ_NAME":own.name}):
            self.assertEqual(update(), 'Drawn. Stage: "s~aaaaaaaa"')
        self.stage.rename(self.live / ".archived")
        self.assertEqual(update(), 'Drawn. Stage: "s~aaaaaaaa"')
        self.assertFalse(self.stage.exists())
        route = self.live / ".sessions" / (aiviz_stage.file_id(session) + ".stage")
        (self.live / "alias").symlink_to(self.live / ".archived", target_is_directory=True)
        for bad in ("alias", ".archived", "bad/../s", "missing", ["s"]):
            aiviz_stage.write(route, bad)
            self.assertEqual(update(), 'Drawn. Stage: "s~aaaaaaaa"')


    def test_legacy_reply_cannot_select_a_stale_folder_map(self):
        self.call("show", title="Old", parts=PARTS)
        session = "12345678-resumed"
        own = self.live / "s~12345678"
        own.mkdir()
        (own / "unsent").touch()
        self.hook("changed", session_id=session, tool_name="mcp__aiviz__show",
                  tool_input={}, tool_response="Drawn.")
        self.assertIn("there is no map yet", self.said("before", session_id=session, **edit("/w/s/lib/parse.py")))
        self.assertFalse((self.stage / "agents").exists())

    def test_bad_draw_replies_do_not_redirect_hooks(self):
        session = "aaaaaaaa-isolated"
        own = self.live / "s~aaaaaaaa"
        aiviz_stage.write(own / "view.json", {"title":"Current", "parts":PARTS})
        other = self.live / "s~bbbbbbbb"
        aiviz_stage.write(other / "view.json", {"title":"Other", "parts":[{"id":"other","label":"Wrong"}]})
        link = self.live / "alias"
        link.symlink_to(other, target_is_directory=True)
        valid = 'Drawn. Stage: "s~bbbbbbbb"'
        for tool, response in [
            ("show", {"isError":True, "content":[{"type":"text", "text":valid}]}),
            ("show", 'Drawn. Stage: "../outside"'), ("show", 'Drawn. Stage: "alias"'),
            ("show", "Drawn. Stage: " + json.dumps("x" * 1024)),
            ("show", 'Drawn. Stage: "missing"'), ("show", 'Drawn. Stage: "s/../s~bbbbbbbb"'),
            ("show", "Not drawn: " + valid), ("ask", valid), ("resolve", valid),
        ]:
            self.hook("changed", session_id=session, tool_name="mcp__aiviz__" + tool,
                      tool_input={}, tool_response=response)
            self.assertIn("Parser", self.said("agent", session_id=session, agent_id="child"))
        self.assertFalse((other / "agents").exists())


    def test_each_session_has_its_own_picture(self):
        one, two, three = "6b895f96-ef2c-433c-8927-0bfb190d8f3b", "0a1b2c3d-0000-4000-8000-000000000000", "ffffffff-0000-4000-8000-000000000000"
        show = lambda title: {"title": title, "parts": PARTS}
        write = {"tool_name": "Write", "tool_input": {"file_path": "/w/s/lib/parse.py"}}
        self.addCleanup(aiviz_mcp.SHOWN.clear)

        def draws(session, title, sent=True):
            """A show as the app makes it: the hook hands the session to the server, the server draws, the hook sees it."""
            name = "mcp__plugin_aiviz_aiviz__show"
            given = json.loads(self.hook("drawing", session_id=session, tool_name=name, tool_input=show(title)))["hookSpecificOutput"]["updatedInput"] if sent else show(title)
            with mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_page, "shows"):
                answered = aiviz_mcp.answer({"method": "tools/call", "params": {"name": "show", "arguments": dict(given)}})
            self.hook("changed", session_id=session, tool_name=name, tool_input=given, tool_response=answered["content"])
            return given

        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/w/s"}):
            # Two sessions started in one folder: what one draws is its own.
            self.assertEqual(draws(one, "first"), {**show("first"), "session": one})
            self.assertIn("there is no map yet", self.said("before", session_id=two, **write))
            self.assertEqual(self.hook("before", session_id=one, **write), "")
            # An agent the first session started works under the first session's map.
            self.assertEqual(self.hook("before", session_id=one, agent_id="x1", **write), "")
            draws(two, "second")
            titles = lambda: {stage["name"]: stage["title"] for stage in aiviz_page.stages(self.live)}
            self.assertEqual(titles(), {"s~6b895f96": "first", "s~0a1b2c3d": "second"})
            # A session that changed files and drew nothing has no picture to list.
            self.hook("changed", session_id=three, tool_name="Write", tool_input={"file_path": "/w/s/lib/parse.py", "content": "x = 1\n"}, tool_response={"type": "create"})
            self.assertEqual(len(titles()), 2)
            # Where the app does not hand the session to the server, the server draws for the
            # folder, and the session's hooks follow it there.
            draws(three, "third", sent=False)
            self.assertEqual(titles(), {"s~6b895f96": "first", "s~0a1b2c3d": "second", "s": "third"})
            self.assertEqual(self.hook("before", session_id=three, tool_name="Write", tool_input={"file_path": "/w/s/lib/fmt/a.py"}), "")
            draws(three, "resumed", sent=True)
            self.hook("changed", session_id=three, **edit("/w/s/lib/parse.py"))
            # The newly supplied session ID still follows the folder map explicitly confirmed above.
            self.assertEqual(titles()["s"], "resumed")
            self.assertEqual(self.journal("write")[-1]["part"], "a")
            self.assertFalse((self.live / "s~ffffffff" / "view.json").exists())
            # The address a session is given at its start is its own picture's.
            with mock.patch.object(aiviz_page, "settled", return_value="ours"):
                self.assertIn("&stage=s~6b895f96", json.loads(self.hook("started", session_id=one))["systemMessage"])

    def test_what_a_session_left_without_drawing_is_removed_after_a_day(self):
        long_ago = time.time() - 2 * 24 * 3600
        for name, file, aged in (("s~aaaaaaaa", "agents/main.json", True), ("s~bbbbbbbb", "agents/main.json", False), ("s~cccccccc", "view.json", True), ("old", "agents/main.json", True)):
            aiviz_stage.write(self.live / name / file, {"title": "t", "parts": PARTS})
            for path in [self.live / name, *(self.live / name).rglob("*")] if aged else []:
                os.utime(path, (long_ago, long_ago))
        with mock.patch.object(aiviz_page, "settled", return_value="free"):
            self.hook("started", session_id="dddddddd-0000-4000-8000-000000000000")
        # Gone: the session that drew nothing and is a day old. Kept: one still at work, one with a map, and a folder's own stage.
        self.assertEqual(sorted(path.name for path in self.live.iterdir() if path.is_dir() and not path.name.startswith(".")), ["old", "s~bbbbbbbb", "s~cccccccc"])

    def test_a_session_keeps_its_map_when_it_works_in_another_folder(self):
        # The session started in /w/s and drew its map there; then it, and an agent it started,
        # work in a repository below it and in a worktree elsewhere.
        self.call("show", title="t", parts=[*PARTS, {"id": "c", "label": "Child", "files": ["child/lib"]}, {"id": "d", "label": "Tree", "files": ["src/tree.py"]}])
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/w/s"}):
            for cwd, agent in (("/w/s/child", {}), ("/elsewhere/tree", {"agent_id": "x1"})):
                self.assertEqual(self.hook("before", cwd=cwd, tool_name="Write", tool_input={"file_path": f"{cwd}/a.py"}, **agent), "", cwd)
            # A file is on the part that names it from the folder the session started in, or from the one it works in.
            self.hook("changed", cwd="/w/s/child", tool_name="Write", tool_input={"file_path": "/w/s/child/lib/x.py", "content": "x = 1\n"}, tool_response={"type": "create"})
            self.hook("changed", cwd="/elsewhere/tree", agent_id="x1", tool_name="Write", tool_input={"file_path": "/elsewhere/tree/src/tree.py", "content": "x = 1\n"}, tool_response={"type": "create"})
        self.assertEqual([(line["part"], line["who"]) for line in self.journal("write")], [("c", "main"), ("d", "x1")])
        self.assertEqual([path.name for path in self.live.iterdir() if path.is_dir()], ["s"])

    def test_changes_land_on_the_map_by_file_and_test_results_where_the_agent_is(self):
        self.draws("show", title="t", parts=PARTS)
        self.draws("show", agent="x1", title="Inside", parts=[{"id": "t", "label": "Tokens", "files": ["lib/parse.py"]}], inside="a")
        # An agent's file is on the map it drew inside a part, or on the session's.
        self.hook("changed", agent_id="x1", agent_type="helper", **edit("/w/s/lib/parse.py", new="def old():\n    return 1\n\ndef fresh():\n    pass\n"))
        self.hook("changed", agent_id="x1", **PASSED)
        self.hook("changed", agent_id="x1", **edit("/w/s/lib/fmt/units.py"))
        self.hook("changed", tool_name="Write", tool_input={"file_path": "/w/s/tests/parse_test.py", "content": "def test_it():\n    pass\n"}, tool_response={"type": "create"})
        # Codex writes with a patch, with paths from the folder it works in, and prints a command's output as one text.
        self.hook("changed", tool_name="apply_patch", tool_input={"command": "*** Begin Patch\n*** Add File: lib/fmt/u.py\n+def more():\n+    pass\n*** End Patch"}, tool_response="Done")
        self.hook("changed", tool_name="Bash", tool_input={}, tool_response="Ran 2 tests in 0.01s\n\nOK\n")
        wrote, other, made, patch = self.journal("write")
        self.assertEqual((wrote["inside"], wrote["part"], wrote["who"], wrote["as"], wrote["added"]), ("a", "t", "x1", "helper", 3))
        self.assertEqual(wrote["touched"], ["fresh", "old"])
        self.assertEqual((other["inside"], other["part"]), ("", "b"))
        self.assertEqual((made["inside"], made["part"], made["new"], made["who"]), ("", "a", True, "main"))
        self.assertEqual((patch["path"], patch["part"]), ("/w/s/lib/fmt/u.py", "b"))
        first, second = self.journal("proof")
        self.assertEqual((first["inside"], first["part"], first["what"], first["ok"]), ("a", "t", "tests", True))
        # A part finer than a file names its functions: a change that touches one lands on it too,
        # and it is the file's part that is asked to show that it works.
        self.draws("update", id="old", label="old()", names=["old"], plan="change")
        self.draws("update", id="fresh", label="fresh()", names=["fresh"], files=["lib/parse.py"], plan="new")
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.hook("changed", **edit("/w/s/lib/parse.py", old="x = 1\n", new="x = 2\n"))
        named, plain = self.journal("write")[-2:]
        self.assertEqual((named["part"], named["also"], plain["part"], plain["also"]), ("a", ["old"], "a", []))
        self.assertIn("look at: b, a.", self.said("stop"))
        self.assertEqual((second["part"], second["line"][:11]), ("b", "Ran 2 tests"))

    def test_what_a_command_writes_lands_on_the_map_once(self):
        work = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())) / "s"
        (work / "lib").mkdir(parents=True)
        parse = work / "lib" / "parse.py"
        parse.write_text("def old():\n    pass\n")
        at = {"cwd": str(work)}
        command = {"tool_name": "Bash", "tool_input": {"command": "make"}, "tool_response": {}}

        def drawn(tool, **given):
            text, _ = self.call(tool, **given)
            self.hook("changed", **at, tool_name=f"mcp__aiviz__{tool}", tool_input=given, tool_response=[{"type": "text", "text": text}])

        drawn("show", title="t", parts=PARTS)
        # A command edits a file of one part and makes a folder of another. What was there when
        # the map was drawn is what it is compared with: the file edited is not a new one.
        parse.write_text("def old():\n    return 1\n")
        (work / "lib" / "fmt").mkdir()
        (work / "lib" / "fmt" / "units.py").write_text("def units():\n    pass\n")
        self.hook("changed", **at, agent_id="x1", agent_type="helper", **command)
        self.assertEqual(len(self.journal("write")), 2)
        made, edited = sorted(self.journal("write"), key=lambda event: event["path"])
        self.assertEqual((edited["path"], edited["part"], edited["new"], edited["added"], edited["removed"]), (str(parse), "a", False, 1, 1))
        self.assertEqual((edited["by"], edited["who"], edited["as"], edited["after"]), ("command", "x1", "helper", "    return 1"))
        self.assertEqual((made["part"], made["new"], made["added"], made["touched"]), ("b", True, 2, ["units"]))
        # The agent whose command it was is held to showing the parts it changed, as for a write.
        self.assertIn("look at: a, b.", self.said("stop", **at, agent_id="x1"))
        # A file a file tool wrote is recorded by its tool, not again by the next command.
        parse.write_text("def old():\n    return 2\n")
        self.hook("changed", **at, **edit(str(parse), old="    return 1\n", new="    return 2\n"))
        self.hook("changed", **at, **command)
        self.assertEqual([event.get("by") for event in self.journal("write")], ["command", "command", None])
        # Nor by a command that ends while the tool has the file: between its write and its record.
        writes = {"tool_name": "Write", "tool_input": {"file_path": str(parse), "content": "def old():\n    return 3\n"}, "tool_response": {"type": "update", "originalFile": "def old():\n    return 2\n"}}
        self.hook("before", **at, agent_id="x1", **writes)
        parse.write_text("def old():\n    return 3\n")
        self.hook("changed", **at, **command)
        self.hook("changed", **at, agent_id="x1", **writes)
        self.hook("changed", **at, **command)
        self.assertEqual([event.get("by") for event in self.journal("write")], ["command", "command", None, None])
        # A part drawn later is followed from then on, and a file a command removes is told.
        drawn("update", id="c", label="Notes", files=["notes"])
        (work / "notes").mkdir()
        (work / "notes" / "todo.md").write_text("# Todo\n")
        parse.unlink()
        self.hook("changed", **at, **command)
        self.assertEqual(len(self.journal("write")), 6)
        gone, note = sorted(self.journal("write")[4:], key=lambda event: event["path"])
        self.assertEqual((gone["part"], gone["gone"], gone["removed"]), ("a", True, 2))
        self.assertEqual((note["part"], note["new"], note["touched"]), ("c", True, ["Todo"]))

    def test_no_hook_reads_as_a_guard_on_reading_files(self):
        """The Claude desktop app does not let Claude look at the preview of a local file while a
        plugin has a hook it takes for a guard on the Read tool. It takes a tool list for one
        unless the list is plain names without Read, or a single mcp__ pattern, or is left out.
        Each list of the plugin's hooks is one of those, and together they still reach every tool
        the hooks are for."""
        hooks = json.loads((pathlib.Path(aiviz_hook.__file__).parent.parent / "hooks" / "hooks.json").read_text())["hooks"]
        lists = {event: [group.get("matcher", "") for group in hooks[event]] for event in ("PreToolUse", "PostToolUse")}

        def plain(matcher):  # names only: the app reads it as a list, and Read is not on it
            return re.fullmatch(r"[a-zA-Z0-9_|, -]+", matcher) and "Read" not in [name.strip() for name in re.split(r"[|,]", matcher)]

        for event, matchers in lists.items():
            for matcher in matchers:
                self.assertTrue(matcher == "" or plain(matcher) or re.fullmatch(r"\^?mcp__[^|,]*", matcher), f"{event}: {matcher}")

        def reached(event, tool):  # as Claude Code and Codex match: no list is every tool, else a pattern
            return sum(matcher == "" or bool(re.fullmatch(matcher, tool)) for matcher in lists[event])

        for tool in ("Edit", "Write", "apply_patch", "Bash", "mcp__plugin_aiviz_aiviz__update", "mcp__aiviz__show"):
            self.assertEqual((reached("PreToolUse", tool), reached("PostToolUse", tool)), (1, 1), tool)
        # Before a call, also the tools that only look: the page lights what is read and searched.
        self.assertEqual((reached("PreToolUse", "Read"), reached("PostToolUse", "Read")), (1, 0))

    def test_a_test_result_does_not_land_on_a_part_taken_off_the_map(self):
        self.draws("show", title="t", parts=PARTS)
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        # A new map without the part the agent was at: a result is on no part, not on one the page no longer has.
        self.draws("show", title="Other", parts=[{"id": "c", "label": "Hooks", "files": ["hooks"]}])
        self.hook("changed", **PASSED)
        # A part taken off with update is left too; one that stays keeps where the agent is.
        self.draws("show", title="t", parts=PARTS)
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.draws("update", id="b", label="Format")
        self.hook("changed", **PASSED)
        self.draws("update", id="b", gone=True)
        self.hook("changed", **PASSED)
        self.assertEqual([proof["part"] for proof in self.journal("proof")], [None, "b", None])

    def test_a_write_does_not_land_on_a_map_inside_a_part_taken_off(self):
        self.draws("show", title="t", parts=PARTS)
        self.draws("show", title="In", inside="a", parts=[{"id": "x", "label": "X", "files": ["lib/x.py"]}])
        self.hook("changed", **edit("/w/s/lib/x.py"))
        self.assertEqual(self.journal("write")[-1]["part"], "x")
        # The part the inner map is drawn in is taken off: its map stays on disk, the page no longer shows it.
        self.draws("update", id="a", gone=True)
        self.hook("changed", **edit("/w/s/lib/x.py"))
        self.assertEqual(self.journal("write")[-1]["part"], None)
        self.assertIn("on no part of the map: /w/s/lib/x.py", self.said("stop"))

    def test_a_part_that_changed_is_asked_to_show_that_it_works(self):
        self.draws("show", title="t", parts=PARTS)
        self.assertEqual(self.hook("stop"), "")
        self.assertEqual(self.hook("changed", **edit("/w/s/lib/parse.py")), "")
        # Moving on from a part that shows nothing is told once; the end of the turn lists what is left.
        self.assertIn("You moved on from a", self.said("changed", **edit("/w/s/lib/fmt/units.py")))
        self.hook("changed", **edit("/w/s/lib/parse.py"))
        self.assertEqual(self.hook("changed", **edit("/w/s/lib/fmt/units.py")), "")
        self.assertIn("show nothing the person can look at: a, b.", self.said("stop"))
        # Asked once: the turn that follows is let to end. Another agent is asked only for its own.
        self.assertEqual(self.hook("stop", stop_hook_active=True), "")
        self.assertEqual(self.hook("stop", agent_id="x1"), "")
        self.draws("update", id="a", result={"type": "case", "in": "1h", "out": "3600"})
        self.assertIn("look at: b.", self.said("stop"))
        self.hook("changed", **PASSED)
        result = {"type": "same", "caption": "formats as before"}
        self.assertTrue(self.call("update", id="b", result=result)[1])  # a's test cannot verify b
        self.hook("changed", **{**PASSED, "tool_input": {"command": "pytest lib/fmt/units.py"}})
        self.assertFalse(self.draws("update", id="b", result=result)[1])
        self.assertEqual(self.hook("stop"), "")


class PageTest(Stage):
    def setUp(self):
        super().setUp()
        self.server = aiviz_page.serve(self.live, 0)
        self.at = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, method="GET", body=None, **headers):
        headers = {"X-Aiviz-Key": aiviz_stage.key(self.live), **headers}
        request = urllib.request.Request(self.at + path, method=method, data=body and json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(request) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as fault:
            return fault.code, b""

    def test_reconnection_reads_boundaries_once_with_a_large_line_and_partial_tail(self):
        self.call("show", title="Map", parts=PARTS)
        for size in (1, 99, 580, 333, 111):
            aiviz_stage.record(self.stage, dict(kind="focus", what="x" * size))
        expected = self.journal()
        with (self.stage / "journal.jsonl").open("ab") as f:
            f.write(b'{"kind":"idle"')
        actual, pos, generation = [], 0, ""
        with mock.patch.object(aiviz_page, "BATCH", 256):
            for _ in range(10):
                status, data = self.get(f"/api/s/journal?batch=1&from={pos}&generation={generation}")
                self.assertEqual(status, 200)
                result = json.loads(data)
                actual.extend(result["events"])
                pos, generation = result["next"], result["generation"]
                if not result.get("more"):
                    break
            self.assertFalse(result.get("more"))
            self.assertEqual(actual, expected)
            with (self.stage / "journal.jsonl").open("ab") as f:
                f.write(b'}\n')
            self.assertEqual(aiviz_page.since(self.stage, pos, prior=generation, batch=True)["events"], [{"kind":"idle"}])
            self.assertEqual(aiviz_page.since(self.stage, pos, prior="another", batch=True)["next"], 0)

    def test_usage_requires_the_page_key_and_does_not_move_the_cursor(self):
        self.call("show", title="Mix", parts=PARTS)
        before = self.journal()
        self.assertEqual(self.get("/api/s/usage", **{"X-Aiviz-Key": ""})[0], 403)
        code, body = self.get("/api/s/usage")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["totals"]["show"]["count"], 1)
        self.assertNotIn(b"Mix", body)
        self.assertEqual(self.journal(), before)

    def test_the_page_reads_a_stage_and_answers_a_choice(self):
        self.assertIn(b"<title>aiviz</title>", self.get("/")[1])
        self.assertEqual(json.loads(self.get("/api/stages")[1]), [])
        self.call("show", title="Fix the parser", parts=PARTS)
        (self.stage / "kept").mkdir()
        (self.stage / "kept" / "1.png").write_bytes(PNG)
        listed = json.loads(self.get("/api/stages")[1])
        self.assertEqual([(stage["name"], stage["title"]) for stage in listed], [("s", "Fix the parser")])
        # The journal is read on from where the page is, in whole lines.
        with open(self.stage / "journal.jsonl", "a") as journal:
            journal.write('{"kind": "half')
        first = json.loads(self.get("/api/s/journal?from=0")[1])
        self.assertEqual([event["kind"] for event in first["events"]], ["picture"])
        later = json.loads(self.get(f"/api/s/journal?from={first['next']}")[1])
        self.assertEqual((later["next"], later["events"], later["id"]), (first["next"], [], first["id"]))
        self.assertLess(abs(later["now"] - time.time() * 1000), 5000)
        self.assertEqual(self.get("/kept/s/1.png"), (200, PNG))
        # Without the key nothing is read: only the page itself, which holds nothing. The key is never part of an address.
        nobody = {"X-Aiviz-Key": "guess"}
        for kept in ("/api/stages", "/api/s/journal?from=0", "/api/s/asks", "/kept/s/1.png", f"/kept/s/1.png?key={aiviz_stage.key(self.live)}"):
            self.assertEqual(self.get(kept, **nobody)[0], 403, kept)
        self.assertEqual(self.get("/", **nobody)[0], 200)
        for missing in ("/api/zz/journal", "/api/../journal", "/kept/s/..%2Fview.json", "/kept/s/2.png", "/nothing"):
            self.assertEqual(self.get(missing)[0], 404, missing)

        options = [{"label": "Keep", "why": "nothing moves", "parts": [{"id": "a", "plan": "change"}]}, {"label": "Split", "why": "two files", "parts": [{"id": "c", "label": "Lexer", "to": ["a"]}]}]
        self.assertEqual(self.call("ask", question="Split it?", options=options, recommend="Keep", wait=False)[1], False)
        asked = json.loads(self.get("/api/s/asks")[1])
        self.assertEqual([(ask["question"], ask["answered"]) for ask in asked], [("Split it?", None)])
        answer = {"id": asked[0]["id"], "choice": "Split"}
        json_body = {"Content-Type": "application/json"}
        # Only an option of a choice that waits, and only from this page.
        self.assertEqual(self.get("/api/s/answer", "POST", {**answer, "choice": "Other"}, **json_body)[0], 400)
        self.assertEqual(self.get("/api/s/answer", "POST", {"id": "../x", "choice": "Split"}, **json_body)[0], 400)
        self.assertEqual(self.get("/api/s/answer", "POST", answer, **json_body, Origin="http://elsewhere.example")[0], 403)
        self.assertEqual(self.get("/api/s/answer", "POST", answer, **{"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.get("/api/stages", Host="elsewhere.example")[0], 403)
        self.assertEqual(self.get("/api/s/answer", "POST", answer, **json_body, **nobody)[0], 403)
        self.assertEqual(list((self.stage / "answers").glob("*")), [])
        self.assertEqual(self.get("/api/s/answer", "POST", answer, **json_body, Origin=self.at)[0], 200)
        self.assertEqual(json.loads(self.get("/api/s/asks")[1])[0]["answered"], "Split")
        self.assertIn('Split it?\\": Split.', self.said("stop"))

    def read(self, path):
        return json.loads(self.get(path)[1])

    def test_a_journal_drawn_again_after_an_archive_has_a_new_id(self):
        self.call("show", title="t", parts=PARTS)
        first = self.read("/api/s/journal?from=0")
        self.assertEqual(self.get("/api/s/archive", "POST", {"by": "the page"}, **{"Content-Type": "application/json"})[0], 200)
        for title in ("again", "and again", "once more"):
            self.call("show", title=title, parts=PARTS)
        self.assertGreater((self.stage / "journal.jsonl").stat().st_size, first["next"])
        self.assertNotEqual(self.read(f"/api/s/journal?from={first['next']}")["id"], first["id"])

    def test_how_long_a_read_may_wait(self):
        given = ("", "x", "0", "1", "2.5", "20", "99", "-3", "1000")
        self.assertEqual([aiviz_page.waiting(wait) for wait in given], [0, 0, 0, 1, 2.5, 20, 25, 0, 0])

    def test_a_server_that_stops_answers_its_held_reads_at_once(self):
        self.call("show", title="t", parts=PARTS)
        start = self.read("/api/s/journal?from=0")["next"]
        threading.Thread(target=self.get, args=(f"/api/s/journal?from={start}&wait=25",), daemon=True).start()
        time.sleep(0.3)
        began = time.monotonic()
        self.server.shutdown()
        self.server.server_close()
        self.assertLess(time.monotonic() - began, 1.5)

    def test_a_connection_the_other_side_closed_leaves_no_traceback(self):
        for gone in (ConnectionResetError(), BrokenPipeError()):
            with mock.patch("sys.stderr", io.StringIO()) as said:
                try:
                    raise gone
                except ConnectionError:
                    self.server.handle_error(None, ("127.0.0.1", 1))
            self.assertEqual(said.getvalue(), "", type(gone).__name__)

    def page(self, path):
        with urllib.request.urlopen(self.at + path) as answer:
            return answer.read(), answer.headers

    def test_the_page_is_signed_for_a_nonce(self):
        body, headers = self.page("/?nonce=abc123")
        expected = hmac.new(aiviz_stage.key(self.live).encode(), ("abc123" + hashlib.sha256(body).hexdigest()).encode(), hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-Aiviz-Page-Proof"], expected)
        # A long nonce is cut as the proof's is.
        body, headers = self.page("/?nonce=" + "n" * 100)
        cut = hmac.new(aiviz_stage.key(self.live).encode(), ("n" * 64 + hashlib.sha256(body).hexdigest()).encode(), hashlib.sha256).hexdigest()
        self.assertEqual(headers["X-Aiviz-Page-Proof"], cut)

    def test_the_page_without_a_nonce_is_as_before(self):
        body, headers = self.page("/")
        self.assertIn(b"<title>aiviz</title>", body)
        self.assertIsNone(headers["X-Aiviz-Page-Proof"])

    def test_the_app_is_not_an_open_page(self):
        self.assertEqual(self.get("/api/stages", **{"X-Aiviz-Client": "app"})[0], 200)
        self.assertFalse((self.live / ".seen").exists())
        self.assertEqual(self.get("/api/stages")[0], 200)
        self.assertTrue((self.live / ".seen").exists())

    def test_the_summary_needs_the_key_and_this_page(self):
        self.call("show", title="t", parts=PARTS)
        self.assertEqual(self.get("/api/now", **{"X-Aiviz-Key": "guess"})[0], 403)
        self.assertEqual(self.get("/api/now", Host="elsewhere.example")[0], 403)
        found = self.read("/api/now")
        self.assertEqual([stage["name"] for stage in found["stages"]], ["s"])
        self.assertLess(abs(found["now"] - time.time() * 1000), 5000)

    def test_a_held_summary_answers_when_a_choice_opens(self):
        self.call("show", title="t", parts=PARTS)
        token = self.read("/api/now")["token"]
        options = [{"label": "Keep", "why": "x", "parts": [{"id": "a"}]}, {"label": "Split", "why": "y", "parts": [{"id": "b"}]}]
        threading.Timer(0.5, lambda: self.call("ask", question="Split it?", options=options, recommend="Keep", wait=False)).start()
        began = time.monotonic()
        held = self.read(f"/api/now?since={token}&wait=5")
        self.assertLess(time.monotonic() - began, 1.6)
        self.assertNotEqual(held["token"], token)

    def test_a_held_summary_is_worked_out_a_few_times_a_second(self):
        self.call("show", title="t", parts=PARTS)
        token = self.read("/api/now")["token"]
        real, worked = aiviz_now.summary, []
        with mock.patch.object(aiviz_now, "summary", lambda *given, **named: worked.append(1) or real(*given, **named)):
            self.read(f"/api/now?since={token}&wait=1")
        self.assertLessEqual(len(worked), 8)

    def test_a_held_summary_answers_at_once_when_it_is_behind(self):
        self.call("show", title="t", parts=PARTS)
        began = time.monotonic()
        self.read("/api/now?since=old&wait=5")
        self.assertLess(time.monotonic() - began, 0.5)

    def test_a_person_writes_back_on_a_choice_and_it_stays_open(self):
        self.call("show", title="t", parts=PARTS)
        options = [{"label": "Keep", "why": "nothing moves", "parts": [{"id": "a"}]}, {"label": "Split", "why": "two files", "parts": [{"id": "b"}]}]
        post = lambda **given: self.get("/api/s/answer", "POST", given, **{"Content-Type": "application/json"})[0]
        waiting = lambda: [(ask["said"], ask["answered"], ask["waited"]) for ask in json.loads(self.get("/api/s/asks")[1])]

        # While the agent waits, it is deaf to the chat: words written on the choice reach it at once.
        def person():
            while not list((self.stage / "asks").glob("*.json")):
                time.sleep(0.01)
            self.assertEqual(post(id=next((self.stage / "asks").glob("*.json")).stem, says="  Why not both?  "), 200)

        threading.Thread(target=person).start()
        told, refused = self.call("ask", patience=5, question="Split it?", options=options, recommend="Keep")
        self.assertIn(next((self.stage / "asks").glob("*.json")).stem, told)
        self.assertIn('The person has not chosen. They wrote on the page: "Why not both?"', told)
        self.assertFalse(refused)
        # The choice stays open, with what was written; from here the hooks hand over what comes.
        self.assertEqual(waiting(), [(["Why not both?"], None, False)])
        asked = next((self.stage / "asks").glob("*.json")).stem
        self.assertEqual(post(id=asked, says="And the tests?"), 200)
        self.assertEqual(waiting(), [(["Why not both?", "And the tests?"], None, False)])
        self.assertIn('The person wrote about \\"Split it?\\": \\"And the tests?\\"', self.said("changed", tool_name="Bash", tool_input={}, tool_response={}))
        self.assertEqual(waiting(), [(["Why not both?", "And the tests?"], None, False)])
        self.assertEqual(post(id=asked, choice="Split"), 200)
        self.assertIn('Split it?\\": Split.', self.said("changed", tool_name="Bash", tool_input={}, tool_response={}))
        self.assertEqual(waiting(), [])
        # No words are no answer; many are cut.
        self.call("ask", question="Again?", options=options, recommend="Keep", wait=False)
        asked = next((self.stage / "asks").glob("*.json")).stem
        self.assertEqual([post(id=asked, says="   "), post(id=asked, says=7), post(id=asked, says="x" * 3000)], [400, 400, 200])
        self.assertEqual(len(self.read("/api/s/asks")[0]["said"][-1]), 2000)

    def test_retries_and_concurrent_replies_survive_agent_handoff(self):
        self.call("show", title="t", parts=PARTS)
        options = [{"label": label, "why": label, "parts": [{"id": part}]} for label, part in (("Keep", "a"), ("Split", "b"))]
        self.assertIn("No answer yet", self.call("ask", question="Split it?", options=options, recommend="Keep", agent="codex-child")[0])
        asked = self.read("/api/s/asks")[0]["id"]

        def post(reply):
            return self.get("/api/s/answer", "POST", {"id": asked, **reply}, **{"Content-Type": "application/json"})[0]

        first, second = {"request": "one", "says": "First message"}, {"request": "two", "says": "Second message"}
        with concurrent.futures.ThreadPoolExecutor() as threads:
            self.assertEqual(list(threads.map(post, [first, first, second, second])), [200] * 4)
        answer = {"request": "three", "choice": "Split"}
        self.assertEqual(post(answer), 200)
        self.assertEqual(post({"request": "other", "choice": "Keep"}), 400)
        self.assertEqual(self.said("stop", agent_id="other-child"), "")
        self.assertEqual(self.said("stop"), "")
        told = self.said("stop", agent_id="codex-child")
        self.assertEqual(told.count(first["says"]), 1)
        self.assertEqual(told.count(second["says"]), 1)
        self.assertIn("Split.", told)
        self.assertEqual(self.said("stop", agent_id="codex-child"), "")
        self.assertEqual(post(answer), 200)
        self.assertEqual(post(first), 200)
        self.assertEqual(self.read("/api/s/asks"), [])
        (receipt,) = self.read("/api/s/asks?receipts=1")
        self.assertEqual({item["request"] for item in receipt["messages"] if item["received"]}, {"one", "two", "three"})

    def test_an_older_page_can_reply_to_a_new_choice_during_an_upgrade(self):
        self.call("show", title="t", parts=PARTS)
        options = [{"label": label, "why": label, "parts": [{"id": part}]} for label, part in (("Keep", "a"), ("Split", "b"))]
        self.call("ask", question="Split it?", options=options, recommend="Keep", wait=False)
        asked = self.read("/api/s/asks")[0]["id"]
        aiviz_stage.write(self.stage / "answers" / f"{asked}.json", {"id": asked, "says": "What changes?"})
        self.assertIn("What changes?", self.said("stop"))
        self.assertEqual(self.said("stop"), "")
        aiviz_stage.write(self.stage / "answers" / f"{asked}.json", {"id": asked, "choice": "Split"})
        self.assertIn("Split.", self.said("stop"))
        (receipt,) = self.read("/api/s/asks?receipts=1")
        self.assertEqual(receipt["said"], ["What changes?"])
        self.assertEqual(receipt["answered"], "Split")

    def test_a_replaced_journal_starts_again_even_when_it_is_longer(self):
        self.call("show", title="Old", parts=PARTS)
        before = self.read("/api/s/journal")
        old = self.stage / "journal.jsonl"
        old.rename(self.stage / "old.jsonl")
        self.call("show", title="New", parts=PARTS)
        self.call("update", id="a", note="Second line")
        with old.open("ab") as journal:
            journal.write(b"null\n{bad\n{\"unfinished\":")
        stale = self.read(f"/api/s/journal?from={before['next']}&generation={before['generation']}&wait=2")
        self.assertEqual((stale["next"], stale["events"]), (0, []))
        self.assertNotEqual(stale["generation"], before["generation"])
        read = self.read("/api/s/journal")
        self.assertEqual([event["view"]["title"] for event in read["events"]], ["New", "New"])

    def test_codex_hooks_route_a_child_patch_and_a_late_reply_to_the_right_session(self):
        session, other = "12345678-main", "abcdef01-other"
        root = "/work/project"
        with mock.patch.object(aiviz_page, "settled", return_value="free"):
            for name in (session, other):
                self.hook("started", cwd=root, session_id=name)

        def tool(name, args, agent=None, session_id=session):
            self.hook("before", cwd="/scratch/child", session_id=session_id, agent_id=agent,
                      tool_name=f"mcp__aiviz__{name}", tool_input=args)
            with mock.patch.object(aiviz_mcp, "LIVE", self.live), mock.patch.object(aiviz_mcp, "STAGES", set()), \
                 mock.patch.object(aiviz_page, "shows"), mock.patch("pathlib.Path.cwd", return_value=pathlib.Path("/installed/plugin")):
                return aiviz_mcp.answer({"method": "tools/call", "params": {
                    "name": name, "arguments": args,
                    "_meta": {"sessionId": session_id, "threadId": agent or session_id},
                }})

        self.assertFalse(tool("show", {"title": "Parent", "parts": PARTS})["isError"])
        self.assertFalse(tool("show", {"title": "Other", "parts": PARTS}, session_id=other)["isError"])
        patch = "*** Begin Patch\n*** Delete File: /work/project/lib/parse.py\n*** End Patch"
        self.hook("changed", cwd="/scratch/child", session_id=session, agent_id="child", agent_type="worker",
                  tool_name="apply_patch", tool_input={"patch": patch}, tool_response="Success")
        shell = {"cwd": "/scratch/child", "session_id": session, "agent_id": "child", "tool_use_id": "run-1",
                 "tool_name": "exec_command", "tool_input": {"command": "TOKEN=fixture python3 -m unittest /work/project/tests/parse_test.py"}}
        self.hook("before", **shell)
        self.hook("changed", **shell, tool_response={"output": "Ran 1 test in 0.01s\n\nOK\n"})
        stage = self.live / "project~12345678"
        events = aiviz_stage.journal(stage)
        write = next(event for event in events if event["kind"] == "write")
        proof = next(event for event in events if event["kind"] == "proof")
        self.assertEqual((write["part"], write["who"], write["gone"]), ("a", "child", True))
        self.assertEqual((proof["part"], proof["ran"], proof["ok"]), ("a", "Bash parse_test.py", True))
        self.assertLessEqual(proof["started"], proof["t"])
        self.assertNotIn("TOKEN=fixture", json.dumps(events))

        options = [{"label": label, "why": label, "parts": [{"id": part}]} for label, part in (("Keep", "a"), ("Split", "b"))]
        self.assertFalse(tool("ask", {"question": "Split?", "options": options, "recommend": "Keep", "wait": False}, agent="child")["isError"])
        route = "/api/project~12345678"
        (ask,) = self.read(route + "/asks")
        code, _ = self.get(route + "/answer", "POST", {"id": ask["id"], "choice": "Split", "request": "late"}, **{"Content-Type": "application/json"})
        self.assertEqual(code, 200)
        self.assertEqual(self.said("stop", cwd=root, session_id=other, agent_id="child"), "")
        self.assertEqual(self.said("stop", cwd=root, session_id=session), "")
        self.assertIn("Split.", self.said("stop", cwd="/scratch/child", session_id=session, agent_id="child"))
        self.assertEqual(self.said("stop", cwd="/scratch/child", session_id=session, agent_id="child", stop_hook_active=True), "")
        self.assertTrue(self.read(route + "/asks?receipts=1")[0]["messages"][0]["received"])

    def test_bulk_archive_rechecks_the_session_and_the_inbox(self):
        self.call("show", title="Parser", parts=PARTS)
        def bulk():
            return self.get("/api/s/archive", "POST", {"ifEnded": True}, **{"Content-Type": "application/json"})[0]

        self.assertEqual(bulk(), 409)
        alive = self.stage / "alive"
        alive.touch()
        os.utime(alive, (1, 1))
        options = [dict(label=label, why=label, parts=[dict(id=part)]) for label, part in (("Keep", "a"), ("Split", "b"))]
        self.assertFalse(self.call("ask", question="Split?", options=options, recommend="Keep", wait=False)[1])
        ask, = self.read("/api/s/asks")
        self.assertEqual(bulk(), 409)
        for field, value in (("says", "Explain first"), ("choice", "Split")):
            self.assertTrue(aiviz_choices.submit(self.stage, {"id": ask["id"], field: value}))
            self.assertEqual(bulk(), 409)
            self.assertIn(value, self.said("stop"))
        alive.touch()
        self.assertEqual(bulk(), 409)
        os.utime(alive, (1, 1))
        self.assertEqual(bulk(), 200)

    def test_a_stage_is_put_away_brought_back_and_removed(self):
        post = {"method": "POST", "body": {"by": "the page"}, "Content-Type": "application/json"}
        names = lambda path: [stage["name"] for stage in json.loads(self.get(path)[1])]
        self.call("show", title="Fix the parser", parts=PARTS)
        (self.stage / "kept").mkdir()
        (self.stage / "kept" / "1.png").write_bytes(PNG)
        # Put away, it is off the list and whole in the archive, readable there as it was.
        self.assertEqual(self.get("/api/s/archive", **post)[0], 200)
        self.assertEqual(names("/api/stages"), [])
        (away,) = names("/api/archive")
        self.assertRegex(away, r"^s~\d{8}-\d{6}$")
        self.assertEqual([event["kind"] for event in json.loads(self.get(f"/api/archive/{away}/journal?from=0")[1])["events"]], ["picture"])
        self.assertEqual(self.get(f"/kept/archive/{away}/1.png"), (200, PNG))
        # A session that draws for the same folder afterwards starts afresh, and nothing is answered in the archive.
        self.assertTrue(self.call("update", id="lexer", note="x")[1])
        self.assertEqual(self.get(f"/api/archive/{away}/answer", method="POST", body={"id": "1", "choice": "a"}, **{"Content-Type": "application/json"})[0], 403)
        # It does not come back over a stage that has its name by now; once that one is gone it does.
        self.call("show", title="Another task", parts=PARTS)
        self.assertEqual(self.get(f"/api/archive/{away}/restore", **post)[0], 409)
        self.assertEqual(self.get("/api/s/delete", **post)[0], 200)
        self.assertFalse(self.stage.exists())
        self.assertEqual(self.get(f"/api/archive/{away}/restore", **post)[0], 200)
        self.assertEqual((names("/api/stages"), names("/api/archive")), (["s"], []))
        self.assertEqual(self.view()["title"], "Fix the parser")
        # None of it without the key, as a plain form another site could send, or on a folder that is no stage.
        for refused in ({**post, "X-Aiviz-Key": "guess"}, {"method": "POST", "body": {"by": "a form"}}, {**post, "Origin": "http://elsewhere.example"}):
            for act in ("archive", "delete"):
                self.assertEqual(self.get(f"/api/s/{act}", **refused)[0], 403, (act, refused))
        for missing in ("/api/zz/delete", "/api/.archive/delete", "/api/archive/zz/restore", "/api/s/restore", "/api/archive/s/archive"):
            self.assertEqual(self.get(missing, **post)[0], 403, missing)
        self.assertTrue(self.stage.exists())
        # A link in the live folder is not a stage: what it points at is not removed through it.
        elsewhere = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (elsewhere / "journal.jsonl").write_text("")
        (self.live / "link").symlink_to(elsewhere)
        self.assertEqual(self.get("/api/link/delete", **post)[0], 403)
        self.assertTrue((elsewhere / "journal.jsonl").exists())

    def test_a_key_is_good_while_the_port_is_held_without_a_break(self):
        port, first = self.server.server_address[1], aiviz_stage.key(self.live)
        if aiviz_page.SHARED:
            # A session that starts while another serves joins it on the port, and the key goes on.
            joined = aiviz_page.serve(self.live, port)
            joined.server_close()
            self.assertEqual(aiviz_stage.key(self.live), first)
        else:
            with self.assertRaises(OSError):
                aiviz_page.serve(self.live, port)
        # Once the port has been let go, the key is spent: the next server has a new one.
        self.server.shutdown()
        self.server.server_close()
        self.assertEqual(aiviz_page.holder(self.live, port), "free")
        self.server = aiviz_page.serve(self.live, port)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)  # before it is closed: a loop left waiting on it would keep it listening a moment more
        self.assertNotEqual(aiviz_stage.key(self.live), first)
        self.assertEqual(self.get("/api/stages", **{"X-Aiviz-Key": first})[0], 403)
        self.assertEqual(self.get("/api/stages")[0], 200)

    def test_where_a_port_is_not_shared_having_it_is_the_proof(self):
        port, first = self.server.server_address[1], aiviz_stage.key(self.live)
        self.server.shutdown()
        self.server.server_close()
        # As on a system that gives a port to one server: nothing is asked of the port, whatever it would say.
        asked = []
        with mock.patch.object(aiviz_page, "SHARED", False), mock.patch.object(aiviz_page, "serving", lambda *given: asked.append(given) or ("other", "")):
            self.server = aiviz_page.serve(self.live, port)
            self.addCleanup(self.server.server_close)
            # While it holds the port, a second one cannot have it.
            with self.assertRaises(OSError):
                aiviz_page.serve(self.live, port)
        self.assertEqual(asked, [])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        # It starts as any server that found nobody of ours: with a new key, and it serves.
        self.assertNotEqual(aiviz_stage.key(self.live), first)
        self.assertEqual(self.get("/api/stages")[0], 200)

    def test_a_page_that_lost_its_key_to_a_restart_is_opened_again_once(self):
        port, first = self.server.server_address[1], aiviz_stage.key(self.live)
        opened, handed = self.opened, []
        self.enterContext(mock.patch.object(aiviz_page, "SETTLE", 0.05))

        def restart():
            self.server.shutdown()
            self.server.server_close()
            self.server = aiviz_page.serve(self.live, port)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            time.sleep(0.3)

        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        # Nobody was looking: the key is new and nothing is opened.
        restart()
        self.assertEqual(opened, [])
        # A page is open, and every session ends and starts at once, as after an update: its key is
        # spent with the port, so it is opened again with the new one.
        self.assertEqual(self.get("/api/stages")[0], 200)
        restart()
        self.assertEqual(opened, [(self.live, port)])
        self.assertNotEqual(aiviz_stage.key(self.live), first)
        # A session that joins one that serves keeps the key, and opens nothing.
        if aiviz_page.SHARED:
            self.assertEqual(self.get("/api/stages")[0], 200)
            aiviz_page.serve(self.live, port).server_close()
            time.sleep(0.3)
            self.assertEqual(len(opened), 1)
        # A server that is closed before the sessions have settled opens nothing.
        self.assertEqual(self.get("/api/stages")[0], 200)
        with mock.patch.object(aiviz_page, "SETTLE", 0.2):
            self.server.shutdown()
            self.server.server_close()
            self.server = aiviz_page.serve(self.live, port)
            self.server.server_close()
            time.sleep(0.4)
        self.assertEqual(len(opened), 1)
        self.server = aiviz_page.serve(self.live, port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

        # Opening it: the doorway with the key as it is now, once however many sessions start together.
        again = lambda **given: self.again(self.live, port, **{"launch": lambda file: handed.append(file.read_text()) or True, **given})
        with mock.patch.object(aiviz_page, "OPEN", False):
            self.assertFalse(again())
        self.assertFalse(self.again(self.live, port + 1 if port < 65535 else port - 1, launch=lambda file: handed.append(file) or True))  # nobody of ours there
        (self.live / ".seen").unlink()
        results = []
        starters = [threading.Thread(target=lambda: results.append(again())) for _ in range(8)]
        for starter in starters:
            starter.start()
        for starter in starters:
            starter.join()
        self.assertEqual(sorted(results), [False] * 7 + [True])
        self.assertEqual(len(handed), 1)
        self.assertIn(f"#key={aiviz_stage.key(self.live)}", handed[0])
        self.assertTrue(aiviz_page.watched(self.live))  # so a first map does not open a second one
        # After a while it may be opened again: at the next restart.
        with mock.patch.object(aiviz_page, "AGAIN", 0.0):
            self.assertTrue(again())

    def test_a_server_leaves_the_page_to_a_newer_version(self):
        port, key = self.server.server_address[1], aiviz_stage.key(self.live)
        # Each says which version of the plugin it is: the one its manifest gives.
        said = json.loads(self.get("/api/proof?nonce=n")[1])["version"]
        plugin = pathlib.Path(aiviz_page.__file__).parent.parent
        for manifest in (".claude-plugin", ".codex-plugin"):
            self.assertEqual(said, json.loads((plugin / manifest / "plugin.json").read_text())["version"])
        self.assertIn(f'<meta name="aiviz-version" content="{said}">', aiviz_page.PAGE.read_text())
        self.assertEqual(said, aiviz_mcp.answer({"method": "initialize"})["serverInfo"]["version"])
        self.assertTrue(aiviz_page.newer("0.10.0", "0.9.9") and aiviz_page.newer("0.4.1", "") and not aiviz_page.newer("0.4", "0.4"))
        if not aiviz_page.SHARED:
            self.skipTest("one server at a time holds the port on this system")
        # Among its own version it stays. A session with a later one joins; the earlier one, once it
        # has seen it, stops serving, and does not come back while the later one is there.
        self.assertFalse(self.server.yields())
        later = aiviz_page.serve(self.live, port)
        later.version = "99.0.0"
        self.addCleanup(later.server_close)
        threading.Thread(target=later.serve_forever, daemon=True).start()
        self.addCleanup(later.shutdown)
        self.assertTrue(any(self.server.yields() for _ in range(100)))
        self.server.server_close()
        for _ in range(8):
            self.assertEqual(aiviz_page.serving(self.live, port), ("ours", "99.0.0"))
        with self.assertRaisesRegex(OSError, "99.0.0 of the plugin serves the page"):
            aiviz_page.serve(self.live, port)
        self.assertEqual(aiviz_stage.key(self.live), key)

    def test_the_address_is_printed_without_a_second_server_when_a_session_serves(self):
        port = self.server.server_address[1]
        with mock.patch.object(aiviz_page, "PORT", port), mock.patch.object(aiviz_stage, "LIVE", self.live), mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(aiviz_page.main(), 0)
        self.assertEqual(out.getvalue(), f"The page is already served at http://127.0.0.1:{port}/#key={aiviz_stage.key(self.live)}\n")

    def test_the_page_is_opened_once_for_a_person_who_has_none_open(self):
        port, handed = self.server.server_address[1], []
        shows = lambda **given: aiviz_page.shows(self.live, "s", port, **{"launch": lambda file: handed.append(file) or True, **given})
        # What a browser is handed is a file, not the key: the file is the person's only and leads to the stage.
        self.assertTrue(shows())
        (file,) = handed
        self.assertEqual((file, file.stat().st_mode & 0o777), (self.live / "open.html", 0o600))
        self.assertIn(f'location.replace("http://127.0.0.1:{port}/#key={aiviz_stage.key(self.live)}&stage=s")', file.read_text())
        # A session that starts at the same moment does not open a second one, and nor does one that
        # starts while a page is open: a page that asks with the key is noted for every session.
        self.assertFalse(shows())
        (self.live / ".seen").unlink()
        self.assertEqual(self.get("/api/proof?nonce=n", **{"X-Aiviz-Key": ""})[0], 200)
        self.assertFalse(aiviz_page.watched(self.live))
        self.assertEqual(self.get("/api/stages")[0], 200)
        self.assertTrue(aiviz_page.watched(self.live))
        self.assertFalse(shows())
        # Once no page has asked for a while, the next first map opens one.
        with mock.patch.object(aiviz_page, "WATCHED", 0):
            self.assertTrue(shows())
            # Not when the setting says no, nor on a port that is not ours.
            with mock.patch.object(aiviz_page, "OPEN", False):
                self.assertFalse(shows())
            elsewhere = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
            self.assertFalse(aiviz_page.shows(elsewhere, "s", port, launch=lambda file: handed.append(file) or True))
        self.assertEqual(len(handed), 2)
        # With no screen of the person's to show it on, nothing is started.
        with mock.patch.dict("os.environ", {"SSH_CONNECTION": "1"}), mock.patch("subprocess.Popen") as started:
            self.assertFalse(aiviz_page.launch(file))
        started.assert_not_called()

    def test_a_session_opens_the_page_at_its_first_map_only(self):
        ask = lambda tool, **given: aiviz_mcp.answer({"method": "tools/call", "params": {"name": tool, "arguments": given}})
        drawn = iter([("refused", True), ('Drawn. Stage: "s"', False), ('Drawn. Stage: "s"', False), ('Drawn. Stage: "s"', False)])
        self.addCleanup(aiviz_mcp.SHOWN.clear)
        with mock.patch.object(aiviz_mcp, "call", lambda *_, **kw: next(drawn)), mock.patch.object(aiviz_page, "shows") as shows:
            ask("show", title="t", parts=[])  # refused: no map yet
            ask("update", id="a")
            shows.assert_not_called()
            ask("show", title="t", parts=PARTS)
            ask("show", title="t", parts=PARTS)
        shows.assert_called_once_with(aiviz_mcp.LIVE, aiviz_stage.name(pathlib.Path.cwd()))

    def test_a_port_held_by_another_program_is_left_alone(self):
        port = self.server.server_address[1]
        # Told from the page's own server without the key being sent: by another folder's key here.
        elsewhere = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual(aiviz_page.holder(self.live, port), "ours")
        self.assertEqual(aiviz_page.holder(elsewhere, port), "other")
        before = aiviz_stage.key(elsewhere)
        with self.assertRaises(OSError):
            aiviz_page.serve(elsewhere, port)
        self.assertEqual(aiviz_stage.key(elsewhere), before)
        with mock.patch.object(aiviz_page, "PORT", port), mock.patch.object(aiviz_hook, "LIVE", elsewhere), mock.patch("sys.stdin", io.StringIO('{"cwd": "/w/s"}')), mock.patch("sys.stdout", io.StringIO()) as out:
            aiviz_hook.main(["started"])
        told = json.loads(out.getvalue())["systemMessage"]
        self.assertIn("held by another program", told)
        self.assertNotIn("key=", told)

    def test_a_program_that_shares_the_port_is_not_served_beside(self):
        # A program of the same user may let its port be shared; it is not the page's server for that.
        other = socket.socket()
        self.addCleanup(other.close)
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if aiviz_page.SHARED:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        other.bind(("127.0.0.1", 0))
        other.listen()

        def answers():  # until the socket is shut: closing it alone would leave it listening under the waiting accept
            try:
                while True:
                    other.accept()[0].close()
            except OSError:
                pass

        def shut():  # macOS refuses to shut a socket that only listens; there closing it is enough
            try:
                other.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        self.addCleanup(shut)
        threading.Thread(target=answers, daemon=True).start()
        before = aiviz_stage.key(self.live)
        with self.assertRaises(OSError):
            aiviz_page.serve(self.live, other.getsockname()[1])
        self.assertEqual(aiviz_stage.key(self.live), before)


if __name__ == "__main__":
    unittest.main()
