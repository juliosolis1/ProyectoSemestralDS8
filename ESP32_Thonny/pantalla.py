# pantalla.py - Pantalla OLED SSD1306 por I2C. Si no la encuentra,
# el sistema sigue funcionando sin pantalla (y lo avisa en la consola).
from machine import Pin, I2C


class Pantalla:
    def __init__(self, pin_sda, pin_scl, ancho=128, alto=64):
        self.oled = None
        try:
            i2c = I2C(0, sda=Pin(pin_sda), scl=Pin(pin_scl), freq=400000)
            encontrados = i2c.scan()
            if 0x3C in encontrados:
                direccion = 0x3C
            elif 0x3D in encontrados:
                direccion = 0x3D
            else:
                print("[OLED] No encontrada. Dispositivos I2C:", [hex(d) for d in encontrados])
                print("[OLED] Revisa SDA->D21, SCL->D22, VCC->3V3, GND->GND")
                return
            from ssd1306 import SSD1306_I2C
            self.oled = SSD1306_I2C(ancho, alto, i2c, direccion)
            print("[OLED] Lista en", hex(direccion))
        except Exception as e:
            print("[OLED] Error al iniciar:", e)
            self.oled = None

    def mostrar(self, titulo, lineas):
        if not self.oled:
            return
        try:
            o = self.oled
            o.fill(0)
            titulo = titulo[:16]
            o.fill_rect(0, 0, 128, 11, 1)
            o.text(titulo, (128 - 8 * len(titulo)) // 2, 2, 0)
            y = 16
            for linea in lineas[:4]:
                o.text(linea[:16], 0, y, 1)
                y += 12
            o.show()
        except Exception as e:
            print("[OLED] Error al dibujar:", e)
