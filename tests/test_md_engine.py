#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit and Integration tests for Markdown Compilation Engine (md_engine.py).
Tests all lexical parsing, AST compilation, alerts, tables, lists, smart titles,
and catalog generation.
"""

import os
import re
import sys
import time
import shutil
import tempfile
import unittest
from pathlib import Path

# Add app directory to sys.path
APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import md_engine
from tests.test_helpers import IsolatedEnvironmentTestCase, safe_temp_dir


class TestSlugify(unittest.TestCase):
    """Test slugify function for generating URL-safe and anchor-safe identifiers."""

    def test_basic_slugs(self):
        self.assertEqual(md_engine.slugify("Mi Primer Documento"), "mi-primer-documento")
        self.assertEqual(md_engine.slugify("Hello World 123"), "hello-world-123")

    def test_accents_and_diacritics(self):
        self.assertEqual(
            md_engine.slugify("Árboles, Niños, Canción y Pingüinos"),
            "arboles-ninos-cancion-y-pinguinos"
        )

    def test_punctuation_and_special_symbols(self):
        self.assertEqual(
            md_engine.slugify("Reporte 2026: ¿Éxito o Fallo? (100% / $0)"),
            "reporte-2026-exito-o-fallo-100-0"
        )

    def test_consecutive_spaces_and_hyphens(self):
        self.assertEqual(md_engine.slugify("Test   ---   Document"), "test-document")

    def test_fallback_on_empty_or_symbols(self):
        self.assertEqual(md_engine.slugify(""), "documento")
        self.assertEqual(md_engine.slugify("!@#$%^&*()"), "documento")


class TestCleanMarkdownInline(unittest.TestCase):
    """Test cleaning inline markdown elements to extract plain text titles."""

    def test_strips_html_tags(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("<span class='badge'>Beta</span> Sistema"),
            "Beta Sistema"
        )

    def test_strips_inline_code(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("Función `run_test()` en Python"),
            "Función run_test() en Python"
        )

    def test_strips_links_and_images(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("Ver [Documentación](https://example.com) aquí"),
            "Ver Documentación aquí"
        )
        self.assertEqual(
            md_engine.clean_markdown_inline("![Icono](icon.png) Título Principal"),
            "Icono Título Principal"
        )

    def test_strips_bold_italic_strikethrough(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("**Negrita** y *cursiva* y ~~tachado~~"),
            "Negrita y cursiva y tachado"
        )

    def test_strips_status_badges(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("[PASS] Módulo de Autenticación"),
            "Módulo de Autenticación"
        )
        self.assertEqual(
            md_engine.clean_markdown_inline("Pruebas Unitarias [FAIL]"),
            "Pruebas Unitarias"
        )

    def test_strips_leading_markdown_prefixes(self):
        self.assertEqual(md_engine.clean_markdown_inline("### --- Título"), "Título")
        self.assertEqual(md_engine.clean_markdown_inline("- * Elemento"), "Elemento")

    def test_preserves_intraword_underscores_and_tags_inside_inline_code(self):
        self.assertEqual(
            md_engine.clean_markdown_inline("Auditoría de scenario_34.md y log_01.txt"),
            "Auditoría de scenario_34.md y log_01.txt",
        )
        self.assertEqual(
            md_engine.clean_markdown_inline("Paso 3: Abrir formulario ([L512](file:///C:/repo/Coaching.feature#L512))"),
            "Paso 3: Abrir formulario (L512)",
        )
        self.assertEqual(
            md_engine.clean_markdown_inline("Componente `<app-coaching-observation-form>`"),
            "Componente <app-coaching-observation-form>",
        )


class TestSmartTitleDetection(unittest.TestCase):
    """Test heuristic and hierarchical title detection."""

    def test_initial_link_is_preserved_in_body_when_no_h1(self):
        text = "[lista de candidatos de la CAMe/SEDEMA](https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/)"
        parsed = md_engine.parse_markdown(text)
        self.assertEqual(parsed["title"], "lista de candidatos de la CAMe/SEDEMA")
        self.assertIn('<a href="https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/"', parsed["body"])

    def test_initial_bullet_list_of_links_preserved_in_body(self):
        text = "- [lista de candidatos de la CAMe/SEDEMA](https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/)\n- [otro link](https://ejemplo.com)"
        parsed = md_engine.parse_markdown(text)
        self.assertIn('<a href="https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/"', parsed["body"])
        self.assertIn('<a href="https://ejemplo.com"', parsed["body"])
    """Test heuristic and hierarchical title detection."""

    def test_custom_title_highest_priority(self):
        lines = ["# Título en H1", "Contenido"]
        title, src, idx = md_engine.detect_smart_title(lines, custom_title="Título Personalizado")
        self.assertEqual(title, "Título Personalizado")
        self.assertEqual(src, "custom")

    def test_frontmatter_priority(self):
        lines = ["# Título en H1"]
        fm = {"title": "Título desde YAML"}
        title, src, _ = md_engine.detect_smart_title(lines, frontmatter=fm)
        self.assertEqual(title, "Título desde YAML")
        self.assertEqual(src, "frontmatter")

    def test_explicit_h1_detection(self):
        lines = ["", "# Arquitectura del Sistema", "Introducción al proyecto"]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Arquitectura del Sistema")
        self.assertEqual(src, "h1")
        self.assertEqual(idx, 1)

    def test_setext_h1_detection(self):
        lines = ["Título Setext Nivel 1", "=====================", "Párrafo siguiente"]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Título Setext Nivel 1")
        self.assertEqual(src, "setext_h1")
        self.assertEqual(idx, 0)

    def test_h2_when_no_h1(self):
        lines = ["## Subtítulo Relevante", "Contenido del módulo"]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Subtítulo Relevante")
        self.assertEqual(src, "h2")

    def test_setext_h2_when_no_h1(self):
        lines = ["Subtítulo Setext Nivel 2", "------------------------", "Cuerpo"]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Subtítulo Setext Nivel 2")
        self.assertEqual(src, "setext_h2")

    def test_h3_when_no_h1_or_h2(self):
        lines = ["### Subsección Específica", "Detalle técnico"]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Subsección Específica")
        self.assertEqual(src, "h3")

    def test_file_stem_when_no_headers(self):
        lines = ["Párrafo inicial sin ningún encabezado ni formato."]
        title, src, _ = md_engine.detect_smart_title(lines, input_file_path="C:/docs/reporte_mensual_qa.md")
        self.assertEqual(title, "Reporte Mensual Qa")
        self.assertEqual(src, "file_stem")

    def test_bold_line_detection(self):
        lines = ["**Resumen Ejecutivo de Auditoría**", "Texto descriptivo..."]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Resumen Ejecutivo de Auditoría")
        self.assertEqual(src, "bold_line")

    def test_first_line_detection(self):
        lines = ["Documento sin encabezados ni formato explicito pero con texto largo."]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertIn("Documento sin encabezados", title)
        self.assertEqual(src, "first_line")

    def test_fallback_when_empty(self):
        lines = ["", "   "]
        title, src, _ = md_engine.detect_smart_title(lines)
        self.assertTrue(title.startswith("Documento Markdown"))
        self.assertEqual(src, "fallback")
    def test_code_block_comments_do_not_steal_h1_title(self):
        lines = [
            "Intro text",
            "```python",
            "# Fake H1 Title Comment",
            "def foo():",
            "    pass",
            "```",
            "### Real Title H3",
        ]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Real Title H3")
        self.assertEqual(src, "h3")
        self.assertEqual(idx, 6)

    def test_user_case_cucumber_optional_group(self):
        text = """Analyzed map_feature_steps.py:L40-100
Analyzed map_feature_steps.py:L100-140

**Sí, funciona al 100% y es totalmente estándar y nativo tanto en Katalon como en Cucumber y en el mapeador.**

Aquí te explico los detalles técnicos de por qué funciona:

---

### 1. ¿Qué significa `(s)` en Cucumber Expressions?

Katalon Studio utiliza internamente **Cucumber-JVM**.

