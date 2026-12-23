#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Native Windows installer, COM shortcut (.lnk) manager, and HKCU registry adapter.
Implemented purely with Python stdlib + ctypes Win32/COM (IShellLinkW, IPersistFile,
IPropertyStore, SHChangeNotify, winreg, urllib.request) — zero PowerShell and zero
ExecutionPolicy Bypass invocations.
"""

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple
import urllib.error
import urllib.request
import uuid

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from md2html import __version__ as _PKG_VERSION
from md2html.adapters.os_win32.hotkeys import parse_hotkey
from md2html.adapters.os_win32.notifications import (
    APP_AUMID,
    APP_DISPLAY_NAME,
    APP_PUBLISHER,
)

APP_VERSION = _PKG_VERSION
RUN_VALUE_NAME = "MarkdownToHTML_App"
LAUNCHER_NAME = "MarkdownToHTML.exe"
SHORTCUT_FILENAME = "Markdown to HTML.lnk"
APP_ENTRYPOINT_NAME = "markdown_to_html_app.py"
LEGACY_ENTRYPOINT_NAME = "app.py"
DEFAULT_PORT = 51870

CREATE_NO_WINDOW = 0x08000000

# Shell folder CSIDLs
CSIDL_PROGRAMS = 0x0002
CSIDL_DESKTOPDIRECTORY = 0x0010
SHGFP_TYPE_CURRENT = 0

# Shell notifications
SHCNE_UPDATEITEM = 0x00002000
SHCNE_ASSOCCHANGED = 0x08000000
SHCNF_IDLIST = 0x0000
SHCNF_PATHW = 0x0005

# COM constants
COINIT_APARTMENTTHREADED = 0x2
CLSCTX_INPROC_SERVER = 0x1
RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
STGM_READ = 0x00000000
STGM_READWRITE = 0x00000002
VT_LPWSTR = 31

# Win32 ShellLink hotkey modifier flags (high byte of WORD)
HOTKEYF_SHIFT = 0x01
HOTKEYF_CONTROL = 0x02
HOTKEYF_ALT = 0x04

_LNK_ALLOWED_MODS = frozenset({"Ctrl", "Alt", "Shift"})
_LNK_ALLOWED_KEYS = frozenset(
    [chr(c) for c in range(ord("A"), ord("Z") + 1)]
    + [chr(d) for d in range(ord("0"), ord("9") + 1)]
    + [f"F{i}" for i in range(1, 13)]
)

_RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_AUMID_SUBKEY = rf"Software\Classes\AppUserModelId\{APP_AUMID}"
_UNINSTALL_SUBKEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{RUN_VALUE_NAME}"
_APP_PATHS_SUBKEY = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{LAUNCHER_NAME}"


# ---------------------------------------------------------------------------
# Hotkey WORD <-> canonical string helpers (cross-platform)
# ---------------------------------------------------------------------------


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


def hotkey_str_to_word(combo: str) -> int:
    """Encodes a .lnk-compatible hotkey string into a Win32 IShellLinkW WORD."""
    canonical = to_lnk_hotkey(combo)
    if not canonical:
        return 0
    parsed = parse_hotkey(canonical)
    if parsed is None:
        return 0
    _mask, vk_code, canon = parsed
    parts = canon.split("+")
    mods = parts[:-1]
    mod_byte = 0
    if "Shift" in mods:
        mod_byte |= HOTKEYF_SHIFT
    if "Ctrl" in mods:
        mod_byte |= HOTKEYF_CONTROL
    if "Alt" in mods:
        mod_byte |= HOTKEYF_ALT
    return ((mod_byte & 0xFF) << 8) | (vk_code & 0xFF)


def hotkey_word_to_str(word: int) -> str:
    """Decodes a Win32 IShellLinkW hotkey WORD back into a canonical string."""
    val = int(word or 0) & 0xFFFF
    if val == 0:
        return ""
    vk = val & 0xFF
    mod_byte = (val >> 8) & 0xFF
    parts: List[str] = []
    if mod_byte & HOTKEYF_CONTROL:
        parts.append("Ctrl")
    if mod_byte & HOTKEYF_ALT:
        parts.append("Alt")
    if mod_byte & HOTKEYF_SHIFT:
        parts.append("Shift")

    if ord("A") <= vk <= ord("Z") or ord("0") <= vk <= ord("9"):
        key = chr(vk)
    elif 0x70 <= vk <= 0x7B:
        key = f"F{vk - 0x6F}"
    else:
        return ""

    if not parts:
        return ""
    parts.append(key)
    return "+".join(parts)


# ---------------------------------------------------------------------------
# Shell folders & Python/launcher discovery
# ---------------------------------------------------------------------------


def _sh_get_folder_path(csidl: int) -> Optional[Path]:
    if sys.platform != "win32":
        return None
    try:
        buf = ctypes.create_unicode_buffer(260)
        shell32 = ctypes.windll.shell32
        shell32.SHGetFolderPathW.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
        ]
        shell32.SHGetFolderPathW.restype = ctypes.c_long
        hr = shell32.SHGetFolderPathW(None, csidl, None, SHGFP_TYPE_CURRENT, buf)
        if hr == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return None


def get_desktop_dir() -> Path:
    """Returns the current user's Desktop directory."""
    resolved = _sh_get_folder_path(CSIDL_DESKTOPDIRECTORY)
    if resolved is not None:
        return resolved
    return Path.home() / "Desktop"


