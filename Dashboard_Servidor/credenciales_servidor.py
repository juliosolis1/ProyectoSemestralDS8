# credenciales_servidor.py - Datos de conexion del servidor (fuera del codigo principal).
# Cambia estos valores antes de la demostracion. No subas este archivo a un repositorio publico.

# Broker Mosquitto (corre en esta misma PC)
MQTT_BROKER = "10.94.5.148"
MQTT_PUERTO = 1883
MQTT_USUARIO = "servidor"
MQTT_CLAVE = "clave_servidor"

# Debe ser igual a TOKEN_COMANDOS en credenciales.py del ESP32
TOKEN_COMANDOS = "cambia-este-token"

TOPICO_BASE = "utp/ds8/1gs132/grupo1/objeto-01"
DISPOSITIVO = "objeto-01"

# Clave para firmar las sesiones del dashboard (cualquier texto largo y secreto)
CLAVE_SESION = "CUALQUIERFRASELARGA"

# Usuario administrador que se crea solo la primera vez (cambia la clave despues de entrar)
ADMIN_USUARIO = "admin"
ADMIN_CLAVE_INICIAL = "admin123"
