@echo off
python -m pip install -r requirements.txt
start "" http://localhost:8080
python server.py
pause
