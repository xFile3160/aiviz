"""Guard the repeated prompt and example costs independently of host framing."""
import json
import unittest

from token_budget import count, examples, measure
import aiviz_hook
import aiviz_usage


class BudgetTest(unittest.TestCase):
    def test_estimator_on_compact_examples(self):
        for name, title, parts, ask in examples():
            for payload in (dict(title=title, parts=parts), ask):
                measured = count(payload)
                estimate = aiviz_usage.estimate(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
                self.assertLess(abs(estimate / measured - 1), .15, name)

    def test_child_map_keeps_all_ids_without_repeating_long_file_lists(self):
        parts = [dict(id=f"p{i}", label=f"Voice {i}", files=[f"audio/{i}/take-{j}.wav" for j in range(8)])
                 for i in range(14)]
        names = aiviz_hook.part_list(parts)
        self.assertLess(count(names), 150)
        for part in parts:
            self.assertIn(part["id"] + " (", names)

    def test_prompt_and_calls(self):
        sizes = measure()
        self.assertLessEqual(sizes["instructions"], 210)
        registration = sizes["instructions"] + sizes["tools"]
        self.assertEqual(registration, aiviz_usage.REGISTRATION)
        self.assertLessEqual(registration, 1150)
        self.assertLessEqual(sizes["session start"], 35)
        self.assertLessEqual(sizes["hook reminder fragment"], 25)
        self.assertLessEqual(sizes["120-file patch reminder"], 70)
        for name in ("Sampler", "Tickets", "Bakery"):
            self.assertLessEqual(sizes[name + " show"], 120)
            self.assertLessEqual(sizes[name + " ask"], 260)
        for name in ("Sampler", "Bakery"):
            self.assertLess(sizes[name + " ask"], sizes[name + " expanded ask"])
