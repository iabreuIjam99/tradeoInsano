@echo off
setlocal
cd /d "%~dp0..\backend"
"%~dp0..\backend\.venv\Scripts\python.exe" -m app.reports.cli report --kind daily --send
endlocal
