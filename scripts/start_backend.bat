@echo off

cd /d ..\backend

call venv\Scripts\activate

uvicorn main:app --reload

pause