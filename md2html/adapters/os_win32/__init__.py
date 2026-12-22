#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows OS native adapters (Win32 ctypes, single-instance mutex, clipboard, tray, and dialogs)."""

from md2html.adapters.os_win32.autostart import (
    DEFAULT_APP_RUN_NAME,
    LAUNCHER_EXE_NAME,
    RUN_REGISTRY_SUBKEY,
    build_autostart_command,
    is_autostart_enabled,
    resolve_launcher_executable,
    set_autostart_enabled,
)
from md2html.adapters.os_win32.browser_launcher import (
    DEFAULT_PORT,
    find_free_port,
    get_server_port,
    launch_desktop_window,
    open_or_restore_app_window,
)
from md2html.adapters.os_win32.clipboard import get_clipboard_text
from md2html.adapters.os_win32.dialogs import (
    choose_file_native,
    choose_folder_native,
)
from md2html.adapters.os_win32.hotkeys import (
    DEFAULT_HOTKEY_CONVERT_CLIPBOARD,
    DEFAULT_HOTKEY_OPEN_APP,
    ERROR_HOTKEY_ALREADY_REGISTERED,
    GlobalHotkeyManager,
    normalize_hotkey,
    parse_hotkey,
    validate_hotkey,
)
from md2html.adapters.os_win32.mutex import (
    SINGLE_INSTANCE_MUTEX_NAME,
    acquire_single_instance_lock,
)
from md2html.adapters.os_win32.notifications import (
    APP_AUMID,
    APP_DISPLAY_NAME,
    APP_PUBLISHER,
    APP_VERSION,
    AUMID_REGISTRY_PREFIX,
    build_toast_xml,
    ensure_aumid_registered,
    set_process_aumid,
    show_native_notification,
    show_windows_toast,
)
from md2html.adapters.os_win32.shortcut_hotkey import (
    sync_lnk_hotkeys,
    to_lnk_hotkey,
)
from md2html.adapters.os_win32.system_tray import (
    GUID,
    ID_MENU_CONVERT_CLIPBOARD,
    NIIF_LARGE_ICON,
    NIIF_NOSOUND,
    NIIF_USER,
    NOTIFYICONDATAW,
    TrayManager,
    WNDCLASSEXW,
    _UnionU,
)
from md2html.adapters.os_win32.window_manager import (
    FIXED_WINDOW_HEIGHT,
    FIXED_WINDOW_WIDTH,
    find_and_adjust_app_window,
    find_app_hwnds,
    get_dynamic_window_geometry,
    get_fixed_window_geometry,
    minimize_app_window,
    close_app_window,
    is_app_window_alive,
)

__all__ = [
    "APP_AUMID",
    "APP_DISPLAY_NAME",
    "APP_PUBLISHER",
    "APP_VERSION",
    "AUMID_REGISTRY_PREFIX",
    "DEFAULT_APP_RUN_NAME",
    "DEFAULT_HOTKEY_CONVERT_CLIPBOARD",
    "DEFAULT_HOTKEY_OPEN_APP",
    "DEFAULT_PORT",
    "ERROR_HOTKEY_ALREADY_REGISTERED",
    "FIXED_WINDOW_HEIGHT",
    "FIXED_WINDOW_WIDTH",
    "GUID",
    "GlobalHotkeyManager",
    "ID_MENU_CONVERT_CLIPBOARD",
    "LAUNCHER_EXE_NAME",
    "NIIF_LARGE_ICON",
    "NIIF_NOSOUND",
    "NIIF_USER",
    "NOTIFYICONDATAW",
    "RUN_REGISTRY_SUBKEY",
    "SINGLE_INSTANCE_MUTEX_NAME",
    "TrayManager",
    "WNDCLASSEXW",
    "_UnionU",
    "acquire_single_instance_lock",
    "build_autostart_command",
    "build_toast_xml",
    "choose_file_native",
    "choose_folder_native",
    "close_app_window",
    "ensure_aumid_registered",
    "find_and_adjust_app_window",
    "find_app_hwnds",
    "find_free_port",
    "get_clipboard_text",
    "get_dynamic_window_geometry",
    "get_fixed_window_geometry",
    "get_server_port",
    "is_app_window_alive",
    "is_autostart_enabled",
    "launch_desktop_window",
    "minimize_app_window",
    "normalize_hotkey",
    "open_or_restore_app_window",
    "parse_hotkey",
    "resolve_launcher_executable",
    "set_autostart_enabled",
    "set_process_aumid",
    "show_native_notification",
    "show_windows_toast",
    "sync_lnk_hotkeys",
    "to_lnk_hotkey",
    "validate_hotkey",
]
