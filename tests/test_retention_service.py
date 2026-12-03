#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests for library storage retention and hysteresis cleanup service
(md2html/core/services/retention_service.py).
"""

import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import app
import md_engine
from md2html.adapters.storage.index_cache import load_index_cache, save_index_cache
from md2html.core.services.retention_service import (
    BYTES_PER_MB,
    LibraryDocument,
    execute_retention_cleanup,
    get_library_stats,
    normalize_retention_settings,
    plan_retention_cleanup,
    scan_library_documents,
)
from tests.test_helpers import IsolatedEnvironmentTestCase


def _write_sized_html(path: Path, title: str, size_bytes: int, mtime: float) -> Path:
    """Creates an HTML file of exact byte length with a specific mtime."""
    header = f"<!DOCTYPE html><html><head><title>{title}</title></head><body><h1>{title}</h1>"
    footer = "</body></html>"
    base_len = len((header + footer).encode("utf-8"))
    pad_len = max(0, size_bytes - base_len)
    content = f"{header}{'x' * pad_len}{footer}"
    path.write_bytes(content.encode("utf-8"))
    os.utime(path, (mtime, mtime))
    return path


class TestRetentionService(IsolatedEnvironmentTestCase):
    """Comprehensive tests for retention planning, scanning, and cleanup execution."""

    def test_normalize_retention_settings_clamps_bounds_and_invalid_values(self):
        self.assertEqual(normalize_retention_settings(100, 5), (100, 5))
        self.assertEqual(normalize_retention_settings(-10, 5), (1, 0))
        self.assertEqual(normalize_retention_settings(0, 0), (1, 0))
        self.assertEqual(normalize_retention_settings(10, 15), (10, 9))
        self.assertEqual(normalize_retention_settings(10, -3), (10, 0))
        self.assertEqual(normalize_retention_settings("abc", "xyz"), (100, 5))
        self.assertEqual(normalize_retention_settings(True, False), (100, 5))
        self.assertEqual(normalize_retention_settings("250", "15"), (250, 15))

    def test_scan_excludes_protected_and_non_html_and_sorts_oldest_first(self):
        base_t = time.time() - 1000
        _write_sized_html(self.test_root / "index.html", "Index", 1024, base_t)
        _write_sized_html(self.test_root / "latest.html", "Latest", 1024, base_t + 1)
        (self.test_root / ".index_cache.json").write_text("{}", encoding="utf-8")
        (self.test_root / "notes.md").write_text("# Notes", encoding="utf-8")
        (self.test_root / "nested_folder").mkdir()

        _write_sized_html(self.test_root / "newest.html", "Newest", 2048, base_t + 30)
        _write_sized_html(self.test_root / "oldest.html", "Oldest", 2048, base_t + 10)
        _write_sized_html(self.test_root / "middle.html", "Middle", 2048, base_t + 20)

        docs = scan_library_documents(self.test_root)
        self.assertEqual([d.filename for d in docs], ["oldest.html", "middle.html", "newest.html"])

    def test_get_library_stats_empty_and_populated(self):
        empty_stats = get_library_stats(self.test_root)
        self.assertEqual(empty_stats.doc_count, 0)
        self.assertEqual(empty_stats.total_bytes, 0)
        self.assertEqual(empty_stats.total_mb, 0.0)
        self.assertEqual(empty_stats.total_size_label, "0 KB")

        t = time.time() - 100
        _write_sized_html(self.test_root / "a.html", "A", 2 * BYTES_PER_MB, t)
        _write_sized_html(self.test_root / "b.html", "B", 1 * BYTES_PER_MB, t + 10)
        _write_sized_html(self.test_root / "index.html", "Idx", 5 * BYTES_PER_MB, t + 20)

        stats = get_library_stats(self.test_root)
        self.assertEqual(stats.doc_count, 2)
        self.assertEqual(stats.total_bytes, 3 * BYTES_PER_MB)
        self.assertEqual(stats.total_mb, 3.0)
        self.assertEqual(stats.total_size_label, "3.0 MB")

    def test_plan_no_op_when_at_or_below_limit(self):
        docs = [
            LibraryDocument(Path("a.html"), "a.html", 5 * BYTES_PER_MB, 100.0),
            LibraryDocument(Path("b.html"), "b.html", 5 * BYTES_PER_MB, 200.0),
        ]
        candidates, total, max_b, target_b = plan_retention_cleanup(docs, max_size_mb=10, margin_mb=2)
        self.assertEqual(candidates, [])
        self.assertEqual(total, 10 * BYTES_PER_MB)
        self.assertEqual(max_b, 10 * BYTES_PER_MB)
        self.assertEqual(target_b, 8 * BYTES_PER_MB)

    def test_plan_hysteresis_deletes_oldest_until_below_target(self):
        docs = [
            LibraryDocument(Path("d1.html"), "d1.html", 3 * BYTES_PER_MB, 100.0),
            LibraryDocument(Path("d2.html"), "d2.html", 3 * BYTES_PER_MB, 200.0),
            LibraryDocument(Path("d3.html"), "d3.html", 3 * BYTES_PER_MB, 300.0),
            LibraryDocument(Path("d4.html"), "d4.html", 3 * BYTES_PER_MB, 400.0),
        ]
        # Total = 12 MB, Max = 10 MB, Margin = 3 MB -> Target = 7 MB.
        # Removing d1 leaves 9 MB (> 7 MB); removing d1 + d2 leaves 6 MB (<= 7 MB).
        candidates, _, _, _ = plan_retention_cleanup(docs, max_size_mb=10, margin_mb=3)
        self.assertEqual([c.filename for c in candidates], ["d1.html", "d2.html"])

    def test_plan_protects_newly_created_document_even_when_it_exceeds_limit(self):
        docs = [
            LibraryDocument(Path("old.html"), "old.html", 1 * BYTES_PER_MB, 100.0),
            LibraryDocument(Path("new_mermaid.html"), "new_mermaid.html", 4 * BYTES_PER_MB, 200.0),
        ]
        candidates, _, _, _ = plan_retention_cleanup(
            docs,
            max_size_mb=2,
            margin_mb=1,
            protected_filenames={"new_mermaid.html"},
        )
        self.assertEqual([c.filename for c in candidates], ["old.html"])

        # Only the protected file exists and still exceeds limit -> never delete it
        candidates_only_new, _, _, _ = plan_retention_cleanup(
            [docs[1]],
            max_size_mb=2,
            margin_mb=1,
            protected_filenames={"new_mermaid.html"},
        )
        self.assertEqual(candidates_only_new, [])

    def test_execute_dry_run_does_not_modify_disk_cache_or_config(self):
        base_t = time.time() - 500
        f1 = _write_sized_html(self.test_root / "doc1.html", "Doc 1", 3 * BYTES_PER_MB, base_t + 10)
        f2 = _write_sized_html(self.test_root / "doc2.html", "Doc 2", 3 * BYTES_PER_MB, base_t + 20)
        f3 = _write_sized_html(self.test_root / "doc3.html", "Doc 3", 3 * BYTES_PER_MB, base_t + 30)

        save_index_cache(self.test_root, {"doc1.html": {"title": "Doc 1", "mtime": base_t + 10, "size_kb": 3072}})
        cfg = app.get_or_create_config()

        summary = execute_retention_cleanup(
            root_dir=self.test_root,
            max_size_mb=6,
            margin_mb=2,
            dry_run=True,
            config=cfg,
            save_config_fn=app.save_config,
        )

        self.assertTrue(summary.dry_run)
        self.assertTrue(summary.exceeded)
        self.assertEqual(summary.deleted_count, 2)
        self.assertEqual(summary.deleted_filenames, ["doc1.html", "doc2.html"])
        self.assertEqual(summary.freed_mb, 6.0)
        self.assertEqual(summary.remaining_count, 1)
        self.assertEqual(summary.remaining_mb, 3.0)

        self.assertTrue(f1.exists())
        self.assertTrue(f2.exists())
        self.assertTrue(f3.exists())
        self.assertIn("doc1.html", load_index_cache(self.test_root))

    def test_execute_cleanup_deletes_oldest_and_syncs_cache_history_and_catalog(self):
        base_t = time.time() - 500
        files = []
        for idx in range(1, 5):
            fn = f"doc{idx}.html"
            fp = _write_sized_html(
                self.test_root / fn,
                f"Documento {idx}",
                3 * BYTES_PER_MB,
                base_t + idx * 10,
            )
            files.append(fp)

        md_engine.generate_index_html(self.test_root)
        cfg = app.get_or_create_config()
        self.assertEqual(len(cfg["recent_conversions"]), 4)
        self.assertIn("doc1.html", load_index_cache(self.test_root))

        # Total = 12 MB, Max = 10 MB, Margin = 3 MB -> Target = 7 MB -> delete doc1, doc2
        summary = execute_retention_cleanup(
            root_dir=self.test_root,
            max_size_mb=10,
            margin_mb=3,
            dry_run=False,
            config=cfg,
            save_config_fn=app.save_config,
            regenerate_catalog=True,
        )

        self.assertFalse(summary.dry_run)
        self.assertEqual(summary.deleted_count, 2)
        self.assertEqual(summary.deleted_filenames, ["doc1.html", "doc2.html"])
        self.assertEqual(summary.remaining_count, 2)
        self.assertEqual(summary.remaining_mb, 6.0)

        self.assertFalse(files[0].exists())
        self.assertFalse(files[1].exists())
        self.assertTrue(files[2].exists())
        self.assertTrue(files[3].exists())

        # Cache purged
        cache_after = load_index_cache(self.test_root)
        self.assertNotIn("doc1.html", cache_after)
        self.assertNotIn("doc2.html", cache_after)
        self.assertIn("doc3.html", cache_after)

        # Config recent_conversions synced
        saved_cfg = json.loads(self.test_config.read_text(encoding="utf-8"))
        saved_filenames = [r["filename"] for r in saved_cfg["recent_conversions"]]
        self.assertNotIn("doc1.html", saved_filenames)
        self.assertNotIn("doc2.html", saved_filenames)
        self.assertIn("doc3.html", saved_filenames)
        self.assertIn("doc4.html", saved_filenames)

        # Catalog and latest.html updated
        index_html = (self.test_root / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Documento 1", index_html)
        self.assertNotIn("Documento 2", index_html)
        self.assertIn("Documento 3", index_html)
        self.assertIn("Documento 4", index_html)
        self.assertIn("2 documentos · 6.0 MB", index_html)

        latest_html = (self.test_root / "latest.html").read_text(encoding="utf-8")
        self.assertIn("doc4.html", latest_html)

    def test_execute_cleanup_skips_locked_file_without_crashing(self):
        base_t = time.time() - 500
        f1 = _write_sized_html(self.test_root / "locked.html", "Locked", 3 * BYTES_PER_MB, base_t + 10)
        f2 = _write_sized_html(self.test_root / "deletable.html", "Deletable", 3 * BYTES_PER_MB, base_t + 20)
        f3 = _write_sized_html(self.test_root / "newest.html", "Newest", 3 * BYTES_PER_MB, base_t + 30)

        orig_unlink = Path.unlink
        logs = []

        def fake_unlink(self_path: Path, missing_ok: bool = False):
            if self_path.name == "locked.html":
                raise PermissionError("Locked by antivirus")
            return orig_unlink(self_path, missing_ok=missing_ok)

        with patch.object(Path, "unlink", fake_unlink):
            summary = execute_retention_cleanup(
                root_dir=self.test_root,
                max_size_mb=6,
                margin_mb=2,
                protected_filenames={"newest.html"},
                dry_run=False,
                regenerate_catalog=False,
                log_fn=logs.append,
            )

        self.assertTrue(f1.exists())
        self.assertFalse(f2.exists())
        self.assertTrue(f3.exists())
        self.assertEqual(summary.deleted_filenames, ["deletable.html"])
        self.assertEqual(summary.remaining_count, 2)
        self.assertTrue(any("locked.html" in entry for entry in logs))


if __name__ == "__main__":
    unittest.main()
