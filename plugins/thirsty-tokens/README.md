# Thirsty Tokens

An environmental receipt for your AI coding tokens. Thirsty Tokens estimates the energy, water and CO2e behind
your Claude Code, Codex CLI and Gemini CLI use, and shows it in your status line and as a short message at
each milestone, in a gentle or (if you ask for it) evil tone. Every figure is an estimate with a wide range.

Needs Python 3.8+ and bash (Git Bash on Windows). No other dependencies.

## Install

If you have it under its old name, Footprint, [remove that first](https://github.com/TheMattHub/footprint#coming-from-footprint).

```
claude plugin marketplace add TheMattHub/footprint
claude plugin install thirsty-tokens@thirsty-tokens
```

In Codex: `codex plugin marketplace add TheMattHub/footprint`, then `codex plugin add thirsty-tokens@thirsty-tokens`.
In Gemini CLI: `gemini extensions install https://github.com/TheMattHub/footprint`.

## Try it

In Claude Code (in Codex type `thirsty`, in Gemini CLI `/thirsty`):

- `/thirsty-tokens:thirsty` prints today's receipt; add `week` or `month` for longer periods.
- `/thirsty-tokens:thirsty statusline` adds today's water and CO2 to your status line.
- `/thirsty-tokens:thirsty report --open` opens a 30-day report, made on your machine.
- `/thirsty-tokens:thirsty mute` silences the messages; `evil`, `gentle` and `tips off` change them.

## What it runs, reads and sends

- **A `Stop` hook** runs after each reply. It reads the token counters in the logs your tools already keep
  (`~/.claude/projects`, `~/.codex/sessions`, `~/.gemini/tmp`), adds them to a ledger in `~/.footprint`, and
  may show you a message. The message never reaches the model.
- **A `UserPromptExpansion` hook** answers this plugin's own command when the module below cannot, so a receipt
  costs no model tokens. In
  Codex and Gemini CLI a hook that sees each prompt does this; it ignores and never stores other prompts.
- **A small module** (`hooks/register.js`) shows today's numbers and the milestone scene in the Claude desktop
  app, and answers the plugin's own command by running its launcher. Code of this kind could approve or rewrite tool calls, so Claude Code may warn about it. This one
  never handles them: it handles three events, the end of a turn, the drawing of the space above the prompt and the plugin's own command, and
  re-reads its files once a minute. To check, run
  `claude plugin validate` on the plugin's folder and read the `hooks:` line.
- **The command** pre-approves one program, the plugin's own launcher, `scripts/fp`.
- **It stores** message ids, session ids, days, model names, token counts, your settings and a one-way hash
  of each log file's path. It never stores prompts, code or project names. If something fails, the Python error goes to
  `~/.footprint/error.log`, which can name a file.
- **It sends nothing by default.** Two features you must turn on use the network:
  - `roast on` runs `claude -p` with today's numbers to write a fresh line, about 1,300 tokens each.
  - `team --api` reads the Claude Enterprise Analytics API with a key the organization's owner provides. The
    key is never stored.
- **`fancy on`** opens a small pixel-art window at milestones. Only the `glass` style copies a strip of the
  screen, in memory, to bend the picture; it is never saved or sent.
- **`statusline`** edits `~/.claude/settings.json`, and only when you have no status line yet.

## Remove it

Uninstall the plugin, delete the `statusLine` entry from `~/.claude/settings.json` if you added it, and
delete `~/.footprint`.

## Help

Method, sources and every option: [the full README](https://github.com/TheMattHub/footprint#readme).
Problems and questions: [issues](https://github.com/TheMattHub/footprint/issues). Security reports:
[the security page](https://github.com/TheMattHub/footprint/security). MIT licensed.
