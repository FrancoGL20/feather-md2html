#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Native Windows notification helper and AppUserModelID (AUMID) registration.
Delivers notifications directly through TrayManager (Win32 Shell_NotifyIconW)
in-process with zero external subprocess invocations.
"""

from pathlib import Path
import sys
import threading
from typing import Any, Callable, Optional
from xml.sax.saxutils import escape as _xml_escape

from md2html import __version__ as _PKG_VERSION

APP_AUMID = "MarkdownToHTML.DesktopApp"
APP_DISPLAY_NAME = "Markdown to HTML"
APP_PUBLISHER = "Francisco Gutiérrez"
APP_VERSION = _PKG_VERSION

AUMID_REGISTRY_PREFIX = r"Software\Classes\AppUserModelId"

_registered_aumids: set = set()
_reg_lock = threading.Lock()


def _escape_xml(value: str, quote: bool = False) -> str:
    """Escapes XML text content and optionally double/single quotes for attributes."""
    entities = {'"': "&quot;", "'": "&apos;"} if quote else {}
    return _xml_escape(str(value or ""), entities)


def _truncate(text: str, max_len: int) -> str:
    """Truncates text gracefully with ellipsis when exceeding max_len."""
    clean = " ".join(str(text or "").split())
    if len(clean) <= max_len:
        return clean
    if max_len <= 1:
        return clean[:max_len]
    return clean[: max_len - 1].rstrip() + "…"


def set_process_aumid(aumid: str = APP_AUMID) -> bool:
    """Assigns an explicit AppUserModelID to the current Windows process."""
    if sys.platform != "win32" or not aumid:
        return False
    try:
        import ctypes

        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        hr = shell32.SetCurrentProcessExplicitAppUserModelID(aumid)
        return hr == 0
    except Exception:
        return False


def ensure_aumid_registered(
    app_dir: Optional[Path] = None,
    icon_path: Optional[Path] = None,
    aumid: str = APP_AUMID,
    display_name: str = APP_DISPLAY_NAME,
    icon_bg_color: str = "0",
    force: bool = False,
) -> bool:
    """
    Idempotently registers HKCU\\Software\\Classes\\AppUserModelId\\<aumid> so Windows
    notifications and taskbar grouping display the branded app name and custom icon.
    """
    if sys.platform != "win32" or not aumid:
        return False

    with _reg_lock:
        if not force and aumid in _registered_aumids:
            return True

        resolved_icon = Path(icon_path) if icon_path else None
        if resolved_icon is None and app_dir is not None:
            png_cand = Path(app_dir) / "assets" / "app_icon.png"
            ico_cand = Path(app_dir) / "assets" / "app_icon.ico"
            if png_cand.is_file():
                resolved_icon = png_cand
            elif ico_cand.is_file():
                resolved_icon = ico_cand

        try:
            import winreg

            subkey = f"{AUMID_REGISTRY_PREFIX}\\{aumid}"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, str(display_name))
                winreg.SetValueEx(key, "IconBackgroundColor", 0, winreg.REG_SZ, str(icon_bg_color))
                winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
                if resolved_icon is not None and resolved_icon.is_file():
                    winreg.SetValueEx(
                        key, "IconUri", 0, winreg.REG_SZ, str(resolved_icon.resolve())
                    )
            _registered_aumids.add(aumid)
            return True
        except Exception:
            return False


def build_toast_xml(
    title: str,
    message: str,
    attribution: str = "",
    launch_url: str = "",
    silent: bool = False,
) -> str:
    """Builds a clean Windows ToastGeneric XML payload with strict escaping."""
    safe_title = _escape_xml(_truncate(title, 80))
    safe_msg = _escape_xml(_truncate(message, 160))
    safe_attr = _escape_xml(_truncate(attribution, 80)) if attribution else ""

    toast_attrs = ['duration="short"']
    if launch_url and str(launch_url).strip():
        safe_launch = _escape_xml(str(launch_url).strip(), quote=True)
        toast_attrs.append('activationType="protocol"')
        toast_attrs.append(f'launch="{safe_launch}"')

    lines = [f"<toast {' '.join(toast_attrs)}>"]
    lines.append("  <visual>")
    lines.append('    <binding template="ToastGeneric">')
    lines.append(f"      <text>{safe_title}</text>")
    lines.append(f"      <text>{safe_msg}</text>")
    if safe_attr:
        lines.append(f'      <text placement="attribution">{safe_attr}</text>')
    lines.append("    </binding>")
    lines.append("  </visual>")
    if silent:
        lines.append('  <audio silent="true"/>')
    lines.append("</toast>")
    return "\n".join(lines)


def show_native_notification(
    title: str,
    message: str,
    *,
    attribution: str = "",
    launch_url: str = "",
    fallback_tray: Any = None,
    app_dir: Optional[Path] = None,
    aumid: str = APP_AUMID,
    silent: bool = False,
    async_dispatch: bool = True,
    log_callback: Optional[Callable[[str], None]] = None,
) -> bool:
    """
    Shows a branded notification directly through TrayManager (Shell_NotifyIconW).
    Runs completely in-process with zero external shell or scripting subprocesses.
    """
    del silent
    log = log_callback or (lambda _m: None)

    def _deliver() -> bool:
        if app_dir is not None:
            ensure_aumid_registered(app_dir=app_dir, aumid=aumid)

        if fallback_tray is None:
            log(f"[Notifications] Bandeja no disponible para mostrar notificación ({title}).")
            return False

        try:
            return bool(
                fallback_tray.show_balloon(
                    title=title,
                    message=message,
                    attribution=attribution,
                    launch_url=launch_url,
                )
            )
        except TypeError:
            try:
                return bool(fallback_tray.show_balloon(title=title, message=message))
            except Exception:
                return False
        except Exception as exc:
            log(f"[Notifications] Aviso mostrando notificación en bandeja: {exc}")
            return False

    if async_dispatch:
        threading.Thread(target=_deliver, daemon=True, name="NativeTrayNotify").start()
        return True
    return _deliver()
