#!/usr/bin/env python3
"""Whether a test proves a fix: it must fail on the code before the fix, pass
on the fix, and fail on each wrong fix that a test too weak would let through.

  python3 dev/check_fix.py plugin/tools/aiviz_model_test.py \
      [--name ModelTest.test_...] [--base HEAD] [--mutants dev/mutants/results_land_on_shown_parts.json]

Each run takes the code from one place and the tests from the working tree:
the tests are the yardstick, the code is what is measured.

  base     the code at --base (a commit), with the working tree's tests,
           and any --yardstick file of the working tree: a tool the tests
           measure with, new with the change, such as a scorer
           expected: FAIL
  fix      the working tree as it is
           expected: PASS
  mutant   the working tree with one wrong fix put in its place, as listed in
           the --mutants file: [{"name", "why", "edits": [{"file", "old", "new"}]}],
           each old text found exactly once
           expected: FAIL

A FAIL counts only when the test reached its assertions and one did not
hold. A test that crashes, or cannot be imported, is an ERROR, never a FAIL:
a test that fails for any reason at all would otherwise prove any fix.
"""

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
CODE = "plugin"  # what is measured, taken from the ref or the working tree


def verdict(tree: pathlib.Path, test: str, name: str = "") -> tuple[str, str]:
    """PASS, FAIL or ERROR for a test file, or one test in it, run in [tree], and the lines that say so."""
    ran = subprocess.run([sys.executable, "-I", pathlib.Path(test).name, *([name] if name else [])], cwd=tree / pathlib.Path(test).parent, capture_output=True, text=True, timeout=900)
    out = ran.stdout + ran.stderr
    summary = re.search(r"^(OK|FAILED \(([^)]*)\))", out, re.M)
    if not summary:
        return "ERROR", out[-600:]
    if summary.group(1) == "OK" and ran.returncode == 0:
        return "PASS", summary.group(0)
    counts = dict((key, int(value)) for key, value in re.findall(r"(\w+)=(\d+)", summary.group(2) or ""))
    if counts.get("errors") or not counts.get("failures"):
        return "ERROR", out[-600:]
    # The test's own words on what went wrong: the first assertion that did not hold.
    said = re.search(r"^AssertionError: (.*(?:\n  .*)*)", out, re.M)
    return "FAIL", summary.group(0) + (": " + said.group(1)[:400] if said else "")


def tests(root: pathlib.Path) -> list[pathlib.Path]:
    return [path.relative_to(root) for path in (root / CODE).rglob("*_test.py")]


def at_ref(ref: str, into: pathlib.Path, yardsticks=()) -> None:
    """The code at a commit, with the working tree's tests, and the tools they measure with, laid over it."""
    archive = subprocess.run(["git", "-C", str(REPO), "archive", ref, CODE], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(into)], input=archive, check=True)
    for test in [*tests(REPO), *map(pathlib.Path, yardsticks)]:
        shutil.copy2(REPO / test, into / test)


def working(into: pathlib.Path) -> None:
    shutil.copytree(REPO / CODE, into / CODE, ignore=shutil.ignore_patterns("__pycache__"))


def mutate(tree: pathlib.Path, mutant: dict) -> None:
    for edit in mutant["edits"]:
        file = tree / edit["file"]
        text = file.read_text()
        if text.count(edit["old"]) != 1:
            raise SystemExit(f"mutant {mutant['name']}: the text to replace is in {edit['file']} {text.count(edit['old'])} times, not once")
        file.write_text(text.replace(edit["old"], edit["new"]))


def main() -> int:
    given = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    given.add_argument("test", help="the test file, from the repository's root")
    given.add_argument("--name", default="", help="one test of the file, as Class.method: the one this fix is about")
    given.add_argument("--base", default="HEAD", help="the commit before the fix (default HEAD)")
    given.add_argument("--mutants", help="a JSON file of wrong fixes the test must catch")
    given.add_argument("--yardstick", action="append", default=[], help="a file of the working tree laid over the base too: a tool the tests measure with")
    args = given.parse_args()
    mutants = json.loads((REPO / args.mutants).read_text()) if args.mutants else []
    runs = [("base", f"code at {args.base}", "FAIL", lambda into: at_ref(args.base, into, args.yardstick)),
            ("fix", "working tree", "PASS", working)]
    for mutant in mutants:
        runs.append((f"mutant {mutant['name']}", mutant["why"], "FAIL", lambda into, mutant=mutant: (working(into), mutate(into, mutant))))
    held = True
    for name, what, expected, build in runs:
        with tempfile.TemporaryDirectory() as tree:
            build(pathlib.Path(tree))
            got, said = verdict(pathlib.Path(tree), args.test, args.name)
        ok = got == expected
        held &= ok
        print(f"{'ok  ' if ok else 'BAD '} {name:28} expected {expected:5} got {got:5}  ({what})")
        if not ok or got != "PASS":
            print("       " + said.strip().replace("\n", "\n       ")[:700])
    print("\nThe test proves the fix." if held else "\nThe test does not prove the fix: see BAD above.")
    return 0 if held else 1


if __name__ == "__main__":
    raise SystemExit(main())
