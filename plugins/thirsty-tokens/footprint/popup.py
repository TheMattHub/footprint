"""Fancy mode: a small pixel-art pop-up that plays a scene when a milestone is crossed.

Zero model tokens: scenes are drawn by code. The hook starts this as a detached process
(`launch`), so the reply is never held up; the window slides in at the bottom right, plays for
a few seconds, fades out, and closes on a click. Without a display, or without tkinter,
nothing happens and the text message stays the only one.

Frames are pure functions (`frame(scene, t, tier, mode)` -> rows of colours), so tests and
previews need no display.
"""
import importlib.util
import json
import math
import os
import random
import subprocess
import sys
import time

from . import ledger
from .art import BATT_PAL, BEAR, BEAR_PAL, BURNT_PAL, DUCK, DUCK_CROSS, DUCK_PAL, FLAME_A, FLAME_B, FLAME_PAL, PAPER, PAPER_PAL, PINE, PINE_PAL, SQ, SQ_PAL, VBATT

W, H = 120, 60          # scene size in art pixels
SCALE = 3               # screen pixels per art pixel
GROUND = 46             # first ground row
SCENES = ("tree", "lake", "glacier", "squirrel", "bear", "duck")
# The day escalates: mischief first, the burning tree only on a heavy day.
BY_TIER = {1: ("squirrel", "lake", "duck"), 2: ("lake", "glacier", "bear", "duck"), 3: ("tree", "glacier", "bear")}
PLAY_S, HOLD_S, FADE_S, SLIDE_S = 5.0, 2.5, 0.5, 0.35
FPS = 15


# ---------------------------------------------------------------- drawing helpers
KEY = "#ff00fe"  # window colour made transparent in float style; nothing is ever drawn in it


class Canvas:
    def __init__(self, floating=False):
        self.px = [[None] * W for _ in range(H)]
        self.floating = floating

    def rect(self, x, y, w, h, c):
        for yy in range(max(0, int(y)), min(H, int(y + h))):
            for xx in range(max(0, int(x)), min(W, int(x + w))):
                self.px[yy][xx] = c

    def stamp(self, x, y, rows, pal, k=1):
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch in pal:
                    self.rect(x + i * k, y + j * k, k, k, pal[ch])


def mix(a, b, f):
    """Blend two #rrggbb colours, f=0 gives a, f=1 gives b."""
    f = max(0.0, min(1.0, f))
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(ca, cb))


def phase(t, a, b):
    """Progress 0..1 of t through the window [a, b]."""
    return max(0.0, min(1.0, (t - a) / (b - a)))


def sin(x):
    """math.sin rounded, so the last bit, which differs between C libraries, cannot move a pixel
    and the pre-rendered scenes in vscode/media match on every platform."""
    return round(math.sin(x), 9)


def ease(x):
    return 1 - (1 - x) ** 3


def backdrop(c, heat=0.0):
    """Sky and meadow; heat turns the sky smoggy orange. Floating: only a strip of turf to stand on."""
    if c.floating:
        c.rect(0, GROUND, W, 2, "#6cbf4a")
        c.rect(0, GROUND + 2, W, 1, "#4c9a34")
        return
    for y in range(GROUND):
        c.rect(0, y, W, 1, mix(mix("#8fcbff", "#d8efff", y / GROUND), "#f2a65a", heat * (1 - y / GROUND / 2)))
    for y in range(GROUND, H):
        c.rect(0, y, W, 1, "#6cbf4a" if y < GROUND + 3 else "#58a83c")
    rnd = random.Random(7)
    for _ in range(40):
        c.rect(rnd.randrange(W), rnd.randrange(GROUND + 2, H), 1, 1, "#4c9a34")


def sun(c, x, y, glow=0.0):
    if c.floating:
        return
    col = mix("#ffd84a", "#ff8a2a", glow)
    c.rect(x - 2, y - 4, 5, 9, col)
    c.rect(x - 4, y - 2, 9, 5, col)
    c.rect(x - 3, y - 3, 7, 7, col)


