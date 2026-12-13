#!/usr/bin/env python3
"""python3 tools/aiviz_now_test.py"""

import datetime
import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_choices
import aiviz_mcp
import aiviz_now
import aiviz_stage

PARTS = [{"id": "a", "label": "Parser", "files": ["lib/parse.py"], "to": ["b"]}, {"id": "b", "label": "Formatter"}]
OPTIONS = [{"label": "Keep", "why": "nothing moves", "parts": [{"id": "a"}]}, {"label": "Split", "why": "two files", "parts": [{"id": "b"}]}]


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.live = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ))
        os.environ.pop("AIVIZ_NAME", None)
        self.cache = {}
        self.now = int(time.time() * 1000)

    def stage(self, name, title="t", alive=True):
        aiviz_mcp.call("show", {"title": title, "parts": PARTS}, live=self.live, name=name, wait=0)
        if alive:
            (self.live / name / "alive").touch()
        return self.live / name

    def line(self, name, **event):
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with open(self.live / name / "journal.jsonl", "a") as journal:
            journal.write(json.dumps({"t": stamp, "inside": "", **event}) + "\n")

    def ask(self, name, waited=False, leaning=True):
        aiviz_mcp.call("ask", {"question": "Split it?", "options": OPTIONS, "recommend": "Keep", "wait": False}, live=self.live, name=name, wait=0)
        (file,) = (self.live / name / "asks").glob("*.json")
        aiviz_stage.write(file, {**aiviz_stage.read(file), "waited": waited, "leaning": leaning, "wait_until": time.time() + 600})
        return file.stem

    def age(self, path, seconds):
        when = time.time() - seconds
        os.utime(path, (when, when))

    def quiet(self, stage, seconds):
        """Makes every sign of activity in a stage this old."""
        for path in [stage, *stage.rglob("*")]:
            if path.name != "alive":
                self.age(path, seconds)

    def summary(self, now=None):
        return aiviz_now.summary(self.live, now or self.now, self.cache)

    def only(self, found):
        (stage,) = found["stages"]
        return stage

    def test_a_new_choice_changes_the_token_without_a_journal_line(self):
        stage = self.stage("s")
        before = self.summary()
        size = (stage / "journal.jsonl").stat().st_size
        self.ask("s")
        after = self.summary()
        self.assertEqual((stage / "journal.jsonl").stat().st_size, size)
        self.assertNotEqual(after["token"], before["token"])
        self.assertEqual([(c["question"], c["answered"]) for c in self.only(after)["choices"]], [("Split it?", None)])

    def test_an_answer_changes_the_token_and_sets_answered_to_the_label(self):
        self.stage("s")
        asked = self.ask("s")
        before = self.summary()
        aiviz_choices.submit(self.live / "s", {"id": asked, "choice": "Split"})
        after = self.summary()
        self.assertNotEqual(after["token"], before["token"])
        self.assertEqual(self.only(after)["choices"][0]["answered"], "Split")

    def test_words_hand_the_turn_back_without_making_a_choice(self):
        stage = self.stage("s")
        name = self.ask("s")
        before = self.summary()
        aiviz_choices.submit(stage, {"id": name, "says": "Explain first"})
        sent = self.summary()
        choice, = self.only(sent)["choices"]
        self.assertEqual((choice["reply"], choice["answered"]), ("queued", None))
        self.assertNotEqual(self.only(sent)["state"], "needs you")
        self.assertNotIn("Explain first", json.dumps(sent))
        aiviz_choices.hand(stage, stage / "asks" / f"{name}.json", waiting=False)
        received = self.summary()
        self.assertEqual(self.only(received)["choices"][0]["reply"], "received")
        self.assertEqual(len({x["token"] for x in (before, sent, received)}), 3)
        aiviz_choices.submit(stage, {"id": name, "choice": "Split"})
        self.assertEqual(self.only(self.summary())["choices"][0]["answered"], "Split")

    def test_states_in_order(self):
        stage = self.stage("s")
        self.ask("s")
        self.line("s", kind="proof", part="a", who="main", **{"as": ""}, what="lint", ok=False, line="2 errors")
        self.assertEqual(self.only(self.summary())["state"], "needs you")
        for file in (stage / "asks").glob("*.json"):
            file.unlink()
        self.assertEqual(self.only(self.summary())["state"], "tests failing")
        self.line("s", kind="proof", part="a", who="main", **{"as": ""}, what="lint", ok=True, line="clean")
        self.assertEqual(self.only(self.summary())["state"], "working")
        self.quiet(stage, 120)
        self.assertEqual(self.only(self.summary())["state"], "quiet")

    def test_a_choice_the_agent_waits_on_keeps_a_stage_working_once_answered(self):
        stage = self.stage("s")
        asked = self.ask("s", waited=True, leaning=False)
        aiviz_choices.submit(stage, {"id": asked, "choice": "Keep"})
        self.quiet(stage, 300)
        self.assertEqual(self.only(self.summary())["state"], "working")

    def test_results_keep_the_latest_of_each_kind(self):
        self.stage("s")
        self.line("s", kind="proof", part="a", who="main", **{"as": ""}, what="tests", ok=False, line="1 failed")
        self.line("s", kind="proof", part="b", who="main", **{"as": ""}, what="build", ok=True, line="built")
        self.line("s", kind="proof", part="a", who="main", **{"as": ""}, what="tests", ok=True, line="5 passed")
        results = self.only(self.summary())["results"]
        self.assertEqual({kind: (r["ok"], r["line"]) for kind, r in results.items()}, {"tests": (True, "5 passed"), "build": (True, "built")})

    def test_the_last_write_names_who_and_what_kind(self):
        self.stage("s")
        self.line("s", kind="write", part="a", who="a1b2", **{"as": "Explore"}, path="/w/lib/parse.py", added=3, removed=1)
        write = self.only(self.summary())["write"]
        self.assertEqual((write["who"], write["as"]), ("a1b2", "Explore"))

    def test_a_stage_without_alive_for_three_minutes_has_ended(self):
        stage = self.stage("s")
        self.assertFalse(self.only(self.summary())["ended"])
        self.age(stage / "alive", 200)
        self.assertTrue(self.only(self.summary())["ended"])
        (stage / "alive").unlink()
        self.assertFalse(self.only(self.summary())["ended"])
        self.quiet(stage, 200)
        self.assertTrue(self.only(self.summary())["ended"])

    def test_look_prefers_a_stage_that_needs_the_person_then_the_latest(self):
        older, newer = self.stage("older"), self.stage("newer")
        self.quiet(older, 60)
        self.assertEqual(self.summary()["look"], "newer")
        self.ask("older")
        self.assertEqual(self.summary()["look"], "older")
        self.assertNotIn("focus", self.summary())

    def test_look_prefers_a_live_stage_to_one_that_ended(self):
        live, gone = self.stage("live"), self.stage("gone", alive=False)
        self.quiet(live, 600)
        self.quiet(gone, 240)
        stages = {stage["name"]: stage for stage in self.summary()["stages"]}
        self.assertEqual((stages["live"]["ended"], stages["gone"]["ended"]), (False, True))
        self.assertEqual(self.summary()["look"], "live")

    def ago(self, seconds):
        return datetime.datetime.fromtimestamp(time.time() - seconds, datetime.timezone.utc).isoformat()

    def focus(self, name, who="main", seconds=0):
        self.line(name, kind="focus", part="a", also=[], who=who, **{"as": ""}, tool="Bash", what="Bash build", t=self.ago(seconds))

    def idle(self, name, who="main"):
        self.line(name, kind="idle", who=who, **{"as": ""})

    def test_a_long_command_keeps_a_session_working(self):
        stage = self.stage("s")
        self.focus("s", seconds=300)
        self.quiet(stage, 300)
        self.assertEqual(self.only(self.summary())["state"], "working")

    def test_a_turn_that_ended_leaves_the_session_quiet_at_once(self):
        self.stage("s")
        self.focus("s")
        self.idle("s")
        self.assertEqual(self.only(self.summary())["state"], "quiet")

    def test_an_agent_that_ends_leaves_the_session_working_while_another_works(self):
        self.stage("s")
        self.focus("s", who="main")
        self.focus("s", who="a1b2")
        self.idle("s", who="a1b2")
        self.assertEqual(self.only(self.summary())["state"], "working")
        self.idle("s", who="main")
        self.assertEqual(self.only(self.summary())["state"], "quiet")

    def test_a_focus_left_open_ten_minutes_is_quiet(self):
        stage = self.stage("s")
        self.focus("s", seconds=11 * 60)
        self.quiet(stage, 11 * 60)
        self.assertEqual(self.only(self.summary())["state"], "quiet")

    def test_a_session_that_ended_mid_call_is_not_working(self):
        stage = self.stage("s")
        self.focus("s")
        self.age(stage / "alive", 200)
        self.assertEqual(self.only(self.summary())["state"], "quiet")

    def test_what_decides_the_state_stays_out_of_the_summary(self):
        self.stage("s")
        self.focus("s")
        self.assertEqual(set(self.only(self.summary())) - {"name", "title", "first", "changed", "results", "write", "ended", "active", "choices", "state"}, set())

    def test_tiles_are_ordered_by_their_first_line(self):
        self.stage("b~2")
        time.sleep(0.01)
        self.stage("a~1")
        found = self.summary()["stages"]
        self.assertEqual([s["name"] for s in sorted(found, key=lambda s: s["first"])], ["b~2", "a~1"])
        self.assertEqual({s["name"]: s["title"] for s in found}, {"b~2": "t", "a~1": "t"})

    def test_archived_and_mapless_stages_are_absent(self):
        self.stage("s")
        (self.live / "notes~x").mkdir()
        (self.live / ".archive" / "old~1").mkdir(parents=True)
        self.assertEqual([s["name"] for s in self.summary()["stages"]], ["s"])

    def test_an_unchanged_journal_is_not_read_again(self):
        self.stage("s")
        self.ask("s")
        real, journals = open, []

        def watched(path, *given, **named):
            if str(path).endswith("journal.jsonl"):
                journals.append(path)
            return real(path, *given, **named)

        with mock.patch("builtins.open", watched):
            first, second = self.summary(), self.summary()
        self.assertEqual(len(journals), 1)
        self.assertEqual(first["token"], second["token"])

    def test_review_marks_material_changes_and_folds_only_new_complete_lines(self):
        stage = self.stage("s")
        initial = self.only(aiviz_now.summary(self.live, self.now, self.cache, updates=True))["review"]
        self.line("s", kind="write", part="a", also=["b"], path="a.py")
        self.line("s", kind="proof", part="a", what="tests", ok=False, line="failed")
        real = aiviz_now.tell
        with mock.patch.object(aiviz_now, "tell", wraps=real) as watched:
            changed = self.only(aiviz_now.summary(self.live, self.now, self.cache, updates=True))["review"]
        self.assertEqual(watched.call_count, 2)
        self.assertEqual(changed["generation"], initial["generation"])
        parts = {part["part"]: part for part in changed["parts"]}
        self.assertGreater(parts["b"]["write"], initial["offset"])
        self.assertEqual(parts["a"]["label"], "Parser")
        failed = parts["a"]["checks"]["tests"]["at"]
        self.line("s", kind="proof", part="a", what="tests", ok=False, line="failed again")
        same = self.only(aiviz_now.summary(self.live, self.now, self.cache, updates=True))["review"]
        self.assertEqual(same["parts"][0]["checks"]["tests"]["at"], failed)
        self.line("s", kind="proof", part="a", what="tests", ok=True, line="passed")
        with (stage / "journal.jsonl").open("ab") as journal:
            journal.write(b'{"kind":"write", "part":"a"}')
        final = self.only(aiviz_now.summary(self.live, self.now, self.cache, updates=True))["review"]
        self.assertEqual(final["parts"][0]["checks"]["tests"], {"at": final["offset"], "ok": True})
        self.assertEqual(final["parts"][0]["write"], parts["a"]["write"])

    def test_review_counts_observations_and_keeps_mismatched_tests_distinct(self):
        self.stage("s")
        def review():
            return self.only(aiviz_now.summary(self.live, self.now, self.cache, updates=True))["review"]
        self.line("s", kind="proof", part="a", check="full", what="tests", ok=False, line="failed")
        failed = review()["parts"][0]
        self.line("s", kind="proof", part="a", check="one", what="tests", ok=True, line="passed")
        self.assertEqual(review()["parts"][0], failed)
        self.line("s", kind="write", part="a", path="a.py")
        self.line("s", kind="proof", part="a", check="full", started="2000", what="tests", ok=True)
        changed = review()["parts"][0]
        self.assertEqual(changed["checks"], {})
        self.assertEqual(changed["latest"], 4)
        self.line("s", kind="metric", part="a", value=10, label="time", unit="ms")
        self.line("s", kind="progress", part="b", done=4, total=7)
        self.line("s", kind="focus", part="a", who="main")
        self.assertEqual(review()["count"], 8)
        self.assertEqual([p["latest"] for p in review()["parts"]], [6, 7])
        self.line("s", kind="picture", view=dict(parts=[PARTS[1]]))
        self.assertEqual([p["part"] for p in review()["parts"]], ["b"])

    def test_crossing_ninety_seconds_changes_the_token(self):
        self.stage("s")
        self.ask("s")  # the state stays "needs you" either way
        busy = self.summary()
        later = self.summary(self.now + 95_000)
        self.assertEqual(self.only(later)["state"], "needs you")
        self.assertNotEqual(later["token"], busy["token"])


