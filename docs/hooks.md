# The hooks

`plugin/hooks/hooks.json` runs `plugin/tools/aiviz_hook.py` with an event
name. Hooks record work, keep the map current and return answers to the
agent that asked.

| Host event | Argument | Purpose |
| --- | --- | --- |
| `SessionStart` | `started` | Remember the project, give the agent a short reminder and supply the local address if the server is ready. |
| `UserPromptSubmit` | `prompt` | Check for a discussion and deliver late replies to the main agent. |
| `SubagentStart` | `agent` | Describe the available parts to a new agent. |
| `PreToolUse` | `before` | Mark the agent’s focus, route aiviz calls and check coverage before writes. |
| `PostToolUse` | `changed` | Follow the stage named by a successful draw, attach edits and checks, and deliver replies. |
| `Stop` and `SubagentStop` | `stop` | Deliver pending answers, remind the agent of missing evidence and clear activity. |

Claude Code’s `CLAUDE_CODE_SESSION_ID` lets a matching main-session call
pass through unchanged in auto mode. Child `ask` and `resolve` calls still
need an owner ID. Other clients can supply the session via the hook or
native MCP metadata. See [The stage](stage.md).

`hooks.json` gives the hook after a tool two tool lists, one of plain names
and one for the aiviz tools, and the hook before a tool none. The Claude
desktop app does not let Claude look at the preview of a local file while a
plugin has a hook it takes for a guard on reading files: one whose list is
neither plain names without `Read`, nor a single `mcp__` pattern, nor left
out. A list that mixes names and a pattern is taken for one.

## Where a change lands

After the agent writes a file, the hook reads the write itself: the file,
the text before and after, the lines added and removed, and the names of the
definitions in that text (or, in a Markdown file, its headings). It then
finds the parts the change belongs to:

- **by file**: the part whose `files` name the file, or a folder it is in.
  When several do, the closest wins: a part that names
  `lib/parse/numbers.py` takes it over a part that names `lib/`;
- **by name**: every part whose `names` include a definition the change
  touches. This is what lets several functions of one file be separate
  parts. A part that is some functions of a file does not take a change to
  other functions of it.

The change is recorded on the first of these and noted on the others. If an
agent drew a map inside a part the page still has, its changes are looked
for there first.

A file that is neither in the folder the session started in nor in the one
the agent works in, and that no part names, is not the work: the agent's own
notes, its memory, a plan kept elsewhere. It is not recorded, and the agent
is not told it is on no part. A part that names such a file by its full path
takes its changes as any other.

A change is read from the agent's own file tools: `Edit` and `Write` in
Claude Code, `apply_patch` in Codex (one change for each file the patch adds
or updates; a file it deletes is not recorded).

## What a command changed

A shell command writes files without those tools: `cp`, `sed`, a formatter,
a code generator, a script. After every command the hook looks at the files
of the map on disk, the files and folders the parts name, and compares them
with how they were when it last looked. What it finds is recorded as a
change, on the same part a file tool's change would land on, for the agent
whose command it was:

- a file that was not there is new;
- a file whose text differs is changed, with the lines put in and taken out
  counted, and the lines put in kept (1,200 characters at most);
- a file that is gone is recorded as gone.

The files are first looked at when a part that names them is drawn: what is
there then is not a change. A file a file tool is writing is left to that
tool, so a change is recorded once.

What is kept between two looks is in the stage's `seen.json`: for each file
when it was written, its size and, for a text of at most 2,000 lines, a
number for each line (60,000 lines in all). That is enough to count lines,
not to read them. A file that is not text, or is longer, is recorded as new,
changed or gone with no count. A part's files are followed up to 1,500 files
in all; folders named `node_modules` or `__pycache__`, and folders whose name
starts with a dot inside a folder a part names, are left out.

A command's change to a file that no part names is not seen.

## What the agent works on now

Before every call, once there is a map, the hook records the agent's focus:
the part the call is about to work on, read from the call alone.

- a call that reads, searches or writes a file (`Read`, `Grep`, `Glob`,
  `Edit`, `Write`, `NotebookEdit`, `apply_patch`): the part of that file,
  found as a change's part is found by file;
- a command: the part of the first word of it that names a file or a
  folder of a part (`pytest tests`, `cat lib/tax.py`); for a command that
  names none, the part the agent is at;
- a drawing call: the part it is about (`update`'s `id`, `ask`'s `part`);
- anything else: no part. The page shows the agent away from the map.

