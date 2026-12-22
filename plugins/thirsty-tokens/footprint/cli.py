"""Thirsty Tokens command line. Every entry point the plugin uses goes through here.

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
import traceback
import webbrowser
from datetime import date, datetime, timedelta

from . import core, ledger, messages, prices, report

DEFAULT_CONFIG = {"mode": "gentle", "muted_until": None, "step_wh": 200, "fancy": False, "roast": False, "tips": True}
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


def muted(cfg):
    return bool(cfg["muted_until"]) and cfg["muted_until"] >= date.today().isoformat()


def today_summary(db, factors):
    t = date.today().isoformat()
    return report.summarize(ledger.totals(db, t, t), factors)


def day_tier(n):
    """How heavy the day is, from today's milestone count: 1 (1-2), 2 (3-4), 3 (5+)."""
    return 1 if n <= 2 else 2 if n <= 4 else 3


def milestone_count(steps):
    """Milestones passed after `steps` times step_wh: at 1, 2.5, 5, then every doubling. Even steps
    meant over a hundred messages on a heavy day; doubling keeps the heaviest near seven."""
    n, at = 0, [1, 2.5, 5]
    while steps >= (at[n] if n < 3 else 5 * 2 ** (n - 2)):
        n += 1
    return n


# The auditor's face on milestone messages: it sours as the day gets heavier, meaner in evil mode.
FACES = {"gentle": ("🧐", "🤨", "😤"), "evil": ("😠", "😡", "😈")}


def face(mode, n):
    return FACES.get(mode, FACES["gentle"])[day_tier(n) - 1]


def status_text(db, factors, cfg, s):
    if muted(cfg):
        return "🌍 thirsty tokens: muted"
    v = s["values"]
    days = ledger.daily(db, 7)
    week = []
    for i in range(6, -1, -1):
        d = (date.today() - timedelta(days=i)).isoformat()
        week.append(report.summarize(days.get(d, {}), factors)["impact"]["wh"]["central"])
    top = max(week) or 1
    spark = "".join(SPARK[min(7, int(x / top * 7.999))] if x else " " for x in week)
    st = ledger.kv_get(db, "quip", {})
    if st.get("day") != date.today().isoformat() or st.get("mode") != cfg["mode"]:
        bags = ledger.kv_get(db, "bags", {})
        st = {"day": date.today().isoformat(), "mode": cfg["mode"],
              "text": messages.pick(f"{cfg['mode']}/quip", bags) or ""}
        ledger.kv_set(db, "bags", bags)
        ledger.kv_set(db, "quip", st)
    quip = f" · {st['text']}" if st["text"] else ""
    # Grams below 1 kg, so a light day doesn't read "0.0 kg".
    co2_g = s["impact"]["co2_g"]["central"]
    co2 = f"{co2_g / 1000:,.1f} kg" if co2_g >= 1000 else f"{co2_g:,.0f} g"
    return f"Today: 💧 {v['water_l']} L of water · 🌳 {co2} CO2 {spark}{quip}"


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
    if transcript_path:  # in case the tool's folder sits where roots() cannot see it
        ledger.ingest_file(db, transcript_path)


# Shown once, on the hook's first run: the extras are all off, and live roasts must be found to be chosen.
INTRO = ("Thirsty Tokens is on: it counts your tokens on this machine and costs zero model tokens. Extras, all off: "
         "{cmd}auditor roast on (Claude writes fresh roasts, about 1,300 tokens each), "
         "{cmd}scenes on (pixel-art scenes, free), {cmd}auditor evil (a meaner auditor).")
# What the user types before a command's name in each tool. Each tool's hook names itself; Claude Code's does not.
TYPED = {"claude": "/thirsty-tokens:", "codex": "thirsty ", "gemini": "/thirsty:"}


