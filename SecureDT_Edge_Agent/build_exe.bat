@echo off
setlocal EnableExtensions
REM Build SecureDT_Edge_Agent.exe (console, one-file) with PyInstaller.
REM Builds in a clean buildvenv so unrelated packages on the system Python
REM (torch/Qt/Django hooks etc.) cannot slow or break the analysis.
REM Output: ..\dist\SecureDT_Edge_Agent.exe
cd /d "%~dp0"
set "BVPY=buildvenv\Scripts\python.exe"

if not exist "%BVPY%" (
  echo Creating clean build environment in .\buildvenv ...
  python -m venv buildvenv || (echo [ERROR] venv creation failed. & exit /b 1)
  "%BVPY%" -m pip install -q -r requirements.txt "pyinstaller==6.19.0" || (echo [ERROR] buildvenv dependency install failed. & exit /b 1)
)

"%BVPY%" -m PyInstaller --clean --onefile --console --name SecureDT_Edge_Agent ^
  --hidden-import engine.image_processor ^
  --exclude-module django --exclude-module torch --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module pygame ^
  --distpath "..\dist" --workpath "build" --specpath "." agent.py
if errorlevel 1 (
  echo [ERROR] PyInstaller build failed.
  exit /b 1
)
echo.
echo Built: ..\dist\SecureDT_Edge_Agent.exe
certutil -hashfile "..\dist\SecureDT_Edge_Agent.exe" SHA256
exit /b 0
