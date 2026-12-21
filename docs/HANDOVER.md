# Handover: portability work (2026-12-21)

Matteo was away; this ran autonomously. The design, with every decision marked **(my call)**, is in [docs/superpowers/specs/2026-12-21-portability-design.md](superpowers/specs/2026-12-21-portability-design.md).

## Goal (Matteo's words, condensed)

Make Footprint usable beyond Claude Code, by him, colleagues, the company and the public. One workflow that plugs into everything, lean scaffolding, and near-zero token cost (nothing automatic may spend model tokens).

## Done

- Earlier in the session: Windows test fixes, status line "Today: 💧 L · 🌳 g/kg CO2", README banner (docs/banner.svg from tools/banner.py), auditor faces by day tier. Pushed.
- Portability (this phase):
  - One ledger reads Claude Code, Codex CLI and Gemini CLI logs. Each line's shape says which tool wrote it; every hook or command scans all three folders (hook: 7 days, about 40 ms; receipts and report: their period).
  - Codex reader checked on 26 real sessions: matches an independent sum exactly, whole or in two appends. A forked session's file replays its parent's steps; they are counted once (keyed on the parent's session id).
  - Gemini reader from Gemini CLI source; synthetic fixtures only (not installed here).
  - Families and multipliers for GPT, Codex, Gemini, Fable (price-ratio proxy, sources in factors.json, revision 2026-12-21.3).
  - `python3 <clone>/plugins/footprint <cmd>` runs without bash (for Codex, Gemini, Windows).
  - README: "Works with" table, Codex and Gemini hook snippets (checked against both tools' source: empty stdout accepted, systemMessage shown to the user only), chat apps and local models.
  - Real ledger backup before new folders were read: ~/.footprint/ledger.backup-2026-12-21.sqlite.

## For Matteo to decide

1. **Multipliers for non-Claude models** (spec, "Model families"): price ratio to Opus 4.5, mean of input and output. Cross-vendor this is a weak proxy. Alternative: leave GPT and Gemini unestimated (counted only).
2. **Chat apps** (Claude, ChatGPT): an `fp import <export.zip>` estimator, labelled "lower bound". It needs a second workflow and misses most tokens (history re-sent every turn). Left out.
3. **Local models**: an Ollama-log source storing Wh from request time × a wattage band. A second calculation path. Left out.
4. Not run end to end: the Codex and Gemini hooks in the real tools. Try the README snippet in Codex once.
5. The v0.2 design doc (Claude Doc) still lists other vendors as a non-goal; its coverage table is not updated.

## Next

Nothing in progress. If resuming: try the Codex hook on this machine (Codex is installed), then M3 polish / M4 public release per CLAUDE.md.
