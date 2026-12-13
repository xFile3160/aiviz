"""The cost meter never needs a copy of a session or a tokenizer package."""
import concurrent.futures
from unittest import mock

import aiviz_stage
import aiviz_usage as usage
from aiviz_mcp_test import PARTS, Stage


class Usage(Stage):
    def test_estimates_only_plugin_text(self):
        self.call("show", title="Hidden title", parts=PARTS, agent="unrelated" * 30)
        self.call("update", id="a", note="A small edit")
        start = usage.summary(self.stage)
        self.hook("before", tool_name="Read", tool_input=dict(file_path="/w/s/lib/parse.py"))
        self.hook("before", session_id="hidden", tool_name="mcp__aiviz__show", tool_input={"parts": PARTS})
        self.assertEqual(usage.summary(self.stage), start)
        self.assertEqual(start["versions"], {"mcp": aiviz_stage.VERSION})
        self.assertEqual(len(start["recent"]), 2)
        self.assertLess(start["totals"]["show"]["arguments"], 120)
        self.hook("agent")
        self.assertEqual(usage.summary(self.stage)["totals"]["SubagentStart"]["count"], 1)
        lines = (self.stage / "usage.jsonl").read_text()
        for value in ("idden", "title", "parse.py", "small", "unrelated"):
            self.assertNotIn(value, lines)

    def test_concurrent_rows_partial_and_absent_counts(self):
        self.assertEqual(usage.summary(self.stage)["totals"], {})
        self.assertFalse(self.stage.exists())
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: usage.record(self.stage, "update", "Drawn.", {"id": "one"}), range(100)))
        with (self.stage / "usage.jsonl").open("ab") as file:
            file.write(b'[]\n["bogus",2,2,"1.0.0"]\n["show",')
        report = usage.summary(self.stage)
        self.assertEqual(list(report["totals"]), ["update"])
        self.assertEqual(report["totals"]["update"]["count"], 100)
        self.assertEqual(len(report["recent"]), 8)
        self.assertFalse((self.stage / "journal.jsonl").exists())
        with mock.patch("builtins.open", side_effect=PermissionError):
            usage.record(self.stage, "ask", "text")  # a meter failure never blocks the answer

    def test_tokens_for_different_text_are_estimates(self):
        self.assertEqual(usage.estimate(""), 0)
        self.assertGreater(usage.estimate("sample is ready · 42.6 ms"), 4)
        self.assertGreater(usage.estimate("回答 🎵"), 2)
