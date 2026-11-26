@echo off
setlocal
title Rukh public link
cd /d "%~dp0..\.."

rem Gives the running app a temporary public address. Start Rukh first with "Start Rukh.bat" in the main folder.

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\share.ps1
pause
