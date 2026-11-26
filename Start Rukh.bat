@echo off
setlocal
title Rukh
cd /d "%~dp0"

rem Rukh launcher: installs everything the first time, then starts the app.

where uv >nul 2>nul
if errorlevel 1 (
    echo Installing uv, the Python package manager. This happens only once.
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
where uv >nul 2>nul
if errorlevel 1 goto no_uv

set FIRST_RUN=0
if not exist ".venv\" set FIRST_RUN=1
if not exist "var\rukh.db" set FIRST_RUN=1
if not exist "var\version-2.0.0" set FIRST_RUN=1
if "%FIRST_RUN%"=="1" (
    echo Setting up Rukh 2.0 for the first time. This needs the internet and takes a few minutes.
    uv sync --locked --extra ml || goto failed
    uv run rukh seed --demo || goto failed
    > "var\version-2.0.0" echo Rukh 2.0.0 is set up
)

rem Once: replace the demo password that earlier versions printed here, and make the data folder private to the
rem person signed in to Windows (and the system account), so other users of this computer cannot read it.
if not exist "var\security-1" (
    uv run rukh secure-demo || goto failed
    icacls "var" /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" >nul 2>nul
    > "var\security-1" echo Demo password and data folder secured
)

rem The student and administrator accounts use the fixed passwords in .env (RUKH_DEMO_PASSWORD and
rem RUKH_ADMIN_PASSWORD). Rukh sets them again every time it starts, so they never change and are never random.

echo.
echo Starting Rukh. Your browser opens at http://localhost:8080
echo.
echo Sign in with your student or administrator email and the password in your .env file.
echo.
echo Keep this window open while you use Rukh. Close it to stop Rukh.
echo.
uv run rukh run
goto end

:no_uv
echo.
echo uv could not be installed. Check the internet connection and double-click this file again.
pause
exit /b 1

:failed
echo.
echo Setup did not finish. Check the internet connection and double-click this file again.
pause
exit /b 1

:end
pause