# ---------------------------------------------------------------- scenes
def scene_tree(c, t, n):
    """A pine sprouts, grows, catches fire and burns down to its roots."""
    burn, fall = phase(t, 0.42, 0.75), phase(t, 0.75, 1.0)
    backdrop(c, heat=burn * (1 - fall * 0.5))
    sun(c, 100, 10, burn)
    k, rows = 3, len(PINE)
    x0 = 60 - len(PINE[0]) * k // 2
    grown = max(1, math.ceil(ease(phase(t, 0.0, 0.3)) * rows))
    shown = grown if fall == 0 else max(2, round(rows * (1 - fall)))
    part = PINE[rows - shown:]
    burnt_rows = int(burn * rows)
    for j, row in enumerate(part):
        src = rows - shown + j
        c.stamp(x0, GROUND - (shown - j) * k, [row], BURNT_PAL if src < burnt_rows or fall else PINE_PAL, k)
    if 0 < burn and fall < 1:
        flame = FLAME_A if n % 2 else FLAME_B
        spots = [(54, 30), (64, 24), (58, 16), (49, 36), (70, 34), (60, 8)]
        for i, (fx, fy) in enumerate(spots[:1 + int(burn * len(spots))]):
            fy = max(fy, GROUND - shown * k - 4)
            c.stamp(fx, fy + (i + n) % 2, flame, FLAME_PAL, 2 if i % 2 else 1)
    if fall:
        for i in range(int(fall * 14)):
            c.rect(44 + (i * 7) % 32, GROUND - 1 - (i % 2), 2, 1, "#8a8a8a" if i % 3 else "#5a5a5a")
    if burn:
        for i in range(4):  # smoke puffs rising
            y = (GROUND - 30) - ((n * 0.8 + i * 7) % 26)
            c.rect(56 + 6 * sin(n / 5 + i), y, 4, 3, mix("#9a9a9a", "#d0d0d0", i / 4))


