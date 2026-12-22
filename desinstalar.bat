@echo off
chcp 65001 >nul
title Markdown to HTML — Desinstalador
set "SILENT_MODE="
if /I "%~1"=="/S" set "SILENT_MODE=1"
if /I "%~1"=="--silent" set "SILENT_MODE=1"

if not defined SILENT_MODE cls

echo ======================================================================
echo   Markdown to HTML Desktop App — Desinstalador
echo ======================================================================
echo.
echo Esta accion eliminara los accesos directos, registros y archivos del programa.
echo (Tus archivos HTML generados en Descargas no seran eliminados).
echo.

if not defined SILENT_MODE (
    set /p "CONFIRM=¿Estas seguro de que deseas desinstalar la aplicacion? ^(S/N^): "
    if /I "%CONFIRM%" neq "S" (
        echo.
        echo Desinstalacion cancelada por el usuario.
        timeout /t 2 >nul
        exit /b 0
    )
)

echo.
echo [1/3] Cerrando aplicacion activa si esta en ejecucion...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'http://127.0.0.1:51870/api/quit-app' -TimeoutSec 2 | Out-Null; Start-Sleep -Milliseconds 1200 } catch {}" >nul 2>nul

echo [2/3] Eliminando accesos directos y registros del sistema...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_shortcuts.ps1" -Uninstall

echo.
echo [3/3] Eliminando archivos de la aplicacion...

set "CURRENT_DIR=%~dp0"
set "APP_INSTALL_DIR=%LOCALAPPDATA%\Programs\MarkdownToHTML_App\"

if /I "%CURRENT_DIR%"=="%APP_INSTALL_DIR%" (
    echo Limpiando directorio de instalacion...
    echo.
    echo ======================================================================
    echo   [OK] Markdown to HTML se ha desinstalado correctamente.
    echo ======================================================================
    echo.
    if not defined SILENT_MODE timeout /t 2 >nul
    start "" /b cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q \"%LOCALAPPDATA%\Programs\MarkdownToHTML_App\""
    exit /b 0
) else (
    if exist "%LOCALAPPDATA%\Programs\MarkdownToHTML_App" (
        rmdir /s /q "%LOCALAPPDATA%\Programs\MarkdownToHTML_App"
        echo Archivos eliminados de %%LOCALAPPDATA%%\Programs\MarkdownToHTML_App
    ) else (
        echo No se encontro instalacion previa en %%LOCALAPPDATA%%.
    )
    echo.
    echo ======================================================================
    echo   [OK] Accesos directos y registros eliminados correctamente.
    echo ======================================================================
    echo.
    if not defined SILENT_MODE pause
    exit /b 0
)
