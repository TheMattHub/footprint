# Changelog

The plugin and the VS Code extension have their own version numbers. The extension's changes are in
[vscode/CHANGELOG.md](vscode/CHANGELOG.md).

## Plugin 0.16.0 (unreleased)

All three changes are by [@portioli-labs](https://github.com/portioli-labs).

- In an ordinary Claude chat, ask how much water the chat used: Claude answers with the water, CO2 and API price of that
  chat, measured or estimated, and everyday comparisons such as phone charges and km on an e-bike. The plugin must be on
  for your claude.ai account. For this, every chat now carries one more skill sentence, about 50 tokens.
  ([#23](https://github.com/TheMattHub/footprint/pull/23))
- Where that chat has no token counter, the estimate for chats with many tools starts from values checked on ten measured
  chats. From 100 steps on, the range is wider and the answer says that the estimate is weak. ([#24](https://github.com/TheMattHub/footprint/pull/24))
- Claude Code sometimes logs a placeholder, such as 2, instead of an answer's output tokens. Footprint AI now notices,
  estimates the output from the answer's length and says so on the receipt. Recent days can go up a little: it was about 1 answer
  in 8,000 in the real logs we checked. ([#22](https://github.com/TheMattHub/footprint/pull/22))

## Plugin 0.15.0 (unreleased)

- Thirsty Tokens is now called Footprint AI. The commands are `/footprint:footprint`, `/footprint:report` and so on in
  Claude Code and Gemini CLI (there the receipt is `/footprint`), and `footprint` in Codex. The old ones no longer work.
- Your counts and settings stay where they are, in `~/.footprint`, and carry over.
- Claude Code replaces the old plugin by itself; Codex, Gemini CLI and VS Code need the old one removed. See
  [Coming from Thirsty Tokens](README.md#coming-from-thirsty-tokens).
- The folder is now `plugins/footprint`: scripts and scheduled jobs that call `plugins/thirsty-tokens` must change.

## Plugin 0.14.0 (unreleased)

- Windows: the companion plays its scenes on the window of the app where your agent last replied, or else on the
  Claude app's, instead of on whichever screen was in use. With no such window in view it uses that screen, as before.
- Windows: choose where scenes play, under "Scenes play on" in the companion's menu or with `scenes screen app` and
  `scenes screen 2`. Picking one in the menu plays a scene there. On a chosen screen, `stage` and `glass` play as `float`.
- Windows: `float` and `scene` appear on the app your agent runs in, even when another window is in front.
- If the companion is running, start it again after the update (`display watch`).

## Plugin 0.13.0 (unreleased)

- Scenes have no daily limit and no minimum time between them any more: one plays at each milestone.
- Heavier days bring more milestones. After 2 kWh they come at 3.5, 5.5, 8, 11 kWh and so on, instead of every
  doubling: a 20 kWh day has ten, where it had seven.
- `scenes often` and `scenes rare` bring about twice or half as many scenes and messages; `scenes normal` goes back.
- If the companion by the clock is running, start it again after the update (`display watch`), or it keeps the old limits.

## Plugin 0.12.0 (unreleased)

- Claude Code projects: ask Claude for the project's footprint, in the main chat or a thread, and it posts the water
  and CO2 of all the project's chats so far, with a line from the auditor. Cloud chats leave no log for the plugin to
  read, so Claude looks the totals up. That costs tokens, about 1,000 a chat, and only when you ask. The plugin must be
  on for your claude.ai account.
- For this, every Claude Code chat now carries a one-sentence skill description, about 50 tokens.
- In cloud chats, where there is nothing to count, the plugin no longer introduces itself each time.

## Plugin 0.11.0 (unreleased)

- New users get the pixel-art scenes without asking: one after the first reply, then at most five a day and never
  two within half an hour. The first message and the first scene say how to turn them off. Nothing changes for
  existing users until they choose. `FOOTPRINT_SCENES=off` keeps them off for new users.
- `mute` silences the jokes and the scenes, and today's numbers stay in the status line and the Claude app.
- Without tkinter, the VS Code extension now plays the scene that a pop-up cannot.

## Plugin 0.10.1 (unreleased)

- The auditor no longer suggests a new chat, or plays the paperwork scene, in the chats of a Claude Code project
  (main chat and threads), which Claude manages itself. Other sessions keep the advice.

## Plugin 0.10.0 (unreleased)

- The receipt starts with the water, CO2 and energy, fits 46 columns, and ends with a different last line each
  time, in the auditor's current tone. An empty day says so instead of printing zeros.
- The 30-day report opens with the auditor's verdict and your thirstiest day, lists the heaviest model first,
  has a calmer chart, and follows your system's dark mode.
- New scene, `duck`: a rubber duck whose bathwater goes to a server. The paperwork scene leaves one clean sheet.
- `scenes preview` uses the style and the tone you have set, and no longer shows made-up numbers.
- The first message is shorter and suggests what to try. An unknown command says so, and the help is half as long.
- About ten lines that were wrong at some amounts, or teased the person instead of the usage, are rewritten.

## Plugin 0.9.2 (unreleased)

- On Windows, a scene that comes while you are away from the computer, or its screen is locked, waits until you are back (up to three
  hours) instead of playing to an empty chair.

## Plugin 0.9.1 (unreleased)

- The companion no longer skips the scene of a milestone passed while it was closed or restarting.
- After an update that counts fewer milestones than before, the chat messages no longer stay silent until the
  count catches up.
- The companion's scenes play on the screen you are working on, not always on the main one.
- A pop-up that fails says why in `~/.footprint/error.log`.

## Plugin 0.9.0 (unreleased)

- The receipt and the 30-day report show what the tokens would cost at the official API list prices, in
  dollars: in total and for each model. It is a comparison, not a bill, if you have a subscription. The prices
  ship with the plugin, so nothing is looked up online, and a model without an official price says "no price".
- The first receipt after the update takes a little longer: it reads your recent Claude Code logs again for what
  older versions did not keep (one-hour cache writes and fast mode). Token counts do not change.

## Plugin 0.8.1 (unreleased)

- OpenAI's open-weight `gpt-oss` models no longer get GPT-5.5's water and CO2. Like other open models, their
  tokens are counted but not estimated. Past days are corrected too.

## Plugin 0.8.0 (unreleased)

- The one long command is now six short ones: `thirsty` (receipt), `report`, `auditor` (tone, mute, tips,
  roasts), `scenes`, `display` (companion, status line) and `team`. In Claude Code type `/thirsty` to see them;
  in Gemini CLI they are `/thirsty:auditor` and so on, in Codex `thirsty auditor`.
- `auditor`, `scenes` and `display` typed alone show the current settings and the options, and change nothing.
- The old forms, such as `/thirsty-tokens:thirsty evil`, still work.

## Plugin 0.7.3 (unreleased)

- The companion says hello with a Windows notification, so its icon behind the `^` arrow is not missed.

## Plugin 0.7.2 (unreleased)

- In Claude Code 2.1.326 and later, the command's answer no longer appears under "Prompt blocked by a hook".
  It still costs zero model tokens.
- `watch` says so when the companion was already running and it restarted it.

## Plugin 0.7.1 (unreleased)

- The command pre-approves only the plugin's own launcher. It used to pre-approve any `bash` command, so
  one added after the command's arguments could run too.

## Plugin 0.7.0 (unreleased)

- New on Windows: `/thirsty-tokens:thirsty watch` puts the auditor's face by the clock, with today's numbers
  and the milestone scenes, whichever app you use and with no chat open.

## Plugin 0.6.0 (unreleased)

- Footprint is now called Thirsty Tokens. The command is `/thirsty-tokens:thirsty` in Claude Code (type
  `/thirsty` and press Tab), `/thirsty` in Gemini CLI and `thirsty` in Codex. Your counts and settings stay
  where they are, in `~/.footprint`, and carry over.
- Remove the old plugin before you install this one: see
  Coming from Footprint in that version's README.
- The folder is now `plugins/thirsty-tokens`: scripts and scheduled jobs that call `plugins/footprint` must
  change.
- The Claude desktop app shows today's numbers above the prompt, and the milestone scene if you turn it on
  with `/thirsty-tokens:thirsty fancy editor`.

## Plugin 0.5.0 (unreleased)

- Codex and Gemini CLI install Footprint with one command, hooks included. No cloning, no editing settings.
- Typing `footprint week` in Codex or `/footprint week` in Gemini CLI shows the receipt for zero model tokens.
- GPT-6 models have their own factors. They were counted at the GPT-5.5 rate, up to three times too high for Sol.
- Codex's cache writes are counted as cache writes, not as fresh input.

## Plugin 0.4.1 (unreleased)

- The ledger no longer keeps the paths of your log files, which can hold project names: it keeps a one-way
  hash. An existing ledger is cleaned on the next run and keeps its counts.
- The launcher moved from `bin/fp` to `scripts/fp`, because claude.ai refuses plugins with a `bin` folder.
- The plugin folder has its own README, licence and icon.
- `stage` and `glass` find the Claude app's window on Windows even when another app is in front.

## Plugin 0.4.0

- Fancy `stage` and `glass` styles: scenes play along the bottom of the editor window.
- `/footprint` is answered by a hook and costs zero model tokens.
- Milestones grow through the day, and a remark says when a long chat is worth a `/clear`.
