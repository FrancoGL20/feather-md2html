#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Single-pass Markdown lexical and syntactic compiler.
Transforms Markdown documents into structured HTML with TOC, GitHub callout alerts,
interactive Mermaid diagram cards, LaTeX MathJax blocks, and responsive tables.
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from md2html.core.compiler.ast_nodes import (
    build_tree,
    is_list_marker,
    parse_list_items,
    render_list_node,
    strip_fence_indent,
)
from md2html.core.compiler.inline_parser import (
    clean_markdown_inline,
    escape,
    escape_attr,
    highlight_code_block,
    inline_formatting,
    silence_highlighted_code,
    slugify,
)
from md2html.core.compiler.math_protector import (
    _TOKEN_BLOCK_PREFIX,
    _TOKEN_INLINE_PREFIX,
    MathContext,
    build_math_block_html,
)
from md2html.core.compiler.title_detector import detect_smart_title
from md2html.templates.icons import (
    ALERT_ICONS,
    ICON_CHEVRON_DOWN,
    ICON_CODE,
    ICON_COPY,
    ICON_DIAGRAM,
    ICON_DOC,
    ICON_EXPORT,
    ICON_EXTERNAL,
    ICON_FIT_WIDTH,
    ICON_LIST,
    ICON_LIST_ORDERED,
    ICON_SYNC,
    ICON_TABLE,
    ICON_TAG,
    ICON_TOC_HIDE,
    ICON_TOC_PIN,
    ICON_WRAP,
)

DEFAULT_TOC_MAX_LEVEL = 4


def normalize_toc_max_level(value: Any) -> int:
    """Clamps the configured maximum heading depth for the TOC to the valid H1..H6 range."""
    if isinstance(value, bool):
        return DEFAULT_TOC_MAX_LEVEL
    try:
        lvl = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TOC_MAX_LEVEL
    return max(1, min(6, lvl))


def sanitize_mermaid_code(code: str) -> str:
    """Normalizes non-standard reverse and bidirectional arrows into valid Mermaid flowchart syntax."""
    # Repair reverse thick arrow with label: A <==|text| B -> A <==>|text| B
    code = re.sub(r"<==\|", "<==>|", code)
    # Repair reverse thin arrow with label: A <--|text| B -> A <-->|text| B
    code = re.sub(r"<--\|", "<-->|", code)
    # Repair reverse arrows with quoted strings missing closing arrow: A <== "text" == B -> A <== "text" ==> B
    code = re.sub(r'(<==\s*"[^"]*"\s*)==(?=\s)', r"\1==>", code)
    code = re.sub(r'(<--\s*"[^"]*"\s*)--(?=\s)', r"\1-->", code)
    # Repair stand-alone invalid reverse arrows: A <== B -> A <==> B (only when not followed by quoted text)
    code = re.sub(r'(?<=\s)<==(?=\s+(?!"))', "<==>", code)
    code = re.sub(r'(?<=\s)<--(?=\s+(?!"))', "<-->", code)
    return code