```python
elif c == "(":
    # Grupo opcional de Cucumber: (texto)
    inner = expr[i + 1 : j]
```
"""
        parsed = md_engine.parse_markdown(text)
        self.assertEqual(parsed["title"], "1. ¿Qué significa (s) en Cucumber Expressions?")
        lines = text.splitlines()
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "1. ¿Qué significa (s) en Cucumber Expressions?")
        self.assertEqual(src, "h3")
        self.assertEqual(idx, 9)

    def test_no_headings_with_code_block_falls_back_to_first_line(self):
        lines = [
            "Analyzed map_feature_steps.py:L40-100",
            "Analyzed map_feature_steps.py:L100-140",
            "```python",
            "# Comment inside code",
            "print('hello')",
            "```",
        ]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertIn("Analyzed", title)
        self.assertEqual(src, "first_line")
        self.assertEqual(idx, 0)

    def test_headings_h4_to_h6_detected_when_no_higher_headings(self):
        lines_h4 = ["#### Configuración Avanzada de Red", "Detalles..."]
        title, src, idx = md_engine.detect_smart_title(lines_h4)
        self.assertEqual(title, "Configuración Avanzada de Red")
        self.assertEqual(src, "h4")

        lines_h5 = ["##### Parámetro Específico", "Detalles..."]
        title, src, idx = md_engine.detect_smart_title(lines_h5)
        self.assertEqual(title, "Parámetro Específico")
        self.assertEqual(src, "h5")

        lines_h6 = ["###### Detalle Mínimo", "Detalles..."]
        title, src, idx = md_engine.detect_smart_title(lines_h6)
        self.assertEqual(title, "Detalle Mínimo")
        self.assertEqual(src, "h6")

    def test_nested_fences_and_tildes_handled_defensively(self):
        lines = [
            "````markdown",
            "```python",
            "# Python comment in markdown sample",
            "```",
            "````",
            "~~~bash",
            "# Bash comment in tilde block",
            "~~~",
            "## Título Legítimo Después de Bloques",
        ]
        title, src, idx = md_engine.detect_smart_title(lines)
        self.assertEqual(title, "Título Legítimo Después de Bloques")
        self.assertEqual(src, "h2")
        self.assertEqual(idx, 8)



class TestStatusBadges(unittest.TestCase):
    """Test inline status badge rendering with Apple HIG styling."""

    def test_success_badges(self):
        for tag in ["[PASS]", "[PASSED]", "[OK]", "[APROBADO]", "[EXITOSO]"]:
            rendered = md_engine.format_status_badges(f"Estado: {tag}")
            self.assertIn('badge-success', rendered)

    def test_danger_badges(self):
        for tag in ["[FAIL]", "[FAILED]", "[ERROR]", "[FALLO]", "[REPROBADO]"]:
            rendered = md_engine.format_status_badges(f"Estado: {tag}")
            self.assertIn('badge-danger', rendered)

    def test_warning_badges(self):
        for tag in ["[WARN]", "[WARNING]", "[ADVERTENCIA]", "[PENDIENTE]"]:
            rendered = md_engine.format_status_badges(f"Estado: {tag}")
            self.assertIn('badge-warning', rendered)

    def test_info_badges(self):
        for tag in ["[INFO]", "[NOTA]", "[RECOMENDADO]"]:
            rendered = md_engine.format_status_badges(f"Estado: {tag}")
            self.assertIn('badge-info', rendered)


class TestInlineFormatting(unittest.TestCase):
    """Test inline Markdown transformations."""

    def test_inline_code_preserves_special_characters(self):
        text = "Ejecutar `def test_func(x < 5 & y > 2):` en consola"
        res = md_engine.inline_formatting(text)
        self.assertIn("<code>def test_func(x &lt; 5 &amp; y &gt; 2):</code>", res)

    def test_bold_and_italics(self):
        text = "Texto con **negrita**, __negrita2__, *cursiva* y _cursiva2_"
        res = md_engine.inline_formatting(text)
        self.assertIn("<strong>negrita</strong>", res)
        self.assertIn("<strong>negrita2</strong>", res)
        self.assertIn("<em>cursiva</em>", res)
        self.assertIn("<em>cursiva2</em>", res)

    def test_strikethrough(self):
        text = "Texto con ~~tachado~~"
        res = md_engine.inline_formatting(text)
        self.assertIn("<del>tachado</del>", res)

    def test_external_links_have_secure_attributes(self):
        text = "Visita [Google](https://www.google.com)"
        res = md_engine.inline_formatting(text)
        self.assertIn('href="https://www.google.com"', res)
        self.assertIn('target="_blank"', res)
        self.assertIn('rel="noopener noreferrer"', res)

    def test_anchor_links_are_slugified_locally(self):
        text = "Ir a [Sección de Pruebas](#Sección de Pruebas)"
        res = md_engine.inline_formatting(text)
        self.assertIn('href="#seccion-de-pruebas"', res)
        self.assertNotIn('target="_blank"', res)

    def test_markdown_link_came_sedema_exact_example(self):
        text = "[lista de candidatos de la CAMe/SEDEMA](https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/)"
        res = md_engine.inline_formatting(text)
        self.assertIn('href="https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/"', res)
        self.assertIn('target="_blank"', res)
        self.assertIn('rel="noopener noreferrer"', res)
        self.assertIn(">lista de candidatos de la CAMe/SEDEMA</a>", res)

    def test_markdown_links_internet_protocols(self):
        res_https = md_engine.inline_formatting("[Seguro](https://example.com)")
        res_http = md_engine.inline_formatting("[Inseguro](http://example.com)")
        res_mail = md_engine.inline_formatting("[Contacto](mailto:soporte@cdmx.gob.mx)")
        res_domain = md_engine.inline_formatting("[Web](www.ejemplo.com)")
        self.assertIn('href="https://example.com"', res_https)
        self.assertIn('href="http://example.com"', res_http)
        self.assertIn('href="mailto:soporte@cdmx.gob.mx"', res_mail)
        self.assertIn('href="https://www.ejemplo.com"', res_domain)
        for r in (res_https, res_http, res_mail, res_domain):
            self.assertIn('target="_blank"', r)
            self.assertIn('rel="noopener noreferrer"', r)

    def test_markdown_links_local_files_highlighted_with_popover_metadata(self):
        res_pdf = md_engine.inline_formatting("[Manual](manual.pdf)")
        self.assertIn('<span class="local-link local-link-relative"', res_pdf)
        self.assertIn('data-local-kind="relative"', res_pdf)
        self.assertIn('data-local-href="manual.pdf"', res_pdf)
        self.assertIn('data-local-path="manual.pdf"', res_pdf)
        self.assertIn('data-local-copy="manual.pdf"', res_pdf)
        self.assertIn(">Manual</span>", res_pdf)
        self.assertNotIn("<a ", res_pdf)

        res_win = md_engine.inline_formatting(r"[Reporte](C:\Users\doc.docx)")
        self.assertIn('<span class="local-link local-link-file"', res_win)
        self.assertIn('data-local-kind="file"', res_win)
        self.assertIn('data-local-href="file:///C:/Users/doc.docx"', res_win)
        self.assertIn(r'data-local-path="C:\Users\doc.docx"', res_win)
        self.assertIn(r'data-local-copy="C:\Users\doc.docx"', res_win)
        self.assertIn(">Reporte</span>", res_win)

        res_file = md_engine.inline_formatting("[Nota](file:///C:/doc.txt)")
        self.assertIn('<span class="local-link local-link-file"', res_file)
        self.assertIn('data-local-href="file:///C:/doc.txt"', res_file)
        self.assertIn(r'data-local-path="C:\doc.txt"', res_file)
        self.assertIn(r'data-local-copy="C:\doc.txt"', res_file)
        self.assertIn(">Nota</span>", res_file)

        res_md = md_engine.inline_formatting("[Especificacion](spec.md)")
        self.assertIn('data-local-kind="relative"', res_md)
        self.assertIn('data-local-href="spec.md"', res_md)
        self.assertIn(">Especificacion</span>", res_md)

        res_unc = md_engine.inline_formatting(r"[Red](\\servidor\share\doc.xlsx)")
        self.assertIn('<span class="local-link local-link-file"', res_unc)
        self.assertIn('data-local-href="file://servidor/share/doc.xlsx"', res_unc)
        self.assertIn(r'data-local-path="\\servidor\share\doc.xlsx"', res_unc)
        self.assertIn(r'data-local-copy="\\servidor\share\doc.xlsx"', res_unc)
        self.assertIn(">Red</span>", res_unc)

    def test_markdown_links_with_optional_titles(self):
        text = '[Google](https://www.google.com "Buscador Google")'
        res = md_engine.inline_formatting(text)
        self.assertIn('href="https://www.google.com"', res)
        self.assertIn('title="Buscador Google"', res)
        self.assertIn('target="_blank"', res)

    def test_autolinks_angle_brackets(self):
        text = "Visita <https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/> para mas datos"
        res = md_engine.inline_formatting(text)
        self.assertIn('<a href="https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/" target="_blank" rel="noopener noreferrer">https://verificacionvehicular.sedema.cdmx.gob.mx/Listado/</a>', res)

        mail_text = "Escribe a <soporte@ejemplo.com>"
        mail_res = md_engine.inline_formatting(mail_text)
        self.assertIn('<a href="mailto:soporte@ejemplo.com" target="_blank" rel="noopener noreferrer">soporte@ejemplo.com</a>', mail_res)

    def test_web_url_pointing_to_pdf_is_treated_as_internet_link(self):
        text = "[Boletin Oficial](https://sedema.cdmx.gob.mx/boletin.pdf)"
        res = md_engine.inline_formatting(text)
        self.assertIn('href="https://sedema.cdmx.gob.mx/boletin.pdf"', res)
        self.assertIn('target="_blank"', res)

    def test_image_rendering(self):
        text = "![Diagrama de Arquitectura](assets/arch.png)"
        res = md_engine.inline_formatting(text)
        self.assertIn('<img src="assets/arch.png"', res)
        self.assertIn('alt="Diagrama de Arquitectura"', res)

    def test_keyboard_shortcuts(self):
        text = "Presiona [[kbd:Ctrl+Shift+P]] para abrir comandos"
        res = md_engine.inline_formatting(text)
        self.assertIn("<kbd>Ctrl+Shift+P</kbd>", res)

    def test_intraword_underscores_not_converted_to_italics(self):
        text = (
            "Analyzed scenario_34.md:L1-250\n"
            "Ran listar secciones en scenario_34.md\n"
            "Ruta C:\\Users\\demo\\_ error.md y C:\\_build\\_cache"
        )
        res = md_engine.inline_formatting(text)
        self.assertNotIn("<em>", res)
        self.assertNotIn("</em>", res)
        self.assertIn("scenario_34.md:L1-250", res)
        self.assertIn("scenario_34.md", res)
        self.assertIn(r"C:\_build\_cache", res)

    def test_underscore_emphasis_still_works_on_boundaries_and_underscored_words(self):
        self.assertEqual(md_engine.inline_formatting("_hello_world_"), "<em>hello_world</em>")
        self.assertEqual(md_engine.inline_formatting("(_cursiva_)"), "(<em>cursiva</em>)")
        self.assertEqual(md_engine.inline_formatting("__negrita_interna__"), "<strong>negrita_interna</strong>")
        self.assertEqual(md_engine.inline_formatting("2 * 3 * 4"), "2 * 3 * 4")
        self.assertEqual(md_engine.inline_formatting("***ambos***"), "<strong><em>ambos</em></strong>")

    def test_urls_with_underscores_in_links_and_images_are_not_mangled(self):
        res = md_engine.inline_formatting("[_texto_ en link](https://example.com/_path_one_/_path_two_)")
        self.assertIn('href="https://example.com/_path_one_/_path_two_"', res)
        self.assertIn("><em>texto</em> en link</a>", res)
        img_res = md_engine.inline_formatting("![Alt](assets/my_diagram_v2.png)")
        self.assertIn('src="assets/my_diagram_v2.png"', img_res)
        self.assertNotIn("<em>", img_res)


class TestCodeBlocksAndSyntaxHighlighting(unittest.TestCase):
    """Test syntax highlighting and code block containers."""

    def test_python_syntax_highlighting(self):
        code = "def calcular(total):\n    return total * 1.16"
        res = md_engine.highlight_code_block(code, "python")
        self.assertIn('<span class="tok-kw">def</span>', res)
        self.assertIn('<span class="tok-kw">return</span>', res)

    def test_javascript_syntax_highlighting(self):
        code = "async function fetchData() {\n    const res = await fetch('/api');\n}"
        res = md_engine.highlight_code_block(code, "javascript")
        self.assertIn('<span class="tok-kw">async</span>', res)
        self.assertIn('<span class="tok-kw">function</span>', res)
        self.assertIn('<span class="tok-kw">const</span>', res)
        self.assertIn('<span class="tok-kw">await</span>', res)

    def test_diff_syntax_highlighting(self):
        diff = "+ linea agregada\n- linea eliminada\n  linea normal"
        res = md_engine.highlight_code_block(diff, "diff")
        self.assertIn('<span class="tok-diff-add">+ linea agregada</span>', res)
        self.assertIn('<span class="tok-diff-del">- linea eliminada</span>', res)
        self.assertIn('linea normal', res)

    def test_powershell_syntax_highlighting(self):
        ps = "param($Path)\nforeach ($f in $files) {\n    return $f\n}"
        res = md_engine.highlight_code_block(ps, "powershell")
        self.assertIn('<span class="tok-kw">param</span>', res)
        self.assertIn('<span class="tok-kw">foreach</span>', res)
        self.assertIn('<span class="tok-kw">return</span>', res)
        self.assertIn('<span class="tok-var">$Path</span>', res)

    def test_gherkin_syntax_highlighting_english_and_spanish(self):
        gherkin = (
            '@smoke @JIRA-42\n'
            'Feature: Autenticación de usuarios\n'
            '  # Comentario descriptivo\n'
            '  Scenario Outline: Login válido\n'
            '    Given el usuario abre "/login"\n'
            '    When ingresa "<correo>" y 3 intentos\n'
            '    Then responde "OK"\n'
            '    And mantiene sesión activa\n'
            '    Examples:\n'
            '      | correo       | estado |\n'
            '      | qa@demo.com  | 200    |\n'
            '  Escenario: En español\n'
            '    Dado que existe un usuario\n'
            '    Cuando inicia sesión\n'
            '    Entonces entra al panel\n'
            '    """\n'
            '    Payload JSON multilínea\n'
            '    """'
        )
        for alias in ("gherkin", "feature", "cucumber"):
            res = md_engine.highlight_code_block(gherkin, alias)
            self.assertIn('<span class="tok-tag">@smoke</span>', res)
            self.assertIn('<span class="tok-tag">@JIRA-42</span>', res)
            self.assertIn('<span class="tok-kw">Feature:</span>', res)
            self.assertIn('<span class="tok-kw">Scenario Outline:</span>', res)
            self.assertIn('<span class="tok-kw">Examples:</span>', res)
            self.assertIn('<span class="tok-kw">Escenario:</span>', res)
            self.assertIn('<span class="tok-step">Given</span>', res)
            self.assertIn('<span class="tok-step">When</span>', res)
            self.assertIn('<span class="tok-step">Then</span>', res)
            self.assertIn('<span class="tok-step">And</span>', res)
            self.assertIn('<span class="tok-step">Dado</span>', res)
            self.assertIn('<span class="tok-step">Cuando</span>', res)
            self.assertIn('<span class="tok-step">Entonces</span>', res)
            self.assertIn('<span class="tok-str">"/login"</span>', res)
            self.assertIn('<span class="tok-const">&lt;correo&gt;</span>', res)
            self.assertIn('<span class="tok-num">3</span>', res)
            self.assertIn('<span class="tok-op">|</span>', res)
            self.assertIn('<span class="tok-comment">  # Comentario descriptivo</span>', res)
            self.assertIn('<span class="tok-str">    Payload JSON multilínea</span>', res)

    def test_groovy_syntax_highlighting_and_gstrings(self):
        groovy = (
            'import com.kms.katalon.core.webui.keyword.WebUiBuiltInKeywords as WebUI\n'
            '/* Comentario\n'
            '   multilínea */\n'
            '@Keyword\n'
            'def saludar(String nombre) {\n'
            '    def msg = "Hola ${nombre}, id=$userId"\n'
            '    def literal = \'${no_interpolar}\'\n'
            '    WebUI.comment(msg)\n'
            '    return 42\n'
            '}'
        )
        for alias in ("groovy", "gradle", "jenkinsfile", "katalon"):
            res = md_engine.highlight_code_block(groovy, alias)
            self.assertIn('<span class="tok-kw">import</span>', res)
            self.assertIn('<span class="tok-kw">as</span>', res)
            self.assertIn('<span class="tok-kw">def</span>', res)
            self.assertIn('<span class="tok-kw">return</span>', res)
            self.assertIn('<span class="tok-tag">@Keyword</span>', res)
            self.assertIn('<span class="tok-type">String</span>', res)
            self.assertIn('<span class="tok-type">WebUI</span>', res)
            self.assertIn('<span class="tok-fn">saludar</span>', res)
            self.assertIn('<span class="tok-fn">comment</span>', res)
            self.assertIn('<span class="tok-var">${nombre}</span>', res)
            self.assertIn('<span class="tok-var">$userId</span>', res)
            self.assertIn('<span class="tok-str">\'${no_interpolar}\'</span>', res)
            self.assertIn('<span class="tok-num">42</span>', res)
            # Multiline comments must remain line-safe (balanced per line)
            for line in res.split("\n"):
                self.assertEqual(line.count("<span "), line.count("</span>"))

    def test_popular_languages_aliases_and_line_safety(self):
        cases = [
            ("py", 'def run():\n    x = f"hi {name}"\n    # if return\n    return True', '<span class="tok-var">{name}</span>'),
            ("ts", 'interface User { id: number; }\nconst fn = (u: User) => `id=${u.id}`;', '<span class="tok-kw">interface</span>'),
            ("java", '@Override\npublic String getName() { return "A"; }', '<span class="tok-tag">@Override</span>'),
            ("cs", '[Fact]\npublic async Task RunAsync() { await Task.Delay(10); }', '<span class="tok-tag">[Fact]</span>'),
            ("go", 'func main() {\n    fmt.Println("ok")\n}', '<span class="tok-kw">func</span>'),
            ("rust", 'fn main() {\n    println!("ok");\n}', '<span class="tok-fn">println!</span>'),
            ("sh", 'git status --short # check\necho "$HOME"', '<span class="tok-attr">--short</span>'),
            ("sql", "SELECT COUNT(*) FROM users WHERE active = TRUE AND id = 7;", '<span class="tok-kw">SELECT</span>'),
            ("json", '{"status": "active", "port": 8080, "ok": false}', '<span class="tok-attr">"status"</span>'),
            ("yml", 'services:\n  api:\n    port: 8080\n    enabled: true\n    note: Turn on logs', '<span class="tok-attr">port</span>'),
            ("css", '.card { color: #f97316; padding: 12px; width: 50%; }', '<span class="tok-num">50%</span>'),
            ("dockerfile", 'FROM python:3.12-slim\nCOPY . /app\nRUN pip install --no-cache-dir', '<span class="tok-kw">FROM</span>'),
            ("http", 'POST https://api.example.com/v1/items HTTP/1.1\nContent-Type: "application/json"', '<span class="tok-kw">POST</span>'),
        ]
        for lang, code, expected_fragment in cases:
            res = md_engine.highlight_code_block(code, lang)
            self.assertIn(expected_fragment, res, f"Fallo en lenguaje '{lang}'")
            for line in res.split("\n"):
                self.assertEqual(line.count("<span "), line.count("</span>"), f"Tag desbalanceado en '{lang}': {line}")

    def test_keywords_inside_strings_and_comments_not_rehighlighted(self):
        code = 'msg = "def class return if"\n# def return class\nok = 1'
        res = md_engine.highlight_code_block(code, "python")
        self.assertIn('<span class="tok-str">"def class return if"</span>', res)
        self.assertIn('<span class="tok-comment"># def return class</span>', res)
        self.assertNotIn('<span class="tok-kw">', res)

    def test_unknown_language_and_info_string_extraction(self):
        self.assertEqual(md_engine.resolve_language('python title="app.py"'), "python")
        self.assertEqual(md_engine.resolve_language(".groovy"), "groovy")
        self.assertEqual(md_engine.resolve_language("unknown_xyz"), "")
        plain = md_engine.highlight_code_block("<tag> & 'x'", "unknown_xyz")
        self.assertEqual(plain, "&lt;tag&gt; &amp; 'x'")

    def test_strip_fence_indent_semantics(self):
        """Verifica que strip_fence_indent elimine hasta N espacios respetando sangría relativa."""
        # Columna 0: sin cambios
        self.assertEqual(md_engine.strip_fence_indent("    codigo", 0), "    codigo")
        # Exactamente 5 espacios
        self.assertEqual(
            md_engine.strip_fence_indent("     cd C:\\Users\\Rebus", 5),
            "cd C:\\Users\\Rebus",
        )
        # 7 espacios con fence a 5 -> quedan 2 espacios relativos
        self.assertEqual(md_engine.strip_fence_indent("       nested_code", 5), "  nested_code")
        # Menos espacios que el fence (2 espacios con fence a 5) -> queda sin espacios
        self.assertEqual(md_engine.strip_fence_indent("  short", 5), "short")
        # Línea vacía
        self.assertEqual(md_engine.strip_fence_indent("", 5), "")
        self.assertEqual(md_engine.strip_fence_indent("   ", 5), "")
        # Tabs expandidos
        self.assertEqual(md_engine.strip_fence_indent("\tcd C:\\test", 4), "cd C:\\test")

    def test_tilde_fenced_code_blocks(self):
        """Verifica soporte completo de bloques de código delimitados por tildes ~~~."""
        md = """~~~bash
echo "Hello from tilde block"
~~~"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('<div class="code-block">', html)
        self.assertIn('data-ui-text="BASH"', html)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", html)
        self.assertIsNotNone(m)
        self.assertEqual(re.sub(r"<[^>]+>", "", m.group(1)), 'echo "Hello from tilde block"')
        self.assertIn('<span class="tok-fn">echo</span>', m.group(1))
        self.assertIn('<span class="tok-str">"Hello from tilde block"</span>', m.group(1))

    def test_indented_code_block_strips_fence_spaces_in_html(self):
        """Verifica que bloques de código indentados no tengan espacios residuales en <pre><code>."""
        md = """     ```powershell
     cd C:\\Users\\FranciscoGutierrezLo\\Rebus\\front-end
       Get-ChildItem -Recurse
     ```"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('<div class="code-block">', html)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", html)
        self.assertIsNotNone(m)
        plain_code = re.sub(r"<[^>]+>", "", m.group(1))
        self.assertEqual(
            plain_code,
            "cd C:\\Users\\FranciscoGutierrezLo\\Rebus\\front-end\n  Get-ChildItem -Recurse",
        )
        self.assertIn('<span class="tok-fn">Get-ChildItem</span>', m.group(1))
        self.assertIn('<span class="tok-attr">-Recurse</span>', m.group(1))


