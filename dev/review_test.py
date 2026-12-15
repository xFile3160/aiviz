"""Browser checks against isolated sessions. Requires Playwright and Chrome."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import time
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from review import sampler, aiviz_choices, aiviz_mcp, aiviz_page, aiviz_stage, export, populate


class ReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.live = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.page = self.browser.new_page()
        self.page.set_default_timeout(4500)
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(error.stack or error.message))
        self.posts = []
        self.page.on("request", lambda r: self.posts.append(r.post_data_json) if r.method == "POST" else None)

    def tearDown(self):
        self.assertFalse(self.errors)

    def serve(self):
        populate(self.live)
        server = aiviz_page.serve(self.live, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.server = server
        return server.server_address[1]

    def start(self, view="", stage="Sampler", ready=".timeline"):
        url = aiviz_page.address(self.live, stage, self.serve())
        self.page.goto(url + view)
        self.page.wait_for_selector(ready)

    def test_replay_only_on_demand_preserves_draft_and_accepts_new_events(self):
        self.start()
        p = self.page
        self.assertFalse(p.locator("#replay").is_visible())
        p.locator('[data-option="One loop"]').click()
        p.locator(".say input").fill("Keep the original")
        p.get_by_role("button", name="Session history").click()
        self.assertTrue(p.locator("#replay").is_visible())
        self.assertFalse(p.locator(".pick").is_visible())
        p.locator("#eventList").select_option("3")
        self.assertIn("Failed", p.locator("#scrub").get_attribute("aria-valuetext"))
        p.locator("#next").click()
        self.assertEqual(p.locator("#scrub").input_value(), "4")
        p.locator("#previous").click()
        p.locator("#play").click()
        p.wait_for_function("S.cursor >= 4")
        p.get_by_role("button", name="Pause replay").click()
        position = p.locator("#scrub").input_value()
        previous = int(p.locator("#scrub").get_attribute("max"))
        message, refused = aiviz_mcp.call("update", {"id": "loop", "note": "New beat"}, live=self.live, name="Sampler")
        self.assertFalse(refused, message)
        p.wait_for_function(f"Number(document.querySelector('#scrub').max) > {previous}")
        self.assertEqual(p.locator("#scrub").input_value(), position)
        self.assertNotIn("New beat", p.locator("#map").inner_text())
        p.locator("#scrub").press("Home")
        self.assertEqual(p.locator("#scrub").input_value(), "1")
        p.get_by_role("button", name="Return to live").click()
        self.assertIn("New beat", p.locator("#map").inner_text())
        self.assertFalse(p.locator("#replay").is_visible())
        self.assertEqual(p.locator(".say input").input_value(), "Keep the original")
        self.assertEqual(p.locator(".pick").get_attribute("data-choice"), "One loop")
        self.assertFalse(self.posts)

    def test_review_point_keeps_only_material_changes_and_restores_pin(self):
        self.start(stage="Timing", ready="#spot .measure")
        p = self.page
        p.locator("#hold").click()
        p.locator("#history").click()
        p.locator("#reviewPoint").click()
        p.locator("#since").get_by_text("Reviewed through", exact=False).wait_for()
        p.locator("#live").click()
        aiviz_stage.record(self.live / "Timing", dict(kind="focus", who="main", part="in", tool="Read"))
        aiviz_mcp.call("update", dict(id="out", result={"type":"case","in":"A","out":"Signal"}), self.live, "Timing")
        p.get_by_text("1 part to review").wait_for()
        p.locator("#history").click()
        self.assertEqual(p.locator("#since button").all_text_contents(), ["Output meter"])
        p.locator("#since button").click()
        self.assertIn("Signal", p.locator("#spot").inner_text())
        p.locator("#live").click()
        self.assertIn("-40%", p.locator("#spot").inner_text())
        p.reload()
        p.get_by_text("1 part to review").wait_for()
        p.locator("#history").click()
        p.locator("#reviewPoint").click()
        self.assertEqual(p.locator("#since button").count(), 0)
        p.locator("#reviewPoint").click()
        self.assertEqual(p.locator("#since").inner_text(), "")

    def test_history_survives_an_unavailable_journal_until_generation_really_changes(self):
        self.start()
        p = self.page
        p.locator(".say input").fill("Confirm this mix")
        p.locator("#history").click()
        p.locator("#previous").click()
        p.locator("#reviewPoint").click()
        position = p.locator("#scrub").input_value()
        journal = self.live / "Sampler" / "journal.jsonl"
        holding = journal.rename(journal.with_suffix(".held"))
        p.get_by_text("Reconnecting to live events…").wait_for()
        self.assertEqual(p.locator("#scrub").input_value(), position)
        holding.rename(journal)
        aiviz_stage.record(journal.parent, dict(kind="idle", who="main"))
        p.wait_for_function("!S.streamDown && S.events.length===8")
        self.assertEqual(p.locator("#scrub").input_value(), position)
        replacement = self.live / "Timing" / "journal.jsonl"
        replacement.replace(journal)
        p.wait_for_function("S.cursor==null && !!S.fold?.maps['']?.title.includes('Render one buffer')")
        self.assertEqual(p.locator(".say input").input_value(), "Confirm this mix")
        p.get_by_text("Map changed · Preview unavailable").wait_for()
        self.assertEqual(p.locator("#map .part").count(), 3)
        self.assertEqual(p.locator('[data-id="hits"]').count(), 0)
        self.assertTrue(p.locator(".pick").is_visible())
        p.locator("#history").click()
        self.assertEqual(p.locator("#since").inner_text(), "")

    def test_history_ends_on_escape_or_session_switch(self):
        self.start()
        p = self.page
        p.set_viewport_size({"width": 350, "height": 700})
        p.locator("#history").click()
        p.get_by_role("button", name="Replay from start").click()
        self.assertEqual(p.locator("#scrub").input_value(), "1")
        self.assertTrue(p.evaluate("document.getElementById('replay').scrollWidth <= innerWidth"))
        p.keyboard.press("Escape")
        self.assertFalse(p.locator("#replay").is_visible())
        p.locator("#history").click()
        p.locator("#play").click()
        p.locator('[data-stage="Tickets"]').click()
        p.locator(".trace").wait_for()
        self.assertFalse(p.locator("#replay").is_visible())
        self.assertTrue(p.evaluate("S.timer === null && S.cursor === null"))

    def test_live_reply_and_explicit_selection(self):
        self.start()
        p = self.page
        p.locator('[data-interval="1"]').click()
        self.assertIn("Slice 2, 3, 4", p.locator(".readout").inner_text())
        self.assertEqual(p.locator(".g-ghost").count(), 3)
        p.locator('[data-option="On the beat"]').click()
        self.assertIn("Beat 2", p.locator(".readout").inner_text())
        self.assertEqual(p.locator(".g-ghost").count(), 2)
        self.assertIn("At each hit", p.locator(".reason").inner_text())
        self.assertFalse(self.posts)
        p.locator(".say input").fill("How do slices overlap?")
        p.locator(".say input").press("Enter")
        p.get_by_text("Reply queued").wait_for()
        self.assertEqual(p.locator(".g-ghost,.pick,#rail .row:has(.on) .pending").count(), 0)
        stage = self.live / "Sampler"
        file, = (stage / "asks").glob("*.json")
        _, replies = aiviz_choices.hand(stage, file, waiting=False)
        self.assertIn("has not chosen", aiviz_mcp.choice_reply(replies, f"Question {file.stem}."))
        p.locator(".reply-history summary").wait_for()
        self.assertFalse(p.locator(".folded").is_visible())
        self.assertFalse(p.locator(".pick").count())
        p.reload()
        p.locator(".reply-history summary").click()
        p.get_by_text("With agent").wait_for()
        p.locator("[data-review]").click()
        p.locator('[data-option="One loop"]').click()
        p.locator(".pick").click()
        p.get_by_text("You chose One loop", exact=False).wait_for()
        self.assertEqual([x.get("choice") for x in self.posts], [None, "One loop"])

    def test_a_quiet_session_distinguishes_queued_and_delivered_replies(self):
        self.start()
        p = self.page
        stage = self.live / "Sampler"
        os.utime(stage / "alive", (1, 1))
        p.wait_for_function("S.summaries.get('Sampler').ended")
        p.locator(".say input").fill("Keep the first hit")
        p.locator(".say input").press("Enter")
        p.get_by_text("Resume this session in chat", exact=False).wait_for()
        self.assertFalse(p.locator(".reply-history").count())
        self.assertFalse(p.locator(".pick").count())
        file, = (stage / "asks").glob("*.json")
        _, replies = aiviz_choices.hand(stage, file, waiting=False)
        self.assertEqual([item["says"] for item in replies], ["Keep the first hit"])
        p.locator(".reply-history summary").wait_for()
        self.assertNotIn("Resume this session", p.locator("#asks").inner_text())
        self.assertFalse(p.locator(".folded").is_visible())
        self.assertEqual(len(self.posts), 1)

    def test_ended_tiles_retain_questions_and_replies_and_reveal_resumed_sessions(self):
        port = self.serve()
        p = self.page
        for name in ("Sampler", "Tickets", "Bakery", "Timing"):
            marker = self.live / name / "alive"
            marker.touch()
            os.utime(marker, (1, 1))
        for name, field in [("Sampler", "choice"), ("Tickets", "says")]:
            stage = self.live / name
            ask, = aiviz_choices.listed(stage)
            self.assertTrue(aiviz_choices.submit(stage, {"id":ask["id"], field:ask["recommend"]}))
        url = aiviz_page.address(self.live, "Sampler", port)
        p.goto(url + "&view=map")
        p.locator('[data-tile="Bakery"]').wait_for()
        for name in ("Sampler", "Tickets"):
            tile = p.locator(f'[data-tile="{name}"]')
            self.assertTrue(tile.is_visible())
            self.assertEqual(tile.locator(".state").inner_text(), "reply queued")
        self.assertEqual(p.locator('[data-tile="Bakery"] .state').inner_text(), "needs you")
        self.assertFalse(p.locator('[data-tile="Timing"]').count())
        (self.live / "Timing" / "alive").touch()
        p.locator('[data-tile="Timing"]').wait_for()
        self.assertNotIn("Timing", p.evaluate("[...S.endedFold]"))
        self.assertEqual(p.evaluate("S.stage"), "Sampler")
        p.goto(aiviz_page.address(self.live, "Timing", port))
        p.locator('[data-stage="Sampler"] .queued').wait_for()
        self.assertFalse(self.posts)

    def test_failed_reply_keeps_draft_and_retries_once(self):
        self.start()
        p = self.page
        p.route("**/answer", lambda route: route.abort(), times=1)
        p.locator(".say input").fill("Check first")
        p.locator(".say input").press("Enter")
        p.locator("[data-retry]").wait_for()
        self.assertEqual(p.locator(".say input").input_value(), "Check first")
        p.locator("[data-retry]").click()
        p.get_by_text("Reply queued").wait_for()
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(self.posts[0], self.posts[1])

    def test_local_speech_is_a_draft_and_cancels_on_navigation(self):
        p = self.page
        p.add_init_script("""
            window.SpeechRecognition = class {
              get processLocally(){return true}
              set processLocally(value){window.localOnly = value}
              static async available(o){return o.processLocally ? 'available' : 'unavailable'}
              start(track){window.hear = words => {
                this.onresult({results:[[{transcript:"check"}]]});
                this.onresult({results:[[{transcript:words}]]});
                this.onend();
              }}
              abort(){}
            };
            window.stopped = 0;
            navigator.mediaDevices.getUserMedia = async () => ({
              getTracks:()=>[{stop(){window.stopped++}}], getAudioTracks:()=>[{}]
            });
        """)
        self.start()
        p.locator(".say input").fill("Please")
        p.locator("[data-listen]").click()
        p.wait_for_function("window.localOnly && !!window.hear")
        p.evaluate("hear('check beat two')")
        self.assertEqual(p.locator(".say input").input_value(), "Please check beat two")
        p.locator("[data-listen]").click()
        p.get_by_text("Listening on this device…").wait_for()
        p.locator('[data-stage="Tickets"]').click()
        p.locator(".trace").wait_for()
        p.evaluate("hear('too late')")
        self.assertEqual(p.evaluate("stopped"), 2)
        self.assertEqual(p.locator(".say input").input_value(), "")
        self.assertFalse(self.posts)

    def test_other_questions_keep_their_own_drafts_and_urgency(self):
        self.start()
        p = self.page
        other = {**sampler(), "question": "Another question?"}
        _, refused = aiviz_mcp.call("ask", other, live=self.live, name="Sampler", wait=0)
        self.assertFalse(refused)
        p.locator(".folded").wait_for()
        p.locator(".say input").fill("First draft")
        p.locator(".folded button").click()
        self.assertEqual(p.locator(".question").inner_text().split("?")[0], "Another question")
        self.assertEqual(p.locator(".say input").input_value(), "")
        p.locator(".say input").fill("Wait for me")
        p.locator(".say input").press("Enter")
        p.get_by_text("Reply queued").wait_for()
        self.assertEqual(p.locator(".say input").input_value(), "First draft")
        self.assertEqual(p.locator("#rail .row:has(.on) .pending").inner_text(), "1 choice waiting")

    def test_chat_dismiss_reopen_and_terminal_receipts_preserve_the_draft(self):
        self.start()
        p = self.page
        stage = self.live / "Sampler"
        ask, = aiviz_choices.listed(stage)
        p.locator('[data-option="One loop"]').click()
        p.locator(".say input").fill("Try the middle beat")
        self.assertTrue(aiviz_choices.continued(stage, "", "turn"))
        p.get_by_text("Discussing in chat", exact=False).wait_for()
        self.assertEqual(p.locator(".g-ghost,.pick,.pending:visible").filter(has_text="Sampler").count(), 0)
        self.assertFalse(p.locator(".pick").count())
        self.assertFalse(self.posts)
        p.locator("[data-resume]").click()
        self.assertEqual(p.locator(".say input").input_value(), "Try the middle beat")
        p.locator("[data-dismiss]").click()
        p.get_by_text("Dismissed", exact=False).wait_for()
        self.assertFalse(p.locator(".pick").count())
        self.assertTrue(aiviz_choices.resolve(stage, ask["id"], "withdrawn", "main", ""))
        p.locator(".reply-history summary").click()
        self.assertIn("Withdrawn", p.locator(".reply-history").inner_text())
        self.assertFalse(any(r.get("choice") for r in self.posts))

    def test_timeout_retry_and_a_lost_acknowledgement_are_idempotent(self):
        self.start()
        p = self.page
        stage = self.live / "Sampler"
        first, = aiviz_choices.listed(stage)
        aiviz_mcp.call("ask", {**sampler(), "replaces":first["id"], "wait":True}, live=self.live, name="Sampler", wait=0)
        p.get_by_text("Still open", exact=False).wait_for()
        def lost(route):
            sent = route.fetch()
            self.assertEqual(sent.status, 200)
            route.abort()
        p.route("**/answer", lost, times=1)
        p.locator(".pick").click()
        p.get_by_text("You chose At each hit", exact=False).wait_for()
        p.wait_for_function("!document.querySelector('[data-retry]')")
        self.assertEqual(len(self.posts), 1)
        q, = aiviz_choices.listed(stage)
        self.assertEqual(len(q["messages"]), 1)
        self.assertTrue(aiviz_choices.submit(stage,self.posts[0]))
        file, = (stage/"asks").glob("*.json")
        self.assertEqual(len(aiviz_choices.hand(stage,file,waiting=False)[1]),1)
        self.assertEqual(aiviz_choices.hand(stage,file,waiting=False)[1],[])

    def test_disconnect_keeps_draft_and_recovers_while_history_is_open(self):
        self.start()
        p = self.page
        p.locator(".say input").fill("Draft survives")
        p.locator("#history").click()
        p.locator("#previous").click()
        pos = p.locator("#scrub").input_value()
        p.route("**/api/proof?*",lambda route:route.abort())
        p.locator("#connection").get_by_text("Reconnecting", exact=False).wait_for()
        aiviz_mcp.call("update",dict(id="loop",note="Recovered"), live=self.live, name="Sampler")
        p.unroute("**/api/proof?*")
        p.evaluate("window.dispatchEvent(new Event('online'))")
        p.wait_for_function("!document.querySelector('#connection').textContent")
        self.assertEqual(p.locator("#scrub").input_value(),pos)
        p.locator("#live").click()
        p.get_by_text("Recovered").wait_for()
        self.assertEqual(p.locator(".say input").input_value(),"Draft survives")
        self.assertEqual(p.evaluate("S.events.filter(e=>e.kind==='picture'&&e.view.parts[0].note==='Recovered').length"),1)
        self.assertFalse(self.posts)

    def test_real_journal_reconnect_retries_a_broken_stream_without_dropping_the_map(self):
        self.start()
        p = self.page
        p.route("**/journal?*",lambda route:route.abort())
        aiviz_mcp.call("update",dict(id="loop",note="First"), live=self.live, name="Sampler")
        p.get_by_text("Reconnecting to live events…").wait_for()
        self.assertTrue(p.locator(".pick").is_visible())
        p.unroute("**/journal?*")
        aiviz_mcp.call("update",dict(id="loop",note="Reconnected"), live=self.live, name="Sampler")
        p.get_by_text("Reconnected").wait_for()
        self.assertFalse(p.locator("#connection").is_visible())
        self.assertEqual(p.evaluate("S.events.length"),len(aiviz_stage.journal(self.live/"Sampler")))

    def test_reply_after_mcp_timeout_and_exit_reaches_the_next_hook_once(self):
        port = self.serve()
        session = "mix-fixture"
        env = dict(os.environ, AIVIZ_PORT=str(port), AIVIZ_LIVE=str(self.live), AIVIZ_NAME="Timing",
                   AIVIZ_OPEN="0", CLAUDE_CODE_SESSION_ID=session, AIVIZ_WAIT="0.15")
        full = env.pop("AIVIZ_TEST_DEFAULT_WAIT", "") == "1"
        if full:
            env.pop("AIVIZ_WAIT")
        options = [dict(label=label, why=why, parts=[dict(id="fx")]) for label, why in
                   (("Wet", "Keep the room sound"), ("Dry", "Hear the original"))]
        question = dict(part="fx", question="Keep the reverb?", recommend="Wet", options=options)
        request = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name="ask", arguments=question))
        with subprocess.Popen([sys.executable, aiviz_mcp.__file__], env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            answers = queue.Queue()
            threading.Thread(target=lambda: answers.put(process.stdout.readline()), daemon=True).start()
            started = time.monotonic()
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            response = json.loads(answers.get(timeout=35 if full else 5))["result"]
            self.assertFalse(response["isError"])
            self.assertIn("No answer yet", response["content"][0]["text"])
            self.assertGreaterEqual(time.monotonic() - started, 25 if full else 0.15)
            _, errors = process.communicate(timeout=4)
            self.assertEqual(process.returncode, 0, errors)

        p = self.page
        p.goto(aiviz_page.address(self.live, "Timing", port))
        p.get_by_text("Still open", exact=False).wait_for()
        p.locator('[data-option="Dry"]').click()
        p.locator(".pick").click()
        p.get_by_text("Queued for the next agent action", exact=False).wait_for()
        os.utime(self.live / "Timing" / "alive", (1, 1))
        p.get_by_text("Resume this session in chat", exact=False).wait_for()

        def prompt(turn):
            hook = Path(aiviz_mcp.__file__).with_name("aiviz_hook.py")
            body = dict(cwd=str(self.live), session_id=session, turn_id=turn, prompt="Continue")
            return subprocess.run([sys.executable, str(hook), "prompt"], input=json.dumps(body),
                                  env=env, text=True, capture_output=True, check=True, timeout=4).stdout
        self.assertIn("Dry", json.loads(prompt("one"))["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(prompt("two"), "")
        p.locator(".reply-history summary").click()
        p.get_by_text("Handed to the agent", exact=False).wait_for()
        self.assertEqual(len(self.posts), 1)

    def test_native_view_bootstraps_without_stage_and_recovers_a_missed_read(self):
        port = self.serve()
        p = self.page
        p.add_init_script("""window.AivizApp={ready(){},part(){},closePart(){},focus(){}};
            Object.defineProperty(AbortSignal,'timeout',{value:undefined});""")
        p.goto(f"http://127.0.0.1:{port}/#view=map")
        reads = []
        p.on("request", lambda r: reads.append(r.url) if "/journal?" in r.url else None)
        p.evaluate("key=>aiviz.start({view:'map',key})", aiviz_stage.key(self.live))
        p.locator("#map .part").first.wait_for(state="attached")
        p.wait_for_function("!busy && !reading")
        self.assertTrue(reads)
        self.assertFalse(any("wait=" in url for url in reads))
        self.assertNotIn("key=", p.url)
        current = p.evaluate("S.stage")
        before = p.evaluate("S.events.length")
        aiviz_stage.record(self.live/current, dict(kind="idle", who="main"))
        p.route("**/api/proof?*", lambda route: route.abort(), times=1)
        p.evaluate("pull()")
        p.wait_for_function(f"S.events.length === {before + 1} && !S.streamDown")
        self.assertEqual(p.evaluate("S.stage"), current)
        self.assertFalse(self.posts)

    def test_native_key_change_and_build_mismatch_retain_an_unsent_draft(self):
        port = self.serve()
        p = self.page
        p.add_init_script("window.AivizApp={ready(){},preview(){}}")
        p.goto(f"http://127.0.0.1:{port}/#view=choice")
        self.server.version = "0.0.1"
        p.evaluate("key=>aiviz.start({view:'choice',stage:'Sampler',key})", aiviz_stage.key(self.live))
        p.locator(".say input").fill("Check the middle beat")
        p.wait_for_function("!busy && !reading")
        self.assertIn("Server v0.0.1", p.locator("#versions").text_content())
        self.server.version = aiviz_stage.VERSION
        new_key = aiviz_stage.renew(self.live)
        p.evaluate("aiviz.changed('next')")
        p.wait_for_function("S.locked && !busy && !reading")
        self.assertFalse(p.locator(".say input").is_visible())
        p.evaluate("key=>aiviz.rekey(key)", new_key)
        p.locator(".say input").wait_for()
        self.assertEqual(p.locator(".say input").input_value(), "Check the middle beat")
        self.assertEqual(p.locator("#versions").text_content(), "")
        self.assertFalse(self.posts)

    def test_costs_are_on_demand_and_distinguish_hook_and_page(self):
        requested = []
        self.page.on("request",lambda r: requested.append(r.method) if "/usage" in r.url else None)
        self.start()
        p = self.page
        self.assertFalse(requested)
        p.locator("#cost").click()
        p.locator("#usage .sources").wait_for()
        self.assertIn("Last hook unknown",p.locator("#usage").inner_text())
        self.assertIn("Last tool v",p.locator("#usage").inner_text())
        self.assertIn("67%",p.locator("#usage").inner_text())
        p.locator("#usage summary").click()
        self.assertIn("update",p.locator("#usage").inner_text())
        p.locator("#cost").click()
        self.assertFalse(p.locator("#usage").is_visible())
        self.assertTrue(requested)

    def test_choice_window_requires_selection_and_does_not_infer_approval(self):
        self.start("&view=choice")
        p = self.page
        self.assertFalse(p.locator(".pick").is_visible())
        p.locator('[data-option="One loop"]').click()
        self.assertTrue(p.locator(".pick").is_visible())
        p.locator('[data-option="One loop"]').click()
        self.assertFalse(p.locator(".pick").is_visible())
        self.assertFalse(self.posts)

    def test_evidence_on_map_and_simple_paths(self):
        self.start()
        p = self.page
        self.assertEqual(p.evaluate("caseValue('read -> import -> <view>').includes('&lt;view&gt;')"), True)
        self.assertNotIn("pathway", p.evaluate("caseValue('a -> b\\nc')"))
        trace = {"type": "trace", "steps": [["A", "1", "ok"], ["B", "<unknown>", "unknown"]]}
        _, refused = aiviz_mcp.call("update", {"id": "pads", "result": trace}, live=self.live, name="Sampler")
        self.assertFalse(refused)
        p.locator(".part .gap").wait_for()
        self.assertIn("Unverified", p.locator(".part .gap").inner_text())
        p.locator(".part .gap").click()
        self.assertIn("<unknown>", p.locator("#panel .trace").inner_text())

    def test_standalone_part_window_shows_local_evidence_and_no_dead_scrubber(self):
        self.start("&view=part&part=fx", "Timing", "#panel .measure")
        p = self.page
        self.assertIn("-40%", p.locator("#panel").inner_text())
        self.assertEqual(p.locator("#panel .fox, #panel [data-at]").count(), 0)
        self.assertFalse(p.locator("#replay").is_visible())
        self.assertFalse(p.locator("#spot").is_visible())

    def test_selecting_a_part_never_duplicates_the_primary_result(self):
        self.start(stage="Timing", ready="#spot .measure")
        p = self.page
        p.locator('#map [data-id="fx"]').first.click()
        self.assertEqual(p.locator(".measure").count(), 1)
        self.assertEqual(p.locator("#panel .fox").count(), 0)
        p.locator("#overview").click()
        p.locator('#map [data-id="fx"]').first.click()
        p.locator("#panel .measure").wait_for()
        p.locator("#panel .trend button").first.click()
        self.assertTrue(p.locator("#replay").is_visible())
        self.assertEqual(p.locator("#scrub").input_value(), "2")

    def test_app_map_keeps_inner_map_target_clear_when_fitted(self):
        p = self.page
        p.emulate_media(reduced_motion="reduce")
        aiviz_mcp.call("show", dict(title="Store", parts=[
            dict(id="cart", label="Cart", to=["total"]), dict(id="tax", label="Tax", to=["total"]),
            dict(id="total", label="Total", to=["pay"]), dict(id="pay", label="Payment"),
        ]), live=self.live, name="Shop")
        aiviz_mcp.call("show", dict(inside="cart", title="Cart details",
                                    parts=[dict(id="price", label="Price")]), live=self.live, name="Shop")
        p.add_init_script("window.AivizApp={ready(){},part(){},closePart(){},focus(){}}")
        p.goto(f"http://127.0.0.1:{self.serve()}/#view=map")
        p.evaluate("key => aiviz.start({view:'map', stage:'Shop', key})", aiviz_stage.key(self.live))
        target = p.locator('[data-into="cart"]')
        target.wait_for()
        for width, height, scale in [(859, 515, .98), (859, 270, .6), (1024, 650, 1), (520, 300, .6)]:
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=height))
                p.wait_for_function("scale => Math.abs(S.geo.scale - scale) < .01", arg=scale)
                box = target.bounding_box()
                self.assertGreaterEqual(min(box["width"], box["height"]), 48)
                label = p.locator('[data-id="cart"] .label').bounding_box()
                self.assertGreaterEqual(box["y"], label["y"] + label["height"])
                self.assertLessEqual(box["y"] + box["height"], p.locator('[data-id="tax"]').bounding_box()["y"])
        p.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] - 2)
        p.wait_for_selector('.part[data-id="price"]')

    def start_map_host(self):
        p = self.page
        p.emulate_media(reduced_motion="reduce")
        p.set_viewport_size(dict(width=859, height=515))
        p.add_init_script("""window.updates = []; window.opened = [];
            window.AivizApp = {ready(){}, part(...args){opened.push(args)}, closePart(){}, focus(){},
              navigation(json){updates.push(JSON.parse(json))}}""")
        p.goto(f"http://127.0.0.1:{self.serve()}/#view=map")
        self.assertIsNone(p.evaluate("aiviz.navigation()"))
        self.assertFalse(p.evaluate("aiviz.navigate({action:'in'})"))
        p.evaluate("key => aiviz.start({view:'map', stage:'Routing', key})", aiviz_stage.key(self.live))
        p.wait_for_function("updates.at(-1)?.stage === 'Routing' && !reading && !busy")
        return p

    def test_map_host_focus_back_and_stale_commands(self):
        p = self.start_map_host()
        self.assertTrue(p.locator("#focusbtn").is_disabled())
        p.locator('.part[data-id="wet"]').click()
        self.assertEqual(p.evaluate("opened"), [["Routing", "", "wet"]])
        p.locator("#focusbtn").click()
        state = p.evaluate("aiviz.navigation()")
        self.assertGreater(state["zoom"], 1)
        self.assertFalse(state["following"])
        box = p.locator('.part[data-id="wet"]').bounding_box()
        for axis, origin, size in (("x", "left", "width"), ("y", "top", "height")):
            self.assertAlmostEqual(box[axis]+box[size]/2, state[origin]+state[size]/2, delta=1)
        p.locator('#map [data-into="wet"]').click()
        p.wait_for_function("updates.at(-1)?.inside === 'wet'")
        self.assertEqual(p.evaluate("aiviz.navigation().zoom"), 1)
        self.assertFalse(p.evaluate("aiviz.navigate({action:'in', inside:''})"))
        p.locator('[data-zoom="in"]').click()
        self.assertEqual(p.evaluate("aiviz.navigation().zoom"), 1.25)
        p.get_by_role("button", name="Back to the map").click()
        self.assertEqual(p.evaluate("keys => keys.map(k => aiviz.navigation()[k])", ["zoom","x","y"]),
                         [state[k] for k in ("zoom","x","y")])
        self.assertTrue(p.evaluate("aiviz.navigate({action:'enter', part:'wet'})"))
        self.assertTrue(p.evaluate("aiviz.navigate({action:'back'})"))
        for command in ("bad json", {"action":"in","stage":"other"}, {"action":"focus","part":"unknown"},
                        {"action":"enter","part":"out"}, {"action":"back"}, {"action":"zoom","factor":-1},
                        {"action":"zoom","factor":1.2,"x":2}, {"action":"pan","dx":"no"}, {"action":"bogus"}):
            self.assertFalse(p.evaluate("cmd => aiviz.navigate(cmd)", command))
        p.evaluate("aiviz.start({view:'part', key:S.key, stage:'Routing', part:'wet'})")
        p.wait_for_function("updates.at(-1) === null")
        self.assertFalse(p.evaluate("aiviz.navigate({action:'fit'})"))
        self.assertFalse(p.locator("#nav").is_visible())
        self.assertFalse(self.posts)

    def test_map_host_zoom_pan_and_follow_during_live_changes(self):
        p = self.start_map_host()
        p.locator('[data-zoom="in"]').click()
        self.assertEqual(p.locator("#zoomlevel").inner_text(), "125%")
        p.locator('[data-zoom="out"]').click()
        self.assertEqual(p.evaluate("aiviz.navigation().zoom"), 1)
        p.evaluate("aiviz.navigate({action:'zoom',factor:1.01})")
        self.assertAlmostEqual(p.evaluate("aiviz.navigation().zoom"), 1.01)
        p.evaluate("aiviz.navigate({action:'fit'})")
        anchor = """() => {
            const r = $('map').getBoundingClientRect(), m = $('fit').getBoundingClientRect();
            return (r.left + r.width * .25 - m.left) / m.width;
        }"""
        before = p.evaluate(anchor)
        self.assertTrue(p.evaluate("aiviz.navigate(JSON.stringify({action:'zoom',factor:2,x:.25,y:.5}))"))
        self.assertAlmostEqual(p.evaluate(anchor), before, delta=.001)
        start = p.evaluate("aiviz.navigation()")
        p.mouse.move(start["left"]+250, start["top"]+110)
        p.mouse.down()
        p.mouse.move(start["left"]+180, start["top"]+90, steps=5)
        p.mouse.up()
        self.assertEqual(p.evaluate("opened"), [])
        self.assertAlmostEqual(p.evaluate("aiviz.navigation().x"), start["x"]-70, delta=1)
        self.assertTrue(p.evaluate("aiviz.navigate({action:'pan',dx:70,dy:20})"))
        self.assertAlmostEqual(p.evaluate("aiviz.navigation().x"), start["x"], delta=1)
        p.evaluate("aiviz.navigate({action:'zoom',factor:5})")
        self.assertEqual(p.evaluate("aiviz.navigation().zoom"), 3)
        self.assertEqual(p.evaluate("aiviz.navigation().inside"), "")
        p.evaluate("aiviz.navigate({action:'focus',part:'in'})")
        x = p.evaluate("aiviz.navigation().x")
        aiviz_stage.record(self.live/"Routing",dict(kind="focus",who="main",part="out",tool="Read"))
        p.evaluate("aiviz.changed('next')")
        p.wait_for_function("updates.at(-1)?.active === 'out'")
        self.assertEqual(p.evaluate("aiviz.navigation().x"), x)
        p.locator("#followbtn").click()
        p.wait_for_function("updates.at(-1).following")
        self.assertLess(p.evaluate("aiviz.navigation().x"), x)
        p.locator("#zoomlevel").click()
        self.assertEqual(p.evaluate("keys => keys.map(k => aiviz.navigation()[k])", ["zoom","x","y"]), [1,0,0])
        p.keyboard.press("+")
        self.assertFalse(p.evaluate("aiviz.navigation().following"))
        self.assertTrue(p.evaluate("aiviz.navigate({action:'follow',enabled:true})"))
        self.assertEqual(p.locator("#followbtn").get_attribute("aria-pressed"), "true")
        self.assertFalse(self.posts)

    def test_embedded_map_gestures_and_controls_at_narrow_widths(self):
        p = self.page
        self.start("&view=map", stage="Routing", ready='[data-into="wet"]')
        for width, height in ((859,515),(390,680),(320,560)):
            p.set_viewport_size(dict(width=width, height=height))
            p.evaluate("render()")
            self.assertTrue(p.evaluate("""() => {
                const map = $('map').getBoundingClientRect(), nav = $('nav').getBoundingClientRect();
                return document.body.scrollWidth <= innerWidth && nav.bottom <= map.top &&
                  map.bottom <= $('tiles').getBoundingClientRect().top &&
                  [...$('zoombar').children].every(b => b.offsetWidth >= 48 && b.offsetHeight >= 48);
            }"""), width)
        p.evaluate("""() => {
          const fire = (type,id,x) => $('map').dispatchEvent(new PointerEvent(type, {
              pointerId:id, pointerType:'touch', clientX:x, clientY:200, bubbles:true}));
          fire('pointerdown',1,120); fire('pointerdown',2,160); fire('pointermove',2,240);
          fire('pointerup',2,240); fire('pointermove',1,115); fire('pointerup',1,115);
        }""")
        self.assertEqual(p.evaluate("aiviz.navigation().zoom"), 3)
        self.assertEqual(p.evaluate("aiviz.navigation().inside"), "")
        self.assertFalse(p.evaluate("aiviz.navigation().following"))
        p.keyboard.press("0")
        self.assertEqual(p.locator("#zoomlevel").inner_text(), "Fit")


    def test_map_controls_leave_cards_clear_and_keep_zoom_separate_from_focus(self):
        self.start(stage="Timing", ready=".measure")
        p = self.page
        p.locator("#hold").click()
        for width in (320, 760, 1200):
            p.set_viewport_size({"width":width, "height":760})
            p.evaluate("render()")
            for zoom in ("fit", "in"):
                p.locator(f'[data-zoom="{zoom}"]').click()
                self.assertTrue(p.evaluate("""() => {
                  const map = $('map').getBoundingClientRect(), nav = $('nav').getBoundingClientRect();
                  return map.bottom <= nav.top && nav.right <= innerWidth && document.body.scrollWidth <= innerWidth;
                }"""), (width,zoom))
            self.assertEqual(p.locator("#zoomlevel").inner_text(), "125%")
            self.assertEqual(p.locator("#followbtn").get_attribute("aria-pressed"), "false")
            p.keyboard.press("f")
            self.assertEqual(p.locator("#followbtn").get_attribute("aria-pressed"), "true")
            self.assertEqual(p.locator("#hold").get_attribute("aria-pressed"), "true")
            self.assertIn("-40%", p.locator("#spot").inner_text())
        self.assertFalse(self.posts)

    def test_earlier_maps_restore_live_pin_zoom_and_keep_receiving_events(self):
        self.start(stage="Routing", ready=".routes")
        p = self.page
        p.emulate_media(reduced_motion="reduce")
        toggle = p.locator("[data-map-history]")
        self.assertEqual(p.locator("#rail [data-tab]").count(), 1)
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        self.assertEqual(toggle.locator(".map-count").inner_text(), "1")
        toggle.press("Enter")
        self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
        self.assertTrue(toggle.evaluate("el => document.activeElement === el"))
        self.assertIsNone(p.evaluate("S.cursor"))
        self.assertFalse(p.is_visible("#replay"))
        self.assertEqual(p.locator("#rail [data-tab]").count(), 2)
        self.assertTrue(p.locator("#rail .maps .live").evaluate("""dot =>
            dot.getBoundingClientRect().right <= dot.parentElement.getBoundingClientRect().right"""))
        p.locator('.part[data-id="wet"]').click()
        p.locator("#hold").click()
        p.locator('[data-zoom="in"]').click()
        p.locator('[data-tab="0"]').click()
        self.assertIn("Dry path", p.locator("#past").inner_text())
        self.assertFalse(p.locator("#replay").is_visible())
        self.assertEqual(p.locator("#zoomlevel").inner_text(), "100%")
        self.assertEqual(p.locator(".part").count(), 2)
        previous = p.evaluate("S.events.length")
        aiviz_mcp.call("update",dict(id="wet",note="Updated hall"),live=self.live,name="Routing")
        p.wait_for_function("n => S.events.length>n",arg=previous)
        p.locator("#history").click()
        self.assertEqual(p.locator("#scrub").input_value(),"1")
        p.locator("#past [data-live]").click()
        self.assertFalse(p.locator("#replay").is_visible())
        self.assertEqual(p.evaluate("[S.cursor,S.lens,S.subject]"), [None,"pin","wet"])
        self.assertEqual(p.locator("#zoomlevel").inner_text(), "125%")
        self.assertIn("Updated hall", p.locator("#map").inner_text())
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        toggle.click()
        p.locator('[data-tab="0"]').click()
        p.keyboard.press("Escape")
        self.assertEqual(p.evaluate("[S.cursor,S.lens,S.subject]"), [None,"pin","wet"])

    def test_map_history_follows_new_titles_without_interrupting_navigation(self):
        self.start(stage="Routing", ready=".routes")
        p = self.page
        toggle = p.locator("[data-map-history]")
        earlier = p.locator("#earlierMaps [data-tab]")
        def draw(title):
            count = p.evaluate("S.maps.length")
            _, refused = aiviz_mcp.call("show", dict(title=title, parts=[{"id":"cart", "label":"Cart"}]),
                                         live=self.live, name="Routing")
            self.assertFalse(refused)
            p.wait_for_function("n => S.maps.length > n", arg=count)
        draw("Third map")
        self.assertEqual(earlier.count(), 0)
        self.assertEqual(toggle.locator(".map-count").inner_text(), "2")
        toggle.click()
        self.assertIn("Dry path", earlier.last.inner_text())
        p.keyboard.press("Escape")
        self.assertEqual(earlier.count(), 0)
        toggle.click()
        earlier.last.click()
        self.assertIn("Dry path", p.inner_text("#past"))
        draw("Fourth map")
        self.assertEqual(earlier.first.inner_text(), "Third map")
        self.assertIn("Dry path", p.inner_text("#past"))
        toggle.click()
        self.assertEqual(earlier.count(), 0)
        self.assertIn("Dry path", p.inner_text("#past"))
        p.locator("#rail .live-label").click()
        self.assertIsNone(p.evaluate("S.cursor"))
        self.assertEqual(p.inner_text("#title"), "Fourth map")
        self.assertEqual(earlier.count(), 0)
        toggle.click()
        p.locator('[data-stage="Workers"]').click()
        p.locator(".lane").first.wait_for()
        self.assertEqual(toggle.count(), 0)
        p.locator('[data-stage="Routing"]').click()
        toggle.wait_for()
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        self.assertFalse(self.posts)

    def test_phone_keeps_the_current_session_and_its_maps_in_reach(self):
        p = self.page
        p.set_viewport_size(dict(width=320, height=760))
        self.start(stage="Routing", ready=".routes")
        visible = """e => {
            const r = e.getBoundingClientRect();
            return r.height > 0 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight;
        }"""
        for width in (320, 700, 780, 360):
            p.set_viewport_size(dict(width=width, height=760))
            p.evaluate("render()")
            self.assertEqual(p.locator("#rail [data-tab]").count(), 1)
            p.locator("[data-map-history]").click()
            self.assertEqual(p.locator("#rail [data-tab]").count(), 2)
            for selector in ('[data-stage="Routing"]', '[data-tab="0"]', '[data-tab="1"]'):
                self.assertTrue(p.locator(selector).evaluate(visible), (width, selector))
            p.locator('[data-tab="0"]').click()
            self.assertIn("Dry path", p.locator("#past").inner_text())
            p.locator("#past [data-live]").click()
            self.assertTrue(p.locator(".routes").is_visible())
            self.assertTrue(p.evaluate("document.body.scrollWidth <= innerWidth"))
        p.locator('[data-stage="Workers"]').click()
        p.locator(".lane").first.wait_for()
        self.assertEqual(p.locator("[data-tab]").count(), 0)
        self.assertFalse(self.posts)

    def test_nested_map_back_and_interrupted_zoom_are_session_scoped(self):
        self.start("&inside=wet", stage="Routing", ready='.part[data-id="delay"]')
        p = self.page
        p.locator("#title .crumb").click()
        p.locator(".routes").wait_for()
        self.assertFalse(p.evaluate("!!named('inside')"))
        p.locator('.part[data-id="wet"]').dblclick()
        p.locator('.part[data-id="delay"]').wait_for()
        self.assertEqual(p.evaluate("named('inside')"), "wet")
        p.go_back()
        p.locator(".routes").wait_for()
        p.evaluate("""() => {
            document.querySelector('#map [data-into="wet"]').click();
            document.querySelector('[data-stage="Timing"]').click();
        }""")
        p.locator("#spot .measure").wait_for()
        p.wait_for_timeout(350)
        self.assertEqual(p.evaluate("[S.stage,S.inside,named('inside')]"), ["Timing","",""])
        self.assertFalse(self.posts)

    def test_routes_keep_branch_arrows_clear_of_unrelated_cards(self):
        file = self.live / "review.html"
        file.write_text(export())
        p = self.page
        p.emulate_media(reduced_motion="reduce")
        p.goto(file.as_uri() + "#stage=Routing")
        crossings = """() => {
         const cards = [...document.querySelectorAll('.part:not(.hide)')].map(el=>[el.dataset.id,el.getBoundingClientRect()]);
         const hits = new Set();
         for (const edge of document.querySelectorAll('.links path[data-from]:not(.hide)')) {
          const m=edge.getScreenCTM(), len=edge.getTotalLength();
          for (let i=0; i<len; i+=4) {
           const p=edge.getPointAtLength(i).matrixTransform(m);
           for (const [id,c] of cards) if (id!==edge.dataset.from && id!==edge.dataset.to
             && p.x>c.left+1 && p.x<c.right-1 && p.y>c.top+1 && p.y<c.bottom-1)
               hits.add([edge.dataset.from,edge.dataset.to,id].join('/'));
          }
         }
         return [...hits];
        }"""
        for width in (320, 390, 490, 600, 760, 920, 1024, 1200, 1380):
            p.set_viewport_size({"width": width, "height": 720})
            p.evaluate("render()")
            self.assertEqual(p.locator(".links .fresh").count(), 5)
            self.assertEqual(p.evaluate(crossings), [], width)
            self.assertTrue(p.evaluate("""() => {
              const enter = document.querySelector('[data-into="wet"]').getBoundingClientRect();
              return enter.bottom <= $('map').getBoundingClientRect().bottom + 1;
            }"""), width)
            if width <= 390:
                dry = p.locator('.part[data-id="dry"]').bounding_box()
                wet = p.locator('.part[data-id="wet"]').bounding_box()
                self.assertEqual(dry["y"], wet["y"])
                self.assertLess(dry["x"] + dry["width"], wet["x"])
            p.locator('[data-mode="before"]').click()
            self.assertEqual(p.locator(".links .former").count(), 1)
            self.assertFalse(p.locator('#map [data-into="wet"]').is_visible())
            self.assertEqual(p.evaluate(crossings), [], width)
            p.locator('[data-mode="now"]').click()
        p.set_viewport_size({"width": 360, "height": 720})
        p.evaluate("""() => {
          const parts = S.fold.maps[''].parts;
          parts.push({id:'echo',label:'Echo',plan:'new',to:['out']});
          parts.find(p=>p.id==='send').to.push('echo');
          render();
        }""")
        self.assertEqual(p.locator(".links .fresh").count(), 7)
        self.assertEqual(p.evaluate(crossings), [])

    def test_every_evidence_rule_and_agent_format_works_from_the_map_list(self):
        automatic = {
            "check": ".check-outcome .ok", "failure": ".check-outcome .no", "edit": ".patch",
            "sections": ".outline", "batch": ".batch", "metric": ".measure",
            "comparison": ".trend", "progress": "progress", "links": ".routes",
            "running": ".lane", "parallel": ".lane + .lane", "retest": ".trail",
        }
        agent = {
            "case": ".case", "same": ".row .ok", "number": ".bar", "table": "td s", "snippet": "pre .add",
            "chart": "svg", "preview": "iframe", "trace": ".trace .fail", "pictures": ".pics.matched",
            "timeline": ".timeline",
        }
        self.assertEqual(set(agent), set(aiviz_mcp.DISPLAYS))
        file = self.live / "views.html"
        file.write_text(export(gallery=True))
        p = self.page
        requests = []
        p.on("request", lambda r: requests.append(r.method) if r.url.startswith("http") else None)
        p.goto(file.as_uri())
        for width in (1200, 320):
            p.set_viewport_size(dict(width=width, height=760))
            for stage, cases in (("Automatic", automatic), ("Agent", agent)):
                p.locator(f'[data-stage="{stage}"]').click()
                self.assertEqual(p.locator("[data-tab]").count(), 1)
                p.locator("[data-map-history]").click()
                self.assertEqual(p.locator("[data-tab]").count(), len(cases))
                for i, (kind, selector) in enumerate(cases.items()):
                    with self.subTest(width=width, kind=kind):
                        p.locator(f'[data-tab="{i}"]').click()
                        self.assertEqual(p.locator("#spot").get_attribute("data-kind"),
                                         kind if stage == "Automatic" else "result")
                        p.locator("#spot .evidence " + selector).first.wait_for()
                        self.assertTrue(p.evaluate("document.body.scrollWidth <= innerWidth"))
                        self.assertEqual(p.locator("#rail .maps [aria-current=true]").get_attribute("data-tab"), str(i))
                        if kind == "preview":
                            button = p.frame_locator("#spot iframe").locator("button")
                            button.click()
                            self.assertEqual(button.inner_text(), "Unmute")
                        if kind == "timeline":
                            p.locator('#spot [data-interval="1"]').click()
                            self.assertIn("Slice 2, 3, 4", p.locator("#spot .readout").inner_text())
        self.assertFalse(requests)

    def test_synthetic_outcomes_are_interactive_and_fit_on_a_phone(self):
        file = self.live / "review.html"
        file.write_text(export())
        p = self.page
        requests = []
        p.on("request", lambda r: requests.append(r.method) if r.url.startswith("http") else None)
        p.set_viewport_size(dict(width=360,height=800))
        p.goto(file.as_uri())
        p.locator("#chat").click()
        self.assertFalse(p.locator(".pick").count())
        p.locator(".reply-history summary").click()
        p.get_by_text("Discussing in chat").wait_for()
        p.locator("[data-resume]").click()
        self.assertTrue(p.locator(".pick").is_visible())
        for stage,kind in (("Timing","comparison"),("Recovery","retest"),("Limiter","result"),
                           ("Guide","sections"),("Routing","links"),("Workers","parallel"),("Import","progress")):
            p.locator(f'[data-stage="{stage}"]').click()
            p.locator(f'#spot[data-kind="{kind}"]').wait_for()
            self.assertTrue(p.evaluate("document.body.scrollWidth<=innerWidth"),stage)
            if stage=="Limiter":
                p.locator(".wipe input").wait_for(state="attached")
                p.locator(".wipe input").focus()
                p.keyboard.press("Home")
                self.assertEqual(p.locator(".pics.matched").evaluate("e=>e.style.getPropertyValue('--split')"),"0%")
            if stage=="Timing":
                self.assertIn("-40%",p.locator("#spot").inner_text())
                p.locator(".trend button").first.click()
                self.assertEqual(p.locator("#scrub").input_value(),"2")
                self.assertNotIn("-40%",p.locator("#spot").inner_text())
                p.locator("#live").click()
                p.locator("#cost").click()
                self.assertIn("100%",p.locator("#usage").inner_text())
            if stage=="Recovery":
                p.locator(".checkpoint").nth(1).click()
                self.assertIn("Needs recheck",p.locator("#spot").inner_text())
                self.assertEqual(p.locator("#scrub").input_value(),"3")
                p.locator("#previous").click()
                self.assertIn("Check failed",p.locator("#spot").inner_text())
                p.locator("#live").click()
            if stage=="Routing":
                self.assertIn("5 links",p.locator(".routes").inner_text())
                p.locator('[data-mode="before"]').click()
                self.assertEqual(p.locator("path.former").count(),1)
                p.locator('[data-mode="now"]').click()
                self.assertEqual(p.locator("path.fresh").count(),5)
            if stage=="Workers":
                self.assertEqual(p.locator(".lane time").count(),3)
                bars = p.eval_on_selector_all(".lane [data-run]", "els => els.map(e=>getComputedStyle(e).backgroundColor)")
                chips = p.eval_on_selector_all(".who", "els => els.map(e=>getComputedStyle(e).backgroundColor)")
                self.assertEqual(len(set(bars)), 3)
                self.assertEqual(bars, chips)
                self.assertFalse(p.locator("#spot progress").count())
            if stage=="Import":
                self.assertEqual(p.locator("progress").get_attribute("value"),"420")
        self.assertFalse(requests)

    def test_pin_overview_and_follow_keep_the_question_available(self):
        self.start()
        p = self.page
        p.locator('[data-stage="Timing"]').click()
        p.locator(".measure").wait_for()
        p.locator("#hold").click()
        aiviz_mcp.call("update",dict(id="out",result=dict(type="case",out="Signal",**{"in":"a"})),self.live,"Timing")
        aiviz_mcp.call("ask",{**sampler(),"part":"out","options":[{k:v for k,v in o.items() if k!="parts"}
                             for o in sampler()["options"]]},self.live,"Timing",wait=0)
        p.locator(".folded").wait_for()
        self.assertIn("-40%",p.locator("#spot").inner_text())
        self.assertEqual(p.locator("#hold").get_attribute("aria-pressed"),"true")
        p.locator("#overview").click()
        self.assertFalse(p.locator("#spot").is_visible())
        self.assertFalse(p.locator(".pick").count())
        self.assertTrue(p.locator("#map").is_visible())
        p.locator("#watch").click()
        p.locator(".pick").wait_for()
        p.locator("[data-dismiss]").click()
        p.locator("#spot .case").wait_for()
        self.assertIn("Signal",p.locator("#spot").inner_text())

    def test_check_identity_edits_and_unrelated_activity(self):
        self.start()
        p = self.page
        p.locator('[data-stage="Recovery"]').click()
        p.locator('#spot[data-kind="retest"]').wait_for()
        def append(kind,part,t,**fields):
            aiviz_stage.record(self.live/"Recovery",dict(kind=kind,part=part,who="main",t=f"2099-01-01T00:{t}:00Z",**fields))
        append("proof","tax","00",what="tests",ok=False,line="Still failing",check="tax")
        append("proof","tax","00",what="tests",ok=True,line="Different subset",check="other")
        append("focus","bill","01",tool="Read")
        p.locator('#spot[data-kind="failure"]').wait_for()
        self.assertIn("Still failing",p.locator("#spot").inner_text())
        append("result","bill","02",result=dict(type="case",out="new charge",**{"in":"$3"}))
        p.locator("[data-alert]").wait_for()
        self.assertIn("new charge",p.locator("#spot").inner_text())
        p.locator("[data-alert]").click()
        self.assertIn("Still failing",p.locator("#spot").inner_text())
        append("write","tax","03",path="tax.py",added=3)
        append("proof","tax","04",what="tests",ok=True,line="Overlap",check="tax",started="2099-01-01T00:02:00Z")
        p.locator('#spot[data-kind="edit"]').wait_for()
        self.assertIn("Needs recheck",p.locator("#spot").inner_text())
        append("proof","tax","05",what="tests",ok=True,line="Current",check="tax",started="2099-01-01T00:04:00Z")
        p.locator('#spot[data-kind="retest"]').wait_for()
        self.assertIn("Current",p.locator("#spot").inner_text())

    def test_metric_identity_boundaries_and_unscoped_events(self):
        self.start()
        p = self.page
        p.locator('[data-stage="Timing"]').click()
        p.locator(".measure").wait_for()
        def sample(**fields):
            aiviz_stage.record(self.live/"Timing",{"kind":"metric","check":"room-48k","label":"latency",
                                                    "part":"fx","unit":"ms","value":1,**fields})
        for i,fields in enumerate(({"check":"other"},{"unit":"s"},{"label":"other"},{"part":"out"})):
            sample(value=i+1,**fields)
            p.wait_for_function(f"S.fold.automatic==={6+i}")
            self.assertEqual(p.locator("#spot").get_attribute("data-kind"),"metric")
        aiviz_stage.record(self.live/"Timing",dict(kind="proof",part=None,what="build",ok=False,line="Unscoped"))
        p.locator("#spot .checkpoint").wait_for()
        self.assertIn("Session",p.locator("#spot").inner_text())

    def test_readme_storefront_runs_the_same_code_it_shows(self):
        file = self.live / "cart.html"
        file.write_text(export(demo=True))
        page = self.page
        network = []
        page.on("request", lambda r: network.append(r.url) if r.url.startswith("http") else None)
        for width in (1110, 360):
            page.goto("about:blank")  # Start each width without the previous replay scroll position.
            page.set_viewport_size({"width": width, "height": 720})
            page.goto(file.as_uri())
            self.assertEqual(page.evaluate("Object.keys(cases)"), ["ClayLane"])
            self.assertFalse(page.locator("#chat").is_visible())
            cart = page.frame_locator("#spot iframe")
            cart.get_by_text("$48.00").wait_for()
            self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
            self.assertTrue(cart.locator("body").evaluate(
                "b => b.scrollWidth <= innerWidth && b.scrollHeight <= innerHeight"))
            # Replay the three cases behind the recorded test summary in both builds.
            for count, expected in [(0, 0), (1, 2400), (2, 4800)]:
                prices = cart.locator("body").evaluate("""(_, quantity) => {
                    const items = quantity ? [{price: 2400, quantity}] : [];
                    return [originalCart(items), fixedCart(items)];
                }""", count)
                self.assertEqual(prices, [2400 if count == 2 else expected, expected])
            for action, expected in [(None, "$48.00"), ("#more", "$72.00"),
                                     ("#less", "$48.00"), ("#less", "$24.00")]:
                if action:
                    cart.locator(action).click()
                self.assertEqual(cart.locator("#before").inner_text(), "$24.00")
                self.assertEqual(cart.locator("#after").inner_text(), expected)
            self.assertTrue(cart.locator("#less").is_disabled())
            page.locator('[data-id="cart"]').first.click()
            steps = page.locator("#panel .checkpoint")
            self.assertEqual(steps.locator("b").all_text_contents(),
                             ["1 failed · Two mugs", "cart.js", "3 passed"])
            steps.nth(1).click()
            self.assertIn("return item.price;", page.locator(".patch .del").inner_text())
            self.assertIn("return item.price * item.quantity;", page.locator(".patch .add").inner_text())
            page.locator("#previous").click()
            self.assertIn("Check failed", page.locator("#spot").inner_text())
            page.locator("#live").click()
            cart.get_by_text("$48.00").wait_for()
        self.assertFalse(network)

    def test_offline_examples_fit_and_do_not_call_a_server(self):
        page = self.live / "review.html"
        page.write_text(export())
        p = self.page
        network = []
        p.on("request", lambda r: network.append(r.method) if r.url.startswith("http") else None)
        p.set_viewport_size({"width": 360, "height": 800})
        p.goto(page.as_uri())
        p.locator('[data-interval="1"]').click()
        for name, shown in [("Sampler", ".readout"), ("Tickets", ".trace .fail"), ("Bakery", "td.differs")]:
            p.locator(f'[data-stage="{name}"]').click()
            p.locator(shown).first.wait_for()
            self.assertTrue(p.evaluate("document.body.scrollWidth <= innerWidth"))
            self.assertGreater(p.locator(".part").first.bounding_box()["width"], 185)
        p.locator(".pick").click()
        p.locator(".reply-history").wait_for()
        self.assertFalse(network)
