#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Markdown-to-HTML conversion use-case service.
Compiles Markdown input, injects offline runtimes (Mermaid/MathJax) only when
needed, writes the standalone HTML document, and updates library indices.
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from md2html.core.compiler.inline_parser import escape, escape_attr, slugify
from md2html.core.compiler.markdown_parser import (
    DEFAULT_TOC_MAX_LEVEL,
    parse_markdown,
)
from md2html.core.compiler.math_protector import generate_math_scripts
from md2html.core.services.catalog_service import (
    generate_index_html,
    generate_latest_redirect,
)
from md2html.templates.icons import (
    ICON_BOLT,
    ICON_CHEVRON_DOWN,
    ICON_CODE,
    ICON_FIT_WIDTH,
    ICON_FOLDER,
    ICON_LIST,
    ICON_LIST_ORDERED,
    ICON_SETTINGS,
    ICON_SYNC,
    ICON_TABLE,
    ICON_TAG,
    ICON_TOC,
    ICON_WIDE_MODE,
    ICON_WRAP,
)
from md2html.templates.loader import (
    get_code_client_js,
    get_code_styles,
    get_document_base_styles,
    get_html_doc_template,
    get_local_link_client_js,
    get_local_link_styles,
    get_math_styles,
    get_mermaid_client_js,
    get_mermaid_runtime_code,
    get_mermaid_styles,
    get_table_client_js,
    get_table_styles,
)

VALID_TABLE_VIEWS = ("table", "list")
DEFAULT_TABLE_VIEW = "table"
DEFAULT_TABLE_LIST_SHOW_HEADERS = True
VALID_TABLE_LIST_STYLES = ("ul", "ol")
DEFAULT_TABLE_LIST_STYLE = "ul"
DEFAULT_ELEMENTS_SYNC = True
DEFAULT_CODE_WRAP = True
DEFAULT_MERMAID_SHOW_SOURCE = False
DEFAULT_MERMAID_FIT = True
_TABLE_VIEW_ALIASES: Dict[str, str] = {
    "table": "table",
    "tabla": "table",
    "list": "list",
    "lista": "list",
}
_TABLE_LIST_STYLE_ALIASES: Dict[str, str] = {
    "ul": "ul",
    "bullet": "ul",
    "bullets": "ul",
    "viñetas": "ul",
    "vinetas": "ul",
    "ol": "ol",
    "numbered": "ol",
    "numerada": "ol",
    "numero": "ol",
}


def normalize_table_view(value: Any) -> str:
    """Normalizes configured default table view into canonical ('table'|'list')."""
    if isinstance(value, bool) or not isinstance(value, str):
        return DEFAULT_TABLE_VIEW
    return _TABLE_VIEW_ALIASES.get(value.strip().lower(), DEFAULT_TABLE_VIEW)


def normalize_table_list_style(value: Any) -> str:
    """Normalizes configured table list marker style into canonical ('ul'|'ol')."""
    if isinstance(value, bool) or not isinstance(value, str):
        return DEFAULT_TABLE_LIST_STYLE
    return _TABLE_LIST_STYLE_ALIASES.get(value.strip().lower(), DEFAULT_TABLE_LIST_STYLE)

VALID_FONT_SIZES = ("xs", "sm", "md", "lg", "xl")
DEFAULT_FONT_SIZE = "md"
FONT_SIZE_LABELS: Dict[str, str] = {
    "xs": "XS",
    "sm": "S",
    "md": "M",
    "lg": "L",
    "xl": "XL",
}
_FONT_SIZE_ALIASES: Dict[str, str] = {
    "xs": "xs",
    "muy chico": "xs",
    "extra-small": "xs",
    "sm": "sm",
    "s": "sm",
    "chico": "sm",
    "small": "sm",
    "md": "md",
    "m": "md",
    "mediano": "md",
    "medium": "md",
    "lg": "lg",
    "l": "lg",
    "grande": "lg",
    "large": "lg",
    "xl": "xl",
    "muy grande": "xl",
    "extra-large": "xl",
}


def normalize_font_size(value: Any) -> str:
    """Normalizes configured output font size into canonical ('xs'|'sm'|'md'|'lg'|'xl')."""
    if isinstance(value, bool) or not isinstance(value, str):
        return DEFAULT_FONT_SIZE
    return _FONT_SIZE_ALIASES.get(value.strip().lower(), DEFAULT_FONT_SIZE)


