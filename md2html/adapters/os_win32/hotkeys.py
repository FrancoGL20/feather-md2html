#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Native Win32 global hotkey adapter via RegisterHotKey / WM_HOTKEY.
Provides pure, cross-platform hotkey parsing/validation helpers plus
GlobalHotkeyManager running on a dedicated daemon message-loop thread
with a message-only window (HWND_MESSAGE).
"""

import ctypes
from ctypes import wintypes
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

DEFAULT_HOTKEY_OPEN_APP = "Ctrl+Alt+M"
DEFAULT_HOTKEY_CONVERT_CLIPBOARD = "Ctrl+Alt+Shift+M"

# Win32 Modifier flags
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Win32 Messages & Error Codes
WM_DESTROY = 0x0002
WM_HOTKEY = 0x0312
WM_USER = 0x0400
WM_RELOAD_HOTKEYS = WM_USER + 30
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

# Registered Hotkey IDs
ID_HOTKEY_OPEN_APP = 1
ID_HOTKEY_CONVERT_CLIPBOARD = 2

_ACTION_IDS: Dict[str, int] = {
    "open_app": ID_HOTKEY_OPEN_APP,
    "convert_clipboard": ID_HOTKEY_CONVERT_CLIPBOARD,
}
_ID_TO_ACTION: Dict[int, str] = {v: k for k, v in _ACTION_IDS.items()}

# Canonical modifier order & mapping
_MODIFIER_ORDER: Tuple[str, ...] = ("Ctrl", "Alt", "Shift", "Win")
_MODIFIER_ALIASES: Dict[str, str] = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "win": "Win",
    "windows": "Win",
    "meta": "Win",
    "super": "Win",
}
_MODIFIER_FLAGS: Dict[str, int] = {
    "Ctrl": MOD_CONTROL,
    "Alt": MOD_ALT,
    "Shift": MOD_SHIFT,
    "Win": MOD_WIN,
}

# Virtual-Key map: canonical key name -> Win32 VK code
VK_MAP: Dict[str, int] = {}
for _c in range(ord("A"), ord("Z") + 1):
    VK_MAP[chr(_c)] = _c
for _d in range(ord("0"), ord("9") + 1):
    VK_MAP[chr(_d)] = _d
for _f in range(1, 13):
    VK_MAP[f"F{_f}"] = 0x6F + _f  # F1 = 0x70 .. F12 = 0x7B

VK_MAP.update(
    {
        "Space": 0x20,
        "Insert": 0x2D,
        "Delete": 0x2E,
        "Home": 0x24,
        "End": 0x23,
        "PageUp": 0x21,
        "PageDown": 0x22,
        "Up": 0x26,
        "Down": 0x28,
        "Left": 0x25,
        "Right": 0x27,
    }
)

_KEY_ALIASES: Dict[str, str] = {k.lower(): k for k in VK_MAP}
_KEY_ALIASES.update(
    {
        "spacebar": "Space",
        "espacio": "Space",
        "ins": "Insert",
        "del": "Delete",
        "supr": "Delete",
        "pgup": "PageUp",
        "pgdn": "PageDown",
        "arrowup": "Up",
        "arrowdown": "Down",
        "arrowleft": "Left",
        "arrowright": "Right",
    }
)

_FUNCTION_KEYS = frozenset(f"F{i}" for i in range(1, 13))
_FORBIDDEN_SINGLE_MOD_COMBOS = frozenset(
    {
        ("Alt", "F4"),
        ("Alt", "Space"),
        ("Win", "L"),
        ("Win", "D"),
    }
)


def parse_hotkey(combo: str) -> Optional[Tuple[int, int, str]]:
    """
    Parses a human-readable hotkey string (e.g. 'Ctrl+Alt+M') into
    (win32_modifiers_mask, vk_code, canonical_str).
    Returns None if empty, malformed, missing modifiers/key, or unknown key.
    """
    if not isinstance(combo, str):
        return None
    raw = combo.strip()
    if not raw:
        return None

    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mod_names = set()
    key_name: Optional[str] = None

    for part in parts:
        lower = part.lower()
        if lower in _MODIFIER_ALIASES:
            mod_names.add(_MODIFIER_ALIASES[lower])
        elif lower in _KEY_ALIASES:
            if key_name is not None:
                # Multiple non-modifier keys are not supported by RegisterHotKey
                return None
            key_name = _KEY_ALIASES[lower]
        else:
            return None

    if not mod_names or key_name is None:
        return None

    ordered_mods = [m for m in _MODIFIER_ORDER if m in mod_names]
    mods_mask = 0
    for m in ordered_mods:
        mods_mask |= _MODIFIER_FLAGS[m]

    vk_code = VK_MAP[key_name]
    canonical = "+".join(ordered_mods + [key_name])
    return mods_mask, vk_code, canonical


def validate_hotkey(combo: str) -> Tuple[bool, Optional[str], str]:
    """
    Validates a hotkey string for safe global registration.
    Empty string is valid (represents disabled/unbound hotkey).
    Returns (is_valid, error_message_or_none, canonical_str).
    """
    if not isinstance(combo, str):
        return False, "El atajo debe ser una cadena de texto.", ""

    raw = combo.strip()
    if not raw:
        return True, None, ""

    parsed = parse_hotkey(raw)
    if parsed is None:
        return (
            False,
            "Combinación inválida. Usa al menos un modificador (Ctrl/Alt/Shift/Win) y una tecla válida (A-Z, 0-9, F1-F12, flechas, Space, etc.).",
            "",
        )

    _mods_mask, _vk_code, canonical = parsed
    parts = canonical.split("+")
    mods = parts[:-1]
    key = parts[-1]

    if len(mods) == 1:
        single_mod = mods[0]
        if single_mod == "Shift":
            return (
                False,
                "No se permite usar solo Shift como modificador global para no interferir al escribir.",
                "",
            )
        if single_mod == "Ctrl" and key not in _FUNCTION_KEYS:
            return (
                False,
                "Con Ctrl se requiere al menos otro modificador (ej. Ctrl+Alt+M o Ctrl+Shift+M) o una tecla de función (F1-F12).",
                "",
            )
        if (single_mod, key) in _FORBIDDEN_SINGLE_MOD_COMBOS:
            return (
                False,
                f"La combinación {canonical} está reservada por Windows.",
                "",
            )

    return True, None, canonical


def normalize_hotkey(value: Any, default: str) -> str:
    """
    Normalizes a hotkey config value.
    - Explicit empty string '' stays '' (unbound).
    - Non-string values fall back to default.
    - Invalid strings fall back to default.
    """
    if not isinstance(value, str):
        return default
    if value == "":
        return ""
    stripped = value.strip()
    if stripped == "":
        return ""
    is_valid, _err, canonical = validate_hotkey(stripped)
    return canonical if is_valid else default


# ---------------------------------------------------------------------------
# Win32 bindings (initialized lazily on Windows)
# ---------------------------------------------------------------------------

_win32_ready = False
user32: Any = None
kernel32: Any = None
WNDPROC: Any = None
WNDCLASSEXW: Any = None
HWND_MESSAGE: Any = None


def _ensure_win32_api() -> bool:
    """Configures ctypes signatures for Win32 hotkey message-loop APIs."""
    global _win32_ready, user32, kernel32, WNDPROC, WNDCLASSEXW, HWND_MESSAGE
    if _win32_ready:
        return user32 is not None
    _win32_ready = True

    if sys.platform != "win32":
        return False

    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32

        wp_type = ctypes.WINFUNCTYPE(
            wintypes.LPARAM,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        class _WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", wp_type),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HICON),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        k32.GetLastError.restype = wintypes.DWORD

        u32.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        u32.DefWindowProcW.restype = wintypes.LPARAM

        u32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
        u32.RegisterClassExW.restype = wintypes.ATOM

        u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        u32.UnregisterClassW.restype = wintypes.BOOL

        u32.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        u32.CreateWindowExW.restype = wintypes.HWND

        u32.DestroyWindow.argtypes = [wintypes.HWND]
        u32.DestroyWindow.restype = wintypes.BOOL

        u32.PostMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        u32.PostMessageW.restype = wintypes.BOOL

        u32.PostQuitMessage.argtypes = [ctypes.c_int]
        u32.PostQuitMessage.restype = None

        u32.RegisterHotKey.argtypes = [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        ]
        u32.RegisterHotKey.restype = wintypes.BOOL

        u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.UnregisterHotKey.restype = wintypes.BOOL

        u32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
        ]
        u32.GetMessageW.restype = ctypes.c_int

        u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.TranslateMessage.restype = wintypes.BOOL

        u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.DispatchMessageW.restype = wintypes.LPARAM

        user32 = u32
        kernel32 = k32
        WNDPROC = wp_type
        WNDCLASSEXW = _WNDCLASSEXW
        HWND_MESSAGE = wintypes.HWND(-3)
        return True
    except Exception:
        user32 = None
        kernel32 = None
        return False


class GlobalHotkeyManager:
    """Native Win32 global hotkey manager using RegisterHotKey and WM_HOTKEY."""

    def __init__(
        self,
        on_open_app: Optional[Callable[[], Any]] = None,
        on_convert_clipboard: Optional[Callable[[], Any]] = None,
        bindings: Optional[Dict[str, str]] = None,
        enabled: bool = True,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.callbacks: Dict[str, Optional[Callable[[], Any]]] = {
            "open_app": on_open_app,
            "convert_clipboard": on_convert_clipboard,
        }
        initial_bindings = bindings or {}
        self._bindings: Dict[str, str] = {
            "open_app": str(initial_bindings.get("open_app", DEFAULT_HOTKEY_OPEN_APP)),
            "convert_clipboard": str(
                initial_bindings.get("convert_clipboard", DEFAULT_HOTKEY_CONVERT_CLIPBOARD)
            ),
        }
        self._enabled: bool = bool(enabled)
        self.log_callback = log_callback or (lambda msg: None)

        self.hwnd: Optional[int] = None
        self.hinst: Optional[int] = None
        self.class_name = f"MarkdownToHTML_HotkeyWindow_{id(self)}"

        self._thread: Optional[threading.Thread] = None
        self._is_running = False
        self._lock = threading.RLock()
        self._sync_event = threading.Event()
        self._ready_event = threading.Event()
        self._registered_ids: List[int] = []
        self._status: Dict[str, Dict[str, Any]] = self._build_idle_status()
        self._wndproc_cb: Any = None

    def _log(self, msg: str) -> None:
        try:
            self.log_callback(f"[GlobalHotkeyManager] {msg}")
        except Exception:
            pass

    def _build_idle_status(self) -> Dict[str, Dict[str, Any]]:
        return {
            action: {
                "combo": self._bindings.get(action, ""),
                "registered": False,
                "enabled": self._enabled,
                "error": None,
                "win32_error": 0,
            }
            for action in ("open_app", "convert_clipboard")
        }

    def _dispatch_action(self, action: str) -> None:
        cb = self.callbacks.get(action)
        if callable(cb):
            threading.Thread(target=cb, daemon=True, name=f"Hotkey_{action}").start()

    def _unregister_all_on_loop_thread(self) -> None:
        if not self.hwnd or user32 is None:
            self._registered_ids.clear()
            return
        for hk_id in list(self._registered_ids):
            try:
                user32.UnregisterHotKey(self.hwnd, hk_id)
            except Exception as e:
                self._log(f"Aviso desregistrando hotkey id={hk_id}: {e}")
        self._registered_ids.clear()

    def _apply_registrations_on_loop_thread(self) -> None:
        with self._lock:
            bindings_copy = dict(self._bindings)
            enabled = self._enabled

        self._unregister_all_on_loop_thread()
        new_status: Dict[str, Dict[str, Any]] = {}

        for action in ("open_app", "convert_clipboard"):
            combo = bindings_copy.get(action, "")
            if not enabled:
                new_status[action] = {
                    "combo": combo,
                    "registered": False,
                    "enabled": False,
                    "error": None,
                    "win32_error": 0,
                }
                continue

            if not combo or not combo.strip():
                new_status[action] = {
                    "combo": "",
                    "registered": False,
                    "enabled": True,
                    "error": None,
                    "win32_error": 0,
                }
                continue

            is_valid, _reason, canonical = validate_hotkey(combo)
            parsed = parse_hotkey(canonical) if is_valid else None
            if not is_valid or parsed is None:
                new_status[action] = {
                    "combo": combo,
                    "registered": False,
                    "enabled": True,
                    "error": "invalid",
                    "win32_error": 0,
                }
                self._log(f"Atajo inválido para '{action}': '{combo}'")
                continue

            mods_mask, vk_code, canonical = parsed
            hk_id = _ACTION_IDS[action]

            try:
                ok = bool(
                    user32.RegisterHotKey(self.hwnd, hk_id, mods_mask | MOD_NOREPEAT, vk_code)
                )
            except Exception as e:
                self._log(f"Excepción registrando atajo '{canonical}' ({action}): {e}")
                new_status[action] = {
                    "combo": canonical,
                    "registered": False,
                    "enabled": True,
                    "error": "register_failed",
                    "win32_error": 0,
                }
                continue

            if ok:
                self._registered_ids.append(hk_id)
                new_status[action] = {
                    "combo": canonical,
                    "registered": True,
                    "enabled": True,
                    "error": None,
                    "win32_error": 0,
                }
                self._log(f"Atajo global registrado: {action} -> {canonical}")
            else:
                err_code = int(kernel32.GetLastError()) if kernel32 is not None else 0
                err_kind = (
                    "conflict" if err_code == ERROR_HOTKEY_ALREADY_REGISTERED else "register_failed"
                )
                new_status[action] = {
                    "combo": canonical,
                    "registered": False,
                    "enabled": True,
                    "error": err_kind,
                    "win32_error": err_code,
                }
                self._log(
                    f"No se pudo registrar atajo '{canonical}' ({action}): "
                    f"error={err_kind} (GetLastError={err_code})"
                )

        with self._lock:
            self._status = new_status
        self._sync_event.set()

    def _window_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_HOTKEY:
            action = _ID_TO_ACTION.get(int(wparam))
            if action:
                self._log(f"Atajo global pulsado: {action}")
                self._dispatch_action(action)
            return 0

        if msg == WM_RELOAD_HOTKEYS:
            self._apply_registrations_on_loop_thread()
            return 0

        if msg == WM_DESTROY:
            self._unregister_all_on_loop_thread()
            user32.PostQuitMessage(0)
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _run_loop(self) -> None:
        self._log("Iniciando bucle de mensajes Win32 para atajos globales...")
        if not _ensure_win32_api():
            self._log("API Win32 no disponible en este entorno. Atajos globales deshabilitados.")
            with self._lock:
                self._status = {
                    action: {
                        "combo": self._bindings.get(action, ""),
                        "registered": False,
                        "enabled": self._enabled,
                        "error": "unavailable",
                        "win32_error": 0,
                    }
                    for action in ("open_app", "convert_clipboard")
                }
            self._is_running = False
            self._ready_event.set()
            self._sync_event.set()
            return

        self._wndproc_cb = WNDPROC(self._window_proc)
        self.hinst = kernel32.GetModuleHandleW(None)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_cb
        wc.hInstance = self.hinst
        wc.lpszClassName = self.class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            err = kernel32.GetLastError()
            self._log(f"Error registrando clase de ventana para hotkeys: {err}")
            self._is_running = False
            self._ready_event.set()
            self._sync_event.set()
            return

        self.hwnd = user32.CreateWindowExW(
            0,
            self.class_name,
            "MarkdownToHTML_HotkeyWindow",
            0,
            0,
            0,
            0,
            0,
            HWND_MESSAGE,
            None,
            self.hinst,
            None,
        )

        if not self.hwnd:
            err = kernel32.GetLastError()
            self._log(f"Error creando ventana HWND_MESSAGE para hotkeys: {err}")
            user32.UnregisterClassW(self.class_name, self.hinst)
            self._is_running = False
            self._ready_event.set()
            self._sync_event.set()
            return

        self._is_running = True
        self._apply_registrations_on_loop_thread()
        self._ready_event.set()

        msg = wintypes.MSG()
        while self._is_running:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        self._log("Bucle de mensajes Win32 para atajos globales finalizado.")
        self._unregister_all_on_loop_thread()
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
        if self.class_name and self.hinst:
            user32.UnregisterClassW(self.class_name, self.hinst)
        self._is_running = False

    def start(self, timeout: float = 1.5) -> None:
        """Starts the Win32 global hotkey message loop on a background daemon thread."""
        with self._lock:
            if self._is_running or (self._thread and self._thread.is_alive()):
                return
            self._ready_event.clear()
            self._sync_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop, daemon=True, name="GlobalHotkeyThread"
            )
            self._thread.start()
        self._ready_event.wait(timeout=timeout)

    def update_hotkeys(
        self,
        bindings: Dict[str, str],
        enabled: bool,
        timeout: float = 1.5,
    ) -> Dict[str, Dict[str, Any]]:
        """Updates hotkey bindings and re-registers them live on the message-loop thread."""
        with self._lock:
            for action in ("open_app", "convert_clipboard"):
                if action in bindings:
                    self._bindings[action] = str(bindings[action] or "")
            self._enabled = bool(enabled)

            if not self._is_running or not self.hwnd or user32 is None:
                self._status = self._build_idle_status()
                return self.get_status()

            self._sync_event.clear()
            hwnd = self.hwnd

        try:
            user32.PostMessageW(hwnd, WM_RELOAD_HOTKEYS, 0, 0)
            self._sync_event.wait(timeout=timeout)
        except Exception as e:
            self._log(f"Aviso enviando WM_RELOAD_HOTKEYS: {e}")
        return self.get_status()

    def get_status(self) -> Dict[str, Dict[str, Any]]:
        """Returns a thread-safe snapshot of hotkey registration statuses."""
        with self._lock:
            return {action: dict(info) for action, info in self._status.items()}

    def stop(self) -> None:
        """Stops the hotkey message loop and unregisters all active hotkeys."""
        with self._lock:
            self._is_running = False
            hwnd = self.hwnd
            thread = self._thread
        if hwnd and user32 is not None:
            try:
                user32.PostMessageW(hwnd, WM_DESTROY, 0, 0)
            except Exception:
                pass
        if thread and thread.is_alive():
            thread.join(timeout=1.0)
        time.sleep(0.02)

    @property
    def is_running(self) -> bool:
        return self._is_running
