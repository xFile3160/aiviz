"""Evaluate the renderer on structural data with no page transport."""
import json
import tempfile
import unittest
from pathlib import Path

from replay import analyze, stress, structure


class ReplayTest(unittest.TestCase):
    def test_large_batches_bound_the_file_list_and_replay_to_live(self):
        result = stress(1510)
        self.assertEqual([result[k] for k in ("events","files","more","errors")],[1511,40,80,0])

    def test_no_content_is_exported_or_executed_and_source_stays_intact(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stage = root / ".archive" / "hidden-project"
        stage.mkdir(parents=True)
        path = stage / "journal.jsonl"
        sample = "private-marker"
        def entry(kind, **fields):
            return {**dict(kind=kind, part=sample, who=sample, t="2025-01-01T00:00:00Z"), **fields}
        events = [
            entry("picture",view=dict(title=sample,parts=[dict(id=sample,label=sample),dict(id="b",label="B")])),
            entry("result",result=dict(type="preview",html="<script>throw Error('must not execute')</script>")),
            entry("focus"),entry("focus",part="b"),
            entry("proof",what="tests",ok=False,line=sample,check=sample),
            *[entry("write",path=sample+str(i),by="command",batch=sample) for i in range(120)],
            entry("proof",what="tests",ok=True,line=sample,check=sample,started="2025-01-01T00:00:01Z",
                  t="2025-01-01T00:00:02Z"),
        ]
        content = "".join(json.dumps(e)+"\n" for e in events) + "partial"
        path.write_text(content)
        shape = json.dumps(list(structure(path)))
        for word in ("private-marker","<script>","2025-01-01"):
            self.assertNotIn(word,shape)
        counters = analyze(root)
        self.assertEqual(counters["archives"],1)
        self.assertEqual(counters["events"],126)
        self.assertEqual(counters["frames"],7)
        self.assertEqual(counters["shown_retest"],1)
        self.assertEqual(counters["shown_batch"],1)
        self.assertEqual(counters["stalePromoted"],0)
        self.assertEqual(counters["focusTargetsChanged"],1)
        self.assertEqual(counters["focusSwitchedResult"],0)
        self.assertEqual(path.read_text(),content)
        self.assertEqual(list(stage.iterdir()),[path])
