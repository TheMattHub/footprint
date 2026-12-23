---
description: "Anonymous team page, from a spend export or the Analytics API"
argument-hint: "[spend.csv|--api] [--roast]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" team $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
