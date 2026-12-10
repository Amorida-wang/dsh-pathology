@echo off
rem Double-click launcher: bypasses the PowerShell execution policy for start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
pause