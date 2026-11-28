@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S - pick a voice
".venv\Scripts\python.exe" -m jarvis.voices
pause
