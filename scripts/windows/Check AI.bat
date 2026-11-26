@echo off
setlocal
title Rukh: check AI keys
cd /d "%~dp0..\.."

rem Checks the keys in .env (Gemini, Groq) and whether each AI service answers. Nothing is changed.

where uv >nul 2>nul
if errorlevel 1 (
    echo Start Rukh once with "Start Rukh.bat" first, then run this file again.
    pause
    exit /b 1
)
echo.
uv run rukh check-ai
echo.
pause
