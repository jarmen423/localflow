"""Native Windows System Tray icon & single-instance guard (zero dependencies).

Uses pure Win32 `ctypes` (`Shell_NotifyIconW`, `CreatePopupMenu`,
`TrackPopupMenu`) so LocalFlow runs as a real native Windows desktop app with
no extra packages (`pystray`/`pywin32` not required) and negligible memory.

On non-Windows platforms, `WindowsTrayIcon` degrades cleanly to a no-op stub
while `SingleInstanceGuard` uses `fcntl` file locking.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from .config import CONFIG_DIR, log_debug, log_info, log_warning
from .desktop_app import (
    APP_NAME,
    APP_USER_MODEL_ID,
    ensure_icon_files,
    find_gui_launcher,
    is_autostart_enabled,
    set_autostart,
)
from .pill_client import find_pill_binary

# Menu command IDs
CMD_PAUSE_TTS = 1001
CMD_STOP_TTS = 1002
CMD_COLOR_PICKER = 1003
CMD_PILL_DEMO = 1004
CMD_RECOVERY = 1005
CMD_AUTOSTART = 1006
CMD_OPEN_CONFIG_DIR = 1007
CMD_OPEN_LOG = 1008
CMD_QUIT = 1009


def set_windows_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """Register LocalFlow's AppUserModelID so Windows groups Start/tray cleanly."""
    if sys.platform != "win32":
        return
    try:
        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception as exc:
        log_debug(f"SetCurrentProcessExplicitAppUserModelID skipped: {exc}")


class SingleInstanceGuard:
    """Prevents multiple desktop LocalFlow agents from running simultaneously."""

    def __init__(self, name: str = "Local\\LocalFlowDesktopAgent") -> None:
        self._name = name
        self._win_handle: Optional[int] = None
        self._lock_file = None
        self.acquired = False

    def acquire(self) -> bool:
        if sys.platform == "win32":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool

            handle = kernel32.CreateMutexW(None, False, self._name)
            err = ctypes.get_last_error()
            if not handle:
                return True  # fail open if OS mutex call fails unexpectedly
            if err == 183:  # ERROR_ALREADY_EXISTS
                kernel32.CloseHandle(handle)
                self.acquired = False
                return False
            self._win_handle = handle
            self.acquired = True
            return True

        # POSIX fallback using flock
        try:
            import fcntl

            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            fh = open(CONFIG_DIR / "agent.lock", "w", encoding="utf-8")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fh.close()
                self.acquired = False
                return False
            fh.write(f"{os.getpid()}\n")
            fh.flush()
            self._lock_file = fh
            self.acquired = True
            return True
        except Exception:
            self.acquired = True
            return True

    def release(self) -> None:
        if sys.platform == "win32" and self._win_handle:
            try:
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.restype = ctypes.c_bool
                kernel32.CloseHandle(self._win_handle)
            except Exception:
                pass
            self._win_handle = None
        if self._lock_file is not None:
            try:
                self._lock_file.close()
            except Exception:
                pass
            self._lock_file = None
        self.acquired = False


if sys.platform == "win32":
    from ctypes import wintypes

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    WM_NULL = 0x0000
    WM_DESTROY = 0x0002
    WM_CLOSE = 0x0010
    WM_USER = 0x0400
    WM_APP = 0x8000
    WM_TRAYICON = WM_APP + 20
    WM_LBUTTONUP = 0x0202
    WM_RBUTTONUP = 0x0205
    TRAY_WINDOW_TITLE = "LocalFlowTrayHost"
    GRACEFUL_QUIT_MSG_NAME = "LocalFlow.DesktopApp.GracefulQuit"

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002

    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    NIF_INFO = 0x00000010

    NIIF_INFO = 0x00000001

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x00000010
    LR_DEFAULTSIZE = 0x00000040
    IDI_APPLICATION = 32512

    MF_STRING = 0x00000000
    MF_GRAYED = 0x00000001
    MF_DISABLED = 0x00000002
    MF_CHECKED = 0x00000008
    MF_SEPARATOR = 0x00000800

    TPM_LEFTALIGN = 0x0000
    TPM_BOTTOMALIGN = 0x0020
    TPM_RETURNCMD = 0x0100
    TPM_RIGHTBUTTON = 0x0002

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HANDLE),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    def _bind_win32_apis():
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = wintypes.ATOM
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostQuitMessage.restype = None
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.TranslateMessage.restype = wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = LRESULT
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wintypes.HICON
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL
        user32.CreatePopupMenu.argtypes = []
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.DestroyMenu.restype = wintypes.BOOL
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.AppendMenuW.restype = wintypes.BOOL
        user32.TrackPopupMenu.argtypes = [
            wintypes.HMENU,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            ctypes.c_void_p,
        ]
        user32.TrackPopupMenu.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL
        user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user32.RegisterWindowMessageW.restype = wintypes.UINT

        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        return user32, shell32, kernel32


