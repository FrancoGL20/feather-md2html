#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HTTP REST API and static SPA asset request handlers.
Uses HttpRouter to dispatch incoming requests to focused, single-purpose methods.
"""

from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback
from typing import Any, Dict, Optional
from urllib.parse import urlparse
import webbrowser

from md2html.adapters.http.router import HttpRouter
from md2html.adapters.os_win32.hotkeys import validate_hotkey
from md2html.adapters.storage.config_repo import (
    normalize_hotkey_convert_mode,
    normalize_on_convert_action,
)
from md2html.adapters.storage.logger import log_debug, read_recent_logs
from md2html.core.compiler.markdown_parser import (
    DEFAULT_TOC_MAX_LEVEL,
    normalize_toc_max_level,
)
from md2html.core.services.catalog_service import (
    delete_document_from_library,
    generate_index_html,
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
    get_library_stats,
    normalize_retention_settings,
)

router = HttpRouter()

_MIME_TYPES: Dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
}


def _persist_recents_only(rt: Any, mutated_cfg: Dict[str, Any]) -> None:
    """Atomically persists only recent_conversions without clobbering concurrent user settings."""
    new_recents = list(mutated_cfg.get("recent_conversions", []))

    def _apply(latest: Dict[str, Any]) -> None:
        latest["recent_conversions"] = new_recents

    rt.update_config(_apply)


class AppRequestHandler(BaseHTTPRequestHandler):
    """
    HTTP request handler for the desktop SPA and REST API.
    Delegates OS/config state interactions through `runtime_facade` (bound to `app`).
    """

    runtime_facade: Any = None

    @property
    def _rt(self) -> Any:
        if self.runtime_facade is not None:
            return self.runtime_facade
        if "markdown_to_html_app" in sys.modules:
            return sys.modules["markdown_to_html_app"]
        if "app" in sys.modules:
            return sys.modules["app"]
        if "__main__" in sys.modules and hasattr(sys.modules["__main__"], "_lifecycle"):
            return sys.modules["__main__"]
        import markdown_to_html_app

        return markdown_to_html_app

    def log_message(self, format: str, *args: Any) -> None:
        """Suppresses standard stderr HTTP logging for silent background operation."""
        pass

    def send_json(self, data: Dict[str, Any], status: int = 200) -> None:
        """Serializes a dictionary as UTF-8 JSON and writes the HTTP response."""
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_static_file(self, file_path: Path) -> bool:
        """Serves a static file with appropriate MIME headers if it exists."""
        if not file_path.exists() or not file_path.is_file():
            return False
        mime = _MIME_TYPES.get(file_path.suffix.lower(), "application/octet-stream")
        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(content)
        return True

    def _record_request_activity(self) -> str:
        rt = self._rt
        rt.client_connected = True
        rt.last_heartbeat = time.time()
        rt.cancel_scheduled_shutdown(force=False)
        return urlparse(self.path).path

    def do_GET(self) -> None:
        path = self._record_request_activity()
        handler = router.resolve("GET", path)
        if handler is not None:
            handler(self, {})
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        path = self._record_request_activity()
        content_len = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(content_len) if content_len > 0 else b""
        payload: Dict[str, Any] = {}
        if body_bytes:
            try:
                payload = json.loads(body_bytes.decode("utf-8"))
            except Exception:
                pass

        handler = router.resolve("POST", path)
        if handler is not None:
            handler(self, payload)
            return
        self.send_response(404)
        self.end_headers()


# ---------------------------------------------------------------------------
# GET Route Handlers
# ---------------------------------------------------------------------------


@router.get("/", "/index.html")
def _handle_get_spa(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    ui_file = req._rt.UI_DIR / "index.html"
    if not req._serve_static_file(ui_file):
        req.send_response(404)
        req.end_headers()


@router.get("/styles.css", "/ui/styles.css")
def _handle_get_ui_styles(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    css_file = req._rt.UI_DIR / "styles.css"
    if not req._serve_static_file(css_file):
        req.send_response(404)
        req.end_headers()


@router.get("/app.js", "/ui/app.js")
def _handle_get_ui_js(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    js_file = req._rt.UI_DIR / "app.js"
    if not req._serve_static_file(js_file):
        req.send_response(404)
        req.end_headers()


def _handle_get_asset(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    path = urlparse(req.path).path
    rel_name = path[len("/assets/") :]
    assets_dir = req._rt.ASSETS_DIR
    asset_file = (assets_dir / rel_name).resolve()
    if asset_file.exists() and assets_dir in asset_file.parents:
        if req._serve_static_file(asset_file):
            return
    req.send_response(404)
    req.end_headers()


router.add_prefix_route("GET", "/assets/", _handle_get_asset)


@router.get("/favicon.ico")
def _handle_get_favicon(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    assets_dir = req._rt.ASSETS_DIR
    for name in ("app_icon.ico", "app_icon.png"):
        if req._serve_static_file(assets_dir / name):
            return
    req.send_response(404)
    req.end_headers()


@router.get("/api/config")
def _handle_get_config(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    config = req._rt.get_or_create_config()
    req.send_json(config)


@router.get("/api/library-stats")
def _handle_get_library_stats(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    root_dir = Path(config.get("root_dir", str(rt.DEFAULT_ROOT_DIR)))
    stats = get_library_stats(root_dir)
    req.send_json(stats.to_dict())


@router.get("/api/logs")
def _handle_get_logs(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    log_file = req._rt.APP_DIR / "debug_log.txt"
    req.send_json({"logs": read_recent_logs(log_file)})


@router.get("/api/clipboard")
def _handle_get_clipboard(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    text = req._rt.get_clipboard_text()
    req.send_json({"text": text, "length": len(text)})


@router.get("/api/hotkeys-status")
def _handle_get_hotkeys_status(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    req.send_json(req._rt.get_hotkeys_status())


# ---------------------------------------------------------------------------
# POST Route Handlers
# ---------------------------------------------------------------------------


@router.post("/api/heartbeat")
def _handle_post_heartbeat(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    body: Dict[str, Any] = {"status": "alive"}
    lifecycle = getattr(req._rt, "_lifecycle", None)
    if lifecycle is not None and hasattr(lifecycle, "consume_ui_action"):
        pending = lifecycle.consume_ui_action()
        if pending is not None:
            body["pending_action"] = pending
    req.send_json(body)


@router.post("/api/convert-clipboard")
def _handle_post_convert_clipboard(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    mode = payload.get("mode") if isinstance(payload, dict) else None
    result = req._rt.convert_clipboard_now(mode=mode)
    if result.get("success"):
        req.send_json(result, status=200)
        return
    err_text = str(result.get("error", ""))
    status_code = 400 if "vacío" in err_text.lower() else 500
    req.send_json(result, status=status_code)


@router.post("/api/clipboard")
def _handle_post_clipboard(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    text = req._rt.get_clipboard_text()
    req.send_json({"text": text, "length": len(text)})


@router.post("/api/open-app")
def _handle_post_open_app(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    req._rt.open_app_window()
    req.send_json({"status": "opened"})


@router.post("/api/quit-app")
def _handle_post_quit_app(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    req._rt.quit_app_fully()
    req.send_json({"status": "quitting"})


@router.post("/api/close-window")
def _handle_post_close_window(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    closed = req._rt.close_app_window()
    req.send_json({"success": True, "closed": closed})


@router.post("/api/minimize-window")
def _handle_post_minimize_window(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    minimized = req._rt.minimize_app_window()
    req.send_json({"success": True, "minimized": minimized})


@router.post("/api/shutdown")
def _handle_post_shutdown(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    lifecycle = getattr(rt, "_lifecycle", None)
    if lifecycle is not None and getattr(lifecycle, "force_shutdown", False):
        log_debug("Petición /api/shutdown ignorada para bandeja: apagado forzado en curso.")
        req.send_json({"status": "quitting"})
        return
    reason = payload.get("reason", "")
    force = payload.get("force", False)
    cfg = rt.get_or_create_config()

    if (
        reason == "window_unload"
        and not force
        and cfg.get("system_tray_enabled", True)
        and cfg.get("close_to_tray", True)
    ):
        log_debug(
            "Petición /api/shutdown con reason='window_unload'. Modo bandeja activo: preservando servidor."
        )
        should_show_balloon = False
        if rt.tray_instance:
            def _claim_first_notification(latest: Dict[str, Any]) -> Optional[bool]:
                nonlocal should_show_balloon
                if latest.get("first_tray_notification_shown", False):
                    return False
                latest["first_tray_notification_shown"] = True
                should_show_balloon = True
                return True

            rt.update_config(_claim_first_notification)

        if should_show_balloon and rt.tray_instance:
            try:
                rt.tray_instance.show_balloon(
                    title="En segundo plano",
                    message="La aplicación sigue activa en la bandeja del sistema. Haz clic en el icono para abrirla.",
                )
            except Exception:
                pass
        req.send_json({"status": "tray_preserved"})
        return

    delay = (
        float(payload.get("delay", 4.0))
        if isinstance(payload.get("delay"), (int, float))
        else 4.0
    )
    rt.schedule_shutdown(delay=delay)
    req.send_json({"status": "scheduled", "delay": delay})


@router.post("/api/open-logs")
def _handle_post_open_logs(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    log_file = req._rt.APP_DIR / "debug_log.txt"
    try:
        if not log_file.exists():
            log_file.touch()
        os.startfile(str(log_file.resolve()))
        log_debug("POST /api/open-logs: archivo debug_log.txt abierto en el editor del sistema")
        req.send_json({"status": "opened"})
    except Exception as e:
        log_debug(f"Aviso abriendo logs: {e}")
        req.send_json({"error": str(e)}, status=500)


@router.post("/api/adjust-window")
def _handle_post_adjust_window(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    sw = payload.get("screen_w")
    sh = payload.get("screen_h")
    tw, th, px, py = rt.get_dynamic_window_geometry(sw, sh)
    threading.Thread(
        target=rt.find_and_adjust_app_window,
        args=(tw, th, px, py),
        kwargs={"retries": 15},
        daemon=True,
    ).start()
    req.send_json(
        {
            "success": True,
            "target_w": tw,
            "target_h": th,
            "pos_x": px,
            "pos_y": py,
        }
    )


@router.post("/api/config")
def _handle_post_config(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    validated_root_dir: Optional[str] = None
    if "root_dir" in payload and payload["root_dir"]:
        new_root = Path(payload["root_dir"]).resolve()
        try:
            new_root.mkdir(parents=True, exist_ok=True)
            validated_root_dir = str(new_root)
        except Exception as e:
            req.send_json({"error": f"No se pudo crear la carpeta: {e}"}, status=400)
            return

    validated_hotkeys: Dict[str, str] = {}
    for hk_key in ("hotkey_open_app", "hotkey_convert_clipboard"):
        if hk_key in payload:
            raw_hk = payload[hk_key]
            ok, reason, canonical = validate_hotkey("" if raw_hk is None else raw_hk)
            if not ok:
                req.send_json({"error": reason or "Combinación de atajo inválida."}, status=400)
                return
            validated_hotkeys[hk_key] = canonical

    if validated_hotkeys:
        current_cfg = rt.get_or_create_config()
        eff_open = validated_hotkeys.get("hotkey_open_app", current_cfg.get("hotkey_open_app", ""))
        eff_conv = validated_hotkeys.get(
            "hotkey_convert_clipboard", current_cfg.get("hotkey_convert_clipboard", "")
        )
        if eff_open and eff_conv and eff_open.lower() == eff_conv.lower():
            req.send_json(
                {"error": "Ambos atajos globales no pueden usar la misma combinación."},
                status=400,
            )
            return

    def _apply_updates(config: Dict[str, Any]) -> None:
        if validated_root_dir is not None:
            config["root_dir"] = validated_root_dir
        if "auto_open" in payload:
            config["auto_open"] = bool(payload["auto_open"])
        if "on_convert_action" in payload:
            action = normalize_on_convert_action(payload["on_convert_action"])
            config["on_convert_action"] = action
            config["close_on_convert"] = action == "close"
        elif "close_on_convert" in payload:
            close_flag = bool(payload["close_on_convert"])
            config["close_on_convert"] = close_flag
            if close_flag:
                config["on_convert_action"] = "close"
            elif config.get("on_convert_action") == "close":
                config["on_convert_action"] = "none"
        if "read_code_aloud" in payload:
            config["read_code_aloud"] = bool(payload["read_code_aloud"])
        if "toc_max_level" in payload:
            config["toc_max_level"] = normalize_toc_max_level(payload["toc_max_level"])
        if "toc_collapsed" in payload:
            config["toc_collapsed"] = bool(payload["toc_collapsed"])
        if "output_font_size" in payload:
            config["output_font_size"] = normalize_font_size(payload["output_font_size"])
        if "wide_mode" in payload:
            config["wide_mode"] = bool(payload["wide_mode"])
        if "table_default_view" in payload:
            config["table_default_view"] = normalize_table_view(payload["table_default_view"])
        if "table_list_show_headers" in payload:
            config["table_list_show_headers"] = bool(payload["table_list_show_headers"])
        if "table_list_style" in payload:
            config["table_list_style"] = normalize_table_list_style(payload["table_list_style"])
        if "elements_sync_default" in payload:
            config["elements_sync_default"] = bool(payload["elements_sync_default"])
        if "code_wrap_default" in payload:
            config["code_wrap_default"] = bool(payload["code_wrap_default"])
        if "mermaid_show_source_default" in payload:
            config["mermaid_show_source_default"] = bool(payload["mermaid_show_source_default"])
        if "mermaid_fit_default" in payload:
            config["mermaid_fit_default"] = bool(payload["mermaid_fit_default"])
        if "system_tray_enabled" in payload:
            config["system_tray_enabled"] = bool(payload["system_tray_enabled"])
        if "close_to_tray" in payload:
            config["close_to_tray"] = bool(payload["close_to_tray"])
        if "global_hotkeys_enabled" in payload:
            config["global_hotkeys_enabled"] = bool(payload["global_hotkeys_enabled"])
        for hk_key, canonical in validated_hotkeys.items():
            config[hk_key] = canonical
        if "hotkey_convert_mode" in payload:
            config["hotkey_convert_mode"] = normalize_hotkey_convert_mode(
                payload["hotkey_convert_mode"]
            )
        if "start_with_windows" in payload:
            config["start_with_windows"] = bool(payload["start_with_windows"])
        if "shortcut_lnk_hotkey_enabled" in payload:
            config["shortcut_lnk_hotkey_enabled"] = bool(payload["shortcut_lnk_hotkey_enabled"])
        if "auto_cleanup_enabled" in payload:
            config["auto_cleanup_enabled"] = bool(payload["auto_cleanup_enabled"])
        if "max_library_size_mb" in payload or "cleanup_margin_mb" in payload:
            safe_max_mb, safe_margin_mb = normalize_retention_settings(
                payload.get(
                    "max_library_size_mb",
                    config.get("max_library_size_mb", DEFAULT_MAX_LIBRARY_SIZE_MB),
                ),
                payload.get(
                    "cleanup_margin_mb",
                    config.get("cleanup_margin_mb", DEFAULT_CLEANUP_MARGIN_MB),
                ),
            )
            config["max_library_size_mb"] = safe_max_mb
            config["cleanup_margin_mb"] = safe_margin_mb

    config = rt.update_config(_apply_updates)
    integration_keys = {
        "global_hotkeys_enabled",
        "hotkey_open_app",
        "hotkey_convert_clipboard",
        "start_with_windows",
        "shortcut_lnk_hotkey_enabled",
    }
    changed_keys = set(payload.keys()) & integration_keys
    response_payload: Dict[str, Any] = dict(config)
    if changed_keys and hasattr(rt, "sync_system_integrations"):
        response_payload["runtime_status"] = rt.sync_system_integrations(config, changed_keys)
    req.send_json(response_payload)


@router.post("/api/cleanup-library")
def _handle_post_cleanup_library(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    root_dir = Path(config.get("root_dir", str(rt.DEFAULT_ROOT_DIR)))
    dry_run = bool(payload.get("dry_run", False))
    max_mb = payload.get(
        "max_library_size_mb", config.get("max_library_size_mb", DEFAULT_MAX_LIBRARY_SIZE_MB)
    )
    margin_mb = payload.get(
        "cleanup_margin_mb", config.get("cleanup_margin_mb", DEFAULT_CLEANUP_MARGIN_MB)
    )

    summary = execute_retention_cleanup(
        root_dir=root_dir,
        max_size_mb=max_mb,
        margin_mb=margin_mb,
        dry_run=dry_run,
        config=config,
        save_config_fn=lambda c: _persist_recents_only(rt, c),
        regenerate_catalog=True,
        log_fn=log_debug,
    )
    if not dry_run and summary.deleted_count > 0:
        log_debug(
            f"POST /api/cleanup-library: eliminados {summary.deleted_count} documentos antiguos "
            f"({summary.freed_mb:.2f} MB liberados, restante={summary.remaining_mb:.2f} MB)"
        )
    response_data = summary.to_dict()
    response_data["recent_conversions"] = config.get("recent_conversions", [])
    req.send_json(response_data)


@router.post("/api/browse-folder")
def _handle_post_browse_folder(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    chosen = rt.choose_folder_native(config.get("root_dir", ""))
    if chosen:
        chosen_p = Path(chosen).resolve()
        chosen_p.mkdir(parents=True, exist_ok=True)
        rt.update_config(lambda latest: latest.__setitem__("root_dir", str(chosen_p)))
        log_debug(f"POST /api/browse-folder: nueva ruta raíz '{chosen_p}'")
        req.send_json({"chosen_path": str(chosen_p)})
    else:
        req.send_json({"chosen_path": None})


@router.post("/api/browse-file")
def _handle_post_browse_file(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    chosen = req._rt.choose_file_native()
    if chosen:
        chosen_p = Path(chosen).resolve()
        log_debug(f"POST /api/browse-file: archivo seleccionado '{chosen_p.name}'")
        req.send_json({"file_path": str(chosen_p), "filename": chosen_p.name})
    else:
        req.send_json({"file_path": None})


@router.post("/api/convert")
def _handle_post_convert(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    t0 = time.time()
    config = rt.get_or_create_config()
    root_dir = config.get("root_dir", str(rt.DEFAULT_ROOT_DIR))
    custom_title = payload.get("custom_title", "").strip() or None
    auto_open = payload.get("auto_open", config.get("auto_open", True))
    read_code_aloud = bool(payload.get("read_code_aloud", config.get("read_code_aloud", False)))
    toc_max_level = normalize_toc_max_level(
        payload.get("toc_max_level", config.get("toc_max_level", DEFAULT_TOC_MAX_LEVEL))
    )
    toc_collapsed = bool(payload.get("toc_collapsed", config.get("toc_collapsed", False)))
    output_font_size = normalize_font_size(
        payload.get("output_font_size", config.get("output_font_size", DEFAULT_FONT_SIZE))
    )
    wide_mode = bool(payload.get("wide_mode", config.get("wide_mode", False)))
    table_default_view = normalize_table_view(
        payload.get("table_default_view", config.get("table_default_view", DEFAULT_TABLE_VIEW))
    )
    table_list_show_headers = bool(
        payload.get(
            "table_list_show_headers",
            config.get("table_list_show_headers", DEFAULT_TABLE_LIST_SHOW_HEADERS),
        )
    )
    table_list_style = normalize_table_list_style(
        payload.get("table_list_style", config.get("table_list_style", DEFAULT_TABLE_LIST_STYLE))
    )
    elements_sync_default = bool(
        payload.get(
            "elements_sync_default",
            config.get("elements_sync_default", DEFAULT_ELEMENTS_SYNC),
        )
    )
    code_wrap_default = bool(
        payload.get("code_wrap_default", config.get("code_wrap_default", DEFAULT_CODE_WRAP))
    )
    mermaid_show_source_default = bool(
        payload.get(
            "mermaid_show_source_default",
            config.get("mermaid_show_source_default", DEFAULT_MERMAID_SHOW_SOURCE),
        )
    )
    mermaid_fit_default = bool(
        payload.get("mermaid_fit_default", config.get("mermaid_fit_default", DEFAULT_MERMAID_FIT))
    )

    md_content = ""
    input_file = payload.get("file_path")
    if input_file and Path(input_file).exists():
        try:
            with open(input_file, "r", encoding="utf-8-sig", errors="replace") as f:
                md_content = f.read()
            log_debug(
                f"POST /api/convert: archivo '{Path(input_file).name}' ({len(md_content)} caracteres)"
            )
        except Exception as e:
            log_debug(f"ERROR leyendo archivo {input_file}: {e}")
            req.send_json({"error": f"Error leyendo el archivo: {e}"}, status=400)
            return
    else:
        md_content = payload.get("text", "")
        sample = md_content[:50].replace("\n", " ") if md_content else ""
        log_debug(f"POST /api/convert: texto ({len(md_content)} caracteres) - '{sample}'")

    if not md_content.strip():
        log_debug("Aviso en /api/convert: texto vacío recibido")
        req.send_json({"error": "No se recibió texto Markdown para convertir."}, status=400)
        return

    try:
        res = convert_and_update_library(
            md_text=md_content,
            root_dir_str=root_dir,
            custom_title=custom_title,
            input_file_path=input_file,
            read_code_aloud=read_code_aloud,
            toc_max_level=toc_max_level,
            toc_collapsed=toc_collapsed,
            output_font_size=output_font_size,
            wide_mode=wide_mode,
            table_default_view=table_default_view,
            table_list_show_headers=table_list_show_headers,
            table_list_style=table_list_style,
            elements_sync_default=elements_sync_default,
            code_wrap_default=code_wrap_default,
            mermaid_show_source_default=mermaid_show_source_default,
            mermaid_fit_default=mermaid_fit_default,
        )
        rt.add_recent_conversion(res)

        if config.get("auto_cleanup_enabled", False):
            updated_cfg = rt.get_or_create_config()
            cleanup = execute_retention_cleanup(
                root_dir=Path(res["root_dir"]),
                max_size_mb=updated_cfg.get("max_library_size_mb", DEFAULT_MAX_LIBRARY_SIZE_MB),
                margin_mb=updated_cfg.get("cleanup_margin_mb", DEFAULT_CLEANUP_MARGIN_MB),
                protected_filenames={res["filename"]},
                dry_run=False,
                config=updated_cfg,
                save_config_fn=lambda c: _persist_recents_only(rt, c),
                regenerate_catalog=True,
                log_fn=log_debug,
            )
            res["cleanup"] = cleanup.to_dict()
            if cleanup.deleted_count > 0:
                log_debug(
                    f"Retención automática: eliminados {cleanup.deleted_count} documentos antiguos "
                    f"({cleanup.freed_mb:.2f} MB liberados, restante={cleanup.remaining_mb:.2f} MB)"
                )

        elapsed_ms = (time.time() - t0) * 1000
        log_debug(
            f"Conversión exitosa en {elapsed_ms:.1f}ms: '{res.get('title')}' -> {res.get('filename')}"
        )

        if auto_open:
            try:
                webbrowser.open(res["file_url"])
            except Exception as we:
                log_debug(f"Aviso: Error abriendo navegador: {we}")

        req.send_json(res)
    except Exception as e:
        err_tb = traceback.format_exc()
        log_debug(
            f"ERROR CRÍTICO en conversión tras {(time.time() - t0) * 1000:.1f}ms: {e}\n{err_tb}"
        )
        req.send_json({"error": f"Error en la conversión: {e}"}, status=500)


@router.post("/api/open-file")
def _handle_post_open_file(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    url = payload.get("url", "")
    if url:
        try:
            webbrowser.open(url)
            req.send_json({"status": "opened"})
        except Exception as e:
            req.send_json({"error": str(e)}, status=500)
    else:
        req.send_json({"error": "No URL provided"}, status=400)


@router.post("/api/open-folder")
def _handle_post_open_folder(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    rdir = config.get("root_dir", str(rt.DEFAULT_ROOT_DIR))
    try:
        os.startfile(rdir)
        req.send_json({"status": "opened"})
    except Exception as e:
        req.send_json({"error": str(e)}, status=500)


@router.post("/api/open-index")
def _handle_post_open_index(req: AppRequestHandler, _payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    rdir = Path(config.get("root_dir", str(rt.DEFAULT_ROOT_DIR)))
    index_path = rdir / "index.html"
    if not index_path.exists():
        generate_index_html(rdir)
    index_url = f"file:///{index_path.resolve().as_posix()}"
    try:
        webbrowser.open(index_url)
        req.send_json({"status": "opened", "url": index_url})
    except Exception as e:
        req.send_json({"error": str(e)}, status=500)


@router.post("/api/delete-document")
def _handle_post_delete_document(req: AppRequestHandler, payload: Dict[str, Any]) -> None:
    rt = req._rt
    config = rt.get_or_create_config()
    root_dir = Path(config.get("root_dir", str(rt.DEFAULT_ROOT_DIR)))
    filename = payload.get("filename", "").strip()
    file_path_str = payload.get("file_path", "").strip()

    status_code, response_body = delete_document_from_library(
        root_dir=root_dir,
        filename=filename,
        file_path_str=file_path_str,
        config=config,
        save_config_fn=lambda c: _persist_recents_only(rt, c),
    )
    req.send_json(response_body, status=status_code)
