@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
"runtime\python\python.exe" -IB -u -X utf8 "app\launch.py" --reset-admin
pause
