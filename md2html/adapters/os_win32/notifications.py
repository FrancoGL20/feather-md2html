#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Native Windows 10/11 Toast Notifications and AppUserModelID (AUMID) registration.
Ensures notifications display the proper application name ('Markdown to HTML') and
vector icon instead of generic 'Python' with a legacy blue info balloon icon.
"""

import base64
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any, Callable, Optional
from xml.sax.saxutils import escape as _xml_escape

APP_AUMID = "MarkdownToHTML.DesktopApp"
APP_DISPLAY_NAME = "Markdown to HTML"
APP_PUBLISHER = "Francisco Gutiérrez"
APP_VERSION = "2.0.0"

AUMID_REGISTRY_PREFIX = r"Software\Classes\AppUserModelId"
CREATE_NO_WINDOW = 0x08000000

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
    Idempotently registers HKCU\\Software\\Classes\\AppUserModelId\\<aumid> so Windows 10/11
    Toast Notifications show the branded app name and custom icon (no admin rights needed).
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
    """Builds a clean Windows 10/11 ToastGeneric XML payload with strict escaping."""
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


def _build_toast_powershell_command(toast_xml: str, aumid: str) -> str:
    """Encodes the WinRT toast invocation script in UTF-16LE Base64 for safe execution."""
    xml_b64 = base64.b64encode(toast_xml.encode("utf-8")).decode("ascii")
    safe_aumid = str(aumid or APP_AUMID).replace("'", "''")
    ps_script = (
        "$ErrorActionPreference = 'Stop'; "
        "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]; "
        "[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]; "
        f"$xmlText = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{xml_b64}')); "
        "$doc = New-Object Windows.Data.Xml.Dom.XmlDocument; "
        "$doc.LoadXml($xmlText); "
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $doc; "
        "$toast.Tag = 'md2html-latest'; "
        "$toast.Group = 'md2html'; "
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{safe_aumid}').Show($toast)"
    )
    return base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")


def show_windows_toast(
    title: str,
    message: str,
    *,
    attribution: str = "",
    launch_url: str = "",
    aumid: str = APP_AUMID,
    silent: bool = False,
    app_dir: Optional[Path] = None,
    log_callback: Optional[Callable[[str], None]] = None,
) -> bool:
    """Displays a native Windows 10/11 Toast Notification via WinRT PowerShell."""
    if sys.platform != "win32":
        return False

    log = log_callback or (lambda _m: None)
    if app_dir is not None:
        ensure_aumid_registered(app_dir=app_dir, aumid=aumid)

    toast_xml = build_toast_xml(
        title=title,
        message=message,
        attribution=attribution,
        launch_url=launch_url,
        silent=silent,
    )
    encoded_cmd = _build_toast_powershell_command(toast_xml, aumid)

    try:
        res = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-EncodedCommand",
                encoded_cmd,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=8,
            creationflags=CREATE_NO_WINDOW,
        )
        if res.returncode == 0:
            log(f"[Notifications] Toast WinRT enviado ({title})")
            return True
        err = (res.stderr or "").strip()
        log(f"[Notifications] Aviso en Toast WinRT (rc={res.returncode}): {err[:240]}")
        return False
    except Exception as exc:
        log(f"[Notifications] Aviso invocando Toast WinRT: {exc}")
        return False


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
    Shows a branded Windows 10/11 Toast notification, falling back safely to the tray
    balloon (custom large icon, never blue info circle) if WinRT fails.
    """
    def _deliver() -> bool:
        ok = show_windows_toast(
            title=title,
            message=message,
            attribution=attribution,
            launch_url=launch_url,
            aumid=aumid,
            silent=silent,
            app_dir=app_dir,
            log_callback=log_callback,
        )
        if not ok and fallback_tray is not None:
            try:
                return bool(
                    fallback_tray.show_balloon(
                        title=title,
                        message=message,
                        _skip_toast=True,
                    )
                )
            except TypeError:
                try:
                    return bool(fallback_tray.show_balloon(title=title, message=message))
                except Exception:
                    return False
            except Exception:
                return False
        return ok

    if async_dispatch:
        threading.Thread(target=_deliver, daemon=True, name="NativeToastNotify").start()
        return True
    return _deliver()
