@echo off
setlocal
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo Error: uv is required. Install uv, then run this script again. 1>&2
    exit /b 1
)

uv venv --python 3.11 --allow-existing .venv
if errorlevel 1 exit /b %errorlevel%

uv pip install --python .venv\Scripts\python.exe -r requirements.txt
if errorlevel 1 exit /b %errorlevel%

".venv\Scripts\python.exe" extract_blueprints.py %*
exit /b %errorlevel%
