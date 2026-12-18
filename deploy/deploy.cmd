@echo off
rem Double-click to deploy Invendis Catalogue Builder to the Linux server (first installation or update).
rem Same as: powershell -ExecutionPolicy Bypass -File deploy\deploy-to-server.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy-to-server.ps1" %*
echo.
pause
