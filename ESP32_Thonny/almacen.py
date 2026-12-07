# almacen.py - Guarda en el ESP32 los mensajes que no se pudieron enviar (sin Wi-Fi o sin broker)
# y los reenvia al reconectar, marcados con "diferido": true.
import json
import os

ARCHIVO = "pendientes.jsonl"
MAXIMO = 300          # para no llenar la memoria del ESP32


class Almacen:
    def __init__(self, archivo=ARCHIVO):
        self.archivo = archivo
        self.cantidad = self._contar()

    def _contar(self):
        try:
            with open(self.archivo) as f:
                return sum(1 for _ in f)
        except OSError:
            return 0

    def guardar(self, topico, datos):
        if self.cantidad >= MAXIMO:
            return False
        try:
            with open(self.archivo, "a") as f:
                f.write(json.dumps({"t": topico, "d": datos}) + "\n")
            self.cantidad += 1
            return True
        except OSError as e:
            print("[ALMACEN] No se pudo guardar:", e)
            return False

    def reenviar(self, publicar):
        """publicar(topico, datos) debe devolver True si se envio. Devuelve cuantos envio."""
        if not self.cantidad:
            return 0
        try:
            with open(self.archivo) as f:
                lineas = f.readlines()
        except OSError:
            self.cantidad = 0
            return 0
        enviados = 0
        for linea in lineas:
            try:
                m = json.loads(linea)
            except ValueError:
                enviados += 1          # linea danada: se descarta
                continue
            m["d"]["diferido"] = True
            if not publicar(m["t"], m["d"]):
                break
            enviados += 1
        resto = lineas[enviados:]
        try:
            if resto:
                with open(self.archivo, "w") as f:
                    for linea in resto:
                        f.write(linea)
            else:
                os.remove(self.archivo)
        except OSError:
            pass
        self.cantidad = len(resto)
        return enviados
