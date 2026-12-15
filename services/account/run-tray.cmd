@echo off
setlocal
set ZENOLITH_API=http://127.0.0.1:8787
set ZENOLITH_API_TOKEN_FILE=C:\ProgramData\ZenolithAI\api.token
set ZENOLITH_BROWSER_PROFILE=C:\Users\ZenolithAI\AppData\Local\ZenolithAI\browser-profile
set ZENOLITH_ROLE=tray
set ZENOLITH_SESSION=desktop
cd /d "%~dp0..\.."
"%~dp0..\..\.venv\Scripts\python.exe" "%~dp0..\tray.py"
