#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Library storage retention and automatic cleanup use-case service.
Measures HTML library footprint via metadata-only directory scans and prunes
the oldest documents with hysteresis when the configured size limit is exceeded.
"""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from md2html.adapters.storage.index_cache import remove_many_from_index_cache
from md2html.core.models import CleanupSummary, LibraryStats, format_storage_size
from md2html.core.services.catalog_service import refresh_catalog_and_latest

BYTES_PER_MB = 1024 * 1024
DEFAULT_MAX_LIBRARY_SIZE_MB = 100
DEFAULT_CLEANUP_MARGIN_MB = 5
MIN_LIBRARY_SIZE_MB = 1
MAX_LIBRARY_SIZE_MB = 102400

_PROTECTED_SYSTEM_FILES = frozenset({"index.html", "latest.html"})


@dataclass(frozen=True)
class LibraryDocument:
    """Lightweight file metadata entry for a generated HTML document."""

    path: Path
    filename: str
    size_bytes: int
    mtime: float


def _parse_int(value: Any, fallback: int) -> int:
    """Coerces arbitrary input to int safely, returning fallback on failure."""
    if isinstance(value, bool):
        return fallback
    try:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return fallback
        return int(float(value))
    except (TypeError, ValueError):
        return fallback


def normalize_retention_settings(max_size_mb: Any, margin_mb: Any) -> Tuple[int, int]:
    """
    Validates and clamps retention thresholds so target size always stays positive
    and strictly below or equal to the configured maximum limit.
    """
    parsed_max = _parse_int(max_size_mb, DEFAULT_MAX_LIBRARY_SIZE_MB)
    safe_max = max(MIN_LIBRARY_SIZE_MB, min(MAX_LIBRARY_SIZE_MB, parsed_max))

    parsed_margin = _parse_int(margin_mb, DEFAULT_CLEANUP_MARGIN_MB)
    max_allowed_margin = max(0, safe_max - 1)
    safe_margin = max(0, min(parsed_margin, max_allowed_margin))
    return safe_max, safe_margin


def scan_library_documents(root_dir: Path) -> List[LibraryDocument]:
    """
    Scans root_dir using OS metadata only (no file reads) and returns eligible
    HTML documents sorted chronologically from oldest to newest.
    """
    if not root_dir.exists() or not root_dir.is_dir():
        return []

    docs: List[LibraryDocument] = []
    try:
        with os.scandir(root_dir) as entries:
            for entry in entries:
                name_lower = entry.name.lower()
                if not name_lower.endswith(".html") or name_lower in _PROTECTED_SYSTEM_FILES:
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                docs.append(
                    LibraryDocument(
                        path=Path(entry.path),
                        filename=entry.name,
                        size_bytes=int(stat.st_size),
                        mtime=float(stat.st_mtime),
                    )
                )
    except OSError:
        return []

    docs.sort(key=lambda doc: (doc.mtime, doc.filename.lower()))
    return docs


def get_library_stats(root_dir: Path) -> LibraryStats:
    """Computes document count and total byte footprint of the library."""
    docs = scan_library_documents(root_dir)
    total_bytes = sum(doc.size_bytes for doc in docs)
    return LibraryStats(
        doc_count=len(docs),
        total_bytes=total_bytes,
        total_mb=round(total_bytes / BYTES_PER_MB, 2),
        total_size_label=format_storage_size(total_bytes),
    )


def plan_retention_cleanup(
    docs: List[LibraryDocument],
    max_size_mb: Any,
    margin_mb: Any,
    protected_filenames: Optional[Iterable[str]] = None,
) -> Tuple[List[LibraryDocument], int, int, int]:
    """
    Pure planning function determining which oldest documents should be removed.
    Applies hysteresis: only triggers when total_bytes > max_bytes, and stops
    once remaining_bytes <= target_bytes (= max_bytes - effective_margin_bytes).

    Returns:
        (candidates_to_delete, total_bytes, max_bytes, target_bytes)
    """
    safe_max_mb, safe_margin_mb = normalize_retention_settings(max_size_mb, margin_mb)
    max_bytes = safe_max_mb * BYTES_PER_MB
    target_bytes = max(1, (safe_max_mb - safe_margin_mb) * BYTES_PER_MB)

    total_bytes = sum(doc.size_bytes for doc in docs)
    if total_bytes <= max_bytes:
        return [], total_bytes, max_bytes, target_bytes

    protected_lower: Set[str] = set(_PROTECTED_SYSTEM_FILES)
    if protected_filenames:
        for fn in protected_filenames:
            if fn:
                protected_lower.add(Path(fn).name.lower())

    remaining_bytes = total_bytes
    candidates: List[LibraryDocument] = []
    for doc in docs:
        if remaining_bytes <= target_bytes:
            break
        if doc.filename.lower() in protected_lower:
            continue
        candidates.append(doc)
        remaining_bytes -= doc.size_bytes

    return candidates, total_bytes, max_bytes, target_bytes


def execute_retention_cleanup(
    root_dir: Path,
    max_size_mb: Any,
    margin_mb: Any,
    protected_filenames: Optional[Iterable[str]] = None,
    dry_run: bool = False,
    config: Optional[Dict[str, Any]] = None,
    save_config_fn: Optional[Callable[[Dict[str, Any]], None]] = None,
    regenerate_catalog: bool = True,
    log_fn: Optional[Callable[[str], None]] = None,
) -> CleanupSummary:
    """
    Plans and optionally executes size-based retention pruning on root_dir.
    Synchronizes .index_cache.json, recent_conversions, index.html, and latest.html.
    """
    docs = scan_library_documents(root_dir)
    planned, total_bytes, max_bytes, target_bytes = plan_retention_cleanup(
        docs=docs,
        max_size_mb=max_size_mb,
        margin_mb=margin_mb,
        protected_filenames=protected_filenames,
    )
    exceeded = total_bytes > max_bytes

    if not planned:
        return CleanupSummary(
            dry_run=dry_run,
            exceeded=exceeded,
            deleted_count=0,
            freed_bytes=0,
            freed_mb=0.0,
            deleted_filenames=[],
            remaining_count=len(docs),
            remaining_bytes=total_bytes,
            remaining_mb=round(total_bytes / BYTES_PER_MB, 2),
            max_bytes=max_bytes,
            target_bytes=target_bytes,
        )

    if dry_run:
        freed_bytes = sum(doc.size_bytes for doc in planned)
        remaining_bytes = max(0, total_bytes - freed_bytes)
        return CleanupSummary(
            dry_run=True,
            exceeded=exceeded,
            deleted_count=len(planned),
            freed_bytes=freed_bytes,
            freed_mb=round(freed_bytes / BYTES_PER_MB, 2),
            deleted_filenames=[doc.filename for doc in planned],
            remaining_count=max(0, len(docs) - len(planned)),
            remaining_bytes=remaining_bytes,
            remaining_mb=round(remaining_bytes / BYTES_PER_MB, 2),
            max_bytes=max_bytes,
            target_bytes=target_bytes,
        )

    deleted_filenames: List[str] = []
    freed_bytes = 0
    for doc in planned:
        try:
            doc.path.unlink()
            deleted_filenames.append(doc.filename)
            freed_bytes += doc.size_bytes
        except FileNotFoundError:
            deleted_filenames.append(doc.filename)
            freed_bytes += doc.size_bytes
        except OSError as exc:
            if log_fn:
                log_fn(f"Aviso omitiendo eliminación de '{doc.filename}': {exc}")

    if deleted_filenames:
        try:
            remove_many_from_index_cache(root_dir, deleted_filenames)
        except Exception as exc:
            if log_fn:
                log_fn(f"Aviso limpiando caché de índice tras retención: {exc}")

        if config is not None:
            deleted_lower = {fn.lower() for fn in deleted_filenames}
            recents = config.get("recent_conversions", [])
            filtered = [
                item
                for item in recents
                if (item.get("filename") or "").lower() not in deleted_lower
                and (
                    Path(item["file_path"]).name.lower()
                    if item.get("file_path")
                    else ""
                )
                not in deleted_lower
            ]
            if len(filtered) != len(recents):
                config["recent_conversions"] = filtered
                if save_config_fn:
                    save_config_fn(config)

        if regenerate_catalog:
            try:
                refresh_catalog_and_latest(root_dir)
            except Exception as exc:
                if log_fn:
                    log_fn(f"Aviso regenerando catálogo tras retención: {exc}")

    remaining_count = max(0, len(docs) - len(deleted_filenames))
    remaining_bytes = max(0, total_bytes - freed_bytes)
    return CleanupSummary(
        dry_run=False,
        exceeded=exceeded,
        deleted_count=len(deleted_filenames),
        freed_bytes=freed_bytes,
        freed_mb=round(freed_bytes / BYTES_PER_MB, 2),
        deleted_filenames=deleted_filenames,
        remaining_count=remaining_count,
        remaining_bytes=remaining_bytes,
        remaining_mb=round(remaining_bytes / BYTES_PER_MB, 2),
        max_bytes=max_bytes,
        target_bytes=target_bytes,
    )
