#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Inline Markdown formatting, slug generation, status badges, and syntax highlighting.
"""

import html
import re
import unicodedata
from typing import List, Tuple
from urllib.parse import quote, unquote

from md2html.core.compiler.syntax_highlighter import highlight_code


def escape(text: str) -> str:
    """HTML-escapes text while preserving quotes unless needed."""
    return html.escape(text, quote=False)


def escape_attr(text: str) -> str:
    """HTML-escapes text for safe embedding inside double-quoted HTML attributes."""
    return html.escape(text, quote=True)


def _escape_code_attr(text: str) -> str:
    """Escapes code token text for double-quoted attributes while preserving tabs."""
    return html.escape(text, quote=True).replace("\t", "&#9;")


_HIGHLIGHT_SPAN_RE = re.compile(r'<span class="([^"]+)">([^<]*)</span>')


def _silence_code_line(line_html: str) -> str:
    """Converts a single line-safe highlighted HTML line into zero-text-node .ui-text spans."""
    if not line_html:
        return ""
    out: List[str] = []
    pos = 0
    for m in _HIGHLIGHT_SPAN_RE.finditer(line_html):
        if m.start() > pos:
            plain = html.unescape(line_html[pos : m.start()])
            if plain:
                out.append(
                    f'<span class="ui-text" data-ui-text="{_escape_code_attr(plain)}"></span>'
                )
        tok_cls = m.group(1)
        tok_text = html.unescape(m.group(2))
        if tok_text:
            out.append(
                f'<span class="{tok_cls} ui-text" data-ui-text="{_escape_code_attr(tok_text)}"></span>'
            )
        pos = m.end()
    if pos < len(line_html):
        plain = html.unescape(line_html[pos:])
        if plain:
            out.append(
                f'<span class="ui-text" data-ui-text="{_escape_code_attr(plain)}"></span>'
            )
    return "".join(out)


def silence_highlighted_code(code_html: str) -> str:
    """Converts line-safe highlighted code HTML into zero-text-node CSS-rendered spans."""
    if not code_html:
        return ""
    return "\n".join(_silence_code_line(line) for line in code_html.split("\n"))


def slugify(text: str) -> str:
    """Normalizes arbitrary text into a URL-safe and anchor-safe ASCII slug."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^\w\s-]", "", normalized).strip().lower()
    slug = re.sub(r"[-\s]+", "-", cleaned)
    return slug or "documento"


def format_status_badges(text: str) -> str:
    """Converts bracketed status tags ([PASS], [FAIL], [WARN], [INFO]) into styled HTML badges."""
    patterns = [
        (r"\[(PASS|PASSED|APROBADO|OK|EXITOSO)\]", r'<span class="badge badge-success">\1</span>'),
        (r"\[(FAIL|FAILED|FALLO|ERROR|REPROBADO)\]", r'<span class="badge badge-danger">\1</span>'),
        (r"\[(WARN|WARNING|ADVERTENCIA|PENDIENTE|PENDING)\]", r'<span class="badge badge-warning">\1</span>'),
        (r"\[(INFO|NOTA|RECOMENDADO|RECOMMENDED)\]", r'<span class="badge badge-info">\1</span>'),
    ]
    for pat, rep in patterns:
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return text


_BLOCKED_SCHEMES = ("javascript:", "vbscript:", "data:", "blob:")
_WEB_SCHEMES = ("https://", "http://", "mailto:")
_DIRECT_LOCAL_SCHEMES = ("tel:", "sms:")
_APP_DEEP_LINK_SCHEMES = (
    "vscode://",
    "vscode-insiders://",
    "cursor://",
    "obsidian://",
    "slack://",
    "msteams://",
    "ms-teams://",
    "notion://",
    "figma://",
    "zoommtg://",
    "ftp://",
    "sftp://",
    "conversation://",
)
_LOCAL_NAV_PREFIXES = ("#", "./index.html", "./latest.html", "index.html", "latest.html")
_LOCAL_NAV_EXACT_RE = re.compile(r"^(?:\./)?(?:index|latest)\.html(?:[#?].*)?$", re.IGNORECASE)
_LOCAL_FILE_EXTENSIONS = (
    r"\.(pdf|docx?|xlsx?|pptx?|md|txt|rtf|csv|tsv|zip|rar|7z|tar|gz|"
    r"exe|msi|bat|cmd|ps1|sh|py|java|cpp|c|h|cs|js|ts|json|xml|yaml|yml|"
    r"png|jpg|jpeg|gif|webp|svg|ico|html?|feature)(?:[#?].*)?$"
)


