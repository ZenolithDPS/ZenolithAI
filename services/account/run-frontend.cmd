@echo off
setlocal
set ZENOLITH_HOME=C:\Users\ZenolithAI\AppData\Local\ZenolithAI
set ZENOLITH_API_TOKEN_FILE=C:\ProgramData\ZenolithAI\api.token
set ZENOLITH_REQUIRE_ACCOUNT=1
set ZENOLITH_ROLE=frontend
set ZENOLITH_SESSION=background
cd /d "%~dp0..\.."
"%~dp0..\..\.venv\Scripts\python.exe" "%~dp0..\frontend_server.py"
