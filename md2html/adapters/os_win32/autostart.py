#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Windows user-level autostart adapter via HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.
Requires no administrator privileges and launches markdown_to_html_app.py silently in tray mode (--tray).
"""

from pathlib import Path
import shutil
import sys
from typing import Optional, Tuple

RUN_REGISTRY_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
DEFAULT_APP_RUN_NAME = "MarkdownToHTML_App"
LAUNCHER_EXE_NAME = "MarkdownToHTML.exe"
APP_ENTRYPOINT_NAME = "markdown_to_html_app.py"
LEGACY_ENTRYPOINT_NAME = "app.py"


def resolve_launcher_executable(app_dir: Path) -> Optional[Path]:
    """Returns the native launcher executable path if compiled inside app_dir."""
    candidate = (Path(app_dir) / LAUNCHER_EXE_NAME).resolve()
    if candidate.is_file():
        return candidate
    return None


def resolve_pythonw_executable() -> str:
    """Prefers pythonw.exe alongside sys.executable or on PATH, falling back to sys.executable."""
    exe_path = Path(sys.executable)
    if exe_path.name.lower() == "pythonw.exe" and exe_path.exists():
        return str(exe_path)

    sibling = exe_path.with_name("pythonw.exe")
    if sibling.exists():
        return str(sibling)

    found = shutil.which("pythonw")
    if found:
        return found

    return str(exe_path)


def build_autostart_command(app_dir: Path, python_exe: Optional[str] = None) -> str:
    """
    Builds a safely quoted Windows startup command in --tray mode.
    Prefers the native MarkdownToHTML.exe launcher so Task Manager displays the app's
    branded name, icon, and publisher instead of generic pythonw.exe.
    """
    if python_exe is None:
        launcher = resolve_launcher_executable(app_dir)
        if launcher is not None:
            return f'"{launcher}" --tray'
    exe = python_exe or resolve_pythonw_executable()
    app_dir_path = Path(app_dir)
    primary_script = app_dir_path / APP_ENTRYPOINT_NAME
    legacy_script = app_dir_path / LEGACY_ENTRYPOINT_NAME
    if not primary_script.exists() and legacy_script.exists():
        script_path = legacy_script.resolve()
    else:
        script_path = primary_script.resolve()
    return f'"{exe}" "{script_path}" --tray'


def is_autostart_enabled(app_name: str = DEFAULT_APP_RUN_NAME) -> bool:
    """Returns True when the HKCU Run registry entry exists and is non-empty."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REGISTRY_SUBKEY, 0, winreg.KEY_READ) as key:
            value, _reg_type = winreg.QueryValueEx(key, app_name)
            return bool(isinstance(value, str) and value.strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False
    except Exception:
        return False


def set_autostart_enabled(
    enabled: bool,
    app_dir: Path,
    app_name: str = DEFAULT_APP_RUN_NAME,
) -> Tuple[bool, Optional[str]]:
    """Creates or removes the HKCU Run registry entry for silent tray startup."""
    if sys.platform != "win32":
        return False, "El inicio automático con Windows solo está disponible en Windows."

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_REGISTRY_SUBKEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                cmd = build_autostart_command(app_dir)
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True, None
    except Exception as exc:
        return False, f"No se pudo actualizar el inicio automático de Windows: {exc}"
