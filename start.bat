@echo off
cd /d "%~dp0"
start "CloudSwift Backend" ".venv\Scripts\python.exe" -m uvicorn api:app --host 127.0.0.1 --port 8000
timeout /t 5 /nobreak >nul
".venv\Scripts\python.exe" -m streamlit run frontend.py --server.port 8501
pause
