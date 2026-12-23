# Fancy mode, live roasts and a live team page: design and roadmap

```
Goal: a Footprint people notice and talk about, for Matteo, then colleagues, then the company
 ├─ 1 Pop-up scenes (opt-in, 0 tokens)   -> built: 5 scenes, framed or floating, auditor's face
 ├─ 2 Live roasts (opt-in, ~1.3k tokens) -> built: Claude writes the next line; cost shown, counted
 ├─ 3 Live team page                      -> built for Enterprise (Analytics API); Team keeps the CSV
 └─ 4 More scenes and polish              -> bear floe built; per-scene odds by tier next
```

Written 2026-12-21 while Matteo was away. Decisions marked **(my call)** are open to reverse.

## Intent

Matteo: the milestone line is "a little bit of a note, side note, written in gray". He wants something that pops up, surprises and engages: the auditor in a dialog box, the lake drying or being piped away, a squirrel with a battery, a tree that sprouts and burns to its roots, a mountain sliding in and melting. It may "customize your harness", but "if it doesn't happen, it looks the same". An opt-in mode may spend tokens for this. Later: "if the pop-up is actually without a background ... it will feel cooler", so try both, with and without.

## 1. Pop-up scenes (built)

- `footprint/popup.py`, tkinter only (standard library). The hook prints the text message first, then starts the pop-up as a detached process, so a reply is never delayed and the text is never replaced.
- Five scenes (tree, lake, glacier, squirrel, bear), five seconds each, then a hold, then a fade; a click closes. Scenes are pure functions of progress `t` (rows of colours), so tests and previews need no display.
- Styles: `scene` (framed, sky and meadow) and `float` (no background: a transparent window colour on Windows and macOS, the pieces stand on a strip of turf). Linux falls back to `scene` **(my call: X11/Wayland transparency is unreliable)**.
- The auditor is drawn in pixel art, not emoji (Tk renders colour emoji poorly): the mouth and brows sour by tier, the skin reddens in evil mode, horns appear at evil tier 3.
- Never shown without a display (SSH, headless). Checked on this machine: bottom right, on top, no focus taken, closes in about 10 s.
- Sprites moved to `footprint/art.py`, shared with the README banner.
- Works the same from Claude Code, Codex and Gemini, since it starts from the shared hook.

Not chosen: a Claude Code mod (toast or panel) would look native but only in Claude Code; a VS Code webview needs an extension. Both are second workflows.

## 2. Live roasts (built)

- `footprint/roast.py`. After a milestone, a detached `claude -p` call writes the next line; the next milestone shows it with "(This roast cost 0.4 mL of water.)". The first milestone of a day uses the packs.
- The call is trimmed: Haiku, no tools, no MCP servers, no skills or user settings, no extended thinking, a replacement system prompt, no session saved. Measured: about 1,230 input and 50 output tokens, about 2 s. First untrimmed try: 15,600 input and 700 thinking tokens.
- The roast's tokens go into the ledger as `roast:<uuid>`, so they count in the footprint.
- Sent to the model: Footprint's prompt holds today's numbers and the tone only. Claude Code adds its own context to every call (checked: the account email and environment info), which goes to Anthropic as in any session; the README says so.
- Known quirks: a roast quotes the numbers from the milestone before it; the day's last roast is paid for (about 0.4 to 0.9 mL of water) but never shown.
- Checked end to end through a real Claude Code Stop hook: the pop-up outlives the hook, the roast is written, and the roast leaves no transcript, so its tokens are counted once.
- Safety: the system prompt carries the pack rules; `clean()` drops lines that are too long or contain death or harm words. A failure leaves the packs in charge.
- No recursion: the roast's own Claude Code session runs the user's hooks (`--bare` would skip them, but it needs an API key), and Footprint's hook exits at once when `FOOTPRINT_INNER` is set. Other hooks the user has still run for that call **(known cost)**.
- Needs the `claude` command, so Codex-only and Gemini-only users keep the packs **(my call: one backend)**.

## 3. Live team page (designed; Matteo decides)

