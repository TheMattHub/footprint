"""Footprint AI command line. Every entry point the plugin uses goes through here.

The hook must never break the user's session (Claude Code, Codex or Gemini CLI): any error is logged to ~/.footprint/error.log
and the hook exits 0 with no output.
"""
import contextlib
import io
import json
import os
import re
import shlex
import sys
import time
import traceback
import webbrowser
from datetime import date, datetime, timedelta

from . import chat, core, ledger, messages, prices, report

DEFAULT_CONFIG = {"mode": "gentle", "muted_until": None, "step_wh": 200, "pace": "normal", "fancy": False, "screen": "app", "roast": False, "tips": True}
POPUPS = ("stage", "glass", "scene", "float")  # the fancy styles that open a window of their own
SPARK = "▁▂▃▄▅▆▇█"


def log_error():
    try:
        os.makedirs(ledger.home(), exist_ok=True)
        with open(os.path.join(ledger.home(), "error.log"), "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
    except OSError:
        pass


def config(db):
    return {**DEFAULT_CONFIG, **ledger.kv_get(db, "config", {})}


def scene_style(cfg):
    """The style scenes play in, or False. "auto" is what a new user starts with: the best style."""
    from . import popup
    if cfg["fancy"] == "auto":  # asked each time: the next session may be over SSH
        return popup.best_style() if popup.can_play() else False
    return cfg["fancy"]


def muted(cfg):
    return bool(cfg["muted_until"]) and cfg["muted_until"] >= date.today().isoformat()


def today_summary(db, factors):
    t = date.today().isoformat()
    return report.summarize(ledger.totals(db, t, t), factors)


def day_tier(wh):
    """How heavy the day is: 1, 2 from 1 kWh, 3 from 4 kWh. The same at every pace."""
    return 1 if wh < 1000 else 2 if wh < 4000 else 3


# How often the auditor speaks and plays a scene: what the milestones are multiplied by.
PACES = {"often": 0.25, "normal": 1, "rare": 4}


def milestone_at(k):
    """Milestone k (from 0) in steps: 1, 2.5, 5, 10, 17.5, 27.5... Each gap is a little wider than the last,
    so four times the use brings about twice the milestones. Even steps meant over a hundred on a heavy day."""
    return 2.5 + 1.25 * k * (k - 1) if k else 1


def step_wh(cfg):
    return max(1, cfg["step_wh"] * PACES.get(cfg["pace"], 1))


def milestone_count(wh, cfg):
    """Milestones passed today."""
    n = 0
    while wh >= milestone_at(n) * step_wh(cfg):
        n += 1
    return n


def milestones_text(cfg):
    at = [milestone_at(k) * step_wh(cfg) for k in range(6)]
    return ", ".join(f"{x / 1000:g} kWh" if x >= 1000 else f"{x:g} Wh" for x in at)


# The auditor's face on milestone messages: it sours as the day gets heavier, meaner in evil mode.
FACES = {"gentle": ("🧐", "🤨", "😤"), "evil": ("😠", "😡", "😈")}


def face(mode, tier):
    return FACES.get(mode, FACES["gentle"])[tier - 1]


def status_text(db, factors, cfg, s):
    v = s["values"]
    days = ledger.daily(db, 7)
    week = []
    for i in range(6, -1, -1):
        d = (date.today() - timedelta(days=i)).isoformat()
        week.append(report.summarize(days.get(d, {}), factors)["impact"]["wh"]["central"])
    top = max(week) or 1
    spark = (" " + "".join(SPARK[min(7, int(x / top * 7.999))] if x else " " for x in week).lstrip()) if any(week) else ""
    st = {"text": ""} if muted(cfg) else ledger.kv_get(db, "quip", {})  # muted: the numbers stay, the jokes go
    if not muted(cfg) and (st.get("day") != date.today().isoformat() or st.get("mode") != cfg["mode"]):
        bags = ledger.kv_get(db, "bags", {})
        st = {"day": date.today().isoformat(), "mode": cfg["mode"],
              "text": messages.pick(f"{cfg['mode']}/quip", bags) or ""}
        ledger.kv_set(db, "bags", bags)
        ledger.kv_set(db, "quip", st)
    quip = f" · {st['text']}" if st["text"] else ""
    # Grams below 1 kg, so a light day doesn't read "0.0 kg".
    co2_g = s["impact"]["co2_g"]["central"]
    co2 = f"{co2_g / 1000:,.1f} kg" if co2_g >= 1000 else f"{co2_g:,.0f} g"
    return f"Today: 💧 {v['water_l']} L of water · 🌳 {co2} CO2{spark}{quip}"


def write_status(text):
    """Dated file, so the status line never shows yesterday's 'today'."""
    h = ledger.home()
    name = f"statusline-{date.today().isoformat()}.txt"
    for old in os.listdir(h):
        if old.startswith("statusline-") and old != name:
            try:
                os.remove(os.path.join(h, old))
            except OSError:
                pass
    with open(os.path.join(h, name), "w", encoding="utf-8") as f:
        f.write(text)


def write_milestone(text, tier, mode, scene, popup, style=None):
    """The last milestone, for displays such as the VS Code extension. Replaced atomically, so a
    watcher never reads half a file. popup: a pop-up already plays the scene, so nobody else should.
    style: the user's fancy style; "editor" asks the app they work in to play it (hooks/register.js)."""
    path = os.path.join(ledger.home(), "last-milestone.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"time": datetime.now().isoformat(timespec="seconds"), "text": text, "tier": tier,
                   "mode": mode, "scene": scene, "popup": popup, "style": style or None}, f)
    os.replace(tmp, path)


