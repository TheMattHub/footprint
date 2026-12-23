"""Fancy style "stage": the scene plays along the bottom of the IDE window itself, edge to edge.

Water is see-through over the code, trees stand at different depths, and the auditor climbs up from
the bottom edge to speak. The overlay sits just above the IDE in the window order (other windows cover
it), follows it when it moves, and lets every click through.

Two halves: `ops(...)` is a pure function of time that returns what to draw (tests need no display);
`play(...)` draws it with what the system offers for per-pixel transparency, which Tk cannot do: gdi.py on
Windows, quartz.py on macOS. popup.py falls back to the "float" style elsewhere.
"""
import functools
import math
import os
import random
import sys
import time

from .art import BATT_PAL, BEAR, BEAR_PAL, BURNT_PAL, DUCK, DUCK_CROSS, DUCK_PAL, FLAME_A, FLAME_B, FLAME_PAL, PAPER, PAPER_PAL, PINE, PINE_PAL, SQ, SQ_PAL, VBATT
from .popup import ADVICE, ease, face_pal, face_rows, mix, phase

PLAY_S = 8.0            # the scene; the auditor stays as long as the line takes to read
FPS = 30
HEIGHT = 420            # height of the strip above the window's bottom edge, at 96 dpi
WAIT_S = 300            # a covered or unfocused IDE: wait this long for the user to come back


# ---------------------------------------------------------------- sprites
def rgb(c):
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def solid(rows, pal, depth=1):
    """Sprite rows as {(x, y): (r, g, b, a)} with volume: lit from the upper left, shaded at the lower
    right, and pushed back `depth` pixels so the side of the shape shows."""
    flat = {(x, y): rgb(pal[ch]) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch in pal}
    out = {}
    for d in range(depth, 0, -1):
        for (x, y), c in flat.items():
            out[(x + d, y)] = tuple(int(v * 0.5) for v in c) + (255,)
    for (x, y), c in flat.items():
        f = 1.0
        if (x - 1, y) not in flat or (x, y - 1) not in flat:
            f += 0.22
        if (x + 1, y) not in flat or (x, y + 1) not in flat:
            f -= 0.2
        out[(x, y)] = tuple(min(255, int(v * f + (18 if f > 1 else 0))) for v in c) + (255,)
    return len(rows[0]) + depth, len(rows), out


def soft(w, h, colour, strength, power=1.0):
    """A soft blob, for shadows, glow, smoke and spray."""
    r, g, b = rgb(colour)
    out = {}
    for y in range(h):
        for x in range(w):
            d = math.hypot((x + 0.5) / w * 2 - 1, (y + 0.5) / h * 2 - 1)
            if d < 1:
                out[(x, y)] = (r, g, b, int(strength * (1 - d) ** power))
    return w, h, out


def gradient(top, bottom, a_top, a_bottom, n=48):
    out = {}
    for y in range(n):
        f = y / (n - 1)
        out[(0, y)] = rgb(mix(top, bottom, f)) + (int(a_top + (a_bottom - a_top) * f),)
    return 1, n, out


def mountain(snow):
    """A peak with a lit and a shaded face; snow (0..1) is how far the cap reaches down."""
    w, h, out = 96, 52, {}
    rnd = random.Random(3)
    ridge = [rnd.uniform(-2, 2) for _ in range(h)]
    for y in range(h):
        half = 1 + y * 0.9 + ridge[y] * min(1, y / 12)
        for x in range(int(48 - half), int(48 + half) + 1):
            if not 0 <= x < w:
                continue
            lit = x < 48 + 3 * math.sin(y / 4)
            line = snow * 34 + 3 * math.sin(x / 2.3) + 2 * math.sin(x / 0.9)
            c = ("#f7faff" if lit else "#b9c8e2") if y < line and snow > 0 else ("#7b8093" if lit else "#474b5c")
            shade = 1 - 0.25 * y / h + (0.06 if (x * 7 + y * 3) % 5 == 0 else 0)
            out[(x, y)] = tuple(min(255, int(v * shade)) for v in rgb(c)) + (255,)
    return w, h, out


BUILDING = ["kkkkkkkkkkkkkk"] + ["bbbbbbbbbbbbbb", "bdddddbbdddddb", "bbbbbbbbbbbbbb"] * 7
LEAF = {"g": "#4fb04a", "p": "#ff6fa8", "y": "#ffd84a", "b": "#8a5a3a", "s": "#7a6a3a"}
FISH = ["...oo....", "o.ooooo..", "ooooookoo", "o.ooooo..", "...oo...."]
BONES = ["k...k.k.kk.", "kkkkkkkkkok", "k...k.k.kk."]
SNOW_STEPS = 8


