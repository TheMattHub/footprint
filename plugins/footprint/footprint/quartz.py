"""The macOS half of the "stage" style: the same overlay as gdi.py, drawn with CoreGraphics via ctypes.

A borderless, click-through NSWindow holds one image per frame; CoreGraphics scales and blends the
sprites. Written without a Mac and checked on GitHub's macOS runner, so it is opt-in (`fancy stage`)
and `fancy on` keeps to the "float" style here.
"""
import ctypes
import os
import subprocess
import time
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_int, c_int32, c_int64, c_long, c_size_t, c_uint32, c_uint64, c_void_p

from . import stage

F = "/System/Library/Frameworks/{0}.framework/{0}"
objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
appkit = ctypes.CDLL(F.format("AppKit"))
cf = ctypes.CDLL(F.format("CoreFoundation"))
cg = ctypes.CDLL(F.format("CoreGraphics"))
ct = ctypes.CDLL(F.format("CoreText"))


class Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("w", c_double), ("h", c_double)]


# Pointers are 64-bit: every function needs its types, or ctypes cuts them to 32.
for lib, name, result, *args in [
    (objc, "objc_getClass", c_void_p, c_char_p),
    (objc, "sel_registerName", c_void_p, c_char_p),
    (cf, "CFRelease", None, c_void_p),
    (cf, "CFArrayGetCount", c_long, c_void_p),
    (cf, "CFArrayGetValueAtIndex", c_void_p, c_void_p, c_long),
    (cf, "CFDictionaryGetValue", c_void_p, c_void_p, c_void_p),
    (cf, "CFDictionaryCreate", c_void_p, c_void_p, POINTER(c_void_p), POINTER(c_void_p), c_long, c_void_p, c_void_p),
    (cf, "CFNumberGetValue", c_bool, c_void_p, c_long, c_void_p),
    (cf, "CFStringCreateWithCString", c_void_p, c_void_p, c_char_p, c_uint32),
    (cf, "CFAttributedStringCreate", c_void_p, c_void_p, c_void_p, c_void_p),
    (cf, "CFRunLoopRunInMode", c_int32, c_void_p, c_double, c_bool),
    (cg, "CGWindowListCopyWindowInfo", c_void_p, c_uint32, c_uint32),
    (cg, "CGRectMakeWithDictionaryRepresentation", c_bool, c_void_p, POINTER(Rect)),
    (cg, "CGMainDisplayID", c_uint32),
    (cg, "CGDisplayBounds", Rect, c_uint32),
    (cg, "CGColorSpaceCreateDeviceRGB", c_void_p),
    (cg, "CGBitmapContextCreate", c_void_p, c_void_p, c_size_t, c_size_t, c_size_t, c_size_t, c_void_p, c_uint32),
    (cg, "CGBitmapContextCreateImage", c_void_p, c_void_p),
    (cg, "CGContextSetInterpolationQuality", None, c_void_p, c_int),
    (cg, "CGContextSetAlpha", None, c_void_p, c_double),
    (cg, "CGContextClearRect", None, c_void_p, Rect),
    (cg, "CGContextDrawImage", None, c_void_p, Rect, c_void_p),
    (cg, "CGContextSetRGBFillColor", None, c_void_p, c_double, c_double, c_double, c_double),
    (cg, "CGContextSetTextPosition", None, c_void_p, c_double, c_double),
    (cg, "CGContextFlush", None, c_void_p),
    (cg, "CGContextRelease", None, c_void_p),
    (cg, "CGImageRelease", None, c_void_p),
    (cg, "CGEventCreate", c_void_p, c_void_p),
    (cg, "CGEventGetLocation", Point, c_void_p),
    (ct, "CTFontCreateUIFontForLanguage", c_void_p, c_uint32, c_double, c_void_p),
    (ct, "CTLineCreateWithAttributedString", c_void_p, c_void_p),
    (ct, "CTLineGetTypographicBounds", c_double, c_void_p, c_void_p, c_void_p, c_void_p),
    (ct, "CTLineDraw", None, c_void_p, c_void_p),
]:
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args


def send(obj, selector, *args, result=c_void_p, types=()):
    """[obj selector:args]; types are the C types of args."""
    call = ctypes.CFUNCTYPE(result, c_void_p, c_void_p, *types)(ctypes.cast(objc.objc_msgSend, c_void_p).value)
    return call(obj, objc.sel_registerName(selector.encode()), *args)


def cls(name):
    return objc.objc_getClass(name.encode())


def constant(lib, name):
    return c_void_p.in_dll(lib, name)


# ---------------------------------------------------------------- which window
def windows(option=1 | 16, number=0):
    """[(window number, process id, Rect)] of ordinary windows on screen, front to back. This needs no
    permission; titles would, so they are not asked for."""
    info, out = cg.CGWindowListCopyWindowInfo(option, number), []
    if not info:
        return out

    def field(entry, key):
        value = c_int64(-1)
        ref = cf.CFDictionaryGetValue(entry, constant(cg, key))
        if ref:
            cf.CFNumberGetValue(ref, 4, byref(value))  # 4: 64-bit integer
        return value.value

    for i in range(cf.CFArrayGetCount(info)):
        entry, rect = cf.CFArrayGetValueAtIndex(info, i), Rect()
        bounds = cf.CFDictionaryGetValue(entry, constant(cg, "kCGWindowBounds"))
        if field(entry, "kCGWindowLayer") == 0 and bounds and cg.CGRectMakeWithDictionaryRepresentation(bounds, byref(rect)):
            out.append((field(entry, "kCGWindowNumber"), field(entry, "kCGWindowOwnerPID"), rect))
    cf.CFRelease(info)
    return out


