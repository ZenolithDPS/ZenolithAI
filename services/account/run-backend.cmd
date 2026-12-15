@echo off
setlocal
set ZENOLITH_HOME=C:\Users\ZenolithAI\AppData\Local\ZenolithAI
set ZENOLITH_DB=%ZENOLITH_HOME%\data\zenolith.db
set ZENOLITH_API_TOKEN_FILE=C:\ProgramData\ZenolithAI\api.token
set ZENOLITH_BROWSER_PROFILE=%ZENOLITH_HOME%\browser-profile
set ZENOLITH_REQUIRE_ACCOUNT=1
set ZENOLITH_ROLE=backend
set ZENOLITH_SESSION=background
cd /d "%~dp0..\.."
"%~dp0..\..\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir "%~dp0..\..\backend" --host 127.0.0.1 --port 8787