class TestCalloutAlerts(unittest.TestCase):
    """Test GitHub & Apple HIG callout containers with SVG icons."""

    def test_all_alert_types(self):
        alerts = [
            ("NOTE", "alert-note"),
            ("TIP", "alert-tip"),
            ("IMPORTANT", "alert-important"),
            ("WARNING", "alert-warning"),
            ("CAUTION", "alert-caution")
        ]
        for alert_name, expected_class in alerts:
            md = f"> [!{alert_name}]\n> Este es un mensaje de prueba para {alert_name}."
            html = md_engine.compile_markdown_to_body(md)
            self.assertIn(expected_class, html)
            self.assertIn("<svg", html)
            self.assertIn(f"Este es un mensaje de prueba para {alert_name}", html)


class TestTables(unittest.TestCase):
    """Test responsive table compilation and alignment."""

    def test_table_with_alignment(self):
        md = """
| Columna 1 | Columna 2 | Columna 3 |
| :--- | :---: | ---: |
| Izquierda | Centro | Derecha |
| Val A | Val B | Val C |
"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('<div class="table-container">', html)
        self.assertIn('<table>', html)
        self.assertIn('>Columna 1</th>', html)
        self.assertIn('text-align: left;', html)
        self.assertIn('text-align: center;', html)
        self.assertIn('text-align: right;', html)

    def test_table_without_separator_or_gherkin(self):
        """Test tables without explicit :--- separator line (e.g. Gherkin data tables)."""
        md = """
| Usuario | Contraseña | Rol |
| admin | secret123 | superuser |
| guest | guestpass | viewer |
"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('<div class="table-container">', html)
        self.assertIn('<table>', html)
        self.assertIn('>Usuario</th>', html)
        self.assertIn('>admin</td>', html)
        self.assertIn('>superuser</td>', html)

    def test_single_line_pipe_and_math_pipe(self):
        """Test single-line pipe and mathematical pipes do not cause infinite loops and render as text."""
        md = """# Título de Prueba
Este es un texto con opción A | opción B.
Fórmula: |x| < 10.
| sólo una línea |"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('opción A | opción B', html)
        self.assertIn('|x| < 10', html)
        self.assertIn('| sólo una línea |', html)

    def test_indented_blockquote_and_hashtag(self):
        """Test indented blockquotes and hashtags do not cause infinite loops."""
        md = """  > Cita sangrada con espacios
#hashtag sin espacio
Texto normal."""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('<blockquote><p>Cita sangrada con espacios</p></blockquote>', html)
        self.assertIn('#hashtag sin espacio', html)

    def test_table_escaped_pipes_and_pipes_inside_inline_code_do_not_split_cells(self):
        """Regression test for Bug 1: `|` and `\\|` inside table inline code must not break columns."""
        md = (
            "| Revisión | Resultado | Detalle |\n"
            "| --- | --- | --- |\n"
            "| **Step Mapper** (`map_feature_steps.py`) | ✅ En verde | `398 pasos \\| 398 match \\| 0 sin match \\| 0 ambiguos` |\n"
            "| **Pipe literal en código** | ✅ Ok | `a | b` y ``x `|` y`` |\n"
            "| **Pipe escapado en texto** | ✅ Ok | Opción A \\| Opción B |\n"
        )
        body = md_engine.compile_markdown_to_body(md)
        tds = re.findall(r"<td[^>]*>(.*?)</td>", body)
        self.assertEqual(len(tds), 9, f"Se esperaban 9 celdas (3x3), se obtuvieron {len(tds)}: {tds}")
        self.assertIn("<code>398 pasos | 398 match | 0 sin match | 0 ambiguos</code>", tds[2])
        self.assertIn("<code>a | b</code>", tds[5])
        self.assertIn("<code>x `|` y</code>", tds[5])
        self.assertIn("Opción A | Opción B", tds[8])

    def test_fenced_code_block_preserves_escaped_pipes_literally(self):
        """Fenced code blocks must keep `\\|` verbatim without unescaping."""
        md = "```bash\ngrep -E 'foo\\|bar' archivo.txt\n```"
        body = md_engine.compile_markdown_to_body(md)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", body)
        self.assertIsNotNone(m)
        plain = re.sub(r"<[^>]+>", "", m.group(1))
        self.assertEqual(plain, "grep -E 'foo\\|bar' archivo.txt")



class TestListHierarchy(unittest.TestCase):
    """Test ordered, unordered, nested, and checklist hierarchy."""

    def test_nested_ordered_and_unordered_lists(self):
        md = """# Guía de Pasos
1. Paso Principal 1
2. Paso Principal 2
   - Subpaso A
   - Subpaso B
     1. Detalle B.1
3. Paso Principal 3
"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn("<ol>", html)
        self.assertIn("<li>Paso Principal 1", html)
        self.assertIn("<li>Paso Principal 2", html)
        self.assertIn("<ul>", html)
        self.assertIn("Subpaso A", html)
        self.assertIn("Subpaso B", html)
        self.assertIn("Detalle B.1", html)

    def test_task_lists(self):
        md = """# Lista de Tareas
- [x] Tarea Completada
- [ ] Tarea Pendiente
  - [x] Subtarea Completada
"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('class="task-list"', html)
        self.assertIn('checked disabled', html)
        self.assertIn('type="checkbox" disabled', html)
        self.assertIn('Tarea Completada', html)
        self.assertIn('Tarea Pendiente', html)
        self.assertIn('Subtarea Completada', html)

    def test_indented_code_blocks_inside_ordered_list_preserve_single_list(self):
        """Verifica que bloques de código indentados en una lista no la rompan en fragmentos <ol>."""
        md = """* **Pasos:**
  1. Abre PowerShell en la carpeta de `front-end`:
     ```powershell
     cd C:\\Users\\FranciscoGutierrezLo\\Rebus\\front-end
     ```
  2. Ejecuta los siguientes tres comandos de verificación:
     ```powershell
     Test-Path ".\\support_centre"
     Test-Path ".\\dist\\rebus\\helpcenter"
     git submodule status
     ```
* **Qué señalar / resaltar en la captura:**
  * 🔴 **Caja 1:** El valor `False` devuelto.
"""
        html = md_engine.compile_markdown_to_body(md)

        # Debe haber un solo <ol> y no fragmentado con start="2"
        self.assertEqual(html.count("<ol>"), 1)
        self.assertEqual(html.count('start="2"'), 0)

        # Los bloques de código deben estar anidados y limpios de espacios iniciales
        self.assertIn("<li>Abre PowerShell en la carpeta de <code>front-end</code>:", html)
        self.assertIn("<pre><code>cd C:\\Users\\FranciscoGutierrezLo\\Rebus\\front-end</code></pre>", html)
        self.assertIn("<li>Ejecuta los siguientes tres comandos de verificación:", html)
        code_blocks = re.findall(r"<pre><code>([\s\S]*?)</code></pre>", html)
        self.assertEqual(len(code_blocks), 2)
        second_plain = re.sub(r"<[^>]+>", "", code_blocks[1])
        self.assertEqual(
            second_plain,
            "Test-Path \".\\support_centre\"\nTest-Path \".\\dist\\rebus\\helpcenter\"\ngit submodule status",
        )
        self.assertIn('<span class="tok-fn">Test-Path</span>', code_blocks[1])

    def test_tilde_code_block_inside_list_item(self):
        """Verifica que bloques de código con tildes ~~~ funcionen anidados dentro de una lista."""
        md = """* Configuración:
  ~~~json
  {"status": "active", "port": 8080}
  ~~~
* Siguiente punto
"""
        html = md_engine.compile_markdown_to_body(md)
        self.assertIn('data-ui-text="JSON"', html)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", html)
        self.assertIsNotNone(m)
        self.assertEqual(re.sub(r"<[^>]+>", "", m.group(1)), '{"status": "active", "port": 8080}')
        self.assertIn('<span class="tok-attr">"status"</span>', m.group(1))
        self.assertIn('<span class="tok-str">"active"</span>', m.group(1))
        self.assertIn('<span class="tok-num">8080</span>', m.group(1))
        self.assertIn("<li>Siguiente punto</li>", html)

    def test_mermaid_and_math_inside_list_item(self):
        """Verifica que diagramas Mermaid y fórmulas MathJax funcionen anidados dentro de una lista."""
        md = """1. Diagrama de arquitectura:
   ```mermaid
   graph TD
     A --> B
   ```
2. Ecuación fundamental:
   ```math
   E = mc^2
   ```
"""
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]
        self.assertTrue(parsed["has_mermaid"])
        self.assertTrue(parsed["has_math"])
        self.assertIn('class="mermaid-block"', body)
        self.assertIn('class="math-block"', body)
        self.assertEqual(body.count("<ol>"), 1)


class TestCatalogAndNavigation(IsolatedEnvironmentTestCase):
    """Integration test for full conversion, cross-navigation, index and latest generation."""

    def test_convert_and_update_library_creates_files(self):
        md1 = "# Primer Documento\nContenido de prueba número 1."
        res1 = md_engine.convert_and_update_library(md1, str(self.test_root), "Doc 1")
        self.assertTrue(res1["success"])
        self.assertTrue(Path(res1["file_path"]).exists())
        self.assertEqual(res1["title"], "Doc 1")

        # Give slight delay for file timestamp separation
        time.sleep(0.05)

        md2 = "# Segundo Documento\nContenido de prueba número 2."
        res2 = md_engine.convert_and_update_library(md2, str(self.test_root), "Doc 2")
        self.assertTrue(res2["success"])
        self.assertTrue(Path(res2["file_path"]).exists())
        self.assertEqual(res2["title"], "Doc 2")

        # Verify cross-document navigation in generated HTML
        with open(res1["file_path"], "r", encoding="utf-8") as f:
            h1 = f.read()
        self.assertIn('class="top-nav-bar"', h1)
        self.assertIn('href="./index.html"', h1)
        self.assertIn('href="./latest.html"', h1)

        # Verify index.html existence and reverse chronological sort order
        index_file = self.test_root / "index.html"
        self.assertTrue(index_file.exists())
        with open(index_file, "r", encoding="utf-8") as f:
            idx_html = f.read()
        self.assertIn("Biblioteca de Documentos", idx_html)
        self.assertIn("Doc 1", idx_html)
        self.assertIn("Doc 2", idx_html)

        # Doc 2 is newest, must appear before Doc 1 in index
        pos_doc2 = idx_html.find("Doc 2")
        pos_doc1 = idx_html.find("Doc 1")
        self.assertLess(pos_doc2, pos_doc1, "Doc 2 debe aparecer antes de Doc 1 en el índice cronológico descendente")

        # Verify latest.html points to Doc 2
        latest_file = self.test_root / "latest.html"
        self.assertTrue(latest_file.exists())
        with open(latest_file, "r", encoding="utf-8") as f:
            latest_html = f.read()
        self.assertIn(res2["filename"], latest_html)


class TestGraphiteInstrumentThemeDesignTokens(unittest.TestCase):
    """
    Verifica que el sistema de diseño Graphite Instrument (Opción 1) y el índice técnico lateral
    (Opción 3) estén correctamente estructurados en COMMON_STYLES y en las plantillas HTML compiladas.
    """

    def test_dark_mode_tokens(self):
        self.assertIn("--canvas-bg: #101113;", md_engine.COMMON_STYLES)
        self.assertIn("--card-bg: #16181c;", md_engine.COMMON_STYLES)
        self.assertIn("--card-alt-bg: #1c1f25;", md_engine.COMMON_STYLES)
        self.assertIn("--primary: #7b93c9;", md_engine.COMMON_STYLES)
        self.assertIn("--primary-hover: #90a6d8;", md_engine.COMMON_STYLES)
        self.assertIn("--text-main: #e6e8ec;", md_engine.COMMON_STYLES)
        self.assertIn("--text-muted: #8b92a0;", md_engine.COMMON_STYLES)
        self.assertIn("--success-badge-text: #5ba87b;", md_engine.COMMON_STYLES)

    def test_light_mode_graphite_tokens(self):
        self.assertIn("html.light {", md_engine.COMMON_STYLES)
        self.assertIn("--canvas-bg: #f7f8fa;", md_engine.COMMON_STYLES)
        self.assertIn("--primary: #3d5487;", md_engine.COMMON_STYLES)
        self.assertIn("--primary-hover: #2e4069;", md_engine.COMMON_STYLES)
        self.assertIn("--text-main: #16181d;", md_engine.COMMON_STYLES)

    def test_favicon_stroke_color(self):
        self.assertIn("stroke='%237b93c9'", md_engine.HTML_DOC_TEMPLATE)

    def test_footer_excludes_biblioteca_markdown_html_text(self):
        self.assertNotIn("Biblioteca Markdown HTML", md_engine.HTML_DOC_TEMPLATE)
        self.assertNotIn("Biblioteca Markdown HTML", md_engine.get_catalog_template() if hasattr(md_engine, "get_catalog_template") else (Path(md_engine.__file__).resolve().parent / "md2html" / "templates" / "html" / "catalog.html").read_text(encoding="utf-8"))

    def test_right_toc_rail_structure_and_css(self):
        md = "## Sección 1\nTexto\n### Subsección 1.1\nTexto\n## Sección 2\nTexto\n"
        parsed = md_engine.parse_markdown(md)
        self.assertIn('<aside class="toc-rail"', parsed["toc"])
        self.assertIn('class="toc-sub"', parsed["toc"])
        self.assertIn(".toc-rail {", md_engine.COMMON_STYLES)
        self.assertIn("position: sticky;", md_engine.COMMON_STYLES)
        self.assertIn("initTocScrollSpy()", md_engine.HTML_DOC_TEMPLATE)


class TestMermaidDiagrams(IsolatedEnvironmentTestCase):
    """
    Suite de pruebas exhaustiva para el soporte de Diagramas Mermaid 100% Offline e Interactivos.
    Verifica:
    1. Parseo léxico y sintáctico de bloques ```mermaid.
    2. Generación de tarjeta interactiva Apple HIG con botones "Ver código" y "Copiar".
    3. Inyección autónoma del runtime de Mermaid embebido sin llamadas externas ni CDNs.
    4. Omisión del script de Mermaid en documentos sin diagramas (Zero-Bloatware).
    5. Asignación secuencial de identificadores únicos para múltiples diagramas.
    6. Seguridad contra inyecciones XSS dentro de los nodos y etiquetas del diagrama.
    7. Estilos de diseño, tokens de color y reglas de impresión en COMMON_STYLES.
    """

    def test_mermaid_block_parsing_and_card_structure(self):
        md = "```mermaid\ngraph TD\n  A[Inicio] --> B[Fin]\n```"
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_mermaid"])
        body = parsed["body"]
        self.assertIn('class="mermaid-block" id="block-mermaid-1"', body)
        self.assertIn('class="mermaid-header"', body)
        self.assertIn('data-ui-text="Diagrama Mermaid"', body)
        self.assertIn('class="mermaid-export-wrapper"', body)
        self.assertIn("toggleMermaidExportMenu('mermaid-1', event)", body)
        self.assertIn('id="export-menu-mermaid-1"', body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'svg', 'tab')", body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'png', 'tab')", body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'jpg', 'tab')", body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'svg', 'download')", body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'png', 'download')", body)
        self.assertIn("exportMermaidDiagram('mermaid-1', 'jpg', 'download')", body)
        self.assertIn("toggleMermaidSource('mermaid-1', this)", body)
        self.assertIn("copyMermaidSource('mermaid-1', this)", body)
        self.assertIn('id="render-mermaid-1"', body)
        self.assertIn('id="source-mermaid-1"', body)
        self.assertIn('id="raw-mermaid-1"', body)
        self.assertIn('style="display: none;"', body)
        self.assertIn('A[Inicio] --&gt; B[Fin]', body)

    def test_multiple_mermaid_blocks_sequential_ids(self):
        md = """# Documento con Múltiples Diagramas

```mermaid
graph TD
  A --> B
