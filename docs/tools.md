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

`shape` says how the parts are best seen, and the page arranges the same
cards that way:

- `map`: they feed each other, as code, an architecture or a pipeline do.
- `board`: they are independent pieces, as the sections of a page, slides or
  the files of a sweep are: to come, doing, done.
- `story`: the work is an investigation, one part per finding, in order. A
  part with `plan` `remove` is a lead ruled out: it fades to its line.

Left out, the page draws a map when any part leads to another, and a board
when none does. It stays until the next `show`; you, not the person, choose
it, since a view the person picks for one turn may not fit the next.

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
| `timeline` | `tracks` maps 1–4 labels to 2–33 strictly increasing numeric boundaries each. Optional `focus` names a track. | Intervals on one scale. Pick an interval in the focus track to highlight its exact overlap with each other track. |
| `trace` | `steps` holds 2–8 triples `[label, value, status]`. Each label has 1–30 characters and the text value up to 80. Status is `ok`, `fail` or `unknown`. | Checks in order. The card shows the first failure or gap, otherwise the last check. |
| `case` | `in`, `out`; `was` when what comes out changed; `refused: true` when the part rightly turns the input down | One real input through the part. Each side is 300 characters at most. |
| `same` | `caption`: what stays as it was | A part whose shape changed and whose behaviour did not. |
| `number` | `unit`, `bars`: `[{"label", "value", "tone"}]` with `tone` `before` or `after` | A measurement before and after. |
| `pictures` | `after`, and `before` when there is one: image files | A picture of the work. The files are copied into the stage, so they stay as they were. Only a PNG, JPEG, GIF or WebP file of 20 MB at most is accepted, recognised by its content, not its name: the page serves what is copied, so nothing else on the machine can be put there. |
| `table` | `columns`, `rows`; a cell is a value or `{"before", "after"}` | A few values side by side. |
| `snippet` | `after`, and `before` when there is one | A few lines of code or text (1,200 characters a side). |
| `chart` | `series`: up to 4 of `{"label", "values"}`, 2 to 200 numbers each; `unit`; `mark`, the index of the moment that matters | A measure over time: latency, a hit rate, a count. The last value of each series is labelled. |

`same` is the one result that could be said without being true, so it is
checked: it is refused unless a change is recorded on the part and a test
run has passed since that change.

Files changed and test results are not results. They are recorded by the
hooks, and the agent is told not to report them.

To show where two streams overlap, send their boundaries once. Beat 2
covers time 4–8 and intersects slices 2, 3 and 4. A boundary shared
only at an endpoint contributes no overlap.

```json
{"type":"timeline","tracks":{"Beat":[0,4,8,12],"Slice":[0,3,5,7,10,12]},"focus":"Beat"}
```

Use `unknown` when a step has no evidence. A failed check identifies a
discrepancy. The page makes no inference about its cause.

```json
{"type":"trace","steps":[["Payment","Paid","ok"],["Ticket PDF","Missing font","fail"],["Email","No receipt","unknown"]]}
```

## `ask`

Puts a choice to you, with every option shown.

```json
{
  "question": "How should tax round?",
  "options": [
    {"label": "Half-up", "why": "what the printed invoices say",
     "shows": {"type": "table", "columns": ["subtotal", "tax 7.5%"], "rows": [["164.60", "12.35"], ["164.20", "12.32"]]},
     "parts": [{"id": "tax", "plan": "change", "note": "ROUND_HALF_UP in tax()"}]},
    {"label": "Half-even", "why": "no drift over many invoices",
     "shows": {"type": "table", "columns": ["subtotal", "tax 7.5%"], "rows": [["164.60", "12.34"], ["164.20", "12.32"]]},
     "parts": [{"id": "tax", "plan": "change", "note": "ROUND_HALF_EVEN in tax()"}]},
    {"label": "A rounding module", "why": "one rule for tax and totals", "sketch": true,
     "shows": {"type": "snippet", "after": "def rounded(amount, rule=HALF_UP): ..."},
     "parts": [{"id": "rounding", "label": "rounding.py", "to": ["tax", "total"]},
               {"id": "tax", "plan": "change", "note": "calls rounded()"}]}
  ],
  "recommend": "Half-up",
  "part": "tax"
}
```

