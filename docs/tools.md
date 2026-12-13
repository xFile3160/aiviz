# The map and the tools

The MCP server in `plugin/tools/aiviz_mcp.py` exposes four tools over
standard input and output. Use `show` for a map, `update` for a part,
`ask` for a decision and `resolve` for its state.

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
| `same` | `caption` describes what stayed the same | Requires current passing tests for this part. A failure, an edit after the check or an edit during a tracked run prevents the claim. |
| `number` | `unit`, `bars`: `[{"label", "value", "tone"}]` with `tone` `before` or `after` | A measurement before and after. |
| `pictures` | `after`, and `before` when there is one: image files | A picture of the work. The files are copied into the stage, so they stay as they were. Only a PNG, JPEG, GIF or WebP file of 20 MB at most is accepted, recognised by its content, not its name: the page serves what is copied, so nothing else on the machine can be put there. |
| `table` | `columns`, `rows`; a cell is a value or `{"before", "after"}` | A few values side by side. |
| `snippet` | `after`, and `before` when there is one | A few lines of code or text (1,200 characters a side). |
| `chart` | `series`: up to 4 of `{"label", "values"}`, 2 to 200 numbers each; `unit`; `mark`, the index of the moment that matters | A measure over time: latency, a hit rate, a count. The last value of each series is labelled. |
| `preview` | Self-contained `html` or a local HTML `file`, up to 60,000 characters. Optional `height` from 60 to 720 pixels. | A working interface in a sandboxed frame. Include its styles and scripts inline. |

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
- `wait` defaults to true. The call waits up to `AIVIZ_WAIT` seconds
  (25 by default) and returns the answer or the question ID. On timeout
  continue only work independent of the answer. With `wait: false` the
  agent can proceed with the recommended option and the page marks it as
  the agent’s leaning.
- `replaces` is the ID of an older question on the same map from the
  same agent. Use it when the options change. The server validates the
  new question before superseding the old one. A queued reply prevents
  replacement.

## `resolve`

The chat hook names the relevant question IDs. After a human reply,
use the ID to record what happened. For example, when the person answered
in chat, the agent can send the following arguments.

```json
{"id":"123456789","state":"handled"}
```

| State | Effect |
| --- | --- |
| `handled` | Retire a discussed question without attributing a selection to the person. |
| `pending` | Restore a question when the chat turn was unrelated. Only the person can undo a dismissal. |
| `withdrawn` | Retire an obsolete question. |

The owner must match. Queued replies take priority. The page never infers
a selection from chat text. Actual page selections return to the agent
through the waiting call or the next eligible [hook](hooks.md#answers-to-choices).
The end of a wait, cancellation or disconnection never selects an option.

## The instructions the agent gets

`INSTRUCTIONS` in `aiviz_mcp.py` describes the workflow. `SessionStart`
adds a short reminder. Draw real names and relationships before multi-step
work. Let the hooks supply edits and checks. Show a missing outcome in
the same turn as the next action. Use images or previews for screens.
Present alternatives on one shared input, include each reason and label
unbuilt options as sketches. Plain go-aheads stay in chat.

## Rendering and token cost

The browser computes geometry, differences, evidence priority, timing and
overlaps locally. Selecting a preview, replaying events, checking the meter
and editing a draft make zero model calls. Model-authored HTML, tool
arguments, returned text, reminders and submitted messages use context.

`python3 dev/token_budget.py` measures compact UTF-8 JSON using tiktoken’s
`o200k_base`. The instructions use 120 tokens, the four tool definitions
986 and the session-start reminder 28. A host including each once would
use 1,134 tokens before its own framing. Loading, repetition, tokenization
and caching depend on the host.

The page’s bar chart separately reports the 1,106-token registration
reference and rough live counts. A local estimator counts words, number
groups and punctuation in arguments, responses and hook messages. It
excludes routing fields. Earlier activity without records is unknown.
The automatic share counts check, measurement, progress and document
outline events out of these observations plus agent-supplied results.
It measures the source of outcomes. Neither figure predicts a bill.

The review examples measure compact JSON arguments only.

| Example | Map | Choice | Choice with repeated fields |
| --- | ---: | ---: | ---: |
| Sampler | 85 | 249 | 300 |
| Tickets | 65 | 140 | 140 |
| Bakery | 64 | 138 | 152 |

For a synthetic patch adding 120 unmapped files, the one reminder
containing the count and three example paths uses 60 tokens in the same
measurement. Path lengths and tokenizer choice affect this number.
The page retains the full file list.

Use `common` when several options share a substantial input or caption.
The ticket example supplies complete results because only the type repeats.
