@echo off
setlocal
title Rukh: passwords from .env
cd /d "%~dp0..\.."

rem Sets the student and administrator accounts back to the passwords in .env (RUKH_DEMO_PASSWORD and
rem RUKH_ADMIN_PASSWORD). Rukh also does this every time it starts. To change a password, edit .env first.

where uv >nul 2>nul
if errorlevel 1 (
    echo Start Rukh once with "Start Rukh.bat" first, then run this file again.
    pause
    exit /b 1
)
echo.
uv run rukh setup-owner --new-password || goto failed
echo.
echo Sign in at http://localhost:8080 with your email and the password in .env.
echo.
pause
exit /b 0

:failed
echo.
echo The passwords were not set. Make sure Rukh was set up with "Start Rukh.bat" first.
pause
exit /b 1
