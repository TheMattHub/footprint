"""Builds docs/banner.svg, the animated pixel-art README banner.

Usage: python tools/banner.py [output.svg]      (default: docs/banner.svg; standard library only)

The scene is drawn on a 320x120 pixel grid and written as one <path> per colour, which keeps the
file small. Animation is CSS inside the SVG, with no scripts, because GitHub shows README images
through <img>, which runs CSS animation but never scripts.
"""
import os
import random
import sys

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "docs", "banner.svg")
STATUS = "Today: \U0001F4A7 11.6 L of water \u00b7 \U0001F333 620 g CO2 \u2582\u2583\u2585\u2587 \u00b7 The glaciers are watching."

# ---------------------------------------------------------------- pixel art
W, H = 320, 120
px = [[None] * W for _ in range(H)]


def rect(x, y, w, h, c):
    for yy in range(max(0, y), min(H, y + h)):
        for xx in range(max(0, x), min(W, x + w)):
            px[yy][xx] = c


def stamp(x, y, rows, pal):
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch in pal:
                rect(x + i, y + j, 1, 1, pal[ch])


def rle(get, x0, y0, x1, y1):
    """SVG for every pixel get(x, y) gives a colour: row runs, stacked runs merged, one path per colour."""
    runs = {}  # (x, width, colour) -> list of [y, height]
    for y in range(y0, y1):
        x = x0
        while x < x1:
            c = get(x, y)
            if c is None:
                x += 1
                continue
            s = x
            while x < x1 and get(x, y) == c:
                x += 1
            col = runs.setdefault((s, x - s, c), [])
            if col and col[-1][0] + col[-1][1] == y:
                col[-1][1] += 1
            else:
                col.append([y, 1])
    paths = {}
    for (x, w, c), spans in runs.items():
        paths.setdefault(c, []).extend(f"M{x} {y}h{w}v{h}h-{w}z" for y, h in spans)
    return "".join(f'<path fill="{c}" d="{"".join(d)}"/>' for c, d in paths.items())


def sprite(rows, pal):
    w = max(len(r) for r in rows)
    rows = [r.ljust(w, ".") for r in rows]
    return rle(lambda x, y: pal.get(rows[y][x]), 0, 0, w, len(rows))


def flip(rows):
    w = max(len(r) for r in rows)
    return [r.ljust(w, ".")[::-1] for r in rows]


def ell(cx, cy, rx, ry):
    return lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1


# sky, ground, status bar
for y0, y1, c in [(0, 14, "#86cdfb"), (14, 28, "#9bd6fc"), (28, 40, "#b5e2fd"),
                  (40, 50, "#d2eefe"), (50, 58, "#ffeccf")]:
    rect(0, y0, W, y1 - y0, c)
rect(0, 58, W, 5, "#9bd96a")
rect(0, 63, W, 41, "#74c44f")
rect(0, 104, W, 16, "#161b26")
rnd = random.Random(7)
for _ in range(260):
    rect(rnd.randrange(W), rnd.randrange(64, 104), rnd.choice((1, 2)), 1, rnd.choice(("#5aaa3e", "#8fd662")))

# sun
sun = ell(166, 16, 7.4, 7.4)
core = ell(165, 15, 4, 4)
for y in range(6, 26):
    for x in range(156, 177):
        if sun(x, y):
            px[y][x] = "#fff3a8" if core(x, y) else "#ffd84a"


