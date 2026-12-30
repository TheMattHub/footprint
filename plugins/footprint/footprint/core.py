"""Impact arithmetic shared by the personal plugin and the team edition.

Tokens are facts; everything here is a model. Every result is a band
(low, central, high) so no caller can show a point estimate by accident.
"""
import json
import math
import os

PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANDS = ("low", "central", "high")
TOKEN_TYPES = ("input", "output", "cache_write", "cache_read")


def load_factors(path=None):
    with open(path or os.path.join(PKG_DIR, "data", "factors.json"), encoding="utf-8") as f:
        return json.load(f)


# Model name -> family, first match wins (all substrings must appear). Specific before general:
# "gpt-5.3-codex" must hit codex before gpt. Multipliers live in factors.json.
FAMILIES = (
    ("fable", ("fable",)), ("opus", ("opus",)), ("sonnet", ("sonnet",)), ("haiku", ("haiku",)),
    ("gpt-astra", ("gpt", "astra")), ("gpt-6-sol", ("gpt-6", "sol")), ("gpt-6-terra", ("gpt-6", "terra")),
    ("gpt-6-luna", ("gpt-6", "luna")),
    ("gpt-codex", ("codex",)), ("gpt-small", ("gpt", "luna")), ("gpt-small", ("gpt", "mini")),
    ("gpt-small", ("gpt", "nano")), ("gpt-mid", ("gpt", "terra")), ("gpt", ("gpt-",)),
    ("gemini-pro", ("gemini", "pro")), ("gemini-flash", ("gemini", "flash")),
)


def model_family(model):
    """'claude-opus-4-5-20251101' -> 'opus'. Unknown models return None and are not estimated."""
    m = (model or "").lower()
    if "gpt-oss" in m:  # OpenAI's open-weight models run on anyone's hardware: no list price to scale by
        return None
    for fam, parts in FAMILIES:
        if all(p in m for p in parts):
            return fam
    return None


def energy_wh(tokens, family, factors):
    """tokens: dict token_type -> count. Returns {band: Wh} or None for unknown families."""
    mult = factors["family_multiplier"].get(family) if family else None
    if mult is None:
        return None
    per = factors["energy_wh_per_mtok"]
    return {b: mult * sum(tokens.get(t, 0) * per[t][b] for t in TOKEN_TYPES) / 1e6 for b in BANDS}


def add_bands(a, b):
    return {k: a.get(k, 0.0) + b.get(k, 0.0) for k in BANDS}


def zero_bands():
    return {b: 0.0 for b in BANDS}


def impact(e_wh, factors):
    """Energy band (Wh) -> energy, CO2e and water bands. Low pairs with low, high with high."""
    g, w = factors["grid_kg_co2e_per_kwh"], factors["water_l_per_kwh"]
    return {
        "wh": dict(e_wh),
        "co2_g": {b: e_wh[b] / 1000 * g[b] * 1000 for b in BANDS},
        "water_l": {b: e_wh[b] / 1000 * w[b] for b in BANDS},
    }


def values(imp, factors, tokens_total=0):
    """Central-band numbers for message templates. Every placeholder a pack may use lives here."""
    u = factors["units"]
    wh, co2, water = imp["wh"]["central"], imp["co2_g"]["central"], imp["water_l"]["central"]
    tree_days = co2 / (u["tree_kg_co2_per_year"] * 1000 / 365)
    return {
        "wh": f"{wh:,.0f}",
        "kwh": f"{wh / 1000:,.2f}",
        "co2_g": f"{co2:,.0f}",
        "co2_kg": f"{co2 / 1000:,.1f}",
        "water_l": f"{water:,.1f}",
        "bottles": f"{water / u['bottle_l']:,.0f}",
        "espressos": f"{water / u['espresso_l']:,.0f}",
        "showers": f"{water / u['shower_l']:,.1f}",
        "pool_pct": f"{100 * water / u['pool_l']:.4f}",
        "tree_days": f"{tree_days:,.1f}",
        "tree_years": f"{tree_days / 365:,.2f}",
        "km_car": f"{co2 / 1000 / u['car_kg_co2_per_km']:,.1f}",
        "tokens_m": f"{tokens_total / 1e6:,.1f}",
    }


def comparisons(imp, factors, most=3):
    """Up to `most` everyday equivalents of the central estimate, as phrases: the ones whose number is easiest to read."""
    u = factors["units"]
    wh, co2, water = imp["wh"]["central"], imp["co2_g"]["central"], imp["water_l"]["central"]
    groups = (  # at most one for water, one for CO2 and two for energy, so that they differ
        (1, ((water / u["bottle_l"], "bottle of water", "bottles of water"),
             (water / u["espresso_l"], "espresso of water", "espressos of water"),
             (water / u["shower_l"], "shower", "showers"))),
        (1, ((co2 / (u["tree_kg_co2_per_year"] * 1000 / 365), "day of a city tree taking up CO2", "days of a city tree taking up CO2"),
             (co2 / 1000 / u["car_kg_co2_per_km"], "km in a petrol car", "km in a petrol car"))),
        (2, ((wh / u["phone_charge_wh"], "phone charge", "phone charges"),
             (wh / u["oven_w"] * 60, "minute of an electric oven", "minutes of an electric oven"),
             (wh / u["oven_w"] * 3600 if wh / u["oven_w"] * 60 < 1 else 0,  # so that a tiny chat has one too
              "second of an electric oven", "seconds of an electric oven"),
             (wh / u["ebike_wh_per_km"], "km on an e-bike", "km on an e-bike"),
             (wh / u["ev_wh_per_km"], "km in an electric car", "km in an electric car"))),
    )
    found = []
    for limit, options in groups:
        # Readable: 1 to 1,000, and the nearer to 10 the better.
        ranked = sorted((abs(math.log10(n / 10)), n, one, many) for n, one, many in options if 1 <= n < 1000)
        found += ranked[:limit]
    out, cars = [], 0
    for _, n, one, many in sorted(found):
        cars += "car" in many.split()
        if len(out) == most or ("car" in many.split() and cars > 1):
            continue  # two cars with different km, one by CO2 and one by energy, would look like a mistake
        shown = f"{n:.1f}" if n < 9.95 else f"{n:.0f}"
        shown = shown[:-2] if shown.endswith(".0") else shown
        out.append(f"{shown} {one if shown == '1' else many}")
    return out


def fmt_band(band, unit, digits=1):
    return f"{band['central']:,.{digits}f} {unit} (range {band['low']:,.{digits}f}–{band['high']:,.{digits}f})"
