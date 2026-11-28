@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S - sign in
".venv\Scripts\python.exe" -m jarvis.login
pause
