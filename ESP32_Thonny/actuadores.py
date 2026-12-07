# actuadores.py - Semaforo de LEDs y buzzer, sin bloquear el programa.
# El buzzer se maneja con PWM: suena tanto si es activo como si es pasivo.
from machine import Pin, PWM
import time


class Actuadores:
    def __init__(self, pin_rojo, pin_amarillo, pin_verde, pin_buzzer):
        self.rojo = Pin(pin_rojo, Pin.OUT, value=0)
        self.amarillo = Pin(pin_amarillo, Pin.OUT, value=0)
        self.verde = Pin(pin_verde, Pin.OUT, value=0)
        self.bz = PWM(Pin(pin_buzzer), freq=2000)
        self._duty(0)
        self._freq = 2000
        self._sonando = False
        self.patron = "apagado"
        self.t0 = time.ticks_ms()
        self._bip_n = 0

    def _duty(self, encendido):
        try:
            self.bz.duty_u16(32768 if encendido else 0)
        except AttributeError:              # firmware viejo
            self.bz.duty(512 if encendido else 0)

    def _sonar(self, freq):
        if freq:
            if freq != self._freq:
                self.bz.freq(freq)
                self._freq = freq
            if not self._sonando:
                self._duty(1)
                self._sonando = True
        elif self._sonando:
            self._duty(0)
            self._sonando = False

    def poner(self, patron):
        if patron != self.patron:
            self.patron = patron
            self.t0 = time.ticks_ms()

    def bip(self, veces=1, freq=2500, dur_ms=80, pausa_ms=100):
        """Pitidos cortos de confirmacion (tienen prioridad sobre el patron)."""
        self._bip_ini = time.ticks_ms()
        self._bip_n = veces
        self._bip_f = freq
        self._bip_d = dur_ms
        self._bip_p = pausa_ms

    def actualizar(self, ahora):
        t = time.ticks_diff(ahora, self.t0)
        p = self.patron
        r = a = v = 0
        f = 0
        if p == "desarmado":
            v = (t % 2000) < 150                    # verde: destello lento
        elif p == "salida":
            a = (t % 1000) < 500                    # amarillo parpadea
            f = 2500 if (t % 1000) < 60 else 0      # bip cada segundo
        elif p == "armado":
            v = 1                                   # verde fijo
        elif p == "aviso":
            a = 1                                   # NIVEL 1: amarillo fijo, sin sonido
        elif p == "aviso2":
            a = 1                                   # NIVEL 2 por presencia prolongada
            r = (t % 500) < 250
            f = 2500 if (t % 1000) < 80 else 0
        elif p == "alerta":
            a = 1                                   # NIVEL 2: amarillo fijo + rojo parpadea
            r = (t % 500) < 250
            f = 3000 if (t % 500) < 80 else 0
        elif p == "alarma":
            r = 1                                   # NIVEL 3: rojo fijo + sirena
            f = 1200 if (t % 600) < 300 else 2400
        elif p == "escalada":
            r = (t % 200) < 100
            a = not r
            f = 1500 if (t % 300) < 150 else 3000
        elif p == "alarma_muda":
            r = 1                                   # alarma silenciada desde el dashboard
        elif p == "confirmada":
            r = (t % 1500) < 200                    # silencio, rojo destella
        elif p == "mantenimiento":
            v = 1                                   # verde fijo + amarillo lento
            a = (t % 2000) < 1000

        if self._bip_n:
            e = time.ticks_diff(ahora, self._bip_ini)
            periodo = self._bip_d + self._bip_p
            if e >= periodo * self._bip_n:
                self._bip_n = 0
            else:
                f = self._bip_f if (e % periodo) < self._bip_d else 0

        self.rojo.value(1 if r else 0)
        self.amarillo.value(1 if a else 0)
        self.verde.value(1 if v else 0)
        self._sonar(f)

    def apagar(self):
        self.rojo.value(0)
        self.amarillo.value(0)
        self.verde.value(0)
        self._duty(0)
        self._sonando = False
