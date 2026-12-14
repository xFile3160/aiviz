# Setup and settings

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

To install in Codex, see [Codex setup](codex.md).

## Answer a question

Preview an option to see the recommendation and reason. **Agent’s leaning**
means the agent is already proceeding with that option. **Sketch** marks a
proposal. Select **Choose** to send your choice, or type or dictate a draft
where supported and use the send arrow.

A chat reply moves a single open question into recent decisions. You can
reopen it. Multiple open questions stay visible until the agent knows which
one you answered. **Still open** means the wait ended and you can still
reply. Resume a stopped session to let its next eligible hook collect the
answer.

## Open and replay a session

1. Start a session in your project. When Claude Code asks for permission
   to use the aiviz tools, allow them for this project.
2. Ask the agent to make a change. Its first map opens in your browser.
   Switch sessions in the sidebar. Each session uses its starting folder
   as a label.
3. Click the clock to inspect earlier events. Use **Back to live** to
   resume following the agent. The session menu lets you archive or
   delete a session. **Archive** lists sessions you can restore.

Bookmark `~/.aiviz/live/open.html` to reopen the current page. The URL
contains a key that can change when the server restarts. If no agent is
running, run this command from the repository root to serve saved sessions
and print the current URL.

```bash
python3 plugin/tools/aiviz_page.py
```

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
device bridged to it ([in an app](page.md#in-an-app)).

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

## Limits

- The agent chooses which parts and links to put on the map. Each map
  holds up to 14 parts. A part can open its own map.
- Shell commands and edits outside the starting folder are tracked only
  for files named on the map. For shell commands the page records line
  counts and added lines. Removed text may be unavailable.
- The [hooks](hooks.md#where-a-test-result-lands) recognize specific test
  output formats. A rerun can have different inputs. A passing check
  after an edit shows the sequence of events, without proving causation.
