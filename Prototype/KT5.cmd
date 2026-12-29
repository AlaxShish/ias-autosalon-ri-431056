@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
if exist "..\..\py\python.exe" (
  "..\..\py\python.exe" kt5\test_kt5.py
) else (
  if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto fail
  )
  ".venv\Scripts\python.exe" -m pip install -q -r kt3\requirements.txt || goto fail
  ".venv\Scripts\python.exe" kt5\test_kt5.py
)
if errorlevel 1 goto fail
if "%~1"=="" pause
exit /b 0
:fail
echo Check Python 3.12 and requirements.txt
if "%~1"=="" pause
exit /b 1




