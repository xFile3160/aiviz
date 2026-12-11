# aiviz

Watch what a coding agent is doing as a picture, instead of reading what it
says it did.

aiviz is a plugin for [Claude Code](https://claude.com/claude-code) (and, by
hand, for Codex). While a session works, a page in your browser shows a map
of the thing being worked on, where it is changing, each changed part shown
working with a real case, and the choices the agent leaves to you.

![The page after a session: the map, and one part's case](docs/images/now.png)

The picture above is a real session. It was asked to fix how an invoice's tax
is rounded and to split one function into three. Nothing in the request
mentioned pictures.

## What you see

- **The map.** The parts of the thing being worked on, by their real names,
  laid out by what feeds what. A part the agent plans to touch is dashed. It
  turns solid when a change lands on it: green for new, purple for changed,
  red for removed.
- **Who is at work, and where.** The part an agent is working on right now
  is outlined and says what it does; a chip with the agent's name glides
  from part to part as it moves on, one for each agent at work.
- **Before and Now.** The same map as the thing was, and as it is becoming.
- **Each part shown working.** Under a part's name is what the agent showed
  for it: a case that went through it (what went in, what came out, and what
  came out before), a number before and after, or a picture. A click on the
  part opens it, with its test results and its changed code.
- **Choices.** A decision that is yours appears above the map: every
  option with what it gives, side by side, and the one the agent recommends
  marked. Point at an option to see on the map what it changes. You answer
  with a click, or write back on the choice to ask something first.
- **Replay.** The bar at the bottom plays the session back from its start.

| Before | A choice |
| --- | --- |
| ![The map as the code was](docs/images/before.png) | ![A choice put by the agent: every option with what it shows](docs/images/choice.png) |

aiviz knows nothing about your project. The agent draws the map and shows the
cases; the plugin tells it how, records its changes and test results on the
map without its help, and holds it to showing each part it changed. The same
page serves a refactor, a new feature, a document, or a plan made before any
file is touched.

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
marketplace you add yourself. A session that was open during an update
takes the new version after `/reload-plugins` or a restart.

To try it for one session without installing anything:

```bash
git clone https://github.com/xFile3160/aiviz
claude --plugin-dir aiviz/plugin
```

Codex needs two steps by hand; see [docs/codex.md](docs/codex.md).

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

To show the page in a device plugged in over USB, run
`python3 plugin/tools/aiviz_device.py` while a session serves it: it keeps the
device bridged to the page and opens it there, in the browser or in an app
that takes the key. Without an app the address carries the key in the
device as it does here, so keep that to a device in developer mode
([in a device](docs/page.md#in-a-device)).

## What stays on your machine

Everything. The page is served on `127.0.0.1` only and loads nothing from the
network. Its address carries a key, and nothing is served without it, so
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
before every call costs. The same scores for a real session, from its
transcript and its stage:

```bash
python3 plugin/tools/aiviz_smooth.py ~/.claude/projects/<project>/<session>.jsonl
python3 dev/page_latency.py --base main   # in headless Chrome: line written -> part lit, old page vs new
```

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
