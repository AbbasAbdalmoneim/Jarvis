@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S - debug console
".venv\Scripts\python.exe" main.py --debug
pause
