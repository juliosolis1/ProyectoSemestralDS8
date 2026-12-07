# alarmas.py - Gestor de alarmas: maquina de estados con los niveles del Entregable 1.
#   Nivel 0 normal  -> armado sin novedad (verde fijo)
#   Nivel 1 AVISO   -> aproximacion sostenida (amarillo fijo)
#   Nivel 2 ALERTA  -> objeto retirado con tiempo de gracia, o aviso sin confirmar
#   Nivel 3 CRITICA -> vence la gracia (rojo fijo + sirena), con escalamientos
import time

DESARMADO = "DESARMADO"
SALIDA = "SALIDA"
ARMADO = "ARMADO"
AVISO = "AVISO"
ALERTA = "ALERTA"
ALARMA = "ALARMA"
CONFIRMADA = "CONFIRMADA"
MANTENIMIENTO = "MANTENIMIENTO"

PATRON = {DESARMADO: "desarmado", SALIDA: "salida", ARMADO: "armado", AVISO: "aviso",
          ALERTA: "alerta", ALARMA: "alarma", CONFIRMADA: "confirmada",
          MANTENIMIENTO: "mantenimiento"}
# Nombre del estado en los mensajes JSON (como en el Entregable 1)
NOMBRE_JSON = {SALIDA: "ARMANDO", ALARMA: "CRITICA"}

ESTADOS_ARMADOS = (ARMADO, AVISO, ALERTA, ALARMA, CONFIRMADA)


