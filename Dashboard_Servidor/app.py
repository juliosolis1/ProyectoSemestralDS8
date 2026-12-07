# app.py - Dashboard web del sistema de proteccion de objetos de alto valor.
# Ejecutar:  python app.py      y abrir  http://localhost:5000
import csv
import io
import json
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import bd
import credenciales_servidor as cred

app = Flask(__name__)
app.secret_key = cred.CLAVE_SESION
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=8))
servidor_mqtt = None            # se crea en iniciar()

SEVERIDADES = ["info", "aviso", "alerta", "critica"]
MODOS = {"vigilancia": "Vigilancia", "clase": "Horario de clase", "mantenimiento": "Mantenimiento"}
DIAS = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]
REGLAS_DEFECTO = {
    "version": 0, "modo": "vigilancia", "pir_estabilizacion_s": 60, "persistencia_s": 5,
    "ir_antirrebote_ms": 300, "tiempo_salida_s": 5, "gracia_s": 10, "escalamiento_s": 20,
    "escalamientos_max": 3, "enfriamiento_s": 30, "mantenimiento_max_min": 30,
    "horario_clase": {"activo": False, "inicio": "07:00", "fin": "12:00", "dias": [0, 1, 2, 3, 4],
                      "registrar_presencia": True},
    "armado_auto": {"activo": False, "armar": "18:00", "desarmar": "07:00"},
}
# (clave, etiqueta, minimo, maximo, unidad) - los mismos limites que valida el ESP32
CAMPOS_TIEMPO = [
    ("persistencia_s", "Persistencia mínima de la presencia", 1, 60, "s"),
    ("gracia_s", "Tiempo de gracia para desarmar", 0, 300, "s"),
    ("enfriamiento_s", "Enfriamiento entre avisos", 0, 600, "s"),
    ("escalamiento_s", "Escalamiento si nadie confirma", 5, 600, "s"),
    ("escalamientos_max", "Máximo de escalamientos", 0, 10, ""),
    ("tiempo_salida_s", "Tiempo para salir al armar", 0, 60, "s"),
    ("ir_antirrebote_ms", "Antirrebote del sensor IR", 50, 2000, "ms"),
    ("pir_estabilizacion_s", "Estabilización del PIR al encender", 0, 120, "s"),
    ("mantenimiento_max_min", "Duración máxima de mantenimiento", 1, 240, "min"),
]


# ---------- base de datos por peticion ----------
def con():
    if "con" not in g:
        g.con = bd.conectar()
    return g.con


@app.teardown_appcontext
def cerrar_con(_exc):
    c = g.pop("con", None)
    if c is not None:
        c.close()


def auditar(accion, detalle=""):
    c = con()
    bd.auditar(c, session.get("usuario"), accion, detalle, request.remote_addr)
    c.commit()


# ---------- seguridad ----------
def requiere_login(f):
    @wraps(f)
    def envoltura(*a, **k):
        if not session.get("usuario"):
            return redirect(url_for("login", siguiente=request.path))
        return f(*a, **k)
    return envoltura


def requiere_admin(f):
    @wraps(f)
    def envoltura(*a, **k):
        if session.get("rol") != "admin":
            abort(403)
        return f(*a, **k)
    return requiere_login(envoltura)


@app.before_request
def revisar_csrf():
    if request.method == "POST" and request.endpoint != "login":
        token = request.form.get("csrf") or request.headers.get("X-CSRF")
        if not token or token != session.get("csrf"):
            abort(400, "Token CSRF invalido. Recarga la pagina.")


@app.context_processor
def variables_plantillas():
    return {"usuario": session.get("usuario"), "rol": session.get("rol"),
            "csrf": session.get("csrf", ""), "MODOS": MODOS,
            "broker_ok": bool(servidor_mqtt and servidor_mqtt.conectado),
            "dispositivo_id": cred.DISPOSITIVO}


