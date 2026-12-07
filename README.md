# Proyecto N°3 · Sistema IoT de protección de objetos de alto valor

Desarrollo de Software VIII (Python para IoT) · UTP · Grupo 1GS132

Un ESP32 con MicroPython vigila un objeto con un sensor PIR (personas cerca) y un sensor infrarrojo (objeto en su lugar). Distingue entre una aproximación y un retiro, decide la alarma en el propio dispositivo y envía estados y eventos en JSON por MQTT a una PC. La PC guarda todo en SQLite y muestra un dashboard web con historial y configuración.

```
ESP32 ──Wi-Fi/MQTT──> Mosquitto (PC) ──> servidor Python ──> SQLite ──> dashboard web
  ^                                                                       │
  └──────────────── comandos (armar, modo, reglas, confirmar) ────────────┘
```

## Carpetas

| Carpeta | Qué tiene |
| --- | --- |
| `ESP32_Thonny/` | Código MicroPython del ESP32 (se carga con Thonny) |
| `Dashboard_Servidor/` | Servidor Python: suscriptor MQTT, base de datos SQLite y dashboard Flask |
| `Dashboard_Servidor/mosquitto/` | Configuración del broker Mosquitto con usuario y clave |

### ESP32_Thonny/

| Archivo | Qué hace |
| --- | --- |
| `main.py` | Ciclo principal orientado a eventos; publica estado, eventos y lecturas |
| `config.py` | Pines del ESP32 |
| `credenciales.py` | Wi-Fi, broker, usuario MQTT y token (fuera del código principal) |
| `sensores.py` | PIR, sensor IR y botón con interrupciones, antirrebote y estabilización |
| `reglas.py` + `reglas.json` | Reglas configurables y motor de reglas (modo, hora y sensores) |
| `alarmas.py` | Máquina de estados y niveles de severidad 0–3; atiende los comandos |
| `actuadores.py` | Semáforo de LEDs y buzzer (PWM) sin bloquear el programa |
| `red.py` | Wi-Fi y MQTT con reconexión automática y último deseo |
| `almacen.py` | Guarda los mensajes sin conexión (`pendientes.jsonl`) y los reenvía |
| `reloj.py` | Hora de Panamá por NTP |
| `eventos.py` | Historial local y formato JSON de cada evento |
| `pantalla.py`, `ssd1306.py` | Pantalla OLED |
| `mqtt_simple.py` | Cliente MQTT liviano (no depende del firmware) |
| `prueba_hardware.py` | Prueba rápida de cada pieza antes de correr `main.py` |

### Dashboard_Servidor/

| Archivo | Qué hace |
| --- | --- |
| `app.py` | Dashboard web (Flask): panel, historial, configuración, bitácora, usuarios |
| `bd.py` | Esquema SQLite (tablas, vistas, índices) y consultas |
| `mqtt_servidor.py` | Suscriptor MQTT (paho-mqtt) que guarda todo y envía los comandos |
| `credenciales_servidor.py` | Broker, token, clave de sesión y usuario inicial |

## Tópicos MQTT

Base: `utp/ds8/1gs132/grupo1/objeto-01`

| Tópico | Dirección | Retenido | Contenido |
| --- | --- | --- | --- |
| `/estado` | ESP32 → servidor | Sí | Estado del sistema y del dispositivo, cada 15 s y en cada cambio |
| `/eventos` | ESP32 → servidor | No | Cada evento con hora, tipo, severidad, nivel y usuario |
| `/alertas` | ESP32 → servidor | No | Solo eventos de severidad alerta o crítica |
| `/lecturas` | ESP32 → servidor | No | Cada cambio de un sensor |
| `/reglas` | ESP32 → servidor | Sí | Reglas activas, versión y quién las cambió |
| `/conexion` | ESP32 → servidor | Sí | online / offline (último deseo) |
| `/cmd` | servidor → ESP32 | No | Comandos del dashboard con usuario y token |
| `/cmd/resp` | ESP32 → servidor | No | Respuesta a cada comando |

## Base de datos (SQLite)

Tablas: `usuarios`, `dispositivos`, `tipos_evento`, `eventos`, `lecturas`, `estados`, `comandos`, `reglas`, `auditoria`.
Vistas: `vista_historial`, `vista_resumen_diario`, `vista_ultimo_estado`, `vista_comandos`.

## Cómo ejecutar

1. Instalar [Mosquitto](https://mosquitto.org/download/) y [Python 3](https://www.python.org/downloads/) en la PC.
2. `Dashboard_Servidor/mosquitto/crear_claves.bat` (una sola vez) y luego `Dashboard_Servidor/mosquitto/iniciar_mosquitto.bat`.
3. `Dashboard_Servidor/iniciar_servidor.bat` y abrir http://localhost:5000 (usuario inicial `admin` / `admin123`).
4. En `ESP32_Thonny/credenciales.py` poner el Wi-Fi y la IP de la PC; cargar la carpeta `ESP32_Thonny/` al ESP32 con Thonny.

> Prototipo educativo: no reemplaza un sistema de seguridad profesional. Protege objetos, no vigila personas: no usa cámaras ni micrófonos y solo registra eventos con su hora.

## Documentación

El informe técnico final (con el manual de usuario del dashboard en el Anexo A) se entrega junto a este repositorio.

## Credenciales

`ESP32_Thonny/credenciales.py` y `Dashboard_Servidor/credenciales_servidor.py` vienen con valores de ejemplo. Pon los datos reales de tu red solo en tu copia local y no los subas al repositorio.

## Integrantes

Abraham Alcedo · Andrea Torrento · Silvana Kamal · Mayker Saucedo · Julio Solís