class GestorAlarmas:
    def __init__(self, reglas, actuadores, historial, sensor_obj, sensor_pir, token=None):
        self.reglas = reglas
        self.act = actuadores
        self.hist = historial
        self.obj = sensor_obj
        self.pir = sensor_pir
        self.token = token
        self.estado = DESARMADO
        self.t_estado = time.ticks_ms()
        self.escalamientos = 0
        self.t_escala = self.t_estado
        self.aviso_escalado = False
        self.silenciado = False
        self.enfriamiento_hasta = None
        self.estado_antes_mant = DESARMADO
        self.modo = reglas.cfg["modo"]
        self.mensaje = ""
        self.t_mensaje = 0
        self.ultimo_evento = ""
        self.red = None                   # lo pone main.py para mostrar el estado de la red
        self.al_cambiar = None            # funcion() cuando cambia el estado (publica /estado)
        self.al_cambiar_reglas = None     # funcion() cuando cambian las reglas (publica /reglas)
        self.reglas_cambiadas_por = None
        self.act.poner(PATRON[DESARMADO])

    # ---------- utilidades ----------
    def _cambiar(self, nuevo, ahora):
        if nuevo == self.estado:
            return
        print("[ESTADO]", self.estado, "->", nuevo)
        self.estado = nuevo
        self.t_estado = ahora
        self.t_escala = ahora
        self.escalamientos = 0
        self.aviso_escalado = False
        self.silenciado = False
        self.act.poner(PATRON[nuevo])
        if self.al_cambiar:
            self.al_cambiar()

    def _log(self, tipo, severidad, detalle="", usuario=None):
        self.ultimo_evento = tipo
        self.hist.registrar(tipo, severidad, self.modo, detalle, usuario)

    def contexto(self):
        return {"estado": NOMBRE_JSON.get(self.estado, self.estado),
                "armado": self.estado in ESTADOS_ARMADOS}

    def avisar(self, texto):
        self.mensaje = texto
        self.t_mensaje = time.ticks_ms()

    def ms_en_estado(self, ahora):
        return time.ticks_diff(ahora, self.t_estado)

    def en_enfriamiento(self, ahora):
        return (self.enfriamiento_hasta is not None
                and time.ticks_diff(self.enfriamiento_hasta, ahora) > 0)

    def _iniciar_enfriamiento(self, ahora):
        self.enfriamiento_hasta = time.ticks_add(ahora, self.reglas.cfg["enfriamiento_s"] * 1000)

    def nivel(self):
        if self.estado == AVISO:
            return 2 if self.aviso_escalado else 1
        return {ALERTA: 2, ALARMA: 3, CONFIRMADA: 3}.get(self.estado, 0)

    def gracia_restante(self, ahora):
        if self.estado != ALERTA:
            return 0
        return max(0, self.reglas.cfg["gracia_s"] - self.ms_en_estado(ahora) // 1000)

    # ---------- acciones (boton, dashboard u horario) ----------
    def armar(self, ahora, origen="boton", usuario=None):
        if self.estado != DESARMADO:
            return False, "ya esta armado"
        if not self.obj.presente:
            self.act.bip(3, 600, 150, 100)
            self.avisar("Pon el objeto")
            self._log("comando_rechazado", "info", "No se puede armar sin el objeto (%s)" % origen, usuario)
            return False, "no se puede armar sin el objeto en su lugar"
        self._cambiar(SALIDA, ahora)
        self._log("armando", "info", "Armando en %d s (%s)" % (self.reglas.cfg["tiempo_salida_s"], origen), usuario)
        return True, "armando"

    def desarmar(self, ahora, origen="boton", usuario=None):
        if self.estado in (DESARMADO, MANTENIMIENTO):
            return False, "ya esta desarmado"
        if self.estado == ALERTA:
            self._log("retiro_cancelado", "info", "Retiro autorizado: desarmado dentro de la gracia (%s)" % origen, usuario)
        self._cambiar(DESARMADO, ahora)
        self.act.bip(2, 2000, 60, 60)
        self._log("desarmado", "info", "Sistema desarmado (%s)" % origen, usuario)
        return True, "desarmado"

    def confirmar(self, ahora, origen="boton", usuario=None):
        if self.estado == ALARMA:
            if self.obj.presente:
                self._cambiar(ARMADO, ahora)
                self._iniciar_enfriamiento(ahora)
            else:
                self._cambiar(CONFIRMADA, ahora)
            self.act.bip(1, 1500, 200)
            self._log("confirmacion", "info", "Alarma CRITICA confirmada (%s)" % origen, usuario)
            return True, "alarma confirmada"
        if self.estado == AVISO:
            self._cambiar(ARMADO, ahora)
            self._iniciar_enfriamiento(ahora)
            self.act.bip(1, 1800, 80)
            self._log("confirmacion", "info", "Aviso confirmado (%s)" % origen, usuario)
            return True, "aviso confirmado"
        return False, "no hay aviso ni alarma que confirmar"

    def silenciar(self, ahora, origen="dashboard", usuario=None):
        if self.estado not in (ALARMA, ALERTA, AVISO) or self.silenciado:
            return False, "no hay sonido que silenciar"
        self.silenciado = True
        self.act.poner("alarma_muda" if self.estado == ALARMA else "aviso")
        self._log("silencio", "info", "Buzzer silenciado (%s); la alarma sigue activa" % origen, usuario)
        return True, "silenciado"

    def cambiar_modo(self, modo, origen="dashboard", usuario=None):
        antes = self.reglas.cfg["modo"]
        if not self.reglas.poner_modo(modo):
            return False, "modo invalido"
        self._log("modo", "info", "Modo %s -> %s (%s)" % (antes, modo.upper(), origen), usuario)
        self.reglas_cambiadas_por = usuario or origen
        if self.al_cambiar_reglas:
            self.al_cambiar_reglas()
        return True, "modo " + modo

    def cambiar_reglas(self, cambios, usuario=None):
        ok, texto = self.reglas.actualizar(cambios)
        if not ok:
            self._log("comando_rechazado", "info", "Reglas rechazadas: " + texto, usuario)
            return False, texto
        cfg = self.reglas.cfg
        self.obj.antirrebote_ms = cfg["ir_antirrebote_ms"]
        self.pir.persistencia_ms = cfg["persistencia_s"] * 1000
        self._log("reglas", "info", "Reglas actualizadas a la version %d" % cfg["version"], usuario)
        self.reglas_cambiadas_por = usuario
        if self.al_cambiar_reglas:
            self.al_cambiar_reglas()
        return True, texto

    def comando(self, cmd, ahora=None):
        """Comando que llega del dashboard por MQTT (formato del Entregable 1)."""
        if ahora is None:
            ahora = time.ticks_ms()
        usuario = cmd.get("usuario") or "desconocido"
        nombre = cmd.get("cmd")
        if self.token and cmd.get("token") != self.token:
            self._log("comando_rechazado", "aviso", "Comando '%s' sin token valido" % nombre, usuario)
            return False, "token invalido"
        if nombre == "armar":
            return self.armar(ahora, "dashboard", usuario)
        if nombre == "desarmar":
            return self.desarmar(ahora, "dashboard", usuario)
        if nombre == "confirmar":
            return self.confirmar(ahora, "dashboard", usuario)
        if nombre == "silenciar":
            return self.silenciar(ahora, "dashboard", usuario)
        if nombre == "modo":
            return self.cambiar_modo(cmd.get("valor"), "dashboard", usuario)
        if nombre == "reglas":
            return self.cambiar_reglas(cmd.get("cambios"), usuario)
        if nombre == "caida" and self.red:
            self.red.simular_caida(int(cmd.get("valor") or 20))
            return True, "caida simulada"
        self._log("comando_rechazado", "info", "Comando desconocido: %s" % nombre, usuario)
        return False, "comando desconocido"

    def _boton(self, ev, ahora):
        e = self.estado
        if ev == "largo":                        # 2 s: armar o desarmar
            if e == DESARMADO:
                self.armar(ahora)
            elif e == MANTENIMIENTO:
                self.act.bip(1, 1000, 60)
                self.avisar("Mantenimiento")
            else:
                self.desarmar(ahora)
        elif ev == "corto":
            if e == ALERTA:
                self.desarmar(ahora)             # retiro autorizado
            elif e in (AVISO, ALARMA):
                self.confirmar(ahora)
            elif e == SALIDA:
                self.desarmar(ahora)             # cancelar el armado
            else:
                self.act.bip(1, 1000, 60)
                self.avisar("Manten 2s")

    # ---------- ciclo principal ----------
    def procesar(self, ahora, modo, ev_obj, ev_pir, ev_btn, accion_horario):
        if modo != self.modo:
            if modo == "clase" and self.reglas.cfg["modo"] == "vigilancia":
                self._log("modo", "info", "Inicio del horario de clase")
            self.modo = modo

        # 1) Entrar / salir de mantenimiento
        if modo == "mantenimiento" and self.estado != MANTENIMIENTO:
            self.estado_antes_mant = ARMADO if self.estado in ESTADOS_ARMADOS + (SALIDA,) else DESARMADO
            self._cambiar(MANTENIMIENTO, ahora)
        elif modo != "mantenimiento" and self.estado == MANTENIMIENTO:
            volver = self.estado_antes_mant
            if volver == ARMADO and not self.obj.presente:
                volver = DESARMADO
            self._cambiar(volver, ahora)
            self._log("modo", "info", "Fin de mantenimiento: vuelve a %s" % modo.upper())

        # 2) Boton
        if ev_btn:
            self._boton(ev_btn, ahora)

        # 3) Eventos de sensores -> motor de reglas
        eventos = list(ev_pir)
        if ev_obj:
            eventos.append(ev_obj)
        armado = self.estado in ESTADOS_ARMADOS
        for ev in eventos:
            severidad, accion = self.reglas.decidir(ev, modo, armado)
            if accion == "IGNORAR":
                continue
            detalle = self._detalle(ev, modo, ahora)
            if accion == "AVISO" and (self.estado != ARMADO or self.en_enfriamiento(ahora)):
                severidad = "info"
                detalle = "Aproximacion suprimida por enfriamiento" if self.en_enfriamiento(ahora) else detalle
            if ev == "aviso_fin" and self.estado != AVISO:
                detalle = "La persona se alejo"
            self._log(ev, severidad, detalle)
            self._aplicar(accion, ahora)

        # 4) Temporizadores (salida, gracia, escalamiento)
        self._temporizadores(ahora, modo)

        # 5) Armado / desarmado automatico por horario
        if accion_horario == "armar":
            self.armar(ahora, "horario")
        elif accion_horario == "desarmar":
            self.desarmar(ahora, "horario")

    def _detalle(self, ev, modo, ahora):
        cfg = self.reglas.cfg
        if modo == "mantenimiento":
            return "Registrado en modo mantenimiento"
        textos = {
            "paso": "Presencia breve (< %d s): alguien paso cerca, sin alarma" % cfg["persistencia_s"],
            "aproximacion": ("Presencia en horario de clase: se registra y se ignora" if modo == "clase"
                             else "Aproximacion sostenida (>= %d s) cerca del objeto" % cfg["persistencia_s"]),
            "aviso_fin": "La persona se alejo: aviso finalizado",
            "retiro": ("Objeto retirado de su lugar: %d s para desarmar" % cfg["gracia_s"]
                       if self.estado in (ARMADO, AVISO) else "Objeto retirado (sistema desarmado)"),
            "regreso": "El objeto volvio a su lugar",
            "pir_listo": "PIR estabilizado: inicia la deteccion de presencia",
        }
        return textos.get(ev, ev)

    def _aplicar(self, accion, ahora):
        if accion == "AVISO":
            if self.estado == ARMADO and not self.en_enfriamiento(ahora):
                self._cambiar(AVISO, ahora)
        elif accion == "ALERTA":
            if self.estado in (ARMADO, AVISO):
                self._cambiar(ALERTA, ahora)
        elif accion == "REGRESO":
            if self.estado == ALERTA:
                self._cambiar(ARMADO, ahora)
                self.act.bip(1, 2200, 80)
        elif accion == "FIN_PRESENCIA":
            if self.estado == AVISO:
                self._cambiar(ARMADO, ahora)
                self._iniciar_enfriamiento(ahora)

    def _temporizadores(self, ahora, modo):
        cfg = self.reglas.cfg
        t = self.ms_en_estado(ahora)
        e = self.estado
        if e == SALIDA and t >= cfg["tiempo_salida_s"] * 1000:
            if self.obj.presente:
                self._cambiar(ARMADO, ahora)
                self.act.bip(2, 2500, 80, 80)
                self._log("armado", "info", "Sistema armado en modo %s" % modo)
            else:
                self._cambiar(DESARMADO, ahora)
                self.act.bip(3, 600, 150, 100)
                self.avisar("Pon el objeto")
                self._log("comando_rechazado", "info", "No se armo: falta el objeto")
        elif e == ALERTA and t >= cfg["gracia_s"] * 1000:
            self._cambiar(ALARMA, ahora)
            self._log("alarma_critica", "critica", "ALARMA: retiro no autorizado del objeto")
        elif (e == ALARMA and self.escalamientos < cfg["escalamientos_max"]
              and time.ticks_diff(ahora, self.t_escala) >= cfg["escalamiento_s"] * 1000):
            self.escalamientos += 1
            self.t_escala = ahora
            if not self.silenciado:
                self.act.poner("escalada")
            self._log("escalamiento", "critica",
                      "Alarma critica sin atender: escalamiento %d" % self.escalamientos)
            if self.al_cambiar:
                self.al_cambiar()
        elif (e == AVISO and not self.aviso_escalado
              and t >= cfg["escalamiento_s"] * 1000):
            self.aviso_escalado = True
            if not self.silenciado:
                self.act.poner("aviso2")
            self._log("alerta", "alerta", "La persona sigue %d s cerca sin que nadie confirme" % cfg["escalamiento_s"])
            if self.al_cambiar:
                self.al_cambiar()
        elif e == CONFIRMADA and self.obj.presente:
            self._cambiar(ARMADO, ahora)
            self._iniciar_enfriamiento(ahora)
            self._log("armado", "info", "Objeto devuelto: sistema armado de nuevo")
        elif e == AVISO and modo != "vigilancia":
            self._cambiar(ARMADO, ahora)
        elif (e == ARMADO and modo == "vigilancia" and self.pir.persistente
              and not self.en_enfriamiento(ahora)):
            # la persona sigue ahi despues del enfriamiento
            self._cambiar(AVISO, ahora)
            self._log("aproximacion", "aviso", "La presencia continua despues del enfriamiento")

    # ---------- datos para /estado ----------
    def estado_dict(self, ahora):
        if not self.pir.listo:
            area = "calentando"
        else:
            area = "presencia" if self.pir.activo else "vacia"
        return {"modo": self.modo, "armado": self.estado in ESTADOS_ARMADOS,
                "estado": NOMBRE_JSON.get(self.estado, self.estado), "nivel": self.nivel(),
                "area": area, "objeto": "en_su_lugar" if self.obj.presente else "retirado",
                "gracia_restante_s": self.gracia_restante(ahora),
                "escalamientos": self.escalamientos, "silenciado": self.silenciado,
                "reglas_version": self.reglas.cfg["version"]}

    # ---------- textos para la pantalla ----------
    def pantalla(self, ahora):
        cfg = self.reglas.cfg
        t = self.ms_en_estado(ahora)
        titulos = {"vigilancia": "VIGILANCIA", "clase": "HORARIO CLASE",
                   "mantenimiento": "MANTENIMIENTO"}
        titulo = titulos.get(self.modo, self.modo.upper())
        e = self.estado
        if e == SALIDA:
            l1 = "ARMANDO EN %ds" % max(0, cfg["tiempo_salida_s"] - t // 1000)
        elif e == AVISO:
            l1 = ">> ALERTA <<" if self.aviso_escalado else ">> AVISO <<"
        elif e == ALERTA:
            l1 = "ALERTA! %ds" % self.gracia_restante(ahora)
        elif e == ALARMA:
            l1 = "CRITICA ESC.%d" % self.escalamientos if self.escalamientos else "ALARMA CRITICA"
        elif e == MANTENIMIENTO:
            l1 = "SIN ALARMAS"
        else:
            l1 = "Estado: " + e if len(e) <= 8 else e
        l2 = "Objeto: EN LUGAR" if self.obj.presente else "Objeto: RETIRADO"
        if not self.pir.listo:
            l3 = "PIR: listo en %ds" % self.pir.segundos_para_listo(ahora)
        else:
            l3 = "Area: presencia" if self.pir.activo else "Area: vacia"
        if self.mensaje and time.ticks_diff(ahora, self.t_mensaje) < 3000:
            l4 = self.mensaje
        elif (ahora // 3000) % 2 and self.red is not None:
            red = "OK" if self.red.mqtt_ok else ("WIFI" if self.red.wifi_ok else "CAIDA")
            l4 = "Red:%s P%d" % (red, self.red.almacen.cantidad)
        else:
            ayuda = {DESARMADO: "Btn 2s: armar", SALIDA: "Btn: cancelar",
                     ARMADO: "Area monitoreada", AVISO: "Btn: confirmar",
                     ALERTA: "Btn: desarmar", ALARMA: "Btn: confirmar",
                     CONFIRMADA: "Btn 2s: desarmar",
                     MANTENIMIENTO: "Quedan %d min" % self.reglas.minutos_mant_restantes(ahora)}
            l4 = ayuda.get(e, "")
        return titulo, [l1, l2, l3, l4]
