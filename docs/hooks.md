# The hooks

`plugin/tools/aiviz_hook.py` is one script, called with the name of the
moment it runs at. `plugin/hooks/hooks.json` declares the six moments. The
hooks do two things: they record the agent's work on the map so that the
agent does not have to report it, and they hold the agent to drawing the map
and showing what it changed.

| Moment | Called as | What it does |
| --- | --- | --- |
| `SessionStart` | `started` | Gives the agent the instructions, removes what sessions that never drew left a day ago, tells you the page's address with its key, once the session's server serves it (it is given three seconds), or that another program holds the page's port. |
| `SubagentStart` | `agent` | Tells an agent the session started the parts of the map, and to show its own. |
| `PreToolUse` on every tool | `before` | Records what the agent is about to work on as its focus, so the page lights that part while the call runs. On the aiviz tools, adds the session's id to the call, so that the server draws on this session's picture. On `Edit`, `Write`, `apply_patch`, holds a write once when there is no map, or when three changed files are on no part. |
| `PostToolUse` on `Edit`, `Write`, `apply_patch`, `Bash` and the aiviz tools | `changed` | Records the change, what a command changed, or the test result on its part; tells the agent what is missing; hands it your answers. |
| `Stop`, `SubagentStop` | `stop` | Sends the agent back once if parts it changed show nothing, or files it changed are on no part; when it does end, records it as idle, and the page stops showing it at work. |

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
which may hold a secret. The hook runs before every call, so it loads only what
a focus needs: about 35 ms with Python's start, against 60 ms when it loaded
the page's server too.

## Where a test result lands

After a command, the hook looks in its output for a result line, recognised
by its wording:

| Kind | Recognised from |
| --- | --- |
| tests | Bazel, Flutter, pytest, unittest, Cargo, go test, Jest |
| build | Bazel, Flutter |
| lint | Flutter's analyzer |

One result of each kind is kept for a command: its last failure, or, with
none, its last pass. It is recorded on the part the agent is at: the part
its last change landed on, or the one it last updated. If the page no longer
has that part (it was taken off, or the part whose map it is on was), the
result is recorded on no part, and the page lists it as on no part of the
map.

The patterns are the `PROOFS` list in `plugin/tools/aiviz_changes.py`; a new
tool is one line there.

## Holding the agent to the picture

- **No map.** The first write of a session with no map is refused once, with
  the reason: draw the map first, then write the file again. The agent draws
  and repeats the write.
- **A file on no part.** The agent is told at the first such file, and at
  every third one after it. With three of them, its next write is refused once until it has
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

A choice the agent is waiting on is answered inside the `ask` call. A choice
it is no longer waiting on (it went ahead with its recommendation, or the
wait ran out) is answered by the hooks: after the agent's next action, or
when it is about to stop, it is told what you chose and whether that is what
it recommended.

What you write on a choice in place of choosing is handed over the same two
ways, at once while the agent waits and by the hooks afterwards, and the
choice stays open. This is how you reach a session that is waiting: while a
tool call runs, the app holds what is typed in the chat until the call
returns, and its `UserPromptSubmit` hook runs only then.

## What the hooks remember

One small file for each agent, in the stage's `agents/` folder: the part it
is at, the files it changed that are on no part, whether a write of its has
been held, which parts it has been told about, and the map it drew inside a
part if it drew one. The session is `main`; an agent it started is known by
the id the app gives it.
