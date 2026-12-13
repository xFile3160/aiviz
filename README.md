# aiviz

**See what your coding agent is changing, what worked and where it needs
a decision.** aiviz is a plugin for Claude Code and Codex. Its local
browser page follows the work as it happens.

## See the change

The drum sampler below has a problem. Its loudest peaks cross the two
guide lines. Drag the divider in **Limiter** to see which hits a limiter
catches. The map underneath shows where the limiter sits in the audio path.

![The same loop before and after limiting, split at a draggable divider](docs/images/limiter.png)

Try all ten fictional examples in one offline page. From a checkout run
the command below, then open `review.html` in a browser. The examples use
the plugin renderer with simulated replies. They need no coding assistant.

```bash
python3 dev/review.py review.html
```

## Make a decision

Select **Sampler** and tap **Beat 2**. Three slices overlap that beat.
Preview **On the beat** to move the cuts. The same input stays on screen
so you can see which pads would sound different.

![Beat 2 selected in the sampler with three affected parts highlighted](docs/images/sampler.png)

- **Preview** any option. The recommendation and reason stay visible.
  *Agent’s leaning* means the agent is already proceeding with that option.
  *Sketch* marks a proposed result.
- **Choose** sends your selection. To discuss it, type or dictate a draft
  where supported, review it and press the send arrow.
- **Reply in chat** in the demo simulates a new turn in your coding
  assistant. A single open question folds into recent decisions. You can
  reopen it. Only an explicit selection picks an option on the page.
  Several open questions stay visible until disambiguated.
- **Still open** means the agent’s wait ended. You can still reply.
  The next eligible hook in the same agent session picks up your answer.
  A reply cannot wake a stopped assistant. Resume that session in chat to
  deliver it. Find delivered replies under **Recent decisions**.

## How aiviz decides what to draw

**Follow outcomes** puts one decision or outcome above the map. File reads move the
agent markers without replacing that outcome. **Pin** holds a part steady.
**Overview** gives the space back to the map. The info icon explains
why aiviz chose a view.

For example, **Timing** shows the same reverb benchmark run five times.
The page compares the first and latest values, keeping the small regression
in the middle visible. Select a point to jump to its event.

![Five reverb measurements with latency falling from 12.5 to 7.5 milliseconds](docs/images/timing.png)

**Recovery** shows a failed test, an edit and a passing rerun together
only when the command, part and order of events match. Tap each step to
see the evidence at that moment. A different passing test cannot clear
a current failure.

![An unsuccessful rounding check, the tax edit and the passing rerun](docs/images/recovery.png)

