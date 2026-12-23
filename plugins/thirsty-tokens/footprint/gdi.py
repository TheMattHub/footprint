"""The Windows half of the "stage" style: a click-through, see-through window drawn with GDI via ctypes.

UpdateLayeredWindow gives real per-pixel transparency, and AlphaBlend scales and blends the sprites in
native code, so a full-width animation needs neither Tk nor a graphics library.
"""
import ctypes
import os
import threading
from ctypes import wintypes as wt

from . import stage

LRESULT = ctypes.c_ssize_t
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
msimg32 = ctypes.WinDLL("msimg32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)


class BlendFunction(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD),
                ("compression", wt.DWORD), ("image", wt.DWORD), ("xppm", wt.LONG), ("yppm", wt.LONG),
                ("used", wt.DWORD), ("important", wt.DWORD), ("colours", wt.DWORD * 3)]


class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t),
                ("module", wt.DWORD), ("threads", wt.DWORD), ("parent", wt.DWORD), ("priority", wt.LONG),
                ("flags", wt.DWORD), ("exe", wt.WCHAR * 260)]


ENUM = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def declare(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args


# Handles are 64-bit: without these declarations ctypes would cut them to 32.
for lib, name, result, *args in [
    (user32, "GetForegroundWindow", wt.HWND),
    (user32, "GetDC", wt.HDC, wt.HWND),
    (user32, "ReleaseDC", ctypes.c_int, wt.HWND, wt.HDC),
    (user32, "SetWindowDisplayAffinity", wt.BOOL, wt.HWND, wt.DWORD),
    (gdi32, "BitBlt", wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HDC,
     ctypes.c_int, ctypes.c_int, wt.DWORD),
    (user32, "GetWindow", wt.HWND, wt.HWND, wt.UINT),
    (user32, "IsWindow", wt.BOOL, wt.HWND),
    (user32, "IsWindowVisible", wt.BOOL, wt.HWND),
    (user32, "IsIconic", wt.BOOL, wt.HWND),
    (user32, "GetWindowTextW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int),
    (user32, "GetClassNameW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int),
    (user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD)),
    (user32, "EnumWindows", wt.BOOL, ENUM, wt.LPARAM),
    (user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(wt.POINT)),
    (user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID),
    (user32, "DestroyWindow", wt.BOOL, wt.HWND),
    (user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT),
    (user32, "UpdateLayeredWindow", wt.BOOL, wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
     wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BlendFunction), wt.DWORD),
    (user32, "PeekMessageW", wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT),
    (user32, "DispatchMessageW", LRESULT, ctypes.POINTER(wt.MSG)),
    (user32, "DrawTextW", ctypes.c_int, wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.RECT), wt.UINT),
    (gdi32, "CreateCompatibleDC", wt.HDC, wt.HDC),
    (gdi32, "DeleteDC", wt.BOOL, wt.HDC),
    (gdi32, "CreateDIBSection", wt.HBITMAP, wt.HDC, ctypes.POINTER(BitmapInfo), wt.UINT, ctypes.POINTER(ctypes.c_void_p),
     wt.HANDLE, wt.DWORD),
    (gdi32, "SelectObject", wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ),
    (gdi32, "DeleteObject", wt.BOOL, wt.HGDIOBJ),
    (gdi32, "SetTextColor", wt.COLORREF, wt.HDC, wt.COLORREF),
    (gdi32, "SetBkMode", ctypes.c_int, wt.HDC, ctypes.c_int),
    (gdi32, "GdiFlush", wt.BOOL),
    (gdi32, "CreateFontW", wt.HFONT, *([ctypes.c_int] * 5), *([wt.DWORD] * 8), wt.LPCWSTR),
    (msimg32, "AlphaBlend", wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, BlendFunction),
    (kernel32, "CreateToolhelp32Snapshot", wt.HANDLE, wt.DWORD, wt.DWORD),
    (kernel32, "Process32FirstW", wt.BOOL, wt.HANDLE, ctypes.POINTER(ProcessEntry)),
    (kernel32, "Process32NextW", wt.BOOL, wt.HANDLE, ctypes.POINTER(ProcessEntry)),
    (kernel32, "CloseHandle", wt.BOOL, wt.HANDLE),
    (dwmapi, "DwmGetWindowAttribute", ctypes.c_long, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD),
]:
    declare(lib, name, result, *args)


# ---------------------------------------------------------------- which window
def processes():
    """{pid: (parent pid, exe name)} for every running process."""
    table = {}
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
    while ok:
        table[entry.pid] = (entry.parent, entry.exe)
        ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    kernel32.CloseHandle(snap)
    return table


