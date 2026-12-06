@echo off
setlocal
set "SCRIPT=%~dp0packaging\install.ps1"
if not exist "%SCRIPT%" set "SCRIPT=%~dp0install.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "CODE=%ERRORLEVEL%"
echo.
pause
exit /b %CODE%
