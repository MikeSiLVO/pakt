"""Tray icon for Windows on ctypes, based on infi.systray (license in NOTICE)."""

from __future__ import annotations

import sys

if sys.platform != "win32":
    raise ImportError("pakt.wintray needs Windows")

import ctypes
import logging
import threading
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from pakt.tray import MenuItem

logger = logging.getLogger(__name__)

CLASS_NAME = "PaktTray"

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_MOUSEMOVE = 0x0200
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_APP = 0x8000
WM_ICON = WM_APP + 1
WM_STOP = WM_APP + 2

NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020
TPM_NONOTIFY = 0x0080
TPM_RETURNCMD = 0x0100

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x10
SM_CXSMICON = 49
SM_CYSMICON = 50
DEFAULT_DPI = 96
PER_MONITOR_AWARE_V2 = -4
MSGFLT_ALLOW = 1
SMTO_ABORTIFHUNG = 0x0002
STOP_TIMEOUT_MS = 2000

THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
FIRST_DARK_MENU_BUILD = 18362
# uxtheme exports these two calls by number only
SET_PREFERRED_APP_MODE = 135
FLUSH_MENU_THEMES = 136
FORCE_DARK = 2
FORCE_LIGHT = 3

WNDPROC = ctypes.WINFUNCTYPE(
    wintypes.LPARAM, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    """Window class as RegisterClassW takes it."""

    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    """Tray icon as Shell_NotifyIconW takes it."""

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
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", wintypes.BYTE * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


def _raise_on_zero(result: Any, _function: Any, _arguments: Any) -> Any:
    """Raise the thread's last Windows error when a call returned zero, else pass its result on."""
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_uxtheme = ctypes.WinDLL("uxtheme")

# undeclared, ctypes cuts 64-bit handles to 32 bits
for _function, _restype, _argtypes in (
    (_kernel32.GetModuleHandleW, wintypes.HMODULE, [wintypes.LPCWSTR]),
    (_shell32.Shell_NotifyIconW, wintypes.BOOL, [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]),
    (_user32.AppendMenuW, wintypes.BOOL,
     [wintypes.HMENU, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR]),
    (_user32.ChangeWindowMessageFilterEx, wintypes.BOOL,
     [wintypes.HWND, wintypes.UINT, wintypes.DWORD, wintypes.LPVOID]),
    (_user32.CreatePopupMenu, wintypes.HMENU, []),
    (_user32.CreateWindowExW, wintypes.HWND,
     [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
      ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]),
    (_user32.DefWindowProcW, wintypes.LPARAM,
     [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
    (_user32.DestroyIcon, wintypes.BOOL, [wintypes.HICON]),
    (_user32.DestroyMenu, wintypes.BOOL, [wintypes.HMENU]),
    (_user32.DestroyWindow, wintypes.BOOL, [wintypes.HWND]),
    (_user32.DispatchMessageW, wintypes.LPARAM, [ctypes.POINTER(wintypes.MSG)]),
    (_user32.FindWindowW, wintypes.HWND, [wintypes.LPCWSTR, wintypes.LPCWSTR]),
    (_user32.GetCursorPos, wintypes.BOOL, [ctypes.POINTER(wintypes.POINT)]),
    (_user32.GetDpiForWindow, wintypes.UINT, [wintypes.HWND]),
    (_user32.GetMessageW, wintypes.BOOL,
     [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]),
    (_user32.GetSystemMetricsForDpi, ctypes.c_int, [ctypes.c_int, wintypes.UINT]),
    (_user32.LoadImageW, wintypes.HANDLE,
     [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]),
    (_user32.PostMessageW, wintypes.BOOL,
     [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
    (_user32.PostQuitMessage, None, [ctypes.c_int]),
    (_user32.RegisterClassW, wintypes.ATOM, [ctypes.POINTER(WNDCLASSW)]),
    (_user32.RegisterWindowMessageW, wintypes.UINT, [wintypes.LPCWSTR]),
    (_user32.SendMessageTimeoutW, wintypes.LPARAM,
     [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
      wintypes.LPVOID]),
    (_user32.SetForegroundWindow, wintypes.BOOL, [wintypes.HWND]),
    (_user32.SetMenuDefaultItem, wintypes.BOOL, [wintypes.HMENU, wintypes.UINT, wintypes.UINT]),
    (_user32.SetThreadDpiAwarenessContext, wintypes.HANDLE, [wintypes.HANDLE]),
    (_user32.TrackPopupMenuEx, ctypes.c_int,
     [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]),
    (_user32.UnregisterClassW, wintypes.BOOL, [wintypes.LPCWSTR, wintypes.HINSTANCE]),
):
    _function.restype = _restype
    _function.argtypes = _argtypes

for _function in (_user32.CreateWindowExW, _user32.LoadImageW, _user32.RegisterClassW):
    _function.errcheck = _raise_on_zero

TASKBAR_CREATED = _user32.RegisterWindowMessageW("TaskbarCreated")


def _follow_theme() -> None:
    """Follow the Windows app theme in menus opened next; light when unset or before 1903."""
    if sys.getwindowsversion().build < FIRST_DARK_MENU_BUILD:
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY) as key:
            light = winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    except OSError:
        light = True
    set_app_mode = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int)((SET_PREFERRED_APP_MODE, _uxtheme))
    set_app_mode(FORCE_LIGHT if light else FORCE_DARK)
    ctypes.WINFUNCTYPE(None)((FLUSH_MENU_THEMES, _uxtheme))()


class TrayIcon:
    """Tray icon asking for its tooltip at each hover and its menu at each click."""

    def __init__(self, icon_path: Path, tooltip: Callable[[], str],
                 menu: Callable[[], list[MenuItem | None]]) -> None:
        self._icon_path = icon_path
        self._tooltip = tooltip
        self._menu = menu
        self._shown_tooltip = ""
        self._hwnd: int | None = None
        self._hicon: int | None = None
        self._ready = threading.Event()
        self._error: Exception | None = None
        # held here because Windows calls it for as long as the window lives
        self._wndproc = WNDPROC(self._on_message)

    def start(self) -> None:
        """Start the icon on its own thread and wait until it is up, raising what stopped it."""
        threading.Thread(target=self._run, name="tray", daemon=True).start()
        self._ready.wait()
        if self._error:
            raise self._error

    def stop(self) -> None:
        """Stop the icon and take it off the taskbar, from any thread; waits two seconds at most."""
        _user32.SendMessageTimeoutW(self._hwnd, WM_STOP, 0, 0, SMTO_ABORTIFHUNG, STOP_TIMEOUT_MS, None)

    def notify(self, message: str, title: str) -> None:
        """Notify the user with a Windows notification from the icon."""
        data = self._data(NIF_INFO)
        data.szInfo = message
        data.szInfoTitle = title
        _shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data))

    def _run(self) -> None:
        """Run the icon's window until it is destroyed, or keep the error that stopped its setup."""
        instance = _kernel32.GetModuleHandleW(None)
        try:
            self._create_window(instance)
            self._show()
        except Exception as e:
            self._error = e
            return
        finally:
            self._ready.set()
        message = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            _user32.DispatchMessageW(ctypes.byref(message))
        _user32.UnregisterClassW(CLASS_NAME, instance)

    def _create_window(self, instance: int) -> None:
        """Create the hidden window that receives the icon's hovers and clicks."""
        # Python declares no DPI awareness, and Windows would stretch the icon and menu
        _user32.SetThreadDpiAwarenessContext(PER_MONITOR_AWARE_V2)
        window_class = WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=instance, lpszClassName=CLASS_NAME)
        _user32.RegisterClassW(ctypes.byref(window_class))
        # a message-only window would miss the TaskbarCreated broadcast
        self._hwnd = _user32.CreateWindowExW(
            0, CLASS_NAME, CLASS_NAME, 0, 0, 0, 0, 0, None, None, instance, None)
        # Windows keeps the broadcast from an elevated process otherwise
        _user32.ChangeWindowMessageFilterEx(self._hwnd, TASKBAR_CREATED, MSGFLT_ALLOW, None)

    def _data(self, flags: int) -> NOTIFYICONDATAW:
        """Data naming this icon to the taskbar, with the flags for the fields a call fills in."""
        return NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self._hwnd, uFlags=flags)

    def _show(self) -> None:
        """Show the icon at the taskbar's scale, adding or updating it, and log a refusal."""
        dpi = _user32.GetDpiForWindow(_user32.FindWindowW("Shell_TrayWnd", None)) or DEFAULT_DPI
        width = _user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi)
        height = _user32.GetSystemMetricsForDpi(SM_CYSMICON, dpi)
        previous = self._hicon
        self._hicon = _user32.LoadImageW(
            None, str(self._icon_path), IMAGE_ICON, width, height, LR_LOADFROMFILE)
        data = self._data(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        data.uCallbackMessage = WM_ICON
        data.hIcon = self._hicon
        data.szTip = self._shown_tooltip = self._tooltip()
        if not any(_shell32.Shell_NotifyIconW(action, ctypes.byref(data)) for action in (NIM_ADD, NIM_MODIFY)):
            logger.warning("The taskbar did not take the tray icon")
        if previous:
            _user32.DestroyIcon(previous)

    def _remove(self) -> None:
        """Remove the icon from the taskbar and end the message loop."""
        _shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._data(0)))
        _user32.DestroyIcon(self._hicon)
        _user32.PostQuitMessage(0)

    def _on_message(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        """Handle a window message or pass it on to Windows; an error is logged, not raised."""
        try:
            if message == WM_ICON:
                self._on_mouse(lparam)
            elif message == TASKBAR_CREATED:
                self._show()
            elif message == WM_STOP:
                _user32.DestroyWindow(hwnd)
            elif message == WM_DESTROY:
                self._remove()
            # taskkill sends WM_CLOSE; by default it takes down the icon and leaves pakt running
            elif message != WM_CLOSE:
                return _user32.DefWindowProcW(hwnd, message, wparam, lparam)
        except Exception as e:
            logger.exception(f"The tray failed: {type(e).__name__}: {e}")
        return 0

    def _on_mouse(self, event: int) -> None:
        """Refresh the tooltip on a hover, run the first item on a left click, or open the menu."""
        if event == WM_MOUSEMOVE:
            self._refresh_tooltip()
        elif event == WM_LBUTTONUP:
            first = self._menu()[0]
            if first:
                first.action()
        elif event == WM_RBUTTONUP:
            self._open_menu()

    def _refresh_tooltip(self) -> None:
        """Refresh the tooltip if its text has changed since the taskbar last got it."""
        tooltip = self._tooltip()
        if tooltip != self._shown_tooltip:
            data = self._data(NIF_TIP)
            data.szTip = self._shown_tooltip = tooltip
            _shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data))

    def _open_menu(self) -> None:
        """Open the menu at the pointer, in the Windows app theme, and run the item picked."""
        items = self._menu()
        _follow_theme()
        menu = _user32.CreatePopupMenu()
        for number, item in enumerate(items, 1):
            if item is None:
                _user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            else:
                _user32.AppendMenuW(menu, MF_STRING, number, item.text)
        _user32.SetMenuDefaultItem(menu, 0, True)
        pointer = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pointer))
        # a click elsewhere closes the menu only while its window is in the foreground
        _user32.SetForegroundWindow(self._hwnd)
        picked = _user32.TrackPopupMenuEx(
            menu, TPM_BOTTOMALIGN | TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD,
            pointer.x, pointer.y, self._hwnd, None)
        # without a message to follow it, the next menu closes as soon as it opens
        _user32.PostMessageW(self._hwnd, WM_NULL, 0, 0)
        _user32.DestroyMenu(menu)
        item = items[picked - 1] if picked else None
        if item:
            item.action()
