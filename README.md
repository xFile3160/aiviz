# aiviz

**See what your coding agent is changing, what worked and where it needs
a decision.** aiviz is a plugin for Claude Code and Codex. Its local
browser page follows the work as it happens.

## Try a decision

Imagine building a drum sampler. Should the pads play whole beats or
start at each drum hit? Select **Beat 2** in the demo. The highlighted
pieces of slices 2, 3 and 4 play during that beat. Switch to **On the
beat** to see how the cuts move and which parts of the sampler would change.

![Beat 2 selected in the sampler, with three affected parts highlighted](docs/images/sampler.png)

Run this from a checkout and open `review.html` in your browser. The
sampler, ticket desk and bakery are fictional. The demo uses the plugin
renderer and simulates replies.

```bash
python3 dev/review.py review.html
```

- **Preview** any option. The recommendation and reason stay visible while
  you compare. The agent’s leaning tells you when it is proceeding.
- **Choose** submits your selection. To ask a question, type or use the
  microphone where available. Review the draft and press the send arrow.
  The question folds away and you can reopen it.
- **Inspect** a part to see the example, checks and code behind it.

## How aiviz decides what to draw

The agent supplies a map and structured results. Hooks associate edits,
checks and agent activity with the relevant parts. The browser draws the
links, compares values and computes overlaps locally. Switching options,
exploring a result and replaying events require zero model calls.

Three layouts cover different kinds of work. A **map** follows dependencies,
a **board** groups independent pieces by progress, and a **story** follows
an investigation. Each part can show one of [ten result types](docs/tools.md#results).

| What you want to understand | What aiviz can show |
| --- | --- |
| What happens with this input? | A case with the previous and current output |
| What happened when? | A timeline with selectable intervals and exact overlaps |
| Which check failed? | A trace of verified, failed and unverified steps |
| Did the numbers improve? | Bars for measurements or a chart for a series |
| What differs between options? | A comparison table or a code snippet with changes marked |
| What does it look like? | Before and after pictures or an interactive HTML preview |
| Did a refactor preserve behavior? | An unchanged result backed by passing checks |

A paid order can still have a missing ticket. Here the PDF step failed.
The email step is unverified. The trace keeps that distinction visible.

![Payment passed, the ticket PDF failed and email delivery is unverified](docs/images/tickets.png)

## Review the work

Open the **history clock** beside the title to reveal the event bar.
Jump to a check, step through edits or play from the beginning. The sampler
example shows a missed drum hit, the one-line fix and a passing check.
Return to live with the broadcast icon or Escape.

![Sampler history with a threshold change and its passing check](docs/images/history.png)

## Requirements

- Python 3 on the `PATH` as `python3`. Nothing else is installed: the plugin
  uses the standard library only, and the page is one HTML file.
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
session. Check the server version beside the page title. A long-running
server or tab may still use earlier code. Restart the session and open
a fresh page if needed.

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
| `AIVIZ_WAIT` | `600` | Seconds the agent waits for your answer to a choice before going on with what does not depend on it. |
| `AIVIZ_OPEN` | `1` | `0` keeps the page from being opened in your browser: at a session's first map, and again when an open page lost its key to a restart. |

An app can also show the page, in windows of its own, on this machine or on a
device bridged to it ([in an app](docs/page.md#in-an-app)).

## What stays on your machine

The page server listens on `127.0.0.1`. The plugin stores session data
locally. The browser can offer a one-time speech pack download for
on-device dictation. A native app can supply its own voice input. Sent
replies reach the agent through your coding assistant.

The page address carries a key, and nothing is served without it, so
another user of the same machine cannot read it; the page gives the key
only to a server that has shown it knows it. The pictures are plain
files under `~/.aiviz/live/`, a folder only your user can open: for each
change they hold the file's path and up to 1,200 characters of the code
before and after, and for each file of the map a number for each of its
lines. Delete a folder there to forget a picture.

## What it does not do

- A change made by a shell command (`sed`, a formatter, a code generator) is
  seen only in the files the parts of the map name: its lines are counted
  and the lines put in are kept, not the lines taken out. In a file no part
  names it is not seen.
- A file outside the folder the session started in and the one it works in
  is recorded only when a part names it. An agent's own notes are not the
  work.
- Test results are recognised by their wording, for Bazel, Flutter, pytest,
  unittest, Cargo, go test and Jest. Others are not recorded.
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
python3 dev/review.py review.html --images docs/images
```

See [Rendering and token cost](docs/tools.md#rendering-and-token-cost)
for what the counts include. The plugin itself uses the standard library.

```bash
python3 plugin/tools/aiviz_mcp_test.py
python3 plugin/tools/aiviz_changes_test.py
python3 plugin/tools/aiviz_model_test.py
python3 plugin/tools/aiviz_live_test.py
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

`page_nav.py` exits 1 when the new page misses one of its targets: one
click to an earlier map and one visible click back to live, a zoom step under 8 ms, Back out of a part's map,
the agent's part in view at least 90% of the time while zoomed in (and in
view within 500 ms of a move), an agent's ✓ within 1 s of it ending, four
agents in four colours, and no script errors.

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
