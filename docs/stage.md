# The stage

A stage is the folder one picture is kept in: `~/.aiviz/live/<name>/`, or
`$AIVIZ_LIVE/<name>/`. `<name>` is the name of the folder the session
started in, then `~` and the first eight characters of the session's id:
`invoice~6b895f96`. Each session has its own picture, so several sessions
started in one folder do not draw over each other; an agent a session starts
is called in that session and lands on its map. `AIVIZ_NAME` names the stage
outright, for every session started with it.

Claude Code gives the folder to the server and to the hooks as
`CLAUDE_PROJECT_DIR`, so the stage stays the session's when it, or an agent
it started, works in another folder: a repository below, a worktree. Where
that variable is not set, it is the folder the server was started in and the
one a hook is called from.

The hooks are told which session they are called in; the server is not. The
`PreToolUse` hook on the aiviz tools therefore adds the session's id to each
call, as `session`, and the server names the stage from it. An app that does
not pass that on leaves the server drawing under the folder's name alone;
the session's hooks see that its own stage has no map after a drawing call,
note it in a file `unsent` there, and work on the folder's stage from then
on. The server, the hooks and the page all name the stage the same way
(`plugin/tools/aiviz_stage.py`), and nothing else connects them.

What a session leaves without ever drawing a map is its hooks' notes only.
They are removed at a later session's start, once a day old. A stage with a
map is kept until you archive or delete it.

A part names its `files` from the folder the session started in or from the
one the agent works in; a changed file lands on the part either way.

```
~/.aiviz/live/         opened to your user only
  .key                 the key the page's address carries
  open.html            leads a browser to the page as it is served now
  .seen                touched when a page asks for news: one is open
  .again               made when the page is opened again after a restart: once
~/.aiviz/live/invoice~6b895f96/
  view.json            the map as it stands
  inside/<part>.json   the map drawn inside a part
  journal.jsonl        everything that happened, a line each
  agents/<agent>.json  what the hooks remember of each agent
  seen.json            the files of the map as they were when last looked at
  alive                touched every minute by the session's own server: a stage
                       whose `alive` is three minutes old, or missing, has ended
  unsent               the app did not hand the session to the server
  asks/<id>.json       a choice put to the person
  answers/<id>.json    the person's answer to it, or their words
  kept/                the image files that results and options show
~/.aiviz/live/.archive/
  invoice~6b895f96~20260314-101502/   a stage archived from the page, whole, under
                             its name and the moment
```

Every file is JSON, written beside its place and moved in, so a reader never
sees half of one. A stage is safe to delete at any time; the next session in
that folder starts a new one. The page's *Archive* moves a stage's folder
into `.archive/`, *Restore* moves it back, and *Delete* removes the folder;
doing the same by hand has the same effect.

## The journal

`journal.jsonl` is the one file the page reads. Every line is an event with
its time `t` (UTC) and `inside`: empty for the session's map, or the id of
the part whose own map the event is about.

A map drawn or changed:

```json
{"t": "…", "kind": "picture", "inside": "", "view": {"title": "…", "parts": [ … ]}}
```

A part shown working, with a result as [the tools](tools.md#results) take it:

```json
{"t": "…", "kind": "result", "inside": "", "part": "tax",
 "result": {"type": "case", "in": "3 × 0.33 at 7.5%", "out": "tax 0.07", "was": "tax 0.06"}}
```

A file written:

```json
{"t": "…", "kind": "write", "inside": "", "part": "subtotal", "also": ["tax", "total"],
 "who": "main", "as": "", "path": "/…/invoice/totals.py", "added": 14, "removed": 8,
 "new": false, "touched": ["subtotal", "tax", "total"], "before": "…", "after": "…"}
```

- `part` is the part the change is recorded on, or `null` when the file is
  on no part; `also` are the parts that name a function it touched.
- `who` is `main` for the session, or the id of an agent it started; `as` is
  that agent's kind.
- `touched` are the names of the definitions in the changed text.
- `before` and `after` are the changed text, 1,200 characters of each at
  most.
- A change a command made has `"by": "command"`: `after` holds the lines it
  put in and `before` is empty; `added` and `removed` are `null` for a file
  that is not text or is long; a file it removed has `"gone": true`
  ([what a command changed](hooks.md#what-a-command-changed)).

A test, build or lint result:

```json
{"t": "…", "kind": "proof", "inside": "", "part": "tests", "who": "main", "as": "",
 "what": "tests", "ok": true, "line": "Ran 5 tests in 0.000s OK"}
```

What an agent is about to work on, recorded before each of its calls:

```json
{"t": "…", "kind": "focus", "inside": "", "part": "tax", "also": [], "who": "main", "as": "",
 "tool": "Bash", "what": "Bash test_tax.py"}
```

- `part` is `null` when the call is about no part of the map.
- It holds until the same agent's next `focus`, or its end:

```json
{"t": "…", "kind": "idle", "who": "a1b2c3", "as": "Explore"}
```

A file given to a part after it was written, when the map was widened:

```json
{"t": "…", "kind": "placed", "inside": "", "part": "check", "path": "/…/check.py"}
```

The page draws any moment of a session by reading the journal up to that
line: the last `picture` is the map, each part carries the results,
writes and test results recorded on it so far, and each agent's last
`focus` says where it is at work. That is all replay is.

## Choices

`ask` writes `asks/<id>.json`: the question, the options, the recommended
one, the part it is about, and whether the agent is waiting. The page lists
these files. Your click writes `answers/<id>.json` with the option chosen.
The waiting `ask` call picks it up and removes both; for a choice the agent
no longer waits on, a hook does. What you write on a choice in place of
choosing goes the same way as `says`; it is handed to the agent, kept in the
choice's file under `said`, and the choice stays.
