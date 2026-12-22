"""What the counted tokens would cost at the vendors' official API list prices.

Not a bill: someone on a subscription does not pay per token. The prices ship in data/prices.json,
so nothing is looked up online. A model without an official price stays unpriced and is said so.
"""
import json
import os
import re

from . import core

# What may follow a listed name and still be the same model: a snapshot date, "-latest", "-preview", "[1m]"
# or Bedrock's "-v1:0". Anything else is another model, which may cost something else.
SAME_MODEL = re.compile(r"([-@]\d{8}|-\d{4}-\d\d-\d\d|-latest|-preview(-\d\d-\d{2,4})?(-customtools)?|-v\d+(:\d+)?|\[1m\])*")


def load_prices(path=None):
    with open(path or os.path.join(core.PKG_DIR, "data", "prices.json"), encoding="utf-8") as f:
        return json.load(f)


def price_of(model, day, prices):
    """The model's price on that day, or None."""
    name = (model or "").lower().rsplit("/", 1)[-1]  # OpenRouter: "anthropic/claude-opus-5.6"
    if "claude-" in name:
        name = name[name.index("claude-"):].replace(".", "-")  # Bedrock: "us.anthropic.claude-..."
    for key in sorted(prices["models"], key=len, reverse=True):
        if name.startswith(key) and SAME_MODEL.fullmatch(name[len(key):]):
            entry = prices["models"][key]
            for p in entry if isinstance(entry, list) else [entry]:
                if day <= p.get("until", "9999"):
                    return p
            return None
    return None


def thresholds(prices):
    """Prompt sizes at which some model's price changes, so the ledger can keep those requests apart."""
    entries = [p for e in prices["models"].values() for p in (e if isinstance(e, list) else [e])]
    return sorted({p["long"]["over"] for p in entries if "long" in p})


def dollars(tokens, price, over=0, fast=False):
    """tokens: dict token_type -> count, plus cache_write_1h, the part of cache_write kept for an hour.
    over: the highest threshold the requests' prompts went past."""
    write = price.get("cache_write", price["input"])
    hour = min(tokens.get("cache_write_1h", 0), tokens["cache_write"])
    inp = (tokens["input"] * price["input"] + tokens["cache_read"] * price.get("cache_read", price["input"])
           + (tokens["cache_write"] - hour) * write + hour * price.get("cache_write_1h", write))
    out = tokens["output"] * price["output"]
    long = price.get("long")
    if long and over >= long["over"]:
        inp, out = inp * long["input_x"], out * long["output_x"]
    return (inp + out) * (price.get("fast_x", 1) if fast else 1) / 1e6


def bill(usage, prices):
    """ledger.billed() rows -> {"total": $ or None, "models": [(model, $ or None)], dearest first, "revision"}.
    A model priced on some days only (an unlisted day) counts as unpriced: half a price would mislead."""
    per = {}
    for model, day, over, fast, tokens in usage:
        if not any(tokens.values()):
            continue  # Claude Code writes "<synthetic>" lines with no tokens
        p = price_of(model, day, prices)
        cost = None if p is None else dollars(tokens, p, over, fast)
        before = per.get(model, 0.0)
        per[model] = None if cost is None or before is None else before + cost
    models = sorted(per.items(), key=lambda x: (x[1] is None, -(x[1] or 0), x[0]))
    known = [c for _, c in models if c is not None]
    return {"total": sum(known) if known or not models else None, "models": models, "revision": prices["revision"]}


def fmt(cost):
    if cost is None:
        return "no price"
    return "<$0.01" if 0 < cost < 0.005 else f"${cost:,.2f}"
