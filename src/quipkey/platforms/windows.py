"""Windows: RegisterHotKey for the global hotkey, SendInput (KEYEVENTF_UNICODE) to type,
so the clipboard is never touched."""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import threading
import time
from ctypes import wintypes

from ..meta import APP_DISPLAY_NAME, APP_ID, APP_NAME
from .base import Platform

log = logging.getLogger(APP_NAME)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
for _f in (user32.IsWindow, user32.IsIconic, user32.SetForegroundWindow, user32.BringWindowToTop):
    _f.argtypes = [wintypes.HWND]

MOD = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
WM_HOTKEY, WM_APP = 0x0312, 0x8000
HK_MAIN, HK_ESC = 1, 2
VK_ESCAPE = 0x1B
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def parse_hotkey(s: str):
    mods, vk = 0, None
    for part in s.lower().replace(" ", "").split("+"):
        if part in MOD:
            mods |= MOD[part]
        elif len(part) == 1:
            vk = ord(part.upper())
        elif part.startswith("f") and part[1:].isdigit():
            vk = 0x6F + int(part[1:])
        elif part == "space":
            vk = 0x20
        else:
            raise ValueError(f"Unsupported key in hotkey: {part}")
    if vk is None:
        raise ValueError(f"Hotkey {s!r} has no main key")
    return mods, vk


def foreground_exe() -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(h)


def _send(seq):
    arr = (INPUT * len(seq))(*[INPUT(type=1, u=_U(ki=KEYBDINPUT(vk, scan, f, 0, 0)))
                               for vk, scan, f in seq])
    return user32.SendInput(len(seq), arr, ctypes.sizeof(INPUT))


def focus_window(hwnd) -> bool:
    """Bring `hwnd` to the front. Windows only lets the app that got the last input do that,
    so borrow the foreground thread's input state while asking. True if it's in front now."""
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    me = kernel32.GetCurrentThreadId()
    fg = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(fg and fg != me and user32.AttachThreadInput(me, fg, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg, False)
    end = time.time() + 0.3
    while time.time() < end:
        if user32.GetForegroundWindow() == hwnd:
            time.sleep(0.03)  # let it settle its keyboard focus
            return True
        time.sleep(0.01)
    return False


class HotkeyThread(threading.Thread):
    """Owns RegisterHotKey + the message loop. Esc is only grabbed while recording."""

    def __init__(self, hotkey: str, events: queue.Queue, should_passthrough):
        super().__init__(daemon=True, name="hotkey")
        self.mods, self.vk = parse_hotkey(hotkey)
        self.events = events
        self.should_passthrough = should_passthrough
        self.tid = None
        self.ok = threading.Event()
        self.failed = False
        self._want, self._done, self._changed = None, threading.Event(), False

    def set_esc(self, on: bool):
        if self.tid:
            user32.PostThreadMessageW(self.tid, WM_APP + (1 if on else 2), 0, 0)

    def run(self):
        self.tid = kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, HK_MAIN, self.mods | MOD_NOREPEAT, self.vk):
            self.failed = True
            self.ok.set()
            return
        self.ok.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                if msg.wParam == HK_MAIN and self.should_passthrough():
                    self._passthrough()
                else:
                    self.events.put("toggle" if msg.wParam == HK_MAIN else "cancel")
            elif msg.message == WM_APP + 1:
                user32.RegisterHotKey(None, HK_ESC, MOD_NOREPEAT, VK_ESCAPE)
            elif msg.message == WM_APP + 2:
                user32.UnregisterHotKey(None, HK_ESC)
            elif msg.message == WM_APP + 3:
                self._apply_change()

    def change(self, combo) -> bool:
        """Switch to (mods, vk), or None to release the hotkey for now. False if taken."""
        self._want, self._done = combo, threading.Event()
        user32.PostThreadMessageW(self.tid, WM_APP + 3, 0, 0)
        self._done.wait(2)
        return self._changed

    def _apply_change(self):
        user32.UnregisterHotKey(None, HK_MAIN)
        self._changed = True
        if self._want is not None:
            mods, vk = self._want
            if user32.RegisterHotKey(None, HK_MAIN, mods | MOD_NOREPEAT, vk):
                self.mods, self.vk = mods, vk
            else:
                self._changed = False
        self._done.set()

    def _passthrough(self):
        """Re-deliver the hotkey to the focused app: drop our registration, replay the key."""
        user32.UnregisterHotKey(None, HK_MAIN)
        try:
            mod_vks = [vk for bit, vk in ((0x2, 0x11), (0x4, 0x10), (0x1, 0x12), (0x8, 0x5B))
                       if self.mods & bit]
            held = [vk for vk in mod_vks if user32.GetAsyncKeyState(vk) & 0x8000]
            press = [vk for vk in mod_vks if vk not in held]  # re-press any already released
            seq = [(vk, 0, 0) for vk in press] + [(self.vk, 0, 0), (self.vk, 0, KEYEVENTF_KEYUP)]
            seq += [(vk, 0, KEYEVENTF_KEYUP) for vk in reversed(press)]
            _send(seq)
            time.sleep(0.15)  # let the replayed key be delivered before we grab it again
        finally:
            if not user32.RegisterHotKey(None, HK_MAIN, self.mods | MOD_NOREPEAT, self.vk):
                log.error("Failed to re-register hotkey after passthrough")


