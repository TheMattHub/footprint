# Rolling Footprint AI out to a Claude Team

Two parts, two people:

| Part | Who | How |
| --- | --- | --- |
| Personal plugin | Each colleague, by choice | One install, or one click if the owner registers the marketplace |
| Team page | The organisation owner | Export the spend CSV, run one command |

## 1. Make the marketplace reachable

Each person's git clones the repo, so they need read access. Either make `TheMattHub/footprint` public, or add colleagues as collaborators on the private repo.

## 2. Offer the plugin (recommended: register, don't force)

Owner role: claude.ai → **Organization settings → Claude Code → Managed settings**. Add:

```json
{
  "extraKnownMarketplaces": {
    "footprint": {
      "source": { "source": "github", "repo": "TheMattHub/footprint" },
      "autoUpdate": true
    }
  }
}
```

If you registered it before under the key `thirsty-tokens`, its former name, leave that key as it is: colleagues' copies move over by themselves, and a second key would offer them a second copy.

Every colleague now sees Footprint AI in `/plugin` and installs it with one click (or `claude plugin install footprint@footprint`), then runs `/footprint:display statusline` once.

**Do not** also add `"enabledPlugins": { "footprint@footprint": true }`. That installs it on every machine and users cannot turn it off. An employer-distributed tool that measures each person's activity is exactly what Article 4 of the Statuto dei Lavoratori looks at, whatever the tool is called. Keeping the personal plugin voluntary, local and invisible to the employer is what keeps it a toy.

## 3. Team page (owner)

1. claude.ai → Admin settings → Analytics → export the **spend report** CSV for the period (e.g. last month).
2. In Claude Code: `/footprint:team ~/Downloads/spend.csv --period 2026-12` (add `--roast` for the roast line).
3. Share `footprint-team/team.html` (next to the CSV) and paste `weekly-line.txt` into Slack.

Keep the CSV itself private: it contains per-person rows. Footprint AI never copies those rows; the HTML contains totals only. Run each month with a new `--period` label and the chart builds a history.

## 4. Tell people

A short note is enough: what it estimates, that personal numbers stay on their machine, that the team page is a total with a 5-person floor, and that it is never used to evaluate anyone. Then let them pick gentle or evil.

Not legal advice. Before a company-wide rollout, have counsel confirm the Article 4 / GDPR reading.
