# mqtt_servidor.py - Suscriptor MQTT: recibe todo lo que manda el ESP32 y lo guarda en SQLite.
# Tambien envia los comandos del dashboard al ESP32.
import json
import threading
import paho.mqtt.client as mqtt
import bd


class ServidorMQTT:
    def __init__(self, cred, archivo_bd=None):
        self.cred = cred
        self.base = cred.TOPICO_BASE
        self.archivo_bd = archivo_bd
        self.conectado = False
        self.ultimo_error = ""
        self.lock = threading.Lock()
        try:                                   # paho-mqtt 2.x
            self.cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                       client_id="servidor-dashboard")
        except AttributeError:                 # paho-mqtt 1.x
            self.cliente = mqtt.Client(client_id="servidor-dashboard")
        self.cliente.username_pw_set(cred.MQTT_USUARIO, cred.MQTT_CLAVE)
        self.cliente.on_connect = self._al_conectar
        self.cliente.on_disconnect = self._al_desconectar
        self.cliente.on_message = self._al_mensaje
        self.cliente.reconnect_delay_set(1, 15)

    def iniciar(self):
        self.cliente.connect_async(self.cred.MQTT_BROKER, self.cred.MQTT_PUERTO, keepalive=60)
        self.cliente.loop_start()            # hilo propio con reconexion automatica

    def detener(self):
        self.cliente.loop_stop()
        self.cliente.disconnect()

    # ---------- callbacks (sirven para paho 1.x y 2.x) ----------
    def _al_conectar(self, cliente, userdata, *args):
        rc = args[1] if len(args) > 1 else 0
        ok = (rc == 0) or (getattr(rc, "is_failure", True) is False)
        self.conectado = ok
        if ok:
            self.ultimo_error = ""
            cliente.subscribe(self.base + "/#")
            print("[MQTT] Conectado al broker y suscrito a", self.base + "/#")
        else:
            self.ultimo_error = "el broker rechazo la conexion (%s)" % rc
            print("[MQTT]", self.ultimo_error)

    def _al_desconectar(self, cliente, userdata, *args):
        self.conectado = False
        print("[MQTT] Desconectado del broker; reintentando...")

    def _al_mensaje(self, cliente, userdata, msg):
        try:
            datos = json.loads(msg.payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            print("[MQTT] Mensaje no es JSON en", msg.topic)
            return
        try:
            self.procesar(msg.topic, datos)
        except Exception as e:
            print("[MQTT] Error al guardar", msg.topic, ":", e)

    # ---------- guardar en la base de datos ----------
    def procesar(self, topico, datos):
        sub = topico[len(self.base) + 1:] if topico.startswith(self.base + "/") else topico
        with self.lock:
            con = bd.conectar(self.archivo_bd)
            try:
                if sub == "eventos":
                    bd.guardar_evento(con, datos)
                elif sub == "estado":
                    bd.guardar_estado(con, datos)
                elif sub == "lecturas":
                    bd.guardar_lectura(con, datos)
                elif sub == "reglas":
                    bd.guardar_reglas(con, datos)
                elif sub == "conexion":
                    bd.guardar_conexion(con, datos)
                elif sub == "cmd/resp":
                    bd.guardar_respuesta(con, datos)
                # "alertas" repite los eventos graves y "cmd" son nuestros propios comandos
                con.commit()
            finally:
                con.close()

    # ---------- enviar comandos ----------
    def enviar_comando(self, usuario, cmd, extra=None):
        """Guarda el comando en la tabla comandos y lo publica. Devuelve (id, ok, mensaje)."""
        extra = extra or {}
        con = bd.conectar(self.archivo_bd)
        try:
            cid = bd.nuevo_comando(con, self.cred.DISPOSITIVO, usuario, cmd, extra)
            con.commit()
            if not self.conectado:
                con.execute("UPDATE comandos SET ok = 0, mensaje_respuesta = ?, respondido_en = ?"
                            " WHERE id = ?", ("sin conexion con el broker", bd.ahora_txt(), cid))
                con.commit()
                return cid, False, "El servidor no esta conectado al broker MQTT"
        finally:
            con.close()
        mensaje = {"cmd": cmd, "usuario": usuario, "token": self.cred.TOKEN_COMANDOS, "id": cid}
        mensaje.update(extra)
        info = self.cliente.publish(self.base + "/cmd", json.dumps(mensaje), qos=0)
        if info.rc != 0:
            return cid, False, "No se pudo publicar el comando"
        return cid, True, "Comando enviado"