The agent supplies names and relationships. Three layouts cover the
structure of the work. A **map** follows dependencies in Routing, a
**board** groups independent pieces by progress in Workers, and a
**story** shows findings in order in Guide.
Hooks attach edits, checks, measurements and agent activity. The agent can
also supply [ten types of result](docs/tools.md#results).

To inspect every case, generate the separate gallery and open `views.html`.
In **Automatic**, use the map list to try 12 situations the page recognizes
from recorded events and the agent’s map. **Agent** shows all 10 result
formats with supplied examples. The same visual can serve several
situations, such as a single check and a failed check.

```bash
python3 dev/review.py views.html --views
```

| What you want to understand | What the page can show |
| --- | --- |
| What does this input do? | A case with the previous and current output |
| What overlaps? | A timeline with selectable intervals and exact intersections |
| How far did this get? | A trace of verified, failed and unverified steps |
| What changed in the design? | Added and removed links, or the parts affected by an option |
| What changed in the files? | A short diff, changed headings or a batch of generated files |
| Are we making progress? | Elapsed time by agent, or a reported count with a real total |
| What differs between options? | A table, highlighted code, measurements or a chart |
| How does it look? | A before/after slider for matching images or a sandboxed preview |
| Did a refactor preserve behavior? | An unchanged result backed by current passing tests |

## Review the work

Open **Routing**. In the session list, choose **Audio · Dry path** to
see the original signal route. Use **Back to live** to return to
the proposed parallel bus. Open **Hall reverb** to inspect its own map.
Drag to pan, use `+` or `-` to zoom, and press `0` to fit the map.

In **Workers**, the elapsed-time bars match the agents’ colours on the
board. The arrow below the map or `F` toggles whether the map follows a
moving agent. You can keep a result pinned while the map moves.

The **history clock** reveals the event bar. Jump to a check, step through
edits or play from the beginning. The sampler history shows a missed drum
hit, the one-line fix and a passing check. Choose **Back to live**, the
broadcast icon or Escape. New events keep arriving while you inspect the past.
Use the bookmark to mark an event as reviewed. History then offers
shortcuts to parts that changed after it.

![The sampler history with a threshold change and its passing check](docs/images/history.png)

The **bar chart** opens the local token estimate. Compare tool arguments,
returned text and hook messages. A separate counter shows how many outcomes
came from observations. Previewing options, scrubbing history and drawing
charts make **zero extra model calls**. Agent-authored content and sent
replies still use context. See [how the counts work](docs/tools.md#rendering-and-token-cost).

## Requirements

- Python 3 on the `PATH` as `python3`. The plugin uses the standard library
  only. The page is one HTML file.
- Claude Code, or Codex CLI.
- A browser.

Developed and tested on Linux with Python 3.12. macOS should behave the
same. Windows is untested.

## Install in Claude Code

```bash
claude plugin marketplace add xFile3160/aiviz
claude plugin install aiviz@aiviz
```

The same from inside a session: `/plugin marketplace add xFile3160/aiviz`,
then `/plugin install aiviz@aiviz`.

To update it later:

```bash
claude plugin marketplace update aiviz
claude plugin update aiviz@aiviz
```

Or let Claude Code do it: in a session, `/plugin`, then *Marketplaces*,
then `aiviz`, and turn auto-update on. It is off by default for a
marketplace you add yourself. Try `/reload-plugins` in an open
session. The version beside the title identifies the server. Check the
bar chart for the page version and the versions last seen from the agent
and hooks. Reload the page for a new UI. Restart a session that still
runs an older plugin. Keep the session data for its history.

To try it for one session without installing anything:

```bash
git clone https://github.com/xFile3160/aiviz
claude --plugin-dir aiviz/plugin
```

To install in Codex, see [docs/codex.md](docs/codex.md).

## Use

1. Start a session in your project as usual. Its first line gives the page's
   address: `http://127.0.0.1:8377/#key=<key>&stage=<name>`. The key
   is good for as long as the page stays served: while a session is open
   the address stays good, and once none is, the next session gives a new
   one, and opens the page again if you had it open. A bookmark of the file `~/.aiviz/live/open.html` always leads to
   the page as it is served now.
2. Ask for the work. Before its first change, the agent draws the map, and
   the page opens in your browser, unless one is open already. The first
   time it uses the aiviz tools, Claude Code asks for your permission;
   allow them for the project and it will not ask again.
3. Watch. Changes and test results land on the map as they happen. When the
   agent puts a choice, answer it on the page.
4. Afterwards, the session stays on the page and can be replayed. With no
   session open, serve the page yourself; the same command prints the
   address again whenever you have lost it:

   ```bash
   python3 aiviz/plugin/tools/aiviz_page.py
   ```

Each session has its own picture, shown under the name of the folder the
session started in, wherever it works afterwards; the list on the left of
the page switches between them. The three dots on a
row archive a picture you are done with, or delete it; *Archive*, under the
list, shows the archived ones and restores them.

## Settings

All are environment variables, set where the session is started.

| Variable | Default | What it sets |
| --- | --- | --- |
| `AIVIZ_PORT` | `8377` | The port of the page. |
| `AIVIZ_LIVE` | `~/.aiviz/live` | The folder the pictures are kept in. |
| `AIVIZ_NAME` | the folder the session started in, and the session | A fixed name for the picture: every session started with it draws on the same one. |
| `AIVIZ_WAIT` | `25` | Seconds to hold the tool open before continuing independent work. Use `0` for immediate handoff. The question stays open. |
| `AIVIZ_OPEN` | `1` | `0` keeps the page from being opened in your browser: at a session's first map, and again when an open page lost its key to a restart. |

An app can also show the page, in windows of its own, on this machine or on a
device bridged to it ([in an app](docs/page.md#in-an-app)).

## What stays on your machine

The page server listens on `127.0.0.1`. The plugin stores session data
locally. The browser can offer a one-time speech pack download for
on-device dictation. A native app can supply its own voice input. Sent
replies reach the agent through your coding assistant.

Keep the page address private. Its key grants access to the session data.
The page checks the responding server before sending the key. Files in
`~/.aiviz/live/` can contain paths, code excerpts, locally kept images,
check output and submitted replies. The chat hook records a discussion
state without copying the chat prompt. The cost log holds counts and
versions. Use the session menu to archive or delete a picture. Clear
the page’s site data to remove local drafts and review bookmarks.

## What it does not do

- A change made by a shell command (`sed`, a formatter, a code generator) is
  seen only in the files the parts of the map name: its lines are counted
  and the lines put in are kept, not the lines taken out. In a file no part
  names it is not seen.
- A file outside the folder the session started in and the one it works in
  is recorded only when a part names it. An agent's own notes are not the
  work.
- The [hooks](docs/hooks.md#where-a-test-result-lands) recognize specific
  output formats. A matching command can still have different inputs.
  A reported count describes the latest output the host delivered.
- The map is the agent's. A part or a link it leaves out is missing from the
  picture, in Before as in Now.
- A picture belongs to a session: a new conversation starts a new picture,
  and the earlier one stays on the list until you archive or delete it.
- A map holds at most 14 parts; a larger thing is drawn as parts that each
  have their own map inside.

## How it works

[docs/](docs/) describes each piece:

- [How it works](docs/how-it-works.md): the server, the hooks, the page, and
  what passes between them.
- [The map and the tools](docs/tools.md): what the agent draws, and with
  which calls.
- [The hooks](docs/hooks.md): how changes land on the map, and how the agent
  is held to showing its work.
- [The page](docs/page.md): what it shows, and the small server behind it.
- [The stage](docs/stage.md): the files a picture is kept in.
- [Codex](docs/codex.md): setting it up for Codex CLI.

## Development

The browser checks and documentation illustrations use Playwright and
Chrome. The token measurements use tiktoken. Both Python packages are
development dependencies only.

```bash
python3 -m unittest discover -s dev -p '*_test.py'
python3 dev/token_budget.py
python3 dev/review.py review.html --images docs/images --icon plugin/.claude-plugin/icon.png
python3 dev/replay.py --stress 105000
```

To test the full default wait in the browser, set `AIVIZ_TEST_DEFAULT_WAIT=1`
for the developer tests. The quick run shortens the wait in its isolated
server. Both paths close the tool process and check that a late selection
reaches the next hook once.

See [Rendering and token cost](docs/tools.md#rendering-and-token-cost)
for what the counts include. The plugin itself uses the standard library.

```bash
python3 -m unittest discover -s plugin/tools -p '*_test.py'
claude plugin validate plugin
```

`aiviz_live_test.py` measures how closely the page follows the agents
(`AIVIZ_KPI=1` prints the numbers): a scripted session of two agents, run
through the real hooks and server, scored for the share of working time the
right part is lit, the reaction, the actions missed and the longest blind
stretch; how soon a waiting page hears of a new line; and what the hook
before every call costs.

```bash
python3 dev/page_latency.py --base main   # in headless Chrome: line written -> part lit, old page vs new
python3 dev/page_nav.py --base main       # maps list, zoom, Back, follow, agent ✓ and colours, old page vs new
```

`page_nav.py` checks for one click to an earlier map and one visible
click back to live, working browser Back, four agent colours and no
script errors. At the 95th percentile, a zoom or pan step must take
at most 8 ms, a move must bring the part into view within 500 ms,
and a completion mark must appear within 1 s. The active part must
be visible at least 90% of the time while zoomed in. A missed target
sets exit status 1.

`aiviz_model_test.py` checks the hooks against a model of the page over 400
random sequences of an agent's work; a failing one is printed with its seed
(`AIVIZ_MODEL_SEED=<n>` replays it). A fix is shown to be one with
`dev/check_fix.py`: the test must fail on the code before the fix, pass on
it, and fail on each wrong fix listed in `dev/mutants/`.

```bash
python3 dev/check_fix.py plugin/tools/aiviz_model_test.py \
  --name ModelTest.test_the_end_of_a_turn_asks_only_for_parts_the_page_shows \
  --mutants dev/mutants/end_of_turn_asks_only_for_shown_parts.json
```

The tests need Python 3.11 or later.

## Licence

[MIT](LICENSE).