def _compact_css(css: str) -> str:
    """Losslessly removes CSS comments and redundant whitespace while preserving property tokens."""
    cleaned = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return re.sub(r"\s*([{};])\s*", r"\1", cleaned)


def _compact_template(tpl: str) -> str:
    """Strips blank lines and leading/trailing line indentation from the HTML template before formatting."""
    return "\n".join(line.strip() for line in tpl.splitlines() if line.strip())


_GENERIC_STEMS = frozenset(
    {"temp", "input", "a", "b", "test", "tmp", "untitled", "document", "documento"}
)


def convert_and_update_library(
    md_text: str,
    root_dir_str: str,
    custom_title: Optional[str] = None,
    input_file_path: Optional[str] = None,
    read_code_aloud: bool = True,
    toc_max_level: int = DEFAULT_TOC_MAX_LEVEL,
    output_font_size: str = DEFAULT_FONT_SIZE,
    wide_mode: bool = False,
    toc_collapsed: bool = False,
    table_default_view: str = DEFAULT_TABLE_VIEW,
    table_list_show_headers: bool = DEFAULT_TABLE_LIST_SHOW_HEADERS,
    table_list_style: str = DEFAULT_TABLE_LIST_STYLE,
    elements_sync_default: bool = DEFAULT_ELEMENTS_SYNC,
    code_wrap_default: bool = DEFAULT_CODE_WRAP,
    mermaid_show_source_default: bool = DEFAULT_MERMAID_SHOW_SOURCE,
    mermaid_fit_default: bool = DEFAULT_MERMAID_FIT,
) -> Dict[str, Any]:
    """
    Compiles Markdown to a standalone HTML document, persists it to root_dir_str,
    regenerates index.html and latest.html, and returns conversion metadata.
    """
    try:
        root_dir = Path(root_dir_str).resolve()
        root_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        root_dir = (Path.home() / "Downloads" / "Markdown_HTML_Library").resolve()
        root_dir.mkdir(parents=True, exist_ok=True)

    parsed = parse_markdown(
        md_text,
        custom_title=custom_title,
        input_file_path=input_file_path,
        read_code_aloud=read_code_aloud,
        toc_max_level=toc_max_level,
    )
    final_title = parsed["title"]

    words = len(re.findall(r"\w+", md_text))
    minutes = max(1, round(words / 190))
    reading_time = f"~{minutes} min de lectura"
    now = datetime.now()
    now_str = now.strftime("%d/%m/%Y %I:%M %p")

    if (
        input_file_path
        and Path(input_file_path).exists()
        and Path(input_file_path).stem.lower() not in _GENERIC_STEMS
    ):
        base_slug = slugify(Path(input_file_path).stem)
    else:
        base_slug = slugify(final_title)

    filename = f"{base_slug}.html"
    out_path = root_dir / filename

    if out_path.exists():
        time_suffix = now.strftime("%Y%m%d_%H%M%S")
        filename = f"{base_slug}_{time_suffix}.html"
        out_path = root_dir / filename

    code_injection = ""
    if parsed.get("has_code"):
        code_injection = f"  <script>\n{get_code_client_js()}\n  </script>"

    table_injection = ""
    if parsed.get("has_table"):
        table_injection = f"  <script>\n{get_table_client_js()}\n  </script>"

    mermaid_injection = ""
    if parsed.get("has_mermaid"):
        runtime_js = get_mermaid_runtime_code()
        client_js = get_mermaid_client_js()
        if runtime_js:
            mermaid_injection = f"  <script>\n{runtime_js}\n  </script>\n  <script>\n{client_js}\n  </script>"
        else:
            mermaid_injection = f"  <script>\n{client_js}\n  </script>"

    math_injection = ""
    if parsed.get("has_math"):
        math_injection = generate_math_scripts()

    local_link_injection = ""
    if parsed.get("has_local_links"):
        local_link_injection = f"  <script>\n{get_local_link_client_js()}\n  </script>"

    has_toc = bool(parsed.get("toc"))
    safe_toc_collapsed = bool(toc_collapsed) and has_toc

    toc_toggle = ""
    if has_toc:
        toc_active_cls = "" if safe_toc_collapsed else " active"
        toc_aria_pressed = "false" if safe_toc_collapsed else "true"
        toc_btn_title = (
            "Mostrar índice de contenido" if safe_toc_collapsed else "Ocultar índice de contenido"
        )
        toc_toggle = (
            f'<button type="button" class="theme-toggle-btn toc-toggle-btn{toc_active_cls}" id="toc-toggle-btn" '
            f'onclick="toggleTocVisibility()" '
            f'aria-pressed="{toc_aria_pressed}" '
            f'title="{toc_btn_title}">\n'
            f"          {ICON_TOC}\n"
            f'          <span class="ui-text" data-ui-text="Índice"></span>\n'
            f"        </button>"
        )

    header_title_id = (
        f' id="{escape_attr(parsed["title_id"])}"' if parsed.get("title_id") else ""
    )

    safe_table_view = normalize_table_view(table_default_view)
    safe_table_headers = bool(table_list_show_headers)
    safe_table_list_style = normalize_table_list_style(table_list_style)
    safe_elements_sync = bool(elements_sync_default)
    safe_code_wrap = bool(code_wrap_default)
    safe_mermaid_show_source = bool(mermaid_show_source_default)
    safe_mermaid_fit = bool(mermaid_fit_default)

    table_count = int(parsed.get("table_count", 0) or 0)
    code_count = int(parsed.get("code_count", 0) or 0)
    mermaid_count = int(parsed.get("mermaid_count", 0) or 0)

    def _sync_badge_text(count: int) -> str:
        return f"{count}/{count} sync" if safe_elements_sync else f"0/{count} sync"

    table_settings_section = ""
    if parsed.get("has_table"):
        t_view_table_cls = " active" if safe_table_view == "table" else ""
        t_view_list_cls = " active" if safe_table_view == "list" else ""
        t_hdr_cls = " active" if safe_table_headers else ""
        t_hdr_label = "Con títulos" if safe_table_headers else "Solo contenido"
        t_style_ul_cls = " active" if safe_table_list_style == "ul" else ""
        t_style_ol_cls = " active" if safe_table_list_style == "ol" else ""
        t_resync_hidden = " hidden" if safe_elements_sync else ""
        table_settings_section = (
            f'<div class="doc-settings-section" id="doc-settings-tables">\n'
            f'  <div class="doc-settings-section-header">\n'
            f'    <span class="ui-text" data-ui-text="Tablas ({table_count})"></span>\n'
            f'    <div class="doc-settings-section-meta">\n'
            f'      <span class="doc-settings-badge ui-text" id="global-table-sync-status" data-ui-text="{_sync_badge_text(table_count)}"></span>\n'
            f'      <button type="button" class="doc-resync-btn" id="global-table-resync-btn" onclick="resyncAllTables()"{t_resync_hidden} title="Resincronizar todas las tablas con la configuración del documento">\n'
            f'        <span class="ui-text" data-ui-text="Resync"></span>\n'
            f"      </button>\n"
            f"    </div>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Vista"></span>\n'
            f'    <div class="doc-seg-group" role="group" aria-label="Vista global de tablas">\n'
            f'      <button type="button" class="doc-seg-btn{t_view_table_cls}" id="global-table-view-table" onclick="setAllTablesView(\'table\')" aria-pressed="{"true" if safe_table_view == "table" else "false"}">\n'
            f"        {ICON_TABLE}\n"
            f'        <span class="ui-text" data-ui-text="Tabla"></span>\n'
            f"      </button>\n"
            f'      <button type="button" class="doc-seg-btn{t_view_list_cls}" id="global-table-view-list" onclick="setAllTablesView(\'list\')" aria-pressed="{"true" if safe_table_view == "list" else "false"}">\n'
            f"        {ICON_LIST}\n"
            f'        <span class="ui-text" data-ui-text="Lista"></span>\n'
            f"      </button>\n"
            f"    </div>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Títulos de columna"></span>\n'
            f'    <button type="button" class="doc-toggle-pill{t_hdr_cls}" id="global-table-headers-btn" onclick="toggleAllTablesHeaders()" aria-pressed="{"true" if safe_table_headers else "false"}">\n'
            f"      {ICON_TAG}\n"
            f'      <span class="ui-text" data-ui-text="{t_hdr_label}"></span>\n'
            f"    </button>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Estilo de lista"></span>\n'
            f'    <div class="doc-seg-group" role="group" aria-label="Estilo global de lista">\n'
            f'      <button type="button" class="doc-seg-btn{t_style_ul_cls}" id="global-table-style-ul" onclick="setAllTablesListStyle(\'ul\')" aria-pressed="{"true" if safe_table_list_style == "ul" else "false"}">\n'
            f"        {ICON_LIST}\n"
            f'        <span class="ui-text" data-ui-text="• Viñetas"></span>\n'
            f"      </button>\n"
            f'      <button type="button" class="doc-seg-btn{t_style_ol_cls}" id="global-table-style-ol" onclick="setAllTablesListStyle(\'ol\')" aria-pressed="{"true" if safe_table_list_style == "ol" else "false"}">\n'
            f"        {ICON_LIST_ORDERED}\n"
            f'        <span class="ui-text" data-ui-text="1. Numerada"></span>\n'
            f"      </button>\n"
            f"    </div>\n"
            f"  </div>\n"
            f"</div>"
        )

    code_settings_section = ""
    if parsed.get("has_code"):
        active_cls = " active" if read_code_aloud else ""
        code_read_label = "Código: Legible" if read_code_aloud else "Código: Omitido"
        c_wrap_cls = " active" if safe_code_wrap else ""
        c_wrap_label = "Ajuste activo" if safe_code_wrap else "Scroll horizontal"
        c_resync_hidden = " hidden" if safe_elements_sync else ""
        code_settings_section = (
            f'<div class="doc-settings-section" id="doc-settings-code">\n'
            f'  <div class="doc-settings-section-header">\n'
            f'    <span class="ui-text" data-ui-text="Código ({code_count})"></span>\n'
            f'    <div class="doc-settings-section-meta">\n'
            f'      <span class="doc-settings-badge ui-text" id="global-code-sync-status" data-ui-text="{_sync_badge_text(code_count)}"></span>\n'
            f'      <button type="button" class="doc-resync-btn" id="global-code-resync-btn" onclick="resyncAllCode()"{c_resync_hidden} title="Resincronizar todos los bloques de código">\n'
            f'        <span class="ui-text" data-ui-text="Resync"></span>\n'
            f"      </button>\n"
            f"    </div>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Ajuste de línea"></span>\n'
            f'    <button type="button" class="doc-toggle-pill{c_wrap_cls}" id="global-code-wrap-btn" onclick="toggleAllCodeWrap()" aria-pressed="{"true" if safe_code_wrap else "false"}">\n'
            f"      {ICON_WRAP}\n"
            f'      <span class="ui-text" data-ui-text="{c_wrap_label}"></span>\n'
            f"    </button>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Lector en voz alta"></span>\n'
            f'    <button type="button" class="doc-toggle-pill code-read-btn{active_cls}" id="code-read-btn" '
            f'onclick="toggleCodeReadAloud()" '
            f'title="Alternar si el lector en voz alta lee o salta los bloques de código">\n'
            f"      {ICON_CODE}\n"
            f'      <span class="ui-text" data-ui-text="{code_read_label}"></span>\n'
            f"    </button>\n"
            f"  </div>\n"
            f"</div>"
        )

    mermaid_settings_section = ""
    if parsed.get("has_mermaid"):
        m_src_cls = " active" if safe_mermaid_show_source else ""
        m_src_label = "Visible" if safe_mermaid_show_source else "Oculto"
        m_fit_cls = " active" if safe_mermaid_fit else ""
        m_fit_label = "Ajustar" if safe_mermaid_fit else "Tamaño real"
        m_resync_hidden = " hidden" if safe_elements_sync else ""
        mermaid_settings_section = (
            f'<div class="doc-settings-section" id="doc-settings-mermaid">\n'
            f'  <div class="doc-settings-section-header">\n'
            f'    <span class="ui-text" data-ui-text="Diagramas ({mermaid_count})"></span>\n'
            f'    <div class="doc-settings-section-meta">\n'
            f'      <span class="doc-settings-badge ui-text" id="global-mermaid-sync-status" data-ui-text="{_sync_badge_text(mermaid_count)}"></span>\n'
            f'      <button type="button" class="doc-resync-btn" id="global-mermaid-resync-btn" onclick="resyncAllMermaid()"{m_resync_hidden} title="Resincronizar todos los diagramas Mermaid">\n'
            f'        <span class="ui-text" data-ui-text="Resync"></span>\n'
            f"      </button>\n"
            f"    </div>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Código fuente"></span>\n'
            f'    <button type="button" class="doc-toggle-pill{m_src_cls}" id="global-mermaid-source-btn" onclick="toggleAllMermaidSource()" aria-pressed="{"true" if safe_mermaid_show_source else "false"}">\n'
            f"      {ICON_CODE}\n"
            f'      <span class="ui-text" data-ui-text="{m_src_label}"></span>\n'
            f"    </button>\n"
            f"  </div>\n"
            f'  <div class="doc-settings-row">\n'
            f'    <span class="doc-settings-label ui-text" data-ui-text="Ajustar al ancho"></span>\n'
            f'    <button type="button" class="doc-toggle-pill{m_fit_cls}" id="global-mermaid-fit-btn" onclick="toggleAllMermaidFit()" aria-pressed="{"true" if safe_mermaid_fit else "false"}">\n'
            f"      {ICON_FIT_WIDTH}\n"
            f'      <span class="ui-text" data-ui-text="{m_fit_label}"></span>\n'
            f"    </button>\n"
            f"  </div>\n"
            f"</div>"
        )

    safe_font_size = normalize_font_size(output_font_size)
    safe_wide_mode = bool(wide_mode)
    html_classes = []
    if safe_wide_mode:
        html_classes.append("wide-mode")
    if safe_toc_collapsed:
        html_classes.append("toc-hidden")
    html_class_attr = f' class="{" ".join(html_classes)}"' if html_classes else ""
    default_wide = "true" if safe_wide_mode else "false"
    default_toc_hidden = "true" if safe_toc_collapsed else "false"
    wide_active_cls = " active" if safe_wide_mode else ""
    wide_aria_pressed = "true" if safe_wide_mode else "false"
    wide_title = "Volver al ancho estándar" if safe_wide_mode else "Activar ancho completo"

    raw_styles = get_document_base_styles()
    if parsed.get("has_code") or parsed.get("has_mermaid"):
        raw_styles += get_code_styles()
    if parsed.get("has_table"):
        raw_styles += get_table_styles()
    if parsed.get("has_mermaid"):
        raw_styles += get_mermaid_styles()
    if parsed.get("has_math"):
        raw_styles += get_math_styles()
    if parsed.get("has_local_links"):
        raw_styles += get_local_link_styles()
    template = _compact_template(get_html_doc_template())
    html_out = template.format(
        title=escape(final_title),
        styles=_compact_css(raw_styles),
        html_class_attr=html_class_attr,
        font_size=safe_font_size,
        font_size_label=FONT_SIZE_LABELS[safe_font_size],
        default_wide=default_wide,
        default_toc_hidden=default_toc_hidden,
        default_table_view=safe_table_view,
        default_table_list_headers="true" if safe_table_headers else "false",
        default_elements_sync="true" if safe_elements_sync else "false",
        default_table_list_style=safe_table_list_style,
        default_code_wrap="true" if safe_code_wrap else "false",
        default_mermaid_show_source="true" if safe_mermaid_show_source else "false",
        default_mermaid_fit="true" if safe_mermaid_fit else "false",
        wide_active_cls=wide_active_cls,
        wide_aria_pressed=wide_aria_pressed,
        wide_title=wide_title,
        header_title=escape(final_title),
        header_title_id=header_title_id,
        header_badge="",
        header_subtitle="",
        body_content=parsed["body"],
        toc_content=parsed["toc"],
        reading_time=escape_attr(reading_time),
        word_count=escape_attr(f"{words:,}"),
        generated_date=escape_attr(now_str),
        footer_date=escape_attr(now_str),
        icon_folder=ICON_FOLDER,
        icon_bolt=ICON_BOLT,
        icon_settings=ICON_SETTINGS,
        icon_chevron_down=ICON_CHEVRON_DOWN,
        icon_wide_mode=ICON_WIDE_MODE,
        toc_toggle=toc_toggle,
        table_settings_section=table_settings_section,
        code_settings_section=code_settings_section,
        mermaid_settings_section=mermaid_settings_section,
        code_scripts=code_injection,
        table_scripts=table_injection,
        mermaid_scripts=mermaid_injection,
        math_scripts=math_injection,
        local_link_scripts=local_link_injection,
    )

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_out)

    index_file = generate_index_html(root_dir, known_titles={filename: final_title})
    latest_file = generate_latest_redirect(root_dir, out_path, final_title)

    return {
        "success": True,
        "file_path": str(out_path),
        "file_url": f"file:///{out_path.as_posix()}",
        "filename": out_path.name,
        "title": final_title,
        "index_path": str(index_file),
        "index_url": f"file:///{index_file.as_posix()}",
        "latest_url": f"file:///{latest_file.as_posix()}",
        "words": words,
        "reading_time": reading_time,
        "root_dir": str(root_dir),
        "timestamp": now_str,
    }
