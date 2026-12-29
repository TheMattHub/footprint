"""Summaries, text receipts and HTML pages. No JavaScript, no external assets."""
import html
import textwrap
from datetime import date

from . import core, prices


def summarize(tokens_by_model, factors):
    """{model: {token_type: n}} -> energy/CO2/water bands plus token bookkeeping."""
    e = core.zero_bands()
    by_type = {t: 0 for t in core.TOKEN_TYPES}
    unknown = 0
    per_model = []
    for model, toks in sorted(tokens_by_model.items()):
        n = sum(toks.get(t, 0) for t in core.TOKEN_TYPES)
        for t in core.TOKEN_TYPES:
            by_type[t] += toks.get(t, 0)
        em = core.energy_wh(toks, core.model_family(model), factors)
        if em is None:
            unknown += n
        else:
            e = core.add_bands(e, em)
        per_model.append((model, n, em))
    imp = core.impact(e, factors)
    total = sum(by_type.values())
    return {"impact": imp, "by_type": by_type, "tokens": total, "unknown_tokens": unknown,
            "output_estimated": sum(t.get("output_estimated", 0) for t in tokens_by_model.values()),
            "per_model": per_model, "values": core.values(imp, factors, total)}


def price_rows(bill, width):
    """The receipt's dollar lines: total first, then each model."""
    def row(name, cost):
        cost = prices.fmt(cost)
        room = width - len(cost) - 1
        return (name if len(name) <= room else name[:room - 1] + "…").ljust(room) + " " + cost
    return [row("API price", bill["total"]),
            *(row("  " + m, c) for m, c in bill["models"])]


SIGNOFF = "THANK YOU, COME AGAIN"


def receipt(title, s, factors, width=46, bill=None, signoff=None):
    """What it cost the planet first, then the tokens behind it; nothing wider than `width`."""
    imp, v = s["impact"], s["values"]
    line = "-" * width
    head = ["FOOTPRINT AI".center(width), title.center(width), line]
    foot = [r.center(width) for r in textwrap.wrap(signoff or SIGNOFF, width)]
    if not s["tokens"]:
        return "\n".join(r.rstrip() for r in head + [
            "Nothing on the tab.".center(width), "The auditor finds this suspicious.".center(width), line,
            "  Use Claude Code, Codex or Gemini CLI, then", "  ask again: this reads the logs they keep."])
    rows = [
        *head,
        f"{'water':<10}{core.fmt_band(imp['water_l'], 'L'):>36}",
        f"{'CO2e':<10}{core.fmt_band({k: x / 1000 for k, x in imp['co2_g'].items()}, 'kg', 2):>36}",
        f"{'energy':<10}{core.fmt_band({k: x / 1000 for k, x in imp['wh'].items()}, 'kWh', 2):>36}",
        line,
        f"  = {v['bottles']} bottles of water ({v['espressos']} espressos)",
        f"  = {v['tree_days']} days of one urban tree's CO2 work",
        f"  = {v['km_car']} km in an average petrol car",
        line,
        *(f"{t.replace('_', ' '):<22}{s['by_type'][t]:>24,}" for t in core.TOKEN_TYPES),
        line,
        *(price_rows(bill, width) + [line] if bill else []),
    ]
    if s["unknown_tokens"]:
        rows += [f" {s['unknown_tokens']:,} tokens from unknown models", " not estimated"]
    if s["output_estimated"]:
        rows += [f" {s['output_estimated']:,} output tokens estimated", " from the text: the log had a placeholder"]
    if bill:
        rows += [f" API list prices of {bill['revision']}:", " not your bill if you have a subscription"]
        if any(c is None for _, c in bill["models"]):
            rows.append(" 'no price': not in our list or the total")
    rows += textwrap.wrap(f"water: {factors['water_scope']}", width, initial_indent=" ", subsequent_indent=" ")
    rows += [f" factors {factors['revision']}", " estimates (low–high), not measurements", line, *foot]
    return "\n".join(r.rstrip() for r in rows)


