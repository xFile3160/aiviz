# Codex

Codex CLI runs the same hooks and talks to the same server. Setting it up
takes two steps, because Codex gives a plugin's hooks the plugin's folder
and does not give it to a plugin's server: the hooks come from the plugin,
and the server is declared by hand.

## Setting it up

1. Get the repository, anywhere:

   ```bash
   git clone https://github.com/xFile3160/aiviz
   ```

2. Declare the server in `~/.codex/config.toml`, with the full path of your
   clone:

   ```toml
   [mcp_servers.aiviz]
   command = "python3"
   args = ["/full/path/to/aiviz/plugin/tools/aiviz_mcp.py"]
   tool_timeout_sec = 660
   ```

   The timeout is longer than the ten minutes a choice may wait for you.

3. Install the hooks as a plugin, and trust them:

   ```bash
   codex plugin marketplace add /full/path/to/aiviz
   codex plugin add aiviz@aiviz
   ```

   Codex runs a plugin's hooks only once you have trusted them: open a
   session and run `/hooks`.

Without the plugin, the same hooks can be declared by hand. Copy
`plugin/hooks/hooks.json` to `~/.codex/hooks.json`, or to `.codex/hooks.json`
in one project, and replace `${CLAUDE_PLUGIN_ROOT}` in it with
`/full/path/to/aiviz/plugin`.

## What differs from Claude Code

- Codex writes files with `apply_patch`. The hooks read the patch as one
  change for each file it adds or updates, with the lines of the patch as
  the text before and after. A file a patch deletes is not recorded.
- If the session's start does not show the page's address, this prints it:
  `python3 /full/path/to/aiviz/plugin/tools/aiviz_page.py`.

## What has been checked

With Codex CLI 0.166, a session with the server and the hooks declared by
hand drew its map before its first change, and its patches and its test
result landed on the right parts. Installing the plugin from the
marketplace was checked as far as the installation. Choices, and agents
started by a session, have not been tried under Codex.