```

Texto intermedio explicativo.

```mermaid
sequenceDiagram
  Alice->>Bob: Hola
```
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_mermaid"])
        body = parsed["body"]
        self.assertIn('id="block-mermaid-1"', body)
        self.assertIn('id="block-mermaid-2"', body)
        self.assertIn("toggleMermaidSource('mermaid-1', this)", body)
        self.assertIn("toggleMermaidSource('mermaid-2', this)", body)
        self.assertIn('id="render-mermaid-1"', body)
        self.assertIn('id="render-mermaid-2"', body)
        self.assertIn('id="raw-mermaid-1"', body)
        self.assertIn('id="raw-mermaid-2"', body)

    def test_standard_code_blocks_unaffected(self):
        md = "```python\ndef test():\n    return 42\n```"
        parsed = md_engine.parse_markdown(md)
        self.assertFalse(parsed["has_mermaid"])
        body = parsed["body"]
        self.assertNotIn("mermaid-block", body)
        self.assertIn('class="code-block"', body)
        self.assertIn('data-ui-text="PYTHON"', body)

    def test_mermaid_runtime_inlined_offline_when_present(self):
        md = "# Arquitectura de Sistema\n\n```mermaid\ngraph LR\n  Client --> Server\n```"
        res = md_engine.convert_and_update_library(md, str(self.test_root), "Doc Con Diagrama")
        self.assertTrue(res["success"])
        html_path = Path(res["file_path"])
        self.assertTrue(html_path.exists())

        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Verifica runtime y funciones cliente inyectadas
        self.assertIn("renderMermaidDiagrams", content)
        self.assertIn("toggleMermaidSource", content)
        self.assertIn("copyMermaidSource", content)
        self.assertIn("toggleMermaidExportMenu", content)
        self.assertIn("closeAllMermaidExportMenus", content)
        self.assertIn("exportMermaidDiagram", content)
        self.assertIn("triggerDownload", content)
        self.assertIn("mermaid.initialize", content)
        # Verifica sincronización con alternador de tema
        self.assertIn("if (typeof renderMermaidDiagrams === 'function')", content)
        # Verifica ausencia total de dependencias remotas / CDNs (Zero-Bloatware / 100% Offline)
        self.assertNotIn("cdn.jsdelivr.net", content)
        self.assertNotIn("unpkg.com", content)
        self.assertNotIn("cdnjs.cloudflare.com", content)

    def test_mermaid_runtime_omitted_when_no_diagrams(self):
        md = "# Documento Regular\n\nEste documento no tiene diagramas mermaid, solo texto y listas.\n- Item 1\n- Item 2"
        res = md_engine.convert_and_update_library(md, str(self.test_root), "Doc Sin Diagrama")
        self.assertTrue(res["success"])
        html_path = Path(res["file_path"])

        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # El runtime y controladores pesados no deben inyectarse
        self.assertNotIn("mermaid.initialize", content)
        self.assertNotIn("toggleMermaidSource", content)
        # El documento debe ser ligero (< 50 KB)
        self.assertLess(html_path.stat().st_size, 50000)

    def test_mermaid_xss_protection(self):
        md = "```mermaid\ngraph TD\n  A[\"<script>alert('xss')</script>\"] --> B\n```"
        compiled_body = md_engine.compile_markdown_to_body(md)
        self.assertNotIn("<script>", compiled_body)
        self.assertIn("&lt;script&gt;", compiled_body)

    def test_mermaid_css_styles_and_print_rules(self):
        self.assertIn(".mermaid-block {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-header {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-title {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-actions {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-export-wrapper {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-export-menu {", md_engine.COMMON_STYLES)
        self.assertIn(".export-menu-header {", md_engine.COMMON_STYLES)
        self.assertIn(".export-menu-item {", md_engine.COMMON_STYLES)
        self.assertIn(".export-menu-sep {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-render {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-source {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-error {", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-loading {", md_engine.COMMON_STYLES)
        # Print media query
        self.assertIn(".mermaid-actions { display: none !important; }", md_engine.COMMON_STYLES)
        self.assertIn(".mermaid-source { display: none !important; }", md_engine.COMMON_STYLES)

    def test_mermaid_export_client_js_adaptive_scale_and_formats(self):
        """Verifica que el script cliente de Mermaid implemente exportación dinámica, anti-taint de Canvas y resolución 4K."""
        from md2html.templates.loader import get_mermaid_client_js

        js = get_mermaid_client_js()
        # Funciones de exportación, menú y sanitización anti-taint
        self.assertIn("function toggleMermaidExportMenu(id, event)", js)
        self.assertIn("function closeAllMermaidExportMenus()", js)
        self.assertIn("function convertForeignObjectsToSvgText(svgRoot)", js)
        self.assertIn("function exportMermaidDiagram(id, format, action)", js)
        self.assertIn("function triggerDownload(url, filename)", js)

        # Conversión de foreignObject a <text> nativo
        self.assertIn("querySelectorAll('foreignObject')", js)
        self.assertIn("document.createElementNS('http://www.w3.org/2000/svg', 'text')", js)
        self.assertIn("parent.replaceChild(textEl, fo)", js)

        # Escala adaptativa con tope Cinema 4K (3840 px) para evitar bloat de memoria
        self.assertIn("let scale = 2;", js)
        self.assertIn("maxDim > 3840", js)
        self.assertIn("3840 / Math.max(width, height)", js)

        # Serializador SVG y fondo sólido adaptado al tema
        self.assertIn("XMLSerializer()", js)
        self.assertIn("document.createElementNS('http://www.w3.org/2000/svg', 'rect')", js)
        self.assertIn("isLight ? '#ffffff' : '#16181c'", js)

        # Soporte Canvas y Blob para ráster PNG / JPG con captura de errores
        self.assertIn("canvas.toBlob", js)
        self.assertIn("image/jpeg", js)
        self.assertIn("image/png", js)
        self.assertIn("image/svg+xml", js)
        self.assertIn("window.open(url, '_blank')", js)
        self.assertIn("window.open(imgUrl, '_blank')", js)

    def test_mermaid_auto_repair_reverse_arrows(self):
        """Verifica la función de auto-reparación y sanitización defensiva de sintaxis Mermaid."""
        from md2html.core.compiler.markdown_parser import sanitize_mermaid_code

        # Reverse thick arrow with label
        self.assertEqual(
            sanitize_mermaid_code('SwitchPoE <==|"Cable UTP Gigabit"| NIC2'),
            'SwitchPoE <==>|"Cable UTP Gigabit"| NIC2'
        )
        self.assertEqual(
            sanitize_mermaid_code('SwitchPoE <==|Cable UTP Gigabit| NIC2'),
            'SwitchPoE <==>|Cable UTP Gigabit| NIC2'
        )

        # Reverse thin arrow with label
        self.assertEqual(
            sanitize_mermaid_code('A <--|"label"| B'),
            'A <-->|"label"| B'
        )
        self.assertEqual(
            sanitize_mermaid_code('A <--|label| B'),
            'A <-->|label| B'
        )

        # Stand-alone reverse arrows
        self.assertEqual(sanitize_mermaid_code('A <== B'), 'A <==> B')
        self.assertEqual(sanitize_mermaid_code('A <-- B'), 'A <--> B')

        # Quoted text missing closing arrow
        self.assertEqual(
            sanitize_mermaid_code('A <== "text" == B'),
            'A <== "text" ==> B'
        )
        self.assertEqual(
            sanitize_mermaid_code('A <-- "text" -- B'),
            'A <-- "text" --> B'
        )

        # Existing valid syntax must remain untouched
        self.assertEqual(
            sanitize_mermaid_code('SwitchPoE <==>|"Cable"| NIC2'),
            'SwitchPoE <==>|"Cable"| NIC2'
        )
        self.assertEqual(
            sanitize_mermaid_code('A <== "text" ==> B'),
            'A <== "text" ==> B'
        )
        self.assertEqual(sanitize_mermaid_code('A ==> B'), 'A ==> B')

    def test_mermaid_rendered_html_contains_sanitized_code(self):
        """Verifica que parse_markdown sanitice flechas no estándar en el HTML final."""
        md = "```mermaid\nflowchart TD\n  SwitchPoE <==|\"Cable UTP Gigabit\"| NIC2\n```"
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_mermaid"])
        self.assertIn('SwitchPoE &lt;==&gt;|"Cable UTP Gigabit"| NIC2', parsed["body"])
        self.assertNotIn("SwitchPoE &lt;==|", parsed["body"])

    def test_mermaid_client_js_contains_auto_repair(self):
        """Verifica que el script cliente de Mermaid contenga el motor de auto-reparación defensiva."""
        from md2html.templates.loader import get_mermaid_client_js
        js = get_mermaid_client_js()
        self.assertIn("function autoRepairMermaid(code)", js)
        self.assertIn("autoRepairMermaid(rawCode)", js)
        self.assertIn("-repaired", js)


class TestIndexMetadataCaching(unittest.TestCase):
    """Pruebas unitarias para el sistema de caché de metadatos y aceleración de índice."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="cache_test_"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_metadata_cache_persists_and_avoids_reread(self):
        f = self.temp_dir / "doc1.html"
        f.write_text("<!DOCTYPE html><html><head><title>Título Original</title></head><body>Hola</body></html>", encoding="utf-8")

        # Primera generación: extrae de disco y crea .index_cache.json
        md_engine.generate_index_html(self.temp_dir)
        cache_file = self.temp_dir / ".index_cache.json"
        self.assertTrue(cache_file.exists())
        
        cache = md_engine.load_index_cache(self.temp_dir)
        self.assertIn("doc1.html", cache)
        self.assertEqual(cache["doc1.html"]["title"], "Título Original")

        # Sobrescribimos el caché con un título artificial sin tocar el archivo físico ni su mtime
        cache["doc1.html"]["title"] = "Título En Caché Rápido"
        md_engine.save_index_cache(self.temp_dir, cache)

        # Segunda generación: debe respetar el título del caché sin abrir el archivo físico
        index_file = md_engine.generate_index_html(self.temp_dir)
        content = index_file.read_text(encoding="utf-8")
        self.assertIn("Título En Caché Rápido", content)

    def test_generate_index_html_uses_known_titles_without_reading_disk(self):
        f = self.temp_dir / "doc2.html"
        f.write_text("<!DOCTYPE html><html><head><title>Título En Disco</title></head><body>Hola</body></html>", encoding="utf-8")

        # Invocamos con known_titles
        index_file = md_engine.generate_index_html(self.temp_dir, known_titles={"doc2.html": "Título Provisto Directamente"})
        content = index_file.read_text(encoding="utf-8")
        self.assertIn("Título Provisto Directamente", content)

        cache = md_engine.load_index_cache(self.temp_dir)
        self.assertEqual(cache["doc2.html"]["title"], "Título Provisto Directamente")

    def test_remove_from_index_cache_cleans_entry(self):
        f = self.temp_dir / "doc3.html"
        f.write_text("<title>Doc 3</title>", encoding="utf-8")
        md_engine.generate_index_html(self.temp_dir)

        cache = md_engine.load_index_cache(self.temp_dir)
        self.assertIn("doc3.html", cache)

        md_engine.remove_from_index_cache(self.temp_dir, "doc3.html")
        cache_after = md_engine.load_index_cache(self.temp_dir)
        self.assertNotIn("doc3.html", cache_after)


class TestLatexMathRendering(IsolatedEnvironmentTestCase):
    """
    Suite de pruebas exhaustiva para el soporte y renderizado nativo de fórmulas
    matemáticas LaTeX (Display Math $$...$$ e Inline Math $...$).
    Valida:
    1. Parseo correcto de fórmulas de bloque y en línea del usuario.
    2. Preservación intacta de subíndices (_) y asteriscos (*) sin interferencia de Markdown.
    3. Protección contra signos de dólar monetarios y escapados ($50 USD, \\$12,000,000).
    4. Soporte para bloques multilínea y bloques de código ```math.
    5. Inmunidad del detector de títulos inteligentes frente a fórmulas al inicio.
    6. Inyección autónoma del runtime MathJax 3 100% offline (sin CDNs).
    7. Omisión total de scripts en documentos sin matemáticas (Zero-Bloatware).
    8. Estilos CSS de alta definición para .math-block y .math-inline.
    """

    def test_user_examples_block_and_inline(self):
        md = r"""# Reporte Financiero

$$\text{Rate Per Unit} = 9,999,999 \quad \text{y} \quad \text{Base Charge} = 2,000,001 \quad \Longrightarrow \quad \text{Total Liquidado} = \$12,000,000 \text{ COP}$$

El valor liquidado fue $\text{Valor AR} = \text{Flete Pactado Base} + \text{Intermediación EDINSA (\%)}$.
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        body = parsed["body"]

        # Bloque matemático
        self.assertIn('class="math-block" id="math-block-1"', body)
        self.assertIn(r"\text{Rate Per Unit} = 9,999,999 \quad \text{y}", body)
        self.assertIn(r"\Longrightarrow \quad \text{Total Liquidado} = \$12,000,000 \text{ COP}", body)

        # Fórmula en línea
        self.assertIn('class="math-inline"', body)
        self.assertIn(r"$\text{Valor AR} = \text{Flete Pactado Base} + \text{Intermediación EDINSA (\%)}$", body)

    def test_subscripts_and_multiplication_not_mangled_by_markdown(self):
        md = r"""# Álgebra
Fórmula con subíndices: $x_1 + x_2 = y_{total}$.
Fórmula con multiplicación: $a * b * c = d$.
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        body = parsed["body"]

        # No debe haber etiquetas <em> dentro de las variables
        self.assertNotIn("x<em>", body)
        self.assertNotIn("y</em>", body)
        self.assertIn(r"$x_1 + x_2 = y_{total}$", body)
        self.assertIn(r"$a * b * c = d$", body)

    def test_currency_defense_dollars_preserved(self):
        md = r"""# Presupuesto
El costo es $50 USD y el otro es $100 USD.
Precio neto: \$12,000,000 COP.
"""
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]

        # No debe clasificar montos de moneda ordinarios como matemáticas
        self.assertNotIn('class="math-inline"', body)
        self.assertNotIn('class="math-block"', body)
        self.assertIn("$50 USD y el otro es $100 USD.", body)

    def test_multiline_display_math(self):
        md = r"""# Ecuaciones de Maxwell
$$
\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0} \\
\nabla \cdot \mathbf{B} = 0
$$
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        body = parsed["body"]

        self.assertIn('class="math-block" id="math-block-1"', body)
        self.assertIn(r"\nabla \cdot \mathbf{E}", body)
        self.assertIn(r"\nabla \cdot \mathbf{B} = 0", body)

    def test_fenced_code_block_math(self):
        md = """# Cálculo
```math
\\int_{0}^{\\infty} e^{-x^2} dx = \\frac{\\sqrt{\\pi}}{2}
```
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        body = parsed["body"]

        self.assertIn('class="math-block" id="math-block-1"', body)
        self.assertIn(r"\int_{0}^{\infty}", body)

    def test_smart_title_does_not_steal_math_formula(self):
        md = r"""$$\text{Rate Per Unit} = 9,999,999 \quad \text{y} \quad \text{Base Charge} = 2,000,001 \quad \Longrightarrow \quad \text{Total Liquidado} = \$12,000,000 \text{ COP}$$

$\text{Valor AR} = \text{Flete Pactado Base} + \text{Intermediación EDINSA (\%)}$
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        # El título no debe ser la fórmula ni un token
        self.assertNotIn(r"\text{Rate Per Unit}", parsed["title"])
        self.assertNotIn("MATH", parsed["title"])
        # Ambas fórmulas deben estar en el cuerpo
        self.assertIn('class="math-block"', parsed["body"])
        self.assertIn('class="math-inline"', parsed["body"])

    def test_bracket_and_parentheses_delimiters(self):
        md = r"""# Notación TeX Alternativa
Ecuación en corchetes: \[ E = mc^2 \]
Ecuación en paréntesis: \( e^{i\pi} + 1 = 0 \)
"""
        parsed = md_engine.parse_markdown(md)
        self.assertTrue(parsed["has_math"])
        body = parsed["body"]

        self.assertIn('class="math-block"', body)
        self.assertIn(r"E = mc^2", body)
        self.assertIn('class="math-inline"', body)
        self.assertIn(r"e^{i\pi} + 1 = 0", body)

    def test_mathjax_runtime_inlined_offline_when_present(self):
        md = r"""# Documento Con Fórmulas
$$\text{Total} = 100$$
"""
        res = md_engine.convert_and_update_library(md, str(self.test_root), "Doc Con Matematicas")
        self.assertTrue(res["success"])
        html_path = Path(res["file_path"])
        self.assertTrue(html_path.exists())

        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Verifica configuración y runtime inyectados
        self.assertIn("window.MathJax", content)
        self.assertIn("inlineMath", content)
        self.assertIn("displayMath", content)
        # Verifica ausencia total de llamadas a CDNs y scripts remotos (Zero-Bloatware / 100% Offline)
        self.assertNotIn('<script src="http', content)
        self.assertNotIn('<link rel="stylesheet" href="http', content)
        self.assertNotIn('src="https://cdn.jsdelivr.net', content)
        self.assertNotIn('src="https://cdnjs.cloudflare.com', content)
        self.assertNotIn('src="https://unpkg.com', content)

    def test_mathjax_runtime_omitted_when_no_math_zero_bloatware(self):
        md = """# Documento Regular
Este documento no contiene fórmulas matemáticas.
- Item 1
- Item 2
"""
        res = md_engine.convert_and_update_library(md, str(self.test_root), "Doc Sin Matematicas")
        self.assertTrue(res["success"])
        html_path = Path(res["file_path"])

        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # MathJax no debe inyectarse
        self.assertNotIn("window.MathJax", content)
        # Archivo debe ser ligero (< 50 KB)
        self.assertLess(html_path.stat().st_size, 50000)

    def test_currency_in_tables_does_not_break_columns_or_inject_mathjax(self):
        md = """# Presupuesto de Seguridad

| Criterio | Opción 1 | Opción 2 | Opción 3 |
| :--- | :--- | :--- | :--- |
| **Costo Mensual** | **$0 MXN** *(R2 es gratis hasta 10 GB; ~$5 MXN/mes)* | **$0 MXN** | **$0 MXN** |
| **Presupuesto Total** | **~$15,500 – $17,800 MXN** *(~$775 – $890 USD)* | **~$11,800 – $13,900 MXN** *(~$590 – $695 USD)* | **~$23,500 – $27,200 MXN** *(~$1,175 – $1,360 USD)* |
| **MicroSD** | $420 – $560 *(~$210 – $280 c/u)* | $420 – $560 | $420 – $560 |
"""
        parsed = md_engine.parse_markdown(md)
        self.assertFalse(parsed["has_math"], "La tabla con precios en pesos/dólares no debe marcar has_math=True")
        body = parsed["body"]
        self.assertNotIn("math-inline", body)
        self.assertNotIn("math-block", body)
        self.assertIn('<div class="table-container">', body)

        # Verificar que la fila de Presupuesto conserve exactamente 4 celdas <td> y no se fusionen
        self.assertIn("<strong>Presupuesto Total</strong>", body)
        self.assertIn("~$15,500 – $17,800 MXN", body)
        self.assertIn("~$11,800 – $13,900 MXN", body)
        self.assertIn("~$23,500 – $27,200 MXN", body)

        # Ninguna celda debe contener la barra pipe cruda "|" dentro del HTML
        import re
        tds = re.findall(r'<td[^>]*>(.*?)</td>', body)
        self.assertEqual(len(tds), 12, "Debe haber exactamente 12 celdas <td> (3 filas x 4 columnas)")
        for td in tds:
            self.assertNotIn("|", td, f"La celda contiene una barra pipe no parseada: {td}")

    def test_indented_comments_in_code_or_yaml_not_treated_as_heading(self):
        md = """# Documento Principal

```yaml
services:
  # 1. Comentario de configuración indentado
  frigate:
    image: test
```
"""
        parsed = md_engine.parse_markdown(md)
        self.assertEqual(parsed["title"], "Documento Principal")
        self.assertNotIn("Comentario de configuración", parsed["title"])
        self.assertNotIn('<h1 id="1-comentario', parsed['body'])

    def test_tsv_table_rendering(self):
        md = """# Reporte con Tablas de Hoja de Cálculo

Criterio	Opción A	Opción B
Precio	$100 USD	$200 USD
Garantía	1 año	2 años
"""
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]
        self.assertIn('<div class="table-container">', body)
        self.assertIn("<th>Criterio</th>", body)
        self.assertIn("<th>Opción A</th>", body)
        self.assertIn("<td>$100 USD</td>", body)
        self.assertIn("<td>$200 USD</td>", body)

    def test_math_css_styles_and_print_rules(self):
        self.assertIn(".math-block {", md_engine.COMMON_STYLES)
        self.assertIn(".math-inline {", md_engine.COMMON_STYLES)
        self.assertIn("mjx-container[jax=\"SVG\"]", md_engine.COMMON_STYLES)
        # Regla de impresión
        self.assertIn("background: transparent !important;", md_engine.COMMON_STYLES)


class TestCodeBlockWrapFeature(unittest.TestCase):
    """Pruebas unitarias para la funcionalidad de ajuste de línea (Wrap) y marcadores de continuación."""

    def test_code_block_renders_wrap_button_active_by_default(self):
        """Verifica que los bloques de código rendericen el botón Ajuste activado por defecto."""
        md = "```python\nprint('Hola Mundo')\n```"
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]

        self.assertIn('<div class="code-block">', body)
        self.assertIn('<div class="code-actions">', body)
        self.assertIn('class="copy-btn wrap-btn active"', body)
        self.assertIn('onclick="toggleCodeWrap(this)"', body)
        self.assertIn('title="Desactivar ajuste de línea"', body)
        self.assertIn('data-ui-text="Ajuste"', body)
        self.assertIn('onclick="copyCode(this)"', body)
        m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", body)
        self.assertIsNotNone(m)
        self.assertEqual(re.sub(r"<[^>]+>", "", m.group(1)), "print('Hola Mundo')")
        self.assertIn('<span class="tok-fn">print</span>', m.group(1))
        self.assertIn('<span class="tok-str">\'Hola Mundo\'</span>', m.group(1))

    def test_code_block_wrap_css_rules_and_tokens(self):
        """Verifica que document.css contenga las reglas de Opción 3: gutter, sangría colgante, guía vertical, tokens y contraste neutro."""
        styles = md_engine.COMMON_STYLES
        self.assertIn("--gutter-w:", styles)
        self.assertIn("--line-bg-hover:", styles)
        self.assertIn("--guide-color:", styles)
        self.assertIn("--guide-color-hover:", styles)
        self.assertIn("--wrap-icon:", styles)
        self.assertIn("--wrap-icon-hover:", styles)
        self.assertIn("16px 22px", styles)
        self.assertIn("tab-size: 4;", styles)
        self.assertIn("overflow-wrap: anywhere;", styles)
        self.assertNotIn("word-break: break-all;", styles)
        self.assertIn(".code-actions", styles)
        self.assertIn(".copy-btn.active", styles)
        self.assertIn(".code-block pre code", styles)
        self.assertIn(".code-block .code-line .code-text", styles)
        self.assertIn(".code-block .code-indent-box", styles)
        self.assertIn("--indent-safe:", styles)
        self.assertIn('.code-block:not(.no-wrap) .code-line[data-indented="1"]', styles)
        self.assertIn("color: var(--code-block-text);", styles)
        self.assertIn("box-decoration-break: clone;", styles)
        for tok in (".tok-kw", ".tok-step", ".tok-str", ".tok-comment", ".tok-num", ".tok-const", ".tok-type", ".tok-fn", ".tok-tag", ".tok-attr", ".tok-var", ".tok-op"):
            self.assertIn(tok, styles)
        self.assertIn(".code-block .tok-diff-add, .code-block .tok-diff-del", styles)
        self.assertIn(".code-block:not(.no-wrap) pre", styles)
        self.assertIn(".code-block:not(.no-wrap) .code-line", styles)
        self.assertIn(".code-block.no-wrap pre", styles)
        self.assertIn(".code-block.no-wrap .code-line", styles)
        self.assertIn("white-space: pre-wrap;", styles)
        self.assertIn("white-space: pre;", styles)

    def test_document_template_contains_code_wrap_scripts(self):
        """Verifica que document.html contenga medición de sangría, copia manual íntegra y controladores JS sin saltos extra."""
        template = md_engine.get_html_doc_template()
        self.assertIn("function measureLeadingIndentCols(text, tabSize)", template)
        self.assertIn("function isolateMixedIndentBox(container, totalCols)", template)
        self.assertIn("function extractSelectedCodeLines(pre, range)", template)
        self.assertIn("function toggleCodeWrap(btn)", template)
        self.assertIn("function initCodeBlocks()", template)
        init_section = template.split("function initCodeBlocks()")[1].split("function toggleCodeWrap(btn)")[0]
        self.assertIn('<span class="code-line"><span class="code-text">', init_section)
        self.assertIn(").join('')", init_section)
        self.assertNotIn(").join('\\n')", init_section)
        self.assertIn("--indent-cols", init_section)
        self.assertIn("data-indented", init_section)
        self.assertIn("addEventListener('copy'", init_section)
        self.assertIn("codeBlock.querySelectorAll('.code-line')", template)
        self.assertIn("l.textContent", template)

    def test_converted_document_preserves_clean_code_and_features(self):
        """Verifica la generación completa de un documento HTML con código largo."""
        with safe_temp_dir(prefix="md2html_code_") as tmp_dir:
            md = (
                "# Documento de Prueba\n\n"
                "```powershell\n"
                "Get-ChildItem -Path 'C:\\Test' -Recurse | Where-Object { $_.Length -gt 100 }\n"
                "```\n"
            )
            res = md_engine.convert_and_update_library(md, tmp_dir, "Test Wrap")
            self.assertTrue(res["success"])
            html_content = Path(res["file_path"]).read_text(encoding="utf-8")

            self.assertIn("wrap-btn active", html_content)
            self.assertIn("toggleCodeWrap", html_content)
            self.assertIn("initCodeBlocks", html_content)
            self.assertIn("measureLeadingIndentCols", html_content)
            self.assertIn("extractSelectedCodeLines", html_content)
            self.assertIn("--wrap-icon", html_content)
            self.assertIn("--guide-color", html_content)

    def test_converted_document_preserves_tabs_and_indented_if_blocks_for_hanging_wrap(self):
        """Verifica que un bloque Groovy indentado con tabs compile sin errores y conserve su sangría exacta para wrap y copia."""
        with safe_temp_dir(prefix="md2html_code_") as tmp_dir:
            md = (
                "# Prueba Sangria Colgante\n\n"
                "```groovy\n"
                'if (normalized == "with observations") {\n'
                '\t\tKeywordUtil.markFailedAndStop("Unsupported observation group condition: " + groupCondition)\n'
                "\n"
                "\t\treturn\n"
                "}\n"
                "```\n"
            )
            res = md_engine.convert_and_update_library(md, tmp_dir, "Test Hanging Wrap")
            self.assertTrue(res["success"])
            html_content = Path(res["file_path"]).read_text(encoding="utf-8")

            m = re.search(r"<pre><code>([\s\S]*?)</code></pre>", html_content)
            self.assertIsNotNone(m)
            plain_code = re.sub(r"<[^>]+>", "", m.group(1))
            self.assertIn('\t\tKeywordUtil.markFailedAndStop', plain_code)
            self.assertIn('\n\n\t\treturn\n', plain_code)
            self.assertIn("--indent-safe:", html_content)
            self.assertIn("overflow-wrap: anywhere;", html_content)


class TestBugfixRegressions202611(unittest.TestCase):
    """Pruebas de regresión para saltos de línea en párrafos, guiones bajos en nombres de archivo y enlaces en TOC."""

    def test_paragraph_single_newlines_preserved_and_filenames_not_italicized(self):
        """Regression test for Bug 2 (`_ error.md`): preserve line breaks and keep `scenario_34.md` intact."""
        md = (
            "Analyzed SKILL.md:L1-98\n"
            "Analyzed AGENTS.md:L1-158\n"
            "Analyzed scenario_34.md:L1-250\n"
            "Ran listar secciones en scenario_34.md\n"
            "Ran listar pasos en scenario_34.md\n"
            "Analyzed scenario_34.md:L288-1087\n\n"
            "Los escenarios **34 y 35** están consolidados en [Coaching.feature](file:///C:/repo/Coaching.feature#L508-L541)."
        )
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]

        self.assertNotIn("<em>", body)
        self.assertNotIn("</em>", body)
        self.assertIn(
            "<p>Analyzed SKILL.md:L1-98<br>"
            "Analyzed AGENTS.md:L1-158<br>"
            "Analyzed scenario_34.md:L1-250<br>"
            "Ran listar secciones en scenario_34.md<br>"
            "Ran listar pasos en scenario_34.md<br>"
            "Analyzed scenario_34.md:L288-1087</p>",
            body,
        )
        self.assertIn(
            '<p>Los escenarios <strong>34 y 35</strong> están consolidados en '
            '<span class="local-link local-link-file" tabindex="0" role="button" aria-haspopup="dialog" '
            'data-local-kind="file" '
            'data-local-href="file:///C:/repo/Coaching.feature#L508-L541" '
            r'data-local-path="C:\repo\Coaching.feature#L508-L541" '
            r'data-local-copy="C:\repo\Coaching.feature">Coaching.feature</span>.</p>',
            body,
        )

    def test_toc_strips_markdown_links_and_generates_clean_heading_slugs(self):
        """Regression test for Bug 3 (`índice con links.md`): TOC entries and heading IDs must strip link targets."""
        md = (
            "## Precondiciones de sesión y navegación (Pasos 1–2)\n\n"
            "## Desglose técnico paso a paso\n\n"
            "### Paso 3: Abrir el formulario de observación ([L512](file:///C:/Users/FranciscoGutierrezLo/Rebus/qa/Include/features/Labor/LaborHub/Coaching.feature#L512))\n\n"
            "Texto de paso 3.\n\n"
            "### Paso 4: Revisar [Guía Externa](https://example.com/docs) y `<app-form>`\n\n"
            "Texto de paso 4.\n"
        )
        parsed = md_engine.parse_markdown(md)
        toc = parsed["toc"]
        body = parsed["body"]

        # TOC must show clean visible link text without raw Markdown syntax or file:/// URLs
        self.assertIn(
            '<a href="#paso-3-abrir-el-formulario-de-observacion-l512" class="ui-text" data-ui-text="Paso 3: Abrir el formulario de observación (L512)"></a>',
            toc,
        )
        self.assertIn(
            '<a href="#paso-4-revisar-guia-externa-y-app-form" class="ui-text" data-ui-text="Paso 4: Revisar Guía Externa y &lt;app-form&gt;"></a>',
            toc,
        )
        self.assertNotIn("file:///", toc)
        self.assertNotIn("[L512]", toc)
        self.assertNotIn("https://example.com", toc)

        # Heading anchors in body must match clean TOC slugs and wrap local link with popover metadata
        self.assertIn(
            '<h3 id="paso-3-abrir-el-formulario-de-observacion-l512">Paso 3: Abrir el formulario de observación ('
            '<span class="local-link local-link-file" tabindex="0" role="button" aria-haspopup="dialog" '
            'data-local-kind="file" '
            'data-local-href="file:///C:/Users/FranciscoGutierrezLo/Rebus/qa/Include/features/Labor/LaborHub/Coaching.feature#L512" '
            r'data-local-path="C:\Users\FranciscoGutierrezLo\Rebus\qa\Include\features\Labor\LaborHub\Coaching.feature#L512" '
            r'data-local-copy="C:\Users\FranciscoGutierrezLo\Rebus\qa\Include\features\Labor\LaborHub\Coaching.feature">'
            'L512</span>)</h3>',
            body,
        )
        self.assertIn(
            '<h3 id="paso-4-revisar-guia-externa-y-app-form">Paso 4: Revisar <a href="https://example.com/docs" target="_blank" rel="noopener noreferrer">Guía Externa</a> y <code>&lt;app-form&gt;</code></h3>',
            body,
        )
        self.assertNotIn("filecusers", body)


class _SilentZoneTextInspector:
    """Walks HTML elements and records non-whitespace DOM text nodes per tracked zone."""

    def __init__(self, include_code_pre: bool = False):
        from html.parser import HTMLParser

        outer = self
        self.zone_texts = {
            "top-nav-bar": [],
            "header-meta": [],
            "toc-rail": [],
            "toc-minimap": [],
            "code-header": [],
            "mermaid-header": [],
            "mermaid-loading": [],
            "table-header": [],
            "footer": [],
            "code-pre": [],
            "main-prose": [],
            "h1": [],
        }
        self.zone_aria_hidden = {}
        self._stack = []

        class _Parser(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attr_map = dict(attrs)
                cls_list = (attr_map.get("class") or "").split()
                matched = []
                for z in (
                    "top-nav-bar",
                    "header-meta",
                    "toc-rail",
                    "toc-minimap",
                    "code-header",
                    "mermaid-header",
                    "mermaid-loading",
                    "table-header",
                ):
                    if z in cls_list:
                        matched.append(z)
                        outer.zone_aria_hidden[z] = attr_map.get("aria-hidden")
                if tag == "footer":
                    matched.append("footer")
                    outer.zone_aria_hidden["footer"] = attr_map.get("aria-hidden")
                if tag == "pre" and include_code_pre:
                    # Only track <pre> inside .code-block (not .mermaid-source)
                    if any("code-block" in s[2] for s in outer._stack) and not any(
                        "mermaid-source" in s[2] for s in outer._stack
                    ):
                        matched.append("code-pre")
                        outer.zone_aria_hidden["code-pre"] = attr_map.get("aria-hidden")
                if tag == "h1":
                    matched.append("h1")
                if tag == "p" and any(s[0] == "main" for s in outer._stack):
                    matched.append("main-prose")
                outer._stack.append((tag, matched, cls_list))

            def handle_endtag(self, tag):
                for idx in range(len(outer._stack) - 1, -1, -1):
                    if outer._stack[idx][0] == tag:
                        del outer._stack[idx:]
                        break

            def handle_data(self, data):
                if not data or not data.strip():
                    return
                for _tag, zones, _cls in outer._stack:
                    for z in zones:
                        outer.zone_texts[z].append(data.strip())

        self._parser = _Parser(convert_charrefs=True)

    def feed(self, html_str: str) -> None:
        self._parser.feed(html_str)
        self._parser.close()


class TestReadAloudSilence(IsolatedEnvironmentTestCase):
    """Verifica que todos los controles de UI y metadatos queden mudos para Edge Leer en voz alta."""

    def test_all_ui_chrome_and_metadata_have_zero_dom_text_nodes(self):
        md = (
            "# Título Principal del Documento\n\n"
            "Párrafo inicial con `código inline` importante.\n\n"
            "## Sección Uno\n\n"
            "Texto de la sección uno.\n\n"
            "```python\n"
            "def saludar(nombre):\n"
            "\treturn f\"Hola {nombre}\"\n"
            "```\n\n"
            "## Sección Dos\n\n"
            "```mermaid\n"
            "graph TD\n"
            "  A --> B\n"
            "```\n\n"
            "### Subsección Final\n\n"
            "| Opción | Detalle |\n"
            "| --- | --- |\n"
            "| B1 | Con `código` |\n\n"
            "Párrafo final legible.\n"
        )
        res = md_engine.convert_and_update_library(
            md, str(self.test_root), read_code_aloud=False
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        inspector = _SilentZoneTextInspector(include_code_pre=True)
        inspector.feed(html_out)

        for zone in (
            "top-nav-bar",
            "header-meta",
            "toc-rail",
            "code-header",
            "mermaid-header",
            "mermaid-loading",
            "table-header",
            "footer",
            "code-pre",
        ):
            self.assertEqual(
                inspector.zone_texts[zone],
                [],
                f"La zona '{zone}' no debe tener nodos de texto DOM: {inspector.zone_texts[zone]}",
            )
            self.assertEqual(
                inspector.zone_aria_hidden.get(zone),
                "true",
                f"La zona '{zone}' debe incluir aria-hidden='true'",
            )

        # El título principal y los párrafos reales deben conservar sus nodos de texto DOM
        self.assertIn("Título Principal del Documento", " ".join(inspector.zone_texts["h1"]))
        prose = " ".join(inspector.zone_texts["main-prose"])
        self.assertIn("Párrafo inicial con", prose)
        self.assertIn("código inline", prose)
        self.assertIn("Párrafo final legible.", prose)

        # Botón de alternancia presente en barra superior cuando hay bloques de código
        self.assertIn('id="code-read-btn"', html_out)
        self.assertIn('data-ui-text="Código: Omitido"', html_out)

    def test_read_code_aloud_true_preserves_code_text_nodes_and_active_toggle(self):
        md = (
            "# Doc con Código Legible\n\n"
            "```python\n"
            "def suma(a, b):\n"
            "\treturn a + b\n"
            "```\n"
        )
        res = md_engine.convert_and_update_library(
            md, str(self.test_root), read_code_aloud=True
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        inspector = _SilentZoneTextInspector(include_code_pre=True)
        inspector.feed(html_out)

        self.assertEqual(inspector.zone_texts["code-header"], [])
        self.assertTrue(len(inspector.zone_texts["code-pre"]) > 0)
        self.assertIn("suma", " ".join(inspector.zone_texts["code-pre"]))
        self.assertIsNone(inspector.zone_aria_hidden.get("code-pre"))
        self.assertIn('class="doc-toggle-pill code-read-btn active"', html_out)
        self.assertIn('data-ui-text="Código: Legible"', html_out)

    def test_document_without_code_omits_code_read_toggle_button(self):
        md = "# Solo Prosa\n\nUn documento sin bloques de código cercados.\n"
        res = md_engine.convert_and_update_library(
            md, str(self.test_root), read_code_aloud=False
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn('id="code-read-btn"', html_out)

    def test_silent_attributes_escape_quotes_and_xss_safely(self):
        md = (
            '## Título con "comillas" & `<tag>`\n\n'
            '## Segundo "encabezado"\n\n'
            '## Tercero\n\n'
            '```py" onclick="alert(1)\n'
            'x = "hola"\n'
            '```\n\n'
            '```python\n'
            'x = "hola"\t# <script>alert(1)</script>\n'
            '```\n'
        )
        parsed = md_engine.parse_markdown(md, read_code_aloud=False)
        toc = parsed["toc"]
        body = parsed["body"]

        self.assertIn('data-ui-text="Título con &quot;comillas&quot; &amp; &lt;tag&gt;"', toc)
        self.assertIn('data-ui-text="PY&quot; ONCLICK=&quot;ALERT(1)"', body)
        self.assertNotIn("<script>", body)
        self.assertIn("&#9;", body)
        self.assertIn('class="tok-str ui-text"', body)

    def test_css_and_js_silence_primitives_present(self):
        styles = md_engine.COMMON_STYLES
        template = md_engine.HTML_DOC_TEMPLATE
        mermaid_js = md_engine.MERMAID_CLIENT_JS

        self.assertIn(".ui-text::after", styles)
        self.assertIn('content: attr(data-ui-text) / "";', styles)
        self.assertIn("user-select: none;", styles)
        self.assertIn("function getCodeLineText(lineEl)", template)
        self.assertIn("function setLineCodeReadability(container, makeReadable)", template)
        self.assertIn("function toggleCodeReadAloud()", template)
        self.assertIn("label.dataset.uiText = '✓ Copiado'", template)
        self.assertIn("label.dataset.uiText", mermaid_js)


class TestTocHierarchyAndCollapse(IsolatedEnvironmentTestCase):
    """Pruebas para jerarquía H1–H4 configurable, regla condicional de H1 y ocultado del TOC."""

    def test_default_toc_includes_h2_to_h4_and_omits_single_h1(self):
        md = (
            "# Título Principal\n\n"
            "## Sección Uno\n"
            "### Subsección 1.1\n"
            "#### Subtema 1.1.1\n"
            "##### Nivel Cinco\n"
        )
        parsed = md_engine.parse_markdown(md)
        toc = parsed["toc"]

        self.assertEqual(parsed["title_id"], "")
        self.assertNotIn("Título Principal", toc)
        self.assertIn('data-ui-text="Sección Uno"', toc)
        self.assertIn('<li class="toc-sub"><a href="#subseccion-11"', toc)
        self.assertIn('<li class="toc-sub toc-sub-2"><a href="#subtema-111"', toc)
        self.assertNotIn("Nivel Cinco", toc)

    def test_multiple_h1_includes_all_h1_including_header_title_and_sets_anchor(self):
        md = (
            "# Capítulo 1\n"
            "## Introducción\n"
            "# Capítulo 2\n"
            "## Desarrollo\n"
            "### Detalle\n"
            "#### Subtema\n"
        )
        res = md_engine.convert_and_update_library(md, str(self.test_root))
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        self.assertRegex(html_out, r'<h1 id="capitulo-1">Capítulo 1\s*</h1>')
        self.assertIn('<li><a href="#capitulo-1" class="ui-text" data-ui-text="Capítulo 1"></a></li>', html_out)
        self.assertIn('<li class="toc-sub"><a href="#introduccion"', html_out)
        self.assertIn('<li><a href="#capitulo-2" class="ui-text" data-ui-text="Capítulo 2"></a></li>', html_out)
        self.assertIn('<li class="toc-sub toc-sub-2"><a href="#detalle"', html_out)
        self.assertIn('<li class="toc-sub toc-sub-3"><a href="#subtema"', html_out)

    def test_custom_title_preserves_single_body_h1_in_toc(self):
        md = "# Bloque Único\n## Detalle A\n### Detalle B\n"
        parsed = md_engine.parse_markdown(md, custom_title="Reporte Custom")
        self.assertEqual(parsed["title"], "Reporte Custom")
        self.assertEqual(parsed["title_id"], "")
        self.assertIn('<li><a href="#bloque-unico" class="ui-text" data-ui-text="Bloque Único"></a></li>', parsed["toc"])
        self.assertIn('<li class="toc-sub"><a href="#detalle-a"', parsed["toc"])
        self.assertIn('<li class="toc-sub toc-sub-2"><a href="#detalle-b"', parsed["toc"])

    def test_configurable_toc_max_level_and_normalization(self):
        md = "## Tema Alpha\n### Sub Beta\n#### Subtema Gamma\n##### Nivel Delta\n###### Nivel Epsilon\n"
        parsed_3 = md_engine.parse_markdown(md, toc_max_level=3)
        self.assertEqual(parsed_3["toc"], "")  # solo 2 encabezados <= H3

        md_3_valid = "## Tema Alpha\n### Sub Beta\n### Sub Beta 2\n#### Subtema Gamma\n"
        parsed_3_valid = md_engine.parse_markdown(md_3_valid, toc_max_level=3)
        self.assertIn('data-ui-text="Sub Beta 2"', parsed_3_valid["toc"])
        self.assertNotIn('data-ui-text="Subtema Gamma"', parsed_3_valid["toc"])

        parsed_6 = md_engine.parse_markdown(md, toc_max_level=6)
        self.assertIn('data-ui-text="Subtema Gamma"', parsed_6["toc"])
        self.assertIn('data-ui-text="Nivel Delta"', parsed_6["toc"])
        self.assertIn('data-ui-text="Nivel Epsilon"', parsed_6["toc"])
        self.assertIn("toc-sub-4", parsed_6["toc"])

        self.assertEqual(md_engine.normalize_toc_max_level(True), 4)
        self.assertEqual(md_engine.normalize_toc_max_level("bad"), 4)
        self.assertEqual(md_engine.normalize_toc_max_level(0), 1)
        self.assertEqual(md_engine.normalize_toc_max_level(99), 6)

    def test_duplicate_headings_receive_unique_slugs(self):
        md = "## Resumen\nTexto 1\n## Resumen\nTexto 2\n### Detalle\n"
        parsed = md_engine.parse_markdown(md)
        self.assertIn('<h2 id="resumen">Resumen</h2>', parsed["body"])
        self.assertIn('<h2 id="resumen-2">Resumen</h2>', parsed["body"])
        self.assertIn('href="#resumen"', parsed["toc"])
        self.assertIn('href="#resumen-2"', parsed["toc"])

    def test_toc_hide_and_topbar_restore_controls_remain_read_aloud_silent(self):
        md_with_toc = (
            "# Título\n\n"
            "## Sección 1\n\nTexto uno.\n\n"
            "### Subsección\n\nTexto dos.\n\n"
            "#### Subtema\n\nTexto tres.\n"
        )
        res = md_engine.convert_and_update_library(md_with_toc, str(self.test_root))
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        self.assertIn('class="toc-hide-btn"', html_out)
        self.assertIn("toggleTocVisibility(false, event)", html_out)
        self.assertIn('id="toc-toggle-btn"', html_out)
        self.assertIn('data-ui-text="Índice"', html_out)
        self.assertIn("function toggleTocVisibility(forceVisible, event)", html_out)
        self.assertIn("html.toc-hidden .toc-rail", html_out)

        inspector = _SilentZoneTextInspector()
        inspector.feed(html_out)
        self.assertEqual(inspector.zone_texts["top-nav-bar"], [])
        self.assertEqual(inspector.zone_texts["toc-rail"], [])
        self.assertEqual(inspector.zone_aria_hidden.get("top-nav-bar"), "true")
        self.assertEqual(inspector.zone_aria_hidden.get("toc-rail"), "true")

        # Documento sin TOC omite el botón de índice en la barra superior
        res_no_toc = md_engine.convert_and_update_library("# Solo título\n\nPárrafo.", str(self.test_root))
        html_no_toc = Path(res_no_toc["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn('id="toc-toggle-btn"', html_no_toc)

    def test_toc_specificity_fix_and_ancestor_highlight_rules(self):
        styles = md_engine.get_common_styles()
        template = md_engine.get_html_doc_template()

        self.assertNotIn(".toc-nav li:not(.toc-sub) > a", styles)
        self.assertIn(".toc-nav ul li > a.active-ancestor", styles)
        self.assertIn(".toc-nav ul li > a.active", styles)
        self.assertIn("--toc-active-bg", styles)
        self.assertIn("--toc-ancestor-bg", styles)
        self.assertIn("active-ancestor", template)
        self.assertIn("targets[i].level < minLevel", template)

    def test_font_size_and_wide_mode_controls_and_toc_hidden_expansion(self):
        self.assertEqual(md_engine.normalize_font_size("XS"), "xs")
        self.assertEqual(md_engine.normalize_font_size("chico"), "sm")
        self.assertEqual(md_engine.normalize_font_size("mediano"), "md")
        self.assertEqual(md_engine.normalize_font_size("grande"), "lg")
        self.assertEqual(md_engine.normalize_font_size("XL"), "xl")
        self.assertEqual(md_engine.normalize_font_size("invalid"), "md")
        self.assertEqual(md_engine.normalize_font_size(True), "md")
        self.assertEqual(md_engine.normalize_font_size(None), "md")

        styles = md_engine.get_common_styles()
        self.assertIn("html.toc-hidden .container.doc-grid:has(.toc-rail)", styles)
        hidden_rule = styles.split("html.toc-hidden .container.doc-grid:has(.toc-rail)")[1].split("}")[0]
        self.assertIn("max-width: 1080px;", hidden_rule)
        self.assertIn("html.wide-mode .container.doc-grid:has(.toc-rail)", styles)
        self.assertIn('html[data-font-size="xs"]', styles)
        self.assertIn('html[data-font-size="xl"]', styles)

        md = "# Título\n\n## Sección 1\n\n### Subsección 1.1\n\n#### Detalle\n\nTexto.\n"
        res = md_engine.convert_and_update_library(
            md,
            str(self.test_root),
            output_font_size="lg",
            wide_mode=True,
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        self.assertIn('class="wide-mode"', html_out)
        self.assertIn('data-font-size="lg"', html_out)
        self.assertIn('data-default-font-size="lg"', html_out)
        self.assertIn('data-default-wide="true"', html_out)
        self.assertIn('id="wide-mode-btn"', html_out)
        self.assertIn('id="doc-settings-btn"', html_out)
        self.assertIn('id="doc-settings-menu"', html_out)
        self.assertIn('id="font-size-control"', html_out)
        self.assertNotIn('id="doc-settings-code"', html_out)
        self.assertIn('data-ui-text="Texto: L"', html_out)
        self.assertIn('data-ui-text="Ancho"', html_out)
        self.assertLess(Path(res["file_path"]).stat().st_size, 50000)

        inspector = _SilentZoneTextInspector()
        inspector.feed(html_out)
        self.assertEqual(inspector.zone_texts["top-nav-bar"], [])
        self.assertEqual(inspector.zone_texts["toc-rail"], [])
        self.assertEqual(inspector.zone_aria_hidden.get("top-nav-bar"), "true")

    def test_toc_collapsed_minimap_hover_and_conditional_mermaid_css(self):
        md = (
            "# Título Principal\n\n"
            "## Sección Uno\n\nTexto uno.\n\n"
            "### Subsección 1.1\n\nTexto dos.\n\n"
            "#### Detalle 1.1.1\n\nTexto tres.\n"
        )
        # Caso 1: toc_collapsed=True sin wide_mode
        res = md_engine.convert_and_update_library(
            md, str(self.test_root), toc_collapsed=True
        )
        html_path = Path(res["file_path"])
        html_out = html_path.read_text(encoding="utf-8")

        self.assertIn('<html lang="es" class="toc-hidden"', html_out)
        self.assertIn('data-default-toc-hidden="true"', html_out)
        self.assertIn('class="theme-toggle-btn toc-toggle-btn" id="toc-toggle-btn"', html_out)
        self.assertIn('aria-pressed="false"', html_out)
        self.assertIn('class="toc-minimap" id="toc-minimap"', html_out)
        self.assertIn('class="toc-pin-btn"', html_out)
        self.assertIn("toc-floating-open", html_out)
        self.assertIn("initTocFloatingHover", html_out)
        # Zero-Bloatware: Mermaid CSS NO se inyecta si no hay diagramas Mermaid
        self.assertNotIn(".mermaid-export-menu", html_out)
        self.assertLess(html_path.stat().st_size, 50000)

        inspector = _SilentZoneTextInspector()
        inspector.feed(html_out)
        self.assertEqual(inspector.zone_texts["toc-rail"], [])
        self.assertEqual(inspector.zone_texts["toc-minimap"], [])
        self.assertEqual(inspector.zone_aria_hidden.get("toc-rail"), "true")
        self.assertEqual(inspector.zone_aria_hidden.get("toc-minimap"), "true")

        # Caso 2: toc_collapsed=True + wide_mode=True
        res_both = md_engine.convert_and_update_library(
            md,
            str(self.test_root),
            custom_title="Ancho y Comprimido",
            wide_mode=True,
            toc_collapsed=True,
        )
        html_both = Path(res_both["file_path"]).read_text(encoding="utf-8")
        self.assertIn('class="wide-mode toc-hidden"', html_both)

        # Caso 3: toc_collapsed=True en documento sin TOC (< 3 encabezados)
        res_no_toc = md_engine.convert_and_update_library(
            "# Solo Título\n\nPárrafo corto.",
            str(self.test_root),
            toc_collapsed=True,
        )
        html_no_toc = Path(res_no_toc["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn('class="toc-hidden"', html_no_toc)
        self.assertIn('data-default-toc-hidden="false"', html_no_toc)
        self.assertNotIn('id="toc-minimap"', html_no_toc)

        # Caso 4: documento CON Mermaid sí inyecta mermaid.css
        res_m = md_engine.convert_and_update_library(
            "# Con Diagrama\n\n```mermaid\ngraph TD\n  A-->B\n```\n",
            str(self.test_root),
        )
        html_m = Path(res_m["file_path"]).read_text(encoding="utf-8")
        self.assertIn(".mermaid-export-menu", html_m)


class TestTableInteractiveFeatures(IsolatedEnvironmentTestCase):
    """Tests for interactive table wrapper, raw Markdown/LaTeX metadata, Zero-Bloatware injection, and defaults."""

    def test_has_table_flag_across_table_types_and_plain_doc(self):
        self.assertFalse(md_engine.parse_markdown("# Solo texto\n\nSin tablas.")["has_table"])
        self.assertTrue(
            md_engine.parse_markdown("| A | B |\n| --- | --- |\n| 1 | 2 |")["has_table"]
        )
        self.assertTrue(
            md_engine.parse_markdown("| A | B |\n| 1 | 2 |")["has_table"]
        )
        self.assertTrue(
            md_engine.parse_markdown("A\tB\n1\t2")["has_table"]
        )

    def test_zero_bloatware_conditional_injection_and_table_only_styles(self):
        res_plain = md_engine.convert_and_update_library(
            "# Sin Tablas\n\nSolo prosa sencilla.\n",
            str(self.test_root),
            custom_title="Sin Tablas",
        )
        html_plain = Path(res_plain["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn(".table-copy-menu", html_plain)
        self.assertNotIn("function setTableView", html_plain)
        self.assertNotIn("function copyTableAs", html_plain)
        self.assertLess(Path(res_plain["file_path"]).stat().st_size, 50000)

        res_table = md_engine.convert_and_update_library(
            (
                "# Solo Tabla\n\n"
                "| Opción | Cómo funciona | Pros | Contras |\n"
                "| --- | --- | --- | --- |\n"
                "| B1 | Arranque con `pythonw.exe` | Cero código | Choca con VPN |\n"
                "| B2 | Grace period 45–60 s | Sin falsas alarmas | ~1 min delay |\n"
            ),
            str(self.test_root),
            custom_title="Solo Tabla",
        )
        table_path = Path(res_table["file_path"])
        html_table = table_path.read_text(encoding="utf-8")
        self.assertIn(".table-copy-menu", html_table)
        self.assertIn(".table-action-btn", html_table)
        self.assertIn("function setTableView", html_table)
        self.assertIn("function copyTableAs", html_table)
        # Table-only document must NOT pull code.css or mermaid.css
        self.assertNotIn(".code-indent-box", html_table)
        self.assertNotIn(".mermaid-export-menu", html_table)
        self.assertLess(table_path.stat().st_size, 100000)

    def test_table_block_structure_controls_and_raw_markdown_math_preservation(self):
        import html as html_lib
        import json

        md = (
            "| Opción | Fórmula | Enlace | Nota |\n"
            "| :--- | :---: | ---: | --- |\n"
            "| **B1** (`pythonw.exe`) | $x^2 + y^2$ | [Docs](https://example.com) | A \\| B |\n"
        )
        parsed = md_engine.parse_markdown(md)
        body = parsed["body"]

        self.assertIn('<div class="table-block" id="table-1" data-table-id="table-1"', body)
        self.assertIn('<div class="table-header" aria-hidden="true">', body)
        self.assertIn('<div class="table-container">', body)
        self.assertIn('<div class="table-list-view" id="table-list-table-1" hidden aria-hidden="true"></div>', body)
        self.assertIn("setTableView('table-1', 'table')", body)
        self.assertIn("setTableView('table-1', 'list')", body)
        self.assertIn("toggleTableListHeaders('table-1')", body)
        self.assertIn("toggleTableListStyle('table-1')", body)
        self.assertIn("copyTableAs('table-1', 'markdown')", body)
        self.assertIn("copyTableAs('table-1', 'excel')", body)
        self.assertIn("copyTableAs('table-1', 'notion')", body)
        self.assertIn("copyTableAs('table-1', 'list')", body)

        m = re.search(r'data-raw-table="([^"]+)"', body)
        self.assertIsNotNone(m)
        raw_data = json.loads(html_lib.unescape(m.group(1)))
        self.assertEqual(raw_data["headers"], ["Opción", "Fórmula", "Enlace", "Nota"])
        self.assertEqual(raw_data["alignments"], ["left", "center", "right", ""])
        self.assertEqual(
            raw_data["rows"][0],
            ["**B1** (`pythonw.exe`)", "$x^2 + y^2$", "[Docs](https://example.com)", "A | B"],
        )
        # Ensure math_ctx.restore_html() did NOT leak HTML spans into data-raw-table
        self.assertNotIn("math-inline", m.group(1))
        self.assertIn('<span class="math-inline">$x^2 + y^2$</span>', body)

    def test_table_view_normalization_and_html_default_attributes(self):
        self.assertEqual(md_engine.normalize_table_view("Lista"), "list")
        self.assertEqual(md_engine.normalize_table_view("LIST"), "list")
        self.assertEqual(md_engine.normalize_table_view("tabla"), "table")
        self.assertEqual(md_engine.normalize_table_view("invalid"), "table")
        self.assertEqual(md_engine.normalize_table_view(True), "table")
        self.assertEqual(md_engine.normalize_table_view(None), "table")

        res = md_engine.convert_and_update_library(
            "# Doc Lista\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
            str(self.test_root),
            table_default_view="list",
            table_list_show_headers=False,
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")
        self.assertIn('data-default-table-view="list"', html_out)
        self.assertIn('data-default-table-list-headers="false"', html_out)


class TestGlobalControlsAndBlockSync(IsolatedEnvironmentTestCase):
    """Tests for block counters, global settings popover sections, sync buttons, and Read Aloud silence."""

    def test_parse_markdown_returns_accurate_block_counts(self):
        md = (
            "# Reporte\n\n"
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "| C | D |\n| --- | --- |\n| 3 | 4 |\n\n"
            "```python\nprint(1)\n```\n\n"
            "```bash\necho ok\n```\n\n"
            "```js\nconsole.log(2)\n```\n\n"
            "```mermaid\ngraph TD\n  A-->B\n```\n"
        )
        parsed = md_engine.parse_markdown(md)
        self.assertEqual(parsed["table_count"], 2)
        self.assertEqual(parsed["code_count"], 3)
        self.assertEqual(parsed["mermaid_count"], 1)

    def test_plain_doc_omits_block_settings_and_code_sync_script(self):
        res = md_engine.convert_and_update_library(
            "# Solo Prosa\n\nUn documento sencillo sin bloques especiales.\n",
            str(self.test_root),
            custom_title="Solo Prosa Sync",
        )
        out_path = Path(res["file_path"])
        html_out = out_path.read_text(encoding="utf-8")
        self.assertNotIn('id="doc-settings-tables"', html_out)
        self.assertNotIn('id="doc-settings-code"', html_out)
        self.assertNotIn('id="doc-settings-mermaid"', html_out)
        self.assertNotIn("function toggleAllCodeWrap", html_out)
        self.assertNotIn("function setAllTablesView", html_out)
        self.assertNotIn("function toggleAllMermaidFit", html_out)
        self.assertLess(out_path.stat().st_size, 50000)

    def test_full_doc_renders_all_global_sections_sync_buttons_and_stays_silent(self):
        md = (
            "# Documento Completo\n\n"
            "| Opción | Pros |\n| --- | --- |\n| B1 | Simple |\n\n"
            "| Opción | Contras |\n| --- | --- |\n| B2 | Delay |\n\n"
            "```python\ndef f():\n\treturn 42\n```\n\n"
            "```mermaid\ngraph TD\n  A-->B\n```\n"
        )
        res = md_engine.convert_and_update_library(
            md,
            str(self.test_root),
            read_code_aloud=False,
            table_default_view="list",
            table_list_show_headers=False,
            table_list_style="ol",
            elements_sync_default=False,
            code_wrap_default=False,
            mermaid_show_source_default=True,
            mermaid_fit_default=False,
        )
        html_out = Path(res["file_path"]).read_text(encoding="utf-8")

        # Global settings sections
        self.assertIn('id="doc-settings-tables"', html_out)
        self.assertIn('data-ui-text="Tablas (2)"', html_out)
        self.assertIn('id="doc-settings-code"', html_out)
        self.assertIn('data-ui-text="Código (1)"', html_out)
        self.assertIn('id="doc-settings-mermaid"', html_out)
        self.assertIn('data-ui-text="Diagramas (1)"', html_out)

        # Child sync and Mermaid fit buttons
        self.assertIn('class="table-action-btn table-sync-btn active"', html_out)
        self.assertIn('class="copy-btn sync-btn active" onclick="toggleCodeSync(this)"', html_out)
        self.assertIn("toggleMermaidSync('mermaid-1')", html_out)
        self.assertIn("toggleMermaidFit('mermaid-1', this)", html_out)

        # Default attributes on <html>
        self.assertIn('data-default-elements-sync="false"', html_out)
        self.assertIn('data-default-table-list-style="ol"', html_out)
        self.assertIn('data-default-code-wrap="false"', html_out)
        self.assertIn('data-default-mermaid-show-source="true"', html_out)
        self.assertIn('data-default-mermaid-fit="false"', html_out)

        # Sync JS injected
        self.assertIn("function toggleAllCodeWrap", html_out)
        self.assertIn("function setAllTablesView", html_out)
        self.assertIn("function toggleAllMermaidFit", html_out)

        # Zero DOM text nodes in all silent chrome zones
        inspector = _SilentZoneTextInspector(include_code_pre=True)
        inspector.feed(html_out)
        for zone in ("top-nav-bar", "table-header", "code-header", "mermaid-header"):
            self.assertEqual(
                inspector.zone_texts[zone],
                [],
                f"La zona '{zone}' no debe tener nodos de texto DOM: {inspector.zone_texts[zone]}",
            )
            self.assertEqual(inspector.zone_aria_hidden.get(zone), "true")

    def test_normalize_table_list_style(self):
        self.assertEqual(md_engine.normalize_table_list_style("ol"), "ol")
        self.assertEqual(md_engine.normalize_table_list_style("Numerada"), "ol")
        self.assertEqual(md_engine.normalize_table_list_style("numbered"), "ol")
        self.assertEqual(md_engine.normalize_table_list_style("viñetas"), "ul")
        self.assertEqual(md_engine.normalize_table_list_style("invalid"), "ul")
        self.assertEqual(md_engine.normalize_table_list_style(True), "ul")
        self.assertEqual(md_engine.normalize_table_list_style(None), "ul")


class TestLocalLinksAndPopover(IsolatedEnvironmentTestCase):
    """Test local file links, relative paths, app deep links, autolinks, and Zero-Bloatware injection."""

    def test_relative_folders_extensionless_line_refs_and_sibling_html(self):
        for text, expected_href in (
            ("[Comp](./src/components)", "./src/components"),
            ("[Make](Makefile)", "Makefile"),
            ("[Readme](../README.md)", "../README.md"),
            ("[Linea](src/app.py:42)", "src/app.py:42"),
            ("[Guia](./otra-guia.html)", "./otra-guia.html"),
            ("[IndexV2](./index-v2.html)", "./index-v2.html"),
        ):
            res = md_engine.inline_formatting(text)
            self.assertIn('class="local-link local-link-relative"', res)
            self.assertIn('data-local-kind="relative"', res)
            self.assertIn(f'data-local-href="{expected_href}"', res)
            self.assertNotIn("<a ", res)

        # Catalog navigation links stay direct <a>
        self.assertIn('<a href="./index.html">Catálogo</a>', md_engine.inline_formatting("[Catálogo](./index.html)"))
        self.assertIn('<a href="./latest.html">Reciente</a>', md_engine.inline_formatting("[Reciente](./latest.html)"))
        self.assertIn('<a href="index.html">Catálogo</a>', md_engine.inline_formatting("[Catálogo](index.html)"))

    def test_app_deep_links_use_app_popover_metadata(self):
        for label, uri in (
            ("VS Code", "vscode://file/C:/repo/a.py"),
            ("Obsidian", "obsidian://open?vault=notes"),
            ("Slack", "slack://channel?team=T1&id=C1"),
            ("Chat", "conversation://abc-123"),
        ):
            res = md_engine.inline_formatting(f"[{label}]({uri})")
            self.assertIn('class="local-link local-link-app"', res)
            self.assertIn('data-local-kind="app"', res)
            self.assertIn(f'data-local-href="{uri.replace("&", "&amp;")}"', res)
            self.assertIn(f">{label}</span>", res)

    def test_tel_and_sms_are_direct_links_without_target_blank(self):
        tel_res = md_engine.inline_formatting("[Llamar](tel:+525512345678)")
        sms_res = md_engine.inline_formatting("[SMS](sms:+525512345678)")
        self.assertEqual(tel_res, '<a href="tel:+525512345678">Llamar</a>')
        self.assertEqual(sms_res, '<a href="sms:+525512345678">SMS</a>')

    def test_angle_bracket_windows_path_with_spaces_and_title(self):
        res = md_engine.inline_formatting(r'[Mi Doc](<C:\Mis Docs\manual v2.pdf> "Ver guía")')
        self.assertIn('class="local-link local-link-file"', res)
        self.assertIn('data-local-href="file:///C:/Mis%20Docs/manual%20v2.pdf"', res)
        self.assertIn(r'data-local-path="C:\Mis Docs\manual v2.pdf"', res)
        self.assertIn(r'data-local-copy="C:\Mis Docs\manual v2.pdf"', res)
        self.assertIn('data-local-title="Ver guía"', res)
        self.assertIn(">Mi Doc</span>", res)

    def test_file_autolink_rendered_as_local_link_and_cleaned_for_toc(self):
        res = md_engine.inline_formatting("Ver <file:///C:/repo/nota.txt> ahora")
        self.assertIn('class="local-link local-link-file"', res)
        self.assertIn('data-local-href="file:///C:/repo/nota.txt"', res)
        self.assertIn(">file:///C:/repo/nota.txt</span>", res)
        self.assertEqual(
            md_engine.clean_markdown_inline("Ver <file:///C:/repo/nota.txt> ahora"),
            "Ver file:///C:/repo/nota.txt ahora",
        )

    def test_inline_formatting_preserved_inside_local_links(self):
        code_link = md_engine.inline_formatting("[`app.py`](file:///C:/repo/app.py)")
        self.assertIn('<span class="local-link local-link-file"', code_link)
        self.assertIn("><code>app.py</code></span>", code_link)

        bold_link = md_engine.inline_formatting("[**README**](README.md)")
        self.assertIn('<span class="local-link local-link-relative"', bold_link)
        self.assertIn("><strong>README</strong></span>", bold_link)

    def test_windows_image_path_normalized_to_file_uri(self):
        res = md_engine.inline_formatting(r"![Arch](C:\imgs\arch diagram.png)")
        self.assertIn('src="file:///C:/imgs/arch%20diagram.png"', res)
        self.assertIn('alt="Arch"', res)

    def test_zero_bloatware_conditional_injection_and_read_aloud_silence(self):
        plain_parsed = md_engine.parse_markdown("# Sin Enlaces Locales\n\nVisita [Web](https://example.com).")
        self.assertFalse(plain_parsed["has_local_links"])
        plain_res = md_engine.convert_and_update_library(
            "# Sin Enlaces Locales\n\nVisita [Web](https://example.com).",
            str(self.test_root),
        )
        plain_html = Path(plain_res["file_path"]).read_text(encoding="utf-8")
        self.assertNotIn("local-link-popover", plain_html)
        self.assertNotIn(".local-link{", plain_html)

        md_local = (
            "# Con Enlace Local\n\n"
            "Revisa [Coaching.feature](file:///C:/repo/Coaching.feature#L508-L541) para más detalles.\n"
        )
        local_parsed = md_engine.parse_markdown(md_local)
        self.assertTrue(local_parsed["has_local_links"])
        local_res = md_engine.convert_and_update_library(md_local, str(self.test_root), read_code_aloud=False)
        local_html = Path(local_res["file_path"]).read_text(encoding="utf-8")
        self.assertIn("local-link-popover", local_html)
        self.assertIn(".local-link{", local_html)

        inspector = _SilentZoneTextInspector()
        inspector.feed(local_html)
        prose = " ".join(inspector.zone_texts["main-prose"])
        self.assertIn("Coaching.feature", prose)
        self.assertNotIn("Archivo local", prose)
        self.assertNotIn("es posible que el navegador", prose)
        self.assertNotIn("Copiar ruta", prose)


if __name__ == "__main__":
    unittest.main()