@functools.lru_cache(maxsize=None)
def sprite(name):
    """(width, height, {(x, y): rgba}) in art pixels."""
    kind, _, arg = name.partition(":")
    if kind == "face":
        mode, tier, look = arg.split("-")
        rows, pal = face_rows(int(tier), mode), face_pal(int(tier), mode)
        if look == "blink":
            rows = [r.replace("w", "s").replace("p", "b") if i in (4, 5) else r for i, r in enumerate(rows)]
        if look == "talk":  # jaw drops a row
            rows[10] = "..smmmmmms.."
        return solid(rows, pal, 2)
    if kind == "mountain":
        return mountain(int(arg) / SNOW_STEPS)
    return {
        "pine": lambda: solid(PINE, PINE_PAL),
        "burnt": lambda: solid(PINE, BURNT_PAL),
        "stump": lambda: solid([".....t.....", "....ttt....", "....ttt....", "...ttttt..."], BURNT_PAL),
        "flame0": lambda: solid(FLAME_A, FLAME_PAL, 0),
        "flame1": lambda: solid(FLAME_B, FLAME_PAL, 0),
        "squirrel": lambda: solid(SQ, SQ_PAL),
        "battery": lambda: solid(VBATT, BATT_PAL),
        "bear": lambda: solid(BEAR, BEAR_PAL),
        "building": lambda: solid(BUILDING, {"k": "#262b36", "b": "#3a4152", "d": "#1c2130"}, 3),
        "duck": lambda: solid(DUCK, DUCK_PAL),
        "crossduck": lambda: solid(DUCK_CROSS, DUCK_PAL),
        "paper": lambda: solid(PAPER, PAPER_PAL, 2),
        "fish": lambda: solid(FISH, {"o": "#ff9a3c", "k": "#1a1a22"}),
        "bones": lambda: solid(BONES, {"k": "#e8e2cf", "o": "#1a1a22"}, 0),
        "flower0": lambda: solid([".p.", "pyp", ".p.", ".g.", "gg."], LEAF, 0),
        "flower1": lambda: solid([".y.", "ypy", ".y.", ".g.", ".gg"], LEAF, 0),
        "wilted": lambda: solid(["...", "...", ".sb", ".sb", ".s."], LEAF, 0),
        "floe": lambda: solid([".wwwwwwwwwwwwwwwwwwww.", "wwwwwwwwwwwwwwwwwwwwww", "ssssssssssssssssssssss",
                               ".sbsssbssssbsssbsssbs."], {"w": "#f4faff", "s": "#bcd8f0", "b": "#8fb8de"}),
        "shadow": lambda: soft(24, 8, "#000000", 150),
        "fire": lambda: soft(40, 40, "#ff7a1a", 150, 1.6),
        "acid": lambda: soft(24, 10, "#a6e22e", 210, 0.8),
        "smoke": lambda: soft(20, 20, "#8d8d95", 150, 0.8),
        "steam": lambda: soft(20, 20, "#eef4fa", 150, 0.8),
        "water": lambda: gradient("#4fa8ee", "#0e3f86", 105, 190),
        "deep": lambda: gradient("#3787cc", "#0a2d62", 80, 150),
        "turf": lambda: gradient("#6cbf4a", "#2c6a22", 235, 235, 4),
        "mud": lambda: gradient("#9a7848", "#5a4020", 215, 235, 4),
        "foam": lambda: (1, 1, {(0, 0): (225, 242, 255, 210)}),
        "ember": lambda: (1, 1, {(0, 0): (255, 176, 58, 255)}),
        "ash": lambda: (1, 1, {(0, 0): (120, 120, 126, 230)}),
        "led": lambda: (1, 1, {(0, 0): (93, 255, 154, 255)}),
        "drop": lambda: (1, 1, {(0, 0): (150, 208, 250, 235)}),
        "flake": lambda: (1, 1, {(0, 0): (250, 252, 255, 235)}),
    }[kind]()


