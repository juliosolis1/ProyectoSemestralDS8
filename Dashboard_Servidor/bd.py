# bd.py - Base de datos SQLite del servidor (modelo de datos del Entregable 1, mejorado).
#
# Mejoras sobre el Entregable 1:
#  - Llaves foraneas y restricciones CHECK (severidad, nivel, rol, sensor...)
#  - Tabla tipos_evento con el nombre en espanol de cada evento
#  - Columna "momento" (hora local normalizada) con indices para filtrar rapido
#  - Vistas: vista_historial, vista_resumen_diario, vista_ultimo_estado, vista_comandos
#  - Tabla auditoria: quien entro al dashboard, quien exporto, quien creo usuarios
#  - Limpieza automatica de estados viejos (llegan cada 15 s)
import json
import sqlite3
from datetime import datetime, timedelta

ARCHIVO = "proteccion.db"

ESQUEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS usuarios (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario     TEXT    NOT NULL UNIQUE,
    hash_clave  TEXT    NOT NULL,
    rol         TEXT    NOT NULL DEFAULT 'operador' CHECK (rol IN ('admin', 'operador')),
    activo      INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
    creado_en   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS dispositivos (
    id               TEXT PRIMARY KEY,
    nombre           TEXT NOT NULL,
    ubicacion        TEXT,
    estado_conexion  TEXT NOT NULL DEFAULT 'desconocido'
                     CHECK (estado_conexion IN ('online', 'offline', 'desconocido')),
    ultima_conexion  TEXT,
    creado_en        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS tipos_evento (
    tipo              TEXT PRIMARY KEY,
    nombre            TEXT NOT NULL,
    descripcion       TEXT,
    severidad_tipica  TEXT
);

CREATE TABLE IF NOT EXISTS eventos (
    id_evento      TEXT PRIMARY KEY,               -- viene del ESP32: evita duplicados
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    momento        TEXT NOT NULL,                  -- fecha y hora local 'AAAA-MM-DD HH:MM:SS'
    ts             TEXT,                           -- hora tal como la mando el ESP32
    epoch          INTEGER,
    tipo           TEXT NOT NULL REFERENCES tipos_evento(tipo),
    severidad      TEXT NOT NULL CHECK (severidad IN ('info', 'aviso', 'alerta', 'critica')),
    nivel          INTEGER NOT NULL DEFAULT 0 CHECK (nivel BETWEEN 0 AND 3),
    detalle        TEXT,
    modo           TEXT,
    estado         TEXT,
    armado         INTEGER,
    usuario        TEXT,
    origen         TEXT NOT NULL DEFAULT 'dispositivo'
                   CHECK (origen IN ('dispositivo', 'boton', 'dashboard', 'horario', 'demo')),
    diferido       INTEGER NOT NULL DEFAULT 0,
    hora_valida    INTEGER NOT NULL DEFAULT 1,
    recibido_en    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_eventos_momento   ON eventos(momento);
CREATE INDEX IF NOT EXISTS idx_eventos_tipo      ON eventos(tipo);
CREATE INDEX IF NOT EXISTS idx_eventos_severidad ON eventos(severidad);

CREATE TABLE IF NOT EXISTS lecturas (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    sensor         TEXT NOT NULL CHECK (sensor IN ('objeto', 'presencia')),
    valor          INTEGER NOT NULL,
    texto          TEXT,
    momento        TEXT NOT NULL,
    diferido       INTEGER NOT NULL DEFAULT 0,
    recibido_en    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_lecturas_momento ON lecturas(momento);

CREATE TABLE IF NOT EXISTS estados (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id    TEXT NOT NULL REFERENCES dispositivos(id),
    momento           TEXT NOT NULL,
    modo              TEXT,
    armado            INTEGER,
    estado            TEXT,
    nivel             INTEGER,
    area              TEXT,
    objeto            TEXT,
    gracia_restante_s INTEGER,
    escalamientos     INTEGER,
    silenciado        INTEGER,
    reglas_version    INTEGER,
    uptime_s          INTEGER,
    memoria_libre     INTEGER,
    rssi_dbm          INTEGER,
    wifi              INTEGER,
    mqtt              INTEGER,
    pendientes        INTEGER,
    recibido_en       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_estados_disp ON estados(dispositivo_id, id);

CREATE TABLE IF NOT EXISTS comandos (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id     TEXT NOT NULL,
    usuario            TEXT NOT NULL,
    cmd                TEXT NOT NULL,
    parametros         TEXT,                        -- JSON
    enviado_en         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    ok                 INTEGER,                     -- NULL = esperando respuesta
    mensaje_respuesta  TEXT,
    respondido_en      TEXT
);

CREATE TABLE IF NOT EXISTS reglas (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    version        INTEGER NOT NULL,
    contenido      TEXT NOT NULL,                   -- JSON con todas las reglas
    cambiado_por   TEXT,
    momento        TEXT NOT NULL,
    UNIQUE (dispositivo_id, version)
);

CREATE TABLE IF NOT EXISTS auditoria (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario  TEXT,
    accion   TEXT NOT NULL,
    detalle  TEXT,
    ip       TEXT,
    momento  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Vista del historial: lo que se muestra en el dashboard y se exporta a CSV
CREATE VIEW IF NOT EXISTS vista_historial AS
SELECT e.id_evento,
       e.rowid                      AS n,
       e.momento                    AS fecha_hora,
       date(e.momento)              AS fecha,
       time(e.momento)              AS hora,
       e.dispositivo_id,
       COALESCE(d.nombre, e.dispositivo_id) AS dispositivo,
       e.tipo,
       COALESCE(t.nombre, e.tipo)   AS evento,
       e.severidad,
       e.nivel,
       e.detalle,
       e.modo,
       e.estado,
       COALESCE(e.usuario, '')      AS usuario,
       e.origen,
       e.diferido
FROM eventos e
LEFT JOIN tipos_evento t ON t.tipo = e.tipo
LEFT JOIN dispositivos d ON d.id = e.dispositivo_id;

-- Cuantos eventos hubo cada dia, por severidad
CREATE VIEW IF NOT EXISTS vista_resumen_diario AS
SELECT date(momento) AS fecha,
       COUNT(*)                        AS total,
       SUM(severidad = 'info')         AS info,
       SUM(severidad = 'aviso')        AS avisos,
       SUM(severidad = 'alerta')       AS alertas,
       SUM(severidad = 'critica')      AS criticas
FROM eventos
GROUP BY date(momento);

-- Ultimo estado recibido de cada dispositivo
CREATE VIEW IF NOT EXISTS vista_ultimo_estado AS
SELECT s.*
FROM estados s
WHERE s.id = (SELECT MAX(id) FROM estados WHERE dispositivo_id = s.dispositivo_id);

-- Comandos con su resultado en texto
CREATE VIEW IF NOT EXISTS vista_comandos AS
SELECT id, enviado_en, usuario, cmd, parametros,
       CASE WHEN ok = 1 THEN 'aceptado'
            WHEN ok = 0 THEN 'rechazado'
            ELSE 'esperando' END AS resultado,
       mensaje_respuesta, respondido_en, dispositivo_id
FROM comandos;
"""

TIPOS = [
    ("inicio", "Sistema encendido", "El ESP32 arrancó", "info"),
    ("pir_listo", "PIR estabilizado", "Terminó el tiempo de estabilización del PIR", "info"),
    ("paso", "Persona pasó cerca", "Presencia breve, menor a la persistencia", "info"),
    ("aproximacion", "Aproximación", "Presencia sostenida cerca del objeto", "aviso"),
    ("aviso_fin", "Fin del aviso", "La persona se alejó", "info"),
    ("alerta", "Alerta por presencia", "La persona sigue cerca sin que nadie confirme", "alerta"),
    ("retiro", "Objeto retirado", "El objeto salió de su lugar: corre el tiempo de gracia", "alerta"),
    ("retiro_cancelado", "Retiro autorizado", "Se desarmó dentro del tiempo de gracia", "info"),
    ("alarma_critica", "Alarma crítica", "Venció la gracia y el objeto sigue fuera", "critica"),
    ("escalamiento", "Escalamiento", "Nadie confirmó la alarma", "critica"),
    ("regreso", "Objeto devuelto", "El objeto volvió a su lugar", "info"),
    ("confirmacion", "Confirmación", "Alguien confirmó el aviso o la alarma", "info"),
    ("silencio", "Buzzer silenciado", "Se apagó el sonido; la alarma sigue", "info"),
    ("armando", "Armando", "Empieza la cuenta para armar", "info"),
    ("armado", "Sistema armado", "El sistema quedó vigilando", "info"),
    ("desarmado", "Sistema desarmado", "El sistema dejó de vigilar", "info"),
    ("modo", "Cambio de modo", "Vigilancia, horario de clase o mantenimiento", "info"),
    ("reglas", "Cambio de reglas", "Se cambiaron tiempos u horarios", "info"),
    ("conexion", "Conexión", "Wi-Fi o broker conectado o desconectado", "info"),
    ("comando_rechazado", "Comando rechazado", "El ESP32 no aceptó una orden", "info"),
]


def ahora_txt():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def momento_de(ts, hora_valida=True):
    """'2026-11-23T18:02:31-05:00' -> '2026-11-23 18:02:31'. Sin hora valida usa la hora de llegada."""
    if ts and hora_valida and len(ts) >= 19:
        return ts[:19].replace("T", " ")
    return ahora_txt()


def conectar(archivo=None):
    con = sqlite3.connect(archivo or ARCHIVO, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def iniciar(archivo=None):
    con = conectar(archivo)
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript(ESQUEMA)
    con.executemany("INSERT OR IGNORE INTO tipos_evento VALUES (?, ?, ?, ?)", TIPOS)
    con.commit()
    con.close()


def _dispositivo(con, disp):
    con.execute("INSERT OR IGNORE INTO dispositivos (id, nombre) VALUES (?, ?)", (disp, disp))


def _origen(ev):
    if ev.get("usuario"):
        return "dashboard"
    det = ev.get("detalle") or ""
    if "(boton)" in det:
        return "boton"
    if "(horario)" in det:
        return "horario"
    return "dispositivo"


# ---------- guardar lo que llega por MQTT ----------
def guardar_evento(con, ev, origen=None):
    disp = ev.get("dispositivo", "objeto-01")
    _dispositivo(con, disp)
    con.execute("INSERT OR IGNORE INTO tipos_evento (tipo, nombre) VALUES (?, ?)",
                (ev["tipo"], ev["tipo"]))
    sev = ev.get("severidad", "info")
    if sev not in ("info", "aviso", "alerta", "critica"):
        sev = "info"
    cur = con.execute(
        "INSERT OR IGNORE INTO eventos (id_evento, dispositivo_id, momento, ts, epoch, tipo, severidad,"
        " nivel, detalle, modo, estado, armado, usuario, origen, diferido, hora_valida)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (ev["id"], disp, momento_de(ev.get("ts"), ev.get("hora_valida", True)), ev.get("ts"),
         ev.get("epoch"), ev["tipo"], sev, int(ev.get("nivel") or 0), ev.get("detalle"),
         ev.get("modo"), ev.get("estado"), 1 if ev.get("armado") else 0, ev.get("usuario"),
         origen or _origen(ev), 1 if ev.get("diferido") else 0, 1 if ev.get("hora_valida", True) else 0))
    return cur.rowcount == 1          # False si era un duplicado


def guardar_estado(con, e):
    disp = e.get("dispositivo", "objeto-01")
    _dispositivo(con, disp)
    d = e.get("dispositivo_estado") or {}
    con.execute(
        "INSERT INTO estados (dispositivo_id, momento, modo, armado, estado, nivel, area, objeto,"
        " gracia_restante_s, escalamientos, silenciado, reglas_version, uptime_s, memoria_libre,"
        " rssi_dbm, wifi, mqtt, pendientes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (disp, momento_de(e.get("ts")), e.get("modo"), 1 if e.get("armado") else 0, e.get("estado"),
         e.get("nivel"), e.get("area"), e.get("objeto"), e.get("gracia_restante_s"),
         e.get("escalamientos"), 1 if e.get("silenciado") else 0, e.get("reglas_version"),
         d.get("uptime_s"), d.get("memoria_libre"), d.get("rssi_dbm"), 1 if d.get("wifi") else 0,
         1 if d.get("mqtt") else 0, d.get("pendientes")))
    con.execute("UPDATE dispositivos SET estado_conexion = 'online', ultima_conexion = ? WHERE id = ?",
                (ahora_txt(), disp))


def guardar_lectura(con, l):
    disp = l.get("dispositivo", "objeto-01")
    _dispositivo(con, disp)
    if l.get("sensor") not in ("objeto", "presencia"):
        return
    con.execute("INSERT INTO lecturas (dispositivo_id, sensor, valor, texto, momento, diferido)"
                " VALUES (?,?,?,?,?,?)",
                (disp, l["sensor"], int(l.get("valor") or 0), l.get("texto"), momento_de(l.get("ts")),
                 1 if l.get("diferido") else 0))


def guardar_reglas(con, r):
    disp = r.get("dispositivo", "objeto-01")
    _dispositivo(con, disp)
    contenido = json.dumps(r.get("reglas", {}), ensure_ascii=False)
    # quien hizo el cambio: el ultimo comando aceptado de reglas o modo
    fila = con.execute("SELECT usuario FROM comandos WHERE cmd IN ('reglas', 'modo') AND ok = 1"
                       " ORDER BY id DESC LIMIT 1").fetchone()
    actual = con.execute("SELECT contenido FROM reglas WHERE dispositivo_id = ? AND version = ?",
                         (disp, r.get("version"))).fetchone()
    if actual and actual["contenido"] == contenido:
        return
    if r.get("cambiado_por"):
        por = r["cambiado_por"]
    elif actual is None and r.get("version") == 1:
        por = "valores iniciales"
    elif fila:
        por = fila["usuario"]
    else:
        por = "dispositivo"
    con.execute("INSERT INTO reglas (dispositivo_id, version, contenido, cambiado_por, momento)"
                " VALUES (?,?,?,?,?) ON CONFLICT(dispositivo_id, version) DO UPDATE SET"
                " contenido = excluded.contenido, cambiado_por = excluded.cambiado_por,"
                " momento = excluded.momento",
                (disp, r.get("version"), contenido, por, momento_de(r.get("ts"))))


def guardar_conexion(con, c):
    disp = c.get("dispositivo", "objeto-01")
    _dispositivo(con, disp)
    estado = c.get("estado") if c.get("estado") in ("online", "offline") else "desconocido"
    if estado == "online":
        con.execute("UPDATE dispositivos SET estado_conexion = 'online', ultima_conexion = ? WHERE id = ?",
                    (ahora_txt(), disp))
    else:
        con.execute("UPDATE dispositivos SET estado_conexion = ? WHERE id = ?", (estado, disp))


def guardar_respuesta(con, r):
    if r.get("id") is None:
        return
    con.execute("UPDATE comandos SET ok = ?, mensaje_respuesta = ?, respondido_en = ? WHERE id = ?",
                (1 if r.get("ok") else 0, r.get("msg"), ahora_txt(), r["id"]))


# ---------- comandos y auditoria ----------
def nuevo_comando(con, disp, usuario, cmd, parametros):
    cur = con.execute("INSERT INTO comandos (dispositivo_id, usuario, cmd, parametros) VALUES (?,?,?,?)",
                      (disp, usuario, cmd, json.dumps(parametros, ensure_ascii=False)))
    return cur.lastrowid


def auditar(con, usuario, accion, detalle="", ip=None):
    con.execute("INSERT INTO auditoria (usuario, accion, detalle, ip) VALUES (?,?,?,?)",
                (usuario, accion, detalle, ip))


def limpiar(con, dias_estados=7):
    """Los estados llegan cada 15 s: se borran los de mas de una semana."""
    limite = (datetime.now() - timedelta(days=dias_estados)).strftime("%Y-%m-%d %H:%M:%S")
    con.execute("DELETE FROM estados WHERE recibido_en < ?", (limite,))


# ---------- consultas para el dashboard ----------
def filtros_historial(args):
    where, params = [], []
    if args.get("desde"):
        where.append("fecha >= ?")
        params.append(args["desde"])
    if args.get("hasta"):
        where.append("fecha <= ?")
        params.append(args["hasta"])
    if args.get("tipo"):
        where.append("tipo = ?")
        params.append(args["tipo"])
    if args.get("severidad"):
        where.append("severidad = ?")
        params.append(args["severidad"])
    if args.get("q"):
        where.append("(detalle LIKE ? OR usuario LIKE ? OR evento LIKE ?)")
        params += ["%" + args["q"] + "%"] * 3
    return (" WHERE " + " AND ".join(where)) if where else "", params


def historial(con, args, limite=50, desplazamiento=0):
    w, p = filtros_historial(args)
    total = con.execute("SELECT COUNT(*) FROM vista_historial" + w, p).fetchone()[0]
    filas = con.execute("SELECT * FROM vista_historial" + w +
                        " ORDER BY fecha_hora DESC, n DESC LIMIT ? OFFSET ?",
                        p + [limite, desplazamiento]).fetchall()
    return total, filas
