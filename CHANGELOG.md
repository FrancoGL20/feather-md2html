# Changelog

Todos los cambios notables de **Markdown to HTML Desktop App** se documentan en este archivo siguiendo el formato [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y [Versionado Semántico (SemVer 2.0.0)](https://semver.org/lang/es/).

- **`MAJOR`** (`X+1.0.0`): cambios incompatibles (*breaking changes*), reescritura arquitectónica o cambio de contrato mayor.
- **`MINOR`** (`X.Y+1.0`): nuevas funcionalidades retrocompatibles, mejoras de UI/UX o nuevas opciones de configuración.
- **`PATCH`** (`X.Y.Z+1`): correcciones de bugs, estabilidad, empaquetado o parches de seguridad sin nuevas funcionalidades.

---

## [2.1.1] - 2026-12-24

### Added
- **Resaltado y popover interactivo para enlaces locales (`local_link.css`, `local_link_client.js`):**
  - Enlaces a archivos locales (`file:///...`, `C:\...`, `\\servidor\...`), rutas relativas (archivos, carpetas, referencias `:línea`/`#L...` y documentos `.html` hermanos) y deep links de aplicaciones (`vscode://`, `vscode-insiders://`, `cursor://`, `obsidian://`, `slack://`, `msteams://`, `ms-teams://`, `notion://`, `figma://`, `zoommtg://`, `ftp://`, `sftp://`, `conversation://`) se renderizan con resaltado discontinuo y un único popover flotante superior (`#local-link-popover`) con enlace accionable, botón *Copiar ruta*, aviso contextual, inyección condicional Zero-Bloatware (`has_local_links`) y silencio 100% para *Edge Leer en voz alta*.
  - Soporte para protocolos directos `tel:` y `sms:`, autolinks `<file://...>`, destinos CommonMark `<ruta con espacios>` y normalización de imágenes locales Windows/UNC a `file://`.
- **Transparencia y pruebas:**
  - Documento técnico de seguridad [IT_SECURITY_OVERVIEW.md](IT_SECURITY_OVERVIEW.md) y suite ampliada a **306 pruebas automatizadas**.

### Changed
- **Higiene corporativa EDR:**
  - Punto de entrada principal renombrado a `markdown_to_html_app.py` (con `app.py` como alias retrocompatible).
  - Notificaciones de bandeja entregadas en proceso vía `Shell_NotifyIconW` (cero `powershell.exe -EncodedCommand`).
  - Instalador nativo COM (`windows_installer.py` + `csc.exe`), retirando `install_shortcuts.ps1` y `launch.vbs`.

### Security
- Bloqueo explícito de esquemas peligrosos (`javascript:`, `vbscript:`, `data:`, `blob:` y esquemas desconocidos no permitidos) en enlaces e imágenes.
- Escape estricto `escape_attr()` aplicado a todos los atributos HTML de enlaces, rutas locales, títulos e imágenes.

### Fixed
- Limpieza de directorios temporales segura en Windows (`safe_temp_dir`) en la suite de pruebas para evitar errores intermitentes `PermissionError: [WinError 32]` causados por bloqueos transitorios de Explorer/antivirus sobre accesos directos `.lnk`.

---

## [2.1.0] - 2026-12-22

### Added
- **Tablas HTML interactivas (`table_client.js`, `table.css`):**
  - Menú **Copiar ▾** multi-formato con compatibilidad `file:///`: **Markdown (GFM)**, **Excel / Sheets (TSV)**, **Notion / Docs** (tabla HTML semántica limpia + respaldo GFM) y **Lista Markdown**.
  - Selector **Tabla | Lista** por tabla, preservando formato inline (`<code>`, `<strong>`, `<em>`, enlaces, badges y fórmulas MathJax SVG).
  - Controles contextuales en vista lista: **Títulos** (`Con títulos` / `Solo contenido`) y estilo (**`• Viñetas`** / **`1. Numerada`**).
  - Restauración `MathContext.restore_markdown()` para preservar fórmulas LaTeX crudas en metadatos `data-raw-table`.
- **Menú unificado `Configuración ▾` en documentos HTML y sincronización bidireccional:**
  - Barra superior derecha consolidada en solo **`Índice`** (si hay TOC), **`Configuración ▾`** y **`Tema`**.
  - Secciones condicionales Zero-Bloatware (`Tablas (N)`, `Código (N)`, `Diagramas (N)`) con controles globales de vista, títulos, estilo de lista, ajuste de línea (`Wrap`), lector en voz alta, visibilidad de código Mermaid y ajuste al ancho (**`Ajustar`**).
  - Sincronización bidireccional (`Sync` / `Local` + `Resync`) en tablas, bloques de código (`code_client.js`) y diagramas Mermaid, con numeración (`2/5`) cuando hay múltiples elementos.
- **Rediseño de Preferencias por 4 pestañas en la app de escritorio:**
  - Popover estructurado en **`General`**, **`Elementos`**, **`Almacen.`** y **`Sistema`**.
  - Nuevas preferencias persistentes: `table_default_view`, `table_list_show_headers`, `table_list_style`, `elements_sync_default`, `code_wrap_default`, `mermaid_show_source_default` y `mermaid_fit_default`.
- **Identidad nativa de Windows y productividad:**
  - Lanzador nativo GUI (`MarkdownToHTML.exe`), registro de AppUserModelID, entrada en Aplicaciones instaladas (Uninstall), notificaciones toast WinRT con marca e icono **Dual Sheet** multi-resolución.
  - Atajos globales configurables (`Ctrl+Alt+M`, `Ctrl+Alt+Shift+M`), conversión silenciosa del portapapeles, inicio automático en bandeja (`--tray`), sincronización opcional de atajos `.lnk` y cierre rápido de ventana con doble `Esc`.
- **Motor lector y biblioteca:**
  - Tema editorial **Graphite Instrument**, TOC lateral derecho colapsable con minimapa estilo Notion y panel flotante al pasar el cursor, profundidad configurable (`H1–H3`…`H1–H6`), tamaño de texto (`XS`–`XL`) y modo ancho completo.
  - Silencio de controles UI y metadatos para *Edge Leer en voz alta* (`aria-hidden="true"` + `.ui-text` / `data-ui-text`) con toggle de legibilidad de código (`read_code_aloud`).
  - Resaltado de sintaxis léxico Zero-Bloatware multi-lenguaje (`syntax_highlighter.py`), ajuste de línea inteligente con sangría colgante exacta y copiado sin partir líneas envueltas.
  - Exportación multi-formato de diagramas Mermaid (SVG/PNG/JPG hasta 4K) y auto-reparación defensiva de flechas invertidas.
  - Retención automática de biblioteca por tamaño en MB con histéresis (`retention_service.py`) y botón manual **Limpiar ahora**.
- **Gobernanza y pruebas:**
  - Regla formal de Versionado Semántico (SemVer) y separación obligatoria entre **Bloque de Cierre de Ticket** y **Bloque de Release**.
  - Test automático anti-desfase `test_app_version_synchronized_across_all_distribution_files` y suite ampliada a **291 pruebas automatizadas**.

### Changed
- Ventana principal con tamaño lógico fijo `840×590` escalado por DPI y layout bloqueado a `100vh` con editor elástico.
- Persistencia de `config.json` migrada a escritura atómica con `RLock`, respaldo rotativo `config.json.bak` y protección ante bloqueos de antivirus.
- Inyección condicional de estilos y scripts por documento (Zero-Bloatware): documentos planos sin bloques especiales permanecen `< 50 KB`.

### Fixed
- Manejo defensivo de pipes escapados (`\|`) y pipes dentro de código inline en tablas, guiones bajos intra-palabra, saltos de línea y anclas del TOC.
- Prevenir destrucción de celdas de tabla por montos monetarios (`$...`) y exigir sangría CommonMark en encabezados.
- Condición de carrera en doble `/api/shutdown` al cerrar la ventana (preserva config y emite un solo globo de bandeja).
- Codificación UTF-8 en consola de pruebas y decodificación segura bajo páginas de código OEM en Windows.

---

## [2.0.0]

### Added
- Migración completa a **Arquitectura Hexagonal** (`md2html/core/`, `md2html/adapters/`, `md2html/templates/`).
- Renderizado 100% offline de diagramas Mermaid y fórmulas matemáticas LaTeX (MathJax 3 SVG).
- Integración nativa con la bandeja del sistema Win32 (`System Tray`) y guardián de instancia única.

---

## [1.1.0]

### Added
- Interfaz OLED responsiva y cálculo dinámico de geometría de ventana por pantalla.
- Suite inicial ampliada a 79 pruebas unitarias, de integración y seguridad.

---

## [1.0.0]

### Added
- Versión inicial de **Markdown to HTML Desktop App** (Zero-Bloatware, Python stdlib + modo app Chromium).