def _normalize_scheme_probe(raw: str) -> str:
    """Strips ASCII whitespace and control characters before checking URL schemes."""
    return re.sub(r"[\x00-\x20]+", "", raw).lower()


def _is_blocked_scheme(href: str) -> bool:
    """Returns True when href uses a dangerous or explicitly disallowed URI scheme."""
    return _normalize_scheme_probe(href).startswith(_BLOCKED_SCHEMES)


def _parse_link_target(raw_target: str) -> Tuple[str, str]:
    """Parses a Markdown link destination supporting CommonMark <...> and optional titles."""
    cleaned = raw_target.strip()
    if not cleaned:
        return "", ""

    angle_match = re.match(r'^<([^>\n]+)>(?:\s+["\'](.*?)["\'])?$', cleaned)
    if angle_match:
        return angle_match.group(1).strip(), angle_match.group(2) or ""

    title_match = re.match(r'^(\S+)(?:\s+["\'](.*?)["\'])?$', cleaned)
    if title_match:
        return title_match.group(1).strip(), title_match.group(2) or ""

    trailing_title_match = re.match(r'^(.*\S)\s+["\']([^"\']+)["\']$', cleaned)
    if trailing_title_match:
        return trailing_title_match.group(1).strip(), trailing_title_match.group(2)

    return cleaned, ""


def _split_fragment(target: str) -> Tuple[str, str]:
    """Splits a URL or path on its first '#' fragment marker."""
    if "#" in target:
        base, frag = target.split("#", 1)
        return base, f"#{frag}"
    return target, ""


def _quote_url_path(path: str, safe: str = "/:@") -> str:
    """Percent-encodes a path without double-encoding existing escape sequences."""
    return quote(unquote(path), safe=safe)


def _normalize_local_file_target(href: str) -> Tuple[str, str, str, str]:
    """
    Normalizes a local file URI, Windows/UNC path, or relative path into:
    (kind, actionable_href, display_path, copy_path).
    """
    raw = href.strip()
    raw_lower = raw.lower()

    if raw_lower.startswith(("file://", "file:/")):
        base, frag = _split_fragment(raw)
        win_match = re.match(r"^file:/{1,3}([a-zA-Z]:[\\/].*)$", base, re.IGNORECASE)
        if win_match:
            posix_path = win_match.group(1).replace("\\", "/")
            actionable_href = "file:///" + _quote_url_path(posix_path, safe="/:") + frag
            os_path = unquote(posix_path).replace("/", "\\")
            return "file", actionable_href, os_path + frag, os_path

        unc_match = re.match(r"^file://([^/]+/.*)$", base, re.IGNORECASE)
        if unc_match:
            unc_rest = unc_match.group(1).replace("\\", "/")
            actionable_href = "file://" + _quote_url_path(unc_rest, safe="/:") + frag
            os_path = "\\\\" + unquote(unc_rest).replace("/", "\\")
            return "file", actionable_href, os_path + frag, os_path

        rest = re.sub(r"^file:/{1,3}", "", base, flags=re.IGNORECASE).replace("\\", "/").lstrip("/")
        actionable_href = "file:///" + _quote_url_path(rest, safe="/:") + frag
        os_path = "/" + unquote(rest)
        return "file", actionable_href, os_path + frag, os_path

    if re.match(r"^[a-zA-Z]:[\\/]", raw):
        base, frag = _split_fragment(raw)
        posix = base.replace("\\", "/")
        actionable_href = "file:///" + _quote_url_path(posix, safe="/:") + frag
        os_path = base.replace("/", "\\")
        return "file", actionable_href, os_path + frag, os_path

    if re.match(r"^\\\\[^\\]", raw):
        base, frag = _split_fragment(raw)
        unc_posix = base.lstrip("\\").replace("\\", "/")
        actionable_href = "file://" + _quote_url_path(unc_posix, safe="/:") + frag
        os_path = "\\\\" + base.lstrip("\\").replace("/", "\\")
        return "file", actionable_href, os_path + frag, os_path

    base, frag = _split_fragment(raw)
    rel_posix = base.replace("\\", "/")
    actionable_href = _quote_url_path(rel_posix, safe="/:@!$&'()*+,;=-._~") + frag
    display_path = raw
    copy_path = re.sub(r"#L\d+(?:-L?\d+)?$", "", raw, flags=re.IGNORECASE)
    return "relative", actionable_href, display_path, copy_path


