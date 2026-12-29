# Security

Report vulnerabilities privately: Security tab, "Report a vulnerability". Please don't open a public issue.

## What Footprint AI does on your machine

- **Hooks run code locally.** After each reply, Claude Code (or Codex, or Gemini CLI, if you install it there) runs `fp hook`. In Codex and Gemini CLI a second hook, `fp prompt`, sees each message you type, to answer Footprint AI commands; it stores nothing and lets every other message through. It reads the token counters in your agents' own log folders (`~/.claude/projects`, `~/.codex/sessions`, `~/.gemini/tmp`) and writes counters to `~/.footprint/`. It stores message ids, session ids, days, model names, token counts, and the length and a one-way hash of each part of Claude's answers: never prompts or code. To know how far it has read each log, it keeps a one-way hash of the log's path, not the path. If something fails, `~/.footprint/error.log` holds the Python error, which can name a file; it stays on your machine and you can delete it.
- **No network calls by default.** Two opt-in features talk to the network:
  - Live roasts (`roast on`) run `claude -p`, which sends today's numbers and the tone to Anthropic, plus Claude Code's own session context (account email, environment info).
  - The team edition with `--api` reads the Enterprise Analytics API with a key from the `FOOTPRINT_ANALYTICS_KEY` environment variable. The key is never stored.
- **Untrusted input.** Log lines are parsed as JSON and only numeric counters and model names are kept; a malformed line is skipped. The team page escapes everything it prints. Generated roast lines are filtered before display.
- **Pop-ups** (`scenes`) start a local window. `float` and `scene` read no input except a click to close. `stage` (Windows) lists process ids and window titles to find the window Claude Code runs in, and reads the mouse position to fade the speech bubble; it stores none of this and lets every click through. Only the opt-in `glass` style reads the screen: it copies the strip behind the scene a few times a second, in memory, to bend the picture, and never saves or sends it.
- **The companion** (`watch`, Windows) runs only after you start it, until you quit it or sign out. Every 15 seconds it reads the same logs as the hook and writes the same counters. It makes no network calls and does not add itself to start-up.
- **The plugin's commands** (`/footprint:...`) are answered by the plugin's module (`hooks/register.js`), which runs the plugin's launcher, `scripts/fp`, for those commands only and shows you what it prints. If the module cannot, a `UserPromptExpansion` hook for the same commands does it. If hooks are off or fail too, a command runs the launcher itself, and that is the only program it pre-approves.
- **The Claude app display** (`hooks/register.js`) reads the same two files as the VS Code extension below, plus its own pictures. The module handles only the end of a turn, the drawing of the space above the prompt, and the plugin's own commands, so it never sees, approves or changes a tool call. It makes no network calls, and keeps one thing, the time of the last scene it played, in Claude Code's plugin store.
- **The VS Code extension** reads two files in `~/.footprint` (the status line and the last milestone) and makes no network calls. Its panel is a webview with a strict content security policy: no remote content, scripts only from the extension. Its folder setting accepts only a local absolute path and cannot be set by a workspace.

## What it is not

Not a sandbox, and not a measurement: energy, water and CO2e are estimates with wide ranges. The team edition's privacy floor (groups under 5 people are never shown) protects colleagues from each other on the page; it does not hide anyone's usage from the organisation's admins, who already have it.
