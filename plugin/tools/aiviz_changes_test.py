#!/usr/bin/env python3
"""python3 tools/aiviz_changes_test.py"""

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import aiviz_changes


class ChangesTest(unittest.TestCase):
    def test_benchmark_signals_are_strict_bounded_and_unit_aware(self):
        read = aiviz_changes.observations
        got = read("BenchmarkDecode/mono-8   100   12.5 ns/op   80 B/op\nBM_Pack 35 ns 31 ns 22334", "go test -bench .")
        self.assertEqual([(e["label"], e["value"], e["unit"]) for e in got],
                         [("BenchmarkDecode/mono-8", 12.5, "ns/op"), ("BM_Pack", 35, "ns")])
        self.assertEqual(read("latency: 6 ms\nelapsed: 5 ms", "cat log"), [])
        self.assertEqual(read("latency: 6 ms\nlatency: 3 ms", "bench"), [])
        self.assertEqual(read("latency: 1e999 ms", "bench"), [])
        self.assertEqual(read("aiviz metric x 42 ms", ""), [])
        self.assertEqual(read("elapsed: 59 ms\nlatency: 8 ms", "python benchmark.py")[0]["value"], 8)
        self.assertEqual(len(read("\n".join(f"aiviz metric case{i} 4 us" for i in range(80)), "app")), 12)

    def test_progress_has_a_real_denominator_and_only_the_last_update_counts(self):
        read = aiviz_changes.observations
        self.assertEqual(read("aiviz progress 10/0 items\naiviz progress 3/2 files\n1/5 tests failed", "test"), [])
        self.assertEqual(read("[2/12] compile\n[3/12] build", "ninja x"), [dict(kind="progress", done=3, total=12)])
        self.assertEqual(read("aiviz progress 42/100 samples", "analyze"), [dict(kind="progress", done=42, total=100)])

    def test_edited_headings_are_scoped_to_the_supplied_fragment(self):
        before = "# Guide\n## Save\nOne\n## Removed\n## Read\nIntro"
        after = "# Guide\n## Save\nTwo\n## Added\n~~~sh\n# Here\n~~~\n## Read\nIntro"
        got = aiviz_changes.change("guide.md", before, after, False)["sections"]
        self.assertEqual([(s["name"], s["state"]) for s in got], [("Save", "changed"), ("Added", "added"), ("Removed", "removed")])
        self.assertNotIn("sections", aiviz_changes.change("guide.py", before, after, False))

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
        made, edited, removed = aiviz_changes.patched(patch, "/w")
        self.assertEqual((made["path"], made["new"], made["added"], made["touched"]), ("/w/lib/new.py", True, 2, ["fresh"]))
        self.assertEqual((edited["path"], edited["new"], edited["added"], edited["removed"]), ("/w/lib/lex.py", False, 1, 1))
        self.assertEqual((edited["before"], edited["after"]), ("def old():\n    pass", "def old():\n    return 1"))
        self.assertEqual((removed["path"], removed["gone"], removed["removed"]), ("/w/lib/gone.py", True, None))

    def looked(self, seen, named, **given):
        """What a look finds, by the file's name."""
        return {os.path.basename(event["path"]): event for event in aiviz_changes.look(seen, named, **given)}

    def test_what_a_command_left_on_disk_is_a_write_with_its_lines_counted(self):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "lib").mkdir()
        code = root / "lib" / "a.py"
        code.write_text("def one():\n    return 1\n")
        seen, named = {}, [str(root / "lib"), str(root / "style.css"), str(root / "images")]
        # What is there when a part is first followed is not a change.
        self.assertEqual(self.looked(seen, named), {})
        (root / "style.css").write_text("a{}\nb{}\n")
        code.write_text("def one():\n    return 2\ndef two():\n    return 3\n")
        (root / "images").mkdir()
        (root / "images" / "p.png").write_bytes(b"\x89PNG\0\0")
        found = self.looked(seen, named)
        self.assertEqual(sorted(found), ["a.py", "p.png", "style.css"])
        self.assertTrue(all(event["kind"] == "write" and event["by"] == "command" and event["before"] == "" for event in found.values()))
        made = found["style.css"]
        self.assertEqual((made["path"], made["new"], made["added"], made["removed"], made["after"]), (str(root / "style.css"), True, 2, 0, "a{}\nb{}"))
        # The lines put in are kept; of the lines taken out, their number.
        edited = found["a.py"]
        self.assertEqual((edited["new"], edited["added"], edited["removed"], edited["touched"]), (False, 3, 1, ["one", "two"]))
        self.assertEqual(edited["after"], "    return 2\ndef two():\n    return 3")
        # A file that is not text has no lines to count.
        self.assertEqual((found["p.png"]["new"], found["p.png"]["added"], found["p.png"]["removed"]), (True, None, None))
        # Seen once, told once; a file written again as it was is not a change.
        self.assertEqual(self.looked(seen, named), {})
        os.utime(code, ns=(1, 1))
        self.assertEqual(self.looked(seen, named), {})
        code.unlink()
        gone = self.looked(seen, named)["a.py"]
        self.assertEqual((gone["gone"], gone["new"], gone["added"], gone["removed"]), (True, False, 0, 4))
        self.assertEqual(self.looked(seen, named), {})

    def test_a_file_a_file_tool_is_writing_or_wrote_is_not_a_command_s(self):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        code = root / "a.py"
        code.write_text("x = 1\n")
        seen, named = {}, [str(root)]
        self.looked(seen, named)
        code.write_text("x = 2\ny = 3\n")
        # While a file tool has it, it is left: the tool's own record is the one kept.
        self.assertEqual(self.looked(seen, named, busy={str(code)}), {})
        aiviz_changes.saw(seen, named, str(code))
        self.assertEqual(self.looked(seen, named), {})
        # Left alone by its tool (the write was refused), it is a command's after all.
        code.write_text("x = 4\n")
        self.assertEqual(self.looked(seen, named, busy={str(code)}), {})
        self.assertEqual(sorted(self.looked(seen, named)), ["a.py"])

    def test_a_folder_a_tool_keeps_for_itself_and_a_long_file_are_not_counted(self):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        seen, named = {}, [str(root)]
        self.looked(seen, named)
        for folder in (".git", "node_modules", "src"):
            (root / folder).mkdir()
            (root / folder / "x.txt").write_text("x\n")
        (root / "long.txt").write_text("line\n" * (aiviz_changes.LONG + 1))
        found = self.looked(seen, named)
        self.assertEqual(sorted(event["path"] for event in found.values()), [str(root / "long.txt"), str(root / "src" / "x.txt")])
        self.assertEqual(found["long.txt"]["added"], None)


if __name__ == "__main__":
    unittest.main()
