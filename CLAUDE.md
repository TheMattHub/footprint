# Thirsty Tokens: notes for Claude Code

- Design doc v0.2 is the spec (Claude Doc "Footprint design doc v0.2"). Milestones M0–M2 are built; next: M3 polish, M4 public release.
- The product was called Footprint until 0.6.0. Still named footprint on purpose: the repo, the Python package, the `~/.footprint` data folder, the `FOOTPRINT_*` variables and the extension's `footprint.*` setting ids. Renaming those would lose people's counts and settings.
- Python 3.8+, standard library only. Keep it that way.
- Tests: `python3 -m unittest discover tests`. Run them before every commit.
- The Stop hook must never fail or print anything except one JSON line with `systemMessage`.
- Never write personal identifiers from the team CSV to disk. `tests/test_footprint.py::TestTeam` guards this.
- Packs: plain text, one line per message. Shipped lines roast usage, never people; no death/self-harm lines.
- Before the first push: `claude plugin validate .` and install locally with `claude plugin marketplace add ./`.
