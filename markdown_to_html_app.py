#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Markdown to HTML — Desktop Application Entrypoint.
Composes the Hexagonal Architecture adapters (`md2html.adapters`) and core
services (`md2html.core.services`) to run the local HTTP server, native Chromium
window, and Windows System Tray controller.
"""

import argparse
import atexit
from datetime import datetime
import faulthandler
from http.server import HTTPServer, ThreadingHTTPServer
import os
from pathlib import Path
import sys
import threading
import time
import traceback
import types
from typing import Any, Callable, Dict, List, Optional, Set
import webbrowser

# Configure stdout for UTF-8 on Windows (safe for pythonw where stdout is None)
if sys.stdout and getattr(sys.stdout, "encoding", None):
    try:
        if sys.stdout.encoding.lower() != "utf-8":
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Ensure that both 'markdown_to_html_app' and legacy 'app' resolve to the exact
# same module object and lifecycle state regardless of how the process was launched.
if __name__ == "__main__":
    sys.modules["markdown_to_html_app"] = sys.modules["__main__"]
    sys.modules["app"] = sys.modules["__main__"]
else:
    sys.modules.setdefault("app", sys.modules[__name__])

from md2html.adapters.http import AppRequestHandler
from md2html.adapters.os_win32 import (
    DEFAULT_HOTKEY_CONVERT_CLIPBOARD,
    DEFAULT_HOTKEY_OPEN_APP,
    DEFAULT_PORT,
    SINGLE_INSTANCE_MUTEX_NAME,
    GlobalHotkeyManager,
    TrayManager,
    acquire_single_instance_lock as _acquire_mutex,
    choose_file_native,
    choose_folder_native,
    close_app_window as _close_hwnd,
    ensure_aumid_registered,
    find_and_adjust_app_window as _adjust_hwnd,
    find_app_hwnds,
    find_free_port,
    get_clipboard_text,
    get_dynamic_window_geometry,
    get_fixed_window_geometry,
    get_server_port,
    is_app_window_alive as _check_hwnd_alive,
    is_autostart_enabled,
    launch_desktop_window as _launch_chromium,
    minimize_app_window as _minimize_hwnd,
    open_or_restore_app_window,
    set_autostart_enabled,
    set_process_aumid,
    show_native_notification,
    sync_lnk_hotkeys,
)
from md2html.adapters.storage import (
    JsonConfigRepository,
    extract_title_from_html,
    log_debug,
)
from md2html.adapters.storage.config_repo import normalize_hotkey_convert_mode
from md2html.core.compiler.markdown_parser import (
    DEFAULT_TOC_MAX_LEVEL,
    normalize_toc_max_level,
)
from md2html.core.services import (
    AppLifecycleState,
    generate_index_html,
    run_watchdog_loop,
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
    convert_and_update_library,
    normalize_font_size,
    normalize_table_list_style,
    normalize_table_view,
)
from md2html.core.services.retention_service import (
    DEFAULT_CLEANUP_MARGIN_MB,
    DEFAULT_MAX_LIBRARY_SIZE_MB,
    execute_retention_cleanup,
)

APP_DIR = Path(__file__).resolve().parent
UI_DIR = APP_DIR / "ui"
ASSETS_DIR = APP_DIR / "assets"
CONFIG_FILE = APP_DIR / "config.json"
CONFIG_TEMPLATE_FILE = APP_DIR / "config.template.json"
DEFAULT_ROOT_DIR = Path.home() / "Downloads" / "Markdown_HTML_Library"

# Encapsulated application lifecycle state and configuration repository
_lifecycle = AppLifecycleState(default_port=DEFAULT_PORT)

_config_repo = JsonConfigRepository(
    config_file_getter=lambda: CONFIG_FILE,
    template_file_getter=lambda: CONFIG_TEMPLATE_FILE,
    default_root_getter=lambda: DEFAULT_ROOT_DIR,
    index_generator=generate_index_html,
)


def get_or_create_config() -> Dict[str, Any]:
    """Loads or initializes config.json and synchronizes physical library history."""
    return _config_repo.get_or_create_config()


def save_config(config: Dict[str, Any]) -> None:
    """Persists configuration dictionary to CONFIG_FILE."""
    _config_repo.save_config(config)


def update_config(updater: Callable[[Dict[str, Any]], Optional[bool]]) -> Dict[str, Any]:
    """Atomically loads, updates, and persists configuration under the repository lock."""
    return _config_repo.update_config(updater)


def add_recent_conversion(doc_info: Dict[str, Any]) -> None:
    """Adds a converted document entry to recent_conversions history."""
    _config_repo.add_recent_conversion(doc_info)


def schedule_shutdown(delay: float = 4.0, force: bool = False) -> None:
    """Schedules a deferred server shutdown."""
    _lifecycle.schedule_shutdown(delay=delay, force=force)


def cancel_scheduled_shutdown(force: bool = True) -> None:
    """Cancels any pending scheduled server shutdown."""
    _lifecycle.cancel_scheduled_shutdown(force=force)


def acquire_single_instance_lock(wake_endpoint: str = "/api/open-app") -> Any:
    """Acquires the Windows Named Mutex or wakes the existing application instance."""
    return _acquire_mutex(
        SINGLE_INSTANCE_MUTEX_NAME,
        DEFAULT_PORT,
        wake_endpoint=wake_endpoint,
    )


def minimize_app_window() -> bool:
    """Minimizes the active application window to the taskbar."""
    return _minimize_hwnd(_lifecycle, find_hwnds_fn=find_app_hwnds)


def close_app_window(
    include_discovered: bool = False,
    ensure_closed: bool = False,
) -> bool:
    """Closes the active application window while preserving the tray and background server."""
    return _close_hwnd(
        _lifecycle,
        find_hwnds_fn=find_app_hwnds,
        include_discovered=include_discovered,
        ensure_closed=ensure_closed,
    )


def is_app_window_alive() -> Optional[bool]:
    """Checks whether the native application window exists in the OS."""
    return _check_hwnd_alive(_lifecycle, find_hwnds_fn=find_app_hwnds)


def find_and_adjust_app_window(
    target_w: int,
    target_h: int,
    pos_x: Optional[int] = None,
    pos_y: Optional[int] = None,
    retries: int = 25,
) -> bool:
    """Finds the active application HWND and adjusts its geometry."""
    return _adjust_hwnd(_lifecycle, target_w, target_h, pos_x, pos_y, retries=retries)


def launch_desktop_window(port: int) -> None:
    """Launches the Chromium --app window pointed at the local loopback server."""
    _launch_chromium(port, _lifecycle, adjust_window_fn=find_and_adjust_app_window)


def open_app_window() -> bool:
    """Restores the existing application window or launches a new one."""
    return open_or_restore_app_window(
        _lifecycle,
        find_hwnds_fn=find_app_hwnds,
        launch_window_fn=launch_desktop_window,
    )


def open_documents_folder() -> None:
    """Opens the configured library root directory in Windows Explorer."""
    cfg = get_or_create_config()
    r_dir = cfg.get("root_dir", "")
    if r_dir and Path(r_dir).exists():
        try:
            os.startfile(r_dir)
        except Exception as e:
            log_debug(f"Error abriendo carpeta desde tray: {e}")


def open_library_index() -> None:
    """Opens the library catalog index.html in the default system browser."""
    cfg = get_or_create_config()
    idx_file = Path(cfg.get("root_dir", "")) / "index.html"
    if idx_file.exists():
        webbrowser.open(f"file:///{idx_file.resolve().as_posix()}")
    else:
        open_documents_folder()


def _annotate_lnk_coordination(
    hotkeys_status: Dict[str, Dict[str, Any]],
    lnk_enabled: bool,
) -> Dict[str, Dict[str, Any]]:
    """Annotates open_app conflict as handled_by_lnk when Windows .lnk shortcut owns the combo."""
    result = {k: dict(v) for k, v in hotkeys_status.items()}
    if lnk_enabled and "open_app" in result:
        oa = result["open_app"]
        if oa.get("error") == "conflict" and oa.get("combo"):
            oa["handled_by_lnk"] = True
    return result


def apply_hotkey_config(cfg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Applies hotkey bindings from config to the live GlobalHotkeyManager (if running)."""
    enabled = bool(cfg.get("global_hotkeys_enabled", True))
    bindings = {
        "open_app": str(cfg.get("hotkey_open_app", DEFAULT_HOTKEY_OPEN_APP) or ""),
        "convert_clipboard": str(
            cfg.get("hotkey_convert_clipboard", DEFAULT_HOTKEY_CONVERT_CLIPBOARD) or ""
        ),
    }
    lnk_enabled = bool(cfg.get("shortcut_lnk_hotkey_enabled", False))
    mgr = _lifecycle.hotkey_manager
    if mgr is not None:
        raw_status = mgr.update_hotkeys(bindings, enabled=enabled)
    else:
        raw_status = {
            action: {
                "combo": bindings[action],
                "registered": False,
                "enabled": enabled,
                "error": None,
                "win32_error": 0,
            }
            for action in ("open_app", "convert_clipboard")
        }
    return _annotate_lnk_coordination(raw_status, lnk_enabled)


