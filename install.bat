@echo off
setlocal
rem pushd/popd keeps the caller's folder unchanged (relative video paths keep working)
pushd "%~dp0"
set "PY="
py -3.12 -c "" >nul 2>&1 && set "PY=py -3.12"
if not defined PY py -3.13 -c "" >nul 2>&1 && set "PY=py -3.13"
if not defined PY py -3.11 -c "" >nul 2>&1 && set "PY=py -3.11"
if not defined PY py -3.10 -c "" >nul 2>&1 && set "PY=py -3.10"
if not defined PY py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY goto nopython
%PY% install.py %*
set "CODE=%errorlevel%"
popd
exit /b %CODE%

:nopython
popd
echo.
echo   Python 3.10 or newer was not found.
echo   Install it with this command, then CLOSE this window, open a new one and run install.bat again:
echo.
echo       winget install -e --id Python.Python.3.12
echo.
echo   Or download it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
echo.
exit /b 1
