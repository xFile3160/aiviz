# Development

Run these commands from the repository root.

The browser checks and documentation illustrations use Playwright and
Chrome. The token measurements use tiktoken. Both Python packages are
development dependencies only.

```bash
python3 -m unittest discover -s dev -p '*_test.py'
python3 dev/token_budget.py
python3 dev/review.py review.html --demo --images docs/images
python3 dev/replay.py --stress 105000
```

To test the full default wait in the browser, set `AIVIZ_TEST_DEFAULT_WAIT=1`
for the developer tests. The quick run shortens the wait in its isolated
server. Both paths close the tool process and check that a late selection
reaches the next hook once.

See [Rendering and token cost](../docs/tools.md#rendering-and-token-cost)
for what the counts include. The plugin itself uses the standard library.

```bash
python3 -m unittest discover -s plugin/tools -p '*_test.py'
claude plugin validate plugin
```

`aiviz_live_test.py` measures how closely the page follows the agents
(`AIVIZ_KPI=1` prints the numbers): a scripted session of two agents, run
through the real hooks and server, scored for the share of working time the
right part is lit, the reaction, the actions missed and the longest blind
stretch; how soon a waiting page hears of a new line; and what the hook
before every call costs.

```bash
python3 dev/page_latency.py --base main   # in headless Chrome: line written -> part lit, old page vs new
python3 dev/page_nav.py --base main       # maps list, zoom, Back, follow, agent ✓ and colours, old page vs new
```

`page_nav.py` checks for one click to expand history while staying live,
one click to select an earlier map and one visible click back to live.
It also checks for working browser Back, four agent colours and no
script errors. At the 95th percentile, a zoom or pan step must take
at most 8 ms, a move must bring the part into view within 500 ms,
and a completion mark must appear within 1 s. The active part must
be visible at least 90% of the time while zoomed in. A missed target
sets exit status 1.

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
