# Contributing to Footprint AI

Thanks for helping. Footprint AI is small on purpose; this page says what fits.

## Scope

Likely to be merged:
- **New tone-pack lines** (gentle, evil, team). Plain text, one line per message. Roast the usage, never the person: no jokes about identity, looks, intelligence or ability, and nothing about death, self-harm or harm to people or animals.
- **Better factors**, with a source: a published energy, water or grid figure, or an official model price. Put the URL in `plugins/footprint/data/factors.json` and bump its `revision`. A new or changed API price goes in `data/prices.json` the same way.
- **A reader for another tool's local usage log**, if that tool writes exact token counts to disk by default. One parser function in `ledger.py`, synthetic fixtures with real field shapes, a test.
- **Fixes**, especially on macOS and Linux (the pop-ups are tested on Windows only).

Likely to be declined, and why:
- **New dependencies.** Python 3.8+ standard library only, so install stays one step.
- **Anything that spends model tokens without an opt-in.** Zero tokens by default is the promise.
- **Anything that sends data off the machine**, ranks people, or writes personal identifiers to disk.
- **A second engine** (for example a rewrite in another language). Displays such as a VS Code extension read the same ledger.

## How

- Run the tests: `python3 -m unittest discover tests`. They read only temporary folders, never your real logs.
- Show the failing case on the real code path in your issue or PR (a command and its output).
- One concern per pull request. Write the PR title as a release note ("Gemini reader: count tool-use tokens as input").
- Describe what users will notice in `CHANGELOG.md`, under a `## Next` heading at the top (add it if it is missing). Leave the version numbers alone: they go up at release.
- Never commit real session logs or a real spend export. Fixtures use real field shapes with made-up numbers.
- Comment on why a non-obvious choice was made, not on what the code does.
