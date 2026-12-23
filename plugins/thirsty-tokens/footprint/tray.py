"""The companion's icon in the Windows notification area, drawn with ctypes. See watch.py."""
import ctypes
import os
from ctypes import wintypes as wt

from . import cli, popup, watch
from .gdi import LRESULT, Bitmap, declare, gdi32, kernel32, user32

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WM_DESTROY, WM_CLOSE, WM_TIMER, WM_APP = 0x02, 0x10, 0x113, 0x8000
WM_LBUTTONUP, WM_RBUTTONUP = 0x202, 0x205
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
MF_GRAYED, MF_CHECKED, MF_SEPARATOR, MF_POPUP = 0x1, 0x8, 0x800, 0x10
REPORT, SCENE, EVIL, MUTE, QUIT = 1, 2, 3, 4, 5  # menu choices; 0 is "closed without one"
ON_APP = 10  # and 11, 12... for screen 1, 2...


class WindowClass(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("proc", WNDPROC), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                ("instance", wt.HINSTANCE), ("icon", wt.HICON), ("cursor", wt.HANDLE), ("background", wt.HBRUSH),
                ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]


class IconInfo(ctypes.Structure):
    _fields_ = [("is_icon", wt.BOOL), ("x", wt.DWORD), ("y", wt.DWORD), ("mask", wt.HBITMAP), ("colour", wt.HBITMAP)]


class NotifyIconData(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("hwnd", wt.HWND), ("id", wt.UINT), ("flags", wt.UINT), ("message", wt.UINT),
                ("icon", wt.HICON), ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("state_mask", wt.DWORD),
                ("info", wt.WCHAR * 256), ("version", wt.UINT), ("info_title", wt.WCHAR * 64),
                ("info_flags", wt.DWORD), ("guid", ctypes.c_ubyte * 16), ("balloon", wt.HICON)]


for lib, func, result, *args in [
    (kernel32, "CreateMutexW", wt.HANDLE, wt.LPVOID, wt.BOOL, wt.LPCWSTR),
    (kernel32, "OpenMutexW", wt.HANDLE, wt.DWORD, wt.BOOL, wt.LPCWSTR),
    (kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR),
    (user32, "RegisterClassW", wt.ATOM, ctypes.POINTER(WindowClass)),
    (user32, "UnregisterClassW", wt.BOOL, wt.LPCWSTR, wt.HINSTANCE),
    (user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM),
    (user32, "FindWindowW", wt.HWND, wt.LPCWSTR, wt.LPCWSTR),
    (user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM),
    (user32, "PostQuitMessage", None, ctypes.c_int),
    (user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT),
    (user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR),
    (user32, "SetTimer", ctypes.c_size_t, wt.HWND, ctypes.c_size_t, wt.UINT, wt.LPVOID),
    (user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int),
    (user32, "CreateIconIndirect", wt.HICON, ctypes.POINTER(IconInfo)),
    (user32, "DestroyIcon", wt.BOOL, wt.HICON),
    (user32, "CreatePopupMenu", wt.HMENU),
    (user32, "AppendMenuW", wt.BOOL, wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR),
    (user32, "TrackPopupMenu", ctypes.c_int, wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND,
     wt.LPVOID),
    (user32, "DestroyMenu", wt.BOOL, wt.HMENU),
    (user32, "SetForegroundWindow", wt.BOOL, wt.HWND),
    (gdi32, "CreateBitmap", wt.HBITMAP, ctypes.c_int, ctypes.c_int, wt.UINT, wt.UINT, wt.LPVOID),
    (shell32, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ctypes.POINTER(NotifyIconData)),
]:
    declare(lib, func, result, *args)


def locked(name):
    """Windows drops the lock with the process that holds it, so a crash cannot leave it behind."""
    handle = kernel32.OpenMutexW(0x100000, False, "Local\\" + name)
    if handle:
        kernel32.CloseHandle(handle)
    return bool(handle)


