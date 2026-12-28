@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" goto needs_setup
set "WORKBENCH=%~dp0instance\workbench\PFiles64\MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe"
if exist "%WORKBENCH%" goto found_workbench
set "WORKBENCH=%ProgramW6432%\MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe"
if exist "%WORKBENCH%" goto found_workbench
set "WORKBENCH=%ProgramFiles%\MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe"
if exist "%WORKBENCH%" goto found_workbench
set "WORKBENCH=%ProgramFiles(x86)%\MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe"
if not exist "%WORKBENCH%" goto needs_setup
:found_workbench
"%~dp0.venv\Scripts\python.exe" -c "from mysql_database import start_local_mysql; start_local_mysql()"
if errorlevel 1 (
    echo MySQL could not start. Check instance\mysql-data\mysql-error.log.
    pause
    exit /b 1
)
start "" "%WORKBENCH%" --query "FinTrack - Personal Expense Tracker"
exit /b 0
:needs_setup
echo Double-click "Setup FinTrack.bat" first, then try again.
pause
exit /b 1
