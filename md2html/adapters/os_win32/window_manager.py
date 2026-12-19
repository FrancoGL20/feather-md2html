#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Win32 window discovery, DPI-aware fixed geometry calculation, and window positioning adapter.
"""

import time
from typing import Callable, List, Optional, Tuple

from md2html.adapters.storage.logger import log_debug
from md2html.core.services.lifecycle_service import AppLifecycleState

FIXED_WINDOW_WIDTH = 840
FIXED_WINDOW_HEIGHT = 590
MIN_WINDOW_WIDTH = 640
MIN_WINDOW_HEIGHT = 480
DEFAULT_DPI = 96.0


def _is_app_window_title(title: str) -> bool:
    """Returns True when a native window title belongs to the Markdown to HTML desktop window."""
    return (
        "Markdown to HTML" in title
        and "Visual Studio Code" not in title
        and "Sublime" not in title
    )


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
) -> bool:
    """Closes the native Chromium app window by sending WM_CLOSE (equivalent to clicking 'X')."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010

        hwnds = list(state.tracked_app_hwnds) if state.tracked_app_hwnds else find_hwnds_fn()
        closed_any = False
        for hwnd in hwnds:
            if user32.IsWindow(hwnd):
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                closed_any = True
        if closed_any:
            log_debug(f"close_app_window: mensaje WM_CLOSE enviado a HWNDs={hwnds}")
        return closed_any
    except Exception as e:
        log_debug(f"Aviso al cerrar ventana de app: {e}")
        return False
