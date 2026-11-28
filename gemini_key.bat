@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S - Gemini voice
".venv\Scripts\python.exe" -m jarvis.gemini_key
pause
