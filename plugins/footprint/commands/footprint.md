---
description: "Footprint: receipt (today|week|month), report, gentle|evil, mute|unmute, fancy scene|float|editor|off, popup, roast on|off, statusline, team <csv> | team --api"
argument-hint: "[today|week|month|report --open|gentle|evil|mute [--week]|unmute|fancy scene|fancy float|fancy editor|fancy off|popup [scene] [--float]|roast on|roast off|statusline|team <spend.csv> [--roast]|team --api [--days 30]]"
allowed-tools: Bash(bash:*)
---
!`bash "${CLAUDE_PLUGIN_ROOT}/bin/fp" $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