def get_hotkeys_status() -> Dict[str, Any]:
    """Returns live global hotkey registration status plus Windows integration states."""
    cfg = get_or_create_config()
    enabled = bool(cfg.get("global_hotkeys_enabled", True))
    lnk_enabled = bool(cfg.get("shortcut_lnk_hotkey_enabled", False))
    mgr = _lifecycle.hotkey_manager
    if mgr is not None:
        raw_status = mgr.get_status()
    else:
        raw_status = {
            "open_app": {
                "combo": str(cfg.get("hotkey_open_app", DEFAULT_HOTKEY_OPEN_APP) or ""),
                "registered": False,
                "enabled": enabled,
                "error": None,
                "win32_error": 0,
            },
            "convert_clipboard": {
                "combo": str(
                    cfg.get("hotkey_convert_clipboard", DEFAULT_HOTKEY_CONVERT_CLIPBOARD) or ""
                ),
                "registered": False,
                "enabled": enabled,
                "error": None,
                "win32_error": 0,
            },
        }
    return {
        "enabled": enabled,
        "hotkeys": _annotate_lnk_coordination(raw_status, lnk_enabled),
        "autostart_active": is_autostart_enabled(),
        "lnk_hotkey_enabled": lnk_enabled,
        "manager_running": bool(mgr and getattr(mgr, "is_running", False)),
    }


