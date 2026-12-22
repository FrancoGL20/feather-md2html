#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Application use-case services."""

from md2html.core.services.catalog_service import (
    delete_document_from_library,
    generate_index_html,
    generate_latest_redirect,
    refresh_catalog_and_latest,
)
from md2html.core.services.conversion_service import convert_and_update_library
from md2html.core.services.lifecycle_service import (
    AppLifecycleState,
    run_watchdog_loop,
)
from md2html.core.services.retention_service import (
    DEFAULT_CLEANUP_MARGIN_MB,
    DEFAULT_MAX_LIBRARY_SIZE_MB,
    execute_retention_cleanup,
    get_library_stats,
    normalize_retention_settings,
    plan_retention_cleanup,
    scan_library_documents,
)

__all__ = [
    "AppLifecycleState",
    "DEFAULT_CLEANUP_MARGIN_MB",
    "DEFAULT_MAX_LIBRARY_SIZE_MB",
    "convert_and_update_library",
    "delete_document_from_library",
    "execute_retention_cleanup",
    "generate_index_html",
    "generate_latest_redirect",
    "get_library_stats",
    "normalize_retention_settings",
    "plan_retention_cleanup",
    "refresh_catalog_and_latest",
    "run_watchdog_loop",
    "scan_library_documents",
]
