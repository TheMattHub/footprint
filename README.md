<p align="center"><img src="docs/banner.svg" width="100%" alt="Pixel-art banner: a sunny valley where a pine is on fire, the lake drains through a pipe into an AI data centre, a squirrel carries a battery towards a petrol puddle, a polar bear sits on a melting ice floe, and in the status bar below, a green-visored auditor notes that the glaciers are watching."></p>

# Footprint AI

An environmental receipt for your AI coding tokens. Footprint AI estimates the energy, water and CO2e behind your Claude Code, Codex CLI and Gemini CLI use and puts it in your status line, with gentle (or, if you ask for it, evil) commentary.

```
Today: 💧 11.6 L of water · 🌳 620 g CO2 ▂▃▅▇ · The glaciers are watching.
```

- **Zero model tokens.** Arithmetic runs in a local script; messages are pre-written. In Claude Code even the plugin's commands are answered by the plugin itself, before the model is called. Three exceptions: live roasts, if you turn them on; the total of a [project](#claude-code-projects) or of [one chat](#one-ordinary-chat), when you ask for it; and the two sentences, about 100 tokens, that tell Claude those totals exist.
- **Local only.** Reads the token counters each tool already writes to its own folder (`~/.claude/projects`, `~/.codex/sessions`, `~/.gemini/tmp`). Stores counters, never prompts. No network calls.
- **Honest numbers.** Every figure is an estimate with a low–high range. No model vendor publishes per-token energy data, so the ranges are wide on purpose.
- **Team edition.** An anonymous team page from the claude.ai spend export (Team and Enterprise), or live from the Enterprise Analytics API, with a privacy floor that refuses to show any group smaller than 5 people.

## Install (personal)

