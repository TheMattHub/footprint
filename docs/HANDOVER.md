# Handover (updated 2026-12-21, second autonomous run)

Read this first when resuming. Designs, with every decision marked **(my call)**:
- [Portability](superpowers/specs/2026-12-21-portability-design.md): Codex CLI and Gemini CLI.
- [Fancy mode, live roasts, team page](superpowers/specs/2026-12-21-fancy-mode-and-team-design.md).

## Done

- Earlier: Windows test fixes, status line in L and g/kg CO2, README banner, auditor faces by tier.
- Portability: one ledger reads Claude Code, Codex CLI and Gemini CLI logs; `python3 <clone>/plugins/footprint <cmd>` runs without bash; README has the Codex and Gemini hook snippets. Codex checked on 26 real sessions; Gemini from source only.
- Fancy mode (`fp fancy scene|float|off`, preview `fp popup [scene] [--float]`): a pixel-art pop-up on each milestone, zero tokens. Five scenes (tree burns, lake drains to a data centre, glacier melts, squirrel with a leaking battery, polar bear's floe melts); they escalate with the day's tier. `float` has no background (Windows and macOS). Checked on this machine: bottom right, on top, takes no focus, closes in about 10 s, survives the bash launcher. Not seen by eye: the screen was locked during the run, so I checked frames as PNG contact sheets and the window via Tk.
- Live roasts (`fp roast on|off`): Haiku writes the next milestone line in the background; about 1,300 tokens and 0.4 to 0.9 mL of water each, shown on the line and counted in the ledger. Footprint sends today's numbers; Claude Code adds its usual context (account email, environment).
- Matteo's own settings: evil mode on; fancy and roast are off until he tries them. The installed plugin is updated to 0.2.0: restart Claude Code to load it.

## For Matteo to decide

1. **Try both pop-up styles** and pick: `/footprint popup tree` and `/footprint popup tree --float`. Then `/footprint fancy float` (or `scene`) to turn it on.
2. **Live team page**: a Team plan has no usage API (verified). Options: keep the monthly CSV; run a small company collector for Claude Code telemetry (Code only, needs privacy review); or Enterprise. Details in the fancy-mode design, section 3. Nothing built.
3. From the portability run: price-ratio multipliers for GPT and Gemini; chat-app and local-model estimates left out; the Codex hook not yet tried in Codex itself.

## Next

Nothing in progress. Candidates: Matteo's pick of pop-up style; the team-page option he chooses; M3 polish and M4 public release per CLAUDE.md.
