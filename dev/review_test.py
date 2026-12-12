"""Browser checks against isolated sessions. Requires Playwright and Chrome."""
import tempfile
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

from review import sampler, aiviz_choices, aiviz_mcp, aiviz_page, export, populate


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
        self.page.on("pageerror", lambda error: self.errors.append(error.message))
        self.posts = []
        self.page.on("request", lambda r: self.posts.append(r.post_data_json) if r.method == "POST" else None)

    def tearDown(self):
        self.assertFalse(self.errors)

    def start(self, view=""):
        populate(self.live)
        server = aiviz_page.serve(self.live, 0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = aiviz_page.address(self.live, "Sampler", server.server_address[1])
        self.page.goto(url + view)
        self.page.wait_for_selector(".timeline")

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
        self.assertIn("has not chosen", aiviz_mcp.choice_reply(replies))
        p.get_by_text("With agent").wait_for()
        p.reload()
        p.locator("[data-review]").click()
        p.locator('[data-option="One loop"]').click()
        p.locator(".pick").click()
        p.get_by_text("You chose One loop", exact=False).wait_for()
        self.assertEqual([x.get("choice") for x in self.posts], [None, "One loop"])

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