def titled_windows():
    """(handle, pid, title, class) of every visible window with a title, front to back."""
    windows = []

    def look(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            title, kind = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(64)
            pid = wt.DWORD()
            if user32.GetWindowTextW(hwnd, title, 300):
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                user32.GetClassNameW(hwnd, kind, 64)
                windows.append((hwnd, pid.value, title.value, kind.value))
        return True

    user32.EnumWindows(ENUM(look), 0)
    return windows


def own_window(folder=None):
    """The window of the app, IDE or terminal this process runs in, even when another one is in front
    (stage.pick_window decides), or None."""
    return stage.pick_window(titled_windows(), processes(), os.getpid(), folder)


def host_window(folder=None):
    """own_window, else the window in front."""
    return own_window(folder) or user32.GetForegroundWindow()


def owner(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def agent_window(folder=None):
    """own_window for the companion to find again: [handle, pid], as Windows gives old handles to new windows."""
    hwnd = own_window(folder)
    return [hwnd, owner(hwnd)] if hwnd else None


def on_view(hwnd):
    return bool(hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd))


def app_window(last=None):
    """The window of the agent in use: `last` (agent_window), where one replied last, else the Claude app's, else None."""
    if last and on_view(last[0]) and owner(last[0]) == last[1]:
        return last[0]
    return next((w[0] for w in stage.claude_windows(titled_windows(), processes()) if on_view(w[0])), None)


# ---------------------------------------------------------------- which screen
class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


MONITORS = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
declare(user32, "MonitorFromWindow", wt.HANDLE, wt.HWND, wt.DWORD)
declare(user32, "GetMonitorInfoW", wt.BOOL, wt.HANDLE, ctypes.POINTER(MonitorInfo))
declare(user32, "EnumDisplayMonitors", wt.BOOL, wt.HDC, ctypes.POINTER(wt.RECT), MONITORS, wt.LPARAM)
declare(user32, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))


def sides(r):
    return [r.left, r.top, r.right, r.bottom]


def monitor(handle):
    """(is it the main one, [left, top, right, bottom] without the taskbar)"""
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        raise OSError("no monitor")
    return bool(info.flags & 1), sides(info.work)


def screens():
    """Every screen as [left, top, right, bottom]: the main one first, then from left to right. The user's
    screen numbers follow this order."""
    handles = []
    user32.EnumDisplayMonitors(None, None, MONITORS(lambda m, *_: handles.append(m) or True), 0)
    return [area for _, area in sorted((monitor(m) for m in handles), key=lambda m: (not m[0], m[1]))]


def area(anchor):
    """[left, top, right, bottom] for "screen:2", "window:<handle>" or "screen", the screen in use; the last
    also when the wanted one is gone. For the process that draws: another may count pixels differently on a
    scaled screen."""
    kind, _, n = anchor.partition(":")
    if kind == "window" and on_view(int(n)):
        r, (_, work) = wt.RECT(), monitor(user32.MonitorFromWindow(int(n), 2))
        if user32.GetWindowRect(int(n), ctypes.byref(r)):
            left, top, right, bottom = sides(r)
            seen = [max(left, work[0]), max(top, work[1]), min(right, work[2]), min(bottom, work[3])]
            if seen[2] - seen[0] >= 420 and seen[3] - seen[1] >= 310:  # room for a scene
                return seen
        return work
    if kind == "screen" and n:
        found = screens()
        if int(n) <= len(found):
            return found[int(n) - 1]
    return monitor(user32.MonitorFromWindow(user32.GetForegroundWindow(), 1))[1]


# ---------------------------------------------------------------- drawing
class Bitmap:
    """A 32-bit top-down bitmap in its own device context."""

    def __init__(self, w, h, data=None):
        self.w, self.h = w, h
        info = BitmapInfo(size=40, w=w, h=-h, planes=1, bits=32)
        self.bits = ctypes.c_void_p()
        self.dc = gdi32.CreateCompatibleDC(None)
        self.handle = gdi32.CreateDIBSection(self.dc, ctypes.byref(info), 0, ctypes.byref(self.bits), None, 0)
        if not self.handle:
            raise OSError("no bitmap")
        self.old = gdi32.SelectObject(self.dc, self.handle)
        if data:
            ctypes.memmove(self.bits, data, len(data))

    def clear(self):
        gdi32.GdiFlush()
        ctypes.memset(self.bits, 0, self.w * self.h * 4)

    def free(self):
        gdi32.SelectObject(self.dc, self.old)
        gdi32.DeleteObject(self.handle)
        gdi32.DeleteDC(self.dc)


