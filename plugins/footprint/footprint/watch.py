"""The companion: today's numbers in the Windows notification area, with no IDE and no chat open.

This half does the counting and works anywhere; tray.py draws the icon. It reads the same local logs as
the hook, so it also counts tools that have no hook installed.
"""
import os
import subprocess
import sys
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
        self.n, self.tier, self.mode, self.muted = 0, 1, "gentle", False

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
                n = cli.milestone_count(s["impact"]["wh"]["central"] / max(1, cfg["step_wh"]))
                # What was passed before the companion started is old news; a new day starts from zero.
                before = n if self.day is None else self.n if self.day == today else 0
                self.mode, self.muted, self.tier = cfg["mode"], cli.muted(cfg), cli.day_tier(n)
                if n > before and not self.muted:
                    bags = ledger.kv_get(db, "bags", {})
                    line = messages.pick(f"{self.mode}/milestone", bags, s["values"],
                                         self.tier if self.mode == "evil" else None)
                    ledger.kv_set(db, "bags", bags)
        finally:
            db.close()
        if (today, text) != (self.day, self.text):
            cli.write_status(text)
        self.day, self.text, self.n = today, text, n
        return line

    def play(self, line):
        """A scene in the corner of the screen, whatever is in front."""
        popup.launch(line, self.tier, self.mode, popup.pick_scene(self.tier), "float", on_screen=True)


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
    elif running():
        print("The companion is already running: look for the auditor's face near the clock.")
    else:
        os.makedirs(ledger.home(), exist_ok=True)
        # Its folder is the data folder: the project it was started from can still be moved or deleted.
        subprocess.Popen([sys.executable, ROOT, "watch", "--run"], cwd=ledger.home(), close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 | 0x00000200)  # no console window, own process group
        print("Companion started: the auditor's face sits near the clock (maybe behind the ^ arrow). Click it for "
              "today's numbers; `watch stop` closes it. It does not start with Windows.")
