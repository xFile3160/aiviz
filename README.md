# aiviz

**Install aiviz and use Claude Code or Codex as usual.** aiviz shows your
agent at work in real time, right in your browser. See what’s changing,
which tests pass and where the agent needs your input.

## Get started

You’ll need Python 3 on your path as `python3` and a browser.

**Claude Code**

```sh
claude plugin marketplace add xFile3160/aiviz
claude plugin install aiviz@aiviz
```

**Codex CLI**

```sh
git clone https://github.com/xFile3160/aiviz
cd aiviz
codex plugin marketplace add "$PWD"
codex plugin add aiviz@aiviz
```

In Codex, run `/hooks` to [trust the plugin’s hooks](docs/codex.md).

**Keep your page URL private.** It contains an access key. aiviz stores
session data locally. Rendering and replay make no extra model calls.

[Setup and settings](docs/setup.md) · [Using the page](docs/page.md) ·
[How it works](docs/how-it-works.md) · [Token costs](docs/tools.md#rendering-and-token-cost) ·
[Development](dev/README.md) · [MIT license](LICENSE)

## Demo

This fictional shopping cart shows what aiviz looks like during a bug fix.
Two $24 mugs ring up as **$24**. The agent fixes `cart.js` to account for
quantity, and the total updates to **$48**.

![aiviz shows the cart before and after the fix, the failed test, the one-line JavaScript change and three passing tests.](docs/images/cart.png)

**Try it offline** from the repo root. No agent or API key needed.

```sh
python3 dev/review.py review.html --demo
```

Open `review.html` and press **+**. The old total stays at $24 while the
fixed total updates to $72. Select **Cart subtotal** on the map, then
**Edited** to inspect the fix.