def _build_mermaid_card_html(diag_id: str, esc_code: str) -> str:
    """Builds the interactive HTML container for a Mermaid diagram block with export menu."""
    return (
        f'<div class="mermaid-block" id="block-{diag_id}">\n'
        f'  <div class="mermaid-header" aria-hidden="true">\n'
        f'    <div class="mermaid-title">\n'
        f"      {ICON_DIAGRAM}\n"
        f'      <span class="ui-text" data-ui-text="Diagrama Mermaid"></span>\n'
        f"    </div>\n"
        f'    <div class="mermaid-actions">\n'
        f'      <button type="button" class="copy-btn sync-btn active" onclick="toggleMermaidSync(\'{diag_id}\')" aria-pressed="true" title="Sincronizado con el documento (clic para independizar)">\n'
        f"        {ICON_SYNC}\n"
        f'        <span class="ui-text" data-ui-text="Sync"></span>\n'
        f"      </button>\n"
        f'      <button type="button" class="copy-btn fit-btn active" onclick="toggleMermaidFit(\'{diag_id}\', this)" aria-pressed="true" title="Alternar entre ajustar al ancho y tamaño real con scroll">\n'
        f"        {ICON_FIT_WIDTH}\n"
        f'        <span class="ui-text" data-ui-text="Ajustar"></span>\n'
        f"      </button>\n"
        f'      <div class="mermaid-export-wrapper">\n'
        f'        <button class="copy-btn export-btn" onclick="toggleMermaidExportMenu(\'{diag_id}\', event)" title="Exportar diagrama en SVG, PNG o JPG">\n'
        f"          {ICON_EXPORT}\n"
        f'          <span class="ui-text" data-ui-text="Exportar"></span>\n'
        f"          {ICON_CHEVRON_DOWN}\n"
        f"        </button>\n"
        f'        <div class="mermaid-export-menu" id="export-menu-{diag_id}">\n'
        f'          <div class="export-menu-header ui-text" data-ui-text="Abrir en nueva pestaña"></div>\n'
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'svg\', \'tab\')">\n'
        f"            {ICON_EXTERNAL}\n"
        f'            <span class="ui-text" data-ui-text="SVG (Vectorial infinito)"></span>\n'
        f"          </button>\n"
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'png\', \'tab\')">\n'
        f"            {ICON_EXTERNAL}\n"
        f'            <span class="ui-text" data-ui-text="PNG (Alta resolución)"></span>\n'
        f"          </button>\n"
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'jpg\', \'tab\')">\n'
        f"            {ICON_EXTERNAL}\n"
        f'            <span class="ui-text" data-ui-text="JPG (Alta resolución)"></span>\n'
        f"          </button>\n"
        f'          <div class="export-menu-sep"></div>\n'
        f'          <div class="export-menu-header ui-text" data-ui-text="Descargar archivo"></div>\n'
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'svg\', \'download\')">\n'
        f"            {ICON_EXPORT}\n"
        f'            <span class="ui-text" data-ui-text="Descargar SVG"></span>\n'
        f"          </button>\n"
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'png\', \'download\')">\n'
        f"            {ICON_EXPORT}\n"
        f'            <span class="ui-text" data-ui-text="Descargar PNG"></span>\n'
        f"          </button>\n"
        f'          <button class="export-menu-item" onclick="exportMermaidDiagram(\'{diag_id}\', \'jpg\', \'download\')">\n'
        f"            {ICON_EXPORT}\n"
        f'            <span class="ui-text" data-ui-text="Descargar JPG"></span>\n'
        f"          </button>\n"
        f"        </div>\n"
        f"      </div>\n"
        f'      <button class="copy-btn toggle-source-btn" onclick="toggleMermaidSource(\'{diag_id}\', this)" title="Ver u ocultar código Mermaid">\n'
        f"        {ICON_CODE}\n"
        f'        <span class="ui-text" data-ui-text="Ver código"></span>\n'
        f"      </button>\n"
        f'      <button class="copy-btn" onclick="copyMermaidSource(\'{diag_id}\', this)" title="Copiar definición Mermaid">\n'
        f"        {ICON_COPY}\n"
        f'        <span class="ui-text" data-ui-text="Copiar"></span>\n'
        f"      </button>\n"
        f"    </div>\n"
        f"  </div>\n"
        f'  <div class="mermaid-render" id="render-{diag_id}">\n'
        f'    <div class="mermaid-loading ui-text" aria-hidden="true" data-ui-text="Cargando diagrama..."></div>\n'
        f"  </div>\n"
        f'  <div class="mermaid-source" id="source-{diag_id}" style="display: none;" aria-hidden="true">\n'
        f'    <pre><code class="language-mermaid">{esc_code}</code></pre>\n'
        f"  </div>\n"
        f'  <div id="raw-{diag_id}" style="display: none;" aria-hidden="true">{esc_code}</div>\n'
        f"</div>"
    )


def _split_table_row(row_line: str) -> List[str]:
    """Splits a Markdown table row into cells without breaking on escaped pipes or inline code spans."""
    s = row_line.strip()
    if s.startswith("|"):
        s = s[1:]
    cells: List[str] = []
    buf: List[str] = []
    i = 0
    n = len(s)
    in_code_ticks = 0
    ended_with_pipe = False

    while i < n:
        ch = s[i]
        if ch == "`":
            tick_end = i
            while tick_end < n and s[tick_end] == "`":
                tick_end += 1
            tick_len = tick_end - i
            if in_code_ticks == 0:
                if re.search(rf"(?<!`){'`' * tick_len}(?!`)", s[tick_end:]):
                    in_code_ticks = tick_len
            elif tick_len == in_code_ticks:
                in_code_ticks = 0
            buf.append(s[i:tick_end])
            i = tick_end
            ended_with_pipe = False
            continue

        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt == "|":
                buf.append("|")
                i += 2
                ended_with_pipe = False
                continue
            if nxt == "\\":
                buf.append("\\\\")
                i += 2
                ended_with_pipe = False
                continue

        if ch == "|" and in_code_ticks == 0:
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            ended_with_pipe = True
            continue

        buf.append(ch)
        i += 1
        ended_with_pipe = False

    if not ended_with_pipe:
        cells.append("".join(buf).strip())
    return cells