If you have it under its old name, Thirsty Tokens, do [this](#coming-from-thirsty-tokens) instead.

```bash
claude plugin marketplace add TheMattHub/footprint
claude plugin install footprint@footprint
```

Then, once, inside Claude Code:

```
/footprint:display statusline
```

Needs Python 3.8+ (standard library only) and bash (Git Bash on Windows, which Claude Code already uses).

In Claude Code you can type `/footprint` to see all six commands and pick one.

### Coming from Thirsty Tokens

That was this plugin's name until version 0.15. Your counts and settings are in `~/.footprint`, which kept its name, so they carry over whichever tool you use.

| Tool | What to run |
| --- | --- |
| Claude Code | `claude plugin marketplace update thirsty-tokens`, then restart Claude Code (once more if the new commands are missing). It replaces the old plugin by itself, so do not install anything. The marketplace keeps its old name on your machine; that is harmless. |
| Codex CLI | `codex plugin remove thirsty-tokens@thirsty-tokens`, then `codex plugin marketplace remove thirsty-tokens`, then [install](#codex-cli) |
| Gemini CLI | `gemini extensions uninstall thirsty-tokens`, then [install](#gemini-cli) |
| VS Code | Uninstall the Thirsty Tokens extension, then install Footprint AI |

The commands are now `/footprint:...` instead of `/thirsty-tokens:...`, and `footprint` instead of `thirsty`. If the companion by the clock is running, start it again (`/footprint:display watch`). Scripts and scheduled jobs that call `plugins/thirsty-tokens` must now call `plugins/footprint`.

### Works with

| Tool | Usage counted | Auditor's messages | Status line |
| --- | --- | --- | --- |
| Claude Code | yes | yes | yes |
| Codex CLI | yes | yes | no; type `footprint` |
| Gemini CLI | yes | yes | no; type `/footprint` |
| Claude, ChatGPT and Gemini apps | no (no local logs; see below) | no | no |
| Local models (Ollama, LM Studio) | only through Claude Code or Codex; tokens only | no | no |

There is one ledger for all tools. Each time any hook or command runs, it reads whatever any tool has written since the last run, so Codex and Gemini use also shows up in Claude Code's status line and receipts without installing anything there. Installing it there adds the auditor's messages and the commands inside those tools.

### Codex CLI

```bash
codex plugin marketplace add TheMattHub/footprint
codex plugin add footprint@footprint
```

Start Codex and trust the two hooks when it asks (or later, with `/hooks`). Then type `footprint`, without a slash, as your message: `footprint week`, `footprint auditor evil`, `footprint report --open`. One hook counts tokens after each reply; the other recognizes these commands and answers before the model is called. Any other message goes through untouched.

### Gemini CLI

```bash
gemini extensions install https://github.com/TheMattHub/footprint
```

Then use `/footprint`, `/footprint week`, `/footprint:auditor evil` and so on. Gemini CLI shows the answer under "Agent execution blocked", because blocking the prompt is how the hook answers without calling the model. The "This request failed" line after it is part of the same thing and harmless.

If you added the hook by hand before version 0.5, delete it from `~/.codex/hooks.json` or `~/.gemini/settings.json`, or every message may be handled twice.

In both tools the messages are shown to you only, never to the model. [`tests/real_clis.py`](tests/real_clis.py) installs Footprint AI in the real Codex CLI and Gemini CLI on Windows, macOS and Linux and checks the counts against a fake model server. Reminders to start a new chat work in Claude Code only, and live roasts need the `claude` command.

### Any other terminal

```bash
git clone https://github.com/TheMattHub/footprint ~/footprint
python3 ~/footprint/plugins/footprint today      # receipt; also week, month, report --open
```

On Windows, write `python` instead of `python3`.

### Claude Code projects

The main chat of a [Claude Code project](https://code.claude.com/docs/en/claude-projects), and its cloud threads, run on Anthropic's machines. They load only the plugins of your claude.ai account, and they leave no token log where the plugin could read it, so there is no running line, no milestone and no scene. (A thread that runs on your own computer counts as usual.)

What works there is asking. Turn the plugin on at [claude.ai/customize/plugins](https://claude.ai/customize/plugins), then ask in the project for "the project's footprint":

```
This project so far: 💧 36.9 L (range 6.3–164.2) of water · 🌳 2.0 kg (range 0.4–5.5) CO2
13 chats, 180.7 million tokens. Estimates, not measurements.
🧐 12.2 tree-days of CO2. The tree asks to be added to the project.
```

Claude looks up the totals that Claude Code keeps for each chat, and the plugin's script does the arithmetic. This costs about 1,000 tokens a chat, plus what Claude re-reads of the conversation you ask in. You can ask Claude to schedule it, once a day for example. The result is not added to the numbers on your computer. Two limits: a chat that switched models is counted as its latest one, and a main chat that was restarted and has started no thread since can be missed when you ask from a thread.

### One ordinary chat

With the plugin on in your claude.ai account, ask in the chat "how much water did this chat use?":

```
This chat so far: 💧 198 mL (range 34–883) of water · 🌳 11 g (range 2–29) CO2
About the same as 6.6 espressos of water · 5.4 km on an e-bike · 2 phone charges
Measured: 1,084,694 tokens in 6 steps. Water and CO2 are estimates, not measurements.
At API prices: $0.55 to $0.69. With a subscription you do not pay this.
Each step re-reads about 180,000 tokens. A new chat for the next topic, and turning off connectors and skills you do not use, make every step lighter.
```

The tokens are measured where Claude has its `explain-usage` skill. Elsewhere they are estimated from the steps and the length of the chat, with a wide range, and the answer says so. Asking makes Claude re-read the chat a few times, so ask once, at the end. The result is not added to the numbers on your computer.

### Chat apps and local models

The Claude, ChatGPT and Gemini apps keep no token counts on your machine, so Footprint AI cannot count them by itself; in a Claude chat you can [ask](#one-ordinary-chat). Team owners can use the team edition below with the Claude Team spend export; individuals can try [AI Wattch](https://github.com/AIWattch/AI-Wattch), a browser extension. Local models are not read directly yet. If you run one through Claude Code or Codex, its tokens are counted from that tool's log, but water and CO2 are not estimated (unless its name looks like a hosted model's): it runs on your own electricity, and a plug-in power meter gives a truer number than any estimate.

## Use

| Command | What it does |
| --- | --- |
| `/footprint:footprint` | Receipt for today; add `week` or `month` for longer |
| `/footprint:report` | Opens a local 30-day report: by day, by model, receipt |
| `/footprint:auditor` | The messages: `evil` or `gentle` (evil is opt-in and stays on your machine), `mute` (no jokes and no scenes; the numbers stay), `mute --week`, `unmute`, `tips on`/`off`, `roast on`/`off` |
| `/footprint:scenes` | The pixel art: `on`, `off`, `often`, `rare`, `normal`, a style, `screen 2` (where, on Windows), or `preview bear` |
| `/footprint:display` | Where the numbers show: `watch`, `watch stop` (Windows), `statusline` |
| `/footprint:team` | Team page, for owners: `spend.csv` from the admin export, or `--api [--days 30]` from the Enterprise Analytics API; add `--roast` for the roast line |

`auditor`, `scenes` and `display` typed alone show their options and change nothing. Everything also still works after `/footprint:footprint`, as in `/footprint:footprint evil`.

In Codex, type `footprint auditor evil` and so on, without the slash; in Gemini CLI, `/footprint:auditor evil`. In any terminal, run `python3 ~/footprint/plugins/footprint <command>` from a clone.

Milestone messages appear after a response when your day crosses 200 Wh, 500 Wh, 1, 2, 3.5, 5.5, 8 and 11 kWh (central estimate), and so on with ever wider gaps. The more you use, the more you hear: a 4 kWh day brings five, a 20 kWh day ten. `/footprint:scenes often` divides these amounts by four, which brings about twice as many messages and scenes; `scenes rare` multiplies them by four, for about half; `scenes normal` goes back. They are shown to you and never enter the model's context. Each one comes from the auditor, whose face sours as the day gets heavier: 🧐 🤨 😤, or in evil mode 😠 😡 😈.

**When to start a new chat.** An agent re-reads the whole conversation at every step, so a long chat makes everything in it dearer. When a Claude Code chat passes 150,000 tokens per step (then 300,000 and 600,000) and has grown to at least 2.5 times its starting size, the auditor says so, with both numbers, and suggests `/clear` if the task is done. It stays quiet in the chats of a Claude Code project, which Claude manages itself. At most three remarks per chat, computed on your machine for zero tokens. `/footprint:auditor tips off` stops them.

## Scenes and live roasts

**Scenes** are a few seconds of pixel art at a milestone, with the auditor speaking the line. New users have them on: one after the first reply, then one at each milestone, with no daily limit. `/footprint:scenes off` stops them, and `scenes rare` or `scenes often` changes how many come. The companion by the clock and the VS Code panel, which you add yourself, have their own switch: close the one, or untick `footprint.scenes` in the other. `mute` silences all of them. If you installed before 0.11, nothing changes until you choose. Setting `FOOTPRINT_SCENES=off` in the environment keeps them off for new users, for example across a company. A forest grows and burns, a lake drains into a data centre, a mountain range loses its snow, a squirrel runs past with a leaking battery, a polar bear's floe melts until it has to swim, or a rubber duck watches its bath go to a server. It costs zero tokens: the scenes are drawn by code.

![The stage style: a polar bear drifts across the bottom of the editor](docs/stage.gif)

| Style | What you see | Where it works |
| --- | --- | --- |
| `scenes stage` | The scene fills the bottom of your IDE or terminal window, edge to edge. The code shows through the water and smoke, and clicks go through to the editor. Point at the speech bubble to see what is under it. | Windows; macOS on request (new, please report) |
| `scenes glass` | `stage`, and the water bends the text under it while the air shimmers over the fire. To do this it copies that strip of the screen in memory while it plays (never to disk). The scene does not show up in screenshots or shared screens. | Windows |
| `scenes float` | A small scene without a background, in the corner of the window. Click to close. | Windows, macOS |
| `scenes scene` | The same in a small frame. Click to close. | Windows, macOS, Linux |
| `scenes editor` | No pop-up: the scene plays inside the app you work in, above the prompt in the Claude app or in the VS Code extension's panel. | Claude app, VS Code |

`scenes on` picks the richest style your system can draw, `scenes off` stops it, and `/footprint:scenes preview bear stage` previews one (scenes: `tree`, `lake`, `glacier`, `squirrel`, `bear`, `duck`), in the style and tone you have set unless you name another. `stage` finds the window Claude Code runs in, stays behind anything that covers it, and waits up to five minutes for you to come back to it. Pop-ups end by themselves after about ten seconds, take no keyboard focus, and stay away during presentations and full-screen games on Windows, over SSH and without a display. On macOS and Linux only the automated tests have run, so tell us how it looks there. `float` and `scene` need Python's tkinter, which most installs include (on Linux, `sudo apt install python3-tk`).

**Live roasts** (`/footprint:auditor roast on`) are off by default. They replace the hand-written lines with fresh ones from the smallest Claude model, written about today's numbers. This is the one feature that spends tokens: about 1,300 per roast, well under 1 mL of water, and each roast says what it cost and is counted in your footprint. Each roast is written in the background after a milestone and shown at the next one, so it never slows a reply. Footprint AI's prompt holds only today's numbers and the tone, never your prompts, code or file names. Like any Claude Code call, it also carries Claude Code's own session context (your account email and basic environment info) to Anthropic. It needs the `claude` command; lines that break the pack rules below are dropped, and the hand-written packs take over.

### By the clock (Windows)

`/footprint:display watch` puts the auditor's face in the notification area, so you need no IDE and no open chat. Point at it for today's water and CO2; click it for the 30-day report, a scene, where scenes play, evil mode, mute and quit. Windows may first hide it behind the `^` arrow, so a notification points to it at each start. To keep it in view, drag it from there to beside the clock, next to the Wi-Fi and volume icons (not among the app buttons). It counts every tool's logs every 15 seconds and costs zero tokens. At a milestone, the scene plays in the corner of the app where your agent last replied, else of the Claude app, else (none in view) of the screen you are using. To pick a screen instead, use "Scenes play on" in the menu, or `/footprint:scenes screen 2`; `scenes screen app` goes back. The first start of the day plays one for the milestones already passed; while it runs, the chat leaves milestone scenes to it, so nothing plays twice. A scene that comes while you are away from the keyboard waits until you are back. `watch stop` closes it. It does not start with Windows, and after a plugin update, run `watch` again to restart it with the new version. New, so tell us how it looks.

### Claude desktop app

In the Code tab of the Claude desktop app, the plugin shows today's water and CO2 above the prompt, so you need no status line there. With `/footprint:scenes editor`, the milestone scene plays in the same place for a few seconds. Nothing extra to install: it is a small [mod](https://code.claude.com/docs/en/plugins/mods/overview) inside the plugin, which only reads the files the plugin writes to `~/.footprint`, so it adds no tokens and no network calls. It needs a local session and Claude Code 2.1.286 or later in the app. The line has been seen working in the app on Windows; the scene there and the Mac app are untested, so tell us how they look. Chat and Cowork are not covered.

### VS Code extension

The [vscode/](vscode/) folder holds an extension that shows the same numbers inside the editor: today's water and CO2 in the status bar, and the scene and the auditor's line in its own panel at each milestone, without taking the keyboard from you. The panel also has today's numbers and a button that plays a scene. It only reads the two files the plugin writes to `~/.footprint`, so it adds no tokens and no network calls. It needs the plugin, which does the counting; the plugin does not need it. The two never play the same scene twice: when a pop-up plays, the panel stays where it is. Until it is on the Marketplace, build it with `cd vscode && npx @vscode/vsce package` and install the `.vsix` with **Extensions: Install from VSIX...**.

## Team edition

One anonymous page for the whole organization: total water, CO2e and energy, a line from the team pack, and breakdowns by product (chat, Claude Code, Cowork) and model family when every group has at least 5 people. People's own milestone messages don't need any of this: each person's plugin reads their own logs.

**Enterprise: live from the Analytics API.** The Primary Owner creates an Analytics API key with the `read:analytics` scope (claude.ai, Organization settings, API). Then:

```bash
export FOOTPRINT_ANALYTICS_KEY=...   # read from the environment, never stored
python3 ~/footprint/plugins/footprint team --api --days 30 --out /shared/footprint-team
```

It reads the last 30 complete days per person, product and model, with exact cache splits, so the estimate is tighter than from the export. It adds a water-per-day chart. Any day, product and model used by fewer than 5 people is left out of every number on the page (the totals are then a lower bound), so no small group can be singled out, not even by comparing one day's page with the next. The data refreshes about every 4 hours and lags about a day, so a daily schedule is enough: a cron line such as `0 7 * * * FOOTPRINT_ANALYTICS_KEY=... python3 ~/footprint/plugins/footprint team --api --out /shared/footprint-team`, or a Windows Task Scheduler task running the same command. The page reloads itself every hour when left open. Built from Anthropic's API reference and tested against synthetic responses; not yet run against a live Enterprise organization. The usage figures are complete on usage-based Enterprise plans.

**Team (and Enterprise): from the spend export.** A Team plan has no usage API, so an Owner exports the spend report (claude.ai, Settings, Analytics, Export spend report) and runs `/footprint:team spend.csv`. The export has no cache split, so a share of prompt tokens is assumed to be cache reads (see `csv_cache_read_share` in the factors). Each export adds a bar to the page's history. Export whole months: two overlapping exports (month-to-date on two different days) could be subtracted to reveal the days in between.

## Tone packs

More than 400 lines ship in `plugins/footprint/packs/`: 100 gentle and 100 evil milestones, 40 + 40 daily status-line quips, 12 + 12 last lines for the receipt, 60 + 60 team lines, 12 for projects. A shuffle bag shows every line once before any repeats. Evil escalates through the day in three tiers.

Shipped packs roast the usage, never the person: no identity, appearance or ability jokes, no death or self-harm lines. To make your own version harsher (or nicer), copy a pack to `~/.footprint/packs/<same path>` and edit it; your copy wins. Format: one line per message, `#` for comments, `[2]` or `[3]` prefix for evil tiers, placeholders like `{water_l}`, `{tree_days}`, `{espressos}` (see `footprint/core.py: values`).

Inside a company, send new lines to whoever maintains the repo. In public, open a pull request.

## Method

Energy = Σ tokens × Wh per million tokens, by token type (input, output incl. thinking, cache write, cache read) and scaled by model family. CO2e and water = energy × grid intensity and water per kWh. Each number has low, central and high bands; low pairs with low throughout. All factors, with sources and reasoning, are in [`plugins/footprint/data/factors.json`](plugins/footprint/data/factors.json).

| Token type | Wh per million tokens (low / central / high) |
| --- | --- |
| Input | 100 / 200 / 390 |
| Output, incl. thinking | 500 / 990 / 1,950 |
| Cache write | 125 / 250 / 490 |
| Cache read | 10 / 20 / 39 |

High is Simon P. Couch's deliberately pessimistic Claude Code estimate; central is his non-pessimistic case; low is half of central, in line with Microsoft Research's lower quartile. Model families scale by list-price ratio to Opus 4.5, the model the energy figures were built on: Opus 1, Sonnet 0.6, Haiku 0.2, Fable 1.6; GPT-6 Astra 1.6, Sol 0.4, Terra 0.2 and Luna 0.02, GPT-5.x 1.1, Codex models 0.46, Gemini Pro 0.44, Gemini Flash 0.15. Across vendors a price ratio is a weak proxy for energy, so treat GPT and Gemini figures as rougher still. Unknown models, and open-weight ones such as gpt-oss, are counted but not estimated. Water covers data-centre cooling plus power generation.

Claude Code sometimes logs a placeholder, such as 2, instead of an answer's output tokens. When the logged count is less than half of what the visible text needs at 3.5 characters per token, the estimate from the text is used, and the receipt says so. Thinking that the log does not show is missing from that estimate, so the real output can be higher.

These are estimates, not measurements. Factor sources: [Couch](https://www.simonpcouch.com/blog/2026-01-20-cc-impact/), [Microsoft Research](https://www.microsoft.com/en-us/research/?p=1150769), [Google](https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference), [centrail via TechBytes](https://techbytes.app/posts/how-to-estimate-claude-codes-carbon-footprint/), [US EPA](https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references).

**Dollars.** The receipt also shows what the tokens would cost at each vendor's official API list price, in total and per model. With a subscription that is a comparison, not your bill. Input, output, cache writes (five minutes and one hour) and cache reads each have their own price, and long prompts and Claude's fast mode are priced as the vendors do. The prices are in [`prices.json`](plugins/footprint/data/prices.json), with their date, sources and what they leave out, and change only when the plugin is updated. A model that is not in the list says "no price" and stays out of the total.

## Privacy

- Personal data never leaves your machine; `~/.footprint/` holds token counters per message id, the length and a one-way hash of each part of Claude's answers, session ids, your settings and a one-way hash of each log file's path: never prompts, code or project names. (An `error.log` there, written only when something fails, can name a file.)
- The team edition reads emails and IDs (from the export or the API) only to count people in memory; they are never written. Any breakdown with a group under 5 people is dropped, in the API, any day, product and model group under 5 people is left out of every number, and fewer than 5 people overall is refused. The API key is read from the environment and never stored.
- Nothing ranks or compares people. Evil mode never appears on team pages.

If you deploy this in a workplace in Italy or the EU, read [docs/rollout.md](docs/rollout.md) first.

## Prior art

Ideas from [claude-carbon](https://github.com/gwittebolle/claude-carbon) (MIT), [EcoLogits](https://github.com/genai-impact/ecologits), [tokstat](https://pypi.org/project/tokstat), [AI Wattch](https://github.com/AIWattch/AI-Wattch) and LLM Energy Tracker. No code was copied.

## Develop

```bash
python3 -m unittest discover tests      # standard library only
claude --plugin-dir plugins/footprint   # try local changes
python3 tools/banner.py                 # rebuild docs/banner.svg after editing the scene
python3 tools/scenes.py                 # rebuild the media folders after editing popup.py
node vscode/test/smoke.js               # the extension against a fake VS Code
node tests/app_mod.mjs                  # the Claude app display against a fake app
```

Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) for what fits, and [SECURITY.md](SECURITY.md) for what runs on your machine. Questions and tone-pack ideas go to [Discussions](https://github.com/TheMattHub/footprint/discussions).

MIT licensed.
