@echo off
setlocal EnableExtensions
REM Start the SecureDT Edge Agent in the foreground (console stays visible).
REM Extra arguments are passed through, e.g.:
REM   start_agent.bat --pairing-code SDT-XXXX-XXXX --server 192.168.1.20
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] Virtual environment not found. Run install.bat first.
  exit /b 1
)
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env from .env.example - edit it before first registration.
)

venv\Scripts\python.exe agent.py check-config || (
  echo [ERROR] Configuration is invalid - fix .env and retry.
  exit /b 1
)
venv\Scripts\python.exe -c "import psutil, requests, PIL, numpy" || (
  echo [ERROR] Required dependencies are missing. Re-run install.bat.
  exit /b 1
)

REM Foreground, visible process: no hiding, no detached child.
set "SECUREDT_AGENT_FOREGROUND=1"
venv\Scripts\python.exe agent.py run --foreground %*
set "EXITCODE=%ERRORLEVEL%"

if not "%EXITCODE%"=="0" (
  echo.
  echo [ERROR] Agent exited with code %EXITCODE%.
  echo See logs\agent.log for details.
)
exit /b %EXITCODE%