def _build_table_block_html(
    table_id: str,
    headers_raw: List[str],
    rows_raw: List[List[str]],
    align_names: List[str],
    math_ctx: Optional[MathContext] = None,
) -> str:
    """Builds the interactive .table-block wrapper with silent controls, table view, and list view placeholder."""
    col_count = max(len(headers_raw), max((len(r) for r in rows_raw), default=0))
    row_count = len(rows_raw)

    norm_headers = [headers_raw[c] if c < len(headers_raw) else "" for c in range(col_count)]
    norm_aligns = [align_names[c] if c < len(align_names) else "" for c in range(col_count)]
    norm_rows = [
        [r[c] if c < len(r) else "" for c in range(col_count)]
        for r in rows_raw
    ]

    align_attrs = [
        f' style="text-align: {a};"' if a in ("left", "center", "right") else ""
        for a in norm_aligns
    ]

    th_html = "".join(
        f"<th{align_attrs[col]}>{inline_formatting(h)}</th>"
        for col, h in enumerate(norm_headers)
    )
    tr_html = []
    for row in norm_rows:
        tds = "".join(
            f"<td{align_attrs[col]}>{inline_formatting(c)}</td>"
            for col, c in enumerate(row)
        )
        tr_html.append(f"<tr>{tds}</tr>")

    def _restore_md(cell: str) -> str:
        return math_ctx.restore_markdown(cell) if math_ctx is not None else cell

    raw_payload = {
        "headers": [_restore_md(h) for h in norm_headers],
        "alignments": norm_aligns,
        "rows": [[_restore_md(c) for c in row] for row in norm_rows],
    }
    raw_table_attr = escape_attr(json.dumps(raw_payload, ensure_ascii=False))
    tbody_html = "".join(tr_html)

    return (
        f'<div class="table-block" id="{table_id}" data-table-id="{table_id}" data-raw-table="{raw_table_attr}">\n'
        f'  <div class="table-header" aria-hidden="true">\n'
        f'    <div class="table-title">\n'
        f"      {ICON_TABLE}\n"
        f'      <span class="ui-text" data-ui-text="Tabla"></span>\n'
        f'      <span class="table-meta ui-text" data-ui-text="{row_count} × {col_count}"></span>\n'
        f"    </div>\n"
        f'    <div class="table-actions">\n'
        f'      <div class="table-seg-group" role="group" aria-label="Vista de tabla">\n'
        f'        <button type="button" class="table-seg-btn active" data-view-target="table" onclick="setTableView(\'{table_id}\', \'table\')" aria-pressed="true" title="Ver como tabla">\n'
        f"          {ICON_TABLE}\n"
        f'          <span class="ui-text" data-ui-text="Tabla"></span>\n'
        f"        </button>\n"
        f'        <button type="button" class="table-seg-btn" data-view-target="list" onclick="setTableView(\'{table_id}\', \'list\')" aria-pressed="false" title="Convertir vista a lista">\n'
        f"          {ICON_LIST}\n"
        f'          <span class="ui-text" data-ui-text="Lista"></span>\n'
        f"        </button>\n"
        f"      </div>\n"
        f'      <button type="button" class="table-action-btn table-list-only table-headers-btn active" onclick="toggleTableListHeaders(\'{table_id}\')" aria-pressed="true" title="Mostrar u ocultar encabezados de columna en la lista">\n'
        f"        {ICON_TAG}\n"
        f'        <span class="ui-text" data-ui-text="Títulos"></span>\n'
        f"      </button>\n"
        f'      <button type="button" class="table-action-btn table-list-only table-style-btn" onclick="toggleTableListStyle(\'{table_id}\')" aria-pressed="false" title="Alternar entre viñetas y lista numerada">\n'
        f"        {ICON_LIST_ORDERED}\n"
        f'        <span class="ui-text" data-ui-text="• / 1."></span>\n'
        f"      </button>\n"
        f'      <button type="button" class="table-action-btn table-sync-btn active" onclick="toggleTableSync(\'{table_id}\')" aria-pressed="true" title="Sincronizado con el documento (clic para independizar)">\n'
        f"        {ICON_SYNC}\n"
        f'        <span class="ui-text" data-ui-text="Sync"></span>\n'
        f"      </button>\n"
        f'      <div class="table-copy-wrapper">\n'
        f'        <button type="button" class="table-action-btn table-copy-btn" onclick="toggleTableCopyMenu(\'{table_id}\', event)" aria-expanded="false" aria-controls="table-copy-menu-{table_id}" title="Copiar tabla en distintos formatos">\n'
        f"          {ICON_COPY}\n"
        f'          <span class="ui-text" data-ui-text="Copiar"></span>\n'
        f"          {ICON_CHEVRON_DOWN}\n"
        f"        </button>\n"
        f'        <div class="table-copy-menu" id="table-copy-menu-{table_id}" role="menu">\n'
        f'          <div class="table-copy-menu-header ui-text" data-ui-text="Copiar tabla como"></div>\n'
        f'          <button type="button" class="table-copy-item" onclick="copyTableAs(\'{table_id}\', \'markdown\')" role="menuitem">\n'
        f"            {ICON_CODE}\n"
        f'            <span class="ui-text" data-ui-text="Markdown (GFM)"></span>\n'
        f"          </button>\n"
        f'          <button type="button" class="table-copy-item" onclick="copyTableAs(\'{table_id}\', \'excel\')" role="menuitem">\n'
        f"            {ICON_TABLE}\n"
        f'            <span class="ui-text" data-ui-text="Excel / Sheets (TSV)"></span>\n'
        f"          </button>\n"
        f'          <button type="button" class="table-copy-item" onclick="copyTableAs(\'{table_id}\', \'notion\')" role="menuitem">\n'
        f"            {ICON_DOC}\n"
        f'            <span class="ui-text" data-ui-text="Notion / Docs (Tabla rica)"></span>\n'
        f"          </button>\n"
        f'          <div class="table-copy-menu-sep"></div>\n'
        f'          <div class="table-copy-menu-header ui-text" data-ui-text="Copiar vista lista"></div>\n'
        f'          <button type="button" class="table-copy-item" onclick="copyTableAs(\'{table_id}\', \'list\')" role="menuitem">\n'
        f"            {ICON_LIST}\n"
        f'            <span class="ui-text" data-ui-text="Lista Markdown"></span>\n'
        f"          </button>\n"
        f"        </div>\n"
        f"      </div>\n"
        f"    </div>\n"
        f"  </div>\n"
        f'  <div class="table-container">\n'
        f"    <table>\n"
        f"      <thead><tr>{th_html}</tr></thead>\n"
        f"      <tbody>{tbody_html}</tbody>\n"
        f"    </table>\n"
        f"  </div>\n"
        f'  <div class="table-list-view" id="table-list-{table_id}" hidden aria-hidden="true"></div>\n'
        f"</div>"
    )


