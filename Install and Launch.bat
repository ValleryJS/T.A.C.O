@echo off
cd /d "%~dp0"
where py >nul 2>nul || (echo Install Python 3.12 from python.org first. & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
 py -3.12 -m venv .venv || (pause & exit /b 1)
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || (pause & exit /b 1)
.venv\Scripts\python.exe launcher.pyw
if errorlevel 1 pause
