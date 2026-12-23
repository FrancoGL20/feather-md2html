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

set "PYTHON_EXE="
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
)

echo.
if defined PYTHON_EXE (
    echo [1/3] Cerrando aplicacion activa si esta en ejecucion...
    echo [2/3] Eliminando accesos directos y registros del sistema...
    "%PYTHON_EXE%" "%~dp0md2html\adapters\os_win32\windows_installer.py" --quit-running --uninstall
) else (
    echo [1/3] Python no detectado; omitiendo cierre remoto y registro COM.
    echo [2/3] Eliminando accesos directos conocidos...
    if exist "%USERPROFILE%\Desktop\Markdown to HTML.lnk" del /f /q "%USERPROFILE%\Desktop\Markdown to HTML.lnk" >nul 2>nul
    if exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Markdown to HTML.lnk" del /f /q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Markdown to HTML.lnk" >nul 2>nul
)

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