def cmd_hook(args):
    from . import advice, roast, watch
    if os.environ.get(roast.INNER):
        return  # the live roast's own claude call: no ingest, no message, no recursion
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    factors = core.load_factors()
    db = ledger.connect()
    with db:
        refresh(db, data.get("transcript_path"))
        cfg = config(db)
        s = today_summary(db, factors)
        write_status(status_text(db, factors, cfg, s))
        if muted(cfg):
            return
        intro = None if ledger.kv_get(db, "intro_shown") else INTRO.format(
            cmd=TYPED.get((args or ["claude"])[0], TYPED["claude"]))
        if intro:
            ledger.kv_set(db, "intro_shown", date.today().isoformat())
        n = milestone_count(s["impact"]["wh"]["central"] / max(1, cfg["step_wh"]))
        ms = ledger.kv_get(db, "milestone", {})
        last = ms.get("n", 0) if ms.get("day") == date.today().isoformat() else 0
        msg = tip = None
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
            tier = day_tier(n) if cfg["mode"] == "evil" else None
            if not tip and cfg["fancy"] in POPUPS and not watch.running():
                # Its scene plays below; a companion started later today need not play it again.
                ledger.kv_set(db, "watch_milestone", {"day": date.today().isoformat(), "n": n})
            msg = (cfg["roast"] and roast.take(db, cfg["mode"])) or messages.pick(
                f"{cfg['mode']}/milestone", bags, s["values"], tier)
        if msg or tip:
            ledger.kv_set(db, "bags", bags)
    db.close()
    lines = ([f"{face(cfg['mode'], n)} {msg}"] if msg else []) + ([f"{face(cfg['mode'], n)} {tip}"] if tip else []) + ([intro] if intro else [])
    if not lines:
        return
    print(json.dumps({"systemMessage": "\n".join(lines)}))
    sys.stdout.flush()  # the text first; the pop-up is extra and must never delay or replace it
    if msg or tip:
        from . import popup
        # Both at once is rare, and only one can be played: the advice is the one worth acting on.
        text, scene = (tip, popup.ADVICE) if tip else (msg, popup.pick_scene(day_tier(n)))
        # "editor" and off start none, and the VS Code extension, if installed, plays the scene instead.
        # The companion sees milestones by itself, but not advice.
        started = (not tip and watch.running()) or cfg["fancy"] in POPUPS and popup.launch(
            text, day_tier(n), cfg["mode"], scene, style=cfg["fancy"])
        write_milestone(text, day_tier(n), cfg["mode"], scene, bool(started), cfg["fancy"])
    if msg and cfg["roast"]:
        roast.launch(cfg["mode"], day_tier(n))  # written now, shown at the next milestone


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
SLASH = {"thirsty": [], "report": ["report", "--open"], "auditor": ["auditor"], "scenes": ["scenes"],
         "display": ["display"], "team": ["team"]}


def cmd_answer(_args):
    """Answer one of the plugin's typed commands from the UserPromptExpansion hook. Blocking the expansion
    shows our output to the user and never calls the model, which would otherwise re-read the whole
    conversation just to repeat it. On any error we print nothing and the command expands as usual."""
    data = json.loads(sys.stdin.read())
    plugin, _, name = (data.get("command_name") or "").partition(":")
    if plugin != "thirsty-tokens" or name not in SLASH:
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


# A prompt that is a Thirsty Tokens command and nothing else: "thirsty report the bug" is for the model.
TYPED_COMMAND = re.compile(
    r"thirsty(\s+(today|week|month|help|report(\s+--open)?|(mode\s+)?(gentle|evil)|mute(\s+--(week|forever))?|unmute"
    r"|fancy(\s+(on|off|editor|stage|glass|float|scene))?"
    r"|popup(\s+(tree|lake|glacier|squirrel|bear|papers))?(\s+--(stage|glass|float|scene))?"
    r"|(tips|roast)(\s+(on|off))?|statusline|watch(\s+stop)?"
    r"|auditor(\s+(gentle|evil|mute(\s+--(week|forever))?|unmute|(tips|roast)(\s+(on|off))?))?"
    r"|scenes(\s+(on|off|editor|stage|glass|float|scene"
    r"|preview(\s+(tree|lake|glacier|squirrel|bear|papers))?(\s+(--)?(stage|glass|float|scene))?))?"
    r"|display(\s+(watch(\s+stop)?|statusline))?|team|team\s+(--api|\S+\.csv|\"[^\"]+\.csv\")(\s+--.*)?))?", re.I)


