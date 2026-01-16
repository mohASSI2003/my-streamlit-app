@echo off
setlocal
cd /d %~dp0

start "" http://127.0.0.1:8501
venv\Scripts\python -m streamlit run app.py ^
  --server.address 127.0.0.1 ^
  --server.port 8501 ^
  --server.headless true ^
  --server.fileWatcherType none