def get_start_menu_programs_dir() -> Path:
    """Returns the current user's Start Menu Programs directory."""
    resolved = _sh_get_folder_path(CSIDL_PROGRAMS)
    if resolved is not None:
        return resolved
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _is_usable_binary(path: Path) -> bool:
    try:
        if not path.is_file():
            return False
        if "\\microsoft\\windowsapps\\" in str(path).lower() and path.stat().st_size == 0:
            return False
        return True
    except OSError:
        return False


def find_python_windowless() -> Optional[Path]:
    """Finds pythonw.exe (falling back to python.exe / sys.executable), skipping Store stubs."""
    local_appdata = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    program_files_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))

    def _collect(exe_name: str) -> List[Path]:
        candidates: List[Path] = []
        for base, pattern in (
            (local_appdata / "Python", "pythoncore-*"),
            (local_appdata / "Programs" / "Python", "Python*"),
            (program_files, "Python*"),
            (program_files_x86, "Python*"),
        ):
            if base.is_dir():
                try:
                    dirs = sorted(base.glob(pattern), key=lambda p: str(p).lower(), reverse=True)
                    candidates.extend(d / exe_name for d in dirs)
                except OSError:
                    pass
        candidates.append(program_files / "PyManager" / exe_name)
        candidates.append(local_appdata / "Programs" / "PyManager" / exe_name)
        which_hit = shutil.which(exe_name)
        if which_hit:
            candidates.append(Path(which_hit))
        return candidates

    for name in ("pythonw.exe", "python.exe"):
        for cand in _collect(name):
            if _is_usable_binary(cand):
                return cand.resolve()

    exe = Path(sys.executable)
    if _is_usable_binary(exe):
        return exe.resolve()
    return None


def _find_csc_compiler() -> Optional[Path]:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for rel in (
        Path("Microsoft.NET") / "Framework64" / "v4.0.30319" / "csc.exe",
        Path("Microsoft.NET") / "Framework" / "v4.0.30319" / "csc.exe",
    ):
        cand = windir / rel
        if cand.is_file():
            return cand
    return None


