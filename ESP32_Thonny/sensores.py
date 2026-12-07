# sensores.py - Lectura del sensor IR (objeto), PIR (presencia) y boton.
# Cada sensor usa una interrupcion (IRQ) para registrar sus cambios con la hora,
# y un filtro en el ciclo principal para evitar detecciones falsas.
from machine import Pin
import time

MAX_REGISTRO_IRQ = 20


class SensorObjeto:
    """Sensor infrarrojo de obstaculos: dice si el objeto esta en su lugar.
    El modulo da LOW cuando tiene algo delante (objeto presente)."""

    def __init__(self, num_pin, activo_bajo=True, antirrebote_ms=300):
        self.pin = Pin(num_pin, Pin.IN)
        self.activo_bajo = activo_bajo
        self.antirrebote_ms = antirrebote_ms
        self.registro_irq = []          # [(ticks_ms, valor_crudo), ...]
        ahora = time.ticks_ms()
        self._crudo = self._leer()
        self._t_crudo = ahora
        self.presente = self._crudo     # valor ya filtrado
        self.pin.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self._irq)

    def _leer(self):
        v = self.pin.value()
        return (v == 0) if self.activo_bajo else (v == 1)

    def _irq(self, pin):
        # Interrupcion: solo guarda el cambio y la hora (rapido y corto)
        self._crudo = self._leer()
        self._t_crudo = time.ticks_ms()
        self.registro_irq.append((self._t_crudo, self._crudo))
        if len(self.registro_irq) > MAX_REGISTRO_IRQ:
            self.registro_irq.pop(0)

    def actualizar(self, ahora):
        """Devuelve 'retiro', 'regreso' o None (con antirrebote)."""
        crudo = self._leer()            # respaldo por si se perdio una IRQ
        if crudo != self._crudo:
            self._crudo = crudo
            self._t_crudo = ahora
        if crudo != self.presente and time.ticks_diff(ahora, self._t_crudo) >= self.antirrebote_ms:
            self.presente = crudo
            return "regreso" if crudo else "retiro"
        return None


class SensorPresencia:
    """PIR HC-SR501: detecta personas en el area.
    - Ignora todo durante la estabilizacion al encender.
    - Solo es 'aproximacion' si la presencia dura >= persistencia_s."""

    def __init__(self, num_pin, estabilizacion_s=30, persistencia_s=5):
        self.pin = Pin(num_pin, Pin.IN)
        self.estabilizacion_ms = estabilizacion_s * 1000
        self.persistencia_ms = persistencia_s * 1000
        self.t_inicio = time.ticks_ms()
        self.listo = False
        self.activo = False             # hay presencia ahora
        self.persistente = False        # la presencia ya cuenta como aproximacion
        self._t_alto = None
        self.registro_irq = []
        self.pin.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self._irq)

    def _irq(self, pin):
        self.registro_irq.append((time.ticks_ms(), pin.value()))
        if len(self.registro_irq) > MAX_REGISTRO_IRQ:
            self.registro_irq.pop(0)

    def segundos_para_listo(self, ahora):
        falta = self.estabilizacion_ms - time.ticks_diff(ahora, self.t_inicio)
        return max(0, (falta + 999) // 1000)

    def actualizar(self, ahora):
        """Devuelve una lista de eventos: 'pir_listo', 'presencia',
        'aproximacion', 'paso', 'aviso_fin'."""
        eventos = []
        if not self.listo:
            if time.ticks_diff(ahora, self.t_inicio) >= self.estabilizacion_ms:
                self.listo = True
                eventos.append("pir_listo")
            else:
                return eventos
        v = self.pin.value()
        if v and self._t_alto is None:
            self._t_alto = ahora
            self.activo = True
            eventos.append("presencia")
        elif v and not self.persistente and time.ticks_diff(ahora, self._t_alto) >= self.persistencia_ms:
            self.persistente = True
            eventos.append("aproximacion")
        elif not v and self._t_alto is not None:
            eventos.append("aviso_fin" if self.persistente else "paso")
            self._t_alto = None
            self.activo = False
            self.persistente = False
        return eventos


class Boton:
    """Boton entre el pin y 3V3 (pull-down interno: presionado = 1).
    Un boton no tiene polo + o -: da igual cual pata va a 3V3.
    Devuelve 'corto' al soltar o 'largo' si se mantiene presionado."""

    def __init__(self, num_pin, largo_ms=2000, antirrebote_ms=40):
        self.pin = Pin(num_pin, Pin.IN, Pin.PULL_DOWN)
        self.largo_ms = largo_ms
        self.antirrebote_ms = antirrebote_ms
        self.estado = 0
        self._crudo = 0
        self._t_crudo = time.ticks_ms()
        self._t_presion = None
        self._largo_emitido = False
        self.pin.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self._irq)

    def _irq(self, pin):
        self._crudo = pin.value()
        self._t_crudo = time.ticks_ms()

    def actualizar(self, ahora):
        crudo = self.pin.value()
        if crudo != self._crudo:
            self._crudo = crudo
            self._t_crudo = ahora
        if crudo != self.estado and time.ticks_diff(ahora, self._t_crudo) >= self.antirrebote_ms:
            self.estado = crudo
            if crudo:
                self._t_presion = ahora
                self._largo_emitido = False
            elif self._t_presion is not None and not self._largo_emitido:
                self._t_presion = None
                return "corto"
        if (self.estado and not self._largo_emitido and self._t_presion is not None
                and time.ticks_diff(ahora, self._t_presion) >= self.largo_ms):
            self._largo_emitido = True
            return "largo"
        return None
