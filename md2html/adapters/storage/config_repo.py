#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
JSON configuration repository and conversion history synchronization adapter.
Manages config.json persistence, template initialization, ghost file pruning,
and automatic discovery of pre-existing HTML documents in the library root.
"""

import copy
import json
import os
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from md2html.adapters.os_win32.hotkeys import (
    DEFAULT_HOTKEY_CONVERT_CLIPBOARD,
    DEFAULT_HOTKEY_OPEN_APP,
    normalize_hotkey,
)
from md2html.adapters.storage.index_cache import extract_title_from_html
from md2html.adapters.storage.logger import log_debug
from md2html.core.compiler.markdown_parser import (
    DEFAULT_TOC_MAX_LEVEL,
    normalize_toc_max_level,
)
from md2html.core.services.conversion_service import (
    DEFAULT_CODE_WRAP,
    DEFAULT_ELEMENTS_SYNC,
    DEFAULT_FONT_SIZE,
    DEFAULT_MERMAID_FIT,
    DEFAULT_MERMAID_SHOW_SOURCE,
    DEFAULT_TABLE_LIST_SHOW_HEADERS,
    DEFAULT_TABLE_LIST_STYLE,
    DEFAULT_TABLE_VIEW,
    normalize_font_size,
    normalize_table_list_style,
    normalize_table_view,
)
from md2html.core.services.retention_service import (
    DEFAULT_CLEANUP_MARGIN_MB,
    DEFAULT_MAX_LIBRARY_SIZE_MB,
    normalize_retention_settings,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config.json"
DEFAULT_TEMPLATE_FILE = PROJECT_ROOT / "config.template.json"
DEFAULT_LIBRARY_ROOT = Path.home() / "Downloads" / "Markdown_HTML_Library"

VALID_ON_CONVERT_ACTIONS = ("none", "minimize", "close")
DEFAULT_ON_CONVERT_ACTION = "none"
_ON_CONVERT_ACTION_ALIASES: Dict[str, str] = {
    "none": "none",
    "no cerrar": "none",
    "keep": "none",
    "keep_open": "none",
    "mantener": "none",
    "minimize": "minimize",
    "minimizar": "minimize",
    "close": "close",
    "cerrar": "close",
}


VALID_HOTKEY_CONVERT_MODES = ("silent", "window")
DEFAULT_HOTKEY_CONVERT_MODE = "silent"
_HOTKEY_CONVERT_MODE_ALIASES: Dict[str, str] = {
    "silent": "silent",
    "silencioso": "silent",
    "background": "silent",
    "tray": "silent",
    "window": "window",
    "ventana": "window",
    "abrir": "window",
    "open": "window",
}


def normalize_hotkey_convert_mode(value: Any) -> str:
    """Normalizes configured clipboard-hotkey conversion mode into ('silent'|'window')."""
    if isinstance(value, bool) or not isinstance(value, str):
        return DEFAULT_HOTKEY_CONVERT_MODE
    return _HOTKEY_CONVERT_MODE_ALIASES.get(
        value.strip().lower(), DEFAULT_HOTKEY_CONVERT_MODE
    )


def normalize_on_convert_action(value: Any, fallback_close_on_convert: bool = False) -> str:
    """Normalizes configured post-conversion window action into ('none'|'minimize'|'close')."""
    if isinstance(value, bool) or not isinstance(value, str):
        return "close" if fallback_close_on_convert else DEFAULT_ON_CONVERT_ACTION
    return _ON_CONVERT_ACTION_ALIASES.get(
        value.strip().lower(),
        "close" if fallback_close_on_convert else DEFAULT_ON_CONVERT_ACTION,
    )

_IO_RETRY_ATTEMPTS = 6
_IO_RETRY_BASE_DELAY = 0.02


def _backup_path_for(config_file: Path) -> Path:
    """Returns the rolling backup file path alongside config_file."""
    return config_file.with_name(f"{config_file.name}.bak")


def _replace_with_retry(src: Path, dst: Path) -> None:
    """Atomically replaces dst with src, retrying briefly on transient Windows file locks."""
    last_err: Optional[Exception] = None
    for attempt in range(_IO_RETRY_ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except (PermissionError, OSError) as exc:
            last_err = exc
            if attempt < _IO_RETRY_ATTEMPTS - 1:
                time.sleep(_IO_RETRY_BASE_DELAY * (attempt + 1))
    if last_err is not None:
        raise last_err


def _atomic_write_json(target: Path, data: Dict[str, Any]) -> None:
    """Writes JSON to a temp file in the same directory and atomically replaces target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        _replace_with_retry(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _read_json_dict_with_retry(path: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Reads a JSON object from disk with bounded retries for transient Windows locks.
    Returns (data, error_kind) where error_kind is None, 'missing', 'corrupt', or 'io_error'.
    """
    last_err: Optional[Exception] = None
    for attempt in range(_IO_RETRY_ATTEMPTS):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                log_debug(
                    f"Aviso: '{path.name}' no contiene un objeto JSON válido "
                    f"(tipo={type(loaded).__name__})."
                )
                return None, "corrupt"
            return loaded, None
        except FileNotFoundError:
            return None, "missing"
        except json.JSONDecodeError as exc:
            log_debug(f"Aviso: Error JSON leyendo '{path.name}': {exc}")
            return None, "corrupt"
        except (PermissionError, OSError) as exc:
            last_err = exc
            if attempt < _IO_RETRY_ATTEMPTS - 1:
                time.sleep(_IO_RETRY_BASE_DELAY * (attempt + 1))

    log_debug(
        f"Aviso: Error de E/S leyendo '{path.name}' tras {_IO_RETRY_ATTEMPTS} intentos: {last_err}"
    )
    return None, "io_error"


class JsonConfigRepository:
    """Manages thread-safe, atomic reading, validation, backup, and saving of config.json."""

    def __init__(
        self,
        config_file_getter: Callable[[], Path],
        template_file_getter: Callable[[], Path],
        default_root_getter: Callable[[], Path],
        index_generator: Optional[Callable[[Path], Any]] = None,
    ) -> None:
        self._get_config_file = config_file_getter
        self._get_template_file = template_file_getter
        self._get_default_root = default_root_getter
        self._index_generator = index_generator
        self._lock = threading.RLock()
        self._last_known_good: Dict[str, Dict[str, Any]] = {}

    def _cache_key(self, config_file: Path) -> str:
        try:
            return str(config_file.resolve())
        except Exception:
            return str(config_file)

    def _load_backup_data(self, config_file: Path) -> Optional[Dict[str, Any]]:
        bak_path = _backup_path_for(config_file)
        if not bak_path.exists():
            return None
        bak_data, bak_err = _read_json_dict_with_retry(bak_path)
        if bak_err is None and bak_data is not None:
            return bak_data
        return None

    def get_or_create_config(self) -> Dict[str, Any]:
        """Loads config.json, initializes from template if absent, and synchronizes disk history."""
        with self._lock:
            config_file = self._get_config_file()
            template_file = self._get_template_file()
            default_root = self._get_default_root()
            cache_key = self._cache_key(config_file)

            config: Dict[str, Any] = {
                "root_dir": str(default_root),
                "auto_open": True,
                "on_convert_action": DEFAULT_ON_CONVERT_ACTION,
                "close_on_convert": False,
                "read_code_aloud": False,
                "toc_max_level": DEFAULT_TOC_MAX_LEVEL,
                "toc_collapsed": False,
                "output_font_size": DEFAULT_FONT_SIZE,
                "wide_mode": False,
                "table_default_view": DEFAULT_TABLE_VIEW,
                "table_list_show_headers": DEFAULT_TABLE_LIST_SHOW_HEADERS,
                "table_list_style": DEFAULT_TABLE_LIST_STYLE,
                "elements_sync_default": DEFAULT_ELEMENTS_SYNC,
                "code_wrap_default": DEFAULT_CODE_WRAP,
                "mermaid_show_source_default": DEFAULT_MERMAID_SHOW_SOURCE,
                "mermaid_fit_default": DEFAULT_MERMAID_FIT,
                "system_tray_enabled": True,
                "close_to_tray": True,
                "first_tray_notification_shown": False,
                "global_hotkeys_enabled": True,
                "hotkey_open_app": DEFAULT_HOTKEY_OPEN_APP,
                "hotkey_convert_clipboard": DEFAULT_HOTKEY_CONVERT_CLIPBOARD,
                "hotkey_convert_mode": DEFAULT_HOTKEY_CONVERT_MODE,
                "start_with_windows": False,
                "shortcut_lnk_hotkey_enabled": False,
                "auto_cleanup_enabled": False,
                "max_library_size_mb": DEFAULT_MAX_LIBRARY_SIZE_MB,
                "cleanup_margin_mb": DEFAULT_CLEANUP_MARGIN_MB,
                "recent_conversions": [],
            }

            existed_before = config_file.exists()
            raw_loaded: Optional[Dict[str, Any]] = None
            loaded_has_action = False
            recovered_from_corruption = False
            can_persist = True

            if not existed_before and template_file.exists():
                tpl_data, tpl_err = _read_json_dict_with_retry(template_file)
                if tpl_err is None and tpl_data is not None:
                    loaded_has_action = "on_convert_action" in tpl_data
                    config.update(tpl_data)

            if existed_before:
                loaded, err_kind = _read_json_dict_with_retry(config_file)
                if err_kind is None and loaded is not None:
                    raw_loaded = copy.deepcopy(loaded)
                    loaded_has_action = "on_convert_action" in loaded
                    config.update(loaded)
                elif err_kind == "missing":
                    existed_before = False
                    if template_file.exists():
                        tpl_data, tpl_err = _read_json_dict_with_retry(template_file)
                        if tpl_err is None and tpl_data is not None:
                            loaded_has_action = "on_convert_action" in tpl_data
                            config.update(tpl_data)
                elif err_kind == "io_error":
                    # Never overwrite config.json when an OS/antivirus lock prevented reading it.
                    can_persist = False
                    bak_data = self._load_backup_data(config_file)
                    if bak_data is not None:
                        loaded_has_action = "on_convert_action" in bak_data
                        config.update(bak_data)
                        log_debug(
                            "Aviso: config.json bloqueado temporalmente; usando respaldo sin sobrescribir."
                        )
                    elif cache_key in self._last_known_good:
                        cached_copy = copy.deepcopy(self._last_known_good[cache_key])
                        loaded_has_action = "on_convert_action" in cached_copy
                        config.update(cached_copy)
                        log_debug(
                            "Aviso: config.json bloqueado temporalmente; usando copia en memoria sin sobrescribir."
                        )
                    else:
                        log_debug(
                            "Aviso: config.json bloqueado temporalmente; usando valores predeterminados sin sobrescribir."
                        )
                elif err_kind == "corrupt":
                    recovered_from_corruption = True
                    log_debug(
                        "Aviso: config.json corrupto o ilegible, intentando recuperar respaldo..."
                    )
                    bak_data = self._load_backup_data(config_file)
                    if bak_data is not None:
                        loaded_has_action = "on_convert_action" in bak_data
                        config.update(bak_data)
                        log_debug("Configuración recuperada exitosamente desde config.json.bak.")
                    else:
                        log_debug(
                            "Aviso: No hay respaldo válido para config.json; usando valores predeterminados."
                        )

            if not loaded_has_action:
                config["on_convert_action"] = (
                    "close"
                    if bool(config.get("close_on_convert", False))
                    else DEFAULT_ON_CONVERT_ACTION
                )
            else:
                normalized_action = normalize_on_convert_action(config.get("on_convert_action"))
                if normalized_action == "none" and config.get("close_on_convert") is True:
                    normalized_action = "close"
                config["on_convert_action"] = normalized_action
            config["close_on_convert"] = config["on_convert_action"] == "close"

            config["auto_cleanup_enabled"] = bool(config.get("auto_cleanup_enabled", False))
            config["toc_max_level"] = normalize_toc_max_level(
                config.get("toc_max_level", DEFAULT_TOC_MAX_LEVEL)
            )
            config["toc_collapsed"] = bool(config.get("toc_collapsed", False))
            config["output_font_size"] = normalize_font_size(
                config.get("output_font_size", DEFAULT_FONT_SIZE)
            )
            config["wide_mode"] = bool(config.get("wide_mode", False))
            config["table_default_view"] = normalize_table_view(
                config.get("table_default_view", DEFAULT_TABLE_VIEW)
            )
            config["table_list_show_headers"] = bool(
                config.get("table_list_show_headers", DEFAULT_TABLE_LIST_SHOW_HEADERS)
            )
            config["table_list_style"] = normalize_table_list_style(
                config.get("table_list_style", DEFAULT_TABLE_LIST_STYLE)
            )
            config["elements_sync_default"] = bool(
                config.get("elements_sync_default", DEFAULT_ELEMENTS_SYNC)
            )
            config["code_wrap_default"] = bool(
                config.get("code_wrap_default", DEFAULT_CODE_WRAP)
            )
            config["mermaid_show_source_default"] = bool(
                config.get("mermaid_show_source_default", DEFAULT_MERMAID_SHOW_SOURCE)
            )
            config["mermaid_fit_default"] = bool(
                config.get("mermaid_fit_default", DEFAULT_MERMAID_FIT)
            )
            config["global_hotkeys_enabled"] = bool(config.get("global_hotkeys_enabled", True))
            config["hotkey_open_app"] = normalize_hotkey(
                config.get("hotkey_open_app", DEFAULT_HOTKEY_OPEN_APP),
                DEFAULT_HOTKEY_OPEN_APP,
            )
            config["hotkey_convert_clipboard"] = normalize_hotkey(
                config.get("hotkey_convert_clipboard", DEFAULT_HOTKEY_CONVERT_CLIPBOARD),
                DEFAULT_HOTKEY_CONVERT_CLIPBOARD,
            )
            if (
                config["hotkey_open_app"]
                and config["hotkey_convert_clipboard"]
                and config["hotkey_open_app"].lower() == config["hotkey_convert_clipboard"].lower()
            ):
                config["hotkey_convert_clipboard"] = ""
            config["hotkey_convert_mode"] = normalize_hotkey_convert_mode(
                config.get("hotkey_convert_mode", DEFAULT_HOTKEY_CONVERT_MODE)
            )
            config["start_with_windows"] = bool(config.get("start_with_windows", False))
            config["shortcut_lnk_hotkey_enabled"] = bool(
                config.get("shortcut_lnk_hotkey_enabled", False)
            )
            safe_max_mb, safe_margin_mb = normalize_retention_settings(
                config.get("max_library_size_mb", DEFAULT_MAX_LIBRARY_SIZE_MB),
                config.get("cleanup_margin_mb", DEFAULT_CLEANUP_MARGIN_MB),
            )
            config["max_library_size_mb"] = safe_max_mb
            config["cleanup_margin_mb"] = safe_margin_mb

            root_path = Path(config.get("root_dir") or default_root)
            try:
                root_path.mkdir(parents=True, exist_ok=True)
                config["root_dir"] = str(root_path.resolve())
            except Exception as e:
                log_debug(f"Error verificando ruta raíz '{root_path}', recurriendo a default: {e}")
                default_root.mkdir(parents=True, exist_ok=True)
                config["root_dir"] = str(default_root.resolve())
                root_path = default_root

            # Prune ghost entries whose physical HTML files no longer exist on disk
            raw_recents = config.get("recent_conversions", [])
            if not isinstance(raw_recents, list):
                raw_recents = []
            valid_recents = []
            known_paths = set()
            for item in raw_recents:
                if not isinstance(item, dict):
                    continue
                fp_str = item.get("file_path")
                if fp_str:
                    fp = Path(fp_str)
                    if fp.is_file():
                        valid_recents.append(item)
                        try:
                            known_paths.add(str(fp.resolve()).lower())
                        except Exception:
                            pass

            # Discover untracked HTML documents in root_dir (sorted newest first, capped at 10)
            untracked_items = []
            if root_path.exists() and root_path.is_dir():
                candidates = []
                for f in root_path.glob("*.html"):
                    if f.name.lower() in ("index.html", "latest.html"):
                        continue
                    try:
                        resolved_f = str(f.resolve()).lower()
                        if resolved_f not in known_paths:
                            candidates.append((f, f.stat().st_mtime))
                    except Exception:
                        continue

                if candidates:
                    candidates.sort(key=lambda x: x[1], reverse=True)
                    for f, mtime in candidates[:10]:
                        try:
                            dt = datetime.fromtimestamp(mtime)
                            doc_title = extract_title_from_html(f)
                            untracked_items.append(
                                {
                                    "item": {
                                        "title": doc_title,
                                        "filename": f.name,
                                        "file_url": f"file:///{f.resolve().as_posix()}",
                                        "file_path": str(f.resolve()),
                                        "timestamp": dt.strftime("%d/%m/%Y %I:%M %p"),
                                    },
                                    "mtime": mtime,
                                }
                            )
                        except Exception:
                            continue

            if untracked_items:
                untracked_items.sort(key=lambda x: x["mtime"], reverse=True)
                untracked_list = [entry["item"] for entry in untracked_items]
                if not valid_recents:
                    valid_recents = untracked_list
                else:
                    valid_recents.extend(untracked_list)

            config["recent_conversions"] = valid_recents[:10]

            needs_save = (
                (not existed_before)
                or recovered_from_corruption
                or (raw_loaded != config)
            )

            if can_persist and needs_save:
                self.save_config(config)
            elif can_persist and raw_loaded is not None:
                self._last_known_good[cache_key] = copy.deepcopy(config)
                bak_path = _backup_path_for(config_file)
                if not bak_path.exists():
                    try:
                        _atomic_write_json(bak_path, config)
                    except Exception as e:
                        log_debug(f"Aviso creando respaldo inicial config.json.bak: {e}")

            if self._index_generator and (needs_save or not (root_path / "index.html").exists()):
                try:
                    self._index_generator(root_path)
                except Exception:
                    pass

            return copy.deepcopy(config)

    def save_config(self, config: Dict[str, Any]) -> None:
        """Atomically persists config.json and updates the rolling backup."""
        with self._lock:
            config_file = self._get_config_file()
            cache_key = self._cache_key(config_file)
            try:
                _atomic_write_json(config_file, config)
                self._last_known_good[cache_key] = copy.deepcopy(config)
            except Exception as e:
                log_debug(f"Error guardando config.json: {e}")
                return

            try:
                _atomic_write_json(_backup_path_for(config_file), config)
            except Exception as e:
                log_debug(f"Aviso actualizando respaldo config.json.bak: {e}")

    def update_config(
        self, updater: Callable[[Dict[str, Any]], Optional[bool]]
    ) -> Dict[str, Any]:
        """Atomically loads, mutates, and persists config.json under self._lock."""
        with self._lock:
            config = self.get_or_create_config()
            should_save = updater(config)
            if should_save is not False:
                self.save_config(config)
            return copy.deepcopy(config)

    def add_recent_conversion(self, doc_info: Dict[str, Any]) -> None:
        """Prepends a converted document to recent_conversions without duplicates (max 10)."""

        def _prepend(config: Dict[str, Any]) -> None:
            recents = config.get("recent_conversions", [])
            recents = [r for r in recents if r.get("filename") != doc_info.get("filename")]
            recents.insert(
                0,
                {
                    "title": doc_info.get("title"),
                    "filename": doc_info.get("filename"),
                    "file_url": doc_info.get("file_url"),
                    "file_path": doc_info.get("file_path"),
                    "timestamp": doc_info.get("timestamp"),
                },
            )
            config["recent_conversions"] = recents[:10]

        self.update_config(_prepend)
