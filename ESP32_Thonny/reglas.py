# reglas.py - Reglas configurables (reglas.json) y motor de reglas.
# Las reglas se cambian desde el dashboard sin reprogramar el ESP32.
import json
import time
import reloj

MODOS = ["vigilancia", "clase", "mantenimiento"]

POR_DEFECTO = {
    "version": 1,
    "modo": "vigilancia",
    "pir_estabilizacion_s": 60,
    "persistencia_s": 5,
    "ir_antirrebote_ms": 300,
    "ir_activo_bajo": True,
    "tiempo_salida_s": 5,
    "gracia_s": 10,
    "escalamiento_s": 20,
    "escalamientos_max": 3,
    "enfriamiento_s": 30,
    "mantenimiento_max_min": 30,
    "horario_clase": {"activo": False, "inicio": "07:00", "fin": "12:00",
                      "dias": [0, 1, 2, 3, 4], "registrar_presencia": True},
    "armado_auto": {"activo": False, "armar": "18:00", "desarmar": "07:00"},
}

# Limites que acepta cada regla numerica (minimo, maximo)
RANGOS = {
    "pir_estabilizacion_s": (0, 120), "persistencia_s": (1, 60),
    "ir_antirrebote_ms": (50, 2000), "tiempo_salida_s": (0, 60),
    "gracia_s": (0, 300), "escalamiento_s": (5, 600), "escalamientos_max": (0, 10),
    "enfriamiento_s": (0, 600), "mantenimiento_max_min": (1, 240),
}


def hhmm_a_min(texto):
    h, m = texto.split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError
    return h * 60 + m


def _mezclar(base, nuevo):
    for k in nuevo:
        if k in base and isinstance(base[k], dict) and isinstance(nuevo[k], dict):
            _mezclar(base[k], nuevo[k])
        else:
            base[k] = nuevo[k]


def _copia(d):
    return json.loads(json.dumps(d))


