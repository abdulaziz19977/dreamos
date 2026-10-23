@echo off
cd /d %~dp0
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate
pip install -q -r requirements.txt
if not exist .venv\.pw_done ( python -m playwright install chromium && echo done> .venv\.pw_done )
python run.py
pause