def ancestors():
    """Process ids from this one up: the shell, the agent, the terminal or IDE that runs it."""
    table = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=5).stdout
    parent = dict(map(int, line.split()) for line in table.splitlines() if line.strip())
    chain, pid = [], os.getpid()
    while pid in parent and pid not in chain:
        chain.append(pid)
        pid = parent[pid]
    return chain


def host_window(_folder=None):
    """The front window of the IDE or terminal this process runs in, else the front window of all."""
    chain, found = ancestors(), windows()
    mine = [w for w in found if w[1] in chain and w[2].w > 300 and w[2].h > 200]
    return (mine or found or [(None,)])[0][0]


# ---------------------------------------------------------------- drawing
class Bitmap:
    """A BGRA bitmap with a CoreGraphics context on it."""

    def __init__(self, w, h, data=None):
        self.w, self.h = w, h
        self.bits = ctypes.create_string_buffer(data, w * h * 4) if data else ctypes.create_string_buffer(w * h * 4)
        space = cg.CGColorSpaceCreateDeviceRGB()
        self.dc = cg.CGBitmapContextCreate(self.bits, w, h, 8, w * 4, space, 2 | 2 << 12)  # premultiplied, little endian
        cf.CFRelease(space)
        if not self.dc:
            raise OSError("no bitmap")
        cg.CGContextSetInterpolationQuality(self.dc, 1)  # none: pixel art stays crisp

    def image(self):
        return cg.CGBitmapContextCreateImage(self.dc)

    def free(self):
        cg.CGContextRelease(self.dc)


