#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Security and Defensive Architecture Tests (tests/test_security.py).
Tests directory traversal prevention, forbidden file deletion protection,
and XSS escaping in Markdown compilation and API endpoints.
"""

import sys
import unittest
import urllib.request
import urllib.error
import threading
from http.server import HTTPServer
from pathlib import Path

# Add app directory to sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import app
import md_engine
from tests.test_helpers import IsolatedEnvironmentTestCase


class TestSecurityDefenses(IsolatedEnvironmentTestCase):
    """Test security boundaries, traversal protections, and injection sanitization."""

    def setUp(self):
        super().setUp()
        self.server = HTTPServer(('127.0.0.1', 0), app.AppRequestHandler)
        self.port = self.server.server_port
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        super().tearDown()

    def test_asset_directory_traversal_blocked(self):
        """Prevent path traversal like /assets/../config.json from serving unauthorized files."""
        traversal_paths = [
            "/assets/../config.json",
            "/assets/../../app.py",
            "/assets/../../markdown_to_html_app.py",
            "/assets/..%2f..%2fconfig.json",
        ]
        for t_path in traversal_paths:
            url = f"{self.base_url}{t_path}"
            req = urllib.request.Request(url, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=3) as resp:
                    # If it somehow returns 200, ensure it did NOT return config content
                    body = resp.read().decode("utf-8", errors="ignore")
                    self.assertNotIn("root_dir", body)
            except urllib.error.HTTPError as e:
                # 404 is the expected defensive response
                self.assertEqual(e.code, 404)
                e.close()

    def test_delete_arbitrary_system_file_blocked(self):
        """Ensure delete-document cannot delete non-HTML or external sensitive files."""
        secret_file = self.temp_dir / "secret_keys.txt"
        secret_file.write_text("SUPER_SECRET_KEY=12345", encoding="utf-8")

        # Attempt to delete via file_path
        status, _, data = self._post_delete({
            "file_path": str(secret_file),
            "filename": "secret_keys.txt"
        })
        self.assertEqual(status, 400, "Non-html files must be rejected")
        self.assertTrue(secret_file.exists(), "Secret file must remain untouched")

    def test_delete_protected_index_and_latest_blocked(self):
        """Ensure index.html and latest.html are immune to deletion."""
        index_file = self.test_root / "index.html"
        index_file.write_text("<h1>Index</h1>", encoding="utf-8")

        status, _, _ = self._post_delete({"filename": "index.html"})
        self.assertEqual(status, 400)
        self.assertTrue(index_file.exists())

        status2, _, _ = self._post_delete({"filename": "latest.html"})
        self.assertEqual(status2, 400)

    def test_xss_script_tags_escaped_in_code_blocks(self):
        """Ensure script tags inside code blocks are HTML-escaped and non-executable."""
        import html as html_lib
        import re

        md = "```html\n<script>alert('xss');</script>\n```"
        compiled = md_engine.compile_markdown_to_body(md)
        self.assertNotIn("<script>", compiled)
        self.assertNotIn("</script>", compiled)
        self.assertIn("&lt;", compiled)
        self.assertIn("&gt;", compiled)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", compiled)
        self.assertIsNotNone(m)
        plain = html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
        self.assertEqual(plain, "<script>alert('xss');</script>")

    def test_xss_payloads_escaped_inside_highlighted_strings_and_comments(self):
        """Ensure HTML/XSS payloads inside highlighted strings or comments remain escaped."""
        md = (
            "```groovy\n"
            '// <script>alert(1)</script>\n'
            'def x = "<img src=x onerror=alert(2)>"\n'
            "```"
        )
        compiled = md_engine.compile_markdown_to_body(md)
        self.assertNotIn("<script>", compiled)
        self.assertNotIn("<img ", compiled)
        self.assertIn("&lt;script&gt;", compiled)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", compiled)

    def test_xss_script_tags_escaped_in_inline_code(self):
        """Ensure script tags in inline code are HTML-escaped."""
        md = "# Encabezado Principal\n\nEjemplo con `<script>alert(document.cookie);</script>` en el texto."
        compiled = md_engine.compile_markdown_to_body(md)
        self.assertNotIn("<script>", compiled)
        self.assertIn("&lt;script&gt;alert(document.cookie);&lt;/script&gt;", compiled)

    def test_xss_payloads_escaped_in_table_cells_and_raw_data_attribute(self):
        """Ensure XSS payloads in table inline code and data-raw-table stay safely escaped."""
        import html as html_lib
        import json
        import re

        md = (
            '| Col `<script>alert(1)</script>` | `"><img src=x onerror=alert(2)>` |\n'
            "| --- | --- |\n"
            '| `<script>alert(3)</script>` | a" onclick="alert(4) |\n'
        )
        compiled = md_engine.compile_markdown_to_body(md)
        self.assertNotIn("<script>", compiled)
        self.assertNotIn("<img ", compiled)
        self.assertIn("&lt;script&gt;alert(3)&lt;/script&gt;", compiled)
        self.assertIn("&lt;img src=x onerror=alert(2)&gt;", compiled)

        m = re.search(r'data-raw-table="([^"]+)"', compiled)
        self.assertIsNotNone(m)
        raw_attr = m.group(1)
        self.assertNotIn("<script>", raw_attr)
        self.assertNotIn("<img ", raw_attr)
        self.assertNotIn('"', raw_attr)
        self.assertNotIn('onclick="alert(4)"', raw_attr)
        parsed = json.loads(html_lib.unescape(raw_attr))
        self.assertEqual(parsed["rows"][0][0], "`<script>alert(3)</script>`")
        self.assertEqual(parsed["rows"][0][1], 'a" onclick="alert(4)')

    def test_no_powershell_encoded_bypass_or_wscript_in_production_code(self):
        """Ensure production .py/.bat files avoid powershell.exe, -EncodedCommand, -ExecutionPolicy, and wscript."""
        py_files = list(APP_DIR.glob("*.py")) + list((APP_DIR / "md2html").rglob("*.py"))
        bat_files = list(APP_DIR.glob("*.bat"))
        forbidden_tokens = ("powershell.exe", "-encodedcommand", "-executionpolicy", "wscript.shell")

        for f in py_files + bat_files:
            if f.name == "syntax_highlighter.py":
                continue
            text = f.read_text(encoding="utf-8", errors="ignore").lower()
            for token in forbidden_tokens:
                self.assertNotIn(
                    token,
                    text,
                    f"Token EDR-ruidoso '{token}' encontrado en archivo de producción: {f}",
                )
            if f.suffix == ".py":
                self.assertNotIn(
                    "launch.vbs",
                    text,
                    f"Referencia a launch.vbs encontrada en archivo Python: {f}",
                )

    def test_dangerous_and_unknown_uri_schemes_blocked(self):
        """Ensure javascript, vbscript, data, blob, and unknown schemes never render links or popovers."""
        payloads = [
            "[XSS](javascript:alert(1))",
            "[XSS](JaVaScRiPt:alert(1))",
            "[XSS](java\tscript:alert(1))",
            "[XSS](vbscript:msgbox(1))",
            "[XSS](data:text/html,<script>alert(1)</script>)",
            "[XSS](blob:https://evil.example/id)",
            "[XSS](ms-msdt:id)",
        ]
        for md in payloads:
            compiled = md_engine.inline_formatting(md)
            self.assertNotIn("<a ", compiled, f"Payload no bloqueado: {md}")
            self.assertNotIn("class=\"local-link", compiled, f"Payload generó local-link: {md}")
            self.assertNotIn("data-local-href", compiled, f"Payload generó data-local-href: {md}")
            self.assertEqual(compiled, "XSS", f"Payload debe degradarse a texto plano: {md}")

    def test_dangerous_image_schemes_blocked(self):
        """Ensure javascript/vbscript/data/blob schemes inside Markdown images never emit <img>."""
        for md in (
            "![Logo](javascript:alert(1))",
            "![Logo](vbscript:msgbox(1))",
            "![Logo](data:text/html,<script>alert(1)</script>)",
            "![Logo](blob:https://evil.example/img)",
        ):
            compiled = md_engine.inline_formatting(md)
            self.assertNotIn("<img", compiled, f"Imagen peligrosa no bloqueada: {md}")
            self.assertEqual(compiled, "Logo")

    def test_attribute_quotes_escaped_in_links_and_local_paths(self):
        """Ensure quotes inside href, local paths, and optional titles cannot break out of HTML attributes."""
        web_res = md_engine.inline_formatting('[x](https://example.com/a"onclick="alert(1))')
        self.assertIn("&quot;onclick=&quot;", web_res)
        self.assertNotIn('" onclick="', web_res)
        self.assertNotIn('onclick="alert(1)"', web_res)

        local_res = md_engine.inline_formatting('[x](file:///C:/a"onmouseover="alert(1))')
        self.assertIn('class="local-link local-link-file"', local_res)
        self.assertNotIn('onmouseover="alert(1)"', local_res)

        title_res = md_engine.inline_formatting(r'[x](C:\doc.pdf "Ver \"guía\"")')
        self.assertNotIn('"guía""', title_res)

    def _post_delete(self, payload: dict):
        import json
        url = f"{self.base_url}/api/delete-document"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return resp.status, dict(resp.headers), data
        except urllib.error.HTTPError as e:
            try:
                data = json.loads(e.read().decode("utf-8"))
                return e.code, dict(e.headers), data
            finally:
                e.close()


if __name__ == "__main__":
    unittest.main()
