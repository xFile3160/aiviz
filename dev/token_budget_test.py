"""Guard the repeated prompt and example costs independently of host framing."""
import unittest

from token_budget import measure


class BudgetTest(unittest.TestCase):
    def test_prompt_and_calls(self):
        sizes = measure()
        self.assertLessEqual(sizes["instructions"], 210)
        self.assertLessEqual(sizes["instructions"] + sizes["tools"], 1300)
        self.assertLessEqual(sizes["hook reminder fragment"], 25)
        for name in ("Sampler", "Tickets", "Bakery"):
            self.assertLessEqual(sizes[name + " show"], 120)
            self.assertLessEqual(sizes[name + " ask"], 260)
        for name in ("Sampler", "Bakery"):
            self.assertLess(sizes[name + " ask"], sizes[name + " expanded ask"])