def _build_local_link_open_tag(
    kind: str,
    actionable_href: str,
    display_path: str,
    copy_path: str,
    link_title: str = "",
) -> str:
    """Builds the highlighted .local-link opening tag carrying popover metadata."""
    extra_title = f' data-local-title="{escape_attr(link_title)}"' if link_title else ""
    return (
        f'<span class="local-link local-link-{kind}" tabindex="0" role="button" aria-haspopup="dialog" '
        f'data-local-kind="{escape_attr(kind)}" '
        f'data-local-href="{escape_attr(actionable_href)}" '
        f'data-local-path="{escape_attr(display_path)}" '
        f'data-local-copy="{escape_attr(copy_path)}"{extra_title}>'
    )


def _is_local_file_target(href: str) -> bool:
    """Detects whether a URL or path points to a local file or local filesystem path."""
    h = href.strip().lower()
    if h.startswith(("file://", "file:/")):
        return True
    if re.match(r"^[a-zA-Z]:[\\/]", h) or h.startswith(("\\\\", "//")):
        return True
    if re.search(_LOCAL_FILE_EXTENSIONS, h, re.IGNORECASE):
        return True
    return False


_LINK_TARGET_RE = r"((?:\([^()\n]*\)|[^()\n])+)"


def _split_markdown_link_tags(raw_target: str) -> Tuple[str, str]:
    r"""
    Resolves opening and closing HTML tags for a Markdown link target:
    - Internet URLs (http, https, mailto, www.): active link with target="_blank" and rel="noopener noreferrer".
    - Direct communication schemes (tel, sms): active link without target="_blank".
    - Anchors and catalog navigation (#, ./index.html, ./latest.html): active local link.
    - Blocked/unrecognized dangerous schemes (javascript, vbscript, data, blob, unknown): deactivated.
    - Local files, relative paths, sibling .html, and app deep links: highlighted .local-link span for hover popover.
    """
    href, link_title = _parse_link_target(raw_target)
    if not href or _is_blocked_scheme(href):
        return "", ""

    title_attr = f' title="{escape_attr(link_title)}"' if link_title else ""
    href_lower = href.lower()

    # Case 1: Internet URLs (web protocols)
    if any(href_lower.startswith(scheme) for scheme in _WEB_SCHEMES):
        esc_href = escape_attr(href)
        return f'<a href="{esc_href}"{title_attr} target="_blank" rel="noopener noreferrer">', "</a>"

    # Case 1b: Direct communication schemes (tel:, sms:)
    if any(href_lower.startswith(scheme) for scheme in _DIRECT_LOCAL_SCHEMES):
        esc_href = escape_attr(href)
        return f'<a href="{esc_href}"{title_attr}>', "</a>"

    # Case 2: Internal anchor within document
    if href.startswith("#"):
        slug_href = "#" + slugify(href[1:])
        return f'<a href="{escape_attr(slug_href)}"{title_attr}>', "</a>"

    # Case 3: Local catalog navigation (index.html, latest.html)
    if _LOCAL_NAV_EXACT_RE.match(href_lower):
        esc_href = escape_attr(href)
        return f'<a href="{esc_href}"{title_attr}>', "</a>"

    # Case 4: Web domain without protocol (e.g. www.example.com)
    if href_lower.startswith("www."):
        esc_href = escape_attr("https://" + href)
        return f'<a href="{esc_href}"{title_attr} target="_blank" rel="noopener noreferrer">', "</a>"

    # Case 5: Approved desktop/app deep links
    if any(href_lower.startswith(scheme) for scheme in _APP_DEEP_LINK_SCHEMES):
        return _build_local_link_open_tag("app", href, href, href, link_title), "</span>"

    # Case 6: Absolute local file links (file://, Windows drive, UNC)
    if (
        href_lower.startswith(("file://", "file:/"))
        or re.match(r"^[a-zA-Z]:[\\/]", href)
        or re.match(r"^\\\\[^\\]", href)
    ):
        kind, actionable_href, display_path, copy_path = _normalize_local_file_target(href)
        return (
            _build_local_link_open_tag(kind, actionable_href, display_path, copy_path, link_title),
            "</span>",
        )

    # Case 7: Block unrecognized URI schemes unless clearly a relative filename with line suffix
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", href):
        is_rel_file_with_line = bool(
            re.match(r"^[^:\s]+\.[a-zA-Z0-9]{1,10}:(?:L?\d+(?:-L?\d+)?)(?::\d+)?$", href)
        )
        if not is_rel_file_with_line:
            return "", ""

    # Case 8: Relative local file, folder, or sibling .html
    kind, actionable_href, display_path, copy_path = _normalize_local_file_target(href)
    return (
        _build_local_link_open_tag(kind, actionable_href, display_path, copy_path, link_title),
        "</span>",
    )


