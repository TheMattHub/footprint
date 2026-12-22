"""Render the pop-up scenes and auditor faces: animated PNGs into vscode/media for the VS Code extension,
animated SVGs into plugins/thirsty-tokens/media for the Claude app (hooks/register.js).

    python tools/scenes.py          # write the files
    python tools/scenes.py --check  # exit 1 if they are out of date

The plugin's popup.py stays the only art source; the VS Code extension just plays these files.
The manifest holds a hash of the raw pixels, not of the PNG bytes, because zlib output may differ
between builds of Python while the picture is the same.
"""
import hashlib
import json
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "plugins", "thirsty-tokens"))
from footprint import popup  # noqa: E402

MEDIA = os.path.join(ROOT, "vscode", "media")
PLUGIN_ICON = "icon-plugin.png"  # Claude's plugin directory wants 512 px or more, inside the plugin
APP_MEDIA = os.path.join(ROOT, "plugins", "thirsty-tokens", "media")
FRAMES = int(popup.PLAY_S * popup.FPS)


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png(frames, delays, transparent):
    """Palette PNG, animated when there is more than one frame. frames: rows of #rrggbb colours;
    colours in `transparent` become fully transparent; the animation plays once and stays on its last frame."""
    colours = sorted({p for f in frames for row in f for p in row})
    index = {c: i for i, c in enumerate(colours)}
    h, w = len(frames[0]), len(frames[0][0])
    out = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))]
    if len(frames) > 1:
        out.append(chunk(b"acTL", struct.pack(">II", len(frames), 1)))
    out.append(chunk(b"PLTE", b"".join(bytes.fromhex(c[1:]) for c in colours)))
    out.append(chunk(b"tRNS", bytes(0 if c in transparent else 255 for c in colours)))
    seq = 0
    for i, (f, delay) in enumerate(zip(frames, delays)):
        raw = zlib.compress(b"".join(b"\0" + bytes(index[p] for p in row) for row in f), 9)
        if len(frames) > 1:
            out.append(chunk(b"fcTL", struct.pack(">IIIIIHHBB", seq, w, h, 0, 0, delay, popup.FPS, 0, 0)))
            seq += 1
        if i == 0:
            out.append(chunk(b"IDAT", raw))
        else:
            out.append(chunk(b"fdAT", struct.pack(">I", seq) + raw))
            seq += 1
    out.append(chunk(b"IEND", b""))
    return b"".join(out)


def scene_frames(scene):
    """Float frames (no sky), consecutive repeats merged into one longer frame."""
    frames, delays = [], []
    for n in range(FRAMES + 1):
        f = popup.frame(scene, min(1.0, n / FRAMES), n, floating=True)
        if frames and f == frames[-1]:
            delays[-1] += 1
        else:
            frames.append(f)
            delays.append(1)
    return frames, delays


def face(tier, mode):
    pal = popup.face_pal(tier, mode)
    return [[pal.get(ch, popup.KEY) for ch in row] for row in popup.face_rows(tier, mode)]


def big(rows, k, size):
    """rows scaled k times, centred on a size x size square of KEY (the marketplace icon)."""
    out = [[popup.KEY] * size for _ in range(size)]
    top, left = (size - len(rows) * k) // 2, (size - len(rows[0]) * k) // 2
    for y, row in enumerate(rows):
        for x, p in enumerate(row):
            for dy in range(k):
                out[top + y * k + dy][left + x * k:left + (x + 1) * k] = [p] * k
    return out


def render():
    """{file name: (png bytes, pixel hash)} for every scene and face."""
    files = {}
    for scene in popup.SCENES + (popup.ADVICE,):
        frames, delays = scene_frames(scene)
        files[scene + ".png"] = (png(frames, delays, {popup.KEY}), digest(frames, delays))
    for tier in (1, 2, 3):
        for mode in ("gentle", "evil"):
            f = face(tier, mode)
            files[f"face-{mode}-{tier}.png"] = (png([f], [1], {popup.KEY}), digest([f], [1]))
    icon = big(face(2, "gentle"), 9, 128)
    files["icon.png"] = (png([icon], [1], {popup.KEY}), digest([icon], [1]))
    icon = big(face(2, "gentle"), 36, 512)
    files[PLUGIN_ICON] = (png([icon], [1], {popup.KEY}), digest([icon], [1]))
    return files