CSS = """
:root{color-scheme:light dark;--ink:#1d2a24;--soft:#5b6b62;--page:#f6f8f4;--card:#fff;--rule:#e6ece8;--head:#eef3ef;--bar:#3f8f6b;--say:#1d2a24;--said:#e9f5ec}
@media (prefers-color-scheme:dark){:root{--ink:#e4ece7;--soft:#9fb0a6;--page:#141a17;--card:#1e2622;--rule:#2d3832;--head:#26302b;--bar:#58b389;--say:#2a3831;--said:#e9f5ec}}
body{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:var(--ink);background:var(--page)}
h1{font-size:1.6rem;margin:.2rem 0}.sub{color:var(--soft)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.8rem;margin:1.2rem 0}
.card{background:var(--card);border-radius:10px;padding:.9rem 1rem;box-shadow:0 1px 3px #0001}
.card b{display:block;font-size:1.5rem}.card small{color:var(--soft)}
.line{background:var(--say);color:var(--said);border-radius:10px;padding:1rem 1.2rem;font-size:1.1rem;margin:1rem 0}
.auditor{display:flex;align-items:center;gap:1rem}.auditor svg{width:60px;height:65px;flex:none}
pre.receipt{background:var(--card);padding:1rem;border-radius:4px;box-shadow:0 1px 3px #0002;width:max-content;max-width:100%;box-sizing:border-box;overflow:auto;font-size:12.5px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:var(--card);border-radius:10px;overflow:hidden}
td,th{padding:.4rem .7rem;text-align:left;border-bottom:1px solid var(--rule)}th{background:var(--head)}
.bar{fill:var(--bar)}.range{stroke:var(--ink);stroke-opacity:.35;fill:none}.tick{fill:var(--soft)}.peak{fill:var(--ink);font-weight:600;stroke:var(--page);stroke-width:4px;paint-order:stroke}
.note{color:var(--soft);font-size:.85rem;margin-top:2rem}
"""


def cards(s, bill=None):
    v, imp = s["values"], s["impact"]
    w = imp["water_l"]
    c = imp["co2_g"]
    items = [
        (f"{v['water_l']} L", f"water · range {w['low']:,.1f}–{w['high']:,.1f}"),
        (f"{v['tree_days']}", "tree-days of CO2"),
        (f"{v['kwh']} kWh", f"energy · range {imp['wh']['low']/1000:,.2f}–{imp['wh']['high']/1000:,.2f}"),
        (f"{v['co2_kg']} kg", f"CO2e · range {c['low']/1000:,.1f}–{c['high']/1000:,.1f}"),
    ]
    if bill:
        items.append((prices.fmt(bill["total"]), "at API list prices · not a subscription's bill"))
    return '<div class="cards">' + "".join(
        f'<div class="card"><b>{html.escape(a)}</b><small>{html.escape(b)}</small></div>' for a, b in items) + "</div>"


def bar_chart(points, unit, height=160, width=820):
    """points: [(label, low, central, high)] -> SVG bars (central) with whiskers (low-high)."""
    if not points:
        return "<p class='sub'>No data yet.</p>"
    # Scale to the central values: the bands are so wide that scaling to 'high' flattens every bar.
    # Whiskers that go off the top are cut there, and the caption says so.
    top = (max(p[2] for p in points) or 1) * 1.4
    n = len(points)
    bw = width / n
    out = [f'<svg viewBox="0 0 {width} {height + 24}" width="100%" role="img" aria-label="{html.escape(unit)} per period">']
    for i, (label, lo, mid, hi) in enumerate(points):
        x = i * bw + bw * 0.15
        w = bw * 0.7
        y = height - mid / top * height
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{height - y:.1f}" rx="2" class="bar"><title>{html.escape(label)}: {mid:,.2f} {unit} ({lo:,.2f}–{hi:,.2f})</title></rect>')
        cx = x + w / 2
        y_hi = max(0.0, height - hi / top * height)
        out.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y_hi:.1f}" y2="{height - lo / top * height:.1f}" class="range"/>')
        if n <= 12 or i % max(1, n // 10) == 0:
            out.append(f'<text x="{cx:.1f}" y="{height + 16}" font-size="11" text-anchor="middle" class="tick">{html.escape(label[-5:])}</text>')
    peak = max(range(n), key=lambda i: points[i][2])
    if points[peak][2]:  # one number to read the others by
        x = min(max(peak * bw + bw / 2, 24), width - 24)
        out.append(f'<text x="{x:.1f}" y="{height - points[peak][2] / top * height - 6:.1f}" font-size="12" text-anchor="middle" '
                   f'class="peak">{points[peak][2]:,.1f} {html.escape(unit)}</text>')
    out.append("</svg><p class='sub'>Bars are the central estimate. The thin lines are its range, cut off at the top.</p>")
    return "".join(out)


def says(text, face_svg=""):
    """The auditor's box at the top of a page; face_svg is one of our own files in media/."""
    return f'<div class="line auditor">{face_svg}<span>{html.escape(text)}</span></div>'


def page(title, subtitle, body, factors, refresh_s=None):
    # A page left open on a shared screen picks up the scheduled rebuilds by itself.
    meta = f'<meta http-equiv="refresh" content="{int(refresh_s)}">' if refresh_s else ""
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{meta}
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>{CSS}</style></head><body>
<h1>{html.escape(title)}</h1><div class="sub">{html.escape(subtitle)}</div>
{body}
<p class="note">Estimates, not measurements: Anthropic publishes no energy data, so every number is a model with a wide range.
Factors revision {html.escape(factors['revision'])}; water scope: {html.escape(factors['water_scope'])}.
Generated {date.today().isoformat()} by Footprint AI.</p></body></html>"""