# -- clipboard paste, for apps that scramble fast typing (paste_apps; Windows 11 Notepad drops and
# reorders keystrokes that arrive in a burst, and no fixed delay between them is reliably enough)
CF_UNICODETEXT, GMEM_MOVEABLE, VK_CONTROL, VK_V = 13, 0x0002, 0x11, 0x56
for _f, _args, _res in (
        (user32.OpenClipboard, [wintypes.HWND], wintypes.BOOL),
        (user32.EnumClipboardFormats, [wintypes.UINT], wintypes.UINT),
        (user32.GetClipboardData, [wintypes.UINT], wintypes.HANDLE),
        (user32.SetClipboardData, [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE),
        (user32.RegisterClipboardFormatW, [wintypes.LPCWSTR], wintypes.UINT),
        (kernel32.GlobalAlloc, [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL),
        (kernel32.GlobalSize, [wintypes.HGLOBAL], ctypes.c_size_t),
        (kernel32.GlobalLock, [wintypes.HGLOBAL], ctypes.c_void_p),
        (kernel32.GlobalUnlock, [wintypes.HGLOBAL], wintypes.BOOL),
        (kernel32.GlobalFree, [wintypes.HGLOBAL], wintypes.HGLOBAL)):
    _f.argtypes, _f.restype = _args, _res
# Formats whose data isn't plain memory (bitmaps, metafiles, palettes, owner display): skipped
# when saving; Windows makes CF_BITMAP again from the saved CF_DIB.
_HANDLE_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}


def _open_clipboard() -> bool:
    for _ in range(20):  # another app may have it open for a moment
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _global(data: bytes):
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, max(len(data), 1))
    if h:
        ctypes.memmove(kernel32.GlobalLock(h), data, len(data))
        kernel32.GlobalUnlock(h)
    return h


