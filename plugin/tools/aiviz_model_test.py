#!/usr/bin/env python3
"""python3 tools/aiviz_model_test.py

What the hooks record and ask for, checked against a model of the page
rather than against cases picked by hand. Each run is a random sequence of
what an agent does: draw a map (the session's, or one inside a part), add or
change a part, take one off, show a part working, write a file, pass its
tests, end its turn. The real server draws and the real hook records, as the
app calls them. Beside them a model, written from what the page shows and not
from the hooks' code, says what must come out:

  where the agent is: the part its last write landed on, or the last part it
  updated. A file written while no part names it lands on the part that names
  it once one is drawn.

  a test result lands where the agent is if the page still has that part (on
  the session's map, or on the map inside a part the session's map has), and
  on no part if it does not.

  at the end of a turn the agent is asked to show the parts it wrote to that
  show no result yet, and that the page still has: never one drawn away.

Both ways of being wrong are caught each time: something on a part the page
no longer has, and something missing from a part it still has. A sequence
that fails is printed with its seed, step by step, so that it can be read and
replayed: AIVIZ_MODEL_SEED=<seed> runs that one alone.
"""

import os
import pathlib
import random
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from aiviz_mcp_test import PASSED, Stage

POOL = ["p0", "p1", "p2", "p3", "p4"]  # parts of the session's map
INNER = ["q0", "q1", "q2"]  # parts of a map inside a part
RUNS = int(os.environ.get("AIVIZ_MODEL_RUNS", "400"))
STEPS = 30
ASKED = re.compile(r"show nothing the person can look at: ([^.]*)\.")


def file_of(inside: str, part: str) -> str:
    """The one file a part names: each part has its own, so where a write lands is never in doubt."""
    return f"lib/{inside}/{part}.py" if inside else f"lib/{part}.py"


def described(inside: str, part: str) -> dict:
    return {"id": part, "label": f"Part {part}", "files": [file_of(inside, part)]}


class Model:
    """What the page has, where the agent is, and what it wrote, from what the agent did."""

    def __init__(self):
        self.session = None  # the ids on the session's map, once drawn
        self.inner = {}  # part -> the ids on the map drawn inside it; kept when the part is taken off
        self.inside = ""  # the map the agent last drew with show
        self.at = None  # (inside, part)
        self.writes = []  # (path, where it landed or None), in order
        self.waiting = []  # files written on no part, not yet placed
        self.placed = {}  # path -> where it was placed once a part named it
        self.results = set()  # (inside, part) shown working

    def maps(self) -> list[str]:
        """The maps an update may change: the session's, and those inside a part it has."""
        return ([""] if self.session else []) + [part for part in self.session or [] if part in self.inner]

    def ids(self, inside: str) -> list[str]:
        return self.session if inside == "" else self.inner[inside]

    def shown(self, at) -> bool:
        if at is None:
            return False
        inside, part = at
        if inside == "":
            return part in (self.session or [])
        return inside in (self.session or []) and part in self.inner.get(inside, [])

    def landing(self, path: str):
        """Where a write lands: on the map the agent drew inside a part first, while the page still has that part, then on the session's."""
        for inside in ([self.inside] if self.inside and self.inside in self.inner and self.inside in (self.session or []) else []) + ([""] if self.session else []):
            for part in self.ids(inside):
                if file_of(inside, part) == path:
                    return inside, part
        return None

    def wrote(self, path: str) -> None:
        where = self.landing(path)
        self.writes.append((path, where))
        if where:
            self.at = where
        elif path not in self.waiting:
            self.waiting.append(path)

    def drew(self) -> None:
        """After each drawing, the files on no part that a part now names are placed on it."""
        for path in list(self.waiting):
            where = self.landing(path)
            if where:
                self.placed[path] = where
                self.waiting.remove(path)

    def result_lands(self):
        return self.at if self.shown(self.at) else None

    def asked(self) -> list[str]:
        """The parts the end of a turn asks to show: written to, no result, still on the page."""
        written = {where or self.placed.get(path) for path, where in self.writes} - {None}
        return sorted(part for inside, part in written if (inside, part) not in self.results and self.shown((inside, part)))


