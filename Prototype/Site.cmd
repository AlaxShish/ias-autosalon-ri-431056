@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
if exist "..\..\py\python.exe" (
  "..\..\py\python.exe" site\server.py
) else (
  if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto fail
  )
  if not exist ".venv\ias-installed" (
    ".venv\Scripts\python.exe" -m pip install -q -r kt3\requirements.txt || goto fail
    echo ok > .venv\ias-installed
  )
  ".venv\Scripts\python.exe" site\server.py
)
if errorlevel 1 goto fail

exit /b 0
:fail
echo Check Python 3.12, PostgreSQL 17 Grafana and requirements.txt
pause

exit /b 1







