---
description: "The auditor's messages: tone, mute, tips and live roasts"
argument-hint: "[gentle|evil|mute|unmute|tips on|tips off|roast on|roast off]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" auditor $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
