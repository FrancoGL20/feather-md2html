# Markdown to HTML — Resumen Técnico para TI y Seguridad

**Versión:** `2.1.1`  
**Autor / Publicador:** Francisco Gutiérrez  
**Tipo de software:** Herramienta local de productividad (conversor Markdown a HTML autónomo)  
**Permisos requeridos:** Usuario estándar (sin privilegios de Administrador)

---

## 1. Propósito

**Markdown to HTML** es una aplicación de escritorio ultraligera desarrollada en Python estándar (cero paquetes externos de `pip`, cero Node.js/Electron) que convierte documentos Markdown (`.md` o texto copiado) en archivos HTML autocontenidos con soporte offline para tablas, bloques de código, diagramas Mermaid y fórmulas matemáticas LaTeX.

---

## 2. Procesos que ejecuta

| Proceso | Origen | Función |
| :--- | :--- | :--- |
| `MarkdownToHTML.exe` | `%LOCALAPPDATA%\Programs\MarkdownToHTML_App\MarkdownToHTML.exe` (compilado desde `md2html/adapters/os_win32/launcher/MarkdownToHTML.cs`) | Lanzador nativo ligero que localiza `pythonw.exe`, asigna el `AppUserModelID` y ejecuta `markdown_to_html_app.py`. |
| `pythonw.exe "...\markdown_to_html_app.py"` | Instalación local de Python 3.8+ | Servidor HTTP en loopback local (`127.0.0.1`), compilador Markdown → HTML, icono de bandeja del sistema y atajos globales opcionales. |
| `msedge.exe` o `chrome.exe` `--app=http://127.0.0.1:<puerto>` | Navegador ya instalado en el equipo | Interfaz gráfica de usuario (ventana independiente sin barra de navegación). |

> **Nota de compatibilidad:** Existe el archivo `app.py` únicamente como alias retrocompatible hacia `markdown_to_html_app.py`. Los lanzadores y accesos directos siempre invocan `markdown_to_html_app.py`.

---

## 3. Aislamiento de red

- El servidor HTTP interno (`ThreadingHTTPServer`) escucha **exclusivamente en `127.0.0.1`** (loopback local, puerto preferido `51870` o puerto efímero libre si está ocupado).
- **No abre puertos en interfaces de red externas** ni acepta conexiones remotas.
- **No realiza tráfico HTTP saliente en tiempo de ejecución.** El único cliente `urllib.request` en el código fuente despierta o cierra la instancia previa en `http://127.0.0.1:<puerto>`.
- Los motores `assets/mermaid.min.js` y `assets/tex-svg.min.js` están incluidos localmente; los HTML generados funcionan 100% offline.

---

## 4. Higiene corporativa (eliminación de patrones ruidosos en EDR)

A partir de la versión `2.1.0` (endurecimiento corporativo):

- **Sin `powershell.exe -EncodedCommand`:** Las notificaciones se envían directamente en proceso mediante la API Win32 `Shell_NotifyIconW` (sin subprocesos de shell).
- **Sin `-ExecutionPolicy Bypass` ni `install_shortcuts.ps1`:** La instalación, creación/actualización de accesos directos `.lnk` (incluyendo atajos de teclado y `AppUserModelID`), el registro en `HKCU` y la desinstalación se ejecutan mediante Python puro y APIs COM nativas (`md2html/adapters/os_win32/windows_installer.py`).
- **Sin `launch.vbs` / `wscript.exe`:** El lanzador VBScript fue retirado.
- **Código fuente 100% legible y auditable:** No hay código ofuscado ni paquetes binarios de terceros fuera de `mermaid.min.js` y `tex-svg.min.js`.

> **Nota sobre `MarkdownToHTML.exe`:** El instalador compila localmente el lanzador `MarkdownToHTML.exe` a partir de `md2html/adapters/os_win32/launcher/MarkdownToHTML.cs` usando `csc.exe` (.NET Framework 4.x de Windows). No está firmado digitalmente porque no cuenta con un certificado corporativo de *Code Signing*; el código fuente es público y auditable en el propio repositorio.

---

## 5. Ubicación en disco y claves de Registro (solo usuario actual `HKCU`)

**Carpetas en disco:**
- Aplicación: `%LOCALAPPDATA%\Programs\MarkdownToHTML_App\`
- Biblioteca de HTML generados (configurable): `%USERPROFILE%\Downloads\Markdown_HTML_Library\`
- Accesos directos: `Escritorio\Markdown to HTML.lnk` y `Menú Inicio\Programas\Markdown to HTML.lnk`

**Claves de Registro (`HKCU`, nunca `HKLM`):**
- `HKCU\Software\Classes\AppUserModelId\MarkdownToHTML.DesktopApp` (nombre e icono en Windows)
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MarkdownToHTML_App` (entrada en *Aplicaciones instaladas*)
- `HKCU\Software\Microsoft\Windows\CurrentVersion\App Paths\MarkdownToHTML.exe` (resolución de `Win+R`)
- `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\MarkdownToHTML_App` *(solo si el usuario activa manualmente "Iniciar con Windows")*

---

## 6. APIs Win32 utilizadas

| API / Módulo | Uso exacto |
| :--- | :--- |
| `CreateMutexW` (`mutex.py`) | Evitar múltiples instancias simultáneas (`Local\MarkdownToHTML_App_SingleInstance_Mutex`). |
| `Shell_NotifyIconW` (`system_tray.py`) | Icono en bandeja del sistema, menú contextual y notificaciones en globo (incluyendo abrir el HTML generado al hacer clic). |
| `RegisterHotKey` (`hotkeys.py`) | Atajos globales configurables (`Ctrl+Alt+M`, `Ctrl+Alt+Shift+M`) en una ventana solo-mensajes (`HWND_MESSAGE`). |
| `OpenClipboard` / `GetClipboardData` (`clipboard.py`) | Leer texto Markdown (`CF_UNICODETEXT`) **únicamente** cuando el usuario pulsa pegar/convertir desde el portapapeles. |
| COM `IShellLinkW`, `IPersistFile`, `IPropertyStore` (`windows_installer.py`) | Crear, leer y actualizar accesos directos `.lnk` y su `AppUserModelID` sin PowerShell. |

---

## 7. Desinstalación limpia

1. Ejecutar `%LOCALAPPDATA%\Programs\MarkdownToHTML_App\desinstalar.bat` (o desinstalar desde *Configuración de Windows → Aplicaciones → Aplicaciones instaladas → Markdown to HTML*).
2. El desinstalador cierra la instancia activa vía loopback local, elimina las 4 claves `HKCU`, borra los accesos directos `.lnk` y remueve la carpeta de la aplicación.
3. Los documentos HTML creados por el usuario en su biblioteca se preservan intactos.
