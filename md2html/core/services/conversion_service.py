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
from md2html.templates.icons import ICON_BOLT, ICON_CODE, ICON_FOLDER, ICON_TOC
from md2html.templates.loader import (
    get_common_styles,
    get_html_doc_template,
    get_mermaid_client_js,
    get_mermaid_runtime_code,
)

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

    toc_toggle = ""
    if parsed.get("toc"):
        toc_toggle = (
            f'<button type="button" class="theme-toggle-btn toc-toggle-btn active" id="toc-toggle-btn" '
            f'onclick="toggleTocVisibility()" '
            f'aria-pressed="true" '
            f'title="Ocultar índice de contenido">\n'
            f"          {ICON_TOC}\n"
            f'          <span class="ui-text" data-ui-text="Índice"></span>\n'
            f"        </button>"
        )

    header_title_id = (
        f' id="{escape_attr(parsed["title_id"])}"' if parsed.get("title_id") else ""
    )

    code_read_toggle = ""
    if parsed.get("has_code"):
        active_cls = " active" if read_code_aloud else ""
        code_read_label = "Código: Legible" if read_code_aloud else "Código: Omitido"
        code_read_toggle = (
            f'<button class="theme-toggle-btn code-read-btn{active_cls}" id="code-read-btn" '
            f'onclick="toggleCodeReadAloud()" '
            f'title="Alternar si el lector en voz alta lee o salta los bloques de código">\n'
            f"          {ICON_CODE}\n"
            f'          <span class="ui-text" data-ui-text="{code_read_label}"></span>\n'
            f"        </button>"
        )

    template = get_html_doc_template()
    html_out = template.format(
        title=escape(final_title),
        styles=get_common_styles(),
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
        toc_toggle=toc_toggle,
        code_read_toggle=code_read_toggle,
        mermaid_scripts=mermaid_injection,
        math_scripts=math_injection,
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