def _render_table_block(
    table_lines: List[str],
    has_separator: bool,
    table_id: str = "table-1",
    math_ctx: Optional[MathContext] = None,
) -> str:
    """Renders a contiguous sequence of Markdown table lines into an interactive .table-block."""
    if has_separator:
        headers = _split_table_row(table_lines[0])
        align_cells = _split_table_row(table_lines[1])
        align_names = []
        for a in align_cells:
            a_s = a.strip()
            if a_s.startswith(":") and a_s.endswith(":"):
                align_names.append("center")
            elif a_s.endswith(":"):
                align_names.append("right")
            elif a_s.startswith(":"):
                align_names.append("left")
            else:
                align_names.append("")
        data_rows = table_lines[2:]
    else:
        headers = _split_table_row(table_lines[0])
        align_names = ["" for _ in headers]
        data_rows = table_lines[1:]

    rows_raw = [_split_table_row(r_line) for r_line in data_rows]
    return _build_table_block_html(
        table_id=table_id,
        headers_raw=headers,
        rows_raw=rows_raw,
        align_names=align_names,
        math_ctx=math_ctx,
    )


def _render_tsv_table_block(
    tsv_lines: List[str],
    table_id: str = "table-1",
    math_ctx: Optional[MathContext] = None,
) -> str:
    """Renders a sequence of tab-separated lines into an interactive .table-block."""
    if not tsv_lines:
        return ""
    headers = [c.strip() for c in tsv_lines[0].split("\t")]
    align_names = ["" for _ in headers]
    rows_raw = [[c.strip() for c in r_line.split("\t")] for r_line in tsv_lines[1:]]
    return _build_table_block_html(
        table_id=table_id,
        headers_raw=headers,
        rows_raw=rows_raw,
        align_names=align_names,
        math_ctx=math_ctx,
    )


