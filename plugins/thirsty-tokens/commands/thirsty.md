---
description: "Thirsty Tokens: receipt (today|week|month), report, gentle|evil, mute|unmute, fancy on|stage|glass|float|scene|editor|off, popup, watch [stop], tips on|off, roast on|off, statusline, team <csv> | team --api"
argument-hint: "[today|week|month|report --open|gentle|evil|mute [--week]|unmute|fancy on|fancy stage|fancy glass|fancy float|fancy scene|fancy editor|fancy off|popup [scene] [--stage|--glass|--float|--scene]|watch|watch stop|tips on|tips off|roast on|roast off|statusline|team <spend.csv> [--roast]|team --api [--days 30]]"
allowed-tools: Bash(bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" *)
disable-model-invocation: true
---
!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/fp" $ARGUMENTS`

Show the command output above to the user exactly as printed, inside a code block. Do not recompute, interpret or comment on the numbers.
