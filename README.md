<p align="center"><img src="docs/banner.svg" width="100%" alt="Pixel-art banner: a sunny valley where a pine is on fire, the lake drains through a pipe into an AI data centre, a squirrel carries a battery towards a petrol puddle, a polar bear sits on a melting ice floe, and in the status bar below, a green-visored auditor notes that the glaciers are watching."></p>

# Footprint

An environmental receipt for your Claude tokens. Footprint estimates the energy, water and CO2e behind your Claude Code use and puts it in your status line, with gentle (or, if you ask for it, evil) commentary.

```
Today: 💧 11.6 L of water · 🌳 620 g CO2 ▂▃▅▇ · The glaciers are watching.
```

- **Zero model tokens.** Arithmetic runs in a local script; messages are pre-written. The only command that touches the model is `/footprint`, and only when you run it.
- **Local only.** Reads the token counters Claude Code already writes to `~/.claude/projects`. Stores counters, never prompts. No network calls.
- **Honest numbers.** Every figure is an estimate with a low–high range. Anthropic publishes no energy data, so the ranges are wide on purpose.
- **Team edition.** Turns the Claude Team spend export into an anonymous team page, with a privacy floor that refuses to show any group smaller than 5 people.

## Install (personal)

```bash
claude plugin marketplace add TheMattHub/footprint
claude plugin install footprint@footprint
```

Then, once, inside Claude Code:

```
/footprint statusline
```

Needs Python 3.8+ (standard library only) and bash (Git Bash on Windows, which Claude Code already uses).

## Use

| Command | What it does |
| --- | --- |
| `/footprint` or `/footprint today` | Receipt for today (also `week`, `month`) |
| `/footprint report --open` | Local HTML report: 30 days, by model, receipt |
| `/footprint evil` / `/footprint gentle` | Switch tone. Evil is opt-in and stays on your machine |
| `/footprint mute` / `mute --week` / `unmute` | Silence the commentary |
| `/footprint team <spend.csv> [--roast]` | Team page from the admin spend export (owners only) |

Milestone messages appear after a response once your day crosses another 200 Wh (central estimate). They are shown to you and never enter the model's context. Each one comes from the auditor, whose face sours as the day gets heavier: 🧐 🤨 😤, or in evil mode 😠 😡 😈.

## Tone packs

400 lines ship in `plugins/footprint/packs/`: 100 gentle and 100 evil milestones, 40 + 40 daily status-line quips, 60 + 60 team lines. A shuffle bag shows every line once before any repeats. Evil escalates through the day in three tiers.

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

High is Simon P. Couch's deliberately pessimistic Claude Code estimate; central is his non-pessimistic case; low is half of central, in line with Microsoft Research's lower quartile. Model families scale by list-price ratio (Opus 1, Sonnet 0.6, Haiku 0.2). Unknown models are counted but not estimated. Water covers data-centre cooling plus power generation.

These are estimates, not measurements. Factor sources: [Couch](https://www.simonpcouch.com/blog/2026-01-20-cc-impact/), [Microsoft Research](https://www.microsoft.com/en-us/research/?p=1150769), [Google](https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference), [centrail via TechBytes](https://techbytes.app/posts/how-to-estimate-claude-codes-carbon-footprint/), [US EPA](https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references).

## Privacy

- Personal data never leaves your machine; `~/.footprint/` holds token counters per message id, nothing else.
- The team edition reads emails and IDs only to count people in memory; they are never written. Any breakdown with a group under 5 people is dropped, and exports with fewer than 5 people are refused.
- Nothing ranks or compares people. Evil mode never appears on team pages.

If you deploy this in a workplace in Italy or the EU, read [docs/rollout.md](docs/rollout.md) first.

## Prior art

Ideas from [claude-carbon](https://github.com/gwittebolle/claude-carbon) (MIT), [EcoLogits](https://github.com/genai-impact/ecologits), [tokstat](https://pypi.org/project/tokstat), [AI Wattch](https://github.com/AIWattch/AI-Wattch) and LLM Energy Tracker. No code was copied. Chat-only users can try AI Wattch, a browser extension.

## Develop

```bash
python3 -m unittest discover tests      # standard library only
claude --plugin-dir plugins/footprint   # try local changes
python3 tools/banner.py                 # rebuild docs/banner.svg after editing the scene
```

MIT licensed.
