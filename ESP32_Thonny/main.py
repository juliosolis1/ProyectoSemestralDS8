# main.py - Sistema IoT de proteccion de objetos de alto valor (ESP32 + MicroPython)
# Proyecto N°3 - Desarrollo de Software VIII
#
# Boton fisico (como en el Entregable 1):
#   - Mantener 2 s : armar / desarmar
#   - Presion corta: confirmar un aviso o alarma; desarmar durante la gracia
# Desde el dashboard: armar, desarmar, cambiar modo, confirmar, silenciar y cambiar reglas.
import time
import gc
import config
import reloj
from reglas import Reglas
from sensores import SensorObjeto, SensorPresencia, Boton
from actuadores import Actuadores
from eventos import Historial
from pantalla import Pantalla
from alarmas import GestorAlarmas
from almacen import Almacen

ESTADO_CADA_MS = 15000

try:
    import credenciales as cred
except ImportError:
    cred = None
    print("[RED] Sin credenciales.py: el sistema funciona sin Wi-Fi")


def crear_sistema():
    reglas = Reglas(config.ARCHIVO_REGLAS)
    cfg = reglas.cfg
    act = Actuadores(config.PIN_LED_ROJO, config.PIN_LED_AMARILLO,
                     config.PIN_LED_VERDE, config.PIN_BUZZER)
    pantalla = Pantalla(config.PIN_SDA, config.PIN_SCL, config.OLED_ANCHO, config.OLED_ALTO)
    obj = SensorObjeto(config.PIN_IR, cfg["ir_activo_bajo"], cfg["ir_antirrebote_ms"])
    pir = SensorPresencia(config.PIN_PIR, cfg["pir_estabilizacion_s"], cfg["persistencia_s"])
    boton = Boton(config.PIN_BOTON, config.BOTON_LARGO_MS)
    disp = cred.DISPOSITIVO if cred else "objeto-01"
    hist = Historial(disp, config.ARCHIVO_EVENTOS)
    gestor = GestorAlarmas(reglas, act, hist, obj, pir, cred.TOKEN_COMANDOS if cred else None)
    hist.contexto = gestor.contexto
    s = {"reglas": reglas, "act": act, "pantalla": pantalla, "obj": obj, "pir": pir,
         "boton": boton, "hist": hist, "gestor": gestor, "red": None, "disp": disp,
         "t_estado": time.ticks_ms(), "estado_pendiente": True}

    if cred:
        from red import Red
        red = Red(cred, Almacen(),
                  al_comando=gestor.comando,
                  al_evento=lambda tipo, sev, det: hist.registrar(tipo, sev, gestor.modo, det),
                  al_conectar=lambda: publicar_todo(s))
        s["red"] = red
        gestor.red = red
        hist.al_registrar = lambda ev: publicar_evento(s, ev)
        gestor.al_cambiar = lambda: s.update(estado_pendiente=True)
        gestor.al_cambiar_reglas = lambda: publicar_reglas(s)
    return s


# ---------- publicaciones MQTT ----------
def publicar_evento(s, ev):
    red = s["red"]
    if ev["tipo"] == "conexion" and not red.mqtt_ok:
        return                      # no guardar avisos de red que nadie veria
    red.publicar("eventos", ev)
    if ev["severidad"] in ("alerta", "critica"):
        red.publicar("alertas", ev, guardar=False)


def publicar_lectura(s, sensor, valor, texto):
    if s["red"]:
        s["red"].publicar("lecturas", {"dispositivo": s["disp"], "sensor": sensor, "valor": valor,
                                       "texto": texto, "ts": reloj.iso(), "epoch": reloj.epoch()})


def publicar_reglas(s):
    if s["red"]:
        cfg = s["reglas"].cfg
        s["red"].publicar("reglas", {"dispositivo": s["disp"], "version": cfg["version"], "reglas": cfg,
                                     "cambiado_por": s["gestor"].reglas_cambiadas_por,
                                     "ts": reloj.iso()}, retener=True, guardar=False)


def publicar_estado(s, ahora):
    red = s["red"]
    if not red:
        return
    datos = {"dispositivo": s["disp"], "ts": reloj.iso()}
    datos.update(s["gestor"].estado_dict(ahora))
    datos["dispositivo_estado"] = {
        "uptime_s": ahora // 1000, "memoria_libre": gc.mem_free(), "rssi_dbm": red.rssi(),
        "wifi": red.wifi_ok, "mqtt": red.mqtt_ok, "ultima_conexion": red.ultima_conexion,
        "pendientes": red.almacen.cantidad}
    red.publicar("estado", datos, retener=True, guardar=False)


def publicar_todo(s):
    publicar_reglas(s)
    s["estado_pendiente"] = True


# ---------- ciclo ----------
def paso(s, ahora):
    """Un ciclo del programa. Si algo falla, se informa y el sistema sigue."""
    try:
        modo = s["reglas"].modo_efectivo(ahora)
        ev_obj = s["obj"].actualizar(ahora)
        ev_pir = s["pir"].actualizar(ahora)
        ev_btn = s["boton"].actualizar(ahora)
        accion_h = s["reglas"].accion_horario()
        s["gestor"].procesar(ahora, modo, ev_obj, ev_pir, ev_btn, accion_h)
        if ev_obj:
            publicar_lectura(s, "objeto", 1 if ev_obj == "regreso" else 0,
                             "en_su_lugar" if ev_obj == "regreso" else "retirado")
        for ev in ev_pir:
            if ev in ("presencia", "paso", "aviso_fin"):
                publicar_lectura(s, "presencia", 1 if ev == "presencia" else 0,
                                 "presencia" if ev == "presencia" else "vacia")
        if ev_obj or ev_pir:
            s["estado_pendiente"] = True
    except Exception as e:
        print("[ERROR] en el ciclo:", e)
    s["act"].actualizar(ahora)
    if s["red"]:
        try:
            s["red"].actualizar(ahora)
            if s["estado_pendiente"] or time.ticks_diff(ahora, s["t_estado"]) >= ESTADO_CADA_MS:
                s["estado_pendiente"] = False
                s["t_estado"] = ahora
                publicar_estado(s, ahora)
        except Exception as e:
            print("[ERROR] en la red:", e)


def ejecutar():
    print("=== Sistema de proteccion de objetos de alto valor ===")
    s = crear_sistema()
    s["act"].bip(1, 2500, 120)
    s["hist"].registrar("inicio", "info", s["reglas"].cfg["modo"], "Sistema encendido")
    print("Objeto en su lugar:", s["obj"].presente)
    print("Esperando que el PIR se estabilice (%d s)..." % s["reglas"].cfg["pir_estabilizacion_s"])
    t_pantalla = time.ticks_ms()
    t_memoria = time.ticks_ms()
    try:
        while True:
            ahora = time.ticks_ms()
            paso(s, ahora)
            if time.ticks_diff(ahora, t_pantalla) >= 250:
                t_pantalla = ahora
                titulo, lineas = s["gestor"].pantalla(ahora)
                s["pantalla"].mostrar(titulo, lineas)
            if time.ticks_diff(ahora, t_memoria) >= 60000:
                t_memoria = ahora
                gc.collect()
            time.sleep_ms(10)
    except KeyboardInterrupt:
        print("Programa detenido")
    finally:
        s["act"].apagar()
        if s["pantalla"].oled:
            try:
                s["pantalla"].oled.fill(0)
                s["pantalla"].oled.show()
            except Exception:
                pass


ejecutar()
