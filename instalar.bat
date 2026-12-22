@echo off
chcp 65001 >nul
title Markdown to HTML — Instalador Nativo
set "SILENT_MODE="
if /I "%~1"=="/S" set "SILENT_MODE=1"
if /I "%~1"=="--silent" set "SILENT_MODE=1"

if not defined SILENT_MODE cls

echo ======================================================================
echo   Markdown to HTML Desktop App — Instalador Nativo (1 Clic)
echo   Arquitectura: Zero-Bloatware ^| Nativo para Windows
echo ======================================================================
echo.

rem 1. Deteccion de Python (incluye Python 3.14+ PyManager)
set "PYTHON_FOUND="

where pythonw >nul 2>nul
if %errorlevel% equ 0 set "PYTHON_FOUND=1"

if not defined PYTHON_FOUND (
    where python >nul 2>nul
    if %errorlevel% equ 0 set "PYTHON_FOUND=1"
)

if not defined PYTHON_FOUND (
    for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do (
        if exist "%%D\pythonw.exe" set "PYTHON_FOUND=1"
        if exist "%%D\python.exe" set "PYTHON_FOUND=1"
    )
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
        if exist "%%D\pythonw.exe" set "PYTHON_FOUND=1"
        if exist "%%D\python.exe" set "PYTHON_FOUND=1"
    )
    for /d %%D in ("C:\Program Files\Python*") do (
        if exist "%%D\pythonw.exe" set "PYTHON_FOUND=1"
        if exist "%%D\python.exe" set "PYTHON_FOUND=1"
    )
    if exist "C:\Program Files\PyManager\pythonw.exe" set "PYTHON_FOUND=1"
)

if not defined PYTHON_FOUND (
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
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'http://127.0.0.1:51870/api/quit-app' -TimeoutSec 2 | Out-Null; Start-Sleep -Milliseconds 1200 } catch {}" >nul 2>nul

echo [2/4] Verificando ruta de instalacion...
echo       Destino: %TARGET_DIR%
echo.

if /I "%SOURCE_DIR%"=="%TARGET_DIR%" (
    echo Ya se encuentra en el directorio de instalacion. Actualizando registro y lanzador...
    goto CREAR_ACCESOS
)

echo [3/4] Copiando archivos de la aplicacion...
if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

robocopy "%SOURCE_DIR%" "%TARGET_DIR%" /E /XD .git __pycache__ test_output_library tmp /XF *.pyc debug_log.txt config.json config.json.bak MarkdownToHTML.exe >nul
if %errorlevel% gtr 7 (
    echo [ERROR] No se pudieron copiar todos los archivos a %TARGET_DIR%.
    if not defined SILENT_MODE pause
    exit /b 1
)

:CREAR_ACCESOS
echo [4/4] Compilando lanzador nativo e integrando con Windows...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%TARGET_DIR%\install_shortcuts.ps1" -AppDirectory "%TARGET_DIR%"
if %errorlevel% neq 0 (
    echo [AVISO] Ocurrio una advertencia integrando la aplicacion con Windows.
)

echo.
echo ======================================================================
echo   Instalacion completada exitosamente!
echo.
echo   - Ejecutable nativo: %TARGET_DIR%\MarkdownToHTML.exe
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
        start "" "%TARGET_DIR%\launch.vbs"
    )
)

exit /b 0
