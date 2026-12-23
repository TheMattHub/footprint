---
description: "Pixel-art scenes at milestones: how often, which style, preview"
argument-hint: "[on|off|often|rare|stage|glass|float|scene|editor|screen 2|preview bear]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" scenes $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
