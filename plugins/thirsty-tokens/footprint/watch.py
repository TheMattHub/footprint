"""The companion: today's numbers in the Windows notification area, with no IDE and no chat open.

This half does the counting and works anywhere; tray.py draws the icon. It reads the same local logs as
the hook, so it also counts tools that have no hook installed.
"""
import os
import subprocess
import sys
import time
from datetime import date

from . import cli, core, ledger, messages, popup

EVERY_S = 15  # one look costs tens of milliseconds
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def name():
    """One companion per data folder: this names its lock and its window."""
    return "footprint-watch-" + ledger.path_key(ledger.home())[:16]


def running():
    """Is a companion showing the scenes? The hook asks, so that a milestone is not played twice."""
    if not sys.platform.startswith("win"):
        return False
    try:
        from . import tray
        return tray.locked(name())
    except Exception:
        return False


class Watch:
    """What the companion knows between two looks."""

    def __init__(self):
        self.day = self.text = None
        self.tier, self.mode, self.muted = 1, "gentle", False

    def look(self):
        """Count new usage and refresh the status line. Returns the line for a new milestone, or None.
        The hook keeps its own milestone count, so its message in the chat still comes."""
        factors, today, line = core.load_factors(), date.today().isoformat(), None
        db = ledger.connect()
        try:
            with db:
                cli.refresh(db)
                cfg = cli.config(db)
                s = cli.today_summary(db, factors)
                text = cli.status_text(db, factors, cfg, s)
                wh = s["impact"]["wh"]["central"]
                n = cli.milestone_count(wh, cfg)
                # Kept in the ledger: a companion started again must not skip what was passed meanwhile, as the
                # hook leaves those scenes to it. Started for the first time today, it plays one to say hello.
                seen = ledger.kv_get(db, "watch_milestone", {})
                before = seen.get("n", 0) if seen.get("day") == today else 0
                if (seen.get("day"), before) != (today, n):
                    ledger.kv_set(db, "watch_milestone", {"day": today, "n": n})
                self.mode, self.muted, self.tier = cfg["mode"], cli.muted(cfg), cli.day_tier(wh)
                if n > before and not self.muted:
                    bags = ledger.kv_get(db, "bags", {})
                    line = messages.pick(f"{self.mode}/milestone", bags, s["values"],
                                         self.tier if self.mode == "evil" else None)
                    ledger.kv_set(db, "bags", bags)
        finally:
            db.close()
        if (today, text) != (self.day, self.text):
            cli.write_status(text)
        self.day, self.text = today, text
        return line

    def play(self, line):
        """A scene in the corner of the screen the user chose, else of the app where an agent last replied or
        the Claude app, else of the screen in use."""
        db = ledger.connect()
        cfg, last = cli.config(db), ledger.kv_get(db, "agent_window")
        db.close()
        anchor = popup.chosen_screen(cfg)
        if not anchor:
            window = popup.from_gdi("app_window", last)
            anchor = f"window:{window}" if window else "screen"
        popup.launch(line, self.tier, self.mode, popup.pick_scene(self.tier), "float", anchor)


def main(args):
    if not sys.platform.startswith("win"):
        sys.exit("The companion needs Windows for now.")
    from . import tray
    if args[:1] == ["--run"]:  # the detached process itself
        try:
            tray.Tray(Watch(), name()).run()
        except Exception:
            cli.log_error()
    elif args[:1] == ["stop"]:
        print("Companion closed." if tray.stop(name()) else "The companion is not running.")
    else:
        # Started again, it is replaced: after a plugin update the old one still runs the old code.
        again = running()
        end = time.time() + 10
        while running() and time.time() < end:
            tray.stop(name())
            time.sleep(0.2)
        if running():
            sys.exit("The running companion does not answer. Quit it from its menu near the clock, then try again.")
        os.makedirs(ledger.home(), exist_ok=True)
        # Its folder is the data folder: the project it was started from can still be moved or deleted.
        flags = 0x08000000 | 0x00000200  # no console window, own process group
        # Out of the app's job as well, or closing the app could close the companion. Not every job lets go.
        for extra in (0x01000000, 0):
            try:
                subprocess.Popen([sys.executable, ROOT, "watch", "--run"], cwd=ledger.home(), close_fds=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=flags | extra)
                break
            except OSError:
                if not extra:
                    raise
        print(("The companion was already running, so it was restarted. The" if again else "Companion started. The")
              + " auditor's face sits near the clock, maybe behind the ^ arrow. Click it for today's numbers; `watch stop` "
              "closes it. It does not start with Windows.")