def _format_markdown_link(link_text: str, raw_target: str) -> str:
    r"""
    Formats a Markdown link according to destination:
    - Internet URLs (http, https, mailto): active link with target="_blank" and rel="noopener noreferrer".
    - Direct schemes (tel, sms), anchors, and catalog navigation: active link.
    - Local files, relative paths, and app deep links: highlighted .local-link span for hover popover.
    - Blocked or unrecognized URI schemes: safe plain text.
    """
    open_tag, close_tag = _split_markdown_link_tags(raw_target)
    if not open_tag:
        return link_text
    return f"{open_tag}{link_text}{close_tag}"


def _extract_code_span_content(ticks: str, content: str) -> str:
    """Normalizes multi-backtick inline code content per CommonMark spacing rules."""
    if len(ticks) > 1 and len(content) >= 2 and content.startswith(" ") and content.endswith(" ") and content.strip():
        return content[1:-1]
    return content


def inline_formatting(text: str) -> str:
    """
    Processes inline Markdown syntax (inline code, images, links, bold, italic,
    strikethrough, keyboard shortcuts, and status badges).
    """
    code_tokens: List[str] = []
    tag_tokens: List[str] = []

    def stash_tag(tag_html: str) -> str:
        tag_tokens.append(tag_html)
        return f"\x00INLINETAG{len(tag_tokens) - 1}\x00"

    def code_repl(m: re.Match) -> str:
        content = _extract_code_span_content(m.group(1), m.group(2))
        code_tokens.append(f"<code>{escape(content)}</code>")
        return f"\x00INLINECODE{len(code_tokens) - 1}\x00"

    text = re.sub(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", code_repl, text)

    def img_repl(m: re.Match) -> str:
        alt_raw = m.group(1)
        src, _img_title = _parse_link_target(m.group(2))
        if not src or _is_blocked_scheme(src):
            return escape(alt_raw)
        if re.match(r"^[a-zA-Z]:[\\/]", src) or re.match(r"^\\\\[^\\]", src):
            _, src, _, _ = _normalize_local_file_target(src)
        alt_esc = escape_attr(alt_raw)
        src_esc = escape_attr(src)
        return stash_tag(
            f'<img src="{src_esc}" alt="{alt_esc}" '
            'style="max-width: 100%; border-radius: 12px; margin: 0.6rem 0; box-shadow: var(--shadow-sm);">'
        )

    text = re.sub(rf"!\[([^\]]*)\]\({_LINK_TARGET_RE}\)", img_repl, text)

    def autolink_repl(m: re.Match) -> str:
        url = m.group(1).strip()
        esc_url = escape_attr(url)
        return stash_tag(f'<a href="{esc_url}" target="_blank" rel="noopener noreferrer">{escape(url)}</a>')

    text = re.sub(r"<(https?://[^>\s]+)>", autolink_repl, text)
    text = re.sub(r"<(mailto:[^>\s]+)>", autolink_repl, text)

    def file_autolink_repl(m: re.Match) -> str:
        url = m.group(1).strip()
        open_tag, close_tag = _split_markdown_link_tags(url)
        if not open_tag:
            return escape(url)
        return stash_tag(f"{open_tag}{escape(url)}{close_tag}")

    text = re.sub(r"<(file://[^>\s]+)>", file_autolink_repl, text, flags=re.IGNORECASE)

    def email_autolink_repl(m: re.Match) -> str:
        email = m.group(1).strip()
        esc_email = escape_attr(email)
        return stash_tag(f'<a href="mailto:{esc_email}" target="_blank" rel="noopener noreferrer">{escape(email)}</a>')

    text = re.sub(r"<([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)>", email_autolink_repl, text)

    def kbd_repl(m: re.Match) -> str:
        return stash_tag(f"<kbd>{escape(m.group(1))}</kbd>")

    text = re.sub(r"\[\[kbd:([^\]]+)\]\]", kbd_repl, text)

    def link_repl(m: re.Match) -> str:
        link_text = m.group(1)
        raw_target = m.group(2)
        open_tag, close_tag = _split_markdown_link_tags(raw_target)
        if not open_tag:
            return link_text
        return f"{stash_tag(open_tag)}{link_text}{stash_tag(close_tag)}"

    text = re.sub(rf"\[([^\]]+)\]\({_LINK_TARGET_RE}\)", link_repl, text)
    text = re.sub(r"(?<!\\)\\\|", "|", text)
    text = re.sub(r"\*\*\*(?!\s)(.+?)(?<!\s)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(?!\s)(.+?)(?<!\s)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(
        r"(?<!\\)(?<!\w)__(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)__(?!\w)",
        r"<strong>\1</strong>",
        text,
    )
    text = re.sub(r"(?<!\*)\*(?!\*)(?!\s)(.+?)(?<!\s)(?<!\*)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(
        r"(?<!\\)(?<!\w)_(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)_(?!\w)",
        r"<em>\1</em>",
        text,
    )
    text = re.sub(r"~~(.*?)~~", r"<del>\1</del>", text)
    text = format_status_badges(text)

    for i, tok in enumerate(tag_tokens):
        text = text.replace(f"\x00INLINETAG{i}\x00", tok)
    for i, tok in enumerate(code_tokens):
        text = text.replace(f"\x00INLINECODE{i}\x00", tok)
    return text


def highlight_code_block(code_raw: str, lang: str) -> str:
    """Applies zero-bloatware lexical syntax highlighting to fenced code blocks."""
    return highlight_code(code_raw, lang)


def clean_markdown_inline(text: str) -> str:
    """Strips inline Markdown formatting and tags to extract a clean plain-text title."""
    if not text:
        return ""
    code_tokens: List[str] = []

    def _stash_code(m: re.Match) -> str:
        code_tokens.append(_extract_code_span_content(m.group(1), m.group(2)))
        return f"\x00CLEANCODE{len(code_tokens) - 1}\x00"

    text = re.sub(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", _stash_code, text)
    text = re.sub(r"<(https?://[^>]+)>", r"\1", text)
    text = re.sub(r"<(mailto:[^>]+)>", r"\1", text)
    text = re.sub(r"<(file://[^>]+)>", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"</?[a-zA-Z][^>]*>", "", text)
    text = re.sub(rf"!\[([^\]]*)\]\({_LINK_TARGET_RE}\)", r"\1", text)
    text = re.sub(rf"\[([^\]]+)\]\({_LINK_TARGET_RE}\)", r"\1", text)
    text = re.sub(r"\[\[kbd:([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"(?<!\\)\\\|", "|", text)
    text = re.sub(r"\*\*\*(?!\s)(.+?)(?<!\s)\*\*\*", r"\1", text)
    text = re.sub(r"\*\*(?!\s)(.+?)(?<!\s)\*\*", r"\1", text)
    text = re.sub(
        r"(?<!\\)(?<!\w)__(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)__(?!\w)",
        r"\1",
        text,
    )
    text = re.sub(r"(?<!\*)\*(?!\*)(?!\s)(.+?)(?<!\s)(?<!\*)\*(?!\*)", r"\1", text)
    text = re.sub(
        r"(?<!\\)(?<!\w)_(?!_)(?!\s)(.+?)(?<!\s)(?<!\\)(?<!_)_(?!\w)",
        r"\1",
        text,
    )
    text = re.sub(r"~~(.*?)~~", r"\1", text)
    text = re.sub(
        r"\[(PASS|PASSED|APROBADO|OK|EXITOSO|FAIL|FAILED|FALLO|ERROR|REPROBADO|"
        r"WARN|WARNING|ADVERTENCIA|PENDIENTE|PENDING|INFO|NOTA|RECOMENDADO)\]",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^[#\s\-*:]+", "", text)
    for i, tok in enumerate(code_tokens):
        text = text.replace(f"\x00CLEANCODE{i}\x00", tok)
    return text.strip()
