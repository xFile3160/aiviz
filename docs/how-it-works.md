# How it works

aiviz is three small pieces, all in `plugin/`, and a folder of plain files
between them.

```mermaid
flowchart LR
  agent[The agent] -- "show, update, ask" --> server[Server<br>aiviz_mcp.py]
  agent -- "every file write and command" --> hooks[Hooks<br>aiviz_hook.py]
  hooks -- "what to draw, what is missing" --> agent
  server --> stage[(Stage<br>~/.aiviz/live/name)]
  hooks --> stage
  stage --> page[Page server<br>aiviz_page.py]
  page --> browser[Your browser]
  browser -- "your answer to a choice" --> page
  page --> stage
```

- **The server** (`tools/aiviz_mcp.py`) is an MCP server the agent talks to.
  It has three tools: `show` draws the map, `update` changes one part or
  shows it working, `ask` puts a choice to you. It refuses a map that is not
  one (too many parts, sentences in place of names) and says why.
  See [The map and the tools](tools.md).
- **The hooks** (`tools/aiviz_hook.py`) run around the agent's own actions.
  They give it the instructions when a session starts, hold its first write
  until a map exists, put every file it writes and every test result it gets
  on the right part of the map, and tell it which changed parts show nothing
  yet. See [The hooks](hooks.md).
- **The page** (`page/index.html`, served by `tools/aiviz_page.py`) is what
  you look at. It reads one file, the journal, and draws the map as it stood
  at any moment of it. See [The page](page.md).
- **The stage** is the folder the three share: the map as it stands, the
  journal of everything that happened, the choices and their answers. See
  [The stage](stage.md).

## A session, step by step

1. **The session starts.** The `SessionStart` hook gives the agent the
   instructions and tells you the address of this session's picture, which
   carries the key the page asks for. The agent's server starts with the session and serves the page.
2. **The agent is asked for something.** Before changing anything, or
   proposing a change that waits for your word, it calls
   `show` with a map: the parts of the thing it will work on and their
   neighbours, what each feeds, the files each lives in, and its plan for
   each (new, change, remove). If it tries to write a file first, the
   `PreToolUse` hook holds that write once and tells it to draw the map.
3. **It works.** Before each call, the `PreToolUse` hook records the part
   the call is about to work on, and the page lights it, with a chip for
   the agent, within a few tens of milliseconds. After each file it writes, the `PostToolUse` hook records
   the change on the part whose files name that file, and on the parts that
   name a function the change touches. After each command, what it made,
   changed or removed among the files of the map is recorded the same way,
   and a test, build or lint result in its output is recorded on the part
   the agent is at. The agent says nothing for this to happen.
4. **It shows each part working.** With `update` it attaches a result to a
   part: a real case through it, a number, a picture. If it moves on from a
   part it changed without showing anything, the hook tells it once.
5. **It needs a decision.** It calls `ask`, with what each option shows and
   changes. The page previews options locally. *Choose* writes your
   selection to the stage. *Send* delivers a message and folds the choice
   without selecting an option.
   If you take longer than the agent waits, it goes on with what does not
   depend on the answer, and a hook hands it your answer when it comes.
6. **It is about to end.** The `Stop` hook checks the map: parts it changed
   that show nothing, files it changed that are on no part. If there are
   any, the agent is sent back once to deal with them.

## Why hooks as well as a server

An agent given only the tools draws little and late: it is busy with the
work, and reporting is a second job. The hooks remove most of that job
(changes and test results are recorded for it) and make the rest hard to
skip (the first write is held until there is a map; the end is held until
changed parts show something). What is left to the agent is what only it
knows: what the thing is made of, what it intends, and a real case that
shows a part works.

## Agents started by the session

When the session starts another agent, the `SubagentStart` hook tells that
agent the parts of the map and to show its own part with `update`. Its
changes land on the map the same way, marked with its name. An agent may
draw a map of its own inside the part it works on (`show` with `inside`);
the page opens it from that part.

## Claude Code and Codex

The hooks have the same form in both, and one file serves both. They differ
in how files are written: Claude Code's `Edit` and `Write` carry the old and
new text, and Codex's `apply_patch` carries a patch, which is read as one
change for each file it adds or updates. See [Codex](codex.md).
