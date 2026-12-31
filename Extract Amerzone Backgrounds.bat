@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0run_amerzone.py" %*
    exit /b
)
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw "%~dp0run_amerzone.py" %*
    exit /b
)
where python >nul 2>nul
if not errorlevel 1 (
    python "%~dp0run_amerzone.py" %*
    exit /b
)
echo Python 3 was not found. Install Python 3 from https://www.python.org/downloads/
echo then run run_amerzone.py again.
pause
