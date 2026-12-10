@echo off
setlocal
cd /d "%~dp0"
echo === SecureDT MEC Edge Agent - clean build artifacts ===
echo This removes the "build" folder and __pycache__ only.
echo It does NOT delete source files or ..\dist\SecureDT_Edge_Agent.exe.
if exist "build" rmdir /s /q "build"
for /d /r %%D in (__pycache__) do @if exist "%%D" rmdir /s /q "%%D"
del /q /s *.pyc >nul 2>nul
echo [OK] Cleaned.
exit /b 0