def stop(name):
    hwnd = user32.FindWindowW(name, None)
    return bool(hwnd and user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


def cut(text, units):
    """Windows counts UTF-16 units, and an emoji takes two."""
    return text.encode("utf-16-le")[:units * 2].decode("utf-16-le", "ignore")


def face_icon(tier, mode):
    size = user32.GetSystemMetrics(49) or 16  # the small icon size at this screen scale
    rows, pal = popup.face_rows(tier, mode), popup.face_pal(tier, mode)
    h, w = len(rows), len(rows[0])
    data = bytearray()
    for y in range(size):
        for x in range(size):
            # The face is taller than wide: centred, scaled by its height.
            col = int((x + 0.5 - size / 2) * h / size + w / 2)
            colour = pal.get(rows[y * h // size][col]) if 0 <= col < w else None
            data += bytes.fromhex(colour[1:])[::-1] + b"\xff" if colour else b"\0\0\0\0"
    colours, mask = Bitmap(size, size, bytes(data)), gdi32.CreateBitmap(size, size, 1, 1, None)
    # The bitmap must not be selected in a device context while the icon copies it.
    gdi32.SelectObject(colours.dc, colours.old)
    icon = user32.CreateIconIndirect(ctypes.byref(IconInfo(True, 0, 0, mask, colours.handle)))
    colours.free()
    gdi32.DeleteObject(mask)
    if not icon:
        raise OSError("no icon")
    return icon


class Tray:
    def __init__(self, state, name):
        self.state, self.name = state, name
        self.hwnd = self.icon = self.drawn = None
        self.added = self.failing = self.in_menu = self.greeted = False
        # Held until the process ends or close() is called.
        self.lock = kernel32.CreateMutexW(None, False, "Local\\" + name)
        if not self.lock or ctypes.get_last_error() == 183:  # another companion was faster
            if self.lock:
                kernel32.CloseHandle(self.lock)
            raise SystemExit
        try:  # a sharp icon on scaled screens
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            pass
        self.reborn = user32.RegisterWindowMessageW("TaskbarCreated")
        self.proc = WNDPROC(self.on_message)  # kept: Windows calls it as long as the window lives
        self.instance = kernel32.GetModuleHandleW(None)
        user32.RegisterClassW(ctypes.byref(WindowClass(proc=self.proc, instance=self.instance, name=name)))
        # A hidden top-level window: a message-only one is not told when the taskbar restarts.
        self.hwnd = user32.CreateWindowExW(0x80, name, "Thirsty Tokens", 0x80000000, 0, 0, 0, 0, None, None,
                                           self.instance, None)
        if not self.hwnd:
            raise OSError("no window")

    def data(self):
        d = NotifyIconData(hwnd=self.hwnd, id=1, flags=0x1 | 0x2 | 0x4, message=WM_APP, icon=self.icon)
        d.size = ctypes.sizeof(d)
        d.tip = cut("Thirsty Tokens\n" + (self.state.text or "Counting…"), 127)
        return d

    def show(self):
        look = (self.state.tier, self.state.mode)
        old = None
        if look != self.drawn:
            old, self.icon, self.drawn = self.icon, face_icon(*look), look
        d = ctypes.byref(self.data())
        # Adding fails while the taskbar is still starting; the next look tries again.
        self.added = bool(self.added and shell32.Shell_NotifyIconW(NIM_MODIFY, d)) or bool(
            shell32.Shell_NotifyIconW(NIM_ADD, d))
        if old:
            user32.DestroyIcon(old)
        if self.added and not self.greeted:
            self.greeted = self.greet()

    def greet(self):
        """Point at the icon once per start: Windows hides new ones behind the arrow."""
        d = self.data()
        d.flags |= 0x10
        d.info_flags = 0x4  # with the auditor's face
        d.info_title = "The auditor is on duty"
        d.info = ("Click the face for today's numbers. It may be behind the ^ arrow near the clock: to keep it in view, "
                  "drag it from there to beside the clock, next to the Wi-Fi and volume icons.")
        return bool(shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(d)))

    def tick(self):
        if not os.path.isdir(watch.ROOT):  # the plugin was removed under us
            user32.DestroyWindow(self.hwnd)
            return
        line = self.state.look()
        self.show()
        if line:
            self.state.play(line)

    def menu(self):
        menu = user32.CreatePopupMenu()
        s, screens = self.state, user32.CreatePopupMenu()
        now = cli.read_config()["screen"]
        user32.AppendMenuW(screens, MF_CHECKED if now == "app" else 0, ON_APP, "The app I work in, such as Claude")
        for i, label in enumerate(popup.screen_names(popup.from_gdi("screens") or []), 1):
            user32.AppendMenuW(screens, MF_CHECKED if now == i else 0, ON_APP + i, label)
        for flags, choice, label in [
            (MF_GRAYED, 0, s.text or "Counting…"),
            (MF_SEPARATOR, 0, None),
            (0, REPORT, "Open the 30-day report"),
            (0, SCENE, "Play a scene"),
            (MF_POPUP, screens, "Scenes play on"),
            (MF_SEPARATOR, 0, None),
            (MF_CHECKED if s.mode == "evil" else 0, EVIL, "Evil mode"),
            (MF_CHECKED if s.muted else 0, MUTE, "Muted" if s.muted else "Mute for today"),
            (MF_SEPARATOR, 0, None),
            (0, QUIT, "Quit"),
        ]:
            user32.AppendMenuW(menu, flags, choice, label)
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        user32.SetForegroundWindow(self.hwnd)  # or a click elsewhere would not close the menu
        choice = user32.TrackPopupMenu(menu, 0x100 | 0x2, p.x, p.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)
        self.choose(choice)

    def choose(self, choice):
        s = self.state
        if choice == REPORT:
            cli.cmd_report(["--open"])
        elif choice == SCENE:
            s.play("Preview: the auditor has notes, and now a desk by the clock.")
        elif choice == EVIL:
            cli.cmd_mode(["gentle" if s.mode == "evil" else "evil"])
        elif choice == MUTE:
            cli.cmd_unmute([]) if s.muted else cli.cmd_mute([])
        elif choice == QUIT:
            user32.DestroyWindow(self.hwnd)
            return
        elif choice >= ON_APP:
            cli.cmd_screen(["app" if choice == ON_APP else str(choice - ON_APP)])
        if choice:
            self.tick()
        if choice >= ON_APP:  # shows which screen that is
            s.play("Preview: the auditor will report from here.")

    def on_message(self, hwnd, message, wparam, lparam):
        try:
            if message == WM_DESTROY:
                if self.added:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.data()))
                user32.PostQuitMessage(0)
                return 0
            if message == WM_TIMER:
                self.tick()
                self.failing = False
                return 0
            if message == WM_APP and lparam in (WM_LBUTTONUP, WM_RBUTTONUP):
                if not self.in_menu:
                    self.in_menu = True
                    try:
                        self.menu()
                    finally:
                        self.in_menu = False
                return 0
            if message == self.reborn:
                self.added = False
                self.show()
                return 0
        except Exception:  # keep running, and log a repeated failure once
            if not self.failing:
                cli.log_error()
            self.failing = True
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def run(self):
        user32.PostMessageW(self.hwnd, WM_TIMER, 1, 0)  # the first look, now
        user32.SetTimer(self.hwnd, 1, watch.EVERY_S * 1000, None)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(msg))
        self.close()

    def close(self):
        if self.icon:
            user32.DestroyIcon(self.icon)
        user32.UnregisterClassW(self.name, self.instance)
        kernel32.CloseHandle(self.lock)
        self.icon = self.lock = None
