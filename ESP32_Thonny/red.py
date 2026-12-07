# red.py - Wi-Fi y MQTT con reconexion automatica, sin detener las alarmas.
# Topicos (Entregable 1): <base>/estado, /eventos, /alertas, /lecturas, /reglas,
# /conexion, /cmd (entrada) y /cmd/resp.
import json
import time
import network
import reloj
from mqtt_simple import MQTTClient

ESPERA_WIFI_MS = 15000
ESPERA_MQTT_MS = 10000
PING_MS = 30000


class Red:
    def __init__(self, cred, almacen, al_comando, al_evento, al_conectar):
        self.cred = cred
        self.base = cred.TOPICO_BASE
        self.almacen = almacen
        self.al_comando = al_comando        # funcion(dict) -> (ok, mensaje)
        self.al_evento = al_evento          # funcion(tipo, severidad, detalle)
        self.al_conectar = al_conectar      # funcion() al quedar conectado al broker
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        self.wifi_ok = False
        self.mqtt_ok = False
        self.cliente = None
        self.ultima_conexion = None
        self.reloj_ok = False
        ahora = time.ticks_ms()
        self.t_wifi = time.ticks_add(ahora, -ESPERA_WIFI_MS)
        self.t_mqtt = time.ticks_add(ahora, -ESPERA_MQTT_MS)
        self.t_ping = ahora
        self.caida_hasta = None
        self.caida_programada = None

    def topico(self, sub):
        return self.base + "/" + sub

    def rssi(self):
        try:
            return self.wlan.status("rssi") if self.wifi_ok else None
        except Exception:
            return None

    def simular_caida(self, segundos):
        """Para la demostracion: corta el Wi-Fi unos segundos (despues de responder el comando)."""
        self.caida_programada = segundos

    def _empezar_caida(self, segundos):
        self.caida_hasta = time.ticks_add(time.ticks_ms(), segundos * 1000)
        self._cerrar_mqtt()
        try:
            self.wlan.disconnect()
        except Exception:
            pass
        self.wifi_ok = False
        self.al_evento("conexion", "aviso", "Caida de Wi-Fi simulada por %d s" % segundos)

    # ---------- ciclo ----------
    def actualizar(self, ahora):
        if self.caida_programada:
            segundos, self.caida_programada = self.caida_programada, None
            self._empezar_caida(segundos)
        if self.caida_hasta is not None:
            if time.ticks_diff(self.caida_hasta, ahora) > 0:
                return
            self.caida_hasta = None
            self.t_wifi = time.ticks_add(ahora, -ESPERA_WIFI_MS)

        conectado = self.wlan.isconnected()
        if not conectado:
            if self.wifi_ok:
                self.wifi_ok = False
                self._cerrar_mqtt()
                self.al_evento("conexion", "aviso", "Se perdio el Wi-Fi")
            if time.ticks_diff(ahora, self.t_wifi) >= ESPERA_WIFI_MS:
                self.t_wifi = ahora
                try:
                    self.wlan.connect(self.cred.WIFI_SSID, self.cred.WIFI_CLAVE)
                except Exception as e:
                    print("[RED] Wi-Fi:", e)
            return

        if not self.wifi_ok:
            self.wifi_ok = True
            ip = self.wlan.ifconfig()[0]
            if not self.reloj_ok:
                self.reloj_ok = reloj.sincronizar()
            self.al_evento("conexion", "info", "Wi-Fi conectado (IP %s)" % ip)

        if not self.mqtt_ok:
            if time.ticks_diff(ahora, self.t_mqtt) >= ESPERA_MQTT_MS:
                self.t_mqtt = ahora
                self._conectar_mqtt()
            return

        try:
            for _ in range(5):
                if self.cliente.check_msg() is None:
                    break
            if time.ticks_diff(ahora, self.t_ping) >= PING_MS:
                self.t_ping = ahora
                self.cliente.ping()
        except Exception as e:
            self._cerrar_mqtt()
            self.al_evento("conexion", "aviso", "Se perdio el broker (%s)" % e)

    def _conectar_mqtt(self):
        c = self.cred
        try:
            cli = MQTTClient(c.DISPOSITIVO + "-%d" % (time.ticks_ms() % 10000), c.MQTT_BROKER,
                             c.MQTT_PUERTO, c.MQTT_USUARIO, c.MQTT_CLAVE, keepalive=60)
            cli.set_last_will(self.topico("conexion"),
                              json.dumps({"dispositivo": c.DISPOSITIVO, "estado": "offline"}), True)
            cli.set_callback(self._al_mensaje)
            cli.connect(timeout=2)
            cli.subscribe(self.topico("cmd"))
            self.cliente = cli
            self.mqtt_ok = True
            self.ultima_conexion = reloj.iso()
            self.t_ping = time.ticks_ms()
            self.publicar("conexion", {"dispositivo": c.DISPOSITIVO, "estado": "online",
                                       "ts": reloj.iso()}, retener=True, guardar=False)
            self.al_evento("conexion", "info", "Conectado al broker %s" % c.MQTT_BROKER)
            n = self.almacen.reenviar(lambda t, d: self.publicar(t, d, guardar=False))
            if n:
                print("[RED] Reenviados %d mensajes pendientes" % n)
            self.al_conectar()
        except Exception as e:
            print("[RED] No se pudo conectar al broker:", e)
            self._cerrar_mqtt()

    def _cerrar_mqtt(self):
        if self.cliente:
            try:
                self.cliente.sock.close()
            except Exception:
                pass
        self.cliente = None
        self.mqtt_ok = False

    # ---------- enviar ----------
    def publicar(self, sub, datos, retener=False, guardar=True):
        """Envia un dict como JSON. Si no hay conexion y guardar=True, lo deja pendiente."""
        if self.mqtt_ok:
            try:
                self.cliente.publish(self.topico(sub), json.dumps(datos), retener)
                return True
            except Exception as e:
                self._cerrar_mqtt()
                print("[RED] Error al publicar:", e)
        if guardar:
            self.almacen.guardar(sub, datos)
        return False

    # ---------- recibir comandos ----------
    def _al_mensaje(self, topic, msg):
        if not topic.decode().endswith("/cmd"):
            return
        try:
            cmd = json.loads(msg)
        except ValueError:
            return
        try:
            ok, texto = self.al_comando(cmd)
        except Exception as e:
            ok, texto = False, "error: %s" % e
        self.publicar("cmd/resp", {"id": cmd.get("id"), "cmd": cmd.get("cmd"), "ok": ok,
                                   "msg": texto, "usuario": cmd.get("usuario"),
                                   "ts": reloj.iso()}, guardar=False)
