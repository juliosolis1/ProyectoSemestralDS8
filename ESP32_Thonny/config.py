# config.py - Pines del hardware (ESP32 DevKit V1 de 30 pines)
#
# Fila que va DENTRO de la protoboard: 3V3, GND, D15, D2, D4 ... D18, D19 ... D23
# Fila que queda AFUERA (cables macho-hembra): VIN, D34, D35

# --- Semaforo (modulo de LEDs, enchufado directo en la protoboard) ---
PIN_LED_ROJO = 15       # pata R del modulo
PIN_LED_AMARILLO = 2    # pata Y del modulo (tambien prende el LED azul de la placa)
PIN_LED_VERDE = 4       # pata G del modulo

# --- Actuador y boton (cables macho-macho) ---
PIN_BUZZER = 18         # pata + del buzzer
PIN_BOTON = 19          # boton entre D19 y 3V3 (pull-down interno)

# --- Sensores (cables macho-hembra, puente en columnas 18-20) ---
PIN_PIR = 34            # OUT del PIR HC-SR501 (VCC a VIN = 5 V)
PIN_IR = 35             # OUT del sensor IR de obstaculos (VCC a 3V3)

# --- Pantalla OLED I2C (macho-macho desde la fila de adentro) ---
PIN_SDA = 21
PIN_SCL = 22
OLED_ANCHO = 128
OLED_ALTO = 64

# --- Varios ---
ARCHIVO_REGLAS = "reglas.json"
ARCHIVO_EVENTOS = "eventos.csv"
BOTON_LARGO_MS = 2000   # mantener el boton 2 s = cambiar de modo
