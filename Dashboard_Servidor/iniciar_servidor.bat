@echo off
REM Instala lo necesario (solo la primera vez tarda) e inicia el dashboard.
cd /d "%~dp0"
python -m pip install -r requirements.txt
python app.py
pause