def cmd_prompt(args):
    """Answer a Thirsty Tokens command typed in Codex ("thirsty week") or Gemini CLI ("/thirsty week")
    from the hook that sees each prompt first. Blocking the prompt shows our output to the user and never
    calls the model. For any other prompt, and on any error, we print nothing and the prompt goes through."""
    data = json.loads(sys.stdin.read())
    text = (data.get("prompt") or "").strip()
    tool = (args or ["codex"])[0]
    # In Gemini CLI a leading slash is our own /thirsty command, so whatever follows is meant for us.
    if not ((tool == "gemini" and re.match(r"/thirsty(\s|$)", text)) or TYPED_COMMAND.fullmatch(text)):
        return
    try:
        argv = split_args(text)[1:]
    except ValueError:  # a quote left open
        argv = text.split()[1:]
    argv = [a.lower() for a in argv[:1]] + (argv[1:] if argv[:1] and argv[0].lower() == "team" else [a.lower() for a in argv[1:]])
    if argv[:1] in (["statusline"], ["setup-statusline"]) or argv[:2] == ["display", "statusline"]:
        name = {"codex": "Codex", "gemini": "Gemini CLI"}.get(tool, "This tool")
        reason = f"{name} has no status line a plugin can write to. Type {'/thirsty' if tool == 'gemini' else 'thirsty'} for today's receipt."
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