def target(name):
    if name == PLUGIN_ICON:
        return os.path.join(ROOT, "plugins", "thirsty-tokens", ".claude-plugin", "icon.png")
    return os.path.join(MEDIA, name)


def strokes(before, rows, skip=None):
    """The pixels of `rows` that differ from `before`, as one horizontal-stroke path per colour."""
    paths = {}
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            start = x
            while x < len(row) and row[x] == row[start] and not (before and before[y][x] == row[x]):
                x += 1
            if x == start:
                x += 1  # unchanged since the last frame
            elif row[start] != skip:
                paths.setdefault(row[start], []).append(f"M{start} {y}h{x - start}")
    return "".join(f'<path stroke="{c}" d="{"".join(d)}"/>' for c, d in sorted(paths.items()))


def svg(frames, step=2):
    """Pixel art as SVG, for the app, which draws a PNG as a still. Each layer paints only what changed
    since the one before and stays on, so frames must be opaque (or single)."""
    h, w = len(frames[0]), len(frames[0][0])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -.5 {w} {h}" shape-rendering="crispEdges">',
           strokes(None, frames[0], popup.KEY)]
    before = frames[0]
    for n in sorted({*range(step, len(frames), step), len(frames) - 1} - {0}):
        layer = strokes(before, frames[n])
        if layer:
            out.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{n / popup.FPS:.2f}s" '
                       f'fill="freeze"/>{layer}</g>')
        before = frames[n]
    return "".join(out) + "</svg>\n"


def app_files():
    """{file name: svg} for the plugin: every scene with its sky, every face."""
    files = {scene + ".svg": svg([popup.frame(scene, n / FRAMES, n) for n in range(FRAMES + 1)])
             for scene in popup.SCENES + (popup.ADVICE,)}
    for tier in (1, 2, 3):
        for mode in ("gentle", "evil"):
            files[f"face-{mode}-{tier}.svg"] = svg([face(tier, mode)])
    return files


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def digest(frames, delays):
    return hashlib.sha256(json.dumps([frames, delays]).encode()).hexdigest()[:16]


def manifest(files):
    return {"width": popup.W, "height": popup.H, "seconds": popup.PLAY_S, "hold": popup.HOLD_S,
            "by_tier": {str(k): list(v) for k, v in popup.BY_TIER.items()},
            "pixels": {name: h for name, (_, h) in sorted(files.items())}}


def main(args):
    files, app = render(), app_files()
    want = manifest(files)
    path = os.path.join(MEDIA, "scenes.json")
    if "--check" in args:
        try:
            with open(path, encoding="utf-8") as f:
                have = json.load(f)
        except OSError:
            have = None
        ok = have == want and all(os.path.exists(target(n)) for n in files)
        ok = ok and all(read(os.path.join(APP_MEDIA, n)) == text for n, text in app.items())
        print("The media folders are up to date." if ok else "The media is stale: run python tools/scenes.py")
        return 0 if ok else 1
    os.makedirs(MEDIA, exist_ok=True)
    for name, (data, _) in files.items():
        with open(target(name), "wb") as f:
            f.write(data)
    os.makedirs(APP_MEDIA, exist_ok=True)
    for name, text in app.items():
        with open(os.path.join(APP_MEDIA, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)
    with open(path, "w", encoding="utf-8", newline="") as f:
        json.dump(want, f, indent=1)
        f.write("\n")
    print(f"Wrote {len(files)} images and scenes.json to vscode/media, {len(app)} to plugins/thirsty-tokens/media.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
