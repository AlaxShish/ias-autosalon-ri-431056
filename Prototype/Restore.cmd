@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
if exist "..\..\py\python.exe" (
  "..\..\py\python.exe" kt6\recovery.py --restore ..\Materials\Recovery
) else if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" kt6\recovery.py --restore ..\Materials\Recovery
) else (
  python kt6\recovery.py --restore ..\Materials\Recovery
)
if errorlevel 1 exit /b 1
if "%~1"=="" pause