def build_native_launcher(
    app_dir: Path,
    icon_path: Optional[Path] = None,
) -> Optional[Path]:
    """
    Compiles MarkdownToHTML.exe directly via .NET Framework csc.exe (no PowerShell).
    Returns the compiled executable path, or None if source or csc.exe is unavailable.
    """
    app_dir = Path(app_dir)
    cs_path = app_dir / "md2html" / "adapters" / "os_win32" / "launcher" / "MarkdownToHTML.cs"
    if not cs_path.is_file():
        return None

    csc = _find_csc_compiler()
    if csc is None:
        print(
            "Aviso: No se encontró csc.exe de .NET Framework 4.x; se usará pythonw.exe como fallback."
        )
        return None

    out_exe = app_dir / LAUNCHER_NAME
    resolved_icon = Path(icon_path) if icon_path else app_dir / "assets" / "app_icon.ico"
    manifest_path = app_dir / "assets" / "app.manifest"

    args = [
        str(csc),
        "/nologo",
        "/optimize+",
        "/target:winexe",
        "/utf8output",
        f"/out:{out_exe}",
    ]
    if resolved_icon.is_file():
        args.append(f"/win32icon:{resolved_icon}")
    if manifest_path.is_file():
        args.append(f"/win32manifest:{manifest_path}")
    args.append(str(cs_path))

    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except Exception as exc:
        print(f"Aviso: No se pudo invocar csc.exe para {LAUNCHER_NAME}: {exc}")
        return None

    if res.returncode != 0 or not out_exe.is_file():
        detail = (res.stdout or "") + " " + (res.stderr or "")
        print(f"Aviso: No se pudo compilar {LAUNCHER_NAME}: {detail.strip()}")
        return None

    print(f"Lanzador nativo compilado: {out_exe}")
    return out_exe


# ---------------------------------------------------------------------------
# COM Structures & Native .lnk Management
# ---------------------------------------------------------------------------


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
    _fields_ = [
        ("pwszVal", wintypes.LPWSTR),
        ("pad", ctypes.c_ulonglong * 2),
    ]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", wintypes.USHORT),
        ("wReserved1", wintypes.USHORT),
        ("wReserved2", wintypes.USHORT),
        ("wReserved3", wintypes.USHORT),
        ("data", _PROPVARIANT_UNION),
    ]


def _guid_from_str(guid_str: str) -> _GUID:
    u = uuid.UUID(guid_str)
    time_low, time_mid, time_hi_version, _cs_hi, _cs_lo, _node = u.fields
    data4 = (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes_le[8:])
    return _GUID(time_low, time_mid, time_hi_version, data4)