def parse_markdown(
    md_text: str,
    custom_title: Optional[str] = None,
    input_file_path: Optional[str] = None,
    read_code_aloud: bool = True,
    toc_max_level: int = DEFAULT_TOC_MAX_LEVEL,
) -> Dict[str, Any]:
    """
    Compiles raw Markdown text into a structured dictionary containing the HTML body,
    detected title, table of contents, YAML frontmatter, and runtime feature flags.
    """
    max_toc_level = normalize_toc_max_level(toc_max_level)
    md_text = md_text.lstrip("\ufeff")

    math_ctx = MathContext()
    md_text = math_ctx.protect_markdown(md_text)

    lines = md_text.splitlines()

    frontmatter: Dict[str, str] = {}
    idx = 0
    if len(lines) > 0 and lines[0].strip() == "---":
        idx = 1
        fm_lines = []
        while idx < len(lines) and lines[idx].strip() != "---":
            fm_lines.append(lines[idx])
            idx += 1
        if idx < len(lines):
            idx += 1
            for fml in fm_lines:
                if ":" in fml:
                    k, v = fml.split(":", 1)
                    frontmatter[k.strip().lower()] = v.strip().strip('"').strip("'")

    body_lines = lines[idx:]

    smart_title, title_src, title_line_idx = detect_smart_title(
        lines=body_lines,
        custom_title=custom_title,
        input_file_path=input_file_path,
        frontmatter=frontmatter,
    )

    html_blocks: List[str] = []
    toc_items: List[Tuple[int, str, str]] = []
    used_slugs: Dict[str, int] = {}
    body_h1_count = 0
    title_line_consumed = False
    mermaid_count = 0
    has_mermaid = False
    code_count = 0
    has_code = False
    table_count = 0
    has_table = False

    def _next_unique_slug(text: str) -> str:
        base = slugify(text)
        count = used_slugs.get(base, 0) + 1
        used_slugs[base] = count
        return base if count == 1 else f"{base}-{count}"

    def render_code_block_helper(code_raw: str, lang: str) -> str:
        nonlocal mermaid_count, has_mermaid, code_count, has_code
        lang_lower = (lang or "").lower().strip()

        if lang_lower == "mermaid":
            mermaid_count += 1
            has_mermaid = True
            diag_id = f"mermaid-{mermaid_count}"
            sanitized = sanitize_mermaid_code(code_raw)
            return _build_mermaid_card_html(diag_id, escape(sanitized))

        if lang_lower in ("math", "equation"):
            math_block_id = len(math_ctx.block_items) + 1
            math_ctx.has_math = True
            return build_math_block_html(code_raw, math_block_id)

        code_count += 1
        has_code = True
        code_html = highlight_code_block(code_raw, lang)
        if not read_code_aloud:
            code_html = silence_highlighted_code(code_html)
            pre_attr = ' aria-hidden="true"'
        else:
            pre_attr = ""
        lang_label = escape_attr(lang.upper() if lang else "CODE")
        return (
            f'<div class="code-block">\n'
            f'  <div class="code-header" aria-hidden="true">\n'
            f'    <span class="ui-text" data-ui-text="{lang_label}"></span>\n'
            f'    <div class="code-actions">\n'
            f'      <button type="button" class="copy-btn sync-btn active" onclick="toggleCodeSync(this)" aria-pressed="true" title="Sincronizado con el documento (clic para independizar)">\n'
            f"        {ICON_SYNC}\n"
            f'        <span class="ui-text" data-ui-text="Sync"></span>\n'
            f"      </button>\n"
            f'      <button class="copy-btn wrap-btn active" onclick="toggleCodeWrap(this)" title="Desactivar ajuste de línea">\n'
            f"        {ICON_WRAP}\n"
            f'        <span class="ui-text" data-ui-text="Ajuste"></span>\n'
            f"      </button>\n"
            f'      <button class="copy-btn" onclick="copyCode(this)" title="Copiar código">{ICON_COPY}<span class="ui-text" data-ui-text="Copiar"></span></button>\n'
            f"    </div>\n"
            f"  </div>\n"
            f"  <pre{pre_attr}><code>{code_html}</code></pre>\n"
            f"</div>"
        )

    i = 0
    n = len(body_lines)
    while i < n:
        loop_start_i = i
        line = body_lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        if not title_line_consumed and i == title_line_idx and title_src in ("h1", "setext_h1"):
            title_line_consumed = True
            i += 2 if title_src == "setext_h1" else 1
            continue

        if stripped.startswith(_TOKEN_BLOCK_PREFIX) and stripped.endswith("\x00"):
            html_blocks.append(stripped)
            i += 1
            continue

        # Setext headings not consumed as document title
        if i + 1 < n and stripped and not stripped.startswith(("#", "```", "~~~", ">", "|", "- ", "* ", "+ ", "---", "===")):
            next_line = body_lines[i + 1].strip()
            if re.match(r"^[=]{3,}\s*$", next_line):
                clean_heading = clean_markdown_inline(stripped) or stripped
                slug = _next_unique_slug(clean_heading)
                body_h1_count += 1
                if 1 <= max_toc_level:
                    toc_items.append((1, clean_heading, slug))
                heading_content = inline_formatting(stripped)
                html_blocks.append(f'<h1 id="{slug}">{heading_content}</h1>')
                i += 2
                continue
            elif re.match(r"^[-]{3,}\s*$", next_line) and not stripped.startswith("-"):
                clean_heading = clean_markdown_inline(stripped) or stripped
                slug = _next_unique_slug(clean_heading)
                if 2 <= max_toc_level:
                    toc_items.append((2, clean_heading, slug))
                heading_content = inline_formatting(stripped)
                html_blocks.append(f'<h2 id="{slug}">{heading_content}</h2>')
                i += 2
                continue

        # Fenced code blocks (standard, Mermaid, and LaTeX math: ``` or ~~~)
        m_fence = re.match(r"^(\s*)(`{3,}|~{3,})(.*)$", line.expandtabs(4))
        if m_fence:
            fence_indent = len(m_fence.group(1))
            fence_chars = m_fence.group(2)
            fence_char = fence_chars[0]
            fence_len = len(fence_chars)
            lang = m_fence.group(3).strip()
            code_lines = []
            i += 1
            while i < n:
                line_clean = body_lines[i].expandtabs(4)
                line_stripped = line_clean.strip()
                m_close = re.match(r"^(`{3,}|~{3,})\s*$", line_stripped)
                if (
                    m_close
                    and m_close.group(1)[0] == fence_char
                    and len(m_close.group(1)) >= fence_len
                ):
                    i += 1
                    break
                code_lines.append(strip_fence_indent(body_lines[i], fence_indent))
                i += 1
            code_raw = "\n".join(code_lines)
            html_blocks.append(render_code_block_helper(code_raw, lang))
            continue

        # ATX Headings (# to ######)
        heading_match = re.match(r"^[ ]{0,3}(#{1,6})\s+(.*)$", line)
        if heading_match:
            level = len(heading_match.group(1))
            heading_raw = heading_match.group(2).strip()
            clean_heading = clean_markdown_inline(heading_raw) or heading_raw
            slug = _next_unique_slug(clean_heading)

            if level == 1:
                body_h1_count += 1
            if 1 <= level <= max_toc_level:
                toc_items.append((level, clean_heading, slug))

            heading_content = inline_formatting(heading_raw)
            html_blocks.append(f'<h{level} id="{slug}">{heading_content}</h{level}>')
            i += 1
            continue

        # Callout Alerts (> [!NOTE], > [!TIP], etc.)
        alert_match = re.match(
            r"^\s*>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$",
            line,
            re.IGNORECASE,
        )
        if alert_match:
            alert_type = alert_match.group(1).lower()
            alert_header_text = alert_match.group(2).strip() or alert_type.upper()
            alert_body_lines = []
            i += 1
            while i < n and (body_lines[i].strip().startswith(">") or not body_lines[i].strip()):
                if body_lines[i].strip().startswith(">"):
                    sub_line = re.sub(r"^\s*>\s?", "", body_lines[i])
                    alert_body_lines.append(sub_line)
                i += 1
            alert_icon = ALERT_ICONS.get(alert_type, ALERT_ICONS["note"])
            alert_body_html = "<br>".join([inline_formatting(l) for l in alert_body_lines if l.strip()])
            html_blocks.append(
                f'<div class="alert alert-{alert_type}">\n'
                f'  <div class="alert-header">{alert_icon} <span>{alert_header_text}</span></div>\n'
                f"  <div>{alert_body_html}</div>\n"
                f"</div>"
            )
            continue

        # Standard Blockquote
        if stripped.startswith(">"):
            bq_lines = []
            while i < n and (body_lines[i].strip().startswith(">") or not body_lines[i].strip()):
                if body_lines[i].strip().startswith(">"):
                    bq_lines.append(re.sub(r"^\s*>\s?", "", body_lines[i]))
                i += 1
            bq_content = "<br>".join([inline_formatting(l) for l in bq_lines if l.strip()])
            html_blocks.append(f"<blockquote><p>{bq_content}</p></blockquote>")
            continue

        # Tables (with alignment row or continuous pipe rows)
        has_table_syntax = (
            ("|" in stripped and i + 1 < n and re.match(r"^\s*\|?\s*:?---", body_lines[i + 1]))
            or (
                stripped.startswith("|")
                and stripped.endswith("|")
                and i + 1 < n
                and body_lines[i + 1].strip().startswith("|")
                and body_lines[i + 1].strip().endswith("|")
            )
        )
        if has_table_syntax:
            table_lines = [line]
            peek = i + 1
            has_separator = re.match(r"^\s*\|?\s*:?---", body_lines[peek]) is not None
            while peek < n:
                nxt_str = body_lines[peek].strip()
                if has_separator:
                    if "|" in nxt_str:
                        table_lines.append(body_lines[peek])
                        peek += 1
                    else:
                        break
                else:
                    if nxt_str.startswith("|") and nxt_str.endswith("|"):
                        table_lines.append(body_lines[peek])
                        peek += 1
                    else:
                        break

            if len(table_lines) >= 2:
                table_count += 1
                has_table = True
                html_blocks.append(
                    _render_table_block(
                        table_lines,
                        has_separator,
                        table_id=f"table-{table_count}",
                        math_ctx=math_ctx,
                    )
                )
                i = peek
                continue

        # Tab-delimited tables (e.g. copied from Excel, Sheets, or browser previews)
        if "\t" in line and i + 1 < n and "\t" in body_lines[i + 1]:
            tsv_lines = [line]
            peek = i + 1
            col_count = len(line.split("\t"))
            if col_count >= 2:
                while peek < n and "\t" in body_lines[peek]:
                    if abs(len(body_lines[peek].split("\t")) - col_count) <= 1:
                        tsv_lines.append(body_lines[peek])
                        peek += 1
                    else:
                        break
                if len(tsv_lines) >= 2:
                    table_count += 1
                    has_table = True
                    html_blocks.append(
                        _render_tsv_table_block(
                            tsv_lines,
                            table_id=f"table-{table_count}",
                            math_ctx=math_ctx,
                        )
                    )
                    i = peek
                    continue

        # Horizontal Rule
        if re.match(r"^(?:[-*_]\s*){3,}$", stripped):
            html_blocks.append("<hr>")
            i += 1
            continue

        # Lists
        if is_list_marker(line):
            raw_items, next_i = parse_list_items(
                body_lines, i, code_block_handler=render_code_block_helper
            )
            if next_i <= i:
                next_i = i + 1
            roots = build_tree(raw_items)
            for r in roots:
                html_blocks.append(render_list_node(r))
            i = next_i
            continue

        # Paragraphs
        para_lines = []
        while (
            i < n
            and body_lines[i].strip()
            and not re.match(r"^\s*#{1,6}\s+", body_lines[i])
            and not re.match(r"^\s*(`{3,}|~{3,})", body_lines[i])
            and not body_lines[i].strip().startswith(">")
            and not body_lines[i].strip().startswith(_TOKEN_BLOCK_PREFIX)
            and not (
                ("|" in body_lines[i] and i + 1 < n and re.match(r"^\s*\|?\s*:?---", body_lines[i + 1]))
                or (
                    body_lines[i].strip().startswith("|")
                    and body_lines[i].strip().endswith("|")
                    and i + 1 < n
                    and body_lines[i + 1].strip().startswith("|")
                    and body_lines[i + 1].strip().endswith("|")
                )
            )
            and not ("\t" in body_lines[i] and i + 1 < n and "\t" in body_lines[i + 1])
            and not re.match(r"^(?:[-*_]\s*){3,}$", body_lines[i].strip())
            and not is_list_marker(body_lines[i])
            and not (i + 1 < n and re.match(r"^[=\-]{3,}\s*$", body_lines[i + 1].strip()))
        ):
            para_lines.append(body_lines[i].strip())
            i += 1
        if para_lines:
            para_html = "<br>".join([inline_formatting(l) for l in para_lines])
            html_blocks.append(f"<p>{para_html}</p>")

        if i == loop_start_i:
            html_blocks.append(f"<p>{inline_formatting(stripped)}</p>")
            i += 1

    title_id = ""
    if title_src in ("h1", "setext_h1") and body_h1_count > 0 and 1 <= max_toc_level:
        title_id = _next_unique_slug(smart_title)
        toc_items.insert(0, (1, smart_title, title_id))

    toc_html = ""
    if len(toc_items) >= 3:
        min_level = min(lvl for lvl, _text, _slug in toc_items)
        toc_li = []
        for lvl, text, slug in toc_items:
            depth = max(0, min(5, lvl - min_level))
            if depth == 0:
                cls_attr = ""
            elif depth == 1:
                cls_attr = ' class="toc-sub"'
            else:
                cls_attr = f' class="toc-sub toc-sub-{depth}"'
            if _TOKEN_INLINE_PREFIX in text or _TOKEN_BLOCK_PREFIX in text:
                toc_li.append(f'<li{cls_attr}><a href="#{slug}">{escape(text)}</a></li>')
            else:
                toc_li.append(
                    f'<li{cls_attr}><a href="#{slug}" class="ui-text" data-ui-text="{escape_attr(text)}"></a></li>'
                )
        toc_html = (
            f'<aside class="toc-rail" id="toc-rail" aria-hidden="true">\n'
            f'  <details class="toc-box" open>\n'
            f'    <summary class="toc-header">\n'
            f'      <span class="toc-title ui-text" data-ui-text="En esta página"></span>\n'
            f'      <div class="toc-header-actions">\n'
            f'        <button type="button" class="toc-pin-btn" '
            f'onclick="toggleTocVisibility(true, event)" '
            f'title="Fijar índice lateral" '
            f'aria-label="Fijar índice lateral">{ICON_TOC_PIN}</button>\n'
            f'        <button type="button" class="toc-hide-btn" '
            f'onclick="toggleTocVisibility(false, event)" '
            f'title="Comprimir índice de contenido" '
            f'aria-label="Comprimir índice de contenido">{ICON_TOC_HIDE}</button>\n'
            f'      </div>\n'
            f'    </summary>\n'
            f'    <nav class="toc-nav"><ul>{"".join(toc_li)}</ul></nav>\n'
            f"  </details>\n"
            f"</aside>\n"
            f'<div class="toc-minimap" id="toc-minimap" aria-hidden="true" tabindex="0" '
            f'title="Índice de contenido (pasa el cursor para navegar)"></div>'
        )
        toc_html = math_ctx.restore_html(toc_html)
    else:
        title_id = ""

    raw_body = "\n".join(html_blocks)
    has_local_links = '<span class="local-link ' in raw_body
    final_body = math_ctx.restore_html(raw_body)
    final_title = smart_title or "Documento"

    return {
        "title": final_title,
        "title_id": title_id,
        "badge": "",
        "subtitle": "",
        "body": final_body,
        "toc": toc_html,
        "frontmatter": frontmatter,
        "has_mermaid": has_mermaid,
        "has_math": math_ctx.has_math,
        "has_code": has_code,
        "has_table": has_table,
        "has_local_links": has_local_links,
        "table_count": table_count,
        "code_count": code_count,
        "mermaid_count": mermaid_count,
    }


def compile_markdown_to_body(
    md_text: str,
    custom_title: Optional[str] = None,
    input_file_path: Optional[str] = None,
    read_code_aloud: bool = True,
    toc_max_level: int = DEFAULT_TOC_MAX_LEVEL,
) -> str:
    """Compiles Markdown text directly into an HTML body fragment."""
    return parse_markdown(
        md_text,
        custom_title=custom_title,
        input_file_path=input_file_path,
        read_code_aloud=read_code_aloud,
        toc_max_level=toc_max_level,
    )["body"]
