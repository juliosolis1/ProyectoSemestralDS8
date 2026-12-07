@echo off
REM Inicia el broker con la configuracion del proyecto. Deja esta ventana abierta.
cd /d "%~dp0"
net stop mosquitto >nul 2>&1
"C:\Program Files\mosquitto\mosquitto.exe" -c mosquitto.conf -v
pause