class FixtureTest(unittest.TestCase):
    def test_the_fixture_folder_holds_every_kind_of_stage(self):
        import aiviz_fixture

        live = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        aiviz_fixture.write(live)
        found = {stage["name"]: stage for stage in aiviz_now.summary(live, int(time.time() * 1000), {})["stages"]}
        self.assertEqual(sorted(found), ["board~fixture7", "choices~fixture2", "ended~fixture4", "quiet~fixture3", "results~fixture1", "same~fixturea", "same~fixtureb", "story~fixture8", "wide~fixture5"])
        board = json.loads((live / "board~fixture7" / "view.json").read_text())
        self.assertFalse(any(part.get("to") for part in board["parts"]))
        story = json.loads((live / "story~fixture8" / "view.json").read_text())
        self.assertEqual((story["shape"], [part.get("plan") for part in story["parts"]].count("remove")), ("story", 1))
        charts = [event for event in aiviz_stage.journal(live / "story~fixture8") if event["kind"] == "result" and event["result"]["type"] == "chart"]
        self.assertGreaterEqual(len(charts), 2)
        self.assertEqual(found["choices~fixture2"]["state"], "needs you")
        self.assertEqual(len(found["choices~fixture2"]["choices"]), 3)
        asked = [aiviz_stage.read(file) for file in sorted((live / "choices~fixture2" / "asks").glob("*.json"))]
        self.assertEqual({o["label"]: [(q["id"], q["plan"]) for q in o["parts"]] for o in asked[0]["options"]}, {"Half-up": [("rounding", "change")], "Banker's": [("rounding", "change"), ("total", "change")], "Truncate": [("rounding", "remove")]})
        self.assertIn("quantize", asked[0]["options"][0]["parts"][0]["shows"]["after"])
        self.assertTrue(found["ended~fixture4"]["ended"])
        self.assertEqual(found["quiet~fixture3"]["state"], "quiet")
        self.assertNotEqual(found["same~fixturea"]["title"], found["same~fixtureb"]["title"])
        self.assertEqual(len(json.loads((live / "wide~fixture5" / "view.json").read_text())["parts"]), 14)
        kinds = {event["result"]["type"] for event in aiviz_stage.journal(live / "results~fixture1") if event["kind"] == "result"}
        self.assertEqual(kinds, {"case", "same", "number", "pictures", "table", "snippet"})
        self.assertTrue(list((live / "results~fixture1" / "inside").glob("*.json")))
        at_work = {event["who"]: event["what"] for event in aiviz_stage.journal(live / "results~fixture1") if event["kind"] == "focus"}
        self.assertEqual(at_work, {"main": "Bash tests", "a1b2c3": "Read parse.py"})
        self.assertEqual(found["results~fixture1"]["state"], "working")
        self.assertEqual(len(list((live / ".archive").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