# ---------- login ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("usuario", "").strip()
        p = request.form.get("clave", "")
        fila = con().execute("SELECT * FROM usuarios WHERE usuario = ?", (u,)).fetchone()
        if fila and fila["activo"] and check_password_hash(fila["hash_clave"], p):
            session.clear()
            session.permanent = True
            session.update(usuario=fila["usuario"], rol=fila["rol"], csrf=secrets.token_hex(16))
            auditar("inicio_sesion")
            destino = request.args.get("siguiente", "")
            return redirect(destino if destino.startswith("/") and not destino.startswith("//")
                            else url_for("panel"))
        bd.auditar(con(), u or None, "inicio_fallido", "usuario o clave incorrectos", request.remote_addr)
        con().commit()
        flash("Usuario o clave incorrectos", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    if session.get("usuario"):
        auditar("cierre_sesion")
    session.clear()
    return redirect(url_for("login"))


# ---------- panel ----------
def reglas_actuales():
    fila = con().execute("SELECT * FROM reglas WHERE dispositivo_id = ? ORDER BY version DESC LIMIT 1",
                         (cred.DISPOSITIVO,)).fetchone()
    if not fila:
        return json.loads(json.dumps(REGLAS_DEFECTO)), None
    r = json.loads(json.dumps(REGLAS_DEFECTO))
    r.update(json.loads(fila["contenido"]))
    return r, fila


@app.route("/")
@requiere_login
def panel():
    reglas, _ = reglas_actuales()
    return render_template("panel.html", reglas=reglas, campos=CAMPOS_TIEMPO)


@app.route("/api/estado")
@requiere_login
def api_estado():
    c = con()
    est = c.execute("SELECT * FROM vista_ultimo_estado WHERE dispositivo_id = ?",
                    (cred.DISPOSITIVO,)).fetchone()
    disp = c.execute("SELECT * FROM dispositivos WHERE id = ?", (cred.DISPOSITIVO,)).fetchone()
    eventos = c.execute("SELECT * FROM vista_historial ORDER BY fecha_hora DESC, n DESC LIMIT 8").fetchall()
    hoy = datetime.now().strftime("%Y-%m-%d")
    resumen = c.execute("SELECT * FROM vista_resumen_diario WHERE fecha = ?", (hoy,)).fetchone()
    edad = None
    if est:
        edad = int((datetime.now() - datetime.strptime(est["recibido_en"], "%Y-%m-%d %H:%M:%S")).total_seconds())
    en_linea = bool(disp and disp["estado_conexion"] == "online" and edad is not None and edad < 45)
    return jsonify({
        "broker_ok": bool(servidor_mqtt and servidor_mqtt.conectado),
        "dispositivo": dict(disp) if disp else None,
        "en_linea": en_linea,
        "estado": dict(est) if est else None,
        "edad_s": edad,
        "eventos": [dict(e) for e in eventos],
        "hoy": dict(resumen) if resumen else {"total": 0, "avisos": 0, "alertas": 0, "criticas": 0},
        "ahora": datetime.now().strftime("%H:%M:%S"),
    })


@app.route("/api/comando", methods=["POST"])
@requiere_login
def api_comando():
    datos = request.get_json(silent=True) or {}
    cmd = datos.get("cmd")
    extra = {}
    if cmd == "modo":
        if datos.get("valor") not in MODOS:
            return jsonify({"ok": False, "msg": "Modo invalido"}), 400
        extra["valor"] = datos["valor"]
    elif cmd == "caida":
        extra["valor"] = 20
    elif cmd not in ("armar", "desarmar", "confirmar", "silenciar"):
        return jsonify({"ok": False, "msg": "Comando desconocido"}), 400
    cid, ok, msg = servidor_mqtt.enviar_comando(session["usuario"], cmd, extra)
    return jsonify({"ok": ok, "id": cid, "msg": msg})


@app.route("/api/comando/<int:cid>")
@requiere_login
def api_comando_estado(cid):
    fila = con().execute("SELECT * FROM vista_comandos WHERE id = ?", (cid,)).fetchone()
    if not fila:
        abort(404)
    return jsonify(dict(fila))


# ---------- historial ----------
def args_historial():
    return {k: request.args.get(k, "").strip() for k in ("desde", "hasta", "tipo", "severidad", "q")}


@app.route("/historial")
@requiere_login
def historial():
    args = args_historial()
    pagina = max(1, request.args.get("pagina", 1, type=int))
    por_pagina = 50
    total, filas = bd.historial(con(), args, por_pagina, (pagina - 1) * por_pagina)
    tipos = con().execute("SELECT tipo, nombre FROM tipos_evento ORDER BY nombre").fetchall()
    # ultimos 7 dias para el grafico de barras
    dias = []
    for i in range(6, -1, -1):
        f = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        r = con().execute("SELECT * FROM vista_resumen_diario WHERE fecha = ?", (f,)).fetchone()
        dias.append({"fecha": f, "etiqueta": DIAS[(datetime.now() - timedelta(days=i)).weekday()],
                     "total": r["total"] if r else 0, "avisos": r["avisos"] if r else 0,
                     "alertas": r["alertas"] if r else 0, "criticas": r["criticas"] if r else 0})
    maximo = max([d["total"] for d in dias] + [1])
    hoy = dias[-1]
    paginas = max(1, (total + por_pagina - 1) // por_pagina)
    return render_template("historial.html", filas=filas, total=total, pagina=pagina, paginas=paginas,
                           args=args, tipos=tipos, severidades=SEVERIDADES, dias=dias,
                           maximo=maximo, hoy=hoy)


@app.route("/historial.csv")
@requiere_login
def historial_csv():
    args = args_historial()
    w, p = bd.filtros_historial(args)
    filas = con().execute("SELECT fecha, hora, dispositivo, tipo, evento, severidad, nivel, detalle,"
                          " modo, estado, usuario, origen, diferido FROM vista_historial" + w +
                          " ORDER BY fecha_hora DESC", p).fetchall()
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["fecha", "hora", "dispositivo", "tipo", "evento", "severidad", "nivel",
                       "detalle", "modo", "estado", "usuario", "origen", "diferido"])
    for f in filas:
        escritor.writerow(list(f))
    filtro = ", ".join("%s=%s" % (k, v) for k, v in args.items() if v) or "sin filtros"
    auditar("exportar_csv", "%d eventos (%s)" % (len(filas), filtro))
    nombre = "historial_%s.csv" % datetime.now().strftime("%Y%m%d_%H%M")
    return Response("﻿" + salida.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=" + nombre})


# ---------- configuracion ----------
def _hhmm(texto):
    try:
        h, m = texto.split(":")
        return 0 <= int(h) < 24 and 0 <= int(m) < 60
    except (ValueError, AttributeError):
        return False


@app.route("/configuracion", methods=["GET", "POST"])
@requiere_login
def configuracion():
    actuales, fila = reglas_actuales()
    if request.method == "POST":
        if session.get("rol") != "admin":
            abort(403)
        f = request.form
        nuevas = {}
        errores = []
        for clave, etiqueta, mn, mx, _u in CAMPOS_TIEMPO:
            try:
                v = int(f.get(clave, ""))
                if not mn <= v <= mx:
                    raise ValueError
                nuevas[clave] = v
            except ValueError:
                errores.append("%s: debe estar entre %d y %d" % (etiqueta, mn, mx))
        hc = {"activo": f.get("hc_activo") == "1", "inicio": f.get("hc_inicio", ""),
              "fin": f.get("hc_fin", ""), "dias": sorted(int(d) for d in f.getlist("hc_dias") if d.isdigit()),
              "registrar_presencia": f.get("hc_registrar") == "1"}
        aa = {"activo": f.get("aa_activo") == "1", "armar": f.get("aa_armar", ""),
              "desarmar": f.get("aa_desarmar", "")}
        if not (_hhmm(hc["inicio"]) and _hhmm(hc["fin"]) and hc["inicio"] < hc["fin"]):
            errores.append("Horario de clase: revisa las horas (inicio antes que fin)")
        if not (_hhmm(aa["armar"]) and _hhmm(aa["desarmar"])):
            errores.append("Armado automatico: revisa las horas")
        if errores:
            for e in errores:
                flash(e, "error")
            return redirect(url_for("configuracion"))
        nuevas["horario_clase"] = hc
        nuevas["armado_auto"] = aa
        cambios = {k: v for k, v in nuevas.items() if actuales.get(k) != v}
        if not cambios:
            flash("No cambiaste ninguna regla", "info")
            return redirect(url_for("configuracion"))
        cid, ok, msg = servidor_mqtt.enviar_comando(session["usuario"], "reglas", {"cambios": cambios})
        flash(("Reglas enviadas al ESP32 (comando #%d). Espera su confirmacion abajo." % cid) if ok else msg,
              "ok" if ok else "error")
        return redirect(url_for("configuracion"))

    versiones = con().execute("SELECT version, cambiado_por, momento FROM reglas WHERE dispositivo_id = ?"
                              " ORDER BY version DESC LIMIT 10", (cred.DISPOSITIVO,)).fetchall()
    cambios = con().execute("SELECT * FROM vista_comandos WHERE cmd IN ('reglas', 'modo')"
                            " ORDER BY id DESC LIMIT 10").fetchall()
    disp = con().execute("SELECT * FROM dispositivos WHERE id = ?", (cred.DISPOSITIVO,)).fetchone()
    return render_template("configuracion.html", r=actuales, fila=fila, campos=CAMPOS_TIEMPO,
                           versiones=versiones, cambios=cambios, dias=DIAS, disp=disp)


@app.route("/dispositivo", methods=["POST"])
@requiere_admin
def editar_dispositivo():
    nombre = request.form.get("nombre", "").strip()[:60] or cred.DISPOSITIVO
    ubicacion = request.form.get("ubicacion", "").strip()[:80]
    c = con()
    c.execute("INSERT OR IGNORE INTO dispositivos (id, nombre) VALUES (?, ?)", (cred.DISPOSITIVO, nombre))
    c.execute("UPDATE dispositivos SET nombre = ?, ubicacion = ? WHERE id = ?",
              (nombre, ubicacion, cred.DISPOSITIVO))
    c.commit()
    auditar("editar_dispositivo", "%s / %s" % (nombre, ubicacion))
    flash("Datos del dispositivo guardados", "ok")
    return redirect(url_for("configuracion"))


# ---------- bitacora ----------
@app.route("/bitacora")
@requiere_login
def bitacora():
    comandos = con().execute("SELECT * FROM vista_comandos ORDER BY id DESC LIMIT 100").fetchall()
    auditoria = con().execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT 100").fetchall()
    return render_template("bitacora.html", comandos=comandos, auditoria=auditoria)


# ---------- usuarios ----------
@app.route("/usuarios", methods=["GET", "POST"])
@requiere_admin
def usuarios():
    c = con()
    if request.method == "POST":
        accion = request.form.get("accion")
        if accion == "crear":
            u = request.form.get("usuario", "").strip()
            p = request.form.get("clave", "")
            rol = request.form.get("rol", "operador")
            if not u or len(p) < 6 or rol not in ("admin", "operador"):
                flash("Usuario obligatorio y clave de al menos 6 caracteres", "error")
            elif c.execute("SELECT 1 FROM usuarios WHERE usuario = ?", (u,)).fetchone():
                flash("Ese usuario ya existe", "error")
            else:
                c.execute("INSERT INTO usuarios (usuario, hash_clave, rol) VALUES (?, ?, ?)",
                          (u, generate_password_hash(p), rol))
                c.commit()
                auditar("crear_usuario", "%s (%s)" % (u, rol))
                flash("Usuario %s creado" % u, "ok")
        elif accion in ("activar", "desactivar"):
            uid = request.form.get("id", type=int)
            fila = c.execute("SELECT usuario FROM usuarios WHERE id = ?", (uid,)).fetchone()
            if fila and fila["usuario"] != session["usuario"]:
                c.execute("UPDATE usuarios SET activo = ? WHERE id = ?", (1 if accion == "activar" else 0, uid))
                c.commit()
                auditar(accion + "_usuario", fila["usuario"])
        elif accion == "cambiar_clave":
            p = request.form.get("clave", "")
            if len(p) < 6:
                flash("La clave debe tener al menos 6 caracteres", "error")
            else:
                c.execute("UPDATE usuarios SET hash_clave = ? WHERE usuario = ?",
                          (generate_password_hash(p), session["usuario"]))
                c.commit()
                auditar("cambiar_clave")
                flash("Clave cambiada", "ok")
        return redirect(url_for("usuarios"))
    lista = c.execute("SELECT id, usuario, rol, activo, creado_en FROM usuarios ORDER BY id").fetchall()
    return render_template("usuarios.html", lista=lista)


# ---------- arranque ----------
def crear_admin_inicial():
    c = bd.conectar()
    if not c.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
        c.execute("INSERT INTO usuarios (usuario, hash_clave, rol) VALUES (?, ?, 'admin')",
                  (cred.ADMIN_USUARIO, generate_password_hash(cred.ADMIN_CLAVE_INICIAL)))
        c.commit()
        print("[DASHBOARD] Usuario inicial creado: %s / %s  (cambia la clave en Usuarios)"
              % (cred.ADMIN_USUARIO, cred.ADMIN_CLAVE_INICIAL))
    bd.limpiar(c)
    c.commit()
    c.close()


def iniciar(con_mqtt=True):
    global servidor_mqtt
    bd.iniciar()
    crear_admin_inicial()
    if con_mqtt:
        from mqtt_servidor import ServidorMQTT
        servidor_mqtt = ServidorMQTT(cred)
        servidor_mqtt.iniciar()


if __name__ == "__main__":
    iniciar()
    print("[DASHBOARD] Abre http://localhost:5000 en el navegador")
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)
