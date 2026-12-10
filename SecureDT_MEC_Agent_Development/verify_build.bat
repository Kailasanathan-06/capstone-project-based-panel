@echo off
setlocal
cd /d "%~dp0"
set EXE=%~dp0..\dist\SecureDT_Edge_Agent.exe
echo === SecureDT MEC Edge Agent - verify build ===
if not exist "%EXE%" (
  echo [FAIL] %EXE% not found. Run build_exe.bat first.
  exit /b 1
)
echo File : %EXE%
for %%A in ("%EXE%") do echo Size : %%~zA bytes
powershell -NoProfile -Command "$s=(Get-AuthenticodeSignature -LiteralPath '%EXE%').Status; Write-Host ('Signature : ' + $s)"
powershell -NoProfile -Command "$h=(Get-FileHash -Algorithm SHA256 -LiteralPath '%EXE%').Hash; Write-Host ('SHA-256 : ' + $h)"
echo Version info:
powershell -NoProfile -Command "(Get-Item '%EXE%').VersionInfo | Format-List FileVersion,ProductVersion,FileDescription,ProductName,OriginalFilename"
echo.
echo Smoke test (--version):
"%EXE%" --version
if errorlevel 1 (
  echo [FAIL] EXE did not start cleanly.
  exit /b 1
)
echo [OK] EXE launches.
exit /b 0
