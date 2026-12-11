# Codex

Codex CLI runs the same hooks and talks to the same server. The plugin
installs both. The bundled setup was checked with Codex CLI 0.174.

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

The server allows the choice tool up to 660 seconds, longer than the ten
minutes it may wait for you.

### Manual setup

If your Codex build cannot load the bundled server, declare it in
`~/.codex/config.toml` with the full path of your clone:

```toml
[mcp_servers.aiviz]
command = "python3"
args = ["/full/path/to/aiviz/plugin/tools/aiviz_mcp.py"]
tool_timeout_sec = 660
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

## What has been checked

The Codex 0.174 app server discovers the bundled `show`, `update`, and
`ask` tools after a marketplace install. A scripted Codex run drew a parent
map and a child map and picked up late answers for both agents. The
integration suite covers patch deletes and checks routing when two sessions
start in the same project.
