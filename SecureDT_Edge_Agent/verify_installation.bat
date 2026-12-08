@echo off
setlocal EnableExtensions
REM Honest installation verification. Extra arguments are passed to
REM tools\verify_agent.py, e.g. --live to also send one real heartbeat.
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] Virtual environment not found. Run install.bat first.
  exit /b 1
)
venv\Scripts\python.exe tools\verify_agent.py %*
exit /b %ERRORLEVEL%
