"""Tone packs: plain text files, one line per message.

Format (deliberately not YAML: zero dependencies, and anyone can add a line):
    # comment
    plain line                    -> tier 1
    [2] harsher line              -> tier 2 (evil packs escalate 1..3 as the day goes on)
Placeholders like {water_l} are filled from core.values(); a line with an unknown
placeholder is skipped rather than shown broken.

Selection is a shuffle bag: every line is shown once before any repeats, and the
last few lines are kept out of the next bag so a reshuffle never repeats immediately.
"""
import os
import random
import re

from .core import PKG_DIR

TIER_RE = re.compile(r"^\[(\d)\]\s*")
RECENT = 10


def pack_path(name):
    """name like 'evil/milestone'. A user copy in ~/.footprint/packs wins over the shipped one."""
    from .ledger import home
    user = os.path.join(home(), "packs", name + ".txt")
    return user if os.path.exists(user) else os.path.join(PKG_DIR, "packs", name + ".txt")


def load(name):
    lines = []
    with open(pack_path(name), encoding="utf-8") as f:
        for raw in f:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            m = TIER_RE.match(s)
            lines.append((int(m.group(1)) if m else 1, s[m.end():] if m else s))
    return lines


def pick(name, state, vals=None, tier=None):
    """Draw the next line from the shuffle bag. state is a dict persisted by the caller."""
    lines = load(name)
    pool = [i for i, (t, _) in enumerate(lines) if tier is None or t == tier]
    if not pool and tier is not None:  # pack has no lines at this tier: use everything below it
        pool = [i for i, (t, _) in enumerate(lines) if t <= tier] or list(range(len(lines)))
    key = f"{name}:{tier}:{len(lines)}"  # a changed pack gets a fresh bag
    bag = state.setdefault("bags", {}).setdefault(key, {"left": [], "recent": []})
    for _ in range(len(pool) + 1):
        if not bag["left"]:
            fresh = [i for i in pool if i not in bag["recent"]] or pool
            random.shuffle(fresh)
            bag["left"] = fresh
        i = bag["left"].pop()
        keep = min(RECENT, len(pool) - 1)
        bag["recent"] = (bag["recent"] + [i])[-keep:] if keep > 0 else []
        try:
            return lines[i][1].format(**(vals or {}))
        except (KeyError, IndexError, ValueError):
            continue  # bad placeholder: skip this line
    return None