def validar(cfg):
    """Devuelve None si todo esta bien, o el texto del primer error."""
    if cfg["modo"] not in MODOS:
        return "modo invalido"
    for k, (mn, mx) in RANGOS.items():
        v = cfg[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not (mn <= v <= mx):
            return "%s fuera de rango (%d-%d)" % (k, mn, mx)
    try:
        hc = cfg["horario_clase"]
        if hhmm_a_min(hc["inicio"]) >= hhmm_a_min(hc["fin"]):
            return "horario_clase: inicio debe ser antes que fin"
        for d in hc["dias"]:
            if d not in range(7):
                return "horario_clase.dias: usa numeros de 0 (lunes) a 6 (domingo)"
        hhmm_a_min(cfg["armado_auto"]["armar"])
        hhmm_a_min(cfg["armado_auto"]["desarmar"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return "hora invalida: usa el formato HH:MM"
    return None


class Reglas:
    def __init__(self, archivo="reglas.json"):
        self.archivo = archivo
        self.cfg = _copia(POR_DEFECTO)
        try:
            with open(archivo) as f:
                _mezclar(self.cfg, json.load(f))
        except (OSError, ValueError) as e:
            print("[REGLAS] No se pudo leer", archivo, "- uso valores por defecto:", e)
            self.guardar()
        if validar(self.cfg):
            print("[REGLAS] reglas.json invalido (%s): uso valores por defecto" % validar(self.cfg))
            self.cfg = _copia(POR_DEFECTO)
        self.modo_previo = "vigilancia"
        self.t_mant = time.ticks_ms()
        self._ultima_auto = None

    def guardar(self):
        try:
            with open(self.archivo, "w") as f:
                json.dump(self.cfg, f)
        except OSError as e:
            print("[REGLAS] Error al guardar:", e)

    def actualizar(self, cambios):
        """Cambios desde el dashboard. Acepta claves planas ({"gracia_s": 15}) o
        agrupadas por modo como en el Entregable 1 ({"vigilancia": {"gracia_s": 15}}).
        Devuelve (ok, mensaje). Si algo esta fuera de rango no cambia nada."""
        if not isinstance(cambios, dict) or not cambios:
            return False, "sin cambios"
        planos = {}
        for k, v in cambios.items():
            if k in ("vigilancia", "clase") and isinstance(v, dict):
                planos.update(v)
            elif k == "mantenimiento" and isinstance(v, dict):
                if "duracion_max_min" in v:
                    planos["mantenimiento_max_min"] = v["duracion_max_min"]
            else:
                planos[k] = v
        for k in planos:
            if k not in POR_DEFECTO or k == "version":
                return False, "regla desconocida: %s" % k
        nuevo = _copia(self.cfg)
        _mezclar(nuevo, planos)
        error = validar(nuevo)
        if error:
            return False, error
        nuevo["version"] = self.cfg["version"] + 1
        modo_antes = self.cfg["modo"]
        self.cfg = nuevo
        if nuevo["modo"] != modo_antes:
            self.cfg["modo"] = modo_antes
            self.poner_modo(nuevo["modo"])
        self.guardar()
        return True, "reglas version %d" % self.cfg["version"]

    # ---------- Modos ----------
    def poner_modo(self, modo):
        if modo not in MODOS:
            return False
        if modo == "mantenimiento" and self.cfg["modo"] != "mantenimiento":
            self.modo_previo = self.cfg["modo"]
            self.t_mant = time.ticks_ms()
        self.cfg["modo"] = modo
        self.guardar()
        return True

    def en_horario_clase(self):
        hc = self.cfg["horario_clase"]
        if not hc["activo"] or not reloj.valida():
            return False
        t = reloj.local()
        if t[6] not in hc["dias"]:
            return False
        ahora = t[3] * 60 + t[4]
        return hhmm_a_min(hc["inicio"]) <= ahora < hhmm_a_min(hc["fin"])

    def modo_efectivo(self, ahora):
        modo = self.cfg["modo"]
        if modo == "mantenimiento":
            limite = self.cfg["mantenimiento_max_min"] * 60000
            if time.ticks_diff(ahora, self.t_mant) >= limite:
                print("[REGLAS] Fin de mantenimiento, vuelvo a", self.modo_previo)
                self.poner_modo(self.modo_previo)
                modo = self.cfg["modo"]
            else:
                return "mantenimiento"
        if modo == "vigilancia" and self.en_horario_clase():
            return "clase"
        return modo

    def minutos_mant_restantes(self, ahora):
        falta = self.cfg["mantenimiento_max_min"] * 60000 - time.ticks_diff(ahora, self.t_mant)
        return max(0, (falta + 59999) // 60000)

    def accion_horario(self):
        """Armado/desarmado automatico por hora (necesita la hora del NTP)."""
        aa = self.cfg["armado_auto"]
        if not aa["activo"] or not reloj.valida():
            return None
        t = reloj.local()
        hhmm = "%02d:%02d" % (t[3], t[4])
        clave = (t[2], hhmm)
        if clave == self._ultima_auto:
            return None
        if hhmm == aa["armar"]:
            self._ultima_auto = clave
            return "armar"
        if hhmm == aa["desarmar"]:
            self._ultima_auto = clave
            return "desarmar"
        return None

    # ---------- Motor de reglas ----------
    def decidir(self, evento, modo, armado):
        """Combina evento + modo + si esta armado -> (severidad, accion).
        Acciones: AVISO, ALERTA, REGRESO, FIN_PRESENCIA, REGISTRAR, IGNORAR."""
        if modo == "mantenimiento":
            return ("info", "IGNORAR" if evento == "presencia" else "REGISTRAR")
        if evento == "presencia":
            return ("info", "IGNORAR")          # aun no es aproximacion
        if evento == "pir_listo":
            return ("info", "REGISTRAR")
        if evento == "retiro":
            return ("alerta", "ALERTA") if armado else ("info", "REGISTRAR")
        if evento == "regreso":
            return ("info", "REGRESO")
        registrar = (modo != "clase") or self.cfg["horario_clase"]["registrar_presencia"]
        if evento == "aproximacion":
            if modo == "vigilancia" and armado:
                return ("aviso", "AVISO")
            return ("info", "REGISTRAR" if registrar else "IGNORAR")
        if evento == "paso":
            return ("info", "REGISTRAR" if registrar else "IGNORAR")
        if evento == "aviso_fin":
            return ("info", "FIN_PRESENCIA")
        return ("info", "REGISTRAR")