def cmd_receipt(args):
    period = args[0] if args else "today"
    days = {"today": 1, "week": 7, "month": 30}.get(period, 1)
    factors = core.load_factors()
    db = ledger.connect()
    with db:
        refresh(db, days=max(7, days))
    since = (date.today() - timedelta(days=days - 1)).isoformat()
    s, bill = usage_since(db, since, factors)
    db.close()
    label = "today" if days == 1 else f"last {days} days"
    print(report.receipt(f"{label} · {date.today().isoformat()}", s, factors, bill=bill))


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
    cost = dict(bill["models"])
    db.close()
    def energy_cell(e):
        return "not estimated" if e is None else "{:,.2f} kWh".format(e["central"] / 1000)
    rows = "".join(f"<tr><td>{report.html.escape(m)}</td><td>{n:,}</td><td>{energy_cell(e)}</td>"
                   f"<td>{report.html.escape(prices.fmt(cost[m]))}</td></tr>"
                   for m, n, e in s30["per_model"] if m in cost)
    body = (report.cards(s30, bill)
            + "<h2>Water per day, last 30 days</h2>" + report.bar_chart(pts, "L")
            + "<h2>By model</h2><table><tr><th>Model</th><th>Tokens</th><th>Energy (central)</th><th>API price</th></tr>" + rows + "</table>"
            + "<h2>Receipt</h2><pre class='receipt'>" + report.html.escape(
                report.receipt(f"last 30 days · {date.today().isoformat()}", s30, factors, bill=bill)) + "</pre>")
    path = os.path.join(ledger.home(), "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(report.page("Your AI footprint", "Last 30 days of your coding agents, computed on this machine", body, factors))
    print(path)
    if "--open" in args:
        open_page("file://" + path)


def _set_config(**kw):
    db = ledger.connect()
    with db:
        cfg = config(db)
        cfg.update(kw)
        ledger.kv_set(db, "config", {k: cfg[k] for k in DEFAULT_CONFIG})
        ledger.kv_set(db, "quip", {})  # pick a quip matching the new mode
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
    print(f"Muted until end of {until}. The trees will wait.")


def cmd_fancy(args):
    from . import popup
    choice = (args or ["on"])[0]
    if choice not in ("on", "off", "stage", "glass", "float", "scene", "editor"):
        sys.exit("fancy must be on, off, stage, glass, float, scene or editor")
    style = {"on": popup.best_style(), "stage": "stage", "glass": "glass", "scene": "scene", "float": "float", "editor": "editor"}.get(choice)
    _set_config(fancy=style or False)
    print({"stage": "Fancy mode on: scenes now play along the bottom of your IDE window. Still zero tokens."
                    + (" New on macOS: if nothing appears, go back with scenes float and tell us."
                       if sys.platform == "darwin" else "" if popup.best_style() == "stage"
                       else " (Windows and macOS only; here it plays in a frame.)"),
           "glass": "Glass on: like stage, and the water bends the text under it (Windows). It copies that part of the "
                    "screen in memory while it plays, never to disk. Still zero tokens.",
           "scene": "Fancy mode on: milestones now arrive with a framed scene. Still zero tokens.",
           "float": "Fancy mode on: scenes now float over your screen, no frame. Still zero tokens.",
           "editor": "Fancy mode on: scenes play inside the Claude app's Code tab, or in VS Code with the Thirsty "
                     "Tokens extension. Still zero tokens."}.get(
        style, "Fancy mode off. Text only, like a civilised auditor."))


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
        print("You already have a status line, so I left it alone. To add Thirsty Tokens, append this to its command:")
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


def cmd_auditor(args):
    args = [a.lower() for a in args]
    if args in (["tips"], ["roast"]):
        args = []  # no guess: roasts cost tokens
    cfg = read_config()
    state = (f"The auditor is {cfg['mode']}" + (f" and muted until end of {cfg['muted_until']}" if muted(cfg) else "")
             + f". Tips: {on_off(cfg['tips'])}. Live roasts: {on_off(cfg['roast'])}.")
    menu(args, state, {k: [k] for k in ("gentle", "evil", "mute", "unmute", "tips", "roast")},
         """  gentle, evil      the tone
  mute, unmute      silence the messages for today; mute --week or --forever for longer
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
    options["preview"] = ["popup"]
    menu(args, f"Milestone scenes: {read_config()['fancy'] or 'off'}.", options,
         """  on, off           on picks the best style for this computer
  stage             along the bottom of the window (Windows; new on macOS)
  glass             stage, and the water bends the text under it (Windows)
  float             in the corner, no background
  scene             in a small frame
  editor            inside the Claude app or VS Code, no pop-up
  preview bear      play one now: tree, lake, glacier, squirrel, bear or papers""")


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
    "fancy": cmd_fancy, "popup": cmd_popup, "tips": cmd_tips, "roast": cmd_roast, "roast-prepare": cmd_roast_prepare,
    "watch": cmd_watch,
}
ALIASES = {"evil": ["mode", "evil"], "gentle": ["mode", "gentle"], "statusline": ["setup-statusline"],
           "today": ["receipt", "today"], "week": ["receipt", "week"], "month": ["receipt", "month"]}

HELP = """Thirsty Tokens: the environmental receipt for your tokens
  receipt [today|week|month]   print a receipt (also: today, week, month)
  report [--open]              30 days as a page, ~/.footprint/report.html
  auditor                      tone, mute, tips and live roasts
  scenes                       pixel-art scenes at milestones: styles and preview
  display                      the companion by the clock, and the status line
  team <spend.csv> [--roast] [--period LABEL] [--out DIR] [--k 5]
                               team page from the claude.ai spend export
  team --api [--days 30] [--roast] [--out DIR]
                               team page live from the Enterprise Analytics API
                               (key in FOOTPRINT_ANALYTICS_KEY)
auditor, scenes and display show their options when typed alone. The older short forms still
work: gentle, evil, mute, unmute, tips, roast, fancy, popup, watch, statusline."""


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
        print(HELP)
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
