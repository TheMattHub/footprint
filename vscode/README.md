# Thirsty Tokens

The water and CO2 of your AI coding tokens, in the status bar, and the auditor's pixel-art scenes in a
panel when you pass a milestone.

This extension is a display. The [Thirsty Tokens plugin](https://github.com/TheMattHub/footprint) does the
counting: it reads the logs of Claude Code, Codex CLI and Gemini CLI on your machine and writes two
small files to `~/.footprint`. The extension reads those files. It spends no tokens, runs no model and
makes no network calls.

![Thirsty Tokens in VS Code: a cross rubber duck in an empty bath in the panel, with the auditor's line beside it and in the status bar](https://raw.githubusercontent.com/TheMattHub/footprint/main/docs/vscode.png)

## What you get

- **Status bar:** today's water and CO2, with the auditor's quip in the tooltip. Click it to open the panel.
  Before the plugin has run it says "set up", and the panel links to the steps.
- **Thirsty Tokens panel:** at each milestone, a short scene plays (a tree, a lake, a glacier, a squirrel,
  a polar bear or a rubber duck) and the auditor says the milestone line. The panel comes forward without taking the
  keyboard from you. Until you have opened the panel once in a window, a notification offers it
  instead. Only the VS Code window you are using plays it; a milestone that arrives while you are in
  another app plays when you come back, if that is within five minutes.
- **Play a scene** in the panel, or **Thirsty Tokens: Play a scene** in the command palette, whenever you like.
- **Thirsty Tokens: Replay the last milestone** in the command palette.

## Setup

1. Install the Thirsty Tokens plugin and let it run once (see the
   [main README](https://github.com/TheMattHub/footprint#install-personal)).
2. Install this extension.

The extension needs the plugin; the plugin works without it. If the plugin's own pop-ups are on
(they are for new users; see `/thirsty-tokens:scenes`), they play the scene and the panel stays where it is. To have the scene in the
panel instead, run `/thirsty-tokens:scenes editor` or `scenes off`.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `footprint.home` | empty | Folder the plugin writes to. Empty means `$FOOTPRINT_HOME`, else `~/.footprint`. |
| `footprint.statusBar` | on | Show today's numbers in the status bar. |
| `footprint.scenes` | on | Play the scene in the panel at each milestone. |

The numbers are estimates with wide ranges; the plugin's README explains the method and the sources.
