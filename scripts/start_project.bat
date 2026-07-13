@echo off

echo ===============================
echo Starting AI Query Engine...
echo ===============================

start cmd /k "cd /d %~dp0..\backend && call venv\Scripts\activate && uvicorn main:app --reload"

timeout /t 2 >nul

start cmd /k "cd /d %~dp0..\frontend && npm run dev"

echo.
echo Backend  : http://127.0.0.1:8000
echo Frontend : http://localhost:5173

pause