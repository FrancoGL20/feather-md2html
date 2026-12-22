#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for configuration persistence, defaults, and conversion history (app.py).
Tests config serialization, corruption recovery, history deduplication,
the 10-item limit, and automatic pruning of ghost files.
"""

import sys
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

# Add app directory to sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import app
from tests.test_helpers import IsolatedEnvironmentTestCase


class TestConfigAndHistory(IsolatedEnvironmentTestCase):
    """Test configuration lifecycle and recent conversion history."""

    def test_default_config_creation_when_missing(self):
        self.assertFalse(self.test_config.exists())
        config = app.get_or_create_config()

        self.assertTrue(self.test_config.exists())
        self.assertIn("root_dir", config)
        self.assertTrue(config["auto_open"])
        self.assertEqual(config.get("on_convert_action"), "none")
        self.assertFalse(config.get("close_on_convert", True))
        self.assertFalse(config.get("read_code_aloud", True))
        self.assertEqual(config.get("toc_max_level"), 4)
        self.assertFalse(config.get("toc_collapsed", True))
        self.assertEqual(config.get("output_font_size"), "md")
        self.assertFalse(config.get("wide_mode", True))
        self.assertEqual(config.get("table_default_view"), "table")
        self.assertTrue(config.get("table_list_show_headers", False))
        self.assertEqual(config.get("table_list_style"), "ul")
        self.assertTrue(config.get("elements_sync_default", False))
        self.assertTrue(config.get("code_wrap_default", False))
        self.assertFalse(config.get("mermaid_show_source_default", True))
        self.assertTrue(config.get("mermaid_fit_default", False))
        self.assertFalse(config.get("auto_cleanup_enabled", True))
        self.assertEqual(config.get("max_library_size_mb"), 100)
        self.assertEqual(config.get("cleanup_margin_mb"), 5)
        self.assertEqual(config["recent_conversions"], [])

    def test_toc_max_level_config_sanitizes_invalid_values(self):
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "toc_max_level": 99,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        config = app.get_or_create_config()
        self.assertEqual(config["toc_max_level"], 6)

        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "toc_max_level": "invalid",
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        config2 = app.get_or_create_config()
        self.assertEqual(config2["toc_max_level"], 4)

    def test_on_convert_action_and_toc_collapsed_sanitization_and_legacy_migration(self):
        # Migración legacy: close_on_convert=True sin on_convert_action -> "close"
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "close_on_convert": True,
                "toc_collapsed": 1,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg_legacy = app.get_or_create_config()
        self.assertEqual(cfg_legacy["on_convert_action"], "close")
        self.assertTrue(cfg_legacy["close_on_convert"])
        self.assertTrue(cfg_legacy["toc_collapsed"])

        # Acción "minimize" mantiene close_on_convert en False
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "on_convert_action": "Minimizar",
                "close_on_convert": True,
                "toc_collapsed": False,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg_min = app.get_or_create_config()
        self.assertEqual(cfg_min["on_convert_action"], "minimize")
        self.assertFalse(cfg_min["close_on_convert"])
        self.assertFalse(cfg_min["toc_collapsed"])

        # Valor inválido cae a "none"
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "on_convert_action": "invalid-action",
                "close_on_convert": False,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg_inv = app.get_or_create_config()
        self.assertEqual(cfg_inv["on_convert_action"], "none")
        self.assertFalse(cfg_inv["close_on_convert"])

    def test_output_font_size_and_wide_mode_config_sanitization(self):
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "output_font_size": "XL",
                "wide_mode": 1,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        config = app.get_or_create_config()
        self.assertEqual(config["output_font_size"], "xl")
        self.assertTrue(config["wide_mode"])

        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "output_font_size": "invalid-size",
                "wide_mode": False,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        config2 = app.get_or_create_config()
        self.assertEqual(config2["output_font_size"], "md")
        self.assertFalse(config2["wide_mode"])

    def test_table_view_and_headers_config_sanitization(self):
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "table_default_view": "Lista",
                "table_list_show_headers": 0,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg1 = app.get_or_create_config()
        self.assertEqual(cfg1["table_default_view"], "list")
        self.assertFalse(cfg1["table_list_show_headers"])

        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "table_default_view": "invalid-view",
                "table_list_show_headers": 1,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg2 = app.get_or_create_config()
        self.assertEqual(cfg2["table_default_view"], "table")
        self.assertTrue(cfg2["table_list_show_headers"])

    def test_block_sync_and_element_defaults_config_sanitization(self):
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "table_list_style": "Numerada",
                "elements_sync_default": 0,
                "code_wrap_default": 0,
                "mermaid_show_source_default": 1,
                "mermaid_fit_default": 0,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg1 = app.get_or_create_config()
        self.assertEqual(cfg1["table_list_style"], "ol")
        self.assertFalse(cfg1["elements_sync_default"])
        self.assertFalse(cfg1["code_wrap_default"])
        self.assertTrue(cfg1["mermaid_show_source_default"])
        self.assertFalse(cfg1["mermaid_fit_default"])

        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "table_list_style": "invalid-style",
                "elements_sync_default": 1,
                "code_wrap_default": 1,
                "mermaid_show_source_default": 0,
                "mermaid_fit_default": 1,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        cfg2 = app.get_or_create_config()
        self.assertEqual(cfg2["table_list_style"], "ul")
        self.assertTrue(cfg2["elements_sync_default"])
        self.assertTrue(cfg2["code_wrap_default"])
        self.assertFalse(cfg2["mermaid_show_source_default"])
        self.assertTrue(cfg2["mermaid_fit_default"])

    def test_retention_config_sanitizes_invalid_values(self):
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "auto_cleanup_enabled": 1,
                "max_library_size_mb": -25,
                "cleanup_margin_mb": 999,
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        config = app.get_or_create_config()
        self.assertTrue(config["auto_cleanup_enabled"])
        self.assertEqual(config["max_library_size_mb"], 1)
        self.assertEqual(config["cleanup_margin_mb"], 0)

    def test_corrupted_config_recovery(self):
        # Write corrupted JSON
        self.test_config.write_text("{ this is not valid json : [", encoding="utf-8")
        
        # Should gracefully recover and return valid configuration
        config = app.get_or_create_config()
        self.assertIn("root_dir", config)
        self.assertIsInstance(config["recent_conversions"], list)

    def test_add_recent_conversion_basic(self):
        # Create a real test file on disk
        doc_file = self.test_root / "report.html"
        doc_file.write_text("<h1>Report</h1>", encoding="utf-8")

        info = {
            "title": "Reporte de Prueba",
            "filename": "report.html",
            "file_url": f"file:///{doc_file.resolve().as_posix()}",
            "file_path": str(doc_file),
            "timestamp": "23/10/2026 05:00 PM"
        }
        app.add_recent_conversion(info)

        cfg = app.get_or_create_config()
        self.assertEqual(len(cfg["recent_conversions"]), 1)
        self.assertEqual(cfg["recent_conversions"][0]["filename"], "report.html")
        self.assertEqual(cfg["recent_conversions"][0]["title"], "Reporte de Prueba")

    def test_deduplication_moves_existing_to_front(self):
        doc1 = self.test_root / "doc1.html"
        doc1.write_text("<h1>Doc 1</h1>", encoding="utf-8")
        doc2 = self.test_root / "doc2.html"
        doc2.write_text("<h1>Doc 2</h1>", encoding="utf-8")

        app.add_recent_conversion({
            "title": "Doc 1", "filename": "doc1.html",
            "file_path": str(doc1), "file_url": "url1", "timestamp": "10:00"
        })
        app.add_recent_conversion({
            "title": "Doc 2", "filename": "doc2.html",
            "file_path": str(doc2), "file_url": "url2", "timestamp": "10:05"
        })

        # Add Doc 1 again with updated timestamp
        app.add_recent_conversion({
            "title": "Doc 1 Actualizado", "filename": "doc1.html",
            "file_path": str(doc1), "file_url": "url1", "timestamp": "10:10"
        })

        cfg = app.get_or_create_config()
        # Should still only have 2 items, and Doc 1 should be at index 0
        self.assertEqual(len(cfg["recent_conversions"]), 2)
        self.assertEqual(cfg["recent_conversions"][0]["filename"], "doc1.html")
        self.assertEqual(cfg["recent_conversions"][0]["title"], "Doc 1 Actualizado")
        self.assertEqual(cfg["recent_conversions"][1]["filename"], "doc2.html")

    def test_maximum_history_limit_of_ten(self):
        # Create 15 physical files and add them
        for i in range(15):
            f = self.test_root / f"doc_{i}.html"
            f.write_text(f"<h1>Doc {i}</h1>", encoding="utf-8")
            app.add_recent_conversion({
                "title": f"Doc {i}",
                "filename": f"doc_{i}.html",
                "file_path": str(f),
                "file_url": f"url_{i}",
                "timestamp": f"10:{i:02d}"
            })

        cfg = app.get_or_create_config()
        self.assertEqual(len(cfg["recent_conversions"]), 10, "History should be strictly capped at 10 items")
        # Most recent should be doc_14
        self.assertEqual(cfg["recent_conversions"][0]["filename"], "doc_14.html")

    def test_automatic_pruning_of_ghost_files(self):
        # Create 2 real files and 1 fake nonexistent file
        f1 = self.test_root / "real_1.html"
        f1.write_text("Content 1", encoding="utf-8")
        f2 = self.test_root / "real_2.html"
        f2.write_text("Content 2", encoding="utf-8")

        ghost_path = self.test_root / "ghost_deleted.html"
        # Notice: we do NOT create ghost_path on disk

        app.add_recent_conversion({
            "title": "Real 1", "filename": "real_1.html",
            "file_path": str(f1), "file_url": "url1", "timestamp": "10:00"
        })
        app.add_recent_conversion({
            "title": "Ghost", "filename": "ghost_deleted.html",
            "file_path": str(ghost_path), "file_url": "url_ghost", "timestamp": "10:05"
        })
        app.add_recent_conversion({
            "title": "Real 2", "filename": "real_2.html",
            "file_path": str(f2), "file_url": "url2", "timestamp": "10:10"
        })

        # Calling get_or_create_config simulates startup verification
        cfg = app.get_or_create_config()
        filenames = [r["filename"] for r in cfg["recent_conversions"]]
        self.assertIn("real_1.html", filenames)
        self.assertIn("real_2.html", filenames)
        self.assertNotIn("ghost_deleted.html", filenames, "Nonexistent physical files must be purged")

    def test_auto_reloads_existing_html_files_from_root_dir_on_startup(self):
        """Verifica que archivos HTML preexistentes en disco se detecten y carguen con su título al iniciar."""
        f1 = self.test_root / "modulo_a.html"
        f1.write_text("<!DOCTYPE html><html><head><title>Módulo Alpha</title></head><body>A</body></html>", encoding="utf-8")
        f2 = self.test_root / "modulo_b.html"
        f2.write_text("<!DOCTYPE html><html><head><title>Módulo Beta</title></head><body>B</body></html>", encoding="utf-8")

        # config.json arranca sin historial previo
        cfg = app.get_or_create_config()
        recents = cfg["recent_conversions"]
        self.assertEqual(len(recents), 2)

        titles = {r["title"] for r in recents}
        filenames = {r["filename"] for r in recents}
        self.assertIn("Módulo Alpha", titles)
        self.assertIn("Módulo Beta", titles)
        self.assertIn("modulo_a.html", filenames)
        self.assertIn("modulo_b.html", filenames)

    def test_auto_reloads_ignores_index_and_latest_html(self):
        """Verifica que index.html y latest.html nunca se incorporen al historial de convertidos."""
        (self.test_root / "index.html").write_text("<title>Catálogo</title>", encoding="utf-8")
        (self.test_root / "latest.html").write_text("<title>Latest</title>", encoding="utf-8")
        (self.test_root / "documento_valido.html").write_text("<title>Mi Documento</title>", encoding="utf-8")

        cfg = app.get_or_create_config()
        filenames = [r["filename"] for r in cfg["recent_conversions"]]
        self.assertIn("documento_valido.html", filenames)
        self.assertNotIn("index.html", filenames)
        self.assertNotIn("latest.html", filenames)

    def test_auto_reloads_merges_untracked_files_with_existing_history(self):
        """Verifica la fusión limpia de archivos untracked con historial existente sin duplicación."""
        f1 = self.test_root / "doc1.html"
        f1.write_text("<title>Doc 1</title>", encoding="utf-8")
        app.add_recent_conversion({
            "title": "Doc 1 Registrado",
            "filename": "doc1.html",
            "file_path": str(f1),
            "file_url": f"file:///{f1.resolve().as_posix()}",
            "timestamp": "23/10/2026 06:00 PM"
        })

        # Creamos un segundo archivo físico que aún no está en config.json
        f2 = self.test_root / "doc2_nuevo.html"
        f2.write_text("<title>Doc 2 Nuevo</title>", encoding="utf-8")

        cfg = app.get_or_create_config()
        filenames = [r["filename"] for r in cfg["recent_conversions"]]
        self.assertEqual(len(filenames), 2)
        self.assertIn("doc1.html", filenames)
        self.assertIn("doc2_nuevo.html", filenames)
        # El título original registrado de doc1 se respeta
        doc1_entry = next(r for r in cfg["recent_conversions"] if r["filename"] == "doc1.html")
        self.assertEqual(doc1_entry["title"], "Doc 1 Registrado")

    def test_concurrent_reads_and_writes_never_reset_settings(self):
        """Verifica que lecturas y escrituras concurrentes nunca truncan ni reinician preferencias."""
        cfg = app.get_or_create_config()
        cfg["close_on_convert"] = True
        cfg["output_font_size"] = "sm"
        cfg["wide_mode"] = True
        cfg["toc_max_level"] = 5
        app.save_config(cfg)

        doc_file = self.test_root / "shared.html"
        doc_file.write_text("<title>Shared</title>", encoding="utf-8")

        thread_count = 12
        iterations = 20
        barrier = threading.Barrier(thread_count)
        errors = []
        errors_lock = threading.Lock()

        def worker(worker_id: int) -> None:
            try:
                barrier.wait(timeout=5)
                for i in range(iterations):
                    mode = (worker_id + i) % 4
                    if mode == 0:
                        loaded = app.get_or_create_config()
                        if not (
                            loaded.get("close_on_convert") is True
                            and loaded.get("output_font_size") == "sm"
                            and loaded.get("wide_mode") is True
                            and loaded.get("toc_max_level") == 5
                        ):
                            raise AssertionError(f"Preferencias reiniciadas en lectura: {loaded}")
                    elif mode == 1:
                        app.update_config(
                            lambda c: c.__setitem__("first_tray_notification_shown", True)
                        )
                    elif mode == 2:
                        app.add_recent_conversion(
                            {
                                "title": f"Doc {worker_id}-{i}",
                                "filename": "shared.html",
                                "file_url": f"file:///{doc_file.resolve().as_posix()}",
                                "file_path": str(doc_file),
                                "timestamp": f"10:{i:02d}",
                            }
                        )
                    else:
                        snapshot = app.get_or_create_config()
                        app.save_config(snapshot)
            except Exception as exc:
                with errors_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(idx,)) for idx in range(thread_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        self.assertEqual(errors, [], f"Se produjeron errores de concurrencia: {errors}")
        disk_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(disk_cfg.get("close_on_convert"))
        self.assertEqual(disk_cfg.get("output_font_size"), "sm")
        self.assertTrue(disk_cfg.get("wide_mode"))
        self.assertEqual(disk_cfg.get("toc_max_level"), 5)

    def test_corrupted_config_recovers_from_backup_preserving_settings(self):
        """Verifica que si config.json queda vacío o corrupto se recupera desde config.json.bak."""
        cfg = app.get_or_create_config()
        cfg["close_on_convert"] = True
        cfg["output_font_size"] = "sm"
        app.save_config(cfg)

        bak_file = self.test_config.with_name(f"{self.test_config.name}.bak")
        self.assertTrue(bak_file.exists(), "Debe generarse config.json.bak al guardar")

        # Caso 1: archivo truncado a 0 bytes
        self.test_config.write_text("", encoding="utf-8")
        recovered_empty = app.get_or_create_config()
        self.assertTrue(recovered_empty.get("close_on_convert"))
        self.assertEqual(recovered_empty.get("output_font_size"), "sm")

        # Caso 2: JSON roto
        self.test_config.write_text("{ broken json : [", encoding="utf-8")
        recovered_broken = app.get_or_create_config()
        self.assertTrue(recovered_broken.get("close_on_convert"))
        self.assertEqual(recovered_broken.get("output_font_size"), "sm")

    def test_transient_read_permission_error_does_not_overwrite_config_with_defaults(self):
        """Si config.json está bloqueado temporalmente al leer, nunca debe sobrescribirse con defaults."""
        cfg = app.get_or_create_config()
        cfg["close_on_convert"] = True
        cfg["output_font_size"] = "sm"
        app.save_config(cfg)

        with patch(
            "md2html.adapters.storage.config_repo._read_json_dict_with_retry",
            return_value=(None, "io_error"),
        ):
            app.get_or_create_config()

        disk_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        self.assertTrue(disk_cfg.get("close_on_convert"))
        self.assertEqual(disk_cfg.get("output_font_size"), "sm")

    def test_get_or_create_config_skips_write_when_unchanged(self):
        """Lecturas repetidas sin cambios no deben reescribir config.json."""
        app.get_or_create_config()
        with patch.object(app._config_repo, "save_config") as mock_save:
            app.get_or_create_config()
            mock_save.assert_not_called()

    def test_hotkey_and_autostart_defaults_and_sanitization(self):
        """Valida defaults y saneamiento de los 6 nuevos campos de atajos y sistema."""
        defaults = app.get_or_create_config()
        self.assertTrue(defaults.get("global_hotkeys_enabled"))
        self.assertEqual(defaults.get("hotkey_open_app"), "Ctrl+Alt+M")
        self.assertEqual(defaults.get("hotkey_convert_clipboard"), "Ctrl+Alt+Shift+M")
        self.assertEqual(defaults.get("hotkey_convert_mode"), "silent")
        self.assertFalse(defaults.get("start_with_windows"))
        self.assertFalse(defaults.get("shortcut_lnk_hotkey_enabled"))

        # Valores inválidos y alias + colisión entre ambos atajos
        self.test_config.write_text(
            json.dumps({
                "root_dir": str(self.test_root),
                "global_hotkeys_enabled": 0,
                "hotkey_open_app": "alt+ctrl+k",
                "hotkey_convert_clipboard": "Ctrl+Alt+K",
                "hotkey_convert_mode": "Ventana",
                "start_with_windows": 1,
                "shortcut_lnk_hotkey_enabled": "yes",
                "recent_conversions": [],
            }),
            encoding="utf-8",
        )
        sanitized = app.get_or_create_config()
        self.assertFalse(sanitized["global_hotkeys_enabled"])
        self.assertEqual(sanitized["hotkey_open_app"], "Ctrl+Alt+K")
        # Auto-colisión limpia el segundo atajo
        self.assertEqual(sanitized["hotkey_convert_clipboard"], "")
        self.assertEqual(sanitized["hotkey_convert_mode"], "window")
        self.assertTrue(sanitized["start_with_windows"])
        self.assertTrue(sanitized["shortcut_lnk_hotkey_enabled"])


if __name__ == "__main__":
    unittest.main()

