@echo off
chcp 65001 >nul
cd /d "%~dp0"
title J.A.R.V.I.S - Setup
echo ======================================================
echo                J.A.R.V.I.S  -  SETUP
echo ======================================================
echo.

rem ---- find Python 3.12 / 3.13 / 3.11 --------------------------------
set "PY="
for %%V in (3.12 3.13 3.11) do (
    if not defined PY (
        py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
    )
)
if not defined PY (
    python -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,13)" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [X] Python 3.11 - 3.13 not found.
    echo     Install Python 3.12 from https://www.python.org/downloads/
    echo     and tick "Add python.exe to PATH" during install. Then run setup.bat again.
    pause
    exit /b 1
)
echo [1/5] Using %PY%

rem ---- virtual environment --------------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [2/5] Creating virtual environment...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
) else (
    echo [2/5] Virtual environment already exists
)
set "VPY=%~dp0.venv\Scripts\python.exe"

echo [3/5] Installing packages (a few minutes)...
"%VPY%" -m pip install --upgrade pip >nul
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

rem ---- NVIDIA GPU libraries for fast speech recognition ----------------
where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo [4/5] No NVIDIA GPU found - speech recognition will use the CPU.
) else (
    echo [4/5] NVIDIA GPU found - installing CUDA libraries ^(about 1 GB^)...
    "%VPY%" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
)

if not exist ".env" copy ".env.example" ".env" >nul

echo.
echo ======================================================
echo  Self-check (downloads the speech models once, ~1.7 GB)
echo ======================================================
set "JARVIS_SETUP=1"
"%VPY%" check.py

rem ---- sign in (Pro subscription) or API key ---------------------------
findstr /r /c:"^JARVIS_BRAIN=api" ".env" >nul
if not errorlevel 1 goto :apikey
echo.
echo [5/5] Sign in with your Claude Pro account (one time) - a browser page opens...
"%VPY%" -m jarvis.login --setup
if errorlevel 1 goto :notsigned
goto :launch

:apikey
findstr /r /c:"^ANTHROPIC_API_KEY=sk-" ".env" >nul
if not errorlevel 1 goto :launch
echo.
echo [5/5] Paste your Claude API key (from https://platform.claude.com - API keys)
set /p "APIKEY=      key: "
if "%APIKEY%"=="" goto :notsigned
powershell -NoProfile -Command "$p='.env'; $c=Get-Content $p -Encoding UTF8; $c=$c -replace '^ANTHROPIC_API_KEY=.*','ANTHROPIC_API_KEY=%APIKEY%'; [IO.File]::WriteAllLines((Resolve-Path $p), $c)"

:launch
echo.
echo ======================================================
echo  All set. Starting J.A.R.V.I.S ...
echo  Look for the round icon next to the clock, then say: Jarvis!
echo ======================================================
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py"
pause
exit /b 0

:notsigned
echo.
echo [!] Sign-in not finished. Run login.bat, then run.bat.
pause
exit /b 1

:fail
echo.
echo [X] Something failed above. Take a screenshot of the error.
pause
exit /b 1