Verified (Anthropic docs, 2026-12-21): a claude.ai **Team** plan has no usage API. The Admin API, the Usage and Cost API and the Claude Code Analytics API do not return Team-seat usage, and the Enterprise Analytics API is Enterprise only. The spend CSV is the only source that also covers chat.

The only automatic per-user feed on Team is **OpenTelemetry from Claude Code**. An Owner can push `CLAUDE_CODE_ENABLE_TELEMETRY=1` and an OTLP endpoint to every seat through server-managed settings. The metric `claude_code.token.usage` carries a `type` (input, output, cacheRead, cacheCreation), the `model` and `user.email`, exported every 60 s. Caveats: an endpoint delivered this way can show users an approval dialog; it covers Claude Code only, not chat.

Options:

| Option | What it takes | Covers | Privacy |
| --- | --- | --- | --- |
| A. Keep the CSV, monthly | Owner exports, runs `fp team` | chat + Code | best: nothing new collected |
| B. `fp collector`: a small OTLP/HTTP receiver | a server the company runs; managed settings | Code only, live | it receives emails; it would store only day × model totals and a count of distinct users (privacy floor), never identifiers |
| C. Move to Enterprise | a plan change | chat + Code, daily | Anthropic's analytics API |

**Decided by Matteo (2026-12-21): build C's client now (`team --api`), keep A for Team plans; B not built.** Built: `team --api` reads `/v1/organizations/analytics/usage` grouped by actor, product and model in 1-day buckets (user actors only, so API keys never count as people), with exact token types; the k-floor is applied per cell (day × product × model family) before anything is summed, so every number on the page, and every difference between two daily rebuilds, is a sum of cells of k or more people (two earlier fixes, dropping or merging quiet days in the chart, still leaked by subtraction); the totals are then a lower bound, and the page says so; the page reloads hourly and a daily cron or Task Scheduler run rebuilds it. Tested on synthetic responses shaped from the API reference; not run against a live organization. If Team plans ever get the API, the same command works.

Known limit of the CSV path: two overlapping exports (for example month-to-date on two different days) can be subtracted. The floor holds per export, not across exports, so owners should export whole months.

Earlier recommendation: A now, B if the team wants a live page. B is a central collection of colleagues' usage: in Italy and the EU it needs the works council and privacy review in `docs/rollout.md` first. Not built, because it collects colleagues' data and runs a server: both are Matteo's call.

Personal messages never needed any of this: each colleague's own plugin reads their own logs live.

## 4. Next (roadmap)

1. Done: a fifth scene, the polar bear on a shrinking ice floe.
2. Matteo picks `scene` or `float` after trying both; the other could stay as an option or go.
3. Odds per scene by tier (for example, the tree burns only at tier 2 and up).
4. Live roasts for Codex/Gemini users through their own CLIs, only if asked.
5. Option B above, if Matteo chooses it.
6. M3 polish and M4 public release per CLAUDE.md.

## Constraints kept

Standard library only; Python 3.8+. The hook prints at most one `systemMessage` line and never fails; pop-up and roast are detached and swallow their own errors. Zero tokens by default. Shipped and generated lines roast usage, never people.

## 5. The "stage" style and zero-token commands (built 2026-12-22)

- **Why.** The first pop-ups were flat boxes on top of the screen. `stage` makes the IDE window the set: full width, see-through water and smoke, trees at different depths, the auditor climbing up from the status bar.
- **How.** `stage.ops()` is a pure function of time that lists sprites to draw; `gdi.py` draws them through `ctypes` (AlphaBlend and UpdateLayeredWindow, the per-pixel transparency Tk lacks). Still standard library only. The window is click-through and sits just above the IDE in the window order, not on top of everything.
- **Which window.** The hook walks up its parent processes to the one that owns a window; the project name in the title picks between several. In the Claude app (`CLAUDE_CODE_ENTRYPOINT=claude-desktop`) it falls back to the app's window by name, because Git Bash can cut the chain of parents.
- **Cost.** 30 frames a second; 1 to 4 s of CPU per play, water being the dearest.
- **Commands.** `/footprint` used to cost a model turn that re-read the whole conversation to repeat a receipt. A `UserPromptExpansion` hook now answers and blocks the expansion; if it fails, the command expands as before. `disable-model-invocation` keeps the description out of every session (82 tokens, measured), so Claude cannot run the command on its own.
- **One scene, once.** `last-milestone.json` says whether a pop-up is playing; the extension then leaves its panel alone.

