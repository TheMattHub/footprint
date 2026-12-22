# Footprint beyond Claude Code: design

```
Goal: one Footprint for every coding agent that logs its own token use, at zero model tokens
 ├─ 1 One scan of every tool's log folder -> Claude Code, Codex CLI, Gemini CLI in one ledger
 ├─ 2 Codex reader               -> exact per-turn tokens from ~/.codex/sessions
 ├─ 3 Gemini CLI reader          -> exact per-message tokens from ~/.gemini/tmp/*/chats
 ├─ 4 Factors for GPT and Gemini -> energy for non-Claude models, same price-ratio proxy
 └─ 5 One hook, three harnesses  -> `fp hook` in each tool's Stop/AfterAgent hook; README table
```

Written 2026-12-21 while Matteo was away. Decisions marked **(my call)** are open for him to reverse.

## Intent

Matteo wants Footprint usable well beyond Claude Code: by him and close colleagues first, then the company, then people online who install it for themselves or their own company. They use Claude Code, the Claude chat apps, ChatGPT, other coding agents and, for some individuals, local models. His constraints, in his words: "one workflow, one thing that plugs into everything", "keep it lean, keep it cool", and "very light when it comes to token expenditure… we don't want this plugin to be something people switch off because it eats their tokens."

This supersedes the v0.2 design doc's non-goal "vendors other than Claude in v1" (his instruction of 2026-12-21).

## The one workflow

**Footprint reads each tool's own local usage log into one ledger. Hooks only trigger a read and display a message.**

