"""Live roasts (opt-in, spends tokens): the smallest Claude model writes a fresh milestone line.

The hook never waits for the model. After a milestone it starts `prepare` detached; that asks
`claude -p` for one line about today's numbers and stores it. The next milestone shows it instead
of a pack line, with its own cost attached, and the tokens it used go into the ledger like any
others. Anything that fails just leaves the shipped packs in charge.

Only today's numbers and the tone are sent: never prompts, code or file names.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import date

from . import core, ledger, report

INNER = "FOOTPRINT_INNER"  # set on the roast's own claude process; the hook sees it and does nothing
MODEL = "haiku"
BANNED = re.compile(r"\b(die|dies|dead|death|suicide|kill\w*|drown\w*|murder\w*|starv\w*|famine)\b", re.I)

SYSTEM = (
    "You write one-line milestone messages for Thirsty Tokens, a tool that shows developers the energy, "
    "water and CO2 behind their AI coding. Rules: one short sentence, at most 20 words, plain text, no "
    "quotes, no emoji, no hashtags. Use one or two of the numbers given, exactly as given. Roast the "
    "usage, never the person: no jokes about identity, looks, intelligence or ability. Nothing about "
    "death, self-harm or violence, and no harm befalling people, villages or animals: the victims are "
    "glaciers, lakes, trees and the user's own carbon budget. Make it funny: one vivid, absurd image or comparison, specific "
    "and surprising. Avoid cliches about polar bears."
)
TONE = {
    "gentle": "Tone: dry, warm, a raised eyebrow.",
    "evil": {1: "Tone: snide and smug.", 2: "Tone: openly exasperated, theatrical.",
             3: "Tone: villainous, outrageous, gleefully over the top."},
}


def prompt(values, mode, tier):
    tone = TONE["evil"][tier] if mode == "evil" else TONE["gentle"]
    facts = (f"Today so far: {values['water_l']} L of water, {values['co2_g']} g CO2e, {values['kwh']} kWh, "
             f"{values['tokens_m']} million tokens, {values['espressos']} espressos of water, "
             f"{values['km_car']} km of driving in CO2.")
    return f"{facts} {tone} Write the line."


def available():
    return shutil.which("claude") is not None


def clean(text):
    """One safe line, or None."""
    line = " ".join((text or "").split()).strip().strip('"').strip()
    if not line or len(line) > 220 or BANNED.search(line):
        return None
    return line


def ask(values, mode, tier, timeout=90):
    """Run claude -p once. Returns (line, usage dict, model) or None."""
    exe = shutil.which("claude")
    if not exe:
        return None
    cmd = [exe, "-p", prompt(values, mode, tier), "--model", MODEL, "--output-format", "json",
           "--system-prompt", SYSTEM, "--tools", "", "--no-session-persistence",
           # Keep the call small: no MCP servers, skills or user settings, no extended thinking.
           "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
           "--settings", '{"alwaysThinkingEnabled": false}', "--effort", "low"]
    env = dict(os.environ, **{INNER: "1", "MAX_THINKING_TOKENS": "0", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                           env=env, cwd=ledger.home(), stdin=subprocess.DEVNULL)
        out = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if out.get("is_error"):
        return None
    line = clean(out.get("result"))
    models = list((out.get("modelUsage") or {}).keys())
    return (line, out.get("usage") or {}, models[0] if models else "claude-haiku") if line else None


def cost_note(usage, model, factors):
    """'This roast: 12 mL of water.' from the roast's own tokens."""
    toks = {"input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
            "cache_write": usage.get("cache_creation_input_tokens", 0),
            "cache_read": usage.get("cache_read_input_tokens", 0)}
    s = report.summarize({model: toks}, factors)
    ml = s["impact"]["water_l"]["central"] * 1000
    return f"(This roast cost {ml:,.1f} mL of water.)" if ml >= 0.1 else "(This roast cost under 0.1 mL of water.)"


def prepare(mode, tier):
    """Write the next roast into the ledger. Runs detached from the hook."""
    factors = core.load_factors()
    db = ledger.connect()
    with db:
        t = date.today().isoformat()
        values = report.summarize(ledger.totals(db, t, t), factors)["values"]
    got = ask(values, mode, tier)
    if not got:
        db.close()
        return
    line, usage, model = got
    with db:
        db.execute(ledger.UPSERT, (f"roast:{uuid.uuid4()}", date.today().isoformat(), model,
                                   int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0),
                                   int(usage.get("cache_creation_input_tokens") or 0),
                                   int(usage.get("cache_read_input_tokens") or 0)))
        ledger.kv_set(db, "roast_next", {"day": date.today().isoformat(), "mode": mode,
                                         "text": f"{line} {cost_note(usage, model, factors)}"})
    db.close()


def take(db, mode):
    """The prepared roast for today in this mode, removed so it shows once; else None."""
    r = ledger.kv_get(db, "roast_next", {})
    if r.get("day") != date.today().isoformat() or r.get("mode") != mode or not r.get("text"):
        return None
    ledger.kv_set(db, "roast_next", {})
    return r["text"]


def launch(mode, tier):
    """Start `prepare` detached; never raises, never waits."""
    try:
        if not available():
            return False
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000 | 0x00000200
        else:
            kw["start_new_session"] = True
        subprocess.Popen([sys.executable, root, "roast-prepare", mode, str(tier)], **kw)
        return True
    except Exception:
        return False
