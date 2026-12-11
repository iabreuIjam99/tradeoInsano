@echo off
setlocal
cd /d "%~dp0..\backend"
if not exist "%~dp0..\logs" mkdir "%~dp0..\logs"
"%~dp0..\backend\.venv\Scripts\python.exe" -m app.reports.cli report --kind weekly --send >> "%~dp0..\logs\weekly_report.log" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"
endlocal & exit /b %EXIT_CODE%
