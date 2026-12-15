# The stage

A stage is the folder one picture is kept in: `~/.aiviz/live/<name>/`, or
`$AIVIZ_LIVE/<name>/`. `<name>` is the name of the folder the session
started in, then `~` and the first eight characters of the session's id:
`invoice~<id8>`. Each session has its own picture, so several sessions
started in one folder do not draw over each other; an agent a session starts
is called in that session and lands on its map. `AIVIZ_NAME` names the stage
outright, for every session started with it.

Claude Code gives the folder to the server and to the hooks as
`CLAUDE_PROJECT_DIR`, so the stage stays the session's when it, or an agent
it started, works in another folder: a repository below, a worktree. Where
that variable is not set, it is the folder the server was started in and the
one a hook is called from.

Codex includes the session and thread IDs in its MCP metadata. The session
chooses the map and the thread identifies the agent. The hooks remember the
project folder at session start so the MCP server and hooks agree on the
map when they start in different directories. Claude Code tells the server
its session as `CLAUDE_CODE_SESSION_ID`, so the call is left as it is (auto
mode refuses a call a hook changed); a subagent’s `ask` or `resolve` still gets
`session` and `agent` added. For other clients that use the hook-supplied ID,
`PreToolUse` adds `session` to the aiviz tool call.

A successful `show` or `update` names its destination in the reply, for
example `Drawn. Stage: "invoice~12345678"`. The post-tool hook checks that
the map exists and remembers the destination for that hook session. Its
next edits and checks follow the drawing, even when the host and the
server use different session IDs. A later draw can switch the destination.

The MCP server checks the same destination on every tool call using the
full session ID. A reconnect continues on that map even if the working
folder changed. When Claude Code supplies the ID at launch, the server
also resumes the map’s heartbeat immediately. Codex supplies the ID with
the first tool call.

An explicit `AIVIZ_NAME` takes precedence. If the confirmed map is gone
or archived, the session uses its normal stage. A folder map is reused
only when the server reported drawing there.

What a session leaves without ever drawing a map is its hooks' notes only.
They are removed at a later session's start, once a day old. A stage with a
map is kept until you archive or delete it.

A part names its `files` from the folder the session started in or from the
one the agent works in; a changed file lands on the part either way.

```
~/.aiviz/live/         opened to your user only
  .sessions/<hash>.stage  last confirmed stage for a hook session
  .key                 the key the page's address carries
  open.html            leads a browser to the page as it is served now
  .seen                touched when a page asks for news: one is open
  .again               made when the page is opened again after a restart: once
~/.aiviz/live/invoice~<id8>/
  view.json            the map as it stands
  inside/<part>.json   the map drawn inside a part
  journal.jsonl        everything that happened, a line each
  usage.jsonl          counts by tool or hook and emitting version
  .runs/<hash>.json    pending command identity, target and time
  .prompt              hash of the last relevant turn ID, where available
  agents/<agent>.json  what the hooks remember of each agent
  seen.json            the files of the map as they were when last looked at
  alive                touched every minute by the session's own server: a stage
                       whose `alive` is three minutes old, or missing, has ended
  asks/<id>.json       a choice and the person's queued replies
  receipts/<id>.json   a settled decision and accepted request IDs
  answers/<id>.json   replies for choices opened by an older plugin
  kept/                the image files that results and options show
~/.aiviz/live/.archive/
  invoice~<id8>~20260314-101502/   a stage archived from the page, whole, under
                             its name and the moment
```

The JSON snapshots use atomic replacement. The journal and usage log
are append-only JSON lines. Startup counts can wait in `.sessions/`
until there is a stage. The usage log stores event types, estimates for
arguments and returned context, and the emitting version. It omits the
measured text. Use *Archive* to put aside a picture and *Restore* to bring
it back. *Delete* removes the stage including its history and choices.

## The journal

Each `journal.jsonl` line contains a UTC time `t`. An empty or missing
`inside` refers to the session map. A part ID identifies a nested map.
A result-only update leaves the existing map intact.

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
- `touched` lists definitions in the changed text. `sections` can record
  heading changes. A shared `batch` associates writes from one command.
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

A `metric` event carries `label`, `value` and `unit`. A `progress` event
carries `done` and `total`. These events and `proof` can carry the
command fingerprint `check`, the short tool label `ran` and, for a
tracked run, `started` and `run`. A matching `run` on `focus` and
`finish` identifies one tool invocation, even when several run together.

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

`asks/<id>.json` keeps the options, recommendation, owning agent,
a private session fingerprint, wait limit and queued replies. Fields
beginning with an underscore stay private to the server. The page sends
a request ID with each submission so that retrying an unconfirmed reply
can recover an acknowledgement.

The synchronous wait expires independently of the question. A chat turn
or dismissal changes the presentation without selecting an option.
Messages remain available after delivery. An explicit selection is final.
Closed decisions move to `receipts/` with a status of `selected`,
`handled`, `withdrawn` or `superseded`. The page can request up to five
recent receipts. Older questions lacking session ownership can be
dismissed manually. Keeping an old picture preserves its replay.
