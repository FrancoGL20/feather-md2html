#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Windows Shell (.lnk) shortcut hotkey synchronizer.
Updates the Hotkey property of existing Desktop and Start Menu shortcuts via native
COM (IShellLinkW / IPersistFile) — zero PowerShell and zero ExecutionPolicy Bypass.
"""

from pathlib import Path
import sys
from typing import Any, Dict, Optional

from md2html.adapters.os_win32.windows_installer import (
    SHORTCUT_FILENAME,
    get_desktop_dir,
    get_start_menu_programs_dir,
    to_lnk_hotkey,
    update_shortcut_hotkey,
)


def sync_lnk_hotkeys(
    hotkey: str,
    enabled: bool,
    desktop_dir: Optional[Path] = None,
    programs_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Synchronizes the .Hotkey property on existing 'Markdown to HTML.lnk' shortcuts
    in Desktop and Start Menu Programs using native Windows COM.
    """
    if enabled and isinstance(hotkey, str) and hotkey.strip():
        target_hk = to_lnk_hotkey(hotkey)
        if not target_hk:
            return {
                "success": False,
                "updated": 0,
                "hotkey": "",
                "error": "El acceso directo .lnk de Windows no admite la tecla Win ni esta combinación.",
            }
    else:
        target_hk = ""

    if sys.platform != "win32":
        return {
            "success": False,
            "updated": 0,
            "hotkey": target_hk,
            "error": "Los accesos directos .lnk solo están disponibles en Windows.",
        }

    try:
        desktop_path = Path(desktop_dir) if desktop_dir is not None else get_desktop_dir()
        programs_path = (
            Path(programs_dir) if programs_dir is not None else get_start_menu_programs_dir()
        )
        updated = 0
        for lnk_path in (
            desktop_path / SHORTCUT_FILENAME,
            programs_path / SHORTCUT_FILENAME,
        ):
            if lnk_path.is_file() and update_shortcut_hotkey(lnk_path, target_hk):
                updated += 1
        return {
            "success": True,
            "updated": updated,
            "hotkey": target_hk,
            "error": None,
        }
    except Exception as exc:
        return {
            "success": False,
            "updated": 0,
            "hotkey": target_hk,
            "error": str(exc),
        }