A focus lasts until the agent's next one, or its end (`idle`); calls an
agent makes together (their focus within half a second of each other) are
all lit until it moves on. It carries the tool and the name of the file it
found (`what`: `Read parse.py`, `Bash test_tax.py`), never a command's text,
which may hold a secret. For a shell call with a tool ID the hook also
records a start time and an opaque run ID. After the call it emits
`finish`. The page uses these pairs to draw elapsed time for overlapping
commands. Open runs age out of the live display if a finish never arrives.

## Where a test result lands

After a command, the hook looks in its output for a result line, recognised
by its wording:

| Kind | Recognised from |
| --- | --- |
| tests | Bazel, Flutter, pytest, unittest, Cargo, go test, Jest |
| build | Bazel, Flutter |
| lint | Flutter's analyzer |

The hook records the last failure of each kind, or the last pass if there
was no failure. A nonzero exit code prevents a passing summary from
counting. Common commands that print logs, such as `cat` and `grep`,
are ignored. The patterns in `PROOFS` recognize output by wording.
They cannot authenticate arbitrary command output.

A file or folder named in the command determines its part where possible.
Otherwise the hook uses the agent’s current part or leaves the observation
unassigned. A tracked run keeps the target from its start. The hook hashes
the working directory, command and supplied environment to compare runs.
An edit invalidates older checks and any run known to have started before
that edit. An unrelated passing command leaves a current failure visible.

## Measurements and counts

The hook recognizes Go and Google Benchmark lines. A benchmark command
can also print a labelled value such as `latency: 7.5 ms`. A program can
use explicit lines for a measurement or a progress count.

```text
aiviz metric latency 7.5 ms
aiviz progress 36/80 indexing
```

A valid count needs a positive total and a completed count within it.
Ninja’s `[36/80]` output also works for Ninja commands. The hook reads
the output delivered at tool completion. It keeps at most twelve unique
measurements and the last valid count. An ambiguous repeated label and
unit in one invocation is skipped. Equal command IDs help identify a
series, although inputs, environment and machine load can still change.

Markdown edits can carry changed headings from the supplied before and
after text. Fenced code is ignored. A changed outline, comparable series
or matching failure, edit and successful rerun can satisfy the reminder
for a visual outcome without another tool call.

## Holding the agent to the picture

- **No map.** The first write of a session with no map is refused once, with
  the reason: draw the map first, then write the file again. The agent draws
  and repeats the write.
- **A file on no part.** The agent is told at the first such file, and at
  every third one after it. One tool call emits at most one such reminder
  with the total and up to three recent paths. With three of them, its next write is refused once until it has
  widened the map. When it does, the files are placed on their parts.
- **A part left bare.** When the agent's changes move from one part to
  another and the part it left shows no result, it is told once to show it
  with its next action.
- **The end.** When the agent is about to stop, the hook lists the parts it
  changed that show nothing and the files it changed that are on no part,
  leaving out parts the page no longer has,
  and blocks the stop once. The agent deals with them and stops. An agent
  that changed files and drew no map at all is told to draw it and show its
  parts before it stops.

Each refusal happens once. An agent that cannot comply is not stuck: the
same write passes the second time, and the second stop goes through.

## Answers to choices

The waiting `ask` call takes queued replies under a lock. After the wait,
the next matching `PostToolUse`, `Stop` or `SubagentStop` can deliver a
late reply. A human `UserPromptSubmit` can also deliver a reply to the
main agent. A stopped assistant needs to resume with the same session
identity. The page cannot start a model turn. A message can be reopened,
while a selection closes the decision.

A nonempty human prompt in the same session folds one unambiguous
question into *Discussing in chat*. The hook ignores slash commands,
metadata and child turns. It never reads the prompt as a selection and
does not copy its words to the stage. If several questions are pending,
they stay visible. A short notice gives the agent the relevant IDs for
[`resolve`](tools.md#resolve). When the host queues chat behind an active
tool call, folding occurs only after it delivers the hook. If that hook
is unavailable, use the dismiss icon and reopen the question as needed.

When a question remains open across a map change, the page checks that
its preview still refers to existing parts or explicit additions. A stale
preview stays off the map. The person can still reply or dismiss it.

## What the hooks remember

One small file for each agent, in the stage's `agents/` folder: the part it
is at, the files it changed that are on no part, whether a write of its has
been held, which parts it has been told about, and the map it drew inside a
part if it drew one. The session is `main`; an agent it started is known by
the id the app gives it.
