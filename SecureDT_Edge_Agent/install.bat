@echo off
setlocal EnableExtensions
REM SecureDT Edge Agent - source installer.
REM Uses the official Python already installed on this machine; downloads
REM nothing except the pinned PyPI dependencies in requirements.txt.
REM Optional argument: --register  (register with a pairing code after setup)
cd /d "%~dp0"
echo === SecureDT Edge Agent installer (source deployment) ===
echo.

REM --- 1. Windows check -------------------------------------------------
ver | findstr /C:"Microsoft Windows" >nul || (
  echo [ERROR] This installer expects Windows. Detected OS does not look like Windows.
  exit /b 1
)

REM --- 2/3. Detect Python and verify version -----------------------------
set "PYTHON_CMD="
where python >nul 2>&1 && set "PYTHON_CMD=python"
if not defined PYTHON_CMD (
  where py >nul 2>&1 && set "PYTHON_CMD=py -3"
)
if not defined PYTHON_CMD (
  echo [ERROR] Python was not found on PATH.
  echo Install Python 3.10-3.13 from the official website:
  echo   https://www.python.org/downloads/windows/
  echo During setup, tick "Add python.exe to PATH" ^(or use the py launcher^).
  echo This installer will not download Python for you.
  exit /b 1
)
%PYTHON_CMD% --version || (echo [ERROR] Python exists but did not run. & exit /b 1)
%PYTHON_CMD% -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] < (3,14) else 1)"
if errorlevel 1 (
  echo [ERROR] Unsupported Python version. This agent supports Python 3.10-3.13.
  echo Install a supported version from https://www.python.org/downloads/windows/
  exit /b 1
)

REM --- 4. Virtual environment --------------------------------------------
if not exist "venv\Scripts\python.exe" (
  echo Creating virtual environment in .\venv ...
  %PYTHON_CMD% -m venv venv || (echo [ERROR] Failed to create virtual environment. & exit /b 1)
) else (
  echo Virtual environment already exists, reusing it.
)

REM --- 5. Pinned dependencies ---------------------------------------------
echo Installing pinned dependencies from requirements.txt ...
venv\Scripts\python.exe -m pip install --requirement requirements.txt || (
  echo [ERROR] Dependency installation failed. Check network / PyPI access and retry.
  exit /b 1
)

REM --- 6. Directories -------------------------------------------------------
if not exist "logs" mkdir "logs"
if not exist "data\storage" mkdir "data\storage"

REM --- 7. Configuration ------------------------------------------------------
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env from .env.example - edit SECUREDT_BACKEND_URL etc. before registering.
) else (
  echo Existing .env kept.
)
venv\Scripts\python.exe agent.py check-config || (
  echo [ERROR] Configuration validation failed - fix .env ^(see above^) and re-run install.bat.
  exit /b 1
)

REM --- 8. Backend connectivity (advisory: registration needs it later) -------
echo Checking backend connectivity ...
venv\Scripts\python.exe agent.py check-backend
if errorlevel 1 (
  echo [WARN] Backend is not reachable yet. Installation continues;
  echo        registration will need the backend reachable - check the URL in .env.
)

REM --- 9. Optional registration (only on explicit request) -------------------
if /I "%~1"=="--register" (
  echo Registering MEC device ^(pairing code from .env / prompt^) ...
  venv\Scripts\python.exe agent.py register --foreground || (
    echo [ERROR] Registration failed. Create a pairing code in the SecureDT
    echo MEC Infrastructure page, put it in .env as SECUREDT_PAIRING_CODE, and retry.
    exit /b 1
  )
) else (
  echo Registration skipped. After setting .env, run:
  echo   install.bat --register
  echo or start the agent with a pairing code ^(see INSTALLATION.md^).
)

REM --- 10. Results -------------------------------------------------------------
echo.
echo === Installation complete ===
echo Python:        %PYTHON_CMD% ^(virtualenv: venv\)
echo Agent home:    %LOCALAPPDATA%\SecureDT\EdgeAgent
echo Storage root:  data\storage ^(or SECUREDT_STORAGE_ROOT in .env^)
echo Next steps:
echo   1. Edit .env if needed, then run verify_installation.bat
echo   2. Run start_agent.bat
echo   3. Approve this device in the SecureDT MEC Infrastructure page
exit /b 0
