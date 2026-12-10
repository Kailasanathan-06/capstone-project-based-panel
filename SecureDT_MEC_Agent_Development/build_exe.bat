@echo off
setlocal
cd /d "%~dp0"
echo === SecureDT MEC Edge Agent - build Windows EXE ===
python -m PyInstaller --clean --noconfirm --distpath "..\dist" --workpath "build" "SecureDT_Edge_Agent.spec"
if errorlevel 1 (
  echo [FAIL] Build failed.
  exit /b 1
)
echo.
echo [OK] Built: %~dp0..\dist\SecureDT_Edge_Agent.exe
call :hash "%~dp0..\dist\SecureDT_Edge_Agent.exe"
exit /b 0

:hash
powershell -NoProfile -Command "Get-FileHash -Algorithm SHA256 -LiteralPath '%~1' | Select-Object -ExpandProperty Hash"
exit /b 0