def scene_lake(c, t, n):
    """The lake drains through a pipe into a data centre, which hums happily."""
    backdrop(c)
    sun(c, 14, 9)
    d = phase(t, 0.1, 0.85)
    d = d * d * (3 - 2 * d)  # smoothstep: the lake visibly drains across the whole scene
    for y in range(GROUND - 1, H):  # mud bed
        half = int(34 * math.sqrt(max(0, 1 - ((y - 52) / 8) ** 2)))
        c.rect(40 - half, y, 2 * half, 1, "#8a6a3c")
    c.stamp(32, 52, ["k.k.k.kk", "kkkkkkkkk", "k.k.k.kk"], {"k": "#e8e2cf"})  # fish skeleton
    rx, ry = 32 * (1 - 0.9 * d), 6.5 * (1 - 0.7 * d)
    for y in range(GROUND, H):
        f = 1 - ((y - 52.5) / ry) ** 2 if ry else 0
        if f > 0:
            half = int(rx * math.sqrt(f))
            c.rect(40 - half, y, 2 * half, 1, "#3d8fd6" if (y + n // 3) % 4 else "#6fb2ea")
    c.rect(72, 48, 26, 2, "#7d8694")  # pipe
    c.rect(96, 30, 2, 20, "#7d8694")
    if d < 1:
        for i in range(5):
            p = (n * 1.5 + i * 9) % 44
            x, y = (72 + p, 48) if p < 25 else (96, 48 - (p - 25))
            c.rect(x, y, 2 if p < 25 else 1, 1, "#6fb2ea")
    c.rect(98, 18, 20, 28, "#3a4152")  # data centre
    c.rect(98, 16, 20, 2, "#262b36")
    for r in range(4):
        for i in range(5):
            c.rect(101 + 3 * i, 21 + 6 * r, 1, 1, "#5dff9a" if (i + r + n // 2) % 3 else "#1d5a36")
    for i in range(3):  # steam: where the lake went
        y = 14 - ((n * 0.6 + i * 5) % 14)
        c.rect(103 + 5 * i, y, 3, 2, "#f2f6fa")


def scene_glacier(c, t, n):
    """A mountain slides in from the side, and its snow melts away down the slope."""
    melt = ease(phase(t, 0.32, 0.9))
    backdrop(c, heat=melt * 0.35)
    sun(c, 16, 10, melt)
    off = (1 - ease(phase(t, 0.0, 0.3))) * 110
    px, peak = 72 + off, 6
    snow_line = peak + 22 - 19 * melt
    for y in range(peak, GROUND):
        half = (y - peak) * 1.15
        for x in range(int(px - half), int(px + half) + 1):
            if 0 <= x < W:
                rock = "#6b6f80" if x < px else "#4f5363"
                ragged = snow_line + 2 * sin(x / 2.3)
                c.px[y][x] = "#f4f8ff" if y < ragged else rock
    if 0 < melt < 1:
        for i in range(6):  # meltwater running down
            q = (n * 1.2 + i * 6) % 30
            y = int(snow_line + q)
            if y < GROUND:
                c.rect(px + 4 + q * 0.9, y, 1, 2, "#6fb2ea")
    c.rect(0, GROUND, W, 2, mix("#6cbf4a", "#4f9fdc", melt))  # the valley floods a little


def scene_squirrel(c, t, n):
    """A squirrel scampers across with a battery; the leak wilts every flower it passes."""
    backdrop(c)
    sun(c, 104, 9)
    x = -28 + t * 150  # steady pace: the run lasts the whole scene
    for i, fx in enumerate(range(6, W, 11)):
        wilted = fx < x + 20
        stem, head = ("#7a6a3a", "#8a5a3a") if wilted else ("#3f8f2f", ("#ff6fa8", "#ffd84a", "#b48cff")[i % 3])
        c.rect(fx, GROUND - 4, 1, 4, stem)
        c.rect(fx - 1 + (1 if wilted else 0), GROUND - (4 if wilted else 6), 3, 2, head)
    for i in range(int(max(0, x + 20) // 3)):  # acid trail
        c.rect(i * 3, GROUND + 1 + (i % 2), 2, 1, "#a6e22e")
    hop = 3 if n % 4 < 2 else 0
    c.stamp(x, GROUND - 20 - hop, SQ, SQ_PAL, 2)
    c.stamp(x + 22, GROUND - 18 - hop, VBATT, BATT_PAL, 2)


def scene_bear(c, t, n):
    """A polar bear on an ice floe that melts from both ends until the bear has to swim."""
    backdrop(c, heat=phase(t, 0.2, 1.0) * 0.3)
    sun(c, 98, 10, phase(t, 0.2, 1.0))
    sea = (GROUND, GROUND + 4) if c.floating else (GROUND, H)
    for y in range(*sea):  # the sea replaces the meadow
        c.rect(0, y, W, 1, "#2f6fb0" if (y + n // 3) % 5 else "#5a9ad8")
    m = phase(t, 0.12, 0.88)
    half = 42 * (1 - m * m)
    k, bw = 3, len(BEAR[0]) * 3
    if half >= 4:
        c.rect(60 - half, GROUND - 3, 2 * half, 4, "#eaf4ff")
        c.rect(60 - half, GROUND + 1, 2 * half, 1, "#b9d6f2")
        for i in range(3):  # meltwater dripping off the edges
            c.rect(60 - half - 1 + (i % 2) * (2 * half + 1), GROUND + 1 + (n + i * 2) % 4, 1, 1, "#9cc8f0")
        c.stamp(60 - bw // 2, GROUND - 3 - len(BEAR) * k, BEAR, BEAR_PAL, k)
    else:  # swimming: head and back above the waterline
        bob = 1 if n % 6 < 3 else 0
        c.stamp(60 - bw // 2, GROUND - 9 + bob, BEAR[:3], BEAR_PAL, k)
        c.rect(60 - bw // 2 - 2, GROUND, bw + 4, 1, "#9cc8f0")


def scene_papers(c, t, n):
    """The chat as paperwork: sheets pile up, sway, and are swept away."""
    backdrop(c)
    sun(c, 104, 9)
    gone = ease(phase(t, 0.72, 0.95))
    for i in range(14):
        land = phase(t, 0.03 + i * 0.04, 0.12 + i * 0.04)
        if land > 0:
            sway = sin(n / 5) * i * 0.35
            off = gone * (90 + i * 4) if i else 0  # one clean sheet stays: the new chat
            c.stamp(46 + sway + (i * 5) % 4 + off, GROUND - 3 * (i + 1) - (1 - ease(land)) * 40, PAPER, PAPER_PAL, 1)


def scene_duck(c, t, n):
    """A rubber duck in a bath whose water goes to a server. The duck, as always, just listens."""
    if c.floating:
        backdrop(c)
    else:  # a tiled bathroom
        for y in range(GROUND):
            c.rect(0, y, W, 1, "#cfe6ea" if y % 12 else "#b4d2d8")
        for x in range(0, W, 12):
            c.rect(x, 0, 1, GROUND, "#b4d2d8")
        c.rect(0, GROUND, W, H - GROUND, "#8d9bb0")
        c.rect(0, GROUND, W, 1, "#74829a")
    d = phase(t, 0.15, 0.78)
    d = d * d * (3 - 2 * d)
    left, right, rim, floor = 8, 76, 18, 40
    level = 24 + (floor - 24) * d
    for x in range(left + 3, right - 3):  # the water, seen through a cut-away tub
        top = round(level + (sin(x / 4 + n / 3) if d < 0.9 else 0))
        if top < floor:
            c.rect(x, top, 1, floor - top, "#4f9fdc")
            c.rect(x, top, 1, 1, "#a6d8f7")
    if d < 1:  # a small whirl over the plughole
        c.rect(64 + n % 3, max(level + 2, floor - 5), 3, 1, "#d6eefc")
        c.rect(65 - n % 3, floor - 2, 3, 1, "#d6eefc")
    for x in (left, right - 3):
        c.rect(x, rim, 3, floor - rim + 2, "#f7f9fb")
    c.rect(left - 2, rim - 2, 7, 3, "#ffffff")
    c.rect(right - 5, rim - 2, 7, 3, "#ffffff")
    c.rect(left, floor, right - left, 3, "#dfe6ee")
    for x in (left + 5, right - 10):
        c.rect(x, floor + 3, 5, 3, "#c9a24a")
    c.rect(65, floor + 3, 2, 2, "#7d8694")  # the drain runs to the rack
    c.rect(65, floor + 4, 28, 2, "#7d8694")
    if 0.02 < d < 1:
        for i in range(4):
            c.rect(66 + (n * 1.5 + i * 7) % 26, floor + 4, 2, 1, "#a6d8f7")
    c.rect(93, 14, 22, GROUND - 14, "#3a4152")
    c.rect(93, 12, 22, 2, "#262b36")
    for r in range(5):
        c.rect(95, 17 + 6 * r, 18, 4, "#262b36")
        for i in range(5):
            c.rect(97 + 3 * i, 18 + 6 * r, 1, 1, "#5dff9a" if (i * 2 + r + n // 2) % 3 else "#1d5a36")
    dry = d >= 0.97
    bob = 0 if d > 0.85 else sin(n / 4)
    c.stamp(26 + 4 * sin(n / 11) * (1 - d), min(level + 4, floor) - 18 + bob, DUCK_CROSS if dry else DUCK, DUCK_PAL, 2)
    if dry:  # it has something to say. It is a rubber duck, so it does not
        for i in range(min(3, int(phase(t, 0.82, 0.96) * 4))):
            c.rect(54 + 4 * i, 18, 2, 2, "#20304f" if not c.floating else "#ffffff")


ADVICE = "papers"  # plays with the auditor's advice, never at a milestone
DRAW = {ADVICE: scene_papers, "tree": scene_tree, "lake": scene_lake, "glacier": scene_glacier, "squirrel": scene_squirrel, "bear": scene_bear, "duck": scene_duck}


def frame(scene, t, n=0, floating=False):
    """Rows of #rrggbb colours for scene at progress t (0..1); n is the frame counter for flicker.
    Floating frames leave everything but the scene's pieces in KEY, the transparent colour."""
    c = Canvas(floating)
    DRAW[scene](c, t, n)
    return [[p or KEY for p in row] for row in c.px]


# ---------------------------------------------------------------- the auditor
FACE = [
    "..vvvvvvvv..",
    ".VVVVVVVVVV.",
    "..ssssssss..",
    ".ssssssssss.",
    ".swwbswwbss.",
    ".swpwwwpwss.",
    ".ssssssssss.",
    ".ssssnssssss",
    ".ssssssssss.",
    "..smmmmmms..",
    "...ssssss...",
    "..cccttccc..",
    ".cccctttccc.",
]
MOUTHS = {1: "..sssmmmss..", 2: "..smmmmmms..", 3: "..mmmmmmmm.."}


def face_rows(tier, mode):
    rows = list(FACE)
    rows[9] = MOUTHS.get(tier, MOUTHS[1])
    if tier >= 2:  # brows lower as the day gets heavier
        rows[3] = ".sbbsssbbss." if tier == 2 else ".bbbsssbbbs."
    if mode == "evil" and tier == 3:
        rows[0] = ".k.vvvvvv.k."
    return rows


def face_pal(tier, mode):
    skin = {1: "#d97757", 2: "#d0634a", 3: "#c9452f"}[tier]
    if mode == "evil":
        skin = mix(skin, "#b0201a", 0.35)
    return {"v": "#2f8f43", "V": "#1f6b30", "s": skin, "w": "#ffffff", "b": "#20304f", "p": "#1a1a22",
            "n": mix(skin, "#000000", 0.25), "m": "#5a2015", "c": "#2c3e63", "t": "#d8342c", "k": "#e63b1a"}


# ---------------------------------------------------------------- window
def pick_scene(tier):
    return random.choice(BY_TIER.get(tier, SCENES))


def can_float():
    """Transparent windows: Windows and macOS Tk support them; X11 and Wayland do not reliably."""
    return sys.platform.startswith("win") or sys.platform == "darwin"


def can_show():
    """A display is there to draw on: always on Windows and macOS (unless over SSH), X or Wayland on Linux."""
    if sys.platform.startswith("win"):
        return True
    if sys.platform == "darwin":
        return not os.environ.get("SSH_CONNECTION")
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def has_tk():
    try:
        return importlib.util.find_spec("_tkinter") is not None
    except (ImportError, ValueError):
        return False


def can_play():
    """Whether scenes may be on for a new user: there is a display here, not at the other end of an
    SSH connection, something to draw with, and nobody (a company, a test) has set FOOTPRINT_SCENES=off."""
    return (os.environ.get("FOOTPRINT_SCENES", "").lower() != "off" and can_show() and not os.environ.get("SSH_CONNECTION")
            and (sys.platform.startswith("win") or has_tk()))


def active_window():
    """(left, top, right, bottom) of the window in front, read when the hook fires: that is the
    IDE or terminal that just showed the reply. Windows only (ctypes); None elsewhere or on error."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        rect = wintypes.RECT()
        if not hwnd or user32.IsIconic(hwnd) or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return [rect.left, rect.top, rect.right, rect.bottom]
    except Exception:
        return None


def active_screen():
    """(left, top, right, bottom), without the taskbar, of the screen the window in front is on. Read by the
    pop-up itself, as another process may count pixels differently on a scaled screen. Windows only."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.MonitorFromWindow.restype, user32.MonitorFromWindow.argtypes = wintypes.HANDLE, (wintypes.HWND, wintypes.DWORD)
        user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Info))
        info = Info(size=ctypes.sizeof(Info))
        if not user32.GetMonitorInfoW(user32.MonitorFromWindow(user32.GetForegroundWindow(), 1), ctypes.byref(info)):
            return None
        return [info.work.left, info.work.top, info.work.right, info.work.bottom]
    except Exception:
        return None


def placement(anchor, ww, wh, screen_w, screen_h):
    """(x_start, x_end, y): slide in from the anchor window's right edge to its bottom-right corner,
    or the main screen's when there is no usable anchor (unreadable, minimised or too small)."""
    if anchor == "screen":
        anchor = active_screen()
    if anchor:
        left, top, right, bottom = anchor
        if right - left >= ww + 48 and bottom - top >= wh + 48:
            return right, right - ww - 24, bottom - wh - 24
    return screen_w, screen_w - ww - 24, screen_h - wh - 72


def best_style():
    """What `fancy on` means here: the richest style known to work. macOS has "stage" too, but no one has
    watched it on a real Mac yet, so there it must be asked for."""
    return "stage" if sys.platform.startswith("win") else "float" if can_float() else "scene"


def user_state():
    """What Windows says the user is doing (QUERY_USER_NOTIFICATION_STATE), or 0 where it cannot be read."""
    if not sys.platform.startswith("win"):
        return 0
    try:
        import ctypes
        state = ctypes.c_int()
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        return state.value
    except Exception:
        return 0


def presenting():
    """A presentation or full-screen game is running: no pop-ups over that."""
    return user_state() in (3, 4)


def idle_seconds():
    """Seconds since the last key press or mouse move, or 0 where that cannot be read."""
    if not sys.platform.startswith("win"):
        return 0
    try:
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("time", ctypes.c_uint32)]
        last = LastInput(ctypes.sizeof(LastInput))
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
            return 0
        # Both are milliseconds since Windows started, in 32 bits that start again after 49 days.
        return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000
    except Exception:
        return 0


def away(seconds):
    """Nobody can see a scene: no input for that long, or the screen is locked (state 1)."""
    return idle_seconds() >= seconds or user_state() == 1


def wait_for_person(spec, limit=3 * 3600):
    """Hold the scene while nobody is at the computer: long replies end when people are elsewhere.
    False when it should not play any more: a newer one came, nobody did, or a presentation is on."""
    current, end = claim(), time.time() + limit
    if not away(60):
        return True
    while away(2):
        if not current() or time.time() > end:
            return False
        time.sleep(1)
    spec["anchor"] = "screen"  # windows and monitors may have moved in the meantime
    time.sleep(2)  # let them look up first
    return current() and not presenting()


def ide_window():
    """Handle of the IDE or terminal window for the "stage" style. Read before the pop-up detaches:
    its own chain of parent processes no longer leads there."""
    try:
        if sys.platform == "darwin":
            from .quartz import host_window
        elif sys.platform.startswith("win"):
            from .gdi import host_window
        else:
            return None
        project = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        return host_window(os.path.basename(project.rstrip("/\\")))
    except Exception:
        return None


def claim():
    """Make this process the newest pop-up; the returned check turns false when another one starts."""
    os.makedirs(ledger.home(), exist_ok=True)
    path = os.path.join(ledger.home(), "popup.pid")
    with open(path, "w") as f:
        f.write(str(os.getpid()))

    def current():
        try:
            with open(path) as f:
                return f.read() == str(os.getpid())
        except OSError:
            return True
    return current


def launch(text, tier, mode, scene=None, style="scene", on_screen=False):
    """Start the pop-up as a detached process and return at once. Never raises. on_screen: in the corner
    of the screen in use, not of the window in front."""
    try:
        # Only Windows and the Mac's stage draw without tkinter.
        if not can_show() or presenting() or not (sys.platform.startswith("win") or style == "stage" or has_tk()):
            return False
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        spec = {"text": text, "tier": tier, "mode": mode, "scene": scene, "style": style,
                "anchor": "screen" if on_screen else active_window(), "hwnd": ide_window() if style in ("stage", "glass") else None}
        args = [sys.executable, root, "popup", json.dumps(spec)]
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000 | 0x00000200  # no console window, own process group
        else:
            kw["start_new_session"] = True  # outlives the hook
        subprocess.Popen(args, **kw)
        return True
    except Exception:
        return False


def to_photo_data(rows):
    return " ".join("{" + " ".join(r) + "}" for r in rows)


def show(text, tier=1, mode="gentle", scene=None, style="scene", anchor=None, hwnd=None):
    """Run the pop-up window in this process until it closes. style: "stage" (along the bottom of the
    IDE window, see stage.py), "glass" (stage, with water that bends the text), "float" (no background: the pieces move over whatever is on screen) or
    "scene" (framed, with sky). Each falls back to the next when the system cannot draw it."""
    scene = scene if scene in DRAW else pick_scene(tier)
    if style in ("stage", "glass") and hwnd:
        try:
            from . import stage
            return stage.play(text, tier, mode, scene, hwnd, current=claim(), glass=style == "glass")
        except Exception:
            log_error()  # the simpler style below still works
    import tkinter as tk
    from tkinter import font as tkfont

    floating = style in ("stage", "glass", "float") and can_float()
    sw, bar = W * SCALE, 70
    ww, wh = sw + 4, H * SCALE + bar + 4
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    edge = KEY if floating else "#0f1420"
    root.configure(bg=edge)
    if floating:
        try:
            if sys.platform == "darwin":
                root.attributes("-transparent", True)
                root.configure(bg="systemTransparent")
            else:
                root.attributes("-transparentcolor", KEY)
        except tk.TclError:
            floating = False
            root.configure(bg="#0f1420")
    x_start, x_end, y = placement(anchor, ww, wh, root.winfo_screenwidth(), root.winfo_screenheight())
    root.geometry(f"{ww}x{wh}+{x_start}+{y}")
    cv = tk.Canvas(root, width=sw, height=H * SCALE + bar, bg=KEY if floating else "#1d2333", highlightthickness=0)
    cv.place(x=2, y=2)
    if floating:  # the auditor still speaks from a dark bar; the scene above floats free
        cv.create_rectangle(0, H * SCALE + 4, sw, H * SCALE + bar, fill="#1d2333", outline="#0f1420", width=2)

    img = tk.PhotoImage(width=W, height=H)
    big = [img.zoom(SCALE)]
    holder = cv.create_image(0, 0, anchor="nw", image=big[0])

    fimg = tk.PhotoImage(width=len(FACE[0]), height=len(FACE))
    pal = face_pal(tier, mode)
    fimg.put(to_photo_data([[pal.get(ch, "#1d2333") for ch in r] for r in face_rows(tier, mode)]))
    face_big = fimg.zoom(4)
    cv.create_image(10, H * SCALE + 9, anchor="nw", image=face_big)
    fnt = tkfont.Font(family="Segoe UI" if sys.platform.startswith("win") else "Helvetica", size=10)
    cv.create_text(70, H * SCALE + bar // 2, anchor="w", width=sw - 80, text=text, fill="#ffe7a8", font=fnt)

    state = {"n": 0, "closing": False}
    total = int((PLAY_S + HOLD_S) * FPS)

    def close(_=None):
        if state["closing"]:
            return
        state["closing"] = True
        fade(10)

    def fade(k):
        try:
            root.attributes("-alpha", k / 10)
        except tk.TclError:
            k = 0
        if k <= 0:
            root.destroy()
        else:
            root.after(int(FADE_S * 100), fade, k - 1)

    def tick():
        n = state["n"]
        if state["closing"]:
            return
        t = min(1.0, n / (PLAY_S * FPS))
        img.put(to_photo_data(frame(scene, t, n, floating)))
        big[0] = img.zoom(SCALE)
        cv.itemconfigure(holder, image=big[0])
        slide = ease(min(1.0, n / (SLIDE_S * FPS)))
        root.geometry(f"+{int(x_start + (x_end - x_start) * slide)}+{y}")
        state["n"] = n + 1
        if n >= total:
            close()
        else:
            root.after(1000 // FPS, tick)

    root.bind("<Button-1>", close)
    cv.bind("<Button-1>", close)
    tick()
    root.mainloop()


def log_error():
    from .cli import log_error  # cli loads this module, so not at the top
    log_error()


def main(args):
    """`popup '<json>'` from the hook, or `popup [scene]` to preview one by hand."""
    if args and args[0].startswith("{"):
        try:
            spec = json.loads(args[0])
            if wait_for_person(spec):
                show(**spec)
        except Exception:
            log_error()  # a pop-up that cannot open just does not appear
        return
    scene = next((a for a in args if a in DRAW), None) or random.choice(SCENES)
    from .cli import read_config, scene_style
    cfg = read_config()
    chosen = scene_style(cfg)
    mine = chosen if chosen in ("stage", "glass", "float", "scene") else best_style()
    style = next((a[2:] for a in args if a in ("--stage", "--glass", "--float", "--scene")), None) or mine
    text = ("Preview only. The real ones come with numbers. And opinions." if cfg["mode"] == "evil"
            else "Preview: this is how a milestone looks. No water was billed for it.")
    if launch(text, 2, cfg["mode"], scene, style):
        where = "along the bottom" if style in ("stage", "glass") else "in the corner"
        print(f"Playing '{scene}' ({style}) {where} of this window.")
    else:
        print("No pop-up here: no display (SSH, or a headless machine), Python has no tkinter, or something is full-screen; the text messages still work.")