def sync_system_integrations(cfg: Dict[str, Any], changed_keys: Set[str]) -> Dict[str, Any]:
    """Applies live OS integration updates (autostart, .lnk hotkeys, RegisterHotKey)."""
    errors: List[str] = []

    if "start_with_windows" in changed_keys:
        ok, err = set_autostart_enabled(bool(cfg.get("start_with_windows", False)), APP_DIR)
        if not ok and err:
            log_debug(f"Aviso actualizando inicio automático: {err}")
            errors.append(err)

    lnk_result: Optional[Dict[str, Any]] = None
    lnk_enabled = bool(cfg.get("shortcut_lnk_hotkey_enabled", False))
    if "shortcut_lnk_hotkey_enabled" in changed_keys or (
        "hotkey_open_app" in changed_keys and lnk_enabled
    ):
        open_combo = str(cfg.get("hotkey_open_app", "") or "")
        lnk_result = sync_lnk_hotkeys(open_combo, enabled=lnk_enabled)
        if not lnk_result.get("success") and lnk_result.get("error"):
            log_debug(f"Aviso sincronizando atajo .lnk: {lnk_result['error']}")
            errors.append(str(lnk_result["error"]))

    hotkey_keys = {
        "global_hotkeys_enabled",
        "hotkey_open_app",
        "hotkey_convert_clipboard",
        "shortcut_lnk_hotkey_enabled",
    }
    if changed_keys & hotkey_keys:
        apply_hotkey_config(cfg)

    status = get_hotkeys_status()
    if lnk_result is not None:
        status["lnk_sync"] = lnk_result
    if errors:
        status["errors"] = errors
    return status


def _persist_recents_only_app(mutated_cfg: Dict[str, Any]) -> None:
    """Atomically persists only recent_conversions without clobbering concurrent settings."""
    new_recents = list(mutated_cfg.get("recent_conversions", []))

    def _apply(latest: Dict[str, Any]) -> None:
        latest["recent_conversions"] = new_recents

    update_config(_apply)


def _show_tray_balloon_safe(
    title: str,
    message: str,
    attribution: str = "",
    launch_url: str = "",
) -> None:
    try:
        show_native_notification(
            title=title,
            message=message,
            attribution=attribution,
            launch_url=launch_url,
            fallback_tray=_lifecycle.tray_instance,
            app_dir=APP_DIR,
            async_dispatch=True,
            log_callback=log_debug,
        )
    except Exception:
        pass


