# prueba_hardware.py - Prueba rapida de cada pieza ANTES de correr main.py
# En Thonny: abre este archivo y dale Run (F5). No hace falta guardarlo en el ESP32.
# (Necesita ssd1306.py ya guardado en el ESP32 para probar la pantalla.)
from machine import Pin, PWM, I2C
import time

LED_R, LED_Y, LED_G = 15, 2, 4
BUZZER = 18
BOTON = 19
PIR = 34
IR = 35
SDA, SCL = 21, 22

print("\n=== PRUEBA DE HARDWARE ===")

# 1) Pantalla OLED
print("\n[1] OLED (SDA=D21, SCL=D22)")
oled = None
try:
    i2c = I2C(0, sda=Pin(SDA), scl=Pin(SCL), freq=400000)
    encontrados = i2c.scan()
    print("    Dispositivos I2C:", [hex(d) for d in encontrados])
    if 0x3C in encontrados or 0x3D in encontrados:
        from ssd1306 import SSD1306_I2C
        oled = SSD1306_I2C(128, 64, i2c, 0x3C if 0x3C in encontrados else 0x3D)
        oled.fill(0)
        oled.text("PRUEBA OK", 28, 28)
        oled.show()
        print("    OK: la pantalla debe decir PRUEBA OK")
    else:
        print("    FALLA: no aparece 0x3c. Revisa SDA/SCL (no invertidos), VCC a 3V3 y GND")
except Exception as e:
    print("    FALLA:", e)

# 2) LEDs
print("\n[2] Semaforo: rojo, amarillo y verde, 1 s cada uno")
leds = [("rojo", Pin(LED_R, Pin.OUT)), ("amarillo", Pin(LED_Y, Pin.OUT)), ("verde", Pin(LED_G, Pin.OUT))]
for nombre, led in leds:
    print("    Prendiendo", nombre)
    led.value(1)
    time.sleep(1)
    led.value(0)
print("    Si prendio otro color o ninguno, el semaforo esta corrido de columna")

# 3) Buzzer
print("\n[3] Buzzer: 3 pitidos")
bz = PWM(Pin(BUZZER), freq=2000)
for f in (1500, 2000, 2500):
    bz.freq(f)
    bz.duty_u16(32768)
    time.sleep_ms(250)
    bz.duty_u16(0)
    time.sleep_ms(200)
bz.deinit()
print("    Si no sono: revisa la pata + en D18 y la pata - en el riel azul")

# 4) Sensores y boton durante 30 s
print("\n[4] Sensores y boton durante 30 s (mueve la mano, quita el objeto, presiona el boton)")
print("    El PIR puede dar lecturas raras el primer minuto despues de encender")
boton = Pin(BOTON, Pin.IN, Pin.PULL_DOWN)
pir = Pin(PIR, Pin.IN)
ir = Pin(IR, Pin.IN)
antes = None
fin = time.ticks_add(time.ticks_ms(), 30000)
while time.ticks_diff(fin, time.ticks_ms()) > 0:
    ahora = (ir.value(), pir.value(), boton.value())
    if ahora != antes:
        print("    IR:", "objeto PRESENTE" if ahora[0] == 0 else "SIN objeto",
              "| PIR:", "MOVIMIENTO" if ahora[1] else "quieto",
              "| Boton:", "PRESIONADO" if ahora[2] else "suelto")
        if oled:
            oled.fill(0)
            oled.text("IR: " + ("OBJETO" if ahora[0] == 0 else "SIN OBJ"), 0, 8)
            oled.text("PIR: " + ("MOVIM." if ahora[1] else "quieto"), 0, 24)
            oled.text("BTN: " + ("PRES." if ahora[2] else "suelto"), 0, 40)
            oled.show()
        antes = ahora
    time.sleep_ms(50)

print("\n=== FIN DE LA PRUEBA ===")
print("Si el boton sale PRESIONADO sin tocarlo, o nunca cambia, sus cables no estan")
print("en las columnas de sus patas o no van en diagonal.")
