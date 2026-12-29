@echo off
setlocal
cd /d "%~dp0"
if not defined IAS_HOME set "IAS_HOME=%LOCALAPPDATA%\IAS-Salon"
if not exist "%IAS_HOME%" mkdir "%IAS_HOME%" || exit /b 1
call Site.cmd