def _set_clipboard(items: list[tuple[int, bytes]], private: bool) -> bool:
    """Replace the clipboard with `items`. private: keep it out of clipboard history (Win+V) and
    clipboard managers."""
    if private:
        items = items + [
            (user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0"),
            (user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory"), b"\0\0\0\0")]
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        for fmt, data in items:
            h = _global(data)
            if h and not user32.SetClipboardData(fmt, h):
                kernel32.GlobalFree(h)
        return True
    finally:
        user32.CloseClipboard()


def _save_clipboard() -> list[tuple[int, bytes]] | None:
    if not _open_clipboard():
        return None
    saved = []
    try:
        name = ctypes.create_unicode_buffer(64)
        fmt = user32.EnumClipboardFormats(0)
        while fmt:
            # OLE's own formats point at a live object in the copying app: not data to restore
            ole = fmt >= 0xC000 and user32.GetClipboardFormatNameW(fmt, name, 64) and \
                name.value in ("DataObject", "Ole Private Data")
            if fmt not in _HANDLE_FORMATS and not ole:
                h = user32.GetClipboardData(fmt)
                size = kernel32.GlobalSize(h) if h else 0
                p = kernel32.GlobalLock(h) if size else None
                if p:
                    saved.append((fmt, ctypes.string_at(p, size)))
                    kernel32.GlobalUnlock(h)
            fmt = user32.EnumClipboardFormats(fmt)
    finally:
        user32.CloseClipboard()
    return saved


def paste_text(text: str) -> bool:
    """Paste `text` with Ctrl+V into the focused window, then put the clipboard back."""
    saved = _save_clipboard()
    if saved is None or not _set_clipboard(
            [(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))], private=True):
        log.warning("Couldn't open the clipboard to paste")
        return False
    for vk, flags in ((VK_CONTROL, 0), (VK_V, 0), (VK_V, KEYEVENTF_KEYUP),
                      (VK_CONTROL, KEYEVENTF_KEYUP)):
        _send([(vk, 0, flags)])
        time.sleep(0.02)  # these apps drop keys that come too fast, Ctrl+V included
    time.sleep(0.5)  # the app reads the clipboard after it handles Ctrl+V
    if saved:
        _set_clipboard(saved, private=True)  # it's in the history already, from when it was copied
    else:
        _set_clipboard([], private=False)
    return True


def wait_modifiers_released(timeout=1.5):
    end = time.time() + timeout
    while time.time() < end:
        if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            return
        time.sleep(0.02)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SHOW_EVENT = f"{APP_ID}.show"
VK_NAMES = {0x20: "space", **{0x70 + i: f"f{i + 1}" for i in range(24)}}


def _legacy_startup_link() -> str:
    # The first dev builds' installer put a shortcut in the Startup folder.
    return os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup",
                        f"{APP_DISPLAY_NAME}.lnk")


class WindowsPlatform(Platform):
    name = "windows"
    font = "Segoe UI"
    transparent_overlay = True
    has_tray = True
    can_set_hotkey = True

    def __init__(self):
        self.hk: HotkeyThread | None = None
        self._mutex = None
        self._hwnd = None

    def setup_process(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # crisp overlay on high-DPI displays
        except Exception:  # noqa: BLE001
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:  # noqa: BLE001
            pass

    def acquire_single_instance(self) -> bool:
        # The installer looks for this mutex (AppMutex) to know the app is running.
        self._mutex = kernel32.CreateMutexW(None, False, APP_ID)
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

    def start_input(self, cfg, events, can_passthrough):
        def should_passthrough():  # reads the setting each time: the settings window edits it
            apps = {a.lower() for a in cfg["passthrough_apps"]}
            return bool(apps) and can_passthrough() and foreground_exe().lower() in apps

        self.hk = HotkeyThread(cfg["hotkey"], events, should_passthrough)
        self.hk.start()
        self.hk.ok.wait(2)
        if self.hk.failed:
            self.error_box(APP_DISPLAY_NAME,
                           f"Couldn't register the {self.hotkey_label(cfg)} shortcut. Another app "
                           "is probably using it. Pick a different \"hotkey\" in the settings file.")
            raise SystemExit(1)

    def set_cancel_key(self, on):
        if self.hk:
            self.hk.set_esc(on)

    def capture_target(self):
        return user32.GetForegroundWindow()

    def type_text(self, text, target, cfg):
        if not text:
            return True
        wait_modifiers_released()
        if target:
            if not user32.IsWindow(target):
                log.warning("The window dictation started in is gone; not typing")
                return False
            if not focus_window(target):
                log.warning("Couldn't bring back the window dictation started in; not typing")
                return False
        exe = foreground_exe().lower()
        if exe and exe in (a.lower() for a in cfg.get("paste_apps") or ()):
            return paste_text(text)
        data = text.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        seq = [(0, u, f) for u in units
               for f in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
        sent = _send(seq)
        if sent != len(seq):
            log.warning("SendInput sent %d/%d (target may be elevated)", sent, len(seq))
            return False
        return True

    # -- settings window
    def set_hotkey(self, hotkey):
        if not self.hk:
            return "The shortcut isn't active"
        try:
            combo = parse_hotkey(hotkey) if hotkey else None
        except ValueError as e:
            return str(e)
        if self.hk.change(combo):
            if hotkey:
                log.info("Hotkey is now %s", hotkey)
            return None
        return (f"{self.hotkey_label({'hotkey': hotkey})} is already used by another app. "
                "Pick a different shortcut.")

    def hotkey_from_event(self, event):
        vk = event.keycode
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
            key = chr(vk).lower()
        elif vk in VK_NAMES:
            key = VK_NAMES[vk]
        else:
            return None  # a modifier on its own, or a key we can't register

        def held(*vks):
            return any(user32.GetAsyncKeyState(v) & 0x8000 for v in vks)
        mods = [name for name, vks in (("ctrl", (0x11,)), ("alt", (0x12,)), ("shift", (0x10,)),
                                       ("win", (0x5B, 0x5C))) if held(*vks)]
        if not ({"ctrl", "alt", "win"} & set(mods)) and not key.startswith("f"):
            return None  # a plain letter would fire while typing
        return "+".join(mods + [key])

    def startup_enabled(self):
        import sys
        import winreg

        if not getattr(sys, "frozen", False):
            return None  # a source checkout: nothing sensible to start
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, APP_DISPLAY_NAME)
                return True
        except OSError:
            return os.path.exists(_legacy_startup_link())

    def set_startup(self, on):
        import sys
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if on:
                winreg.SetValueEx(k, APP_DISPLAY_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
            else:
                try:
                    winreg.DeleteValue(k, APP_DISPLAY_NAME)
                except FileNotFoundError:
                    pass
        if not on and os.path.exists(_legacy_startup_link()):
            os.remove(_legacy_startup_link())
        log.info("Start at sign-in: %s", on)

    def dark_mode(self):
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False

    def style_window(self, win, dark):
        try:
            win.update_idletasks()
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            val = ctypes.c_int(1 if dark else 0)
            # DWMWA_USE_IMMERSIVE_DARK_MODE: 20 (19 on early Windows 10 builds)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                    break
        except Exception:  # noqa: BLE001
            log.debug("dark title bar failed", exc_info=True)

    def activate_window(self, win):
        win.update_idletasks()
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        if not focus_window(hwnd):
            win.lift()
        win.focus_force()

    def listen_for_show(self, events):
        h = kernel32.CreateEventW(None, False, False, SHOW_EVENT)
        if not h:
            return

        def wait():
            while kernel32.WaitForSingleObject(h, 0xFFFFFFFF) == 0:
                events.put("settings")
        threading.Thread(target=wait, daemon=True, name="show-event").start()

    def show_running_instance(self):
        h = kernel32.OpenEventW(0x2, False, SHOW_EVENT)  # EVENT_MODIFY_STATE
        if not h:
            return False
        try:
            return bool(kernel32.SetEvent(h))
        finally:
            kernel32.CloseHandle(h)

    # -- overlay: a tool window that never activates, so focus stays in the user's app
    def overlay_init(self, win):
        win.attributes("-transparentcolor", win.cget("bg"))

    def overlay_show(self, win):
        if self._hwnd is None:
            win.deiconify()
            win.update_idletasks()
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x80
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            self._hwnd = hwnd
        user32.ShowWindow(self._hwnd, 4)  # SW_SHOWNOACTIVATE
        # HWND_TOPMOST, SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE
        user32.SetWindowPos(self._hwnd, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)

    def overlay_hide(self, win):
        if self._hwnd:
            user32.ShowWindow(self._hwnd, 0)
        else:
            win.withdraw()

    def error_box(self, title, message):
        user32.MessageBoxW(None, message, title, 0x10)