class Glass:
    """A live copy of what is behind the overlay, for water that bends the text under it. It stays in
    memory and is never stored. One copy waits about 75 ms for the compositor (no CPU time), so a thread
    fetches it while the animation runs on."""

    def __init__(self, overlay):
        self.overlay, self.size = overlay, (overlay.w, overlay.h)
        self.front, self.spare = Bitmap(*self.size), Bitmap(*self.size)
        self.opaque = Bitmap(*self.size, b"\0\0\0\xff" * (overlay.w * overlay.h))
        self.usable = False
        self.fresh, self.stop = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self.fetch, daemon=True)
        self.thread.start()

    def fetch(self):
        screen = user32.GetDC(None)
        while not self.stop.is_set():
            if not self.fresh.is_set():
                if not gdi32.BitBlt(self.spare.dc, 0, 0, *self.size, screen, self.overlay.x, self.overlay.y, 0x00CC0020):
                    break  # e.g. the screen was locked: the water is plain see-through from here on
                # Screen pixels come without alpha; OR-ing makes them opaque without touching the colour.
                gdi32.BitBlt(self.spare.dc, 0, 0, *self.size, self.opaque.dc, 0, 0, 0x00EE0086)
                gdi32.GdiFlush()
                self.fresh.set()
            self.stop.wait(0.05)
        user32.ReleaseDC(None, screen)

    def turn(self):
        """Take the newest copy. Called between frames, so nothing is swapped while it is being read."""
        if self.fresh.is_set():
            self.front, self.spare, self.usable = self.spare, self.front, True
            self.fresh.clear()

    def lens(self, dc, x, y, w, h, dx, dy):
        if self.usable:
            sx, sy = max(0, min(self.size[0] - w, x + dx)), max(0, min(self.size[1] - h, y + dy))
            gdi32.BitBlt(dc, x, y, w, h, self.front.dc, sx, sy, 0x00CC0020)

    def free(self):
        self.stop.set()
        self.thread.join(2)
        if not self.thread.is_alive():
            for b in (self.front, self.spare, self.opaque):
                b.free()


