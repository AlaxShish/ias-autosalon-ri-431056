@echo off
setlocal
cd /d "%~dp0Prototype"
python kt6\compose_run.py --test
if errorlevel 1 exit /b 1
pause