- One ledger (`~/.footprint/ledger.sqlite`), one CLI (`fp`), one impact model, one set of packs and faces.
- A **source** is a root folder (relocatable by the tool's own env var) and a line parser that turns one log line into the ledger's usual record: id, day, model, input, output, cache write, cache read. Files are not classified: each line's shape says which tool wrote it (Codex lines carry `payload`, Gemini lines `type:"gemini"`, the rest is Claude). Gemini subagent logs have no telltale file name, which is why. **(my call)**
- Every hook fire scans all roots for files changed in the last 7 days (also the first-run backfill), then the transcript it was given, if any. Receipts scan their own period (at least 7 days), the report 30. Walking all roots takes about 40 ms on this machine (1,368 files), so there is no throttle and no per-tool rule. **(my call; supersedes the 10-minute throttle drafted below)**
- The same `fp hook` command is registered as each tool's after-response hook, run as `python3 <clone>/plugins/footprint hook` outside Claude Code (no bash, works on Windows). It prints nothing or one `{"systemMessage": …}` line. Nothing enters the model's context, so it costs zero model tokens. Verified in both tools' source: empty stdout is accepted; Codex shows `systemMessage` as a warning, Gemini "displayed immediately to the user".
- `fp` (receipt, report, status line) shows the combined total across tools. Today's number in Claude Code's status line includes Codex and Gemini use too.

## Sources in scope

| Tool | Log (default, on by default) | Tokens | Hook |
| --- | --- | --- | --- |
| Claude Code | `~/.claude/projects/**/*.jsonl` | exact: input, output, cache write, cache read | Stop → systemMessage; status line |
| Codex CLI | `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl` | exact per turn: `event_msg`/`token_count`, `info.last_token_usage` | Stop → systemMessage |
| Gemini CLI | `~/.gemini/tmp/<project>/chats/session-*.jsonl` | exact per message: `type:"gemini"`, `tokens{…}` | AfterAgent → systemMessage |

Codex details, checked against 26 real session files on this machine:
- The model is on an earlier `turn_context` line, not on the token line. The reader keeps the last model per file in the ledger's key-value table, so incremental reads stay correct.
- `cached_input_tokens` is part of `input_tokens`, and `reasoning_output_tokens` is part of `output_tokens`. The record is: input = input − cached, cache_read = cached, output = output (reasoning included), cache_write = `cache_write_input_tokens` (also part of `input_tokens`; newer versions only, and taken off input).
- About 11% of `token_count` events repeat the previous running total; they are skipped. The id is `codex:<latest session_meta id>:<running total>`. A forked session's file starts with its own `session_meta`, then its parent's, then replays the parent's steps with identical usage and new timestamps (234 replayed steps on this machine, about 5% of output); keying on the latest id counts them once. The ledger matches an independent sum with that same rule over all 26 files exactly, read whole or in two appends.
- One session ends with an event whose running total equals the context window and whose turn usage is 0: it adds nothing.
- Newer Codex versions also write `token_usage_record` lines. None exist on this machine, so the reader ignores them **(my call)**. That also rules out counting one turn twice. Revisit when real files show them.
- Compressed `.jsonl.zst` rollouts (an off-by-default Codex feature) are skipped: Python's standard library cannot read zstd before 3.14.

**Update, 2026-12-22 (0.5.0).** Both tools now install Footprint themselves, checked with Codex 0.179.0 and Gemini CLI 0.74.1 (`tests/real_clis.py`):
- Codex reads `.claude-plugin/marketplace.json` and prefers `.codex-plugin/plugin.json`, which points at `hooks/codex.json`. On Windows it runs `commandWindows` through `cmd` and escapes any quotes in it, which `cmd` does not understand; `cd /d` takes a path with spaces unquoted, hence that form and `scripts/fp.cmd`.
- Gemini CLI wants `gemini-extension.json`, `hooks/` and `commands/` in the repository's root. It runs hooks in PowerShell on Windows, hence `scripts/fp.js`. It disables an extension whose files changed after the install, so nothing, not even `__pycache__`, may be written there. Installing from GitHub takes the latest published release instead of `main`, and its single attached file if there is exactly one: never publish a release whose only attachment is the `.vsix`.
- A typed command is answered by blocking the prompt (`UserPromptSubmit`, `BeforeAgent`), like `answer` in Claude Code: zero model tokens.
- Codex writes `token_usage_record` next to `token_count`, with the same usage; the reader still ignores the former.

Gemini CLI was not installed when this was first written, so its reader is built from the source code (`chatRecordingService.ts`) and tested on synthetic fixtures only. The README says so. Mapping: `tokens.input` is `promptTokenCount`, which includes `cached`; `output` is `candidatesTokenCount`, which excludes `thoughts` (billed as output); `tool` is `toolUsePromptTokenCount`. The record is input = input − cached + tool, cache_read = cached, output = output + thoughts. A message line is re-appended when its tokens arrive, so ids repeat and the max-upsert keeps one; `$patch`/`$rewindTo` lines edit history and carry no new usage.

## Model families and factors

Energy scales by the list-price ratio to the model the energy figures were built on (Opus 4.5, $5/$25), one multiplier per family, the mean of the input and output ratios **(my call)**. `core.FAMILIES` matches names (first match wins, specific before general); multipliers and prices live in `factors.json` (revision 2026-12-21.3):

| Family | Matches | Price used ($ in/out per M) | Multiplier |
| --- | --- | --- | --- |
| fable | fable | Fable 5.2, 8/40 | 1.6 |
| opus, sonnet, haiku | unchanged | Opus 4.5 reference | 1.0, 0.6, 0.2 |
| gpt-codex | codex | gpt-5.3-codex, 1.75/14 | 0.46 |
| gpt-small | gpt + luna, mini or nano | gpt-5.6-luna, 0.20/1.20 | 0.044 |
| gpt-mid | gpt + terra | gpt-5.6-terra, 2/12 | 0.44 |
| gpt | gpt- | gpt-5.5, 5/30 | 1.1 |
| gemini-pro | gemini + pro | gemini-3.1-pro, 2/12 | 0.44 |
| gemini-flash | gemini + flash | gemini-3.8-flash, 0.75/3.75 | 0.15 |

Claude multipliers stay on the Opus 4.5 reference even though Opus 5.5 is now $4/$20: a price cut is not an energy cut, and changing them would move every existing number. Models without an official price (gpt-5.2-codex, gpt-5.4, codex-auto-review) take their family's price. Across vendors a price ratio is a weak proxy; the README says so.

## Out of scope for this run

Each was weighed and left out because it needs a second workflow or a guess the honest-numbers rule can't carry. They are options for Matteo, not decisions against them.

- **Claude and ChatGPT chat apps (web, desktop, mobile).** Nothing on disk, and no zero-token way to show a message inside them. Their data exports hold text but no token counts. An estimate from text would miss the conversation history re-sent every turn (the largest part), system prompts, hidden reasoning, files and search results: a large, unknown undercount. Coverage today: Claude Team and Enterprise usage, including chat, appears on the team page through the spend CSV. Individuals can use AI Wattch (a browser extension). *Cost of leaving it out:* chat-only users get no personal number. *If wanted later:* `fp import <export.zip>` labelled "lower bound".
- **Local models (Ollama, LM Studio, llama.cpp, Jan).** None stores token counts by default. Ollama's server log has per-request durations (on Linux only in journald). Energy would be device watts × time, with the wattage guessed unless an NVIDIA GPU can be read. That is a second calculation path with a different water scope. *Cost:* local users get nothing. *If wanted later:* an Ollama-log source that stores Wh directly, with a wattage band in the factors file.
- **Cursor, GitHub Copilot CLI, Aider.** Cursor's local token fields are always 0; Copilot CLI's are unverified; Aider logs tokens only with an opt-in flag.
- **An MCP server or chat-app tool.** Its tool definition would be sent to the model every turn: tokens forever. That breaks the token rule.

## Constraints kept

- Standard library only; Python 3.8+.
- No schema change: ids get a source prefix (`codex:`, `gemini:`). Claude Code ids keep their current form, so existing ledgers stay valid.
- Parsers never raise: anything unexpected returns no record.
- The hook stays fast: one walk of all roots (about 40 ms here) plus the new bytes.
- Every root is overridable by env (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `GEMINI_CLI_HOME`), and tests point all of them at temp folders.
- Fixtures use real field shapes with synthetic numbers; no real session lines are committed.
- Footprint never edits another tool's config. The README gives the hook snippet for each tool.

## Built (2026-12-21)

- Ledger readers, scan of all roots, families and factors, `plugins/footprint/__main__.py` launcher, tests (fixtures for Codex, a Codex fork, Gemini, and a receipt across all three tools run without bash).
- README: "Works with" table, Codex and Gemini hook snippets (from their docs and source; not run end to end), chat apps and local models.
- Not done: the v0.2 design doc's coverage table (a Claude Doc; left for Matteo).
