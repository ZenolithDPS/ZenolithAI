@echo off
setlocal
set ZENOLITH_HOME=C:\Users\ZenolithAI\AppData\Local\ZenolithAI
set ZENOLITH_DB=%ZENOLITH_HOME%\data\zenolith.db
set ZENOLITH_API_TOKEN_FILE=C:\ProgramData\ZenolithAI\api.token
set ZENOLITH_REQUIRE_ACCOUNT=1
set ZENOLITH_ROLE=scheduler
set ZENOLITH_SESSION=background
cd /d "%~dp0..\.."
"%~dp0..\..\.venv\Scripts\python.exe" "%~dp0..\worker.py"
