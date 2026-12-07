# reloj.py - Hora de Panama (UTC-5) sincronizada por NTP cuando hay Wi-Fi.
import time

ZONA_S = -5 * 3600            # Panama: UTC-5, sin horario de verano
ZONA_TXT = "-05:00"
# Algunas versiones de MicroPython cuentan los segundos desde el 2000 y no desde 1970
_DESDE_1970 = 0 if time.gmtime(0)[0] == 1970 else 946684800
_sincronizado = False


def sincronizar():
    """Pone el reloj en hora con NTP. Devuelve True si funciono."""
    global _sincronizado
    try:
        import ntptime
        ntptime.settime()          # deja el reloj interno en hora UTC
        _sincronizado = True
        return True
    except Exception as e:
        print("[RELOJ] No se pudo sincronizar:", e)
        return False


def valida():
    return _sincronizado or time.gmtime()[0] >= 2024


def epoch():
    """Segundos desde 1970 (formato Unix), como en el Entregable 1."""
    return time.time() + _DESDE_1970


def local():
    """Tupla de hora local de Panama: (anio, mes, dia, hora, min, seg, dia_semana, dia_anio)."""
    return time.gmtime(time.time() + ZONA_S)


def iso():
    t = local()
    return "%04d-%02d-%02dT%02d:%02d:%02d%s" % (t[0], t[1], t[2], t[3], t[4], t[5], ZONA_TXT)


def hhmm():
    t = local()
    return "%02d:%02d" % (t[3], t[4])
