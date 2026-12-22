#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Win32 window discovery, DPI-aware fixed geometry calculation, and window positioning adapter.
"""

from pathlib import Path
import threading
import time
from typing import Callable, List, Optional, Tuple

from md2html.adapters.os_win32.notifications import APP_AUMID, APP_DISPLAY_NAME
from md2html.adapters.storage.logger import log_debug
from md2html.core.services.lifecycle_service import AppLifecycleState

FIXED_WINDOW_WIDTH = 840
FIXED_WINDOW_HEIGHT = 590
MIN_WINDOW_WIDTH = 640
MIN_WINDOW_HEIGHT = 480
DEFAULT_DPI = 96.0


def _resolve_default_app_dir() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent


def _is_app_window_title(title: str) -> bool:
    """Returns True when a native window title belongs to the Markdown to HTML desktop window."""
    return (
        "Markdown to HTML" in title
        and "Visual Studio Code" not in title
        and "Sublime" not in title
        and "Antigravity" not in title
    )


def _apply_native_window_identity(hwnd: int, app_dir: Optional[Path] = None) -> bool:
    """
    Applies the native application icon (WM_SETICON) and Windows Shell property store
    metadata (AppUserModel.ID, RelaunchCommand, RelaunchDisplayNameResource, RelaunchIconResource)
    to the Chromium --app HWND so taskbar/Alt+Tab/pinning behave like a native desktop app.
    """
    if not hwnd:
        return False
    resolved_dir = Path(app_dir) if app_dir is not None else _resolve_default_app_dir()
    ico_path = resolved_dir / "assets" / "app_icon.ico"
    launcher_exe = resolved_dir / "MarkdownToHTML.exe"
    if not ico_path.is_file():
        return False

    applied = False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010

        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HICON
        user32.SendMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = wintypes.LPARAM

        sm_w = user32.GetSystemMetrics(49) or 16
        sm_h = user32.GetSystemMetrics(50) or 16
        lg_w = user32.GetSystemMetrics(11) or 32
        lg_h = user32.GetSystemMetrics(12) or 32

        ico_str = str(ico_path.resolve())
        h_small = user32.LoadImageW(None, ico_str, IMAGE_ICON, sm_w, sm_h, LR_LOADFROMFILE)
        h_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, lg_w, lg_h, LR_LOADFROMFILE)
        if h_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, int(h_small))
            applied = True
        if h_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, int(h_big))
            applied = True
    except Exception as e:
        log_debug(f"Aviso aplicando WM_SETICON a ventana nativa: {e}")

    try:
        import ctypes
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _PROPERTYKEY(ctypes.Structure):
            _fields_ = [
                ("fmtid", _GUID),
                ("pid", wintypes.DWORD),
            ]

        class _PROPVARIANT_UNION(ctypes.Union):
            _fields_ = [("pwszVal", wintypes.LPWSTR), ("pad", ctypes.c_ulonglong * 2)]

        class _PROPVARIANT(ctypes.Structure):
            _fields_ = [
                ("vt", wintypes.USHORT),
                ("wReserved1", wintypes.USHORT),
                ("wReserved2", wintypes.USHORT),
                ("wReserved3", wintypes.USHORT),
                ("data", _PROPVARIANT_UNION),
            ]

        VT_LPWSTR = 31

        # {9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}
        fmtid_app = _GUID(
            0x9F4C2855,
            0x9F79,
            0x4B39,
            (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3),
        )
        # IID_IPropertyStore: {886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}
        iid_prop_store = _GUID(
            0x886D8EEB,
            0x8CF2,
            0x4446,
            (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99),
        )

        pkey_aumid = _PROPERTYKEY(fmtid_app, 5)
        pkey_relaunch_cmd = _PROPERTYKEY(fmtid_app, 2)
        pkey_relaunch_icon = _PROPERTYKEY(fmtid_app, 3)
        pkey_relaunch_name = _PROPERTYKEY(fmtid_app, 4)

        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long

        pstore = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(
            hwnd, ctypes.byref(iid_prop_store), ctypes.byref(pstore)
        )
        if hr == 0 and pstore.value:
            vtbl = ctypes.cast(
                ctypes.cast(pstore, ctypes.POINTER(ctypes.c_void_p)).contents,
                ctypes.POINTER(ctypes.c_void_p),
            )
            # IPropertyStore vtable: 0=QI, 1=AddRef, 2=Release, 3=GetCount, 4=GetAt, 5=GetValue, 6=SetValue, 7=Commit
            set_value_fn = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                ctypes.POINTER(_PROPERTYKEY),
                ctypes.POINTER(_PROPVARIANT),
            )(vtbl[6])
            commit_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
            release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[2])

            def _set_str(pk: _PROPERTYKEY, val: str) -> None:
                pv = _PROPVARIANT()
                pv.vt = VT_LPWSTR
                pv.data.pwszVal = val
                set_value_fn(pstore, ctypes.byref(pk), ctypes.byref(pv))

            try:
                _set_str(pkey_aumid, APP_AUMID)
                _set_str(pkey_relaunch_name, APP_DISPLAY_NAME)
                icon_src = (
                    f"{launcher_exe.resolve()},0"
                    if launcher_exe.is_file()
                    else f"{ico_path.resolve()},0"
                )
                _set_str(pkey_relaunch_icon, icon_src)
                if launcher_exe.is_file():
                    _set_str(pkey_relaunch_cmd, f'"{launcher_exe.resolve()}"')
                commit_fn(pstore)
                applied = True
            finally:
                release_fn(pstore)
    except Exception as e:
        log_debug(f"Aviso aplicando AppUserModelID a ventana nativa: {e}")

    return applied


def _ensure_dpi_awareness() -> None:
    """Enables Per-Monitor DPI awareness on Windows so physical and logical coordinates stay consistent."""
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass


def _get_dpi_scale_for_monitor(hmon: int) -> float:
    """Resolves the effective DPI scale factor (e.g. 1.0, 1.25, 1.5) for a monitor handle."""
    try:
        import ctypes
        from ctypes import wintypes

        dpi_x = wintypes.UINT(0)
        dpi_y = wintypes.UINT(0)
        res = ctypes.windll.shcore.GetDpiForMonitor(
            hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
        if res == 0 and dpi_x.value > 0:
            return dpi_x.value / DEFAULT_DPI
    except Exception:
        pass
    return 1.0


def _get_dpi_scale_for_hwnd(hwnd: int) -> float:
    """Resolves the DPI scale factor for a specific native window handle."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        get_dpi = getattr(user32, "GetDpiForWindow", None)
        if get_dpi is not None:
            dpi = get_dpi(hwnd)
            if dpi and dpi > 0:
                return float(dpi) / DEFAULT_DPI

        hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if hmon:
            return _get_dpi_scale_for_monitor(hmon)
    except Exception:
        pass
    return 1.0