def convert_clipboard_now(mode: Optional[str] = None) -> Dict[str, Any]:
    """
    Converts the current Windows clipboard Markdown according to configured mode:
    - 'window': queues 'paste_and_convert' for the UI and restores/opens the app window.
    - 'silent': compiles directly in background, updates library/recents, opens HTML if auto_open,
      and notifies via system tray balloon.
    """
    cfg = get_or_create_config()
    effective_mode = (
        normalize_hotkey_convert_mode(mode)
        if mode is not None
        else normalize_hotkey_convert_mode(cfg.get("hotkey_convert_mode", "silent"))
    )

    if effective_mode == "window":
        queued = _lifecycle.enqueue_ui_action("paste_and_convert")
        open_app_window()
        return {
            "success": True,
            "mode": "window",
            "dispatched": True,
            "pending_action": queued,
        }

    t0 = time.time()
    md_text = get_clipboard_text()
    if not md_text or not md_text.strip():
        msg = "El portapapeles está vacío o no contiene texto."
        log_debug(f"convert_clipboard_now (silent): {msg}")
        _show_tray_balloon_safe(
            "Portapapeles vacío",
            msg,
            attribution="Markdown to HTML",
        )
        return {"success": False, "mode": "silent", "error": msg}

    try:
        root_dir = cfg.get("root_dir", str(DEFAULT_ROOT_DIR))
        res = convert_and_update_library(
            md_text=md_text,
            root_dir_str=root_dir,
            read_code_aloud=bool(cfg.get("read_code_aloud", False)),
            toc_max_level=normalize_toc_max_level(
                cfg.get("toc_max_level", DEFAULT_TOC_MAX_LEVEL)
            ),
            toc_collapsed=bool(cfg.get("toc_collapsed", False)),
            output_font_size=normalize_font_size(
                cfg.get("output_font_size", DEFAULT_FONT_SIZE)
            ),
            wide_mode=bool(cfg.get("wide_mode", False)),
            table_default_view=normalize_table_view(
                cfg.get("table_default_view", DEFAULT_TABLE_VIEW)
            ),
            table_list_show_headers=bool(
                cfg.get("table_list_show_headers", DEFAULT_TABLE_LIST_SHOW_HEADERS)
            ),
            table_list_style=normalize_table_list_style(
                cfg.get("table_list_style", DEFAULT_TABLE_LIST_STYLE)
            ),
            elements_sync_default=bool(
                cfg.get("elements_sync_default", DEFAULT_ELEMENTS_SYNC)
            ),
            code_wrap_default=bool(cfg.get("code_wrap_default", DEFAULT_CODE_WRAP)),
            mermaid_show_source_default=bool(
                cfg.get("mermaid_show_source_default", DEFAULT_MERMAID_SHOW_SOURCE)
            ),
            mermaid_fit_default=bool(cfg.get("mermaid_fit_default", DEFAULT_MERMAID_FIT)),
        )
        add_recent_conversion(res)

        if cfg.get("auto_cleanup_enabled", False):
            updated_cfg = get_or_create_config()
            cleanup = execute_retention_cleanup(
                root_dir=Path(res["root_dir"]),
                max_size_mb=updated_cfg.get("max_library_size_mb", DEFAULT_MAX_LIBRARY_SIZE_MB),
                margin_mb=updated_cfg.get("cleanup_margin_mb", DEFAULT_CLEANUP_MARGIN_MB),
                protected_filenames={res["filename"]},
                dry_run=False,
                config=updated_cfg,
                save_config_fn=_persist_recents_only_app,
                regenerate_catalog=True,
                log_fn=log_debug,
            )
            res["cleanup"] = cleanup.to_dict()

        elapsed_ms = (time.time() - t0) * 1000
        log_debug(
            f"convert_clipboard_now (silent) exitoso en {elapsed_ms:.1f}ms: "
            f"'{res.get('title')}' -> {res.get('filename')}"
        )

        if cfg.get("auto_open", True):
            try:
                webbrowser.open(res["file_url"])
            except Exception as we:
                log_debug(f"Aviso abriendo navegador tras atajo: {we}")

        _show_tray_balloon_safe(
            "HTML generado",
            res.get("title", "Documento"),
            attribution=f"{elapsed_ms:.0f} ms · Biblioteca actualizada",
            launch_url=res.get("file_url", ""),
        )
        res["mode"] = "silent"
        res["elapsed_ms"] = round(elapsed_ms, 1)
        return res
    except Exception as exc:
        err_msg = f"Error convirtiendo portapapeles: {exc}"
        log_debug(f"ERROR en convert_clipboard_now (silent): {exc}\n{traceback.format_exc()}")
        _show_tray_balloon_safe(
            "Error al convertir",
            str(exc),
            attribution="Markdown to HTML",
        )
        return {"success": False, "mode": "silent", "error": err_msg}


