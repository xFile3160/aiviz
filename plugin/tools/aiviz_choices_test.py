"""Exercise the page, chat and tool paths against the same durable questions."""
import concurrent.futures
import json
import os
import subprocess
import sys
import time

import aiviz_choices as choices
import aiviz_mcp
import aiviz_now
import aiviz_stage
from aiviz_mcp_test import PARTS, Stage

QUESTION = dict(question="Which mix?", recommend="Warm", options=[
    dict(label="Warm", why="Softer transients", shows=dict(type="case", **{"in": "hit"}, out="smooth")),
    dict(label="Dry", why="Preserves detail", shows=dict(type="case", **{"in": "hit"}, out="sharp")),
])


class Decisions(Stage):
    def setUp(self):
        super().setUp()
        os.environ["AIVIZ_NAME"] = "s"
        self.session = "shared00-one"
        self.scope = aiviz_stage.file_id(self.session)
        self.call("show", title="Mix", parts=PARTS)

    def ask(self, **fields):
        text, error = self.call("ask", scope=self.scope, **{**QUESTION, **fields})
        self.assertFalse(error, text)
        return text.split("Question ")[1].split(".")[0]

    def state(self):
        return aiviz_now.summary(self.live, int(time.time()*1000), {})["stages"][0]["state"]

    def prompt(self, **fields):
        return self.hook("prompt", **{"session_id": self.session, "turn_id": "turn", "prompt": "private-words", **fields})

    def update(self, name, state, agent="main"):
        return not self.call("resolve", id=name, state=state, agent=agent, scope=self.scope)[1]

    def test_chat_folds_without_approving_and_an_unrelated_turn_can_be_undone(self):
        name = self.ask()
        self.assertEqual(self.state(), "needs you")
        output = json.loads(self.prompt())["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptSubmit")
        self.assertIn(name, output["additionalContext"])
        self.assertNotIn("private-words", str(output))
        for path in self.stage.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"private-words", path.read_bytes())
        self.assertNotEqual(self.state(), "needs you")
        ask, = choices.listed(self.stage)
        self.assertNotIn("_scope", ask)
        self.assertEqual((ask["status"], ask["answered"], ask["needsReply"]), ("chat", None, False))
        self.assertTrue(self.update(name, "pending"))
        self.assertEqual(self.prompt(), "")  # duplicate delivery of the same turn
        self.assertEqual(self.state(), "needs you")
        self.assertIn(name, self.prompt(turn_id="next"))
        self.assertTrue(self.update(name, "handled"))
        self.assertTrue(self.update(name, "handled"))
        self.assertFalse(choices.submit(self.stage, {"id": name, "choice": "Warm"}))
        self.assertFalse(choices.listed(self.stage))
        receipt, = choices.listed(self.stage, receipts=True)
        self.assertEqual((receipt["status"], receipt["answered"]), ("handled", None))

    def test_ambiguous_questions_stay_visible_and_targeted_resolution_is_possible(self):
        first, second = self.ask(wait=False), self.ask(question="Another mix?")
        self.assertFalse(self.update(first, "handled"))
        given = self.prompt(turn_id=None)
        self.assertTrue(all(key in given for key in (first, second)))
        self.assertEqual(self.prompt(turn_id=None), "")
        self.assertTrue(all(q["needsReply"] for q in choices.listed(self.stage)))
        self.assertFalse(self.update(second, "handled", agent="someone-else"))
        self.assertTrue(self.update(first, "handled"))
        self.assertEqual(self.state(), "needs you")
        self.assertTrue(self.update(second, "withdrawn"))
        self.assertNotEqual(self.state(), "needs you")

    def test_another_session_child_or_command_does_not_clear_a_question(self):
        self.assertEqual(self.prompt(), "")
        self.assertFalse((self.stage / "asks").exists())
        child = self.ask(agent="child")
        self.assertEqual(self.prompt(), "")
        first = self.ask()
        for fields in [dict(agent_id="child"), dict(session_id=""), dict(session_id="shared00-two"),
                       dict(prompt=" "), dict(prompt="/help"), dict(isMeta=True)]:
            self.assertEqual(self.prompt(**fields), "")
        self.assertIn(first, self.prompt())
        self.assertTrue(self.update(first, "withdrawn"))
        self.assertFalse(self.update(child, "withdrawn"))
        self.assertTrue(self.update(child, "withdrawn", agent="child"))

    def test_an_inflight_answer_wins_and_is_only_delivered_to_its_owner(self):
        for reply in ({"choice": "Dry"}, {"says": "More detail"}):
            name = self.ask()
            given = {"id": name, "request": "req", **reply}
            self.assertTrue(choices.submit(self.stage, given))
            self.assertEqual(choices.continued(self.stage, self.scope, "turn"), "")
            self.assertFalse(self.update(name, "withdrawn"))
            self.assertFalse(choices.submit(self.stage, dict(id=name, action="dismiss")))
            self.assertTrue(self.call("ask", **QUESTION, scope=self.scope, replaces=name)[1])
            self.assertEqual(self.hook("stop", session_id="shared00-two"), "")
            self.assertIn(next(iter(reply.values())), self.hook("stop", session_id=self.session))
            self.assertTrue(choices.submit(self.stage, given))
            self.assertEqual(self.hook("stop", session_id=self.session), "")
        self.assertTrue(choices.submit(self.stage, dict(id=name, action="reopen")))
        self.assertEqual(self.state(), "needs you")
        self.assertTrue(self.update(name, "handled"))

    def test_explicit_replacement_is_scoped_and_keeps_a_receipt(self):
        first = self.ask(wait=False)
        self.assertTrue(self.call("ask", **QUESTION, replaces=first, scope="other")[1])
        self.assertTrue(self.call("ask", **QUESTION, replaces="../name", scope=self.scope)[1])
        last = self.ask(replaces=first)
        self.assertFalse(self.update(first, "pending"))
        new, old = choices.listed(self.stage, receipts=True)
        self.assertEqual((new["id"], old["id"], old["status"]), (last, first, "superseded"))
        self.assertFalse(choices.submit(self.stage, dict(id=first, action="reopen")))

    def test_waiting_tool_returns_early_and_dismissal_is_person_controlled(self):
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(self.call, "ask", patience=6, scope=self.scope, **QUESTION)
            end = time.monotonic() + 2
            while not choices.listed(self.stage) and time.monotonic() < end:
                time.sleep(.01)
            asked, = choices.listed(self.stage)
            name = asked["id"]
            self.assertTrue(choices.submit(self.stage, dict(id=name, action="dismiss")))
            self.assertIn("No option selected", future.result(timeout=2)[0])
        self.assertFalse(self.update(name, "pending"))
        self.assertNotEqual(self.state(), "needs you")
        self.assertTrue(choices.submit(self.stage, dict(id=name, action="reopen")))
        self.assertEqual(self.state(), "needs you")
        self.assertTrue(choices.submit(self.stage, dict(id=name, choice="Warm")))

    def test_timeout_and_idle_do_not_expire_a_choice_or_lose_the_next_prompt(self):
        name = self.ask()
        self.assertEqual(self.hook("stop", session_id=self.session), "")
        ask, = choices.listed(self.stage)
        self.assertFalse(ask["waited"])
        self.assertTrue(ask["needsReply"])
        self.assertTrue(choices.submit(self.stage, dict(id=name, choice="Warm")))
        self.assertIn("Warm", self.prompt())
        self.assertEqual(self.prompt(), "")
        self.assertEqual(self.hook("stop", session_id=self.session), "")
        self.assertFalse(choices.listed(self.stage))

    def test_claude_auto_leaves_main_decisions_unchanged_and_routes_subagent_resolution(self):
        os.environ["CLAUDE_CODE_SESSION_ID"] = self.session
        for tool in ("show", "update", "ask", "resolve"):
            given = dict(tool_name="mcp__plugin_aiviz_aiviz__" + tool, session_id=self.session)
            self.assertEqual(self.hook("before", **given), "")
            if tool in ("ask", "resolve"):
                routed = json.loads(self.hook("before", agent_id="sub", **given))["hookSpecificOutput"]
                self.assertEqual(routed["updatedInput"], dict(agent="sub", session=self.session))

    def test_stdio_cancel_and_disconnect_relinquish_the_wait_and_ping_still_works(self):
        for action in ("cancel", "disconnect"):
            env = dict(os.environ, AIVIZ_PORT="0", AIVIZ_LIVE=str(self.live), AIVIZ_OPEN="0",
                       CLAUDE_CODE_SESSION_ID=self.session, AIVIZ_WAIT="180")
            def wait_for(waited):
                until = time.monotonic()+4
                while time.monotonic() < until:
                    active = choices.listed(self.stage)
                    if active and active[0]["waited"] is waited:
                        return active[0]["id"]
                    time.sleep(.02)
                self.fail("the question did not reach its expected state")

            with subprocess.Popen([sys.executable,aiviz_mcp.__file__], env=env, text=True, stdout=subprocess.PIPE,
                                  stdin=subprocess.PIPE,stderr=subprocess.PIPE) as client:
                def send(**fields):
                    client.stdin.write(json.dumps(dict(jsonrpc="2.0",**fields))+"\n")
                    client.stdin.flush()
                send(id=1,method="tools/call",params=dict(name="ask",arguments=QUESTION))
                first = wait_for(True)
                if action == "cancel":
                    send(method="notifications/cancelled",params=dict(requestId=1))
                    self.assertEqual(wait_for(False),first)
                    send(method="ping",id=2)
                stdout,stderr = client.communicate(timeout=4)
                self.assertEqual(client.returncode,0,stderr)
                if action == "cancel":
                    self.assertEqual([json.loads(line)["id"] for line in stdout.splitlines()],[2])
                self.assertEqual(wait_for(False),first)
            self.assertTrue(choices.submit(self.stage,dict(id=first,choice="Dry")))
            self.assertIn("Dry",self.hook("stop",session_id=self.session))

    def test_prompt_and_page_race_returns_exactly_one_selection(self):
        for i in range(10):
            name = self.ask()
            with concurrent.futures.ThreadPoolExecutor() as pool:
                notice = pool.submit(choices.continued, self.stage, self.scope, str(i))
                self.assertTrue(choices.submit(self.stage, dict(id=name, choice="Dry")))
                notice.result()
            self.assertIn("Dry", self.hook("stop", session_id=self.session))
            self.assertFalse(self.hook("stop", session_id=self.session))

    def test_native_codex_and_hook_routed_questions_use_the_same_owner(self):
        from unittest.mock import patch
        with patch.object(aiviz_mcp, "LIVE", self.live), patch.object(aiviz_mcp, "STAGES", set()):
            aiviz_stage.remember_root(self.live, self.session, "/w/s")
            meta = {"sessionId": self.session, "threadId": self.session}
            params = dict(name="ask", arguments={**QUESTION, "wait": False}, _meta=meta)
            self.assertFalse(aiviz_mcp.answer(dict(method="tools/call", params=params))["isError"])
            asked, = choices.listed(self.stage)
            self.assertIn(asked["id"], self.prompt())
            routed = self.hook("before", session_id=self.session, tool_name="mcp__aiviz__resolve",
                               tool_input=dict(id=asked["id"], state="handled"))
            given = json.loads(routed)["hookSpecificOutput"]["updatedInput"]
            self.assertEqual(given["agent"], "main")
            output = aiviz_mcp.answer(dict(method="tools/call", params=dict(name="resolve", arguments=given)))
            self.assertFalse(output["isError"])
            self.assertFalse(choices.listed(self.stage))