## 6. Useful, calm, pretty (built 2026-12-22, second round)

- **Growing milestones.** 1, 2.5 and 5 times 200 Wh, then every doubling. On one month of real use this turns 20 to 106 messages a day into 4 to 7. Since 0.13.0 the gaps grow by 500 Wh each time instead of doubling, so that a heavier day shows more: 5 to 10 on the same days. `scenes often` and `scenes rare` divide or multiply every amount by four; the auditor's mood follows the energy, not the count.
- **Advice.** The Stop hook compares what the chat reads per step now with what it read at first, from the two ends of the session log (about 3 ms). In 69 real sessions a chat began near 57k tokens per step and the median step of long ones read 200k to 300k. Levels 150k, 300k, 600k; growth of at least 2.5; one remark per level per chat. It plays its own scene, a pile of paper that gets swept away. Claude Code only: the other tools log context differently.
- **Glass.** Refraction needs the pixels behind the overlay. A thread copies them (75 ms of waiting per copy, no CPU time); the overlay is excluded from its own copy with SetWindowDisplayAffinity, which also hides it from screenshots. Opt-in for both reasons.
- **macOS.** `quartz.py` draws the same scenes with CoreGraphics. No Mac at hand: GitHub's runner checks that a window opens and the pixels are right. `fancy on` stays with `float` there until someone has watched it.
- **Held: a tree that wilts through the day.** Charming, but always running, and not what the plugin is for. If wanted: opt-in, in the VS Code panel, redrawn only when the numbers change, with a choice of species.

## 7. In the Claude app (built 2026-12-22)

- **Why.** People may stop using IDEs. Matteo chose: the Claude app's Code tab first, then a standalone tray companion. This reverses "a second workflow" as the reason against a mod in section 1.
- **How.** `hooks/register.js` draws the day's line in the band above the prompt and reads only `~/.footprint`. It draws on the desktop surface alone; the terminal has the status line and VS Code the extension.
- **When it looks.** At the end of each turn and once a minute. It does not hook `classic.Stop`, because Claude Code's built-in guard skips that hook for user-installed mods on Team and Enterprise.
- **Scenes.** The app draws a PNG as a still, so `tools/scenes.py` also writes SVGs whose layers switch on over time. They play only in the `editor` style; other styles have their own pop-up.
- **Not checked.** The line has been seen in the real app on Windows; the scene has not, and nothing has been tried in the Mac app.

## 8. By the clock: the Windows companion (built 2026-12-22)

- **Why.** The second half of the choice in section 7: numbers and scenes that need no IDE, no chat and no particular app.
- **How.** `watch.py` counts from the same logs as the hook, every 15 seconds; `tray.py` is the icon and its menu, in ctypes. One per data folder, held by a named mutex, which Windows releases if the process dies.
- **No double scenes.** The companion keeps its own milestone count, so the hook still writes its message in the chat. While the mutex exists, the hook leaves the milestone scene to the companion; advice stays with the hook, which alone sees the chat.
- **Left out on purpose.** Starting with Windows, an installer, macOS. Decide after living with it.
- **Seen on a real desktop (Windows 11, 2026-12-22).** Icon, tooltip and scene work. Windows put the icon behind the `^` arrow where it was missed at first, hence the notification at the start. It can be dragged out, but only to beside the clock.
- **Not checked.** Whether it outlives the app it was started from.

## 9. Answering the command (changed 2026-12-22)

- **Why.** Blocking the expansion costs no tokens, but Claude Code shows the answer under "Prompt blocked by a hook", which reads like an error.
- **How.** `hooks/register.js` answers `command.run` for the plugin's own command with `isTextDisplayOnly`, so the text is drawn and never sent to the model. It gives `fp answer` the same input as the hook, on stdin. An older Claude Code, a missing Python or any error passes the command on to the hook, as before.
- **Not checked.** Nobody has seen it in the real app yet.
