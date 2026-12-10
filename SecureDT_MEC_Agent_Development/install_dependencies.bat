@echo off
setlocal
cd /d "%~dp0"
echo === SecureDT MEC Edge Agent - install dependencies ===
where python >nul 2>nul
if errorlevel 1 (
  echo [FAIL] Python was not found. Install Python 3.10-3.13 (64-bit) and retry.
  exit /b 1
)
python -c "import sys; v=sys.version_info; raise SystemExit(0 if (3,10)<=v[:2]<(3,14) else 1)"
if errorlevel 1 (
  echo [FAIL] Unsupported Python version. Use Python 3.10-3.13.
  exit /b 1
)
python -m pip install --upgrade pip
if errorlevel 1 exit /b 1
python -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
echo.
echo [OK] Dependencies installed. Run run_development.bat to start the agent.
exit /b 0