_CLSID_SHELL_LINK = _guid_from_str("{00021401-0000-0000-C000-000000000046}")
_IID_ISHELL_LINK_W = _guid_from_str("{000214F9-0000-0000-C000-000000000046}")
_IID_IPERSIST_FILE = _guid_from_str("{0000010B-0000-0000-C000-000000000046}")
_IID_IPROPERTY_STORE = _guid_from_str("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
_PKEY_AUMID = _PROPERTYKEY(_guid_from_str("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)


def _get_vtbl(com_ptr: ctypes.c_void_p) -> Any:
    return ctypes.cast(
        ctypes.cast(com_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
        ctypes.POINTER(ctypes.c_void_p),
    )


def _com_release(com_ptr: ctypes.c_void_p) -> None:
    if com_ptr and com_ptr.value:
        vtbl = _get_vtbl(com_ptr)
        release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtbl[2])
        release_fn(com_ptr)


def _com_qi(com_ptr: ctypes.c_void_p, iid: _GUID) -> ctypes.c_void_p:
    vtbl = _get_vtbl(com_ptr)
    qi_fn = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    )(vtbl[0])
    out = ctypes.c_void_p()
    hr = qi_fn(com_ptr, ctypes.byref(iid), ctypes.byref(out))
    if hr != 0 or not out.value:
        raise OSError(f"QueryInterface falló (HRESULT=0x{hr & 0xFFFFFFFF:08X})")
    return out


@contextmanager
def _com_initialized() -> Iterator[None]:
    if sys.platform != "win32":
        raise OSError("La API COM de Windows solo está disponible en Windows.")
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    should_uninit = hr in (0, 1)
    if hr not in (0, 1, RPC_E_CHANGED_MODE):
        raise OSError(f"CoInitializeEx falló (HRESULT=0x{hr & 0xFFFFFFFF:08X})")
    try:
        yield
    finally:
        if should_uninit:
            ole32.CoUninitialize()


def _create_shell_link() -> ctypes.c_void_p:
    ole32 = ctypes.windll.ole32
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long
    shell_link = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(
        ctypes.byref(_CLSID_SHELL_LINK),
        None,
        CLSCTX_INPROC_SERVER,
        ctypes.byref(_IID_ISHELL_LINK_W),
        ctypes.byref(shell_link),
    )
    if hr != 0 or not shell_link.value:
        raise OSError(f"CoCreateInstance(ShellLink) falló (HRESULT=0x{hr & 0xFFFFFFFF:08X})")
    return shell_link


def _check_hr(hr: int, op: str) -> None:
    if hr < 0:
        raise OSError(f"{op} falló (HRESULT=0x{hr & 0xFFFFFFFF:08X})")


def notify_item_updated(path: Path) -> None:
    """Notifies Windows Explorer that a specific file/shortcut changed."""
    if sys.platform != "win32":
        return
    try:
        shell32 = ctypes.windll.shell32
        shell32.SHChangeNotify.argtypes = [
            wintypes.ULONG,
            wintypes.UINT,
            wintypes.LPCWSTR,
            ctypes.c_void_p,
        ]
        shell32.SHChangeNotify.restype = None
        shell32.SHChangeNotify(SHCNE_UPDATEITEM, SHCNF_PATHW, str(path), None)
    except Exception:
        pass


def notify_shell_changed() -> None:
    """Notifies Windows Explorer that shell associations/shortcuts changed."""
    if sys.platform != "win32":
        return
    try:
        shell32 = ctypes.windll.shell32
        shell32.SHChangeNotify.argtypes = [
            wintypes.ULONG,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        shell32.SHChangeNotify.restype = None
        shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass


def create_or_update_shortcut(
    lnk_path: Path,
    target_path: str,
    arguments: str = "",
    working_dir: str = "",
    description: str = "",
    icon_path: str = "",
    icon_index: int = 0,
    hotkey: str = "",
    aumid: str = "",
) -> None:
    """Creates or overwrites a Windows .lnk shortcut using native COM (zero PowerShell)."""
    lnk_path = Path(lnk_path)
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    hk_word = hotkey_str_to_word(hotkey) if hotkey else 0

    with _com_initialized():
        sl = _create_shell_link()
        pf = ctypes.c_void_p()
        ps = ctypes.c_void_p()
        try:
            sl_vtbl = _get_vtbl(sl)
            set_path = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)(sl_vtbl[20])
            set_args = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)(sl_vtbl[11])
            set_wd = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)(sl_vtbl[9])
            set_desc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p)(sl_vtbl[7])
            set_icon = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
            )(sl_vtbl[17])
            set_hotkey = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.WORD)(sl_vtbl[13])

            _check_hr(set_path(sl, str(target_path)), "IShellLinkW::SetPath")
            _check_hr(set_args(sl, str(arguments or "")), "IShellLinkW::SetArguments")
            if working_dir:
                _check_hr(set_wd(sl, str(working_dir)), "IShellLinkW::SetWorkingDirectory")
            if description:
                _check_hr(set_desc(sl, str(description)), "IShellLinkW::SetDescription")
            if icon_path:
                _check_hr(set_icon(sl, str(icon_path), int(icon_index)), "IShellLinkW::SetIconLocation")
            _check_hr(set_hotkey(sl, wintypes.WORD(hk_word)), "IShellLinkW::SetHotkey")

            if aumid:
                ps = _com_qi(sl, _IID_IPROPERTY_STORE)
                ps_vtbl = _get_vtbl(ps)
                set_val = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(_PROPERTYKEY),
                    ctypes.POINTER(_PROPVARIANT),
                )(ps_vtbl[6])
                commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(ps_vtbl[7])

                pv = _PROPVARIANT()
                pv.vt = VT_LPWSTR
                pv.data.pwszVal = str(aumid)
                # Do NOT call PropVariantClear on Python-managed string pointer
                _check_hr(set_val(ps, ctypes.byref(_PKEY_AUMID), ctypes.byref(pv)), "IPropertyStore::SetValue")
                _check_hr(commit(ps), "IPropertyStore::Commit")

            pf = _com_qi(sl, _IID_IPERSIST_FILE)
            pf_vtbl = _get_vtbl(pf)
            save = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.BOOL
            )(pf_vtbl[6])
            _check_hr(save(pf, str(lnk_path), True), "IPersistFile::Save")
        finally:
            _com_release(pf)
            _com_release(ps)
            _com_release(sl)

    notify_item_updated(lnk_path)