- Two to four `options`, each with a distinct `label` of up to 30 characters
  and a `why` describing the trade-off in one line.
- `shows` is what you look at for an option. It is a [result](#results) of
  any type except `same`. Use a common input and show the consequence of
  each option. The page highlights differing table cells.
- `common` supplies shared result fields, such as `{"type":"case","in":"12.345"}`.
  Each option supplies `shows`, such as `{"out":"12.35"}`. The server replaces
  top-level fields with the option's values before validating the results
  and checking that they differ. Nested objects are replaced in full.
- `parts` is what an option changes on the map, drawn when you preview the
  option. For a part that is on the map: its `id` and a `plan`, `change` or
  `remove` (`change` when left out), with a `note` and its `to` when they
  change. For a part the
  option adds: a new `id`, a `label`, and its `to`. Each may also have
  `shows`, a result of any type but `same`: what that part shows with this
  option, drawn inside its card while the option is selected, such as its
  code or what comes out of it. The map itself is not changed by a choice.
- `sketch` says that what an option shows is not run or built: a mock-up, an
  expected value. The page marks it.
- **Every option is shown, or none is.** A choice in which some options show
  something and others nothing is refused, naming the bare ones: the option
  recommended must not look better for being the only one drawn. A choice
  in which no option shows anything is sent back once; sent again as it is,
  it is taken as a choice between words.
- No option for "something else" or "let me ask first": the page has a box
  for that on every choice. What you write there comes back from the tool
  as words. The question folds and can be reopened.
- A plain go-ahead with nothing to compare (commit, continue, yes or no) is
  not a choice for the page: the agent ends its message with it.
- `recommend` is the label of the option the agent would take.
- `part` is the part the choice is about; the page marks it.
- `wait` (true unless given) decides what the agent does meanwhile. Waiting,
  the tool returns your answer, or, after `AIVIZ_WAIT` seconds without one,
  tells the agent to go on with what does not depend on it. With
  `wait: false` the agent goes ahead with its recommendation at once.
  Either way, an answer that comes later is handed to the agent by the
  hooks.

This is how a plan is reviewed before anything is built: a map whose parts
carry a `plan` and no change yet, and a choice whose options each show what
they would give and what they would change.

## The instructions the agent gets

The server sends them when it starts, and the `SessionStart` hook repeats
them. They are the `INSTRUCTIONS` text in `aiviz_mcp.py`; in short:

- before changing anything in a task of more than a few steps, and before
  proposing such a change and waiting for the person's word, draw the map of
  the thing as it is, with what is planned for each part;
- do not report changes or test results, they land by themselves;
- when a part works, show it with a result, in the same message as the next
  action;
- a changed file that is on no part means the map is short: add the part;
- a decision that is the person's goes through `ask`, not into a message,
  with every option shown, the ones not recommended as much as the one that
  is, and what was not run or built marked as a sketch; a plain go-ahead
  stays in the message;
- real names, a few words, no prose.

## Rendering and token cost

The agent provides the facts. The page computes geometry, overlap, status
labels and differences locally. Selecting a preview, replaying the journal,
polling and editing a draft make zero model calls. A submitted reply
becomes part of the conversation. Model-authored HTML, tool arguments,
hook reminders and tool responses all have a token cost.

Run `python3 dev/token_budget.py` with tiktoken installed. With `o200k_base`,
the server instructions use 177 tokens and the compact UTF-8 tool list
uses 1,053. The session-start hook also supplies the instructions with a
short suffix. Hosts decide what to load, repeat or cache. These counts
exclude host framing and do not predict billed usage.

The review examples measure compact JSON arguments only.

| Example | Map | Choice | Choice with repeated fields |
| --- | ---: | ---: | ---: |
| Sampler | 85 | 249 | 300 |
| Tickets | 65 | 140 | 140 |
| Bakery | 64 | 138 | 152 |

Use `common` when several options share a substantial input or caption.
The ticket example supplies complete results because only the type repeats.
