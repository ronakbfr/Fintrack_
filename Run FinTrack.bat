@echo off
setlocal
cd /d "%~dp0"
title FinTrack

set "PYTHON=%~dp0.venv\Scripts\python.exe"
set "URL=http://127.0.0.1:5000/"

if not exist "%PYTHON%" (
    echo The Python environment is missing.
    echo Double-click "Setup FinTrack.bat" first, then try again.
    pause
    exit /b 1
)

if not exist "app.py" (
    echo Keep this launcher in the same folder as app.py.
    pause
    exit /b 1
)

echo [1/2] Starting MySQL database...
rem The helper reuses MySQL if it is running, otherwise starts it hidden and waits.
"%PYTHON%" -c "from mysql_database import start_local_mysql; start_local_mysql()"
if errorlevel 1 (
    echo.
    echo MySQL could not start. Check instance\mysql.json and instance\mysql-data\mysql-error.log.
    pause
    exit /b 1
)

rem Reuse the project if it is already running, after ensuring MySQL is available.
"%PYTHON%" -c "import urllib.request; urllib.request.urlopen('%URL%', timeout=2)" >nul 2>&1
if not errorlevel 1 (
    echo MySQL and FinTrack are already running. Opening the project...
    start "" "%URL%"
    exit /b 0
)

echo [2/2] Starting FinTrack at %URL%
echo Keep this window open while using the project.
echo Press Ctrl+C to stop FinTrack. MySQL continues running separately.
echo.

rem Open the browser once the server responds, rather than before it is ready.
start "" powershell.exe -NoProfile -WindowStyle Hidden -Command "for ($attempt = 0; $attempt -lt 30; $attempt++) { try { $response = Invoke-WebRequest -UseBasicParsing -Uri '%URL%' -TimeoutSec 1; if ($response.StatusCode -eq 200) { Start-Process '%URL%'; exit } } catch {}; Start-Sleep -Seconds 1 }"

"%PYTHON%" app.py
if errorlevel 1 (
    echo.
    echo FinTrack could not start. Check the error above.
    pause
    exit /b 1
)
endlocal
