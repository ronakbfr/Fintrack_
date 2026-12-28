@echo off
setlocal
cd /d "%~dp0"
title FinTrack - One-click setup
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" set "POWERSHELL=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
echo Setting up FinTrack for this Windows computer...
echo Keep this window open. First setup requires internet access.
echo.
"%POWERSHELL%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
if "%errorlevel%"=="2" (
    echo.
    echo FinTrack and MySQL are ready. Use "Run FinTrack.bat".
    echo Only the Workbench viewer was not installed. See instance\workbench-install.log.
    pause
    exit /b 2
)
if errorlevel 1 (
    echo.
    echo Setup did not finish. Read the message above and instance\setup.log.
    pause
    exit /b 1
)
echo.
echo Setup complete. Double-click "Run FinTrack.bat" to start the project.
echo Double-click "Open MySQL UI.bat" to view the database.
pause
endlocal