class Overlay:
    def __init__(self, target, height):
        self.target, self.height = target, height
        self.back = self.window = self.panel_image = None
        self.sprites, self.lines, self.bubble = {}, [], (0, 0)
        self.x = self.y = self.w = self.h = 0
        self.inset, self.said, self.checked, self.front = 22, -1, 0.0, False
        self.pool = send(send(cls("NSAutoreleasePool"), "alloc"), "init")
        app = send(cls("NSApplication"), "sharedApplication")
        send(app, "setActivationPolicy:", 1, types=(c_long,), result=c_bool)  # accessory: no Dock icon, no focus
        screen = send(cls("NSScreen"), "mainScreen")
        self.scale = send(screen, "backingScaleFactor", result=c_double) if screen else 1.0
        self.u = self.scale or 1.0
        self.fit()
        if not self.w:
            raise OSError("no window to play on")
        window = send(cls("NSWindow"), "alloc")
        self.window = send(window, "initWithContentRect:styleMask:backing:defer:", self.frame(), 0, 2, False,
                           types=(Rect, c_uint64, c_uint64, c_bool))
        clear = send(cls("NSColor"), "clearColor")
        send(self.window, "setBackgroundColor:", clear, types=(c_void_p,), result=None)
        for name, value in (("setOpaque:", False), ("setHasShadow:", False), ("setIgnoresMouseEvents:", True),
                            ("setReleasedWhenClosed:", False)):
            send(self.window, name, value, types=(c_bool,), result=None)
        send(self.window, "setLevel:", 3, types=(c_long,), result=None)  # floating; hidden when the IDE is not in front
        send(self.window, "setCollectionBehavior:", 1 | 16 | 256, types=(c_uint64,), result=None)  # full-screen spaces too
        view = send(self.window, "contentView")
        send(view, "setWantsLayer:", True, types=(c_bool,), result=None)
        self.layer = send(view, "layer")

    def bounds(self):
        found = [w for w in windows(8, self.target or 0) if w[0] == self.target]
        return found[0][2] if found else None

    def alive(self):
        return self.look()[0]

    def in_front(self):
        return self.look()[1]

    def look(self):
        """(is the target still there, is it the front window), asked a few times a second: it costs
        a round trip to the window server."""
        now = time.monotonic()
        if now - self.checked > 0.25:
            self.checked = now
            listed = windows()
            self.front = bool(listed) and listed[0][0] == self.target
            self.there = self.front or bool(self.bounds())
        return self.there, self.front

    def fit(self):
        """Cover the bottom strip of the target, wherever it is now."""
        r = self.bounds()
        if not r:
            return
        tall = min(r.h - self.inset, self.height)
        w, h = max(1, int(r.w * self.scale)), max(1, int(tall * self.scale))
        self.x, self.y = r.x, r.y + r.h - self.inset - tall
        if (w, h) != (self.w, self.h):
            if self.back:
                self.back.free()
            self.w, self.h, self.back = w, h, Bitmap(w, h)

    def frame(self):
        """Position in points, counted from the bottom of the main screen as AppKit does."""
        screen = cg.CGDisplayBounds(cg.CGMainDisplayID())
        w, h = self.w / self.scale, self.h / self.scale
        return Rect(self.x, screen.h - self.y - h, w, h)

    def line(self, text):
        """One line of text for CoreText; the caller releases it."""
        raw = cf.CFStringCreateWithCString(None, text.encode("utf-8"), 0x08000100)
        keys = (c_void_p * 2)(constant(ct, "kCTFontAttributeName"),
                              constant(ct, "kCTForegroundColorFromContextAttributeName"))
        values = (c_void_p * 2)(self.font, constant(cf, "kCFBooleanTrue"))
        style = cf.CFDictionaryCreate(None, keys, values, 2,
                                      ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")),
                                      ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks")))
        styled = cf.CFAttributedStringCreate(None, raw, style)
        out = ct.CTLineCreateWithAttributedString(styled)
        for ref in (styled, style, raw):
            cf.CFRelease(ref)
        return out

    def width(self, text):
        line = self.line(text)
        wide = ct.CTLineGetTypographicBounds(line, None, None, None)
        cf.CFRelease(line)
        return wide

    def say(self, text):
        u = self.u
        self.font = ct.CTFontCreateUIFontForLanguage(3, 14 * u, None)  # 3: the system font, bold
        self.lines = stage.wrap(text, self.width, min(int(340 * u), max(60, self.w - int(190 * u))))
        wide = int(max(self.width(line) for line in self.lines)) + 1
        self.bubble = (wide + int(34 * u), int((len(self.lines) * 21 + 22) * u))
        self.blank = stage.paper(*self.bubble, u)
        self.said = -1

    def write(self, count):
        """Draw the first `count` characters into the bubble."""
        if count == self.said:
            return
        self.said = count
        panel = Bitmap(*self.bubble, self.blank)
        cg.CGContextSetRGBFillColor(panel.dc, 1.0, 0.906, 0.659, 1.0)
        for i, text in enumerate(self.lines):
            part, count = text[:max(0, count)], count - len(text) - 1
            if part:
                line = self.line(part)
                cg.CGContextSetTextPosition(panel.dc, 13 * self.u, panel.h - (11 + 21 * i + 15) * self.u)
                ct.CTLineDraw(line, panel.dc)
                cf.CFRelease(line)
        if self.panel_image:
            cg.CGImageRelease(self.panel_image)
        self.panel_image = panel.image()
        panel.free()

    def hovered(self, x, y, w, h):
        event = cg.CGEventCreate(None)
        if not event:
            return False
        p = cg.CGEventGetLocation(event)
        cf.CFRelease(event)
        px, py = (p.x - self.x) * self.scale, (p.y - self.y) * self.scale
        return x <= px < x + w and y <= py < y + h

    def look_through(self):
        return False  # copying the screen needs the user's permission on macOS: glass plays as stage

    def paint(self, ops, count):
        """Compose one frame in memory."""
        dc = self.back.dc
        cg.CGContextClearRect(dc, Rect(0, 0, self.w, self.h))
        self.write(count)
        for name, x, y, w, h, alpha in ops:
            if name == "bubble":
                src = self.panel_image
                if self.hovered(x, y, w, h):
                    alpha *= 0.15  # point at it to read what is underneath
            else:
                src = self.sprites.get(name)
                if src is None:
                    art = Bitmap(*stage.pixels(name))
                    src = self.sprites[name] = art.image()
                    art.free()
            cg.CGContextSetAlpha(dc, alpha)
            cg.CGContextDrawImage(dc, Rect(x, self.h - y - h, w, h), src)  # counted from the bottom

    def draw(self, ops, count, fade):
        self.paint(ops, count)
        pool = send(send(cls("NSAutoreleasePool"), "alloc"), "init")
        image = self.back.image()
        moves = cls("CATransaction")
        send(moves, "begin", result=None)
        send(moves, "setDisableActions:", True, types=(c_bool,), result=None)  # no cross-fade between frames
        send(self.layer, "setContents:", image, types=(c_void_p,), result=None)
        send(moves, "commit", result=None)
        cg.CGImageRelease(image)
        send(self.window, "setAlphaValue:", max(0.0, min(1.0, fade)) if self.in_front() else 0.0,
             types=(c_double,), result=None)
        send(self.window, "setFrame:display:", self.frame(), False, types=(Rect, c_bool), result=None)
        send(self.window, "orderFrontRegardless", result=None)
        cf.CFRunLoopRunInMode(constant(cf, "kCFRunLoopDefaultMode"), 0.001, False)
        send(pool, "drain", result=None)

    def pixels(self):
        cg.CGContextFlush(self.back.dc)
        return self.back.bits.raw[:self.w * self.h * 4]

    def close(self):
        if self.window:
            send(self.window, "orderOut:", None, types=(c_void_p,), result=None)
            send(self.window, "close", result=None)
            self.window = None
        for image in [self.panel_image, *self.sprites.values()]:
            if image:
                cg.CGImageRelease(image)
        self.panel_image, self.sprites = None, {}
        if self.back:
            self.back.free()
            self.back = None
