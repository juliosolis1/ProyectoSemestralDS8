# credenciales.py - Datos de conexion (fuera del codigo principal).
# Cambia estos valores por los de tu red y tu PC. No subas este archivo a un repositorio publico.

WIFI_SSID = "ESP32E6"
WIFI_CLAVE = "S3mestral"

# Broker MQTT (Mosquitto en la PC del grupo). Pon la IP de la PC en la red Wi-Fi,
# por ejemplo "192.168.1.50" (en Windows: ipconfig -> Direccion IPv4).
MQTT_BROKER = "10.94.5.148"
MQTT_PUERTO = 1883
MQTT_USUARIO = "esp32"
MQTT_CLAVE = "clave_esp32"

# Token que el dashboard manda con cada comando. Debe ser igual al del servidor.
TOKEN_COMANDOS = "cambia-este-token"

DISPOSITIVO = "objeto-01"
TOPICO_BASE = "utp/ds8/1gs132/grupo1/objeto-01"
