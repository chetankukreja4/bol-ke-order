@echo off
rem Finale demo: fresh demo data, then the app on http://localhost:8000 (see scripts\demo.py)
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\demo.py %*
pause
