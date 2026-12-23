@echo off
cd /d "%~dp0"
if exist "MarkdownToHTML.exe" (
    start "" "MarkdownToHTML.exe" %*
    exit /b 0
)
start "" pythonw.exe markdown_to_html_app.py %*
if %errorlevel% neq 0 (
    start "" python.exe markdown_to_html_app.py %*
)
