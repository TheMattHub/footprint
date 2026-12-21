"""Team edition: an anonymous team page + one weekly line, from either source:
- the spend CSV an Owner exports from claude.ai (Team and Enterprise), or
- the Enterprise Analytics API (`--api`), live, with exact cache splits and a per-day chart.

Privacy by construction:
- Fields that identify people (email, uuid, user id, name) are read only to count distinct
  users in memory, for the k-floor. They are never written anywhere.
- A breakdown (by product or model family) is shown only if every group in it has at
  least k users; otherwise only the total appears. Fewer than k users overall: refuse.
- A day with fewer than k active people is merged with its neighbours in the per-day chart, so the
  bars add up to the total and no quiet day can be recovered by subtraction.
"""
import csv
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

from . import core, messages, report

ID_HINTS = ("email", "uuid", "user", "name")


def _col(headers, *needles, exclude=()):
    for h in headers:
        low = h.lower()
        if all(n in low for n in needles) and not any(x in low for x in exclude):
            return h
    return None


def _int(x):
    try:
        return int(float(str(x).replace(",", "") or 0))
    except ValueError:
        return 0


def read_csv(path):
    """Returns ({(product, family): tokens_dict}, {(product, family): set(user keys)}, all_users)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        h = reader.fieldnames or []
        c_user = _col(h, "email") or _col(h, "uuid") or _col(h, "user")
        c_prod = _col(h, "product")
        c_fam = _col(h, "family")
        c_model = _col(h, "model", exclude=("family",))
        c_prompt = _col(h, "prompt", "token")
        c_comp = _col(h, "completion", "token")
        if not (c_prompt and c_comp and (c_model or c_fam)):
            sys.exit(f"Unrecognised CSV columns: {h}. Expected prompt/completion token and model columns.")
        groups, users, everyone = {}, {}, set()
        for row in reader:
            prod = (row.get(c_prod) or "unknown").strip().lower() if c_prod else "all"
            fam = core.model_family(row.get(c_fam) or "") or core.model_family(row.get(c_model) or "") or "unknown"
            key = (prod, fam)
            g = groups.setdefault(key, {"prompt": 0, "completion": 0})
            g["prompt"] += _int(row.get(c_prompt))
            g["completion"] += _int(row.get(c_comp))
            who = hash((row.get(c_user) or "").strip().lower()) if c_user else None
            users.setdefault(key, set()).add(who)
            everyone.add(who)
    return groups, users, everyone


API_URL = "https://api.anthropic.com/v1/organizations/analytics/usage"
KEY_ENV = "FOOTPRINT_ANALYTICS_KEY"


def fetch_usage(key, start, end):
    """Rows of /v1/organizations/analytics/usage per day, person, product and model; follows pages."""
    params = [("starting_at", f"{start}T00:00:00Z"), ("ending_at", f"{end}T00:00:00Z"),
              ("time_bucket_width", "1d"), ("group_by[]", "actor"), ("group_by[]", "product"),
              ("group_by[]", "model"), ("actor_types[]", "user_actor"), ("limit", "1000")]
    headers = {"x-api-key": key, "anthropic-version": "2026-10-21",
               "anthropic-beta": "analytics-usage-cost-2026-08-24", "user-agent": "footprint"}
    page = None
    while True:
        query = urllib.parse.urlencode(params + ([("page", page)] if page else []))
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{API_URL}?{query}", headers=headers), timeout=60) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            hint = (" The key needs the read:analytics scope; only an Enterprise Primary Owner can create it."
                    if e.code in (401, 403) else "")
            sys.exit(f"Analytics API error {e.code}: {detail}{hint}")
        except (urllib.error.URLError, OSError, ValueError) as e:
            sys.exit(f"Could not reach the Analytics API: {e}")
        for row in body.get("data") or []:
            yield row
        page = body.get("next_page")
        if not body.get("has_more") or not page:
            return


def _add(into, toks):
    for t, n in toks.items():
        into[t] += n


def read_api(rows):
    """Same shape as read_csv, plus per-day groups: exact token types, no cache-share guess."""
    groups, users, everyone, days = {}, {}, set(), {}
    for row in rows:
        grp, u = row.get("group") or {}, row.get("usage") or {}
        cw = u.get("cache_creation") or {}
        toks = {"input": _int(u.get("uncached_input_tokens")), "output": _int(u.get("output_tokens")),
                "cache_write": _int(cw.get("ephemeral_5m_input_tokens")) + _int(cw.get("ephemeral_1h_input_tokens")),
                "cache_read": _int(u.get("cache_read_input_tokens"))}
        if not any(toks.values()):
            continue
        prod = (grp.get("product") or "unknown").replace("_", " ").lower()
        fam = core.model_family(grp.get("model") or "") or "unknown"
        actor = grp.get("actor") or {}
        who = hash(actor.get("user_id") or actor.get("email_address") or "")
        g = groups.setdefault((prod, fam), {"prompt": 0, "completion": 0, "exact": dict.fromkeys(toks, 0)})
        _add(g["exact"], toks)
        g["prompt"] += toks["input"] + toks["cache_write"] + toks["cache_read"]
        g["completion"] += toks["output"]
        d = days.setdefault((row.get("starting_at") or "")[:10], {"fams": {}, "users": set()})
        _add(d["fams"].setdefault(fam, dict.fromkeys(toks, 0)), toks)
        d["users"].add(who)
        users.setdefault((prod, fam), set()).add(who)
        everyone.add(who)
    return groups, users, everyone, days


def energy(prod, fam, g, factors):
    """Exact token types when the source has them (API); otherwise (CSV, no cache split) assume a
    share of prompt tokens are cache reads, per band."""
    mult = factors["family_multiplier"].get(fam)
    if mult is None:
        return None
    if "exact" in g:
        return core.energy_wh(g["exact"], fam, factors)
    shares = factors["csv_cache_read_share"].get(prod, factors["csv_cache_read_share"]["default"])
    per = factors["energy_wh_per_mtok"]
    out = {}
    for b in core.BANDS:
        cr = g["prompt"] * shares[b]
        fresh = g["prompt"] - cr
        out[b] = mult * (fresh * per["input"][b] + cr * per["cache_read"][b] + g["completion"] * per["output"][b]) / 1e6
    return out


def split(groups, users, dim, k):
    """Aggregate by one dimension (0 product, 1 family). None if any group has fewer than k users."""
    agg, who = {}, {}
    for key, g in groups.items():
        a = agg.setdefault(key[dim], {"prompt": 0, "completion": 0, "parts": []})
        a["prompt"] += g["prompt"]
        a["completion"] += g["completion"]
        a["parts"].append(key)
        who.setdefault(key[dim], set()).update(users[key])
    if len(agg) < 2 or any(len(s) < k for s in who.values()):
        return None
    return agg


USAGE = """usage: footprint team <spend.csv> [--roast] [--period LABEL] [--out DIR] [--k 5]
       footprint team --api [--days 30] [--roast] [--out DIR] [--k 5]
         (--api reads the Enterprise Analytics API; key in the FOOTPRINT_ANALYTICS_KEY env var)"""


def daily_points(days, factors, k):
    """(label, low, central, high) water per bar. A day with fewer than k people is merged with the
    days after it (or, at the end, before it) until the bar has k people. The bars always add up to
    the total, so no quiet day can be recovered by subtracting the others from it."""
    buckets, cur = [], None
    for day in sorted(days):
        d = days[day]
        if cur is None:
            cur = {"first": day, "last": day, "users": set(), "fams": {}}
        cur["last"] = day
        cur["users"] |= d["users"]
        for fam, toks in d["fams"].items():
            _add(cur["fams"].setdefault(fam, dict.fromkeys(toks, 0)), toks)
        if len(cur["users"]) >= k:
            buckets.append(cur)
            cur = None
    if cur is not None:  # a quiet tail joins the last full bar
        if not buckets:
            return []
        last = buckets[-1]
        last["last"], last["users"] = cur["last"], last["users"] | cur["users"]
        for fam, toks in cur["fams"].items():
            _add(last["fams"].setdefault(fam, dict.fromkeys(toks, 0)), toks)
    pts = []
    for bk in buckets:
        e = core.zero_bands()
        for fam, toks in bk["fams"].items():
            ef = core.energy_wh(toks, fam, factors)
            if ef:
                e = core.add_bands(e, ef)
        w = core.impact(e, factors)["water_l"]
        label = bk["first"] if bk["first"] == bk["last"] else f"{bk['first']} to {bk['last']}"
        pts.append((label, w["low"], w["central"], w["high"]))
    return pts


def main(args):
    api = "--api" in args
    if not args or (args[0].startswith("-") and not api):
        sys.exit(USAGE)
    opt = {a: args[i + 1] for i, a in enumerate(args[:-1]) if a in ("--period", "--out", "--k", "--days")}
    k = int(opt.get("--k", 5))
    tone = "team/roast" if "--roast" in args else "team/gentle"
    factors = core.load_factors()

    days = None
    if api:
        key = os.environ.get(KEY_ENV)
        if not key:
            sys.exit(f"Set {KEY_ENV} to an Enterprise Analytics API key (read:analytics scope). It is never stored.")
        n = int(opt.get("--days", 30))
        # The API lags about a day; ending at today (exclusive) asks only for complete days.
        end = date.today()
        start = end - timedelta(days=n)
        groups, users, everyone, days = read_api(fetch_usage(key, start, end))
        period = opt.get("--period", f"{start.isoformat()} to {(end - timedelta(days=1)).isoformat()}")
        out_dir = opt.get("--out", os.path.join(os.getcwd(), "footprint-team"))
    else:
        path = args[0]
        out_dir = opt.get("--out", os.path.join(os.path.dirname(os.path.abspath(path)), "footprint-team"))
        period = opt.get("--period", date.today().isoformat())
        groups, users, everyone = read_csv(path)
    if len(everyone) < k:
        sys.exit(f"Only {len(everyone)} people in this export; the privacy floor is {k}. Nothing written.")

    total = core.zero_bands()
    tokens = completion = unknown = 0
    for (prod, fam), g in groups.items():
        e = energy(prod, fam, g, factors)
        tokens += g["prompt"] + g["completion"]
        completion += g["completion"]
        if e is None:
            unknown += g["prompt"] + g["completion"]
        else:
            total = core.add_bands(total, e)
    imp = core.impact(total, factors)
    vals = core.values(imp, factors, tokens)
    vals["period"] = period

    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "team-state.json")
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    line = messages.pick(tone, state, vals) or ""
    hist = [h for h in state.get("history", []) if h["period"] != period]
    hist.append({"period": period, "wh": imp["wh"], "water_l": imp["water_l"], "co2_g": imp["co2_g"]})
    state["history"] = sorted(hist, key=lambda h: h["period"])[-24:]
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)

    breakdowns = ""
    for dim, title in ((0, "By product"), (1, "By model family")):
        agg = split(groups, users, dim, k)
        if not agg:
            continue
        rows = ""
        for name, a in sorted(agg.items()):
            e = core.zero_bands()
            for key in a["parts"]:
                ek = energy(key[0], key[1], groups[key], factors)
                if ek:
                    e = core.add_bands(e, ek)
            w = core.impact(e, factors)["water_l"]
            rows += f"<tr><td>{report.html.escape(name.title())}</td><td>{a['prompt'] + a['completion']:,}</td><td>{w['central']:,.1f} L</td></tr>"
        breakdowns += f"<h2>{title}</h2><table><tr><th>Group</th><th>Tokens</th><th>Water (central)</th></tr>{rows}</table>"

    if api:
        chart_title, pts = "Water per day", daily_points(days, factors, k)
    else:
        chart_title = "Water per export"
        pts = [(h["period"], h["water_l"]["low"], h["water_l"]["central"], h["water_l"]["high"]) for h in state["history"]]
    s = {"impact": imp, "values": vals}
    body = (f'<div class="line">{report.html.escape(line)}</div>' + report.cards(s)
            + f"<p>{vals['bottles']} bottles · {vals['showers']} showers · {vals['tree_days']} tree-days · "
              f"{vals['km_car']} km by car · {vals['pool_pct']}% of an Olympic pool · {tokens:,} tokens "
              f"({completion:,} of them output and thinking)</p>"
            + (f"<p class='sub'>{unknown:,} tokens from unrecognised models not estimated.</p>" if unknown else "")
            + f"<h2>{chart_title}</h2>" + report.bar_chart(pts, "L") + breakdowns)
    with open(os.path.join(out_dir, "team.html"), "w", encoding="utf-8") as f:
        source = "Enterprise Analytics API" if api else "spend export"
        f.write(report.page("Team footprint", f"Period: {period} · {len(everyone)} people, shown only as a total · from the {source}",
                            body, factors, refresh_s=3600 if api else None))
    with open(os.path.join(out_dir, "weekly-line.txt"), "w", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line)
    print(f"Wrote {os.path.join(out_dir, 'team.html')}")
