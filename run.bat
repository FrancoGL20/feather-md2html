@echo off
cd /d "%~dp0"
if exist "MarkdownToHTML.exe" (
    start "" "MarkdownToHTML.exe" %*
    exit /b 0
)
start "" pythonw.exe app.py %*
if %errorlevel% neq 0 (
    start "" python.exe app.py %*
)