def refresh(db, transcript_path=None, days=7):
    """Ingest new usage from every tool's log folder, from files touched in the last `days` (the
    hook's 7 are also the first run's backfill; receipts and reports pass their own period).
    Walking all folders costs tens of milliseconds, so this runs every time, with no per-tool rules."""
    for root in ledger.roots().values():
        ledger.scan(db, root, max_age_days=days)
    ledger.scan(db, ledger.roots()["claude"], days, ledger.ingest_visible)
    if transcript_path:  # in case the tool's folder sits where roots() cannot see it
        ledger.ingest_file(db, transcript_path)
        with contextlib.suppress(OSError):  # a new session's log may not exist yet
            ledger.ingest_visible(db, transcript_path)


# Shown once, on the hook's first run: it says how to stop the scenes, and live roasts must be found to be chosen.
INTRO = """The auditor has moved in. They count your tokens on this machine, spend none, and speak up as the day gets heavier.
{scenes}
  {cmd}auditor evil    a meaner auditor (gentle: back to manners, mute: silence)
  {cmd}auditor roast on    Claude writes fresh roasts, about 1,300 tokens each"""
# New users get scenes, unless nothing can draw them here; then they are told how to look for them.
INTRO_SCENES = """Pixel-art scenes come with them, free: the more you use, the more you see. {when}
  {cmd}scenes off    no more scenes (scenes rare, scenes often: fewer or more; scenes glass: water that bends your code, Windows)"""
INTRO_NO_SCENES = "  {cmd}scenes preview    see a pixel-art scene, free (scenes on: one at each milestone)"
WELCOME = "I am the auditor. I count your tokens, and this lake counts on you. Enough already? {cmd}scenes off"
# What the user types before a command's name in each tool. Each tool's hook names itself; Claude Code's does not.
TYPED = {"claude": "/footprint:", "codex": "footprint ", "gemini": "/footprint:"}


def cmd_hook(args):
    from . import advice, popup, roast, watch
    if os.environ.get(roast.INNER):
        return  # the live roast's own claude call: no ingest, no message, no recursion
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    factors = core.load_factors()
    with contextlib.closing(ledger.connect()) as db, db:  # closed on every way out, also when muted
        refresh(db, data.get("transcript_path"))
        cfg = config(db)
        s = today_summary(db, factors)
        if in_cloud() and not s["tokens"]:
            return  # every cloud chat starts on a new machine: the first message would come in each one
        write_status(status_text(db, factors, cfg, s))
        if watch.running():  # it has no app of its own: this is where its scenes belong
            ledger.kv_set(db, "agent_window", popup.from_gdi("agent_window", popup.project()))
        if muted(cfg):
            return
        intro, welcome, cmd = None, False, TYPED.get((args or ["claude"])[0], TYPED["claude"])
        if not ledger.kv_get(db, "intro_shown"):
            chosen = ledger.kv_get(db, "config", {})
            # Versions before 0.2.6 left no intro_shown, but did leave a milestone or, in the settings, step_wh.
            old = "step_wh" in chosen or ledger.kv_get(db, "milestone")
            if "fancy" not in chosen and not old and popup.can_play():
                ledger.kv_set(db, "config", {**chosen, "fancy": "auto"})
                cfg = config(db)
                welcome = not watch.running() and not popup.presenting()
            scenes = INTRO_SCENES if cfg["fancy"] == "auto" else INTRO_NO_SCENES
            intro = INTRO.format(cmd=cmd, scenes=scenes.format(
                cmd=cmd, when="One is playing now." if welcome else "The first comes at a milestone."))
            ledger.kv_set(db, "intro_shown", date.today().isoformat())
        wh = s["impact"]["wh"]["central"]
        n, day = milestone_count(wh, cfg), day_tier(wh)
        ms = ledger.kv_get(db, "milestone", {})
        last = ms.get("n", 0) if ms.get("day") == date.today().isoformat() else 0
        msg, tip, style = None, None, scene_style(cfg)
        bags = ledger.kv_get(db, "bags", {})
        if cfg["tips"]:
            try:
                tip = advice.advise(db, data.get("transcript_path"), cfg["mode"], bags, factors)
            except Exception:  # advice must not cost the user the milestone
                log_error()
        if n < last:  # an update changed the factors or the steps: don't stay silent until n catches up
            ledger.kv_set(db, "milestone", {"day": date.today().isoformat(), "n": n})
        if n > last:
            ledger.kv_set(db, "milestone", {"day": date.today().isoformat(), "n": n})
            tier = day if cfg["mode"] == "evil" else None
            if not tip and style in POPUPS and not watch.running():
                # Its scene plays below; a companion started later today need not play it again.
                ledger.kv_set(db, "watch_milestone", {"day": date.today().isoformat(), "n": n})
            msg = (cfg["roast"] and roast.take(db, cfg["mode"])) or messages.pick(
                f"{cfg['mode']}/milestone", bags, s["values"], tier)
        if msg or tip:
            ledger.kv_set(db, "bags", bags)
        companion = not tip and watch.running()  # it plays milestones itself, and counts them
    lines = ([f"{face(cfg['mode'], day)} {msg}"] if msg else []) + ([f"{face(cfg['mode'], day)} {tip}"] if tip else []) + ([intro] if intro else [])
    if not lines:
        return
    print(json.dumps({"systemMessage": "\n".join(lines)}))
    sys.stdout.flush()  # the text first; the pop-up is extra and must never delay or replace it
    if welcome:
        popup.launch(WELCOME.format(cmd=cmd), 1, cfg["mode"], "lake", style, popup.chosen_screen(cfg))
    if msg or tip:
        # Both at once is rare, and only one can be played: the advice is the one worth acting on.
        text, scene = (tip, popup.ADVICE) if tip else (msg, popup.pick_scene(day))
        # "editor" and off start none, and the VS Code extension, if installed, plays the scene instead.
        # The companion sees milestones by itself, but not advice.
        # The welcome scene is playing now, so a message that comes with it has none of its own.
        started = welcome or companion or style in POPUPS and popup.launch(
            text, day, cfg["mode"], scene, style, popup.chosen_screen(cfg))
        write_milestone(text, day, cfg["mode"], scene, bool(started), style)
    if msg and cfg["roast"]:
        roast.launch(cfg["mode"], day)  # written now, shown at the next milestone


