#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Integration tests for HTTP Server API Endpoints (app.py).
Tests REST endpoints, status codes, JSON request/response bodies,
headers, file conversions, deletions, and error cases over live loopback HTTP.
"""

import os
import sys
import json
import time
import socket
import threading
import unittest
import urllib.request
import urllib.error
from http.server import HTTPServer, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

# Add app directory to sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import app
import md_engine
from tests.test_helpers import IsolatedEnvironmentTestCase


class TestAppAPI(IsolatedEnvironmentTestCase):
    """Live HTTP Server integration test suite."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def setUp(self):
        super().setUp()
        # Bind server to port 0 (OS allocates free ephemeral port)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.AppRequestHandler)
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        
        # Start server in background thread
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        super().tearDown()

    def _http_get(self, path: str):
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                status = response.status
                headers = dict(response.headers)
                body = response.read()
                return status, headers, body
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
                return e.code, dict(e.headers), body
            finally:
                e.close()

    def _http_post_json(self, path: str, payload: dict = None):
        url = f"{self.base_url}{path}"
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                status = response.status
                headers = dict(response.headers)
                body = response.read()
                try:
                    data = json.loads(body.decode("utf-8"))
                except Exception:
                    data = body
                return status, headers, data
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
                try:
                    data = json.loads(body.decode("utf-8"))
                except Exception:
                    data = body
                return e.code, dict(e.headers), data
            finally:
                e.close()

    def test_get_root_serves_spa_html(self):
        status, headers, body = self._http_get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        body_text = body.decode("utf-8")
        self.assertIn("<title>", body_text)
        self.assertIn("Markdown", body_text)
        self.assertIn("pasteAndConvertBtn", body_text)
        self.assertIn("dual-action-grid", body_text)
        self.assertIn("page-wrap", body_text)
        self.assertIn("editor-column", body_text)
        self.assertIn('class="sidebar"', body_text)
        self.assertIn("settingsBtn", body_text)
        self.assertIn("preferencesPopover", body_text)
        self.assertIn("onConvertActionSelect", body_text)
        self.assertIn("readCodeAloudToggle", body_text)
        self.assertIn("tocMaxLevelSelect", body_text)
        self.assertIn("tocCollapsedToggle", body_text)
        self.assertIn("autoCleanupToggle", body_text)
        self.assertIn("maxSizeMbInput", body_text)
        self.assertIn("cleanupMarginMbInput", body_text)
        self.assertIn("cleanupNowBtn", body_text)
        self.assertIn("libraryUsageBadge", body_text)
        self.assertIn("/assets/app_icon.svg?v=2", body_text)
        self.assertIn("/favicon.ico?v=2", body_text)

    def test_get_favicon_ico_and_no_cache_header(self):
        status, headers, body = self._http_get("/favicon.ico")
        self.assertEqual(status, 200)
        self.assertIn("image/x-icon", headers.get("Content-Type", ""))
        self.assertIn("no-cache", headers.get("Cache-Control", ""))
        self.assertGreater(len(body), 0)

    def test_get_assets_serves_existing_icon(self):
        status, headers, body = self._http_get("/assets/app_icon.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertGreater(len(body), 0)

    def test_get_assets_not_found(self):
        status, headers, body = self._http_get("/assets/non_existent_image.png")
        self.assertEqual(status, 404)

    def test_get_assets_serves_mermaid_js(self):
        status, headers, body = self._http_get("/assets/mermaid.min.js")
        self.assertEqual(status, 200)
        self.assertIn("application/javascript", headers.get("Content-Type", ""))
        self.assertGreater(len(body), 1000000)

    def test_get_assets_serves_tex_svg_js(self):
        status, headers, body = self._http_get("/assets/tex-svg.min.js")
        self.assertEqual(status, 200)
        self.assertIn("application/javascript", headers.get("Content-Type", ""))
        self.assertGreater(len(body), 1000000)

    def test_get_config_returns_json(self):
        status, headers, data = self._http_get("/api/config")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        self.assertIn("root_dir", json.loads(data.decode("utf-8")))

    def test_post_heartbeat(self):
        status, headers, data = self._http_post_json("/api/heartbeat")
        self.assertEqual(status, 200)
        self.assertEqual(data.get("status"), "alive")

    def test_post_config_updates_settings(self):
        # Update auto_open and root_dir
        new_dir = self.temp_dir / "custom_lib"
        new_dir.mkdir(parents=True, exist_ok=True)
        
        status, _, data = self._http_post_json("/api/config", {
            "root_dir": str(new_dir),
            "auto_open": False
        })
        self.assertEqual(status, 200)
        self.assertFalse(data.get("auto_open"))
        self.assertEqual(str(Path(data.get("root_dir")).resolve()), str(new_dir.resolve()))

        # Verify persistence in config file
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertFalse(saved_cfg.get("auto_open"))

    def test_post_convert_raw_text(self):
        payload = {
            "text": "# Reporte de API\nContenido de prueba para endpoint de conversión.",
            "custom_title": "Reporte de API",
            "auto_open": False
        }
        status, _, data = self._http_post_json("/api/convert", payload)
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("title"), "Reporte de API")
        self.assertTrue(Path(data.get("file_path")).exists())
        self.assertIn("reporte-de-api", data.get("filename"))

    def test_post_convert_from_physical_file(self):
        md_file = self.create_md_file("sample_test.md", "# Documento desde Archivo\nTexto de prueba.")
        payload = {
            "file_path": str(md_file),
            "auto_open": False
        }
        status, _, data = self._http_post_json("/api/convert", payload)
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("title"), "Documento desde Archivo")
        self.assertTrue(Path(data.get("file_path")).exists())

    def test_post_convert_empty_text_returns_400(self):
        status, _, data = self._http_post_json("/api/convert", {"text": "   "})
        self.assertEqual(status, 400)
        self.assertIn("error", data)

    def test_post_delete_document(self):
        # First convert a document
        res_conv = md_engine.convert_and_update_library("# Documento a Borrar\nContenido.", str(self.test_root))
        created_file = Path(res_conv["file_path"])
        self.assertTrue(created_file.exists())

        # Now delete it via API
        status, _, data = self._http_post_json("/api/delete-document", {
            "filename": res_conv["filename"],
            "file_path": res_conv["file_path"]
        })
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertFalse(created_file.exists(), "Target file must be unlinked from filesystem")

    def test_post_delete_protected_files_returns_400(self):
        # Trying to delete index.html or latest.html directly
        status, _, data = self._http_post_json("/api/delete-document", {"filename": "index.html"})
        self.assertEqual(status, 400)
        self.assertIn("error", data)

        status2, _, data2 = self._http_post_json("/api/delete-document", {"filename": "latest.html"})
        self.assertEqual(status2, 400)

    @patch("app.close_app_window", return_value=True)
    def test_post_close_window(self, mock_close):
        status, _, data = self._http_post_json("/api/close-window")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("closed"))
        mock_close.assert_called_once()

    @patch("app.minimize_app_window", return_value=True)
    def test_post_minimize_window(self, mock_minimize):
        status, _, data = self._http_post_json("/api/minimize-window")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("minimized"))
        mock_minimize.assert_called_once()

    def test_post_config_updates_on_convert_action_and_syncs_close_on_convert(self):
        status1, _, data1 = self._http_post_json("/api/config", {"on_convert_action": "minimize"})
        self.assertEqual(status1, 200)
        self.assertEqual(data1.get("on_convert_action"), "minimize")
        self.assertFalse(data1.get("close_on_convert"))
        saved1 = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertEqual(saved1.get("on_convert_action"), "minimize")
        self.assertFalse(saved1.get("close_on_convert"))

        status2, _, data2 = self._http_post_json("/api/config", {"on_convert_action": "close"})
        self.assertEqual(status2, 200)
        self.assertEqual(data2.get("on_convert_action"), "close")
        self.assertTrue(data2.get("close_on_convert"))

        status3, _, data3 = self._http_post_json("/api/config", {"on_convert_action": "none"})
        self.assertEqual(status3, 200)
        self.assertEqual(data3.get("on_convert_action"), "none")
        self.assertFalse(data3.get("close_on_convert"))

    def test_post_config_updates_toc_collapsed_and_applies_to_conversion(self):
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {"toc_collapsed": True})
        self.assertEqual(status_cfg, 200)
        self.assertTrue(cfg_data.get("toc_collapsed"))
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(saved_cfg.get("toc_collapsed"))

        md = "# Título\n\n## A\n\n## B\n\n## C\n"
        status_conv, _, conv_data = self._http_post_json("/api/convert", {
            "text": md,
            "custom_title": "Doc Índice Comprimido",
            "auto_open": False,
        })
        self.assertEqual(status_conv, 200)
        html_out = Path(conv_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('class="toc-hidden"', html_out)
        self.assertIn('data-default-toc-hidden="true"', html_out)

        status_ovr, _, ovr_data = self._http_post_json("/api/convert", {
            "text": md,
            "custom_title": "Doc Índice Abierto Override",
            "toc_collapsed": False,
            "auto_open": False,
        })
        self.assertEqual(status_ovr, 200)
        html_ovr = Path(ovr_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-toc-hidden="false"', html_ovr)
        self.assertNotIn('class="toc-hidden"', html_ovr)

    def test_post_config_updates_close_on_convert(self):
        status, _, data = self._http_post_json("/api/config", {"close_on_convert": True})
        self.assertEqual(status, 200)
        self.assertTrue(data.get("close_on_convert"))
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(saved_cfg.get("close_on_convert"))
        status2, _, data2 = self._http_post_json("/api/config", {"close_on_convert": False})
        self.assertEqual(status2, 200)
        self.assertFalse(data2.get("close_on_convert"))

    def test_post_config_updates_read_code_aloud_and_applies_to_conversion(self):
        # Por defecto read_code_aloud es False: el bloque <pre> debe silenciarse
        md = "# Título\n\n```python\nprint('hola')\n```\n"
        status_def, _, data_def = self._http_post_json("/api/convert", {
            "text": md,
            "auto_open": False,
        })
        self.assertEqual(status_def, 200)
        html_silent = Path(data_def["file_path"]).read_text(encoding="utf-8")
        self.assertIn('<pre aria-hidden="true">', html_silent)
        self.assertIn('data-ui-text="Código: Omitido"', html_silent)

        # Al activar read_code_aloud en /api/config, las conversiones hacen legible el código
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {"read_code_aloud": True})
        self.assertEqual(status_cfg, 200)
        self.assertTrue(cfg_data.get("read_code_aloud"))
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(saved_cfg.get("read_code_aloud"))

        status_on, _, data_on = self._http_post_json("/api/convert", {
            "text": md,
            "custom_title": "Título Legible",
            "auto_open": False,
        })
        self.assertEqual(status_on, 200)
        html_readable = Path(data_on["file_path"]).read_text(encoding="utf-8")
        self.assertIn('<pre><code>', html_readable)
        self.assertIn('data-ui-text="Código: Legible"', html_readable)

    def test_post_config_updates_toc_max_level_and_applies_to_conversion(self):
        md = (
            "# Título\n"
            "## Sección 1\n"
            "### Subsección 1\n"
            "#### Subtema 1\n"
            "##### Nivel Cinco\n"
        )
        # Por defecto toc_max_level es 4: incluye H4 pero excluye H5
        status_def, _, data_def = self._http_post_json("/api/convert", {
            "text": md,
            "auto_open": False,
        })
        self.assertEqual(status_def, 200)
        html_def = Path(data_def["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-ui-text="Subtema 1"', html_def)
        self.assertNotIn('data-ui-text="Nivel Cinco"', html_def)

        # Actualizar toc_max_level a 6 vía /api/config
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {"toc_max_level": 6})
        self.assertEqual(status_cfg, 200)
        self.assertEqual(cfg_data.get("toc_max_level"), 6)
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg.get("toc_max_level"), 6)

        status_6, _, data_6 = self._http_post_json("/api/convert", {
            "text": md,
            "custom_title": "Nivel Seis",
            "auto_open": False,
        })
        self.assertEqual(status_6, 200)
        html_6 = Path(data_6["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-ui-text="Nivel Cinco"', html_6)

        # Override por petición con toc_max_level=3
        status_3, _, data_3 = self._http_post_json("/api/convert", {
            "text": "## A\n### B\n### C\n#### D\n",
            "custom_title": "Nivel Tres",
            "toc_max_level": 3,
            "auto_open": False,
        })
        self.assertEqual(status_3, 200)
        html_3 = Path(data_3["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-ui-text="B"', html_3)
        self.assertNotIn('data-ui-text="D"', html_3)

    def test_post_config_updates_font_size_and_wide_mode_and_applies_to_conversion(self):
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {
            "output_font_size": "lg",
            "wide_mode": True,
        })
        self.assertEqual(status_cfg, 200)
        self.assertEqual(cfg_data.get("output_font_size"), "lg")
        self.assertTrue(cfg_data.get("wide_mode"))

        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg.get("output_font_size"), "lg")
        self.assertTrue(saved_cfg.get("wide_mode"))

        status_conv, _, conv_data = self._http_post_json("/api/convert", {
            "text": "# Título\n\n## A\n\n## B\n\n## C\n",
            "custom_title": "Doc Ancho Grande",
            "auto_open": False,
        })
        self.assertEqual(status_conv, 200)
        html_out = Path(conv_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-font-size="lg"', html_out)
        self.assertIn('data-default-wide="true"', html_out)
        self.assertIn('class="wide-mode"', html_out)
        self.assertIn('data-ui-text="Texto: L"', html_out)

        status_ovr, _, ovr_data = self._http_post_json("/api/convert", {
            "text": "# Título\n\n## A\n\n## B\n\n## C\n",
            "custom_title": "Override Chico",
            "output_font_size": "xs",
            "wide_mode": False,
            "auto_open": False,
        })
        self.assertEqual(status_ovr, 200)
        html_ovr = Path(ovr_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-font-size="xs"', html_ovr)
        self.assertIn('data-default-wide="false"', html_ovr)
        self.assertNotIn('class="wide-mode"', html_ovr)
        self.assertIn('data-ui-text="Texto: XS"', html_ovr)

    def test_post_config_updates_table_view_preferences_and_applies_to_conversion(self):
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {
            "table_default_view": "list",
            "table_list_show_headers": False,
        })
        self.assertEqual(status_cfg, 200)
        self.assertEqual(cfg_data.get("table_default_view"), "list")
        self.assertFalse(cfg_data.get("table_list_show_headers"))

        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg.get("table_default_view"), "list")
        self.assertFalse(saved_cfg.get("table_list_show_headers"))

        table_md = (
            "# Comparativa\n\n"
            "| Opción | Detalle |\n"
            "| --- | --- |\n"
            "| B1 | Arranque inmediato |\n"
        )
        status_conv, _, conv_data = self._http_post_json("/api/convert", {
            "text": table_md,
            "custom_title": "Doc Tabla Lista",
            "auto_open": False,
        })
        self.assertEqual(status_conv, 200)
        html_out = Path(conv_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-table-view="list"', html_out)
        self.assertIn('data-default-table-list-headers="false"', html_out)
        self.assertIn('class="table-block"', html_out)

        status_ovr, _, ovr_data = self._http_post_json("/api/convert", {
            "text": table_md,
            "custom_title": "Override Tabla Normal",
            "table_default_view": "table",
            "table_list_show_headers": True,
            "auto_open": False,
        })
        self.assertEqual(status_ovr, 200)
        html_ovr = Path(ovr_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-table-view="table"', html_ovr)
        self.assertIn('data-default-table-list-headers="true"', html_ovr)

    def test_spa_serves_tabbed_preferences_and_element_default_controls(self):
        status_html, _, html_bytes = self._http_get("/")
        self.assertEqual(status_html, 200)
        html_text = html_bytes.decode("utf-8")
        for token in (
            "prefsTabGeneral",
            "prefsTabElements",
            "prefsTabStorage",
            "prefsTabSystem",
            "switchPrefsTab",
            "elementsSyncDefaultToggle",
            "tableListStyleSelect",
            "codeWrapDefaultToggle",
            "mermaidShowSourceDefaultToggle",
            "mermaidFitDefaultToggle",
        ):
            self.assertIn(token, html_text)

        status_js, _, js_bytes = self._http_get("/app.js")
        self.assertEqual(status_js, 200)
        js_text = js_bytes.decode("utf-8")
        for fn in (
            "function switchPrefsTab",
            "function saveTableListStyle",
            "function toggleElementsSyncDefault",
            "function toggleCodeWrapDefault",
            "function toggleMermaidShowSourceDefault",
            "function toggleMermaidFitDefault",
        ):
            self.assertIn(fn, js_text)

    def test_post_config_updates_element_sync_and_block_defaults_and_applies_to_conversion(self):
        status_cfg, _, cfg_data = self._http_post_json("/api/config", {
            "table_list_style": "ol",
            "elements_sync_default": False,
            "code_wrap_default": False,
            "mermaid_show_source_default": True,
            "mermaid_fit_default": False,
        })
        self.assertEqual(status_cfg, 200)
        self.assertEqual(cfg_data.get("table_list_style"), "ol")
        self.assertFalse(cfg_data.get("elements_sync_default"))
        self.assertFalse(cfg_data.get("code_wrap_default"))
        self.assertTrue(cfg_data.get("mermaid_show_source_default"))
        self.assertFalse(cfg_data.get("mermaid_fit_default"))

        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertEqual(saved_cfg.get("table_list_style"), "ol")
        self.assertFalse(saved_cfg.get("elements_sync_default"))
        self.assertFalse(saved_cfg.get("code_wrap_default"))
        self.assertTrue(saved_cfg.get("mermaid_show_source_default"))
        self.assertFalse(saved_cfg.get("mermaid_fit_default"))

        full_md = (
            "# Doc Completo\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "```python\nprint('hi')\n```\n\n"
            "```mermaid\ngraph TD\n  A-->B\n```\n"
        )
        status_conv, _, conv_data = self._http_post_json("/api/convert", {
            "text": full_md,
            "custom_title": "Doc Defaults Bloques",
            "auto_open": False,
        })
        self.assertEqual(status_conv, 200)
        html_out = Path(conv_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-table-list-style="ol"', html_out)
        self.assertIn('data-default-elements-sync="false"', html_out)
        self.assertIn('data-default-code-wrap="false"', html_out)
        self.assertIn('data-default-mermaid-show-source="true"', html_out)
        self.assertIn('data-default-mermaid-fit="false"', html_out)

        status_ovr, _, ovr_data = self._http_post_json("/api/convert", {
            "text": full_md,
            "custom_title": "Override Defaults Bloques",
            "table_list_style": "ul",
            "elements_sync_default": True,
            "code_wrap_default": True,
            "mermaid_show_source_default": False,
            "mermaid_fit_default": True,
            "auto_open": False,
        })
        self.assertEqual(status_ovr, 200)
        html_ovr = Path(ovr_data["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-table-list-style="ul"', html_ovr)
        self.assertIn('data-default-elements-sync="true"', html_ovr)
        self.assertIn('data-default-code-wrap="true"', html_ovr)
        self.assertIn('data-default-mermaid-show-source="false"', html_ovr)
        self.assertIn('data-default-mermaid-fit="true"', html_ovr)

    def test_post_adjust_window(self):
        status, _, data = self._http_post_json("/api/adjust-window", {
            "screen_w": 1920,
            "screen_h": 1080
        })
        self.assertEqual(status, 200)
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("target_w"), 840)
        self.assertEqual(data.get("target_h"), 590)

    def test_post_open_file_and_index(self):
        # open-file with valid url
        status, _, data = self._http_post_json("/api/open-file", {"url": "file:///test.html"})
        self.assertEqual(status, 200)
        self.assertEqual(data.get("status"), "opened")

        # open-file without url
        status_err, _, _ = self._http_post_json("/api/open-file", {})
        self.assertEqual(status_err, 400)

        # open-index
        status_idx, _, data_idx = self._http_post_json("/api/open-index")
        self.assertEqual(status_idx, 200)
        self.assertEqual(data_idx.get("status"), "opened")

    def test_post_open_folder(self):
        status, _, data = self._http_post_json("/api/open-folder")
        self.assertEqual(status, 200)
        self.assertEqual(data.get("status"), "opened")

    @patch("app.choose_folder_native", return_value="C:/Custom/Folder")
    def test_post_browse_folder_selected(self, mock_dialog):
        # Mock folder dialog
        status, _, data = self._http_post_json("/api/browse-folder")
        self.assertEqual(status, 200)
        self.assertIn("chosen_path", data)

    @patch("app.choose_folder_native", return_value="")
    def test_post_browse_folder_cancelled(self, mock_dialog):
        status, _, data = self._http_post_json("/api/browse-folder")
        self.assertEqual(status, 200)
        self.assertIsNone(data.get("chosen_path"))

    @patch("app.choose_file_native", return_value="C:/Test/doc.md")
    def test_post_browse_file_selected(self, mock_dialog):
        status, _, data = self._http_post_json("/api/browse-file")
        self.assertEqual(status, 200)
        self.assertIn("file_path", data)
        self.assertEqual(data.get("filename"), "doc.md")

    @patch("app.choose_file_native", return_value="")
    def test_post_browse_file_cancelled(self, mock_dialog):
        status, _, data = self._http_post_json("/api/browse-file")
        self.assertEqual(status, 200)
        self.assertIsNone(data.get("file_path"))

    def test_post_shutdown_schedules_shutdown(self):
        status, _, data = self._http_post_json("/api/shutdown", {"delay": 5.0})
        self.assertEqual(status, 200)
        self.assertEqual(data.get("status"), "scheduled")
        self.assertEqual(data.get("delay"), 5.0)
        self.assertIsNotNone(app.shutdown_scheduled_time)
        # Cleanup
        app.cancel_scheduled_shutdown()

    def test_incoming_request_cancels_scheduled_shutdown(self):
        app.schedule_shutdown(10.0)
        self.assertIsNotNone(app.shutdown_scheduled_time)

        # A heartbeat should cancel the shutdown
        status, _, data = self._http_post_json("/api/heartbeat")
        self.assertEqual(status, 200)
        self.assertIsNone(app.shutdown_scheduled_time)

        # Test that GET also cancels scheduled shutdown
        app.schedule_shutdown(10.0)
        self.assertIsNotNone(app.shutdown_scheduled_time)
        status_get, _, _ = self._http_get("/api/config")
        self.assertEqual(status_get, 200)
        self.assertIsNone(app.shutdown_scheduled_time)

    def test_forced_quit_is_not_cancelled_by_client_activity(self):
        """Salir completamente no debe ser cancelado por un latido o recarga posterior."""
        try:
            app.schedule_shutdown(10.0, force=True)
            status, _, _ = self._http_post_json("/api/heartbeat")
            self.assertEqual(status, 200)
            self.assertIsNotNone(app.shutdown_scheduled_time)
            status_get, _, _ = self._http_get("/api/config")
            self.assertEqual(status_get, 200)
            self.assertIsNotNone(app.shutdown_scheduled_time)
        finally:
            app.cancel_scheduled_shutdown()
        self.assertIsNone(app.shutdown_scheduled_time)

    def test_ui_heartbeat_worker_uses_absolute_url_and_grace_period(self):
        """El Worker Blob requiere URL absoluta y la UI debe tolerar reposo antes de 'Reconectando'."""
        js = (app.UI_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("location.origin", js)
        self.assertIn("RECONNECT_GRACE_MS", js)
        self.assertIn("e.persisted", js)

    def test_ui_shutdown_is_deduplicated(self):
        """notifyShutdown debe deduplicar beforeunload+pagehide y serializar saves de preferencias."""
        js = (app.UI_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("shutdownNotified", js)
        self.assertIn("postConfigPatch", js)

    def test_concurrent_window_unload_shutdown_preserves_config_and_single_balloon(self):
        """Reproduce el race de doble /api/shutdown al cerrar: preserva config y emite 1 solo globo."""
        from unittest.mock import MagicMock

        cfg = app.get_or_create_config()
        cfg["system_tray_enabled"] = True
        cfg["close_to_tray"] = True
        cfg["first_tray_notification_shown"] = False
        cfg["close_on_convert"] = True
        cfg["output_font_size"] = "sm"
        app.save_config(cfg)

        orig_tray = app.tray_instance
        tray_mock = MagicMock()
        app.tray_instance = tray_mock

        request_count = 10
        barrier = threading.Barrier(request_count)
        results = []
        results_lock = threading.Lock()

        def send_unload() -> None:
            barrier.wait(timeout=5)
            status, _, data = self._http_post_json("/api/shutdown", {"reason": "window_unload"})
            with results_lock:
                results.append((status, data))

        try:
            threads = [threading.Thread(target=send_unload) for _ in range(request_count)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=15)
        finally:
            app.tray_instance = orig_tray

        self.assertEqual(len(results), request_count)
        for status, data in results:
            self.assertEqual(status, 200)
            self.assertEqual(data.get("status"), "tray_preserved")

        self.assertEqual(
            tray_mock.show_balloon.call_count,
            1,
            "La notificación inicial en globo debe mostrarse exactamente una vez",
        )

        _, _, body = self._http_get("/api/config")
        api_cfg = json.loads(body.decode("utf-8"))
        self.assertTrue(api_cfg.get("close_on_convert"))
        self.assertEqual(api_cfg.get("output_font_size"), "sm")
        self.assertTrue(api_cfg.get("first_tray_notification_shown"))

        disk_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(disk_cfg.get("close_on_convert"))
        self.assertEqual(disk_cfg.get("output_font_size"), "sm")
        self.assertTrue(disk_cfg.get("first_tray_notification_shown"))

    def test_concurrent_post_config_updates_do_not_lose_settings(self):
        """Múltiples POST /api/config concurrentes sobre claves distintas no deben pisarse."""
        patches = [
            {"close_on_convert": True},
            {"output_font_size": "sm"},
            {"wide_mode": True},
            {"toc_max_level": 6},
        ]
        barrier = threading.Barrier(len(patches))
        statuses = []
        statuses_lock = threading.Lock()

        def send_patch(payload: dict) -> None:
            barrier.wait(timeout=5)
            status, _, _ = self._http_post_json("/api/config", payload)
            with statuses_lock:
                statuses.append(status)

        threads = [threading.Thread(target=send_patch, args=(p,)) for p in patches]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        self.assertEqual(statuses, [200] * len(patches))
        disk_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(disk_cfg.get("close_on_convert"))
        self.assertEqual(disk_cfg.get("output_font_size"), "sm")
        self.assertTrue(disk_cfg.get("wide_mode"))
        self.assertEqual(disk_cfg.get("toc_max_level"), 6)

    def test_app_request_handler_resolves_shared_lifecycle(self):
        """Valida que AppRequestHandler._rt resuelva al módulo y ciclo de vida compartido."""
        from md2html.adapters.http.handlers import AppRequestHandler
        import sys
        rt = AppRequestHandler._rt.fget(AppRequestHandler)
        self.assertIs(rt, sys.modules["app"])

    def test_logger_writes_to_project_root(self):
        """Valida que el logger defensivo escriba en la raíz del proyecto y no en un subdirectorio."""
        from md2html.adapters.storage.logger import DEFAULT_LOG_FILE
        self.assertEqual(DEFAULT_LOG_FILE.name, "debug_log.txt")
        self.assertEqual(DEFAULT_LOG_FILE.parent, app.APP_DIR)

    def test_watchdog_preserves_server_when_tray_active(self):
        """Valida que el watchdog no cierre el servidor si el System Tray está activo y funcionando."""
        from unittest.mock import MagicMock
        from md2html.core.services.lifecycle_service import run_watchdog_loop, AppLifecycleState

        server_mock = MagicMock()
        state = AppLifecycleState()
        # Simula tray activo
        tray_mock = MagicMock()
        tray_mock.is_running = True
        state.tray_instance = tray_mock

        class StopLoop(Exception):
            pass

        # Simulamos que transcurren más de 120s sin conexión web inicial
        with patch("time.sleep", side_effect=[None, StopLoop]), \
             patch("time.time", side_effect=[0.0, 150.0, 151.0, 152.0]):
            try:
                run_watchdog_loop(
                    server=server_mock,
                    state=state,
                    is_window_alive_fn=lambda: False,
                    get_config_fn=lambda: {"system_tray_enabled": True, "close_to_tray": True},
                )
            except StopLoop:
                pass
            # El servidor no debió apagarse al expirar 120s porque el tray estaba activo
            server_mock.shutdown.assert_not_called()

    def test_is_app_window_alive_lifecycle(self):
        # Save previous state
        orig_hwnds = app.tracked_app_hwnds.copy()
        orig_detected = app.initial_window_detected

        try:
            # Case 1: Tracked HWND is valid in OS
            app.tracked_app_hwnds = {12345}
            app.initial_window_detected = True
            with patch("ctypes.windll.user32.IsWindow", return_value=1):
                self.assertTrue(app.is_app_window_alive())

            # Case 2: Tracked HWND was closed/destroyed by user
            with patch("ctypes.windll.user32.IsWindow", return_value=0), \
                 patch("app.find_app_hwnds", return_value=[]):
                self.assertFalse(app.is_app_window_alive())

            # Case 3: Discovery finds a new window
            app.tracked_app_hwnds = set()
            app.initial_window_detected = False
            with patch("app.find_app_hwnds", return_value=[99999]), \
                 patch("ctypes.windll.user32.IsWindow", return_value=1):
                self.assertTrue(app.is_app_window_alive())
                self.assertIn(99999, app.tracked_app_hwnds)
        finally:
            app.tracked_app_hwnds = orig_hwnds
            app.initial_window_detected = orig_detected

    def test_get_logs(self):
        status, headers, body = self._http_get("/api/logs")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        data = json.loads(body.decode("utf-8"))
        self.assertIn("logs", data)
        self.assertIsInstance(data["logs"], list)

    def test_open_logs(self):
        with patch("os.startfile") as mock_startfile:
            status, _, data = self._http_post_json("/api/open-logs")
            self.assertEqual(status, 200)
            self.assertEqual(data.get("status"), "opened")
            mock_startfile.assert_called_once()

    def test_get_clipboard_endpoint(self):
        sample = "# Markdown desde portapapeles\n- Tarea 1"
        with patch("app.get_clipboard_text", return_value=sample):
            status, headers, body = self._http_get("/api/clipboard")
            self.assertEqual(status, 200)
            self.assertIn("application/json", headers.get("Content-Type", ""))
            data = json.loads(body.decode("utf-8"))
            self.assertEqual(data.get("text"), sample)
            self.assertEqual(data.get("length"), len(sample))

    def test_post_clipboard_endpoint(self):
        sample = "Contenido vía POST"
        with patch("app.get_clipboard_text", return_value=sample):
            status, _, data = self._http_post_json("/api/clipboard")
            self.assertEqual(status, 200)
            self.assertEqual(data.get("text"), sample)
            self.assertEqual(data.get("length"), len(sample))

    def test_get_server_port_preferred_and_fallback(self):
        # 1. Con un puerto libre
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(('127.0.0.1', 0))
            free_p = s.getsockname()[1]

        chosen = app.get_server_port(preferred_port=free_p)
        self.assertEqual(chosen, free_p)

        # 2. Con un puerto ocupado (bloqueado por un socket activo)
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(('127.0.0.1', 0))
        busy_p = blocker.getsockname()[1]
        try:
            fallback = app.get_server_port(preferred_port=busy_p)
            self.assertNotEqual(fallback, busy_p)
            self.assertGreater(fallback, 0)
        finally:
            blocker.close()

    def test_get_clipboard_text_defensive_behavior(self):
        # Cuando OpenClipboard falla
        with patch("ctypes.windll.user32.OpenClipboard", return_value=0):
            res = app.get_clipboard_text()
            self.assertEqual(res, "")

    def test_post_open_app_endpoint(self):
        with patch("app.open_app_window") as mock_open:
            status, _, data = self._http_post_json("/api/open-app")
            self.assertEqual(status, 200)
            self.assertEqual(data.get("status"), "opened")
            mock_open.assert_called_once()

    def test_post_quit_app_endpoint(self):
        try:
            with patch("app.close_app_window", return_value=True) as mock_close:
                status, _, data = self._http_post_json("/api/quit-app")
            self.assertEqual(status, 200)
            self.assertEqual(data.get("status"), "quitting")
            self.assertIsNotNone(app.shutdown_scheduled_time)
            self.assertTrue(app._lifecycle.force_shutdown)
            mock_close.assert_called_once_with(include_discovered=True, ensure_closed=True)
            pending = app._lifecycle.consume_ui_action()
            self.assertIsNotNone(pending)
            self.assertEqual(pending["action"], "close_window")
        finally:
            app.cancel_scheduled_shutdown()
            app._lifecycle.consume_ui_action()

    def test_post_shutdown_window_unload_ignored_when_force_shutdown_active(self):
        from unittest.mock import MagicMock

        orig_tray = app.tray_instance
        tray_mock = MagicMock()
        app.tray_instance = tray_mock
        try:
            app.schedule_shutdown(5.0, force=True)
            status, _, data = self._http_post_json("/api/shutdown", {"reason": "window_unload"})
            self.assertEqual(status, 200)
            self.assertEqual(data.get("status"), "quitting")
            tray_mock.show_balloon.assert_not_called()
        finally:
            app.tray_instance = orig_tray
            app.cancel_scheduled_shutdown()

    def test_post_shutdown_with_window_unload_preserves_tray(self):
        # When system_tray_enabled and close_to_tray are true
        cfg = app.get_or_create_config()
        cfg["system_tray_enabled"] = True
        cfg["close_to_tray"] = True
        app.save_config(cfg)

        status, _, data = self._http_post_json("/api/shutdown", {"reason": "window_unload"})
        self.assertEqual(status, 200)
        self.assertEqual(data.get("status"), "tray_preserved")
        self.assertIsNone(app.shutdown_scheduled_time)

    def test_post_config_updates_tray_settings(self):
        status, _, data = self._http_post_json("/api/config", {
            "system_tray_enabled": False,
            "close_to_tray": False
        })
        self.assertEqual(status, 200)
        self.assertFalse(data.get("system_tray_enabled"))
        self.assertFalse(data.get("close_to_tray"))

    def test_get_ui_styles_css_and_app_js(self):
        status_css, headers_css, body_css = self._http_get("/styles.css")
        self.assertEqual(status_css, 200)
        self.assertIn("text/css", headers_css.get("Content-Type", ""))
        css_text = body_css.decode("utf-8")
        self.assertIn("--canvas: #101113;", css_text)
        self.assertIn("--primary: #6e85b7;", css_text)
        self.assertIn(".prefs-popover", css_text)
        self.assertIn(".recent-item-time", css_text)

        status_js, headers_js, body_js = self._http_get("/app.js")
        self.assertEqual(status_js, 200)
        self.assertIn("application/javascript", headers_js.get("Content-Type", ""))
        js_text = body_js.decode("utf-8")
        self.assertIn("performConversion", js_text)
        self.assertIn("saveOnConvertAction", js_text)
        self.assertIn("minimizeAppWindow", js_text)
        self.assertIn("toggleTocCollapsedDefault", js_text)
        self.assertIn("/api/minimize-window", js_text)
        self.assertIn("togglePreferencesPopover", js_text)
        self.assertIn("toggleReadCodeAloud", js_text)
        self.assertIn("read_code_aloud", js_text)
        self.assertIn("dismissResultCard", js_text)
        self.assertIn("runManualCleanup", js_text)
        self.assertIn("/api/library-stats", js_text)
        self.assertIn("/api/cleanup-library", js_text)

    def test_get_library_stats_endpoint(self):
        bytes_per_mb = 1024 * 1024
        (self.test_root / "index.html").write_text("x" * (2 * bytes_per_mb), encoding="utf-8")
        (self.test_root / "latest.html").write_text("x" * 1024, encoding="utf-8")
        (self.test_root / "doc_a.html").write_text("x" * bytes_per_mb, encoding="utf-8")
        (self.test_root / "doc_b.html").write_text("x" * (512 * 1024), encoding="utf-8")

        status, _, body = self._http_get("/api/library-stats")
        self.assertEqual(status, 200)
        stats = json.loads(body.decode("utf-8"))
        self.assertEqual(stats["doc_count"], 2)
        self.assertEqual(stats["total_bytes"], bytes_per_mb + 512 * 1024)
        self.assertEqual(stats["total_mb"], 1.5)
        self.assertEqual(stats["total_size_label"], "1.5 MB")

    def test_post_config_updates_and_normalizes_retention_settings(self):
        status, _, data = self._http_post_json("/api/config", {
            "auto_cleanup_enabled": True,
            "max_library_size_mb": 20,
            "cleanup_margin_mb": 50,
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["auto_cleanup_enabled"])
        self.assertEqual(data["max_library_size_mb"], 20)
        # Margin >= max must be clamped to max - 1
        self.assertEqual(data["cleanup_margin_mb"], 19)

    def test_post_cleanup_library_dry_run_and_execute(self):
        bytes_per_mb = 1024 * 1024
        base_t = time.time() - 500
        for idx, name in enumerate(["old_1.html", "old_2.html", "new_3.html"]):
            fp = self.test_root / name
            fp.write_bytes(b"a" * (2 * bytes_per_mb))
            os.utime(fp, (base_t + idx * 10, base_t + idx * 10))

        self._http_post_json("/api/config", {
            "max_library_size_mb": 4,
            "cleanup_margin_mb": 1,
        })

        # Total = 6 MB, Max = 4 MB, Target = 3 MB -> dry run removes old_1 & old_2 (4 MB)
        status_dry, _, dry = self._http_post_json("/api/cleanup-library", {"dry_run": True})
        self.assertEqual(status_dry, 200)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["deleted_count"], 2)
        self.assertEqual(dry["deleted_filenames"], ["old_1.html", "old_2.html"])
        self.assertTrue((self.test_root / "old_1.html").exists())

        status_exec, _, executed = self._http_post_json("/api/cleanup-library", {"dry_run": False})
        self.assertEqual(status_exec, 200)
        self.assertFalse(executed["dry_run"])
        self.assertEqual(executed["deleted_count"], 2)
        self.assertEqual(executed["remaining_count"], 1)
        self.assertFalse((self.test_root / "old_1.html").exists())
        self.assertFalse((self.test_root / "old_2.html").exists())
        self.assertTrue((self.test_root / "new_3.html").exists())

    def test_post_convert_auto_cleanup_prunes_oldest_and_protects_new_doc(self):
        bytes_per_mb = 1024 * 1024
        base_t = time.time() - 500
        old1 = self.test_root / "legacy_1.html"
        old1.write_bytes(b"x" * (2 * bytes_per_mb))
        os.utime(old1, (base_t + 10, base_t + 10))

        old2 = self.test_root / "legacy_2.html"
        old2.write_bytes(b"x" * (2 * bytes_per_mb))
        os.utime(old2, (base_t + 20, base_t + 20))

        self._http_post_json("/api/config", {
            "auto_cleanup_enabled": True,
            "max_library_size_mb": 3,
            "cleanup_margin_mb": 1,
        })

        # Convert a new document (~50 KB, total > 4 MB > 3 MB) -> should prune legacy_1 (2 MB) leaving ~2.05 MB
        # Wait: target is 2 MB, remaining after legacy_1 is ~2.05 MB (> 2 MB) -> also prunes legacy_2, leaving only new doc!
        status, _, data = self._http_post_json("/api/convert", {
            "text": "# Nuevo Reporte Protegido\nContenido importante.",
            "custom_title": "Nuevo Reporte Protegido",
            "auto_open": False,
        })
        self.assertEqual(status, 200)
        self.assertTrue(data["success"])
        self.assertIn("cleanup", data)
        self.assertEqual(data["cleanup"]["deleted_count"], 2)
        self.assertFalse(old1.exists())
        self.assertFalse(old2.exists())
        self.assertTrue(Path(data["file_path"]).exists())

    def test_post_convert_does_not_cleanup_when_disabled(self):
        bytes_per_mb = 1024 * 1024
        old1 = self.test_root / "keep_old.html"
        old1.write_bytes(b"x" * (2 * bytes_per_mb))

        self._http_post_json("/api/config", {
            "auto_cleanup_enabled": False,
            "max_library_size_mb": 1,
            "cleanup_margin_mb": 0,
        })

        status, _, data = self._http_post_json("/api/convert", {
            "text": "# Documento Con Auto Cleanup Apagado\nTexto.",
            "auto_open": False,
        })
        self.assertEqual(status, 200)
        self.assertNotIn("cleanup", data)
        self.assertTrue(old1.exists())

    def test_http_router_declarative_dispatch(self):
        from md2html.adapters.http.router import HttpRouter
        router = HttpRouter()
        router.add_route("GET", "/health", "handle_health")
        router.add_prefix_route("GET", "/static/", "handle_static")
        router.add_route("POST", "/submit", "handle_submit")

        self.assertEqual(router.resolve("GET", "/health"), "handle_health")
        self.assertEqual(router.resolve("GET", "/static/logo.png"), "handle_static")
        self.assertIsNone(router.resolve("GET", "/unknown"))
        self.assertEqual(router.resolve("POST", "/submit"), "handle_submit")
        self.assertIsNone(router.resolve("POST", "/health"))

    def test_core_domain_models_dict_compatibility(self):
        from md2html.core.models import ParsedDocument, ConversionResult, WindowGeometry
        doc = ParsedDocument(body="<p>Hola</p>", toc=[], title="Demo", has_mermaid=False, has_math=True)
        self.assertEqual(doc["title"], "Demo")
        self.assertTrue(doc.get("has_math"))
        self.assertIn("body", doc)
        self.assertEqual(doc.to_dict()["title"], "Demo")

        conv = ConversionResult(
            success=True,
            file_path="C:/tmp/demo.html",
            file_url="file:///C:/tmp/demo.html",
            filename="demo.html",
            title="Demo",
            index_url="file:///C:/tmp/index.html",
            latest_url="file:///C:/tmp/latest.html",
            words=10,
            reading_time=1,
        )
        self.assertTrue(conv["success"])
        self.assertEqual(conv.get("words"), 10)
        self.assertIn("filename", conv)

        geom = WindowGeometry(width=750, height=680, pos_x=100, pos_y=50)
        w, h, x, y = geom
        self.assertEqual((w, h, x, y), (750, 680, 100, 50))

    def test_get_hotkeys_status_endpoint(self):
        with patch("app.is_autostart_enabled", return_value=False):
            status, _headers, data = self._http_get("/api/hotkeys-status")
        self.assertEqual(status, 200)
        parsed = json.loads(data.decode("utf-8"))
        self.assertIn("enabled", parsed)
        self.assertIn("hotkeys", parsed)
        self.assertIn("open_app", parsed["hotkeys"])
        self.assertIn("convert_clipboard", parsed["hotkeys"])
        self.assertFalse(parsed["autostart_active"])

    def test_post_convert_clipboard_silent_empty_and_window_modes(self):
        # 1. Portapapeles vacío en modo silencioso -> 400
        with patch("app.get_clipboard_text", return_value="   "):
            status, _headers, data = self._http_post_json("/api/convert-clipboard", {"mode": "silent"})
        self.assertEqual(status, 400)
        self.assertFalse(data["success"])
        self.assertIn("vacío", data["error"].lower())

        # 2. Conversión silenciosa exitosa
        with (
            patch("app.get_clipboard_text", return_value="# Nota Rápida\nContenido vía atajo."),
            patch("app.webbrowser.open") as mock_open,
        ):
            status, _headers, data = self._http_post_json("/api/convert-clipboard", {"mode": "silent"})
        self.assertEqual(status, 200)
        self.assertTrue(data["success"])
        self.assertEqual(data["mode"], "silent")
        self.assertTrue(Path(data["file_path"]).exists())
        mock_open.assert_called_once()

        # 3. Modo ventana encola pending_action y heartbeat la entrega una sola vez
        with patch("app.open_app_window", return_value=True) as mock_open_app:
            status_w, _h, data_w = self._http_post_json("/api/convert-clipboard", {"mode": "window"})
        self.assertEqual(status_w, 200)
        self.assertTrue(data_w["dispatched"])
        mock_open_app.assert_called_once()

        hb_status, _h, hb_data = self._http_post_json("/api/heartbeat", {})
        self.assertEqual(hb_status, 200)
        self.assertIn("pending_action", hb_data)
        self.assertEqual(hb_data["pending_action"]["action"], "paste_and_convert")

        # Segundo heartbeat ya no devuelve la acción
        _hb2, _h, hb2_data = self._http_post_json("/api/heartbeat", {})
        self.assertNotIn("pending_action", hb2_data)

    def test_post_config_hotkeys_validation_and_runtime_status_not_persisted(self):
        # 1. Rechazar combinación duplicada con 400
        bad_status, _h, bad_data = self._http_post_json(
            "/api/config",
            {"hotkey_open_app": "Ctrl+Alt+K", "hotkey_convert_clipboard": "Ctrl+Alt+K"},
        )
        self.assertEqual(bad_status, 400)
        self.assertIn("misma", bad_data["error"].lower())

        # 2. Rechazar combinación insegura con 400
        unsafe_status, _h, _unsafe_data = self._http_post_json(
            "/api/config",
            {"hotkey_open_app": "Ctrl+C"},
        )
        self.assertEqual(unsafe_status, 400)

        # 3. Guardar válido mockeando registro/lnk y verificar que runtime_status no se guarda en disco
        with (
            patch("app.set_autostart_enabled", return_value=(True, None)) as mock_auto,
            patch(
                "app.sync_lnk_hotkeys",
                return_value={"success": True, "updated": 2, "hotkey": "Ctrl+Alt+K", "error": None},
            ) as mock_lnk,
            patch("app.is_autostart_enabled", return_value=True),
        ):
            ok_status, _h, ok_data = self._http_post_json(
                "/api/config",
                {
                    "global_hotkeys_enabled": True,
                    "hotkey_open_app": "alt+ctrl+k",
                    "hotkey_convert_clipboard": "Ctrl+Alt+Shift+K",
                    "hotkey_convert_mode": "window",
                    "start_with_windows": True,
                    "shortcut_lnk_hotkey_enabled": True,
                },
            )
        self.assertEqual(ok_status, 200)
        self.assertEqual(ok_data["hotkey_open_app"], "Ctrl+Alt+K")
        self.assertEqual(ok_data["hotkey_convert_mode"], "window")
        self.assertIn("runtime_status", ok_data)
        mock_auto.assert_called_once()
        mock_lnk.assert_called_once_with("Ctrl+Alt+K", enabled=True)

        disk_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertNotIn("runtime_status", disk_cfg)
        self.assertEqual(disk_cfg["hotkey_open_app"], "Ctrl+Alt+K")

    def test_spa_contains_hotkey_controls_modal_and_shortcuts(self):
        status_html, _h, body_html = self._http_get("/")
        self.assertEqual(status_html, 200)
        html = body_html.decode("utf-8")
        for needle in (
            "shortcutsHelpBtn",
            "globalHotkeysToggle",
            "hotkeyOpenAppBtn",
            "hotkeyConvertClipboardBtn",
            "hotkeyConvertModeSelect",
            "startWithWindowsToggle",
            "shortcutLnkHotkeyToggle",
            "resetHotkeysBtn",
            "shortcutsModal",
        ):
            self.assertIn(needle, html, f"Falta control UI {needle}")

        status_js, _h, body_js = self._http_get("/app.js")
        self.assertEqual(status_js, 200)
        js = body_js.decode("utf-8")
        for snippet in (
            "startHotkeyRecording",
            "handlePendingUiAction",
            "toggleShortcutsModal",
            "e.key === 'F1'",
            "paste_and_convert",
            "close_window",
            "DOUBLE_ESC_WINDOW_MS",
            "lastEscapeCloseAttemptAt",
        ):
            self.assertIn(snippet, js, f"Falta lógica JS {snippet}")
        self.assertIn("Esc × 2", html)


if __name__ == "__main__":
    unittest.main()
