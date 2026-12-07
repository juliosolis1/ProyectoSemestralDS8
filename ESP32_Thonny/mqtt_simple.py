# mqtt_simple.py - Cliente MQTT 3.1.1 minimo (QoS 0), compatible con umqtt.simple.
# Se incluye en el proyecto para no depender de que el firmware traiga umqtt.
import socket
import struct


class MQTTException(Exception):
    pass


class MQTTClient:
    def __init__(self, client_id, server, port=1883, user=None, password=None, keepalive=60):
        self.client_id = client_id
        self.server = server
        self.port = port
        self.user = user
        self.pswd = password
        self.keepalive = keepalive
        self.sock = None
        self.cb = None
        self.pid = 0
        self.lw_topic = None
        self.lw_msg = None
        self.lw_retain = False
        self._sin_espera = False

    # ---------- bajo nivel ----------
    def _enviar(self, datos):
        self.sock.sendall(datos)

    def _leer(self, n):
        datos = b""
        while len(datos) < n:
            parte = self.sock.recv(n - len(datos))
            if not parte:
                raise OSError(-1)          # el broker cerro la conexion
            datos += parte
        return datos

    @staticmethod
    def _largo(n):
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                b |= 0x80
            out.append(b)
            if not n:
                return bytes(out)

    @staticmethod
    def _texto(s):
        if isinstance(s, str):
            s = s.encode()
        return struct.pack("!H", len(s)) + s

    def _leer_largo(self):
        n = 0
        sh = 0
        while True:
            b = self._leer(1)[0]
            n |= (b & 0x7F) << sh
            if not b & 0x80:
                return n
            sh += 7

    # ---------- API ----------
    def set_callback(self, f):
        self.cb = f

    def set_last_will(self, topic, msg, retain=False):
        self.lw_topic = topic
        self.lw_msg = msg
        self.lw_retain = retain

    def connect(self, clean_session=True, timeout=3):
        addr = socket.getaddrinfo(self.server, self.port)[0][-1]
        self.sock = socket.socket()
        self.sock.settimeout(timeout)
        self.sock.connect(addr)
        flags = 0x02 if clean_session else 0
        cuerpo = self._texto(self.client_id)
        if self.lw_topic:
            flags |= 0x04 | (0x20 if self.lw_retain else 0)
            cuerpo += self._texto(self.lw_topic) + self._texto(self.lw_msg)
        if self.user:
            flags |= 0x80
            cuerpo += self._texto(self.user)
            if self.pswd:
                flags |= 0x40
                cuerpo += self._texto(self.pswd)
        var = self._texto("MQTT") + bytes([4, flags]) + struct.pack("!H", self.keepalive)
        paquete = var + cuerpo
        self._enviar(b"\x10" + self._largo(len(paquete)) + paquete)
        resp = self._leer(4)
        if resp[0] != 0x20 or resp[1] != 0x02:
            raise MQTTException("respuesta CONNACK invalida")
        if resp[3] != 0:
            raise MQTTException("broker rechazo la conexion (codigo %d)" % resp[3])
        return resp[2] & 1

    def disconnect(self):
        try:
            self._enviar(b"\xe0\x00")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass
        self.sock = None

    def ping(self):
        self._enviar(b"\xc0\x00")

    def publish(self, topic, msg, retain=False, qos=0):
        if isinstance(msg, str):
            msg = msg.encode()
        cuerpo = self._texto(topic) + msg
        self._enviar(bytes([0x30 | (1 if retain else 0)]) + self._largo(len(cuerpo)) + cuerpo)

    def subscribe(self, topic, qos=0):
        self.pid = (self.pid % 65535) + 1
        cuerpo = struct.pack("!H", self.pid) + self._texto(topic) + bytes([qos])
        self._enviar(b"\x82" + self._largo(len(cuerpo)) + cuerpo)
        # el SUBACK llega por wait_msg/check_msg

    def wait_msg(self):
        """Lee un paquete. Devuelve None si no habia nada (modo no bloqueante)."""
        try:
            b = self.sock.recv(1)
        except OSError as e:
            if self._sin_espera:
                return None              # no hay datos todavia
            raise e
        if not b:
            raise OSError(-1)
        self._sin_espera = False
        self.sock.settimeout(3)
        tipo = b[0]
        largo = self._leer_largo()
        datos = self._leer(largo) if largo else b""
        if tipo == 0xD0:                 # PINGRESP
            return None
        if tipo & 0xF0 == 0x30:          # PUBLISH (QoS 0)
            tl = struct.unpack("!H", datos[:2])[0]
            topic = datos[2:2 + tl]
            pos = 2 + tl
            if tipo & 0x06:              # QoS 1 o 2: saltar el id de paquete
                pos += 2
            if self.cb:
                self.cb(topic, datos[pos:])
        return tipo

    def check_msg(self):
        """Revisa si llego algo sin bloquear el programa."""
        self.sock.settimeout(0)
        self._sin_espera = True
        try:
            return self.wait_msg()
        finally:
            self._sin_espera = False
            if self.sock:
                self.sock.settimeout(3)