def read_shortcut(lnk_path: Path) -> Dict[str, Any]:
    """Reads core metadata, Hotkey, and AppUserModelID from an existing Windows .lnk file."""
    lnk_path = Path(lnk_path)
    if not lnk_path.is_file():
        raise FileNotFoundError(f"Acceso directo no encontrado: {lnk_path}")

    with _com_initialized():
        sl = _create_shell_link()
        pf = ctypes.c_void_p()
        ps = ctypes.c_void_p()
        try:
            pf = _com_qi(sl, _IID_IPERSIST_FILE)
            pf_vtbl = _get_vtbl(pf)
            load = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.DWORD
            )(pf_vtbl[5])
            _check_hr(load(pf, str(lnk_path), STGM_READ), "IPersistFile::Load")

            sl_vtbl = _get_vtbl(sl)
            get_path = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                ctypes.c_wchar_p,
                ctypes.c_int,
                ctypes.c_void_p,
                wintypes.DWORD,
            )(sl_vtbl[3])
            get_wd = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
            )(sl_vtbl[8])
            get_args = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
            )(sl_vtbl[10])
            get_hotkey = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.WORD)
            )(sl_vtbl[12])
            get_icon = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                ctypes.c_wchar_p,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_int),
            )(sl_vtbl[16])

            target_buf = ctypes.create_unicode_buffer(1024)
            args_buf = ctypes.create_unicode_buffer(1024)
            wd_buf = ctypes.create_unicode_buffer(1024)
            icon_buf = ctypes.create_unicode_buffer(1024)
            icon_idx = ctypes.c_int(0)
            hk_word = wintypes.WORD(0)

            get_path(sl, target_buf, len(target_buf), None, 0)
            get_args(sl, args_buf, len(args_buf))
            get_wd(sl, wd_buf, len(wd_buf))
            get_icon(sl, icon_buf, len(icon_buf), ctypes.byref(icon_idx))
            get_hotkey(sl, ctypes.byref(hk_word))

            aumid = ""
            try:
                ps = _com_qi(sl, _IID_IPROPERTY_STORE)
                ps_vtbl = _get_vtbl(ps)
                get_val = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(_PROPERTYKEY),
                    ctypes.POINTER(_PROPVARIANT),
                )(ps_vtbl[5])
                pv = _PROPVARIANT()
                ole32 = ctypes.windll.ole32
                ole32.PropVariantClear.argtypes = [ctypes.POINTER(_PROPVARIANT)]
                ole32.PropVariantClear.restype = ctypes.c_long
                if get_val(ps, ctypes.byref(_PKEY_AUMID), ctypes.byref(pv)) == 0:
                    try:
                        if pv.vt == VT_LPWSTR and pv.data.pwszVal:
                            aumid = str(pv.data.pwszVal)
                    finally:
                        ole32.PropVariantClear(ctypes.byref(pv))
            except Exception:
                pass

            word_int = int(hk_word.value)
            return {
                "target_path": target_buf.value,
                "arguments": args_buf.value,
                "working_dir": wd_buf.value,
                "icon_path": icon_buf.value,
                "icon_index": int(icon_idx.value),
                "hotkey_word": word_int,
                "hotkey": hotkey_word_to_str(word_int),
                "aumid": aumid,
            }
        finally:
            _com_release(pf)
            _com_release(ps)
            _com_release(sl)