def mountain(cx, peak, slope, rock, shade, snow=0):
    for y in range(peak, 58):
        half = int((y - peak) * slope) + 1
        for x in range(cx - half, cx + half + 1):
            if 0 <= x < W:
                c = shade if x > cx + half * 0.25 else rock
                if y - peak < snow and not (y - peak == snow - 1 and (x // 2) % 2):
                    c = "#dbe9ff" if x > cx + half * 0.25 else "#ffffff"
                px[y][x] = c


mountain(42, 28, 1.2, "#8792b8", "#727ea6", snow=5)
mountain(152, 26, 1.1, "#8792b8", "#727ea6", snow=4)
MCX, MPK = 95, 12
mountain(MCX, MPK, 1.0, "#6b7aa3", "#56648a")


def snow_band(r0, r1):
    def get(x, y):
        d = y - MPK
        half = d + 1
        if not (r0 <= d < r1) or abs(x - MCX) > half:
            return None
        if d == r1 - 1 and (x // 2) % 2:  # jagged lower edge
            return None
        return "#dbe9ff" if x > MCX + half * 0.25 else "#ffffff"
    return rle(get, 40, MPK, 150, MPK + r1)


# lake: mud bed first, a fish skeleton on it, water is drawn later as shrinking rings
LCX, LCY = 212, 78
mud, mud_in = ell(LCX, LCY, 46, 11), ell(LCX, LCY, 44, 10)
for y in range(66, 91):
    for x in range(160, 262):
        if mud(x, y):
            px[y][x] = "#a5825a" if mud_in(x, y) else "#8a6a45"
stamp(173, 77, ["w...w.w.w..", ".wwwwwwwwkw", "w...w.w.w.."], {"w": "#f4efe2", "k": "#20304f"})
rings = [ell(LCX, LCY, 44, 10), ell(LCX, LCY, 35, 7.6), ell(LCX, LCY, 25, 5.2)]


def water(i):
    def get(x, y):
        if not rings[i](x, y) or (i < 2 and rings[i + 1](x, y)):
            return None
        if i == 2 and y in (76, 79) and (x + y) % 9 < 4:
            return "#8fd0ff"
        return "#3d9fe6" if (x + 2 * y) % 13 else "#62b6f2"
    return rle(get, 160, 66, 262, 91)


# pipe from the lake to the data centre
rect(250, 76, 6, 4, "#5d6577")
rect(254, 77, 44, 2, "#8a93a6")
rect(254, 79, 44, 1, "#5d6577")
rect(296, 58, 2, 21, "#8a93a6")
rect(298, 58, 1, 22, "#5d6577")

# data centre
rect(280, 36, 34, 22, "#aab2c2")
rect(280, 36, 34, 2, "#7c8597")
rect(310, 38, 4, 20, "#959eb0")
rect(305, 30, 5, 6, "#8a93a6")
for ry in (41, 45, 49, 53):
    rect(283, ry - 1, 25, 3, "#59627a")
    for lx in range(284, 308, 3):
        rect(lx, ry, 1, 1, "#2c7a46")
rect(286, 26, 13, 8, "#20304f")
rect(288, 34, 1, 2, "#20304f")
rect(296, 34, 1, 2, "#20304f")
stamp(288, 27, [".#.", "#.#", "###", "#.#", "#.#"], {"#": "#7dffb0"})
stamp(293, 27, ["###", ".#.", ".#.", ".#.", "###"], {"#": "#7dffb0"})

PINE = [".....g.....", "....ggg....", "....gGg....", "...ggggg...", "...gGggg...", "..ggggGgg..",
        "..gGggggg..", ".ggggggGgg.", ".gGggggggg.", "ggggGggggGg", "gggggggGggg", ".....t.....",
        ".....t.....", ".....t....."]
PINE_PAL = {"g": "#2f8f43", "G": "#1f6b30", "t": "#7a4a21"}
BURNT_PAL = {"g": "#5f6b3a", "G": "#3a3526", "t": "#4a3420"}
ROUND = ["..lll....", ".lllggg..", "lllggggg.", "llggggggg", "lggggggGg", ".gggggGGg", "..ggggGG.",
         "....tt...", "....tt...", "....tt..."]
ROUND_PAL = {"l": "#7ed36a", "g": "#4fb04a", "G": "#35873a", "t": "#7a4a21"}
for x, y in [(4, 46), (20, 53), (138, 47), (150, 55), (300, 86), (232, 50)]:
    stamp(x, y, PINE, PINE_PAL)
for x, y in [(34, 60), (118, 58), (264, 49), (8, 82)]:
    stamp(x, y, ROUND, ROUND_PAL)
stamp(60, 56, PINE, BURNT_PAL)

# flowers, kept off the lake, the junk and the puddle
keep_out = [ell(LCX, LCY, 50, 14), ell(104, 90, 34, 12), ell(190, 96, 26, 6), ell(66, 64, 10, 10),
            ell(244, 95, 24, 10), ell(28, 62, 10, 10)]
rnd = random.Random(3)
n = 0
while n < 26:
    x, y = rnd.randrange(4, W - 6), rnd.randrange(66, 99)
    if any(k(x, y) for k in keep_out) or px[y + 3][x + 1] not in ("#74c44f", "#5aaa3e", "#8fd662"):
        continue
    p = rnd.choice(("#ff6fae", "#ffffff", "#b98cff", "#ff9a3d"))
    stamp(x, y, [".p.", "pyp", ".p.", ".s."], {"p": p, "y": "#ffd21a", "s": "#3d8f38"})
    n += 1

# junk pile: tyre, leaking barrel, batteries
stamp(86, 87, [".kkkkk.", "kk...kk", "k.....k", "kk...kk", ".kkkkk."], {"k": "#2a2a33"})
stamp(99, 82, [".rrrrr.", "rRRRRRr", "rrrrrrr", "ryyyyyr", "rykykyr", "ryyyyyr", "rrrrrrr", "rRRRRRr", ".rrrrr."],
      {"r": "#b5562b", "R": "#8f3f1d", "y": "#ffd21a", "k": "#20304f"})
rect(106, 90, 6, 1, "#a6e22e")
rect(104, 91, 11, 1, "#a6e22e")
rect(106, 92, 12, 1, "#8fd11e")
# batteries big enough to read: copper cap, white "+", dark minus end
BATT = ["kgggggggg..", "kggggggwgyy", "kgggggwwwyy", "kggggggwgyy", "kgggggggg.."]
BATT_PAL = {"y": "#e0b040", "g": "#2bb24c", "k": "#1c5a2c", "w": "#ffffff"}
VBATT = ["..y..", "ggggg", "ggwgg", "gwwwg", "ggwgg", "ggggg", "kkkkk"]
for x, y in [(112, 95), (110, 86), (76, 95)]:
    stamp(x, y, BATT, BATT_PAL)
stamp(92, 92, VBATT, BATT_PAL)

# signpost: PLANET B, pointing out of the picture
TINY = {"P": ["111", "101", "111", "100", "100"], "L": ["100", "100", "100", "100", "111"],
        "A": ["010", "101", "111", "101", "101"], "N": ["1001", "1101", "1011", "1001", "1001"],
        "E": ["111", "100", "110", "100", "111"], "T": ["111", "010", "010", "010", "010"],
        "B": ["110", "101", "110", "101", "110"], ">": ["100", "110", "111", "110", "100"], " ": ["000"] * 5}
rect(232, 96, 2, 8, "#7a4a21")
rect(254, 96, 2, 8, "#7a4a21")
rect(224, 88, 40, 9, "#c99a5b")
rect(224, 96, 40, 1, "#8f6a3a")
cx = 226
for ch in "PLANET B>":
    for j, row in enumerate(TINY[ch]):
        for k, bit in enumerate(row):
            if bit == "1":
                rect(cx + k, 90 + j, 1, 1, "#3a2a18")
    cx += len(TINY[ch][0]) + 1

# petrol puddle and the can that made it
oil = ell(188, 97, 15, 3.2)
for y in range(93, 102):
    for x in range(170, 206):
        if oil(x, y):
            px[y][x] = "#241b33"
stamp(205, 90, [".rrrr.k", "rrrrrrk", "rRRrrr.", "rRRrrr.", "rrrrrr."], {"r": "#d8342c", "R": "#f2d9a0", "k": "#2a2a33"})

# title, 5x7 font at 2x
FONT = {
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
}
for shadow, col in ((1, "#ffffff"), (0, "#20304f")):
    for i, ch in enumerate("FOOTPRINT"):
        for j, row in enumerate(FONT[ch]):
            for k, bit in enumerate(row):
                if bit == "1":
                    rect(198 + i * 12 + k * 2 + shadow, 6 + j * 2 + shadow, 2, 2, col)

static = rle(lambda x, y: px[y][x], 0, 0, W, H)

# the auditor: an RPG-style dialog in the top-left sky (portrait + text box), popping up to nag
FULL = {k: v.split() for k, v in {
    "A": "010 101 111 101 101", "B": "110 101 110 101 110", "C": "011 100 100 100 011",
    "D": "110 101 101 101 110", "E": "111 100 110 100 111", "F": "111 100 110 100 100",
    "G": "011 100 101 101 011", "H": "101 101 111 101 101", "I": "111 010 010 010 111",
    "J": "001 001 001 101 010", "K": "101 101 110 101 101", "L": "100 100 100 100 111",
    "M": "10001 11011 10101 10001 10001", "N": "110 101 101 101 101", "O": "010 101 101 101 010",
    "P": "110 101 110 100 100", "Q": "010 101 101 110 011", "R": "110 101 110 101 101",
    "S": "011 100 010 001 110", "T": "111 010 010 010 010", "U": "101 101 101 101 111",
    "V": "101 101 101 101 010", "W": "10001 10001 10101 11011 10001", "X": "101 101 010 101 101",
    "Y": "101 101 010 010 010", "Z": "111 001 010 100 111", "0": "111 101 101 101 111",
    "1": "010 110 010 010 111", "2": "110 001 010 100 111", "3": "110 001 010 001 110",
    "4": "101 101 111 001 001", "5": "111 100 110 001 110", "6": "011 100 111 101 111",
    "7": "111 001 010 010 010", "8": "111 101 111 101 111", "9": "111 101 111 001 110",
    ".": "0 0 0 0 1", ",": "0 0 0 1 1", ":": "0 1 0 1 0", "!": "1 1 1 0 1", "'": "1 1 0 0 0", "-": "000 000 111 000 000",
    " ": "00 00 00 00 00",
}.items()}


def dialog(lines):
    d = {}

    def r(x, y, w, h, c):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                d[(xx, yy)] = c

    def disc(cx, cy, rad, c):
        for yy in range(int(cy - rad) - 1, int(cy + rad) + 2):
            for xx in range(int(cx - rad) - 1, int(cx + rad) + 2):
                if (xx - cx) ** 2 + (yy - cy) ** 2 <= rad * rad:
                    d[(xx, yy)] = c

    r(2, 3, 28, 28, "#20304f"); r(3, 4, 26, 26, "#f3e3c3")          # portrait frame
    r(7, 24, 18, 6, "#2c3e63"); r(13, 24, 6, 2, "#ffffff"); r(15, 25, 2, 5, "#d8342c")  # suit, collar, tie
    disc(15.5, 17, 7.5, "#d97757")                                     # face
    for gx in (12, 19):
        disc(gx, 17, 2.7, "#20304f"); disc(gx, 17, 1.6, "#ffffff"); r(gx, 17, 1, 1, "#1a1a22")
    r(14, 17, 4, 1, "#20304f")
    r(13, 21, 6, 1, "#7a3520"); r(12, 22, 1, 1, "#7a3520"); r(19, 22, 1, 1, "#7a3520")  # frown
    r(9, 8, 14, 3, "#2f8f43"); r(7, 11, 18, 1, "#1f6b30")             # green visor
    r(32, 3, 122, 28, "#20304f"); r(33, 4, 120, 26, "#ffffff")        # text box
    for i, t in enumerate(lines):
        x = 36
        assert sum(len(FULL[c][0]) + 1 for c in t) <= 116, t
        for ch in t:
            for j, row in enumerate(FULL[ch]):
                for k, bit in enumerate(row):
                    if bit == "1":
                        d[(x + k, 7 + i * 8 + j)] = "#20304f"
            x += len(FULL[ch][0]) + 1
    return rle(lambda x, y: d.get((x, y)), 0, 0, 160, 34)


says = [dialog(["MILESTONE: 200 WH TODAY.", "THE GLACIER HAS FILED", "A FORMAL COMPLAINT."]),
        dialog(["THAT PROMPT COST", "3 ESPRESSOS OF WATER.", "NOTED, IN TRIPLICATE."]),
        dialog(["A TREE NOW NEEDS 4 DAYS", "TO SOAK UP YOUR CO2.", "I HAVE TOLD THE TREE."])]

SQ = [".dd..........", "dood.....oo..", "dooo....oooo.", "dooo....okoo.", ".doo...ooooo.", ".dooooooolll.",
      "..ooooooolo..", "..oooooooo...", "...oo..oo....", "...dd..dd...."]
SQ_PAL = {"o": "#c7692b", "d": "#8a4318", "l": "#f0b27a", "k": "#1a1a22", "g": "#2bb24c", "y": "#e0b040"}
FLAME_A = ["..r..", ".ro..", ".oyo.", "royor", "oyyyo", ".oyo."]
FLAME_B = ["..r..", "..or.", ".oyo.", "royor", "oyyyo", ".oyo."]
FLAME_PAL = {"r": "#e63b1a", "o": "#ff7a1a", "y": "#ffd21a"}
NUT = [".nn.", "nddn", "nddn", ".nn."]
NUT_PAL = {"n": "#b8c0cc", "d": "#4a5060"}
BEAR = ["......w.w.", ".wwwwwwkww", "wwwwwwwwwk", "wwsssww...", "w.w..w.w.."]
BEAR_PAL = {"w": "#f6f8fb", "s": "#d5deeb", "k": "#1a1a22"}
CLOUD = ["...www....", ".wwwwwww..", "wwwwwwwwww", ".wwwwwwww."]
leds = "".join(f'<rect class="l{(i + r) % 2}" x="{284 + 3 * i}" y="{ry}" width="1" height="1" fill="#5dff9a"/>'
               for r, ry in enumerate((41, 45, 49, 53)) for i in range(8))

pixel_svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" shape-rendering="crispEdges">
<style>
.m1{{animation:m1 24s step-end infinite}}.m2{{animation:m2 24s step-end infinite}}
@keyframes m1{{0%{{opacity:1}}30%,100%{{opacity:0}}}}
@keyframes m2{{0%{{opacity:1}}62%,100%{{opacity:0}}}}
.av{{animation:av 8s linear infinite}}
@keyframes av{{0%,62%{{transform:translate(0,0);opacity:0}}63%{{transform:translate(0,0);opacity:1}}96%{{transform:translate(34px,34px);opacity:1}}100%{{transform:translate(34px,34px);opacity:0}}}}
.l0{{animation:bl 1.1s step-end infinite}}.l1{{animation:bl 1.1s step-end -.55s infinite}}
@keyframes bl{{0%{{opacity:1}}50%{{opacity:0}}}}
.st{{animation:st 4s linear infinite}}.d1{{animation-delay:-1.3s}}.d2{{animation-delay:-2.6s}}
@keyframes st{{0%{{transform:translateY(0);opacity:.9}}100%{{transform:translateY(-16px);opacity:0}}}}
.fa{{animation:bl .5s step-end infinite}}.fb{{animation:bl .5s step-end -.25s infinite}}
.fl{{animation:fl 2.4s linear infinite}}.e1{{animation-delay:-.8s}}.e2{{animation-delay:-1.6s}}
@keyframes fl{{0%{{transform:translateX(0)}}100%{{transform:translateX(40px)}}}}
.cl{{animation:cl 80s linear infinite}}.c2{{animation-duration:110s;animation-delay:-50s}}
@keyframes cl{{0%{{transform:translateX(-20px)}}100%{{transform:translateX(330px)}}}}
.run{{animation:run 16s linear infinite}}
@keyframes run{{0%{{transform:translate(-14px,87px);opacity:1}}55%{{transform:translate(180px,87px)}}60%,88%{{transform:translate(180px,90px);opacity:1}}94%,100%{{transform:translate(180px,90px);opacity:0}}}}
.hop{{animation:hop .34s step-end infinite}}.nib{{animation:hop 1.2s step-end infinite}}
@keyframes hop{{0%{{transform:translateY(0)}}50%{{transform:translateY(-2px)}}}}
.sh{{animation:bl 1.8s step-end infinite}}
.say{{opacity:0;animation:say 24s step-end -.5s infinite}}.s2{{animation-delay:7.5s}}.s3{{animation-delay:15.5s}}
@keyframes say{{0%{{opacity:0}}2%{{opacity:1}}18%,100%{{opacity:0}}}}
.sp{{animation:sp 24s step-end infinite}}@keyframes sp{{0%{{opacity:0}}35%,100%{{opacity:1}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.say.s1{{opacity:1}}}}
</style>
<clipPath id="r"><rect width="{W}" height="{H}" rx="5"/></clipPath>
<g clip-path="url(#r)">
{static}
<g>{snow_band(0, 7)}</g><g class="m2">{snow_band(7, 13)}</g><g class="m1">{snow_band(13, 19)}</g>
<g class="av" opacity="0"><rect x="103" y="22" width="5" height="3" fill="#fff"/><rect x="101" y="24" width="4" height="2" fill="#dbe9ff"/><rect x="107" y="20" width="2" height="2" fill="#fff"/></g>
<g>{water(2)}</g><g class="m2">{water(1)}</g><g class="m1">{water(0)}</g>
<g class="m2"><rect x="203" y="80" width="3" height="2" fill="#dff0ff"/><rect x="218" y="80" width="3" height="2" fill="#dff0ff"/></g>
<rect x="206" y="80" width="12" height="2" fill="#eef6ff"/><rect x="206" y="81" width="12" height="1" fill="#bcdcf5"/>
<g transform="translate(207 75)"><g class="nib">{sprite(BEAR, BEAR_PAL)}</g></g>
<rect x="250" y="76" width="6" height="2" fill="#5d6577"/>
<g class="fl"><rect x="256" y="77" width="2" height="1" fill="#8fd0ff"/></g>
<g class="fl e1"><rect x="256" y="77" width="2" height="1" fill="#8fd0ff"/></g>
<g class="fl e2"><rect x="256" y="77" width="2" height="1" fill="#8fd0ff"/></g>
{leds}
<g class="st"><rect x="306" y="27" width="3" height="2" fill="#fff"/></g>
<g class="st d1"><rect x="305" y="27" width="4" height="2" fill="#fff"/></g>
<g class="st d2"><rect x="307" y="27" width="3" height="2" fill="#fff"/></g>
<g transform="translate(63 52)"><g class="fa">{sprite(FLAME_A, FLAME_PAL)}</g><g class="fb">{sprite(FLAME_B, FLAME_PAL)}</g></g>
<g transform="translate(67 60)"><g class="fb">{sprite(FLAME_A, FLAME_PAL)}</g><g class="fa">{sprite(FLAME_B, FLAME_PAL)}</g></g>
<g class="sp"><g transform="translate(22 52)"><g class="fb">{sprite(FLAME_A, FLAME_PAL)}</g><g class="fa">{sprite(FLAME_B, FLAME_PAL)}</g></g>
<g transform="translate(26 59)"><g class="fa">{sprite(FLAME_A, FLAME_PAL)}</g><g class="fb">{sprite(FLAME_B, FLAME_PAL)}</g></g></g>
<g class="st"><rect x="65" y="49" width="2" height="2" fill="#6b6f7a"/></g>
<g class="st d1"><rect x="67" y="50" width="3" height="2" fill="#8a8e99"/></g>
<g class="st d2"><rect x="64" y="50" width="2" height="2" fill="#6b6f7a"/></g>
<g class="cl" transform="translate(0 30)">{sprite(CLOUD, {"w": "#ffffff"})}</g>
<g class="cl c2" transform="translate(0 40)">{sprite(CLOUD, {"w": "#f3faff"})}</g>
<g transform="translate(130 86)"><g class="nib">{sprite(flip(SQ), SQ_PAL)}<g transform="translate(-2 4)">{sprite(NUT, NUT_PAL)}</g></g></g>
<g class="run"><g class="hop">{sprite(SQ, SQ_PAL)}<g transform="translate(12 1)">{sprite(VBATT, BATT_PAL)}</g></g></g>
<rect x="176" y="99" width="24" height="2" fill="#241b33"/>
<g class="sh"><rect x="180" y="96" width="3" height="1" fill="#b05cff"/><rect x="192" y="98" width="4" height="1" fill="#3be0c8"/></g>
<g class="sh" style="animation-delay:-.9s"><rect x="186" y="95" width="3" height="1" fill="#ff6fae"/><rect x="178" y="98" width="2" height="1" fill="#3be0c8"/></g>
<g class="say s1">{says[0]}</g><g class="say s2">{says[1]}</g><g class="say s3">{says[2]}</g>
<text x="6" y="114.5" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="6.6" fill="#d7e0ee">{STATUS}</text>
</g></svg>'''

with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    f.write(pixel_svg)
print(f"{os.path.normpath(OUT)}: {len(pixel_svg) // 1024} KB")
