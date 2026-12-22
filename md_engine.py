#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Markdown Compilation Engine Entrypoint & Public API Facade.
Delegates AST parsing, template loading, metadata caching, and library catalog
generation to the `md2html` Hexagonal Architecture package.
"""

from pathlib import Path

from md2html.adapters.storage.index_cache import (
    _INDEX_CACHE_LOCK,
    _TITLE_CACHE,
    get_cached_title_or_read,
    load_index_cache,
    remove_from_index_cache,
    save_index_cache,
)
from md2html.core.compiler import (
    DEFAULT_TOC_MAX_LEVEL,
    ItemNode,
    LANGUAGE_ALIASES,
    ListNode,
    MATH_CSS_STYLES,
    MathContext,
    SUPPORTED_LANGUAGES,
    build_math_block_html,
    build_tree,
    clean_markdown_inline,
    compile_markdown_to_body,
    detect_smart_title,
    escape,
    escape_attr,
    find_code_block_line_indices,
    format_status_badges,
    format_stem_as_title,
    generate_math_scripts,
    get_math_runtime_code,
    highlight_code,
    highlight_code_block,
    inline_formatting,
    is_list_marker,
    is_math_heading_or_line,
    normalize_toc_max_level,
    parse_list_items,
    parse_markdown,
    render_item_node,
    render_list_node,
    resolve_language,
    silence_highlighted_code,
    slugify,
    strip_fence_indent,
)
from md2html.core.services.catalog_service import (
    generate_index_html,
    generate_latest_redirect,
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
    FONT_SIZE_LABELS,
    VALID_FONT_SIZES,
    VALID_TABLE_LIST_STYLES,
    VALID_TABLE_VIEWS,
    convert_and_update_library,
    normalize_font_size,
    normalize_table_list_style,
    normalize_table_view,
)
from md2html.templates.icons import (
    ALERT_ICONS,
    ICON_BOLT,
    ICON_CHEVRON_DOWN,
    ICON_CODE,
    ICON_COPY,
    ICON_DIAGRAM,
    ICON_DOC,
    ICON_EXPORT,
    ICON_EXTERNAL,
    ICON_FIT_WIDTH,
    ICON_FOLDER,
    ICON_FONT_SIZE,
    ICON_LIST,
    ICON_LIST_ORDERED,
    ICON_SEARCH,
    ICON_SETTINGS,
    ICON_SYNC,
    ICON_TABLE,
    ICON_TAG,
    ICON_TOC,
    ICON_TOC_HIDE,
    ICON_TOC_PIN,
    ICON_WIDE_MODE,
)
from md2html.templates.loader import (
    get_code_client_js,
    get_common_styles,
    get_html_doc_template,
    get_mermaid_client_js,
    get_mermaid_runtime_code,
    get_table_client_js,
    get_table_styles,
)

COMMON_STYLES = get_common_styles()
HTML_DOC_TEMPLATE = get_html_doc_template()
MERMAID_CLIENT_JS = get_mermaid_client_js()
CODE_CLIENT_JS = get_code_client_js()
TABLE_CLIENT_JS = get_table_client_js()

__all__ = [
    "ALERT_ICONS",
    "CODE_CLIENT_JS",
    "COMMON_STYLES",
    "DEFAULT_CODE_WRAP",
    "DEFAULT_ELEMENTS_SYNC",
    "DEFAULT_FONT_SIZE",
    "DEFAULT_MERMAID_FIT",
    "DEFAULT_MERMAID_SHOW_SOURCE",
    "DEFAULT_TABLE_LIST_SHOW_HEADERS",
    "DEFAULT_TABLE_LIST_STYLE",
    "DEFAULT_TABLE_VIEW",
    "DEFAULT_TOC_MAX_LEVEL",
    "FONT_SIZE_LABELS",
    "HTML_DOC_TEMPLATE",
    "ICON_BOLT",
    "ICON_CHEVRON_DOWN",
    "ICON_CODE",
    "ICON_COPY",
    "ICON_DIAGRAM",
    "ICON_DOC",
    "ICON_EXPORT",
    "ICON_EXTERNAL",
    "ICON_FIT_WIDTH",
    "ICON_FOLDER",
    "ICON_FONT_SIZE",
    "ICON_LIST",
    "ICON_LIST_ORDERED",
    "ICON_SEARCH",
    "ICON_SETTINGS",
    "ICON_SYNC",
    "ICON_TABLE",
    "ICON_TAG",
    "ICON_TOC",
    "ICON_TOC_HIDE",
    "ICON_TOC_PIN",
    "ICON_WIDE_MODE",
    "ItemNode",
    "LANGUAGE_ALIASES",
    "ListNode",
    "MATH_CSS_STYLES",
    "MERMAID_CLIENT_JS",
    "MathContext",
    "SUPPORTED_LANGUAGES",
    "TABLE_CLIENT_JS",
    "VALID_FONT_SIZES",
    "VALID_TABLE_LIST_STYLES",
    "VALID_TABLE_VIEWS",
    "_INDEX_CACHE_LOCK",
    "_TITLE_CACHE",
    "build_math_block_html",
    "build_tree",
    "clean_markdown_inline",
    "compile_markdown_to_body",
    "convert_and_update_library",
    "detect_smart_title",
    "escape",
    "escape_attr",
    "find_code_block_line_indices",
    "format_status_badges",
    "format_stem_as_title",
    "generate_index_html",
    "generate_latest_redirect",
    "generate_math_scripts",
    "get_cached_title_or_read",
    "get_code_client_js",
    "get_math_runtime_code",
    "get_mermaid_runtime_code",
    "get_table_client_js",
    "get_table_styles",
    "highlight_code",
    "highlight_code_block",
    "inline_formatting",
    "is_list_marker",
    "is_math_heading_or_line",
    "load_index_cache",
    "normalize_font_size",
    "normalize_table_list_style",
    "normalize_table_view",
    "normalize_toc_max_level",
    "parse_list_items",
    "parse_markdown",
    "remove_from_index_cache",
    "render_item_node",
    "render_list_node",
    "resolve_language",
    "save_index_cache",
    "silence_highlighted_code",
    "slugify",
]

if __name__ == "__main__":
    test_md = (
        "# Documento de Prueba\n\n"
        "Este es un documento de prueba para verificar el motor.\n\n"
        "- [x] Tarea 1\n"
        "- [ ] Tarea 2\n\n"
        "> [!NOTE]\n"
        "> Nota de prueba."
    )
    res = convert_and_update_library(
        test_md,
        str(Path.home() / "Downloads" / "Markdown_HTML_Library"),
        "Prueba Inicial",
    )
    print("Resultado:", res)