def _get_monitor_work_area(hmon: int) -> Optional[Tuple[int, int, int, int]]:
    """Returns (left, top, right, bottom) of the monitor work area in physical pixels."""
    try:
        import ctypes
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
            return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        pass
    return None


def _get_primary_work_area_logical() -> Tuple[int, int, int, int]:
    """
    Queries the primary monitor work area in logical DIP pixels.
    Returns (width, height, origin_x, origin_y).
    """
    _ensure_dpi_awareness()
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hmon = user32.MonitorFromPoint(wintypes.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
        scale = _get_dpi_scale_for_monitor(hmon) if hmon else 1.0
        work = _get_monitor_work_area(hmon) if hmon else None
        if work is not None:
            left, top, right, bottom = work
            phys_w = max(1, right - left)
            phys_h = max(1, bottom - top)
            return (
                max(1, int(round(phys_w / scale))),
                max(1, int(round(phys_h / scale))),
                int(round(left / scale)),
                int(round(top / scale)),
            )

        phys_w = int(user32.GetSystemMetrics(0))
        phys_h = int(user32.GetSystemMetrics(1))
        if phys_w > 0 and phys_h > 0:
            return (
                max(1, int(round(phys_w / scale))),
                max(1, int(round(phys_h / scale))),
                0,
                0,
            )
    except Exception:
        pass
    return 1920, 1080, 0, 0


def find_app_hwnds() -> List[int]:
    """Enumerates active Windows top-level HWNDs matching the application title."""
    results: List[int] = []
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindow(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    val = buff.value.strip()
                    if _is_app_window_title(val):
                        results.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    except Exception as e:
        log_debug(f"Aviso en find_app_hwnds: {e}")
    return results


def is_app_window_alive(
    state: AppLifecycleState,
    find_hwnds_fn: Callable[[], List[int]] = find_app_hwnds,
) -> Optional[bool]:
    """
    Checks whether the native application window still exists in the OS.
    Returns True if alive, False if previously detected and now closed, or None if unknown.
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32

        if state.tracked_app_hwnds:
            alive = {h for h in state.tracked_app_hwnds if user32.IsWindow(h)}
            state.tracked_app_hwnds = alive
            if state.tracked_app_hwnds:
                state.initial_window_detected = True
                return True

        found = find_hwnds_fn()
        if found:
            state.tracked_app_hwnds.update(found)
            state.initial_window_detected = True
            return True

        if state.initial_window_detected:
            return False
        return None
    except Exception:
        return None


def get_fixed_window_geometry(
    screen_w: Optional[int] = None,
    screen_h: Optional[int] = None,
) -> Tuple[int, int, int, int]:
    """
    Calculates consistent fixed logical DIP window dimensions (840x590) and centered
    coordinates across all monitor sizes and DPI scalings, clamping safely only if the
    available logical work area is smaller than the fixed window size.
    """
    origin_x = 0
    origin_y = 0

    if screen_w is None or screen_h is None or screen_w == 0 or screen_h == 0:
        screen_w, screen_h, origin_x, origin_y = _get_primary_work_area_logical()
    else:
        try:
            screen_w = int(screen_w)
            screen_h = int(screen_h)
        except Exception:
            screen_w, screen_h = 1920, 1080
        if screen_w <= 0 or screen_h <= 0:
            screen_w, screen_h = 1920, 1080

    target_w = min(FIXED_WINDOW_WIDTH, max(MIN_WINDOW_WIDTH, screen_w - 24))
    target_h = min(FIXED_WINDOW_HEIGHT, max(MIN_WINDOW_HEIGHT, screen_h - 48))

    pos_x = origin_x + max(0, (screen_w - target_w) // 2)
    pos_y = origin_y + max(0, (screen_h - target_h) // 2)
    return target_w, target_h, pos_x, pos_y


def get_dynamic_window_geometry(
    screen_w: Optional[int] = None,
    screen_h: Optional[int] = None,
) -> Tuple[int, int, int, int]:
    """Backward-compatible alias returning the uniform fixed logical window geometry."""
    return get_fixed_window_geometry(screen_w, screen_h)


def find_and_adjust_app_window(
    state: AppLifecycleState,
    target_w: int,
    target_h: int,
    pos_x: Optional[int] = None,
    pos_y: Optional[int] = None,
    retries: int = 25,
) -> bool:
    """
    Locates the Chromium app window and adjusts its native physical size and centered
    position via Win32 SetWindowPos, scaling logical DIP dimensions by the window's DPI.
    """
    _ensure_dpi_awareness()
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        SW_RESTORE = 9
        SWP_NOZORDER = 0x0004
        SWP_SHOWWINDOW = 0x0040
        MONITOR_DEFAULTTONEAREST = 2

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        for _ in range(retries):
            found_hwnds: List[int] = []

            def enum_cb(hwnd: int, _lparam: int) -> bool:
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buff = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buff, length + 1)
                        if _is_app_window_title(buff.value.strip()):
                            found_hwnds.append(hwnd)
                return True

            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)

            if found_hwnds:
                state.tracked_app_hwnds.update(found_hwnds)
                state.initial_window_detected = True
                for hwnd in found_hwnds:
                    user32.ShowWindow(hwnd, SW_RESTORE)

                    scale = _get_dpi_scale_for_hwnd(hwnd)
                    phys_w = int(round(target_w * scale))
                    phys_h = int(round(target_h * scale))

                    hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
                    work = _get_monitor_work_area(hmon) if hmon else None
                    if work is not None:
                        work_left, work_top, work_right, work_bottom = work
                        work_w = max(1, work_right - work_left)
                        work_h = max(1, work_bottom - work_top)
                        phys_w = min(phys_w, max(int(round(MIN_WINDOW_WIDTH * scale)), work_w - 16))
                        phys_h = min(phys_h, max(int(round(MIN_WINDOW_HEIGHT * scale)), work_h - 16))
                        final_x = work_left + max(0, (work_w - phys_w) // 2)
                        final_y = work_top + max(0, (work_h - phys_h) // 2)
                    else:
                        rect = wintypes.RECT()
                        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                            curr_center_x = (rect.left + rect.right) // 2
                            curr_center_y = (rect.top + rect.bottom) // 2
                            final_x = max(0, curr_center_x - (phys_w // 2))
                            final_y = max(0, curr_center_y - (phys_h // 2))
                        else:
                            final_x = pos_x if pos_x is not None else 100
                            final_y = pos_y if pos_y is not None else 80

                    user32.SetWindowPos(
                        hwnd,
                        0,
                        final_x,
                        final_y,
                        phys_w,
                        phys_h,
                        SWP_NOZORDER | SWP_SHOWWINDOW,
                    )
                    if _apply_native_window_identity(hwnd):
                        def _reapply_icon(target_hwnd: int = hwnd) -> None:
                            try:
                                if ctypes.windll.user32.IsWindow(target_hwnd):
                                    _apply_native_window_identity(target_hwnd)
                            except Exception:
                                pass

                        t = threading.Timer(1.2, _reapply_icon)
                        t.daemon = True
                        t.start()
                log_debug(
                    f"Ventana ajustada nativamente a {target_w}x{target_h} DIPs "
                    f"(escala={scale:.2f} -> {phys_w}x{phys_h} px)"
                )
                return True

            time.sleep(0.2)
    except Exception as e:
        log_debug(f"Aviso ajustando geometría de ventana: {e}")
    return False


def minimize_app_window(
    state: AppLifecycleState,
    find_hwnds_fn: Callable[[], List[int]] = find_app_hwnds,
) -> bool:
    """Minimizes the native Chromium app window via Win32 ShowWindow(SW_MINIMIZE)."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        SW_MINIMIZE = 6

        hwnds = [h for h in state.tracked_app_hwnds if user32.IsWindow(h)]
        if not hwnds:
            hwnds = find_hwnds_fn()
            if hwnds:
                state.tracked_app_hwnds.update(hwnds)
        minimized_any = False
        for hwnd in hwnds:
            if user32.IsWindow(hwnd):
                user32.ShowWindow(hwnd, SW_MINIMIZE)
                minimized_any = True
        if minimized_any:
            log_debug(f"minimize_app_window: ventana minimizada (SW_MINIMIZE) HWNDs={hwnds}")
        return minimized_any
    except Exception as e:
        log_debug(f"Aviso al minimizar ventana de app: {e}")
        return False


def close_app_window(
    state: AppLifecycleState,
    find_hwnds_fn: Callable[[], List[int]] = find_app_hwnds,
    include_discovered: bool = False,
    ensure_closed: bool = False,
) -> bool:
    """
    Closes the native Chromium app window by sending WM_CLOSE (equivalent to clicking 'X').
    When `include_discovered` is True (e.g. full quit from System Tray), merges tracked
    handles with live discovered HWNDs so minimized or untracked windows are never orphaned.
    When `ensure_closed` is True, falls back to WM_SYSCOMMAND(SC_CLOSE) if any HWND remains
    alive shortly after WM_CLOSE.
    """
    try:
        import ctypes

        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010
        WM_SYSCOMMAND = 0x0112
        SC_CLOSE = 0xF060

        hwnds: List[int] = []
        seen = set()

        for h in list(state.tracked_app_hwnds):
            if user32.IsWindow(h) and h not in seen:
                hwnds.append(h)
                seen.add(h)

        if include_discovered or not hwnds:
            for h in find_hwnds_fn():
                if h not in seen and user32.IsWindow(h):
                    hwnds.append(h)
                    seen.add(h)

        sent_hwnds: List[int] = []
        for hwnd in hwnds:
            if user32.IsWindow(hwnd):
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                sent_hwnds.append(hwnd)

        if ensure_closed and sent_hwnds:
            deadline = time.time() + 0.25
            while time.time() < deadline:
                if not any(user32.IsWindow(h) for h in sent_hwnds):
                    break
                time.sleep(0.05)

            still_alive = [h for h in sent_hwnds if user32.IsWindow(h)]
            if still_alive:
                for hwnd in still_alive:
                    user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_CLOSE, 0)
                time.sleep(0.15)
                log_debug(f"close_app_window: fallback SC_CLOSE enviado a HWNDs={still_alive}")

            state.tracked_app_hwnds.clear()
        elif sent_hwnds:
            alive_remaining = {h for h in state.tracked_app_hwnds if user32.IsWindow(h)}
            state.tracked_app_hwnds = alive_remaining

        if sent_hwnds:
            log_debug(f"close_app_window: mensaje WM_CLOSE enviado a HWNDs={sent_hwnds}")
        return bool(sent_hwnds)
    except Exception as e:
        log_debug(f"Aviso al cerrar ventana de app: {e}")
        return False