class Overlay:
    def __init__(self, target, height):
        try:  # real pixels on scaled screens; older Windows keeps its own scaling
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            pass
        self.target, self.height = target, height
        self.hwnd = self.back = self.panel = self.font = self.glass = None
        self.sprites, self.lines, self.bubble = {}, [], (0, 0)
        self.x = self.y = self.w = self.h = 0
        name = ctypes.create_unicode_buffer(80)
        user32.GetClassNameW(target, name, 80)
        # Electron IDEs end in a status bar: stand on it instead of covering it.
        self.inset = 22 if name.value.startswith("Chrome_WidgetWin") else 0
        # Layered, click-through, never focused, not in Alt+Tab. "Static" needs no window class of our own.
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x20 | 0x8000000 | 0x80, "Static", "Thirsty Tokens", 0x80000000,
                                           0, 0, 1, 1, None, None, None, None)
        if not self.hwnd:
            raise OSError("no window")
        self.fit()

    def look_through(self):
        """Start the glass effect; False if Windows cannot leave this window out of its own copy (it
        then also stays out of screenshots and shared screens)."""
        if user32.SetWindowDisplayAffinity(self.hwnd, 0x11):
            self.glass = Glass(self)
        return bool(self.glass)

    def alive(self):
        return bool(user32.IsWindow(self.target))

    def in_front(self):
        return user32.GetForegroundWindow() == self.target and not user32.IsIconic(self.target)

    def fit(self):
        """Cover the bottom strip of the target, wherever it is now."""
        r = wt.RECT()
        # The frame the user sees; GetWindowRect includes an invisible border.
        if user32.IsIconic(self.target) or dwmapi.DwmGetWindowAttribute(self.target, 9, ctypes.byref(r), ctypes.sizeof(r)):
            return
        try:
            self.u = user32.GetDpiForWindow(wt.HWND(self.target)) / 96 or 1.0
        except AttributeError:
            self.u = 1.0
        bottom = r.bottom - int(self.inset * self.u)
        w, h = max(1, r.right - r.left), max(1, min(bottom - r.top, int(self.height * self.u)))
        self.x, self.y = r.left, bottom - h
        if (w, h) != (self.w, self.h):
            if self.back:
                self.back.free()
            self.w, self.h, self.back = w, h, Bitmap(w, h)

    def say(self, text):
        u = self.u
        self.font = gdi32.CreateFontW(-int(15 * u), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 4, 0, "Segoe UI")
        limit = min(int(340 * u), max(60, self.w - int(190 * u)))
        probe = Bitmap(1, 1)
        old = gdi32.SelectObject(probe.dc, self.font)

        def width(s):
            r = wt.RECT(0, 0, 9999, 0)
            user32.DrawTextW(probe.dc, s, -1, ctypes.byref(r), 0x400 | 0x20 | 0x800)  # measure only
            return r.right

        self.lines = stage.wrap(text, width, limit)
        wide = max(width(line) for line in self.lines)
        gdi32.SelectObject(probe.dc, old)
        probe.free()
        self.bubble = (wide + int(34 * u), int((len(self.lines) * 21 + 22) * u))
        if self.panel:
            self.panel.free()
        self.panel = Bitmap(*self.bubble)
        self.blank = stage.paper(*self.bubble, u)
        self.said = -1

    def write(self, count):
        """Draw the first `count` characters into the bubble."""
        if count == self.said:
            return
        self.said = count
        gdi32.GdiFlush()
        size = len(self.blank)
        ctypes.memmove(self.panel.bits, self.blank, size)
        old = gdi32.SelectObject(self.panel.dc, self.font)
        gdi32.SetTextColor(self.panel.dc, 0x00A8E7FF)  # 0x00bbggrr
        gdi32.SetBkMode(self.panel.dc, 1)
        for i, line in enumerate(self.lines):
            part, count = line[:max(0, count)], count - len(line) - 1
            r = wt.RECT(int(13 * self.u), int((11 + 21 * i) * self.u), self.panel.w, self.panel.h)
            user32.DrawTextW(self.panel.dc, part, -1, ctypes.byref(r), 0x20 | 0x100 | 0x800)
        gdi32.SelectObject(self.panel.dc, old)
        gdi32.GdiFlush()
        # GDI text clears the alpha byte; put the bubble's own alpha back.
        buf = (ctypes.c_ubyte * size).from_address(self.panel.bits.value)
        data = bytearray(buf)
        data[3::4] = self.blank[3::4]
        ctypes.memmove(self.panel.bits, bytes(data), size)

    def hovered(self, x, y, w, h):
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return x <= p.x - self.x < x + w and y <= p.y - self.y < y + h

    def paint(self, ops, count):
        """Compose one frame in memory."""
        self.back.clear()
        self.write(count)
        glass = self.glass if self.glass and self.glass.size == (self.w, self.h) else None
        if glass:
            glass.turn()
        for name, x, y, w, h, alpha in ops:
            if name.startswith("lens:"):
                if glass:
                    dx, dy = name[5:].split(":")
                    glass.lens(self.back.dc, x, y, w, h, int(dx), int(dy))
                continue
            if name == "bubble":
                src = self.panel
                if self.hovered(x, y, w, h):
                    alpha *= 0.15  # point at it to read what is underneath
            else:
                src = self.sprites.get(name)
                if src is None:
                    src = self.sprites[name] = Bitmap(*stage.pixels(name))
            msimg32.AlphaBlend(self.back.dc, x, y, w, h, src.dc, 0, 0, src.w, src.h, BlendFunction(0, 0, int(alpha * 255), 1))

    def draw(self, ops, count, fade):
        self.paint(ops, count)
        msg = wt.MSG()
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(msg))
        shown = 0 if user32.IsIconic(self.target) else int(255 * max(0.0, min(1.0, fade)))
        user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wt.POINT(self.x, self.y)),
                                   ctypes.byref(wt.SIZE(self.w, self.h)), self.back.dc, ctypes.byref(wt.POINT(0, 0)),
                                   0, ctypes.byref(BlendFunction(0, 0, shown, 1)), 2)
        above = user32.GetWindow(self.target, 3)
        if above != self.hwnd:  # just above the IDE, below whatever covers the IDE
            user32.SetWindowPos(self.hwnd, above, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40 | 0x200)

    def pixels(self):
        gdi32.GdiFlush()
        return ctypes.string_at(self.back.bits, self.w * self.h * 4)

    def close(self):
        if self.glass:
            self.glass.free()
            self.glass = None
        for b in [self.back, self.panel, *self.sprites.values()]:
            if b:
                b.free()
        self.back = self.panel = None
        self.sprites = {}
        if self.font:
            gdi32.DeleteObject(self.font)
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
