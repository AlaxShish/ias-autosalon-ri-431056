@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PY=python"
if exist "..\py\python.exe" set "PY=..\py\python.exe"
if exist "Prototype\.venv\Scripts\python.exe" set "PY=Prototype\.venv\Scripts\python.exe"
"%PY%" tests\check.py || goto fail
"%PY%" tests\shared.py || goto fail
if "%~1"=="" pause
exit /b 0
:fail
echo Start START.cmd before running integration tests.
if "%~1"=="" pause
exit /b 1
