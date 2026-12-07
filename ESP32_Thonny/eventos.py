# eventos.py - Historial de eventos con el formato JSON del Entregable 1.
# Cada evento se imprime en la consola, se guarda en eventos.csv y se avisa a red.py.
import os
import time
import reloj

MAX_CSV_BYTES = 20000
NIVEL = {"info": 0, "aviso": 1, "alerta": 2, "critica": 3}


def hora_texto():
    if reloj.valida():
        t = reloj.local()
        return "%02d:%02d:%02d" % (t[3], t[4], t[5])
    return "T+%ds" % (time.ticks_ms() // 1000)


class Historial:
    def __init__(self, dispositivo="objeto-01", archivo="eventos.csv", maximo=30):
        self.dispositivo = dispositivo
        self.archivo = archivo
        self.maximo = maximo
        self.lista = []
        self.seq = 0
        # identificador de este arranque, para que los id de evento no se repitan
        try:
            self.arranque = "%02x%02x" % tuple(os.urandom(2))
        except Exception:
            self.arranque = "%04x" % (time.ticks_ms() & 0xFFFF)
        self.al_registrar = None        # funcion(evento) que pone main.py (envia por MQTT)
        self.contexto = None            # funcion() -> dict con modo, estado, armado

    def registrar(self, tipo, severidad, modo, detalle="", usuario=None):
        self.seq += 1
        ctx = self.contexto() if self.contexto else {}
        ev = {"id": "%s-%s-%d" % (self.dispositivo, self.arranque, self.seq),
              "dispositivo": self.dispositivo, "tipo": tipo, "severidad": severidad,
              "nivel": NIVEL.get(severidad, 0), "detalle": detalle, "modo": modo,
              "estado": ctx.get("estado"), "armado": ctx.get("armado"),
              "usuario": usuario, "ts": reloj.iso(), "epoch": reloj.epoch(),
              "hora_valida": reloj.valida()}
        self.lista.append(ev)
        if len(self.lista) > self.maximo:
            self.lista.pop(0)
        print("[%s] %-8s %-16s %s" % (hora_texto(), severidad.upper(), tipo, detalle))
        self._guardar_csv(ev)
        if self.al_registrar:
            try:
                self.al_registrar(ev)
            except Exception as e:
                print("[EVENTOS] No se pudo enviar:", e)
        return ev

    def _guardar_csv(self, ev):
        try:
            try:
                if os.stat(self.archivo)[6] > MAX_CSV_BYTES:
                    try:
                        os.remove(self.archivo + ".old")
                    except OSError:
                        pass
                    os.rename(self.archivo, self.archivo + ".old")
                nuevo = False
            except OSError:
                nuevo = True
            with open(self.archivo, "a") as f:
                if nuevo:
                    f.write("ts,tipo,severidad,modo,detalle\n")
                f.write("%s,%s,%s,%s,%s\n" % (ev["ts"], ev["tipo"], ev["severidad"],
                                              ev["modo"], ev["detalle"].replace(",", ";")))
        except OSError as e:
            print("[EVENTOS] No se pudo escribir el CSV:", e)