def quit_app_fully() -> None:
    """Closes the main UI window, stops hotkeys/tray, and schedules an immediate forced shutdown."""
    log_debug("quit_app_fully() invocado: cerrando ventana UI, hotkeys, tray y servidor...")
    _lifecycle.force_shutdown = True
    try:
        _lifecycle.enqueue_ui_action("close_window")
    except Exception:
        pass
    try:
        close_app_window(include_discovered=True, ensure_closed=True)
    except Exception as e:
        log_debug(f"Aviso cerrando ventana UI en quit_app_fully: {e}")
    if _lifecycle.hotkey_manager:
        try:
            _lifecycle.hotkey_manager.stop()
        except Exception as e:
            log_debug(f"Aviso deteniendo GlobalHotkeyManager en quit_app_fully: {e}")
    if _lifecycle.tray_instance:
        try:
            _lifecycle.tray_instance.stop()
        except Exception as e:
            log_debug(f"Aviso deteniendo tray en quit_app_fully: {e}")
    schedule_shutdown(0.1, force=True)


def watchdog_thread(server: HTTPServer) -> None:
    """Runs the background lifecycle watchdog loop for the given HTTPServer."""
    run_watchdog_loop(
        server=server,
        state=_lifecycle,
        is_window_alive_fn=is_app_window_alive,
        get_config_fn=get_or_create_config,
    )


def _install_diagnostics() -> None:
    """
    Installs process-level diagnostics so that silent deaths of the windowless
    `pythonw.exe` process leave a trace (native crashes, uncaught thread errors, exit).
    """
    try:
        fault_file = open(APP_DIR / "crash_native.txt", "a", buffering=1, encoding="utf-8")
        faulthandler.enable(file=fault_file, all_threads=True)
        _lifecycle.fault_log_file = fault_file
    except Exception as e:
        log_debug(f"Aviso activando faulthandler: {e}")

    def _thread_hook(args: Any) -> None:
        log_debug(
            f"Excepción no controlada en hilo '{getattr(args.thread, 'name', '?')}': "
            f"{''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))}"
        )

    threading.excepthook = _thread_hook
    atexit.register(
        lambda: log_debug(
            f"Proceso finalizando (apagado intencional={_lifecycle.intentional_shutdown})."
        )
    )


def _parse_cli_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--tray", action="store_true")
    parser.add_argument("--convert-clipboard", action="store_true")
    args, _unknown = parser.parse_known_args(argv)
    return args


