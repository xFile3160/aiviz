#!/usr/bin/env python3
"""python3 tools/aiviz_changes_test.py"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_changes


class ChangesTest(unittest.TestCase):
    def test_a_write_counts_its_lines_and_names_what_it_touches(self):
        edit = aiviz_changes.change("/r/a.py", "def old():\n    pass\ndef kept():\n    return 1\n", "def new():\n    pass\ndef kept():\n    return 2\n", False)
        self.assertEqual((edit["added"], edit["removed"], edit["new"], edit["touched"]), (2, 2, False, ["kept", "new", "old"]))
        made = aiviz_changes.change("/r/b.md", "", "# Title\ntext\n## Why\n", True)
        self.assertEqual((made["added"], made["new"], made["touched"]), (3, True, ["Title", "Why"]))

    def test_a_result_is_recognised_by_its_wording(self):
        def result(output):
            return [(p["what"], p["ok"], p["line"]) for p in aiviz_changes.proofs(output)]

        bazel = "INFO: Build completed successfully, 3 total actions\nExecuted 4 out of 5 tests: 3 tests pass, \x1b[31m1 fails locally\x1b[0m.\n"
        self.assertEqual(result(bazel), [("tests", False, "Executed 4 out of 5 tests: 3 tests pass, 1 fails locally."), ("build", True, "INFO: Build completed successfully, 3 total actions")])
        self.assertEqual(result("00:01 +10: All tests passed!\n"), [("tests", True, "00:01 +10: All tests passed!")])
        self.assertEqual(result("a.py\n"), [])

    def test_go_test_and_jest_results(self):
        def result(output):
            return [(p["ok"], p["line"]) for p in aiviz_changes.proofs(output)]

        # One failing package fails the run, whatever passes after it.
        self.assertEqual(
            result("ok  \texample.com/a\t0.012s\nFAIL\texample.com/b\t0.340s\nok  \texample.com/c\t(cached)\nFAIL\n"),
            [(False, "FAIL\texample.com/b\t0.340s")],
        )
        self.assertEqual(result("ok  \texample.com/a\t0.012s\n"), [(True, "ok  \texample.com/a\t0.012s")])
        self.assertEqual(result("FAIL\texample.com/b [build failed]\n")[0][0], False)
        self.assertEqual(result("Tests:       6 passed, 6 total\n"), [(True, "Tests:       6 passed, 6 total")])
        self.assertEqual(result("Tests:       1 failed, 5 passed, 6 total\n")[0][0], False)
        self.assertEqual(result("Tests are slow today\nok then\n"), [])

    def test_a_codex_patch_is_a_write_for_each_file(self):
        patch = "\n".join([
            "*** Begin Patch",
            "*** Add File: lib/new.py",
            "+def fresh():",
            "+    pass",
            "*** Update File: lib/lex.py",
            "@@ def old():",
            " def old():",
            "-    pass",
            "+    return 1",
            "*** Delete File: lib/gone.py",
            "*** End Patch",
        ])
        made, edited = aiviz_changes.patched(patch, "/w")
        self.assertEqual((made["path"], made["new"], made["added"], made["touched"]), ("/w/lib/new.py", True, 2, ["fresh"]))
        self.assertEqual((edited["path"], edited["new"], edited["added"], edited["removed"]), ("/w/lib/lex.py", False, 1, 1))
        self.assertEqual((edited["before"], edited["after"]), ("def old():\n    pass", "def old():\n    return 1"))


if __name__ == "__main__":
    unittest.main()
