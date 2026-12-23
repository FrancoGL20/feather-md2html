@echo off
chcp 65001 >nul
title Markdown to HTML — Instalador Nativo
set "SILENT_MODE="
if /I "%~1"=="/S" set "SILENT_MODE=1"
if /I "%~1"=="--silent" set "SILENT_MODE=1"

if not defined SILENT_MODE cls

echo ======================================================================
echo   Markdown to HTML Desktop App — Instalador Nativo (1 Clic)
echo   Arquitectura: Zero-Bloatware ^| Nativo para Windows (sin PowerShell)
echo ======================================================================
echo.

rem 1. Deteccion de Python (incluye Python 3.14+ PyManager, omitiendo stubs de Store)
set "PYTHON_EXE="
set "PYTHONW_EXE="

for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PYTHON_EXE (
        echo %%P | findstr /I /C:"\Microsoft\WindowsApps\" >nul || set "PYTHON_EXE=%%P"
    )
)

if not defined PYTHON_EXE (
    for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do (
        if not defined PYTHON_EXE if exist "%%D\python.exe" set "PYTHON_EXE=%%D\python.exe"
    )
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if not defined PYTHON_EXE if exist "%%D\python.exe" set "PYTHON_EXE=%%D\python.exe"
    )
    for /d %%D in ("C:\Program Files\Python*") do (
        if not defined PYTHON_EXE if exist "%%D\python.exe" set "PYTHON_EXE=%%D\python.exe"
    )
    if not defined PYTHON_EXE if exist "C:\Program Files\PyManager\python.exe" set "PYTHON_EXE=C:\Program Files\PyManager\python.exe"
)

for /f "delims=" %%P in ('where pythonw 2^>nul') do (
    if not defined PYTHONW_EXE (
        echo %%P | findstr /I /C:"\Microsoft\WindowsApps\" >nul || set "PYTHONW_EXE=%%P"
    )
)

if not defined PYTHONW_EXE (
    for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do (
        if not defined PYTHONW_EXE if exist "%%D\pythonw.exe" set "PYTHONW_EXE=%%D\pythonw.exe"
    )
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if not defined PYTHONW_EXE if exist "%%D\pythonw.exe" set "PYTHONW_EXE=%%D\pythonw.exe"
    )
    for /d %%D in ("C:\Program Files\Python*") do (
        if not defined PYTHONW_EXE if exist "%%D\pythonw.exe" set "PYTHONW_EXE=%%D\pythonw.exe"
    )
    if not defined PYTHONW_EXE if exist "C:\Program Files\PyManager\pythonw.exe" set "PYTHONW_EXE=C:\Program Files\PyManager\pythonw.exe"
)

if not defined PYTHON_EXE if defined PYTHONW_EXE set "PYTHON_EXE=%PYTHONW_EXE%"

if not defined PYTHON_EXE (
    echo [AVISO] No se detecto Python instalado en el sistema.
    echo Esta aplicacion funciona con el runtime nativo de Python 3.8+ ^(Zero-Bloatware^).
    echo.
    if defined SILENT_MODE (
        echo [ERROR] Python no encontrado en modo silencioso.
        exit /b 1
    )
    echo ¿Deseas instalar Python 3.12 automaticamente mediante winget?
    echo   [S] Si, instalar Python ahora
    echo   [N] No, cancelar instalacion
    echo.
    set /p "INSTALL_PY=Tu eleccion ^(S/N^): "
    if /I "%INSTALL_PY%"=="S" (
        echo.
        echo Ejecutando instalacion de Python via winget...
        winget install -e --id Python.Python.3.12 --scope user
        echo.
        echo Una vez finalizada la instalacion de Python, vuelve a ejecutar este instalador.
        pause
        exit /b 0
    ) else (
        echo Instalacion cancelada. Puedes descargar Python manualmente desde python.org
        pause
        exit /b 1
    )
)

rem 2. Definicion de ruta de instalacion en espacio de usuario (sin requerir permisos de Admin)
set "TARGET_DIR=%LOCALAPPDATA%\Programs\MarkdownToHTML_App"
set "SOURCE_DIR=%~dp0"
if "%SOURCE_DIR:~-1%"=="\" set "SOURCE_DIR=%SOURCE_DIR:~0,-1%"

echo [1/4] Cerrando instancia previa si esta en ejecucion...
"%PYTHON_EXE%" "%SOURCE_DIR%\md2html\adapters\os_win32\windows_installer.py" --quit-running >nul 2>nul

echo [2/4] Verificando ruta de instalacion...
echo       Destino: %TARGET_DIR%
echo.

if /I "%SOURCE_DIR%"=="%TARGET_DIR%" (
    echo Ya se encuentra en el directorio de instalacion. Actualizando registro y lanzador...
    goto CREAR_ACCESOS
)

echo [3/4] Copiando archivos de la aplicacion...
if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

robocopy "%SOURCE_DIR%" "%TARGET_DIR%" /E /XD .git __pycache__ test_output_library tmp /XF *.pyc debug_log.txt config.json config.json.bak MarkdownToHTML.exe launch.vbs install_shortcuts.ps1 >nul
if %errorlevel% gtr 7 (
    echo [ERROR] No se pudieron copiar todos los archivos a %TARGET_DIR%.
    if not defined SILENT_MODE pause
    exit /b 1
)

rem Limpieza de scripts heredados si existian de una version anterior
if exist "%TARGET_DIR%\launch.vbs" del /f /q "%TARGET_DIR%\launch.vbs" >nul 2>nul
if exist "%TARGET_DIR%\install_shortcuts.ps1" del /f /q "%TARGET_DIR%\install_shortcuts.ps1" >nul 2>nul

:CREAR_ACCESOS
echo [4/4] Compilando lanzador nativo e integrando con Windows...
"%PYTHON_EXE%" "%TARGET_DIR%\md2html\adapters\os_win32\windows_installer.py" --install --app-dir "%TARGET_DIR%"
if %errorlevel% neq 0 (
    echo [AVISO] Ocurrio una advertencia integrando la aplicacion con Windows.
)

echo.
echo ======================================================================
echo   Instalacion completada exitosamente!
echo.
echo   - Ejecutable nativo: %TARGET_DIR%\MarkdownToHTML.exe
echo   - Punto de entrada: %TARGET_DIR%\markdown_to_html_app.py
echo   - Acceso en Escritorio: "Markdown to HTML"
echo   - Acceso en Menu Inicio: Busca "Markdown to HTML"
echo   - Aplicaciones instaladas: Configuracion de Windows
echo   - Desinstalador: %TARGET_DIR%\desinstalar.bat
echo ======================================================================
echo.

if defined SILENT_MODE exit /b 0

set /p "LAUNCH_NOW=¿Deseas abrir Markdown to HTML ahora? (S/N) [S]: "
if /I "%LAUNCH_NOW%"=="" set "LAUNCH_NOW=S"
if /I "%LAUNCH_NOW%"=="S" (
    if exist "%TARGET_DIR%\MarkdownToHTML.exe" (
        start "" "%TARGET_DIR%\MarkdownToHTML.exe"
    ) else (
        if defined PYTHONW_EXE (
            start "" /D "%TARGET_DIR%" "%PYTHONW_EXE%" "%TARGET_DIR%\markdown_to_html_app.py"
        ) else (
            start "" /D "%TARGET_DIR%" "%PYTHON_EXE%" "%TARGET_DIR%\markdown_to_html_app.py"
        )
    )
)

exit /b 0