def update_shortcut_hotkey(lnk_path: Path, hotkey: str) -> bool:
    """Updates only the Hotkey property of an existing .lnk shortcut via native COM."""
    lnk_path = Path(lnk_path)
    if not lnk_path.is_file():
        return False

    hk_word = hotkey_str_to_word(hotkey) if hotkey else 0
    with _com_initialized():
        sl = _create_shell_link()
        pf = ctypes.c_void_p()
        try:
            pf = _com_qi(sl, _IID_IPERSIST_FILE)
            pf_vtbl = _get_vtbl(pf)
            load = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.DWORD
            )(pf_vtbl[5])
            save = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.c_wchar_p, wintypes.BOOL
            )(pf_vtbl[6])
            _check_hr(load(pf, str(lnk_path), STGM_READWRITE), "IPersistFile::Load")

            sl_vtbl = _get_vtbl(sl)
            set_hotkey = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.WORD)(sl_vtbl[13])
            _check_hr(set_hotkey(sl, wintypes.WORD(hk_word)), "IShellLinkW::SetHotkey")
            _check_hr(save(pf, str(lnk_path), True), "IPersistFile::Save")
        finally:
            _com_release(pf)
            _com_release(sl)

    notify_item_updated(lnk_path)
    return True


# ---------------------------------------------------------------------------
# Running Instance Shutdown & HKCU Registry Integration
# ---------------------------------------------------------------------------


def quit_running_instance(
    port: int = DEFAULT_PORT,
    timeout: float = 2.0,
    wait_after_s: float = 1.2,
) -> bool:
    """Sends a graceful local loopback POST /api/quit-app to close any active instance."""
    url = f"http://127.0.0.1:{port}/api/quit-app"
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            pass
        if wait_after_s > 0:
            time.sleep(wait_after_s)
        return True
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _calc_dir_size_kb(app_dir: Path) -> int:
    total = 0
    try:
        for p in app_dir.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return max(1, int(round(total / 1024)))


def register_windows_identity(
    app_dir: Path,
    launcher_exe: Optional[Path],
    icon_path: str,
    icon_index: int = 0,
) -> None:
    """Registers HKCU AppUserModelId, Uninstall entry, App Paths, and migrates Run entry."""
    if sys.platform != "win32":
        return
    import winreg

    app_dir = Path(app_dir)
    png_path = app_dir / "assets" / "app_icon.png"
    ico_path = app_dir / "assets" / "app_icon.ico"
    icon_loc = f"{icon_path},{icon_index}" if icon_path else ""

    # 1. AppUserModelId
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _AUMID_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
        winreg.SetValueEx(key, "IconBackgroundColor", 0, winreg.REG_SZ, "0")
        winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
        if png_path.is_file():
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(png_path.resolve()))
        elif ico_path.is_file():
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(ico_path.resolve()))
    print(f"AppUserModelID registrado: {APP_AUMID}")

    # 2. Installed Apps (HKCU Uninstall — zero Admin required)
    uninstaller_bat = app_dir / "desinstalar.bat"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _UNINSTALL_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(app_dir))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninstaller_bat}"')
        winreg.SetValueEx(
            key, "QuietUninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninstaller_bat}" /S'
        )
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        if icon_loc:
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, icon_loc)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, _calc_dir_size_kb(app_dir))
    print(f"Registro de Aplicaciones instaladas actualizado ({APP_PUBLISHER}, v{APP_VERSION}).")

    # 3. App Paths (allows launching MarkdownToHTML.exe from Win+R)
    if launcher_exe and launcher_exe.is_file():
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, _APP_PATHS_SUBKEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(launcher_exe.resolve()))
            winreg.SetValueEx(key, "Path", 0, winreg.REG_SZ, str(app_dir))
        print(f"App Paths registrado para {LAUNCHER_NAME}.")

        # 4. Migrate existing HKCU Run autostart entry to native launcher --tray
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                _RUN_SUBKEY,
                0,
                winreg.KEY_READ | winreg.KEY_SET_VALUE,
            ) as run_key:
                existing_val, _ = winreg.QueryValueEx(run_key, RUN_VALUE_NAME)
                if existing_val:
                    new_cmd = f'"{launcher_exe.resolve()}" --tray'
                    winreg.SetValueEx(run_key, RUN_VALUE_NAME, 0, winreg.REG_SZ, new_cmd)
                    print(f"Inicio automático migrado a ejecutable nativo: {new_cmd}")
        except (FileNotFoundError, OSError):
            pass


