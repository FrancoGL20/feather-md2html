#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Windows Shell (.lnk) shortcut hotkey synchronizer.
Updates the Hotkey property of existing Desktop and Start Menu shortcuts via PowerShell
so the user can optionally launch the app via shortcut even when completely closed.
"""

import subprocess
import sys
from typing import Any, Dict

from md2html.adapters.os_win32.hotkeys import parse_hotkey

CREATE_NO_WINDOW = 0x08000000

_LNK_ALLOWED_MODS = frozenset({"Ctrl", "Alt", "Shift"})
_LNK_ALLOWED_KEYS = frozenset(
    [chr(c) for c in range(ord("A"), ord("Z") + 1)]
    + [chr(d) for d in range(ord("0"), ord("9") + 1)]
    + [f"F{i}" for i in range(1, 13)]
)


def to_lnk_hotkey(combo: str) -> str:
    """
    Validates and converts a hotkey combo into a Windows Shell .lnk compatible string.
    Returns '' if empty or incompatible (e.g. uses Win modifier or unsupported key).
    """
    if not isinstance(combo, str) or not combo.strip():
        return ""
    parsed = parse_hotkey(combo)
    if parsed is None:
        return ""
    _mask, _vk, canonical = parsed
    parts = canonical.split("+")
    mods = parts[:-1]
    key = parts[-1]

    if not mods or any(m not in _LNK_ALLOWED_MODS for m in mods):
        return ""
    if key not in _LNK_ALLOWED_KEYS:
        return ""
    return canonical


def sync_lnk_hotkeys(hotkey: str, enabled: bool) -> Dict[str, Any]:
    """
    Synchronizes the .Hotkey property on existing 'Markdown to HTML.lnk' shortcuts
    in Desktop and Start Menu Programs.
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

    # Escape single quotes for PowerShell literal safety
    ps_hk = target_hk.replace("'", "''")
    ps_script = (
        "$ErrorActionPreference = 'Stop'; "
        "$wsh = New-Object -ComObject WScript.Shell; "
        "$paths = @("
        "(Join-Path ([Environment]::GetFolderPath('Desktop')) 'Markdown to HTML.lnk'), "
        "(Join-Path ([Environment]::GetFolderPath('Programs')) 'Markdown to HTML.lnk')"
        "); "
        "$count = 0; "
        "foreach ($p in $paths) { "
        "if (Test-Path $p) { "
        "$sc = $wsh.CreateShortcut($p); "
        f"$sc.Hotkey = '{ps_hk}'; "
        "$sc.Save(); "
        "$count++ "
        "} "
        "}; "
        "Write-Output $count"
    )

    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
        if res.returncode != 0:
            return {
                "success": False,
                "updated": 0,
                "hotkey": target_hk,
                "error": (res.stderr or "Error actualizando accesos directos .lnk").strip(),
            }
        try:
            updated = int((res.stdout or "0").strip().splitlines()[-1])
        except Exception:
            updated = 0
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