def pixels(name):
    """Premultiplied BGRA bytes, top row first: the layout AlphaBlend wants."""
    w, h, px = sprite(name)
    buf = bytearray(w * h * 4)
    for (x, y), (r, g, b, a) in px.items():
        if 0 <= x < w and 0 <= y < h:
            i = (y * w + x) * 4
            buf[i:i + 4] = bytes((b * a // 255, g * a // 255, r * a // 255, a))
    return w, h, bytes(buf)


# ---------------------------------------------------------------- what to draw
class Scene:
    """Collects (sprite, x, y, w, h, alpha). u is screen pixels per design pixel (the dpi scale)."""

    def __init__(self, t, w, h, u, glass=False):
        self.t, self.s, self.w, self.h, self.u, self.glass = t, t * PLAY_S, w, h, u, glass
        self.ops, self.behind = [], []

    def put(self, name, x, y, w, h, alpha=1.0, layer=None):
        w, h = int(round(w)), int(round(h))
        if w > 0 and h > 0 and alpha > 0.01 and x < self.w and x + w > 0 and y < self.h and y + h > 0:
            (self.ops if layer is None else layer).append((name, int(round(x)), int(round(y)), w, h, min(1.0, alpha)))

    def stand(self, name, x, foot, k, alpha=1.0, sx=1.0, sy=1.0):
        """Sprite centred on x with its feet at `foot`, k screen pixels per art pixel."""
        w, h, _ = sprite(name)
        self.put(name, x - w * k * sx / 2, foot - h * k * sy, w * k * sx, h * k * sy, alpha)

    def blob(self, name, x, y, w, h, alpha=1.0):
        self.put(name, x - w / 2, y - h / 2, w, h, alpha)

    def lens(self, x, y, w, h, dx, dy):
        """Glass style: this patch shows the window behind it, shifted a little. The patch is opaque, so
        all of them go below everything else."""
        if self.glass:
            self.put(f"lens:{round(dx * self.u)}:{round(dy * self.u)}", x, y, w, h, layer=self.behind)

    def ground(self, name, rise):
        self.put(name, 0, self.h - 7 * self.u * rise, self.w, 7 * self.u, 1.0)

    def surface(self, x, level, wave=5.0, speed=1.0, shift=0.0):
        """Height of the water at x: three sines, so it never looks like a pattern."""
        s, q = self.s * speed, x / self.u
        return level + wave * self.u * (0.5 * sin(q / 61 + s * 1.9 + shift) + 0.3 * sin(q / 27 - s * 2.6)
                                        + 0.2 * sin(q / 13 + s * 3.7 + shift))

    def water(self, name, level, wave=5.0, speed=1.0, shift=0.0, tilt=0.0):
        """tilt leans the surface: positive is higher at the left."""
        step = max(4, int(8 * self.u))  # chunky like the sprites, and cheap: water is most of the CPU time
        wave *= max(0.0, min(1.0, level / (24 * self.u)))  # a dry bed has no waves
        for x in range(0, self.w, step):
            top = self.surface(x, level, wave, speed, shift) + tilt * (0.5 - x / self.w)
            if top > 1:
                if name == "deep":  # once per scene: the text under water sways with it
                    q = x / self.u
                    deep = min(1.0, top / (40 * self.u))
                    self.lens(x, self.h - top, step, top, 0, deep * (5 * sin(q / 37 + self.s * 2.1) + 2.5 * sin(q / 15 - self.s * 3.3)))
                self.put(name, x, self.h - top, step, top)
                self.put("foam", x, self.h - top, step, 2 * self.u, 0.8 if name == "water" else 0.35)


def sin(x):
    return math.sin(x)


def spring(x):
    """0 to 1 with a small overshoot, so things pop up instead of sliding."""
    if x <= 0:
        return 0.0
    return 1.0 if x >= 1 else 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2


def scatter(seed, n):
    """n fixed (position 0..1, depth 0..1, spare 0..1), farthest first so near things cover them."""
    rnd = random.Random(seed)
    items = [((i + rnd.uniform(0.15, 0.85)) / n, rnd.random(), rnd.random()) for i in range(n)]
    return sorted(items, key=lambda it: it[1])


def forest(c):
    """Trees spring up along the window, a fire runs through them, stumps stay."""
    c.ground("turf", ease(phase(c.t, 0, 0.08)))
    u, t = c.u, c.t
    for px, z, r in scatter(11, max(6, int(c.w / (62 * u)))):
        x, foot, k = px * c.w, c.h - (2 + (1 - z) * 15) * u, (3 + 6 * z) * u
        grown = spring(phase(t, 0.02 + 0.14 * r, 0.2 + 0.14 * r))
        start = 0.36 + 0.28 * px
        burn, fall = phase(t, start, start + 0.13), ease(phase(t, start + 0.13, start + 0.25))
        far = 0.55 + 0.45 * z  # distant trees fade into the window behind them
        up = grown * (1 - 0.8 * fall)
        tall = len(PINE) * k * up
        c.blob("shadow", x + 6 * u, foot, 15 * k * grown, 4 * k * grown, 0.8 * far)
        if burn < 1:
            c.stand("pine", x, foot, k, far, sy=up)
        if burn > 0:
            c.stand("burnt", x, foot, k, far * min(1.0, burn * 1.4) * (1 - fall), sy=up)
            c.stand("stump", x, foot, k, far * fall)
        if 0 < burn and fall < 1:
            heat = min(1.0, burn * 3) * (1 - fall)
            flick = 0.8 + 0.2 * sin(c.s * 23 + r * 40)
            if z > 0.4:  # the air shimmers over the nearer fires, most in the middle of the patch
                wide, high, step = 13 * k, 120 * u, max(3, int(4 * u))
                for i in range(int(high / step)):
                    q = i * step / high
                    c.lens(x - wide / 2, foot - tall - q * high, wide, step,
                           3.2 * heat * math.sin(math.pi * q) * sin(i * 0.9 - c.s * 14), 0)
            c.blob("fire", x, foot - tall * 0.45, 26 * k * flick, 24 * k * flick, heat)
            for i in range(4):
                fx = x + (i - 1.5) * 2.4 * k * (1.2 - i * 0.12)
                fy = foot - tall * (0.12 + 0.2 * i) * min(1.0, burn * 2)
                size = k * (0.75 + 0.35 * sin(c.s * 17 + i * 2 + r * 9))
                c.stand(f"flame{int(c.s * 12 + i) % 2}", fx, fy + k, size, heat * 1.3)
        age = c.s - start * PLAY_S
        if age > 0:
            for i in range(5):
                q = age * 0.55 - i * 0.22 - r * 0.2
                if 0 < q < 1:  # smoke widens and thins as it climbs the window
                    c.blob("smoke", x + (26 * sin(q * 5 + i + r * 7) + 40 * q) * u, foot - tall * 0.8 - q * 250 * u,
                           (22 + 80 * q) * u, (20 + 66 * q) * u, 0.7 * (1 - q) * far)
            for i in range(6):
                q = (age * 0.8 + i * 0.17 + r) % 1
                if age < 2.6:
                    c.put("ember", x + (34 * sin(q * 6 + i * 2)) * u, foot - tall * 0.5 - q * 210 * u,
                          3 * u, 3 * u, 1 - q)


def lake(c):
    """The window fills with clear water; a data centre drinks it and leaves the fish behind."""
    u, t = c.u, c.t
    drain = phase(t, 0.34, 0.9)
    drain = drain * drain * (3 - 2 * drain)
    level = 118 * u * ease(phase(t, 0, 0.17)) * (1 - drain)
    c.ground("mud", ease(phase(t, 0.1, 0.2)))
    bx, rise = 90 * u, spring(phase(t, 0.16, 0.32))
    c.water("deep", level * 1.06, 7, 0.7, 2.0, tilt=34 * u * drain * (1 - drain) * 4)
    swimming = []  # drawn after the water in front, which would grey them out
    for px, z, r in scatter(5, max(5, int(c.w / (190 * u)))):
        k = (2.2 + 2.6 * z) * u
        x = (px * c.w + (c.s * 32 * (0.6 + r)) * u) % c.w
        depth = (22 + 60 * r) * u
        if level > depth + 10 * u:
            swimming.append(("fish", x, c.h - depth + 4 * sin(c.s * 3 + r * 9) * u, k, 0.55 + 0.4 * z))
        elif drain > 0.3:  # stranded where the water left it
            c.stand("bones", px * c.w, c.h - 3 * u, k, ease(phase(t, 0.6, 0.75)))
    c.stand("building", bx, c.h + 150 * u * (1 - rise), 6 * u)
    if rise > 0.9:
        for i in range(21):
            if (i * 5 + int(c.s * 7) + i // 3) % 4:
                c.put("led", bx + (-34 + 22 * (i % 3) + (6 if i % 3 else 0)) * u, c.h - (18 + 18 * (i // 3)) * u, 4 * u, 3 * u)
        for i in range(7):  # where the lake went
            q = (c.s * 0.33 + i / 7) % 1
            c.blob("steam", bx + (18 * sin(q * 5 + i) + 46 * q) * u, c.h - (138 + 210 * q) * u,
                   (26 + 74 * q) * u, (22 + 60 * q) * u, 0.75 * (1 - q) * min(1.0, drain * 5))
    c.water("water", level, 5, 1.0, 0.0, tilt=34 * u * drain * (1 - drain) * 4)
    for fish in swimming:
        c.stand(*fish)
    if 0.02 < drain < 0.98:  # the pull towards the intake
        for i in range(26):
            q = (c.s * 0.7 + i / 26) % 1
            x = bx + 45 * u + (1 - q) ** 2 * c.w * 0.55
            c.put("foam", x, c.h - level * (0.25 + 0.6 * ((i * 7) % 10) / 10), 26 * u * (1 - q) + 3 * u, 2 * u, 0.7 * q)


def glacier(c):
    """A snowy range rises behind the glass, melts, and the valley floods."""
    u, t = c.u, c.t
    melt = phase(t, 0.34, 0.86)
    peaks = [(0.14, 0.2, 4.2), (0.47, 0.1, 3.4), (0.8, 0.25, 4.4), (0.3, 0.7, 5.6), (0.66, 0.8, 6.2)]
    for i, (px, z, k) in enumerate(peaks):
        up = spring(phase(t, 0.02 + 0.03 * i, 0.22 + 0.03 * i))
        drift = (z - 0.4) * 26 * u * (t - 0.5)  # near peaks move more than far ones
        snow = SNOW_STEPS * (1 - ease(phase(melt, 0.05 * i, 0.75 + 0.05 * i)))
        lo, part = int(snow), snow - int(snow)
        foot = c.h + 52 * k * u * (1 - up)
        a = 0.62 + 0.38 * z
        c.stand(f"mountain:{lo}", px * c.w + drift, foot, k * u, a)
        if part > 0.02:  # fade between two snow lines, so the melt creeps rather than steps
            c.stand(f"mountain:{lo + 1}", px * c.w + drift, foot, k * u, a * part)
    for i in range(int(90 * (1 - melt))):
        r = random.Random(i)
        q = (c.s * r.uniform(0.12, 0.3) + r.random()) % 1
        size = r.choice((2, 3, 4)) * u
        c.put("flake", (r.random() * c.w + 30 * sin(c.s + i) * u), q * c.h, size, size, 0.85 * phase(t, 0, 0.1))
    level = 84 * u * ease(phase(t, 0.42, 0.95))
    c.water("deep", level * 1.1, 6, 0.7, 2.0)
    if 0.05 < melt < 0.98:
        for i in range(40):  # melt running down the slopes
            px, z, k = peaks[i % len(peaks)]
            q = (c.s * 0.6 + i * 0.137) % 1
            side = 1 if i % 2 else -1
            y = (12 + 40 * q) * k * u
            c.put("drop", px * c.w + side * (0.75 * (12 + 40 * q) - i % 7) * k * u, c.h - 52 * k * u + y, 3 * u, 6 * u, 0.9)
    c.water("water", level, 5, 1.0)


def squirrel(c):
    """It darts across the window towards you, stops to check, and bolts; its battery leaks behind it."""
    u, t = c.u, c.t
    c.ground("turf", ease(phase(t, 0, 0.08)))
    a, b = ease(phase(t, 0.06, 0.44)), phase(t, 0.58, 0.95)
    run = 0.52 * a + 0.6 * b * b
    moving = 0.06 < t < 0.4 or t > 0.58
    x = -90 * u + run * (c.w + 60 * u)
    k = (3.4 + 4.6 * run) * u   # small when far, larger as it comes closer
    foot = c.h - (24 - 21 * run) * u
    beat = c.s * 13
    hop = abs(sin(beat)) * 9 * k * 0.35 if moving else 0
    squash = 0.1 * (1 - abs(sin(beat)) * 2) if moving else 0.025 * sin(c.s * 9)
    for px, z, r in scatter(23, int(c.w / (34 * u))):
        fx, near = px * c.w, z
        gone = phase((x - fx) / u, -20, 60)
        up = spring(phase(t, 0.03 + 0.1 * r, 0.14 + 0.1 * r))
        fk, ff = (2 + 2.6 * near) * u, c.h - (22 - 20 * near) * u
        sway = 2 * sin(c.s * 2.4 + r * 9) * u
        c.stand(f"flower{int(r * 10) % 2}", fx + sway, ff, fk, 1 - gone, sy=up)
        c.stand("wilted", fx, ff, fk, gone, sy=up)
    for i in range(46):  # acid pools glow, spread and fade
        p = i / 46 * 1.12
        if p < run:
            size = (0.5 + 0.5 * ease(phase(run - p, 0, 0.1))) * (3.4 + 4.6 * p)
            pulse = 0.75 + 0.25 * sin(c.s * 6 + i)
            c.blob("acid", -90 * u + p * (c.w + 60 * u), c.h - (22 - 21 * p) * u, 9 * size * u, 2.6 * size * u, 0.75 * pulse)
    c.blob("shadow", x, foot, 14 * k * (1 - hop / (30 * k)), 3 * k, 0.9)
    c.stand("squirrel", x, foot - hop, k, 1, 1 + squash, 1 - squash)
    c.stand("battery", x + 9 * k, foot - hop - 2.4 * k, k * 0.95)
    for i in range(5):
        q = (c.s * 2.2 + i / 5) % 1
        c.put("acid", x + (9 - 6 * q * run) * k, foot - hop - 3 * k + q * 3.4 * k, 1.4 * k, 1.4 * k, 1 - q)


def bear(c):
    """The sea comes up over the code; the bear's floe drifts in, melts away, and it swims for it."""
    u, t = c.u, c.t
    level = 92 * u * ease(phase(t, 0, 0.18)) * (1 + 0.25 * phase(t, 0.3, 1))
    melt = phase(t, 0.2, 0.66)
    swim = phase(t, 0.66, 1.0)
    x = c.w * (-0.08 + 0.42 * ease(phase(t, 0.05, 0.6)) + 0.3 * swim * swim)
    sea = c.surface(x, level, 7, 0.7, 2.0)
    k = 6.5 * u
    c.water("deep", level * 1.08, 7, 0.7, 2.0)
    for px, z, r in scatter(31, 6):  # other floes, already nearly gone
        size = (2 + 2.5 * z) * u * (1 - 0.9 * phase(t, 0.15 + 0.2 * r, 0.6 + 0.3 * r))
        fx = (px * c.w + c.s * 14 * u) % c.w
        c.stand("floe", fx, c.h - c.surface(fx, level, 7, 0.7, 2.0) + 2 * size, size, 0.85)
    width = 1.15 * (1 - melt ** 1.7)
    tip = sin(c.s * 2.1) * 2 * u
    if swim == 0:
        c.stand("floe", x, c.h - sea + 14 * u, k, 1, max(0.05, width))
        c.stand("bear", x, c.h - sea - 9 * u + tip + 12 * u * melt ** 3, k)
    else:
        sink = ease(phase(swim, 0, 0.12)) * 6.4 * k
        paddle = 2.5 * u * sin(c.s * 7)
        c.stand("bear", x, c.h - sea + sink + paddle, k)
        for i in range(16):  # splash
            q = phase(swim, 0, 0.3)
            if 0 < q < 1:
                v = (i - 7.5) / 7.5
                c.put("drop", x + v * 120 * q * u, c.h - sea - (150 * q - 190 * q * q) * u * (1.2 - abs(v)), 5 * u, 5 * u, 1 - q)
        for i in range(10):  # wake
            c.put("foam", x - (50 + 17 * i) * u, c.h - c.surface(x - 60 * u, level, 5) + (i % 3) * 5 * u,
                  (22 - i) * u, 2 * u, 0.8 * (1 - i / 10))
    c.water("water", level * 0.86, 5, 1.0)  # in front of the bear, so it is in the sea and not on it


def duck(c):
    """The window is a bath with rubber ducks in it, until someone pulls the plug."""
    u, t = c.u, c.t
    drain = phase(t, 0.32, 0.8)
    drain = drain * drain * (3 - 2 * drain)
    level = 110 * u * ease(phase(t, 0, 0.18)) * (1 - drain)
    hole = c.w * 0.42
    c.water("deep", level * 1.06, 6, 0.7, 2.0)
    for i, (px, k, off) in enumerate([(0.12, 4, 1.0), (0.62, 3.4, 2.6), (0.74, 4.6, 4.1), (0.3, 8, 0.0)]):
        drop = spring(phase(t, 0.08 + 0.03 * i, 0.24 + 0.03 * i))
        x = px * c.w + (hole - px * c.w) * 0.35 * drain + 10 * sin(c.s * 1.1 + off) * u * (1 - drain)
        wet = min(1.0, level / (24 * u))
        sink = 2.2 * k * u * wet  # it floats with its belly under water, and sits on the floor without
        foot = c.h - c.surface(x, level, 5) * wet + sink - 3 * u - (1 - drop) * 300 * u
        dry = drain > 0.97
        c.blob("shadow", x, c.h - 3 * u, 12 * k * u, 3 * k * u, 0.8 * (1 - wet) * drop)
        c.stand("crossduck" if dry else "duck", x, foot, k * u, drop, sy=1 + 0.05 * sin(c.s * 3 + off) * wet)
        if dry and i == 3:  # it has something to say. It is a rubber duck, so it does not
            for d in range(min(3, int(phase(t, 0.84, 0.97) * 4))):
                c.put("foam", x + (62 + 16 * d) * u, foot - 64 * u, 8 * u, 8 * u)
    c.water("water", level * 0.9, 5, 1.0)
    if 0.02 < drain < 0.98:  # the whirl over the plughole
        for i in range(30):
            q = (c.s * 0.8 + i / 30) % 1
            r, a = (1 - q) * 120 * u, i * 0.9 + c.s * 5
            c.put("foam", hole + r * sin(a), c.h - level * 0.55 + r * 0.22 * sin(a + 1.57), 12 * u * (1 - q) + 3 * u, 2 * u, 0.8 * q)


def papers(c):
    """The chat as paperwork: sheets rain onto a swaying pile next to the auditor, then get swept away."""
    u, t = c.u, c.t
    k, x = 5 * u, max(60 * u, c.w - 560 * u)
    gone, count = phase(t, 0.7, 0.92), 26
    c.blob("shadow", x + 6 * u, c.h - 3 * u, 110 * u, 18 * u, 0.9 * (1 - gone) * phase(t, 0, 0.1))
    for i in range(count):
        land = phase(t, 0.02 + i * 0.022, 0.09 + i * 0.022)
        if land > 0:
            lean = sin(c.s * 2.3) * (i / count) ** 1.6 * 34 * u * phase(t, 0.2, 0.55)
            # The top goes first, and one clean sheet stays: the new chat.
            fly = ease(phase(gone, 0.4 * (1 - i / count), 0.6 + 0.4 * (1 - i / count))) if i else 0
            c.stand("paper", x + ((i * 7) % 5 - 2) * 3 * u + lean + (1 - land) * 40 * sin(i) * u - fly * (c.w * 0.5 + i * 20 * u),
                    c.h - i * 2.4 * k - (1 - land * land) * 320 * u - fly * (60 + 9 * i) * u, k, min(1.0, land * 3) * (1 - fly))


DRAW = {ADVICE: papers, "tree": forest, "lake": lake, "glacier": glacier, "squirrel": squirrel, "bear": bear, "duck": duck}


def duration(text):
    return max(PLAY_S + 1.5, 3.0 + len(text) / 13)


def typed(text, s):
    """How many characters the auditor has said after s seconds."""
    return max(0, min(len(text), int((s - 1.0) * 38)))


def ops(scene, s, w, h, u, text="", tier=1, mode="gentle", bubble=(0, 0), glass=False):
    """Everything on screen s seconds in, back to front: (sprite, x, y, width, height, alpha).
    "bubble" is the speech bubble, which the renderer draws at the size it was given; "lens:dx:dy" (only
    with glass) is a patch of the window behind, shifted by that many pixels."""
    c = Scene(min(1.0, s / PLAY_S), w, h, u, glass)
    c.s = s  # waves and smoke keep moving after the scene has played out
    DRAW[scene](c)
    up = spring(phase(s, 0.35, 0.95)) * (1 - ease(phase(s, duration(text) - 0.6, duration(text))))
    k = 7 * u
    said = typed(text, s)
    talking = 0 < said < len(text) and int(s * 9) % 2
    look = "talk" if talking else "blink" if s % 2.9 < 0.13 else "calm"
    fx, tall = w - 78 * u, 13 * k
    c.blob("shadow", fx, h - 2 * u, 20 * k, 5 * k, 0.9 * up)
    c.stand(f"face:{mode}-{tier}-{look}", fx, h + tall * (1 - up) + 1.5 * u * sin(s * 2.2) + 2 * u, k)
    pop = spring(phase(s, 0.85, 1.15)) * up
    bw, bh = bubble
    if pop > 0.5:
        c.put("bubble", fx - 58 * u - bw, h - tall * 0.72 - bh / 2 + (1 - pop) * 30 * u, bw, bh, min(1.0, pop))
    return c.behind + c.ops


# ---------------------------------------------------------------- the speech bubble, same on every system
def wrap(text, width, limit):
    """Break text into lines of at most `limit` pixels; width(s) measures. Done once for the whole
    line, so words do not jump while they are typed."""
    lines = [""]
    for word in text.split():
        longer = (lines[-1] + " " + word).strip()
        if lines[-1] and width(longer) > limit:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def paper(w, h, u):
    """The empty bubble as BGRA bytes: dark, bordered, with stepped corners and a tail to the right."""
    p = max(2, int(3 * u))
    fill, edge, none = b"\x33\x23\x1d\xff", b"\xa8\xe7\xff\xff", b"\0\0\0\0"
    body, rows = w - 3 * p, []
    for y in range(h):
        step = min(y, h - 1 - y) // p
        cut = {0: 2 * p, 1: p}.get(step, 0)
        if step == 0:
            row = none * cut + edge * (body - 2 * cut) + none * cut
        else:
            row = none * cut + edge * p + fill * (body - 2 * (cut + p)) + edge * p + none * cut
        off = min(3, abs(y - h // 2) // p)
        rows.append(row + edge * ((3 - off) * p) + none * (off * p))
    return b"".join(rows)


# ---------------------------------------------------------------- which window (Windows)
def claude_windows(windows, processes):
    """The Claude app's windows, front to back. The class tells them from a console that runs the Claude Code
    command, also called claude.exe."""
    return [w for w in windows if processes.get(w[1], (0, ""))[1].lower() == "claude.exe" and w[3].startswith("Chrome_WidgetWin")]


def pick_window(windows, processes, pid, folder=None):
    """The window that process `pid` works in, or None. windows: (handle, pid, title, class), front to
    back; processes: {pid: (parent pid, exe name)}. The nearest parent process with a window wins, and
    `folder` (the project's name) in the title picks between the windows of one process.

    Git Bash can cut that chain: a bash started from another bash hangs off a process that has already
    ended. The Claude app says in the environment that it is the host, so its window is then found by name."""
    def exe(p):
        return processes.get(p, (0, ""))[1].lower()

    chain = []
    while pid in processes and pid not in chain:
        chain.append(pid)
        pid = processes[pid][0]
    # Explorer starts most apps, but its windows are the desktop and folders, never a host.
    found = [(chain.index(w[1]), w) for w in windows if w[1] in chain and exe(w[1]) != "explorer.exe"]
    if not found and os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop":
        found = [(0, w) for w in claude_windows(windows, processes)]
    if not found:
        return None
    return min(found, key=lambda f: (f[0], not (folder and folder in f[1][2])))[1][0]


# ---------------------------------------------------------------- playing it
def play(text, tier, mode, scene, hwnd, wait=WAIT_S, current=lambda: True, glass=False):
    """Play over window hwnd; raises if it cannot, and the caller falls back. `current` turns false
    when a newer pop-up starts: old ones must not pile up while the user is away."""
    if sys.platform == "darwin":
        from .quartz import Overlay
    else:
        from .gdi import Overlay
    end = time.monotonic() + wait
    overlay = Overlay(hwnd, HEIGHT)
    try:
        while not overlay.in_front():
            if time.monotonic() > end or not overlay.alive() or not current():
                return  # nobody came back: the text in the chat is enough
            time.sleep(0.5)
        overlay.fit()
        overlay.say(text)
        glass = glass and overlay.look_through()
        t0, total = time.perf_counter(), duration(text)
        while True:
            s = time.perf_counter() - t0
            if s >= total or not overlay.alive():
                return
            overlay.fit()
            fade = min(1.0, s / 0.4, (total - s) / 0.6)
            overlay.draw(ops(scene, s, overlay.w, overlay.h, overlay.u, text, tier, mode, overlay.bubble, glass),
                         typed(text, s), fade)
            time.sleep(max(0.0, 1 / FPS - (time.perf_counter() - t0 - s)))
    finally:
        overlay.close()