def request_graceful_tray_shutdown() -> bool:
    """Ask a running LocalFlow Windows tray host to shut down cleanly (no ghost icon)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user32.RegisterWindowMessageW.restype = wintypes.UINT
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        hwnd = user32.FindWindowW(None, TRAY_WINDOW_TITLE)
        if hwnd:
            quit_msg = user32.RegisterWindowMessageW(GRACEFUL_QUIT_MSG_NAME)
            if quit_msg:
                return bool(user32.PostMessageW(hwnd, quit_msg, 0, 0))
    except Exception:
        pass
    return False


def _spawn_detached_tool(extra_args: list[str]) -> None:
    """Launch a windowless LocalFlow helper command detached from the tray thread."""
    exe, prefix = find_gui_launcher()
    cmd = [exe, *prefix, *extra_args]
    kwargs: dict = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "stdin": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            subprocess.CREATE_NO_WINDOW
            | subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    try:
        subprocess.Popen(cmd, **kwargs)
    except Exception as exc:
        log_warning(f"Could not launch helper {' '.join(extra_args)}: {exc}")


def _spawn_pill_demo() -> None:
    pill_bin = find_pill_binary()
    if not pill_bin:
        log_warning("localflow-pill binary not found for Pill Demo")
        return
    kwargs: dict = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "stdin": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    try:
        subprocess.Popen([str(pill_bin), "--demo"], **kwargs)
    except Exception as exc:
        log_warning(f"Could not launch localflow-pill demo: {exc}")


class WindowsTrayIcon:
    """Native Windows notification-area tray icon + context menu for LocalFlow."""

    def __init__(
        self,
        *,
        on_quit: Callable[[], None],
        on_pause_tts: Optional[Callable[[], None]] = None,
        on_stop_tts: Optional[Callable[[], None]] = None,
        on_open_recovery: Optional[Callable[[], None]] = None,
        hotkey_label: str = "Alt+L",
        tts_hotkey_label: str = "Alt+R",
    ) -> None:
        self._on_quit = on_quit
        self._on_pause_tts = on_pause_tts
        self._on_stop_tts = on_stop_tts
        self._on_open_recovery = on_open_recovery
        self._hotkey_label = hotkey_label
        self._tts_hotkey_label = tts_hotkey_label

        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._hwnd: Optional[int] = None
        self._hicon: Optional[int] = None
        self._owns_icon = False
        self._wndproc_ref = None
        self._taskbar_created_msg = 0
        self._graceful_quit_msg = 0
        self._class_name = f"LocalFlowTrayWindow_{os.getpid()}"
        self._running = False

    @property
    def active(self) -> bool:
        return self._running and self._hwnd is not None

    def start(self, wait_timeout: float = 2.0) -> bool:
        if sys.platform != "win32":
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run_message_loop,
            name="localflow-tray",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=wait_timeout)
        return self.active

    def stop(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = self._hwnd
        if hwnd:
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.PostMessageW.restype = wintypes.BOOL
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._running = False

    def _build_nid(self, hwnd: int, hicon: int) -> "NOTIFYICONDATAW":
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        nid.szTip = f"{APP_NAME} — Dictate ({self._hotkey_label}) · Read ({self._tts_hotkey_label})"[:127]
        return nid

    def _dispatch_command(self, cmd_id: int) -> None:
        if cmd_id == CMD_QUIT:
            self._on_quit()
            return

        def _worker() -> None:
            try:
                if cmd_id == CMD_PAUSE_TTS and self._on_pause_tts:
                    self._on_pause_tts()
                elif cmd_id == CMD_STOP_TTS and self._on_stop_tts:
                    self._on_stop_tts()
                elif cmd_id == CMD_COLOR_PICKER:
                    _spawn_detached_tool(["--color-picker"])
                elif cmd_id == CMD_PILL_DEMO:
                    _spawn_pill_demo()
                elif cmd_id == CMD_RECOVERY:
                    if self._on_open_recovery:
                        self._on_open_recovery()
                    else:
                        _spawn_detached_tool(["--recover"])
                elif cmd_id == CMD_AUTOSTART:
                    new_state = not is_autostart_enabled()
                    set_autostart(new_state)
                    log_info(f"Start with Windows: {'enabled' if new_state else 'disabled'}")
                elif cmd_id == CMD_OPEN_CONFIG_DIR:
                    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                    os.startfile(str(CONFIG_DIR))  # type: ignore[attr-defined]
                elif cmd_id == CMD_OPEN_LOG:
                    log_path = CONFIG_DIR / "agent.log"
                    log_path.parent.mkdir(parents=True, exist_ok=True)
                    if not log_path.exists():
                        log_path.write_text("", encoding="utf-8")
                    os.startfile(str(log_path))  # type: ignore[attr-defined]
            except Exception as exc:
                log_warning(f"Tray action failed: {exc}")

        threading.Thread(target=_worker, name="localflow-tray-action", daemon=True).start()

    def _show_context_menu(self, user32, hwnd: int) -> None:
        hmenu = user32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            header = f"{APP_NAME}  ({self._hotkey_label} · {self._tts_hotkey_label})"
            user32.AppendMenuW(hmenu, MF_STRING | MF_GRAYED | MF_DISABLED, 0, header)
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, CMD_PAUSE_TTS, "Pause / Resume Speech  (Alt+P)")
            user32.AppendMenuW(hmenu, MF_STRING, CMD_STOP_TTS, "Stop Speech  (Alt+X)")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, CMD_COLOR_PICKER, "Pill Color Picker…")
            user32.AppendMenuW(hmenu, MF_STRING, CMD_PILL_DEMO, "Preview Pill Demo")
            user32.AppendMenuW(hmenu, MF_STRING, CMD_RECOVERY, "Recovery & History Console…")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

            auto_flags = MF_STRING | (MF_CHECKED if is_autostart_enabled() else 0)
            user32.AppendMenuW(hmenu, auto_flags, CMD_AUTOSTART, "Start with Windows")
            user32.AppendMenuW(hmenu, MF_STRING, CMD_OPEN_CONFIG_DIR, "Open Config Folder")
            user32.AppendMenuW(hmenu, MF_STRING, CMD_OPEN_LOG, "Open Log File")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(hmenu, MF_STRING, CMD_QUIT, "Quit LocalFlow")

            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(
                hmenu,
                TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RETURNCMD | TPM_RIGHTBUTTON,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
            user32.PostMessageW(hwnd, WM_NULL, 0, 0)
            if cmd:
                self._dispatch_command(int(cmd))
        finally:
            user32.DestroyMenu(hmenu)

    def _run_message_loop(self) -> None:
        user32, shell32, kernel32 = _bind_win32_apis()
        hinstance = kernel32.GetModuleHandleW(None)
        self._taskbar_created_msg = user32.RegisterWindowMessageW("TaskbarCreated")
        self._graceful_quit_msg = user32.RegisterWindowMessageW(GRACEFUL_QUIT_MSG_NAME)

        icons = ensure_icon_files()
        ico_path = icons.get("ico")
        hicon = None
        if ico_path and ico_path.is_file():
            hicon = user32.LoadImageW(
                None,
                str(ico_path),
                IMAGE_ICON,
                0,
                0,
                LR_LOADFROMFILE | LR_DEFAULTSIZE,
            )
        if hicon:
            self._owns_icon = True
        else:
            hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
            self._owns_icon = False
        self._hicon = hicon

        def _wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                event = lparam & 0xFFFF
                if event in (WM_RBUTTONUP, WM_LBUTTONUP):
                    self._show_context_menu(user32, hwnd)
                    return 0
            elif self._taskbar_created_msg and msg == self._taskbar_created_msg:
                # Windows Explorer restarted — re-add our tray icon cleanly.
                nid = self._build_nid(hwnd, self._hicon)
                shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
                return 0
            elif self._graceful_quit_msg and msg == self._graceful_quit_msg:
                log_info("Graceful shutdown signal received (--stop).")
                self._on_quit()
                return 0
            elif msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                nid = self._build_nid(hwnd, self._hicon)
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(_wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.hIcon = hicon
        wc.hIconSm = hicon
        wc.lpszClassName = self._class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            log_warning(f"Tray RegisterClassExW failed (err={ctypes.get_last_error()})")
            self._ready.set()
            return

        hwnd = user32.CreateWindowExW(
            0,
            self._class_name,
            TRAY_WINDOW_TITLE,
            0,
            0,
            0,
            0,
            0,
            None,
            None,
            hinstance,
            None,
        )
        if not hwnd:
            log_warning(f"Tray CreateWindowExW failed (err={ctypes.get_last_error()})")
            user32.UnregisterClassW(self._class_name, hinstance)
            self._ready.set()
            return

        self._hwnd = hwnd
        nid = self._build_nid(hwnd, hicon)
        added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        if not added:
            log_warning(f"Shell_NotifyIconW(NIM_ADD) failed (err={ctypes.get_last_error()})")
        self._running = added
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self._running = False
        self._hwnd = None
        if self._owns_icon and self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None
        user32.UnregisterClassW(self._class_name, hinstance)
