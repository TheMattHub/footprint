---
description: "Today's numbers by the clock (Windows) or in the status line"
argument-hint: "[watch|watch stop|statusline]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" display $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
