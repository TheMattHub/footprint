---
description: "Footprint: receipt (today|week|month), report, gentle|evil, mute|unmute, fancy on|off, popup, statusline, team <csv>"
argument-hint: "[today|week|month|report --open|gentle|evil|mute [--week]|unmute|fancy on|fancy off|popup [scene]|statusline|team <spend.csv> [--roast]]"
allowed-tools: Bash(bash:*)
---
!`bash "${CLAUDE_PLUGIN_ROOT}/bin/fp" $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
