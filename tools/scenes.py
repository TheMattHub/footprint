"""Render the pop-up scenes and auditor faces into vscode/media as animated PNGs.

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
sys.path.insert(0, os.path.join(ROOT, "plugins", "footprint"))
from footprint import popup  # noqa: E402

MEDIA = os.path.join(ROOT, "vscode", "media")
PLUGIN_ICON = "icon-plugin.png"  # Claude's plugin directory wants 512 px or more, inside the plugin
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
        return os.path.join(ROOT, "plugins", "footprint", ".claude-plugin", "icon.png")
    return os.path.join(MEDIA, name)


def digest(frames, delays):
    return hashlib.sha256(json.dumps([frames, delays]).encode()).hexdigest()[:16]


def manifest(files):
    return {"width": popup.W, "height": popup.H, "seconds": popup.PLAY_S, "hold": popup.HOLD_S,
            "by_tier": {str(k): list(v) for k, v in popup.BY_TIER.items()},
            "pixels": {name: h for name, (_, h) in sorted(files.items())}}


def main(args):
    files = render()
    want = manifest(files)
    path = os.path.join(MEDIA, "scenes.json")
    if "--check" in args:
        try:
            with open(path, encoding="utf-8") as f:
                have = json.load(f)
        except OSError:
            have = None
        ok = have == want and all(os.path.exists(target(n)) for n in files)
        print("vscode/media is up to date." if ok else "vscode/media is stale: run python tools/scenes.py")
        return 0 if ok else 1
    os.makedirs(MEDIA, exist_ok=True)
    for name, (data, _) in files.items():
        with open(target(name), "wb") as f:
            f.write(data)
    with open(path, "w", encoding="utf-8", newline="") as f:
        json.dump(want, f, indent=1)
        f.write("\n")
    print(f"Wrote {len(files)} images and scenes.json to vscode/media and the plugin folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