def split_args(text):
    """Like a shell, but a backslash is just a character: Windows paths survive."""
    lex = shlex.shlex(text, posix=True)
    lex.whitespace_split, lex.escape, lex.commenters = True, "", ""
    return list(lex)


def captured(data, argv):
    """What the command prints, run in the folder the user typed it in."""
    if os.path.isdir(data.get("cwd") or ""):
        os.chdir(data["cwd"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            main(argv)
        except SystemExit as e:  # a usage message, not a failure of the hook
            if isinstance(e.code, str):
                print(e.code)
    return out.getvalue().strip("\n") or "Done."


# The plugin's commands in Claude Code (commands/*.md), and what each one runs before the typed arguments.
SLASH = {"footprint": [], "report": ["report", "--open"], "auditor": ["auditor"], "scenes": ["scenes"],
         "display": ["display"], "team": ["team"]}


def cmd_answer(_args):
    """Answer one of the plugin's typed commands from the UserPromptExpansion hook. Blocking the expansion
    shows our output to the user and never calls the model, which would otherwise re-read the whole
    conversation just to repeat it. On any error we print nothing and the command expands as usual."""
    data = json.loads(sys.stdin.read())
    plugin, _, name = (data.get("command_name") or "").partition(":")
    if plugin != "footprint" or name not in SLASH:
        return
    text = data.get("command_args") or ""
    try:
        argv = split_args(text)
    except ValueError:  # a quote left open
        argv = text.split()
    try:
        reason = captured(data, SLASH[name] + argv)
    except FileNotFoundError as e:  # a spend export that is not there
        reason = f"{e.strerror}: {e.filename}"
    print(json.dumps({"decision": "block", "reason": reason,
                      "hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "suppressOriginalPrompt": True}}))


# A prompt that is a Footprint AI command and nothing else: "footprint report the bug" is for the model.
TYPED_COMMAND = re.compile(
    r"footprint(\s+(today|week|month|help|report(\s+--open)?|(mode\s+)?(gentle|evil)|mute(\s+--(week|forever))?|unmute"
    r"|fancy(\s+(on|off|editor|stage|glass|float|scene))?"
    r"|popup(\s+(tree|lake|glacier|squirrel|bear|duck|papers))?(\s+--(stage|glass|float|scene))?"
    r"|(tips|roast)(\s+(on|off))?|statusline|watch(\s+stop)?"
    r"|auditor(\s+(gentle|evil|mute(\s+--(week|forever))?|unmute|(tips|roast)(\s+(on|off))?))?"
    r"|scenes(\s+(on|off|often|normal|rare|screen(\s+(app|\d+))?|editor|stage|glass|float|scene"
    r"|preview(\s+(tree|lake|glacier|squirrel|bear|duck|papers))?(\s+(--)?(stage|glass|float|scene))?))?"
    r"|display(\s+(watch(\s+stop)?|statusline))?|team|team\s+(--api|\S+\.csv|\"[^\"]+\.csv\")(\s+--.*)?))?", re.I)


def cmd_prompt(args):
    """Answer a Footprint AI command typed in Codex ("footprint week") or Gemini CLI ("/footprint week")
    from the hook that sees each prompt first. Blocking the prompt shows our output to the user and never
    calls the model. For any other prompt, and on any error, we print nothing and the prompt goes through."""
    data = json.loads(sys.stdin.read())
    text = (data.get("prompt") or "").strip()
    tool = (args or ["codex"])[0]
    # In Gemini CLI a leading slash is our own /footprint command, so whatever follows is meant for us.
    if not ((tool == "gemini" and re.match(r"/footprint(\s|$)", text)) or TYPED_COMMAND.fullmatch(text)):
        return
    try:
        argv = split_args(text)[1:]
    except ValueError:  # a quote left open
        argv = text.split()[1:]
    argv = [a.lower() for a in argv[:1]] + (argv[1:] if argv[:1] and argv[0].lower() == "team" else [a.lower() for a in argv[1:]])
    if argv[:1] in (["statusline"], ["setup-statusline"]) or argv[:2] == ["display", "statusline"]:
        name = {"codex": "Codex", "gemini": "Gemini CLI"}.get(tool, "This tool")
        reason = f"{name} has no status line a plugin can write to. Type {'/footprint' if tool == 'gemini' else 'footprint'} for today's receipt."
    else:
        try:
            reason = captured(data, argv)
        except FileNotFoundError as e:  # a spend export that is not there
            reason = f"{e.strerror}: {e.filename}"
    # Both tools print the reason after a label, so a receipt starts on a line of its own.
    print(json.dumps({"decision": "block", "reason": ("\n" if "\n" in reason else "") + reason}))


def usage_since(db, since, factors):
    """(summary, bill) of the days from `since` on."""
    # Outside the hook, which must stay quick; and with the period's own reach, as refresh() has.
    ledger.scan(db, ledger.roots()["claude"], (date.today() - date.fromisoformat(since)).days + 1, ledger.ingest_billing)
    listed = prices.load_prices()
    return (report.summarize(ledger.totals(db, since), factors),
            prices.bill(ledger.billed(db, since, prices.thresholds(listed)), listed))


def sign_off(db):
    """The receipt's last line, in the auditor's current tone."""
    try:
        with db:
            bags = ledger.kv_get(db, "bags", {})
            line = messages.pick(f"{config(db)['mode']}/signoff", bags)
            ledger.kv_set(db, "bags", bags)
        return line
    except Exception:  # a broken pack of the user's own must not cost them the receipt
        log_error()
        return None


def verdict(s, pts, mode):
    """The auditor's summary at the top of the report."""
    if not s["tokens"]:
        return "Thirty days and nothing on the tab. Either you are a saint or the logs are elsewhere."
    v, top = s["values"], max(pts, key=lambda p: p[2])
    end = ("You drank none of them." if mode == "evil" else "The servers say thank you.")
    text = f"{v['water_l']} L of water in 30 days, or {v['bottles']} bottles. {end}"
    if top[2] >= 0.05:  # else it reads "with 0.0 L"
        day = date.fromisoformat(top[0])
        text += f" Your thirstiest day was {day.day} {day:%B}, with {top[2]:,.1f} L."
    return text


def face_svg(tier, mode):
    try:
        with open(os.path.join(core.PKG_DIR, "media", f"face-{mode}-{tier}.svg"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def cmd_receipt(args):
    period = args[0] if args else "today"
    days = {"today": 1, "week": 7, "month": 30}.get(period, 1)
    factors = core.load_factors()
    db = ledger.connect()
    with db:
        refresh(db, days=max(7, days))
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    s, bill = usage_since(db, since, factors)
    signoff = sign_off(db)
    db.close()
    label = "today" if days == 1 else f"last {days} days"
    print(report.receipt(f"{label} · {date.today().isoformat()}", s, factors, bill=bill, signoff=signoff))
    if in_cloud() and not s["tokens"]:
        print("\nCloud chats keep no logs here. In a Claude Code project, ask Claude for the project's footprint.")


def in_cloud():
    """Cloud containers hold no logs: Claude itself runs elsewhere, so there is nothing here to count."""
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def small_or_large(band, small, large):
    """A band in the large unit, or in the small one (a thousandth) while it is below 1, so that nothing rounds to 0."""
    if band["central"] >= 1:
        return core.fmt_band(band, large)
    band = {k: x * 1000 for k, x in band.items()}
    return core.fmt_band(band, small, 0 if band["central"] >= 10 else 2)


def cmd_project(_args):
    """A Claude Code project's total, from the counters Claude read for each chat (claude-skills/project).
    One line per chat on stdin: model, input, output, cache write, cache read. Nothing is stored."""
    if sys.stdin.isatty():
        sys.exit("In a chat of a Claude Code project, ask Claude for the project's footprint.")
    rows, chats = {}, 0
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        try:
            model, *counts = line.split()
            counts = [int(c) for c in counts]
            if len(counts) != len(core.TOKEN_TYPES) or min(counts) < 0:
                raise ValueError
        except ValueError:
            sys.exit(f"Not 'model input output cache_write cache_read': {line.strip()}")
        chats += 1
        total = rows.setdefault(model, dict.fromkeys(core.TOKEN_TYPES, 0))
        for kind, n in zip(core.TOKEN_TYPES, counts):
            total[kind] += n
    if not chats:
        sys.exit("No chats to count.")
    s = report.summarize(rows, core.load_factors())
    imp, v = s["impact"], s["values"]
    known = s["tokens"] > s["unknown_tokens"]
    if known:
        co2_kg = {k: x / 1000 for k, x in imp["co2_g"].items()}
        print(f"This project so far: 💧 {small_or_large(imp['water_l'], 'mL', 'L')} of water · "
              f"🌳 {small_or_large(co2_kg, 'g', 'kg')} CO2")
    unknown = f", {s['unknown_tokens']:,} of them from models we cannot estimate" if s["unknown_tokens"] else ""
    print(f"{chats} chat{'s' if chats != 1 else ''}, {v['tokens_m']} million tokens{unknown}. Estimates, not measurements.")
    if known:
        # Below 10 L the comparisons round to 0 or 1, so only the lines without a number.
        line = messages.pick("gentle/project", {}, v, None if imp["water_l"]["central"] >= 10 else 1)
        print(f"{FACES['gentle'][0]} {line}")


def cmd_chat(_args):
    """One ordinary chat, from its counters or from its steps and length (claude-skills/chat). On stdin, one line per model
    'measured model input output cache_write cache_read steps', or a single 'estimated model kind steps chars'. Nothing is stored."""
    if sys.stdin.isatty():
        sys.exit("In a Claude chat, ask Claude for the chat's footprint.")
    lines = [x.split() for x in sys.stdin.read().splitlines() if x.strip()]
    if not lines:
        sys.exit("No chat to count.")
    measured = lines[0][0] == "measured"
    rows, steps, model_steps = {b: {} for b in core.BANDS}, 0, {}  # band -> model -> tokens; a measured chat has the same in all three
    for line in lines:
        try:
            if measured:
                how, model, *counts = line
                counts = [int(c) for c in counts]
                if how != "measured" or len(counts) != len(core.TOKEN_TYPES) + 1 or min(counts) < 0 or counts[-1] < 1:
                    raise ValueError
                bands = dict.fromkeys(core.BANDS, dict(zip(core.TOKEN_TYPES, counts)))
                n = counts[-1]
            else:
                how, model, kind, n, chars = line
                n, chars = int(n), int(chars)
                if how != "estimated" or len(lines) > 1 or kind not in chat.START or n < 1 or chars < 0:
                    raise ValueError
                bands = chat.estimate(kind, n, chars)
        except ValueError:
            sys.exit("Not 'measured model input output cache_write cache_read steps' or one "
                     f"'estimated model {'|'.join(chat.START)} steps chars': {' '.join(line)}")
        if not chat.possible(bands["central"], n):
            sys.exit(f"No chat of {n} step{'s' if n != 1 else ''} can have these counts. Check the numbers and their order: {' '.join(line)}")
        steps += n
        model_steps[model] = model_steps.get(model, 0) + n
        for b in core.BANDS:
            total = rows[b].setdefault(model, dict.fromkeys(core.TOKEN_TYPES, 0))
            for kind_, count in bands[b].items():
                total[kind_] += count
    factors, price_list, today = core.load_factors(), prices.load_prices(), date.today().isoformat()
    s = {b: report.summarize(rows[b], factors) for b in core.BANDS}
    unknown = s["central"]["unknown_tokens"]
    if s["central"]["tokens"] > unknown:
        # The low tokens go with the low factors and the high with the high.
        imp = {k: {b: s[b]["impact"][k][b] for b in core.BANDS} for k in ("wh", "water_l", "co2_g")}
        co2_kg = {b: x / 1000 for b, x in imp["co2_g"].items()}
        print(f"This chat so far: 💧 {small_or_large(imp['water_l'], 'mL', 'L')} of water · "
              f"🌳 {small_or_large(co2_kg, 'g', 'kg')} CO2")
        same = core.comparisons(imp, factors)
        if same:
            print("About the same as " + " · ".join(same))
    n = {b: s[b]["tokens"] for b in core.BANDS}
    count = f"Measured: {n['central']:,}" if measured else f"Estimated: about {n['central']:,} (range {n['low']:,}–{n['high']:,})"
    print(f"{count} tokens in {steps} step{'s' if steps != 1 else ''}"
          + (f", {unknown:,} of them from models we cannot estimate" if 0 < unknown < n["central"] else "")
          + (". Water and CO2 cannot be estimated for this model." if unknown == n["central"]
             else ". Water and CO2 are estimates, not measurements."))
    if not measured and steps >= chat.LONG:
        print("In a chat this long the estimate is weak: the real numbers can be much higher, even above the range.")
    known = {m: prices.price_of(m, today, price_list) for m in rows["central"]}
    if all(known.values()):
        # How long the cache is kept is not known here, so the price runs from all 5 minutes to all 1 hour.
        # Long prompts can cost more; the average prompt decides, as the single ones are not known either.
        low, high = (prices.fmt(sum(prices.dollars({**t, "cache_write_1h": t["cache_write"] * hour}, known[m],
                                                   (sum(t.values()) - t["output"]) // model_steps[m]) for m, t in rows[b].items()))
                     for b, hour in (("low", 0), ("high", 1)))
        print(f"At API prices: {low if low == high else f'{low} to {high}'}. With a subscription you do not pay this.")
    else:
        print(f"No API price known for {', '.join(m for m, p in known.items() if not p)}.")
    per_step = (n["central"] - s["central"]["by_type"]["output"]) // steps
    if per_step >= 100_000:
        print(f"Each step re-reads about {round(per_step, -3):,} tokens. A new chat for the next topic, and turning off "
              "connectors and skills you do not use, make every step lighter.")


def open_page(url):
    """On Linux the browser inherits our output, and whoever reads it would wait until the browser closes."""
    null, saved = os.open(os.devnull, os.O_WRONLY), [(fd, os.dup(fd)) for fd in (1, 2)]
    try:
        for fd, _ in saved:
            os.dup2(null, fd)
        webbrowser.open(url)
    finally:
        for fd, old in saved:
            os.dup2(old, fd)
            os.close(old)
        os.close(null)


def cmd_report(args):
    factors = core.load_factors()
    db = ledger.connect()
    with db:
        refresh(db, days=30)
    days = ledger.daily(db, 30)
    pts = []
    for i in range(29, -1, -1):
        d = (date.today() - timedelta(days=i)).isoformat()
        w = report.summarize(days.get(d, {}), factors)["impact"]["water_l"]
        pts.append((d, w["low"], w["central"], w["high"]))
    s30, bill = usage_since(db, (date.today() - timedelta(days=29)).isoformat(), factors)
    cost, cfg, signoff = dict(bill["models"]), config(db), sign_off(db)
    tier = day_tier(today_summary(db, factors)["impact"]["wh"]["central"])
    db.close()

    def energy_cell(e):
        return "not estimated" if e is None else "{:,.2f} kWh".format(e["central"] / 1000)
    rows = "".join(f"<tr><td>{report.html.escape(m)}</td><td>{n:,}</td><td>{energy_cell(e)}</td>"
                   f"<td>{report.html.escape(prices.fmt(cost[m]))}</td></tr>"
                   for m, n, e in sorted(s30["per_model"], key=lambda r: -r[2]["central"] if r[2] else 1) if m in cost)
    body = (report.says(verdict(s30, pts, cfg["mode"]), face_svg(tier, cfg["mode"])) + report.cards(s30, bill)
            + "<h2>Water per day, last 30 days</h2>" + report.bar_chart(pts, "L")
            + "<h2>By model</h2><div class='scroll'><table><tr><th>Model</th><th>Tokens</th><th>Energy (central)</th><th>API price</th></tr>" + rows + "</table></div>"
            + "<h2>Receipt</h2><pre class='receipt'>" + report.html.escape(
                report.receipt(f"last 30 days · {date.today().isoformat()}", s30, factors, bill=bill, signoff=signoff)) + "</pre>")
    path = os.path.join(ledger.home(), "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(report.page("The auditor's report", "Last 30 days of your coding agents, computed on this machine", body, factors))
    print(path)
    if "--open" in args:
        open_page("file://" + path)


def _set_config(**kw):
    db = ledger.connect()
    with db:
        # Only what the user chose: "fancy" missing means they have not said anything about scenes yet.
        ledger.kv_set(db, "config", {**ledger.kv_get(db, "config", {}), **kw})
        cfg = config(db)
        ledger.kv_set(db, "quip", {})  # pick a quip matching the new mode
        try:  # now, not at the next reply: a joke that was just muted must go
            if os.path.exists(os.path.join(ledger.home(), f"statusline-{date.today().isoformat()}.txt")):
                factors = core.load_factors()
                write_status(status_text(db, factors, cfg, today_summary(db, factors)))
        except Exception:
            log_error()
    db.close()
    return cfg


def cmd_mode(args):
    mode = (args or ["gentle"])[0]
    if mode not in ("gentle", "evil"):
        sys.exit("mode must be 'gentle' or 'evil'")
    _set_config(mode=mode)
    print("Evil mode on. You asked for this." if mode == "evil" else "Gentle mode. The planet thanks you for your manners.")


def cmd_mute(args):
    days = 7 if "--week" in args else 3650 if "--forever" in args else 1
    until = (date.today() + timedelta(days=days - 1)).isoformat()
    _set_config(muted_until=until)
    print("Muted for good. The auditor packs a small box and leaves. `unmute` brings them back." if days > 365
          else f"Muted until end of {until}: no jokes, no scenes. The numbers stay, and the trees will wait.")


def cmd_fancy(args):
    from . import popup
    choice = (args or ["on"])[0]
    if choice not in ("on", "off", "stage", "glass", "float", "scene", "editor"):
        sys.exit("scenes must be on, off, stage, glass, float, scene or editor")
    style = {"on": popup.best_style(), "stage": "stage", "glass": "glass", "scene": "scene", "float": "float", "editor": "editor"}.get(choice)
    _set_config(fancy=style or False)
    print({"stage": "Scenes on: they play along the bottom of your IDE window. Still zero tokens."
                    + (" New on macOS: if nothing appears, go back with scenes float and tell us."
                       if sys.platform == "darwin" else "" if popup.best_style() == "stage"
                       else " (Windows and macOS only; here it plays in a frame.)"),
           "glass": "Glass on: like stage, and the water bends the text under it (Windows). It copies that part of the "
                    "screen in memory while it plays, never to disk. Still zero tokens.",
           "scene": "Scenes on: each milestone arrives with one, in a small frame. Still zero tokens.",
           "float": "Scenes on: they float over your screen, no frame. Still zero tokens.",
           "editor": "Scenes on: they play inside the Claude app's Code tab, or in VS Code with the Footprint "
                     "AI extension. Still zero tokens."}.get(
        style, "Scenes off. Text only, like a civilised auditor. (The companion by the clock and the VS Code panel "
                 "still play theirs: close the one, or untick footprint.scenes in the other. mute silences the auditor everywhere.)")
          + (" Can't wait for one? Add preview instead of on." if style in POPUPS else ""))


def cmd_pace(args):
    pace = (args or ["normal"])[0]
    if pace not in PACES:
        sys.exit("pace must be often, normal or rare")
    cfg = _set_config(pace=pace)
    with contextlib.closing(ledger.connect()) as db, db:
        # Today's milestones, recounted at the new pace: the next one is the next to be reached.
        n = milestone_count(today_summary(db, core.load_factors())["impact"]["wh"]["central"], cfg)
        for key in ("milestone", "watch_milestone"):
            if ledger.kv_get(db, key):  # none yet: a new user, and it must stay that way
                ledger.kv_set(db, key, {"day": date.today().isoformat(), "n": n})
    print({"often": "More often", "normal": "The normal pace", "rare": "Less often"}[pace]
          + f": the auditor speaks up at {milestones_text(cfg)} and so on, counted from zero each day."
          + ("" if cfg["fancy"] else " Pop-up scenes are off; scenes on adds them to the messages."))


def cmd_screen(args):
    from . import popup
    names = popup.screen_names(popup.from_gdi("screens") or [])
    if not names:
        sys.exit("Choosing a screen works on Windows for now. Here scenes play on the app you work in.")
    choice = args[0] if args else None
    if choice == "app":
        _set_config(screen="app")
        print("Scenes play on the app you work in, such as Claude. When none is in view, on the screen you are using.")
    elif choice and choice.isdigit() and 1 <= int(choice) <= len(names):
        _set_config(screen=int(choice))
        print(f"{names[int(choice) - 1]}: scenes play in its corner. scenes screen app goes back to the app you work in.")
    else:
        now = read_config()["screen"]
        print((f"There is no screen '{choice}'.\n" if choice else "")
              + f"Scenes play on {'the app you work in' if now == 'app' else f'screen {now}'}.\nAdd one of these after the command:\n"
              + "  screen app        the app you work in, such as Claude\n"
              + "\n".join(f"  screen {i + 1}          {n}" for i, n in enumerate(names)))


def switched_on(name, args):
    choice = (args or ["on"])[0]
    if choice not in ("on", "off"):
        sys.exit(f"{name} must be on or off")
    return choice == "on"


def cmd_tips(args):
    on = switched_on("tips", args)
    _set_config(tips=on)
    print("Tips on: the auditor says when a chat has grown long enough to /clear." if on
          else "Tips off. The auditor will watch in silence.")


def cmd_roast(args):
    from . import roast
    on = switched_on("roast", args)
    if on and not roast.available():
        sys.exit("Live roasts need the claude command on your PATH.")
    _set_config(roast=on)
    print("Live roasts on: the smallest Claude model writes each milestone line, about 1,300 tokens "
          "(well under 1 mL of water) per roast, counted in your footprint like the rest." if on
          else "Live roasts off. Back to the hand-written lines, which cost nothing.")


def cmd_roast_prepare(args):
    from . import roast
    roast.prepare(args[0] if args else "gentle", int(args[1]) if len(args) > 1 else 1)


def cmd_popup(args):
    from . import popup
    popup.main(args)


def cmd_watch(args):
    from . import watch
    watch.main(args)


def cmd_unmute(_args):
    _set_config(muted_until=None)
    print("Unmuted. Accountability resumes.")


STATUS_CMD = 'cat "$HOME/.footprint/statusline-$(date +%F).txt" 2>/dev/null'


def cmd_setup_statusline(_args):
    cfg_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    path = os.path.join(cfg_dir, "settings.json")
    try:
        with open(path, encoding="utf-8") as f:
            settings = json.load(f)
    except FileNotFoundError:
        settings = {}
    except ValueError:
        sys.exit(f"{path} is not valid JSON; not touching it.")
    if settings.get("statusLine"):
        print("You already have a status line, so I left it alone. To add Footprint AI, append this to its command:")
        print(f"  ; {STATUS_CMD}")
        return
    settings["statusLine"] = {"type": "command", "command": STATUS_CMD}
    os.makedirs(cfg_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    print(f"Status line added to {path}. It appears after Claude's next reply.")


def cmd_team(args):
    from . import team
    team.main(args)


def menu(args, state, options, text):
    """A category's options, for a command typed without one (which must change nothing) or with a wrong one."""
    if args and args[0] in options:
        return main(options[args[0]] + args[1:])
    print((f"There is no option '{args[0]}'.\n" if args else "") + state + "\nAdd one of these after the command:\n" + text)


def read_config():
    db = ledger.connect()
    cfg = config(db)
    db.close()
    return cfg


def on_off(value):
    return "on" if value else "off"


def muted_note(cfg):
    if not muted(cfg):
        return ""
    if cfg["muted_until"] > (date.today() + timedelta(days=365)).isoformat():
        return " and muted for good"
    return f" and muted until end of {cfg['muted_until']}"


def cmd_auditor(args):
    args = [a.lower() for a in args]
    if args in (["tips"], ["roast"]):
        args = []  # no guess: roasts cost tokens
    cfg = read_config()
    state = (f"The auditor is {cfg['mode']}" + (muted_note(cfg))
             + f". Tips: {on_off(cfg['tips'])}. Live roasts: {on_off(cfg['roast'])}.")
    menu(args, state, {k: [k] for k in ("gentle", "evil", "mute", "unmute", "tips", "roast")},
         """  gentle, evil      the tone
  mute, unmute      no jokes or scenes today, numbers stay; or mute --week, --forever
  tips on, off      a hint when a long chat is worth a /clear
  roast on, off     Claude writes each line, about 1,300 tokens each""")


def cmd_scenes(args):
    from . import popup
    args = [a.lower() for a in args]
    styles = ("stage", "glass", "float", "scene")
    if args[:1] == ["preview"]:  # plain words here, dashes in the older popup command
        args = args[:1] + ["--" + a if a in styles else a for a in args[1:]]
        wrong = [a for a in args[1:] if a not in popup.DRAW and a[2:] not in styles]
        if wrong:
            sys.exit(f"There is no scene or style '{wrong[0]}' to preview. Scenes: {', '.join(popup.DRAW)}. Styles: {', '.join(styles)}.")
    options = {k: ["fancy", k] for k in ("on", "off", "editor") + styles}
    options.update({k: ["pace", k] for k in PACES}, preview=["popup"], screen=["screen"])
    cfg = read_config()
    state = popup.best_style() if cfg["fancy"] == "auto" else cfg["fancy"] or "off"
    menu(args, f"Milestone scenes: {state}. Pace: {cfg['pace']} ({milestones_text(cfg)}...).", options,
         """  on, off           on: in the best style here
  screen app        play on the app you work in; or on screen 1, 2 (Windows)
  often, rare       more or fewer milestones, so scenes and messages; or normal
  stage             along the bottom of the window (Windows; new on macOS)
  glass             stage, and the water bends the text under it (Windows)
  float             in the corner, no background
  scene             in a small frame
  editor            inside the Claude app or VS Code, no pop-up
  preview bear      play one now: tree, lake, glacier, squirrel, bear, duck, papers""")


def cmd_display(args):
    args = [a.lower() for a in args]
    menu(args, "Where today's numbers show, besides the Claude app.",
         {"watch": ["watch"], "statusline": ["setup-statusline"]},
         """  watch             the companion by the clock, with no chat open (Windows)
  watch stop        close it
  statusline        today's numbers in the status line (Claude Code only)""")


COMMANDS = {
    "auditor": cmd_auditor, "scenes": cmd_scenes, "display": cmd_display,
    "hook": cmd_hook, "answer": cmd_answer, "prompt": cmd_prompt, "receipt": cmd_receipt, "report": cmd_report, "mode": cmd_mode,
    "mute": cmd_mute, "unmute": cmd_unmute, "setup-statusline": cmd_setup_statusline, "team": cmd_team,
    "fancy": cmd_fancy, "pace": cmd_pace, "screen": cmd_screen, "popup": cmd_popup, "tips": cmd_tips, "roast": cmd_roast, "roast-prepare": cmd_roast_prepare,
    "watch": cmd_watch, "project": cmd_project, "chat": cmd_chat,
}
ALIASES = {"evil": ["mode", "evil"], "gentle": ["mode", "gentle"], "statusline": ["setup-statusline"],
           "today": ["receipt", "today"], "week": ["receipt", "week"], "month": ["receipt", "month"]}

HELP = """Footprint AI: the environmental receipt for your tokens
  today, week, month   the receipt
  report --open        30 days as a page in your browser
  auditor              tone, mute, tips and live roasts
  scenes               pixel art at milestones: how often, styles, preview
  display              the companion by the clock, and the status line
  team                 an anonymous page for a whole team
auditor, scenes, display and team explain themselves when typed alone."""


def main(argv=None):
    # Windows pipes default to the ANSI code page (cp1252), but Claude Code and most terminals read
    # UTF-8: without this, the receipt's "·" and "–" arrive as garbage.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["receipt"]
    argv = ALIASES.get(argv[0], [argv[0]]) + argv[1:]
    cmd = COMMANDS.get(argv[0])
    if cmd is None:
        print(HELP if argv[0] in ("help", "--help", "-h") else f"There is no '{argv[0]}' command.\n\n{HELP}")
        return
    if argv[0] in ("hook", "answer", "prompt"):
        try:
            if hasattr(sys.stdin, "reconfigure"):  # the same for what the tools send: always UTF-8
                sys.stdin.reconfigure(encoding="utf-8", errors="replace")
            cmd(argv[1:])
        except Exception:  # never break the user's session
            log_error()
        return
    cmd(argv[1:])