class ModelTest(Stage):
    def run_one(self, seed: int, checks: set) -> list[str]:
        """One random sequence; the steps taken, and a line saying where it went wrong, if it did."""
        rng, model, steps = random.Random(seed), Model(), []
        self.fresh_stage()
        for _ in range(STEPS):
            choices = ["show"] + (["inner", "update", "gone", "result", "write", "write", "write", "test", "stop"] if model.session else [])
            act = rng.choice(choices)
            if act == "show":
                ids = rng.sample(POOL, rng.randint(1, 4))
                self.drawn("show", title="t", parts=[described("", part) for part in ids])
                model.session, model.inside = ids, ""
                steps.append(f"show {ids}")
            elif act == "inner":
                where = rng.choice(model.session)
                ids = rng.sample(INNER, rng.randint(1, 3))
                self.drawn("show", title="t", parts=[described(where, part) for part in ids], inside=where)
                model.inner[where], model.inside = ids, where
                steps.append(f"show inside {where} {ids}")
            elif act in ("update", "result"):
                inside = rng.choice(model.maps())
                if act == "update":
                    part = rng.choice(POOL if inside == "" else INNER)
                    fields = described(inside, part) if part not in model.ids(inside) else {"id": part, "label": f"Part {part}!"}
                else:
                    part = rng.choice(model.ids(inside))
                    fields = {"id": part, "result": {"type": "case", "in": "1h", "out": "3600"}}
                self.drawn("update", **fields, **({"inside": inside} if inside else {}))
                if part not in model.ids(inside):
                    model.ids(inside).append(part)
                if act == "result":
                    model.results.add((inside, part))
                model.at = (inside, part)
                steps.append(f"{act} {inside or 'session'}:{part}")
            elif act == "gone":
                inside = rng.choice(model.maps())
                if len(model.ids(inside)) < 2:
                    continue
                part = rng.choice(model.ids(inside))
                self.drawn("update", id=part, gone=True, **({"inside": inside} if inside else {}))
                model.ids(inside).remove(part)
                model.at = (inside, part)
                steps.append(f"gone {inside or 'session'}:{part}")
            elif act == "write":
                # Any part's file, on a map or not: a write on no part leaves the agent where it was.
                where = rng.choice([""] + POOL)
                path = file_of(where, rng.choice(POOL if where == "" else INNER))
                self.hook("changed", tool_name="Write", tool_input={"file_path": f"/w/s/{path}", "content": f"x = {len(steps)}\n"}, tool_response={"type": "update", "originalFile": ""})
                model.wrote(path)
                steps.append(f"write {path}")
                continue  # not a drawing: nothing is placed
            elif act == "test":
                self.hook("changed", **PASSED)
                proof = self.journal("proof")[-1]
                got = (proof["inside"], proof["part"]) if proof["part"] is not None else None
                want = model.result_lands()
                steps.append(f"tests pass -> {got}")
                if "result" in checks and got != want:
                    steps.append(f"WRONG: the result landed on {got}; the page has {model.session}"
                                 f" + inside {model.inner}, the agent is at {model.at}, so it lands on {want}")
                    return steps
                continue
            else:
                said = ASKED.search(self.hook("stop"))
                got, want = sorted(said.group(1).split(", ")) if said else [], model.asked()
                steps.append(f"end of turn, asked for {got}")
                if "stop" in checks and got != want:
                    steps.append(f"WRONG: asked for {got}; the page has {model.session} + inside {model.inner},"
                                 f" results on {sorted(model.results)}, so it asks for {want}")
                    return steps
                continue
            model.drew()
        return steps

    def fresh_stage(self):
        # A new stage for each sequence: the one setUp made is emptied.
        for path in sorted(self.stage.rglob("*"), reverse=True) if self.stage.exists() else []:
            path.unlink() if path.is_file() else path.rmdir()

    def drawn(self, tool, **given):
        text, refused = self.draws(tool, **given)
        # The model asks only for what the server draws: a refusal is a fault of this test, not of the hooks.
        if refused or text != 'Drawn. Stage: "s"':
            raise RuntimeError(f"the test asked for a drawing the server refused: {tool} {given}: {text}")

    def check(self, what: str, step: str):
        seeds = [int(os.environ["AIVIZ_MODEL_SEED"])] if os.environ.get("AIVIZ_MODEL_SEED") else range(RUNS)
        checked = failed = 0
        first = None
        for seed in seeds:
            steps = self.run_one(seed, {what})
            checked += sum(line.startswith(step) for line in steps)
            if steps and steps[-1].startswith("WRONG"):
                failed += 1
                first = first or (seed, steps)
        if first:
            seed, steps = first
            self.fail(f"{failed} of {len(seeds)} sequences went wrong ({checked} checked)."
                      f" First, seed {seed}:\n  " + "\n  ".join(steps))
        self.assertGreater(checked, len(seeds), "too few checked for the run to mean anything")

    def test_a_result_lands_where_the_page_shows_the_agent_is(self):
        self.check("result", "tests pass")

    def test_the_end_of_a_turn_asks_only_for_parts_the_page_shows(self):
        self.check("stop", "end of turn")


if __name__ == "__main__":
    unittest.main()