def main() -> None:
    """Application entrypoint: acquires lock, starts HTTP server, tray, hotkeys, and UI window."""
    cli_args = _parse_cli_args()
    log_debug(
        f"--- Inicio de main() (tray={cli_args.tray}, convert_clipboard={cli_args.convert_clipboard}) ---"
    )
    _install_diagnostics()
    set_process_aumid()
    ensure_aumid_registered(APP_DIR)

    wake_endpoint = "/api/convert-clipboard" if cli_args.convert_clipboard else "/api/open-app"
    _lifecycle.app_single_instance_mutex = acquire_single_instance_lock(wake_endpoint=wake_endpoint)
    if _lifecycle.app_single_instance_mutex is None:
        log_debug("Proceso secundario finalizado: instancia primaria ya activa.")
        sys.exit(0)

    cfg = get_or_create_config()
    log_debug("Configuración obtenida/creada")
    port = get_server_port()
    _lifecycle.current_server_port = port
    log_debug(f"Puerto asignado: {port}")
    _lifecycle.record_activity()
    _lifecycle.client_connected = False

    AppRequestHandler.runtime_facade = sys.modules[__name__]
    server = ThreadingHTTPServer(("127.0.0.1", port), AppRequestHandler)
    _lifecycle.server_instance = server
    log_debug("ThreadingHTTPServer instanciado")

    t_watchdog = threading.Thread(target=watchdog_thread, args=(server,), daemon=True)
    t_watchdog.start()
    log_debug("Watchdog iniciado en hilo daemon")

    if cfg.get("system_tray_enabled", True):
        try:
            icon_path = ASSETS_DIR / "app_icon.ico"
            _lifecycle.tray_instance = TrayManager(
                icon_path=icon_path,
                tooltip="Markdown to HTML — Desktop App",
                on_open_app=open_app_window,
                on_open_folder=open_documents_folder,
                on_open_index=open_library_index,
                on_quit=quit_app_fully,
                on_convert_clipboard=convert_clipboard_now,
                log_callback=log_debug,
            )
            _lifecycle.tray_instance.start()
            log_debug("TrayManager iniciado en hilo daemon")
        except Exception as e:
            log_debug(f"Aviso al iniciar TrayManager: {e}")

    try:
        _lifecycle.hotkey_manager = GlobalHotkeyManager(
            on_open_app=open_app_window,
            on_convert_clipboard=convert_clipboard_now,
            bindings={
                "open_app": cfg.get("hotkey_open_app", DEFAULT_HOTKEY_OPEN_APP),
                "convert_clipboard": cfg.get(
                    "hotkey_convert_clipboard", DEFAULT_HOTKEY_CONVERT_CLIPBOARD
                ),
            },
            enabled=bool(cfg.get("global_hotkeys_enabled", True)),
            log_callback=log_debug,
        )
        _lifecycle.hotkey_manager.start()
        log_debug("GlobalHotkeyManager iniciado en hilo daemon")
    except Exception as e:
        log_debug(f"Aviso al iniciar GlobalHotkeyManager: {e}")

    if cli_args.convert_clipboard:
        log_debug("Ejecutando conversión inicial desde portapapeles (--convert-clipboard)...")
        threading.Thread(target=convert_clipboard_now, daemon=True).start()
    elif cli_args.tray:
        log_debug("Inicio silencioso en bandeja (--tray): omitiendo apertura inicial de ventana.")
    else:
        log_debug(f"Llamando a launch_desktop_window({port})...")
        launch_desktop_window(port)
        log_debug("launch_desktop_window completado")

    log_debug("Entrando a server.serve_forever()...")
    try:
        while True:
            try:
                server.serve_forever()
                log_debug("server.serve_forever() terminó de forma natural")
            except Exception as e:
                log_debug(f"Excepción en serve_forever: {e}\n{traceback.format_exc()}")
            if _lifecycle.intentional_shutdown:
                break
            # Salida inesperada del bucle HTTP: se reanuda para que la app no quede "sorda"
            log_debug("serve_forever() terminó SIN apagado intencional. Reanudando servidor...")
            time.sleep(0.5)
    finally:
        log_debug("Bloque finally de main(): cerrando servidor, hotkeys y tray")
        if _lifecycle.hotkey_manager:
            try:
                _lifecycle.hotkey_manager.stop()
            except Exception:
                pass
        if _lifecycle.tray_instance:
            try:
                _lifecycle.tray_instance.stop()
            except Exception:
                pass
        if _lifecycle.app_single_instance_mutex:
            try:
                import ctypes

                ctypes.windll.kernel32.CloseHandle(_lifecycle.app_single_instance_mutex)
            except Exception:
                pass
        server.server_close()


class _AppModuleProxy(types.ModuleType):
    """
    Module-level property proxy bridging legacy attribute access (e.g. in tests)
    directly to the encapsulated `AppLifecycleState` instance (`_lifecycle`).
    """

    _STATE_FIELDS = frozenset(
        {
            "last_heartbeat",
            "server_instance",
            "client_connected",
            "tracked_app_hwnds",
            "shutdown_scheduled_time",
            "initial_window_detected",
            "tray_instance",
            "hotkey_manager",
            "current_server_port",
            "app_single_instance_mutex",
        }
    )

    def __getattr__(self, name: str) -> Any:
        if name in self._STATE_FIELDS:
            return getattr(_lifecycle, name)
        raise AttributeError(f"module '{__name__}' has no attribute '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        if name in self._STATE_FIELDS:
            setattr(_lifecycle, name, value)
        else:
            super().__setattr__(name, value)


sys.modules[__name__].__class__ = _AppModuleProxy


def run_entrypoint() -> None:
    """Runs main() and records any fatal startup traceback to crash_log.txt."""
    try:
        main()
    except Exception:
        crash_file = APP_DIR / "crash_log.txt"
        with open(crash_file, "a", encoding="utf-8") as f:
            f.write(f"\n--- CRASH {datetime.now()} ---\n")
            f.write(traceback.format_exc())


if __name__ == "__main__":
    run_entrypoint()
