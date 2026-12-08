@echo off
setlocal EnableExtensions
REM Ask the running agent (this user profile only) to shut down cleanly.
REM It writes a shutdown-request file the agent polls; no process is
REM force-killed and no unrelated Python process is touched.
cd /d "%~dp0"

set "PY=venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

%PY% agent.py stop
exit /b %ERRORLEVEL%
