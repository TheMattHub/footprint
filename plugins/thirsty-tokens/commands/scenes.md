---
description: "Pixel-art scenes at milestones: turn on, pick a style, preview"
argument-hint: "[on|off|stage|glass|float|scene|editor|preview bear]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" scenes $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
