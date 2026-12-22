---
description: "Footprint: receipt (today|week|month), report, gentle|evil, mute|unmute, fancy on|stage|float|scene|editor|off, popup, roast on|off, statusline, team <csv> | team --api"
argument-hint: "[today|week|month|report --open|gentle|evil|mute [--week]|unmute|fancy on|fancy stage|fancy float|fancy scene|fancy editor|fancy off|popup [scene] [--stage|--float|--scene]|roast on|roast off|statusline|team <spend.csv> [--roast]|team --api [--days 30]]"
allowed-tools: Bash(bash:*)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/bin/fp" $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
