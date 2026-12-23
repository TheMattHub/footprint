# Footprint AI: notes for Claude Code

- Design doc v0.2 is the spec (Claude Doc "Footprint design doc v0.2"). Milestones M0–M2 are built; next: M3 polish, M4 public release.
- The product is called Footprint AI. The plugin, the marketplace and the commands are `footprint`; the VS Code extension is `footprint-ai`, because its store requires unique names and has a "Footprint" already.
- From 0.6.0 to 0.14.0 it was called Thirsty Tokens. Keep the `renames` entry in `.claude-plugin/marketplace.json`: it moves those installs over. Never rename the `~/.footprint` data folder, the `FOOTPRINT_*` variables or the `footprint.*` setting ids: people would lose their counts and settings.
- Python 3.8+, standard library only. Keep it that way.
- Tests: `python3 -m unittest discover tests`. Run them before every commit.
- The Stop hook must never fail or print anything except one JSON line with `systemMessage`.
- Never write personal identifiers from the team CSV to disk. `tests/test_footprint.py::TestTeam` guards this.
- Packs: plain text, one line per message. Shipped lines roast usage, never people; no death/self-harm lines.
- Before the first push: `claude plugin validate .` and install locally with `claude plugin marketplace add ./`.
