@echo off
setlocal
cd /d "%~dp0"
echo === SecureDT MEC Edge Agent - development run ===
python agent.py %*
echo.
pause
