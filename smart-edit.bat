@echo off
setlocal
set "SMART_EDIT_HOME=%~dp0"
if not exist "%~dp0.venv\.smart-edit-ready" (
    call "%~dp0install.bat"
    if errorlevel 1 exit /b 1
)
set "PYTHONPATH=%~dp0"
"%~dp0.venv\Scripts\python.exe" -m smart_edit %*
set "CODE=%errorlevel%"
rem Keep the window open when started by double-click (no arguments).
if "%~1"=="" pause
exit /b %CODE%
