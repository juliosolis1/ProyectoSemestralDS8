@echo off
REM Crea el archivo de claves del broker: usuario "esp32" y usuario "servidor".
REM Escribe las MISMAS claves que pusiste en credenciales.py (ESP32) y credenciales_servidor.py.
cd /d "%~dp0"
echo Clave para el usuario esp32 (por defecto clave_esp32):
"C:\Program Files\mosquitto\mosquitto_passwd.exe" -c passwd esp32
echo Clave para el usuario servidor (por defecto clave_servidor):
"C:\Program Files\mosquitto\mosquitto_passwd.exe" passwd servidor
echo Listo. Archivo passwd creado.
pause
