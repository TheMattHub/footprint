"""Team edition: Claude Team spend CSV -> anonymous team page + one weekly line.

Privacy by construction:
- Columns that identify people (email, uuid, user, name) are read only to count distinct
  users in memory, for the k-floor. They are never written anywhere.
- A breakdown (by product or model family) is shown only if every group in it has at
  least k users; otherwise only the total appears. Fewer than k users overall: refuse.
"""
import csv
import json
import os
import sys
from datetime import date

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


def energy(prod, fam, g, factors):
    """CSV rows have no cache split: assume a share of prompt tokens are cache reads, per band."""
    mult = factors["family_multiplier"].get(fam)
    if mult is None:
        return None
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


def main(args):
    if not args or args[0].startswith("-"):
        sys.exit("usage: footprint team <spend.csv> [--roast] [--period LABEL] [--out DIR] [--k 5]")
    path = args[0]
    opt = {a: args[i + 1] for i, a in enumerate(args[:-1]) if a in ("--period", "--out", "--k")}
    k = int(opt.get("--k", 5))
    out_dir = opt.get("--out", os.path.join(os.path.dirname(os.path.abspath(path)), "footprint-team"))
    period = opt.get("--period", date.today().isoformat())
    tone = "team/roast" if "--roast" in args else "team/gentle"
    factors = core.load_factors()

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

    pts = [(h["period"], h["water_l"]["low"], h["water_l"]["central"], h["water_l"]["high"]) for h in state["history"]]
    s = {"impact": imp, "values": vals}
    body = (f'<div class="line">{report.html.escape(line)}</div>' + report.cards(s)
            + f"<p>{vals['bottles']} bottles · {vals['showers']} showers · {vals['tree_days']} tree-days · "
              f"{vals['km_car']} km by car · {vals['pool_pct']}% of an Olympic pool · {tokens:,} tokens "
              f"({completion:,} of them output and thinking)</p>"
            + (f"<p class='sub'>{unknown:,} tokens from unrecognised models not estimated.</p>" if unknown else "")
            + "<h2>Water per export</h2>" + report.bar_chart(pts, "L") + breakdowns)
    with open(os.path.join(out_dir, "team.html"), "w", encoding="utf-8") as f:
        f.write(report.page("Team footprint", f"Period: {period} · {len(everyone)} people, shown only as a total", body, factors))
    with open(os.path.join(out_dir, "weekly-line.txt"), "w", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line)
    print(f"Wrote {os.path.join(out_dir, 'team.html')}")
