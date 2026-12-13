# Codex

Codex CLI runs the same hooks and talks to the same server. The plugin
installs both.

## Setting it up

1. Get the repository and install the plugin:

   ```bash
   git clone https://github.com/xFile3160/aiviz
   cd aiviz
   codex plugin marketplace add "$PWD"
   codex plugin add aiviz@aiviz
   ```

2. If you set up an older aiviz by hand, remove its `[mcp_servers.aiviz]`
   table in `~/.codex/config.toml` so Codex uses the bundled server. In a
   Codex session run `/hooks` to trust the aiviz hooks. They route each call
   back to the session that made it, even when a child works in another folder.

The bundled server allows up to 660 seconds for a call. An `ask` normally
waits 25 seconds. Its question can still receive replies after the tool
returns. A reply reaches the agent when the host next runs the relevant
hook in the same session.

### Manual setup

If your Codex build cannot load the bundled server, declare it in
`~/.codex/config.toml` with the full path of your clone:

```toml
[mcp_servers.aiviz]
command = "python3"
args = ["/full/path/to/aiviz/plugin/tools/aiviz_mcp.py"]
tool_timeout_sec = 660
env_vars = ["AIVIZ_LIVE", "AIVIZ_NAME", "AIVIZ_OPEN", "AIVIZ_PORT", "AIVIZ_WAIT"]
```

Without the plugin, the same hooks can be declared by hand. Copy
`plugin/hooks/hooks.json` to `~/.codex/hooks.json`, or to `.codex/hooks.json`
in one project, and replace `${CLAUDE_PLUGIN_ROOT}` in it with
`/full/path/to/aiviz/plugin`.

## What differs from Claude Code

- Codex writes files with `apply_patch`. The hooks read the patch as one
  change for each file it adds, updates, or removes. A move records the
  old path as removed and the new path as added.
- If the session's start does not show the page's address, this prints it:
  `python3 /full/path/to/aiviz/plugin/tools/aiviz_page.py`.

## Check the running version

Look for `show`, `update`, `ask` and `resolve` together. The version beside
the title belongs to the serving process. The bar chart also shows the
page version and the last observed tool and hook versions for the selected
session. A blank entry means there is no observation yet. If the session
still has older tools, start a fresh session with the updated plugin.
You can keep the earlier picture and its history.
