# Changelog

The plugin and the VS Code extension have their own version numbers. The extension's changes are in
[vscode/CHANGELOG.md](vscode/CHANGELOG.md).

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