def _delete_reg_tree_hkcu(subkey: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            children: List[str] = []
            idx = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, idx))
                    idx += 1
                except OSError:
                    break
        for child in children:
            _delete_reg_tree_hkcu(f"{subkey}\\{child}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subkey)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def unregister_windows_identity() -> None:
    """Removes all HKCU registry entries created by this application."""
    if sys.platform != "win32":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
    except (FileNotFoundError, OSError):
        pass

    _delete_reg_tree_hkcu(_AUMID_SUBKEY)
    _delete_reg_tree_hkcu(_UNINSTALL_SUBKEY)
    _delete_reg_tree_hkcu(_APP_PATHS_SUBKEY)


# ---------------------------------------------------------------------------
# High-level install / uninstall orchestrators
# ---------------------------------------------------------------------------


def _resolve_effective_hotkey(
    app_dir: Path,
    explicit_hotkey: str,
    existing_lnks: Tuple[Path, ...],
) -> str:
    if explicit_hotkey and explicit_hotkey.strip():
        return to_lnk_hotkey(explicit_hotkey.strip())

    cfg_path = app_dir / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if cfg.get("shortcut_lnk_hotkey_enabled") is True and cfg.get("hotkey_open_app"):
                cand = to_lnk_hotkey(str(cfg["hotkey_open_app"]))
                if cand:
                    return cand
        except Exception as exc:
            print(f"Aviso: No se pudo leer hotkey desde config.json: {exc}")

    for lnk in existing_lnks:
        if lnk.is_file():
            try:
                hk = str(read_shortcut(lnk).get("hotkey") or "").strip()
                if hk:
                    return hk
            except Exception:
                pass
    return ""


def _resolve_entrypoint_arg(app_dir: Path) -> str:
    if not (app_dir / APP_ENTRYPOINT_NAME).is_file() and (app_dir / LEGACY_ENTRYPOINT_NAME).is_file():
        return LEGACY_ENTRYPOINT_NAME
    return APP_ENTRYPOINT_NAME


def install_windows_integration(
    app_dir: Optional[Path] = None,
    hotkey: str = "",
    desktop_dir: Optional[Path] = None,
    programs_dir: Optional[Path] = None,
    skip_registry: bool = False,
) -> Dict[str, Any]:
    """Compiles MarkdownToHTML.exe, creates Desktop/Start Menu .lnk files, and registers HKCU."""
    resolved_app_dir = Path(app_dir).resolve() if app_dir else _REPO_ROOT.resolve()
    desktop_path = Path(desktop_dir) if desktop_dir else get_desktop_dir()
    programs_path = Path(programs_dir) if programs_dir else get_start_menu_programs_dir()
    desktop_lnk = desktop_path / SHORTCUT_FILENAME
    start_lnk = programs_path / SHORTCUT_FILENAME

    ico_path = resolved_app_dir / "assets" / "app_icon.ico"
    launcher_exe = build_native_launcher(resolved_app_dir, icon_path=ico_path)

    if launcher_exe is not None:
        target_exe = str(launcher_exe)
        target_args = ""
        icon_path_str = str(launcher_exe)
    else:
        pythonw = find_python_windowless()
        if pythonw is None:
            raise RuntimeError("No se encontró pythonw.exe ni python.exe en el sistema.")
        target_exe = str(pythonw)
        target_args = _resolve_entrypoint_arg(resolved_app_dir)
        icon_path_str = str(ico_path) if ico_path.is_file() else ""

    effective_hotkey = _resolve_effective_hotkey(
        resolved_app_dir,
        hotkey,
        (desktop_lnk, start_lnk),
    )

    desc = "Conversor de Markdown a HTML Ultraligero y Nativo"
    create_or_update_shortcut(
        lnk_path=desktop_lnk,
        target_path=target_exe,
        arguments=target_args,
        working_dir=str(resolved_app_dir),
        description=desc,
        icon_path=icon_path_str,
        icon_index=0,
        hotkey=effective_hotkey,
        aumid=APP_AUMID,
    )
    print(f"Acceso directo en Escritorio creado: {desktop_lnk}")

    create_or_update_shortcut(
        lnk_path=start_lnk,
        target_path=target_exe,
        arguments=target_args,
        working_dir=str(resolved_app_dir),
        description=desc,
        icon_path=icon_path_str,
        icon_index=0,
        hotkey=effective_hotkey,
        aumid=APP_AUMID,
    )
    print(f"Acceso directo en Menú Inicio creado: {start_lnk}")

    if not skip_registry:
        register_windows_identity(
            app_dir=resolved_app_dir,
            launcher_exe=launcher_exe,
            icon_path=icon_path_str,
            icon_index=0,
        )
        notify_shell_changed()

    return {
        "success": True,
        "app_dir": str(resolved_app_dir),
        "launcher_exe": str(launcher_exe) if launcher_exe else None,
        "target_exe": target_exe,
        "target_args": target_args,
        "desktop_lnk": str(desktop_lnk),
        "start_lnk": str(start_lnk),
        "hotkey": effective_hotkey,
    }


def uninstall_windows_integration(
    desktop_dir: Optional[Path] = None,
    programs_dir: Optional[Path] = None,
    skip_registry: bool = False,
) -> Dict[str, Any]:
    """Removes HKCU registry entries and Desktop/Start Menu .lnk shortcuts idempotently."""
    desktop_path = Path(desktop_dir) if desktop_dir else get_desktop_dir()
    programs_path = Path(programs_dir) if programs_dir else get_start_menu_programs_dir()
    desktop_lnk = desktop_path / SHORTCUT_FILENAME
    start_lnk = programs_path / SHORTCUT_FILENAME

    if not skip_registry:
        unregister_windows_identity()

    removed = 0
    if desktop_lnk.exists():
        desktop_lnk.unlink(missing_ok=True)
        print("Acceso directo en Escritorio eliminado.")
        removed += 1
    if start_lnk.exists():
        start_lnk.unlink(missing_ok=True)
        print("Acceso directo en Menú Inicio eliminado.")
        removed += 1
    if removed == 0:
        print("No se encontraron accesos directos previos para eliminar.")

    if not skip_registry:
        notify_shell_changed()

    return {
        "success": True,
        "removed_shortcuts": removed,
        "desktop_lnk": str(desktop_lnk),
        "start_lnk": str(start_lnk),
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Native Windows integration helper for Markdown to HTML."
    )
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--quit-running", action="store_true")
    parser.add_argument("--app-dir", default="")
    parser.add_argument("--hotkey", default="")
    parser.add_argument("--desktop-dir", default="")
    parser.add_argument("--programs-dir", default="")
    parser.add_argument("--skip-registry", action="store_true")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    if sys.stdout and getattr(sys.stdout, "encoding", None):
        try:
            if sys.stdout.encoding.lower() != "utf-8":
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    args = _build_arg_parser().parse_args(argv)
    desktop = Path(args.desktop_dir) if args.desktop_dir else None
    programs = Path(args.programs_dir) if args.programs_dir else None
    app_dir = Path(args.app_dir) if args.app_dir else None

    try:
        if args.quit_running:
            quit_running_instance(port=args.port)

        if args.uninstall:
            uninstall_windows_integration(
                desktop_dir=desktop,
                programs_dir=programs,
                skip_registry=args.skip_registry,
            )
            return 0

        if args.install:
            install_windows_integration(
                app_dir=app_dir,
                hotkey=args.hotkey,
                desktop_dir=desktop,
                programs_dir=programs,
                skip_registry=args.skip_registry,
            )
            return 0

        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
