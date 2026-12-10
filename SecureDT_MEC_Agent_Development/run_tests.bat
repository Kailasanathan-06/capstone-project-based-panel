@echo off
setlocal
cd /d "%~dp0"
echo === SecureDT MEC Edge Agent - run tests ===
python -m unittest discover -s tests -v
if errorlevel 1 (
  echo [FAIL] Tests failed.
  exit /b 1
)
echo [OK] All tests passed.
exit /b 0
