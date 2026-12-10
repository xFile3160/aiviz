# The map and the tools

The agent draws with three tools, served by `plugin/tools/aiviz_mcp.py`, an
MCP server on standard input and output. The server's instructions tell the
agent when to use each; this page is the reference.

## The map

A map is a title and up to 14 parts. It is a picture of the thing being
worked on, not of the agent's steps: its parts are modules, files, functions,
stages of a pipeline, sections of a document.

A part:

| Field | What it is |
| --- | --- |
| `id` | A short name the part is updated by. |
| `label` | Its real name, in a few words (30 characters at most). |
| `to` | The ids of the parts it feeds or is used by, as the thing will be. |
| `to_before` | The same as the thing is now, when the work changes it. |
| `files` | Where it lives: files or folders, its tests included (8 at most). Changes to them land on this part. |
| `names` | The functions or classes it is, when it is finer than a file (8 at most). Changes to them land on this part. |
| `plan` | `new`, `change` or `remove`: what the agent intends. Left out for a part it will not touch. |
| `note` | How it will change, or what it is, in one line (70 characters at most). |

The limits are there so that a map stays a picture. A map that breaks one is
refused, and the answer says which: too many parts, a label that is a
sentence, a link to a part that does not exist, two parts with one id.

## `show`

Draws the map, replacing the last one.

```json
{
  "title": "Invoice tax: round once on the subtotal; split total()",
  "parts": [
    {"id": "parse", "label": "parse()", "files": ["invoice/parse.py"],
     "to": ["subtotal", "tax", "total", "render"], "to_before": ["total", "render"]},
    {"id": "subtotal", "label": "subtotal()", "files": ["invoice/totals.py"],
     "names": ["subtotal"], "plan": "new", "note": "sum of quantity × price",
     "to": ["tax", "total"]},
    {"id": "total", "label": "total()", "files": ["invoice/totals.py"],
     "names": ["total"], "plan": "change", "note": "same dict, built from the two",
     "to": ["render"]},
    {"id": "render", "label": "render()", "files": ["invoice/render.py"]}
  ]
}
```

With `inside` set to a part's id, the map drawn is that part's own: what it
is made of. The page opens it from the part.

## `update`

One part of the map. It does one or more of:

- **shows the part working**, with a `result` (below);
- **changes what is drawn of it**: any of `label`, `files`, `names`, `plan`,
  `note`, `to`, `to_before`;
- **adds it**: an `id` that is not on the map yet, with a `label`;
- **takes it off**: `gone: true`, for a part drawn by mistake.

```json
{"id": "tax", "result": {"type": "case", "in": "3 × 0.33 at 7.5%",
  "out": "tax 0.07, total 1.06", "was": "tax 0.06, total 1.05"}}
```

`inside` names the part whose own map the update is about.

## Results

A result is what you look at to see that a part works, in place of a
sentence saying so. Any of them may have a `caption` (80 characters).

| `type` | Fields | For |
| --- | --- | --- |
| `case` | `in`, `out`; `was` when what comes out changed; `refused: true` when the part rightly turns the input down | One real input through the part. Each side is 300 characters at most. |
| `same` | `caption`: what stays as it was | A part whose shape changed and whose behaviour did not. |
| `number` | `unit`, `bars`: `[{"label", "value", "tone"}]` with `tone` `before` or `after` | A measurement before and after. |
| `pictures` | `after`, and `before` when there is one: image files | A picture of the work. The files are copied into the stage, so they stay as they were. Only a PNG, JPEG, GIF or WebP file of 20 MB at most is accepted, recognised by its content, not its name: the page serves what is copied, so nothing else on the machine can be put there. |
| `table` | `columns`, `rows`; a cell is a value or `{"before", "after"}` | A few values side by side. |
| `snippet` | `after`, and `before` when there is one | A few lines of code or text (1,200 characters a side). |

`same` is the one result that could be said without being true, so it is
checked: it is refused unless a change is recorded on the part and a test
run has passed since that change.

Files changed and test results are not results. They are recorded by the
hooks, and the agent is told not to report them.

## `ask`

Puts a choice to you.

```json
{
  "question": "Tax on the subtotal: which way does an exact half cent round?",
  "options": [
    {"label": "Half-up", "why": "0.125 → 0.13; what receipts expect"},
    {"label": "Half-even", "why": "0.125 → 0.12; no bias over many invoices"}
  ],
  "recommend": "Half-up",
  "part": "tax"
}
```

- Two to four `options`, each with a `label`, a `why` (what it gives and
  costs, in a line) and optionally a `picture`: an image file of the work
  with that option, shown on the page inside the option. It is accepted on
  the same terms as a result's pictures.
- `recommend` is the label of the option the agent would take.
- `part` is the part the choice is about; the page marks it.
- `wait` (true unless given) decides what the agent does meanwhile. Waiting,
  the tool returns your answer, or, after `AIVIZ_WAIT` seconds without one,
  tells the agent to go on with what does not depend on it. With
  `wait: false` the agent goes ahead with its recommendation at once.
  Either way, an answer that comes later is handed to the agent by the
  hooks.

This is how a plan is reviewed before anything is built: a map whose parts
carry a `plan` and no change yet, and a choice with a picture for each
option.

## The instructions the agent gets

The server sends them when it starts, and the `SessionStart` hook repeats
them. They are the `INSTRUCTIONS` text in `aiviz_mcp.py`; in short:

- before changing anything in a task of more than a few steps, draw the map
  of the thing as it is, with what is planned for each part;
- do not report changes or test results, they land by themselves;
- when a part works, show it with a result, in the same message as the next
  action;
- a changed file that is on no part means the map is short: add the part;
- a decision that is the person's goes through `ask`, not into a message;
- real names, a few words, no prose.
