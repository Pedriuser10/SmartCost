"""Usuarios (roles, 2026-12-12): quién entra a la app y qué puede hacer.

Solo para propietario y administrador (el guardia de navegación no deja entrar a los demás).
Las reglas están en services/auth.py y services/permisos.py; esta pantalla solo las usa:
- crear cuentas con una contraseña temporal que se cambia al entrar;
- cambiar el rol, activar o desactivar, restablecer la contraseña o quitar una cuenta, según
  lo que el rol permita (el administrador solo gestiona editores y lectores);
- cambiar la propia contraseña y, el propietario, traspasar la propiedad.

Invitaciones por correo (2026-12-12, etapa 1 de la nube): si la instalación tiene
data/nube.json, una sección permite conectar el dispositivo con Google (solo el propietario
con su contraseña), invitar por correo, revocar invitaciones y ver o quitar miembros. Las
reglas están en services/cuentas_google.py y en el servidor (RLS y funciones).
"""
from datetime import datetime

from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from services import auth, cuentas_google as G, google_login, nube, permisos as P
from views import estado, estilo as e

ANCHO_TABLA_COMPLETA = dp(760)
COLUMNAS = [("USUARIO", None, "left"), ("ROL", dp(150), "left"), ("ESTADO", dp(190), "right")]
TONO_ROL = {P.PROPIETARIO: "acento", P.ADMINISTRADOR: "verde", P.EDITOR: "ambar", P.LECTOR: "gris"}


def _estado(u):
    if not u["activo"]:
        return "Desactivada", "rojo"
    if u["debe_cambiar_clave"]:
        return "Clave temporal", "ambar"
    return "Activa", "verde"


def _en_principal(funcion, *args):
    Clock.schedule_once(lambda dt: funcion(*args), 0)


def _fecha(texto):
    """«2026-12-19T03:00:00+00:00» → «19-12-2026» (hora local)."""
    try:
        return datetime.fromisoformat(str(texto).replace("Z", "+00:00")).astimezone().strftime("%d-%m-%Y")
    except ValueError:
        return ""


def _derecha(widget, alto=dp(26)):
    caja = MDBoxLayout(size_hint_y=None, height=alto)
    caja.add_widget(Widget())
    caja.add_widget(widget)
    return caja


class UsuariosScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="usuarios", md_bg_color=e.FONDO, **kwargs)
        self.dialog = None
        self._dibujada = estado.Recordar()
        self._version = 0  # sube con cada cambio: usuarios.json no está en la firma de datos

        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16),
                                     padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        self.cabecera = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        textos.add_widget(e.etiqueta("Inicio / Usuarios", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Usuarios", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Quién entra a la app y qué puede hacer cada uno.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_crear = e.boton("+ Crear usuario", self.abrir_crear, tipo="primario", ancho=dp(180))
        self.btn_crear.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_crear)
        self.contenido.add_widget(self.cabecera)

        # mi cuenta
        self.mi_cuenta = e.tarjeta(padding=(dp(18), dp(14)), spacing=dp(10))
        self.lbl_mi_cuenta = e.etiqueta("", "cuerpo", markup=True)
        self.mi_cuenta.add_widget(self.lbl_mi_cuenta)
        self.acciones_cuenta = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        self.btn_clave = e.boton("Cambiar mi contraseña", self.abrir_mi_clave, tipo="borde", alto=dp(36))
        self.btn_traspasar = e.boton("Traspasar la propiedad", self.abrir_traspaso, tipo="borde", alto=dp(36))
        self.mi_cuenta.add_widget(self.acciones_cuenta)
        self.contenido.add_widget(self.mi_cuenta)

        self.lbl_mensaje = e.etiqueta("", "pequeno", e.VERDE)
        self.contenido.add_widget(self.lbl_mensaje)

        # invitaciones por correo (solo si la instalación está conectada a la nube)
        self.titulo_nube = e.etiqueta("INVITACIONES POR CORREO", "etiqueta", e.TEXTO_TENUE, negrita=True)
        self.tarjeta_nube = e.tarjeta(padding=(dp(18), dp(14)), spacing=dp(10))
        self.slot_nube = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16))
        self.contenido.add_widget(self.slot_nube)
        self.datos_nube = None

        self.contenido.add_widget(e.etiqueta("CUENTAS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)

        self.contenido.add_widget(e.etiqueta("QUÉ PUEDE HACER CADA ROL", "etiqueta", e.TEXTO_TENUE, negrita=True))
        roles = e.tarjeta(padding=(0, dp(4)))
        for i, rol in enumerate(P.ROLES):
            if i:
                roles.add_widget(e.separador())
            pill = e.pildora(P.NOMBRES[rol], TONO_ROL[rol])
            marco = MDBoxLayout(size_hint=(None, None), size=(dp(130), dp(26)), pos_hint={"center_y": 0.5})
            pill.pos_hint = {"center_y": 0.5}
            marco.add_widget(pill)
            roles.add_widget(e.fila_tabla([marco, e.celda(P.DESCRIPCIONES[rol], color=e.TEXTO)]))
        self.contenido.add_widget(roles)
        self.bind(width=self._acomodar)

    # ---------- diseño y datos ----------

    def _acomodar(self, *args):
        ancho = self.width
        self.cabecera.orientation = "horizontal" if ancho >= dp(760) else "vertical"
        self.acciones_cuenta.orientation = "horizontal" if ancho >= dp(600) else "vertical"
        relleno = dp(36) if ancho >= dp(760) else dp(16)
        self.contenido.padding = (relleno, dp(28) if relleno > dp(20) else dp(20))
        compacta = ancho < ANCHO_TABLA_COMPLETA
        if compacta != getattr(self, "_compacta", None):
            self._compacta = compacta
            if self.manager is not None:
                self.refrescar()

    def on_pre_enter(self, *args):
        self.lbl_mensaje.text = ""
        self.refrescar(forzar=False)
        self.cargar_nube()

    def refrescar(self, forzar=True):
        compacta = self.width < ANCHO_TABLA_COMPLETA
        if forzar:
            self._dibujada.olvidar()
        if self._dibujada.igual(compacta, self._version) and not forzar:
            return
        rol = auth.rol_actual
        self.lbl_mi_cuenta.text = f"Entraste como [b]{auth.usuario_actual}[/b] · {P.NOMBRES.get(rol, '')}"
        self.acciones_cuenta.clear_widgets()
        if auth.metodo_actual == auth.GOOGLE:  # la contraseña es la de Google
            self.lbl_mi_cuenta.text += " · con Google"
        else:
            self.acciones_cuenta.add_widget(self.btn_clave)
            if rol == P.PROPIETARIO:
                self.acciones_cuenta.add_widget(self.btn_traspasar)
        self.usuarios = auth.listar_usuarios()
        self.tabla.clear_widgets()
        if not compacta:
            self.tabla.add_widget(e.encabezado_tabla(COLUMNAS))
        self.filas = {}
        for u in self.usuarios:
            fila = self._fila(u, compacta)
            self.filas[u["nombre"]] = fila
            self.tabla.add_widget(fila)

    def _cambio(self, mensaje):
        self._version += 1
        self.lbl_mensaje.text = mensaje
        self.refrescar()

    def _fila(self, u, compacta):
        rol = u["rol"] or P.LECTOR
        yo = u["nombre"].lower() == (auth.usuario_actual or "").lower()
        gestionable = not yo and P.puede_gestionar(auth.rol_actual, rol)
        nombre = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        nombre.add_widget(e.celda(u["nombre"] + (" (tú)" if yo else ""), negrita=True))
        detalle = "Toca para gestionar" if gestionable else ("Tu cuenta" if yo else "Tu rol no puede gestionarla")
        nombre.add_widget(e.celda(detalle, estilo="pequeno", color=e.TEXTO_TENUE))
        texto_estado, tono_estado = _estado(u)
        abrir = (lambda u=u: self.abrir_gestion(u)) if gestionable else None
        if compacta:
            pills = MDBoxLayout(adaptive_size=True, spacing=dp(6))
            pills.add_widget(e.pildora(P.NOMBRES[rol], TONO_ROL[rol]))
            pills.add_widget(e.pildora(texto_estado, tono_estado))
            nombre.add_widget(pills)
            return e.fila_tabla([nombre], abrir, relleno=dp(14))
        pill_rol = MDBoxLayout(size_hint_y=None, height=dp(26))
        pill_rol.add_widget(e.pildora(P.NOMBRES[rol], TONO_ROL[rol]))
        return e.fila_tabla([
            nombre,
            e.celda(pill_rol, COLUMNAS[1][1]),
            e.celda(_derecha(e.pildora(texto_estado, tono_estado)), COLUMNAS[2][1]),
        ], abrir, alto_min=dp(56))

    # ---------- piezas de los diálogos ----------

    def _dialogo(self, titulo, cuerpo, botones):
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12), padding=(0, dp(4)))
        for w in cuerpo:
            caja.add_widget(w)
        maximo = min(dp(520), max(dp(240), Window.height * 0.55))
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None, height=maximo)
        desplazable.add_widget(caja)
        caja.bind(height=lambda *_: setattr(desplazable, "height", min(caja.height, maximo)))  # sin espacio vacío
        self.dialog = MDDialog(
            MDDialogHeadlineText(text=titulo),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(*[MDButton(MDButtonText(text=t), style="text", on_release=lambda *_, f=f: f())
                                      for t, f in botones]),
        )
        self.dialog.open()

    def _campo(self, pista, clave=False):
        return MDTextField(MDTextFieldHintText(text=pista), password=clave)

    def _selector_rol(self, roles, actual):
        """Botones de rol excluyentes. Devuelve (widget, función que entrega el elegido)."""
        rejilla = MDGridLayout(cols=2, spacing=dp(8), adaptive_height=True)
        elegido = {"rol": actual}
        botones = {}

        def marcar(rol):
            elegido["rol"] = rol
            for r, b in botones.items():
                e.estilo_boton(b, "oscuro" if r == rol else "borde")

        for rol in roles:
            botones[rol] = e.boton(P.NOMBRES[rol], lambda r=rol: marcar(r), tipo="borde", alto=dp(34))
            rejilla.add_widget(botones[rol])
        marcar(actual)
        self.botones_rol = botones
        return rejilla, lambda: elegido["rol"]

    def _error(self):
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        return self.lbl_error

    def _resultado(self, ok, msg):
        if not ok:
            self.lbl_error.text = msg
            return
        self.dialog.dismiss()
        self._cambio(msg)

    # ---------- crear ----------

    def abrir_crear(self):
        roles = P.roles_que_asigna(auth.rol_actual)
        if not roles:
            return
        self.campo_nombre = self._campo("Nombre de usuario")
        self.campo_temporal = self._campo("Contraseña temporal")
        selector, self._rol_elegido = self._selector_rol(roles, roles[-1])
        ayuda = e.etiqueta("La persona deberá cambiar la contraseña temporal la primera vez que entre. "
                           "8 a 64 caracteres, con mayúscula, minúscula, número y símbolo.", "pequeno", e.TEXTO)
        self._dialogo("Crear usuario",
                      [self.campo_nombre, self.campo_temporal, ayuda, e.etiqueta("Rol", "pequeno", e.TEXTO_TENUE),
                       selector, self._error()],
                      [("CANCELAR", lambda: self.dialog.dismiss()), ("CREAR", self._crear)])

    def _crear(self):
        self._resultado(*auth.crear_usuario(self.campo_nombre.text, self.campo_temporal.text, self._rol_elegido()))

    # ---------- gestionar una cuenta ----------

    def abrir_gestion(self, u):
        self._gestionado = u
        rol = u["rol"] or P.LECTOR
        selector, self._rol_elegido = self._selector_rol(P.roles_que_asigna(auth.rol_actual), rol)
        self.campo_temporal = self._campo("Contraseña temporal nueva (solo para restablecer)")
        acciones = MDBoxLayout(adaptive_height=True, spacing=dp(8), orientation="vertical")
        acciones.add_widget(e.boton("Desactivar la cuenta" if u["activo"] else "Activar la cuenta",
                                    lambda: self._resultado(*auth.activar(u["nombre"], not u["activo"])),
                                    tipo="borde", alto=dp(36)))
        acciones.add_widget(e.boton("Restablecer la contraseña",
                                    lambda: self._resultado(*auth.restablecer_clave(u["nombre"],
                                                                                    self.campo_temporal.text)),
                                    tipo="borde", alto=dp(36)))
        acciones.add_widget(e.boton("Quitar la cuenta", lambda: self._confirmar_quitar(u), tipo="borde", alto=dp(36)))
        texto_estado, _ = _estado(u)
        self._dialogo(u["nombre"],
                      [e.etiqueta(f"{P.NOMBRES[rol]} · {texto_estado}", "pequeno", e.TEXTO),
                       e.etiqueta("Rol", "pequeno", e.TEXTO_TENUE), selector, self.campo_temporal, acciones,
                       self._error()],
                      [("CERRAR", lambda: self.dialog.dismiss()), ("GUARDAR ROL", self._guardar_rol)])

    def _guardar_rol(self):
        self._resultado(*auth.cambiar_rol(self._gestionado["nombre"], self._rol_elegido()))

    def _confirmar_quitar(self, u):
        def aceptar(*_):
            confirmacion.dismiss()
            self._resultado(*auth.quitar_usuario(u["nombre"]))

        confirmacion = MDDialog(
            MDDialogHeadlineText(text="Confirmar"),
            MDDialogContentContainer(MDLabel(text=f"¿Quitar la cuenta «{u['nombre']}»? Ya no podrá entrar.",
                                             adaptive_height=True)),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: confirmacion.dismiss()),
                MDButton(MDButtonText(text="QUITAR"), style="text", on_release=aceptar),
            ),
        )
        confirmacion.open()

    # ---------- mi cuenta ----------

    def abrir_mi_clave(self):
        self.campo_actual = self._campo("Contraseña actual", clave=True)
        self.campo_nueva = self._campo("Contraseña nueva", clave=True)
        self.campo_repetir = self._campo("Repetir contraseña nueva", clave=True)
        self._dialogo("Cambiar mi contraseña", [self.campo_actual, self.campo_nueva, self.campo_repetir, self._error()],
                      [("CANCELAR", lambda: self.dialog.dismiss()), ("GUARDAR", self._guardar_mi_clave)])

    def _guardar_mi_clave(self):
        self._resultado(*auth.cambiar_clave(self.campo_actual.text, self.campo_nueva.text, self.campo_repetir.text))

    def abrir_traspaso(self):
        candidatos = [u for u in self.usuarios
                      if u["activo"] and u["nombre"].lower() != (auth.usuario_actual or "").lower()]
        self._elegido_traspaso = None
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6))
        self.botones_traspaso = {}

        def elegir(nombre):
            self._elegido_traspaso = nombre
            for n, b in self.botones_traspaso.items():
                e.estilo_boton(b, "oscuro" if n == nombre else "borde")

        for u in candidatos:
            b = e.boton(f"{u['nombre']} · {P.NOMBRES.get(u['rol'] or P.LECTOR)}", lambda n=u["nombre"]: elegir(n),
                        tipo="borde", alto=dp(34))
            self.botones_traspaso[u["nombre"]] = b
            lista.add_widget(b)
        if not candidatos:
            lista.add_widget(e.etiqueta("No hay otra cuenta activa. Crea una primero.", "pequeno", e.TEXTO))
        self.campo_propia = self._campo("Tu contraseña, para confirmar", clave=True)
        aviso = e.etiqueta("La cuenta elegida pasa a ser el propietario y tú quedas como administrador. "
                           "Solo puede haber un propietario.", "pequeno", e.TEXTO)
        self._dialogo("Traspasar la propiedad", [aviso, lista, self.campo_propia, self._error()],
                      [("CANCELAR", lambda: self.dialog.dismiss()), ("TRASPASAR", self._traspasar)])

    def _traspasar(self):
        if not self._elegido_traspaso:
            self.lbl_error.text = "Elige a quién traspasar la propiedad."
            return
        ok, msg = auth.transferir_propiedad(self._elegido_traspaso, self.campo_propia.text)
        self._resultado(ok, msg)


    # ---------- invitaciones por correo (nube) ----------

    def cargar_nube(self):
        self.slot_nube.clear_widgets()
        if not nube.configurada():
            return
        self.slot_nube.add_widget(self.titulo_nube)
        self.slot_nube.add_widget(self.tarjeta_nube)
        self._nube_texto("Cargando…")
        self._carga_nube = carga = getattr(self, "_carga_nube", 0) + 1

        def vigente(funcion):  # una respuesta lenta no pisa a una carga más nueva
            return lambda dato: funcion(dato) if carga == self._carga_nube else None

        google_login.en_hilo(G.panel, vigente(self._mostrar_nube), vigente(self._error_nube), _en_principal)

    def _error_nube(self, mensaje):
        self._nube_texto(mensaje, e.ROJO)
        if G.sesion is not None or G.vinculo_seguro() is not None:
            self.tarjeta_nube.add_widget(e.boton("Reintentar", self.cargar_nube, tipo="borde", alto=dp(36)))

    def _nube_texto(self, texto, color=None):
        self.tarjeta_nube.clear_widgets()
        self.lbl_nube = e.etiqueta(texto, "cuerpo", e.TEXTO if color is None else color, markup=True)
        self.tarjeta_nube.add_widget(self.lbl_nube)

    def _mostrar_nube(self, datos):
        self.datos_nube = datos
        negocio, rol = datos["negocio"], datos["rol"]
        if negocio is None:
            if auth.metodo_actual == auth.LOCAL and auth.rol_actual == P.PROPIETARIO:
                self._nube_texto("Conecta este dispositivo con tu cuenta de Google para invitar por correo. "
                                 "Los datos siguen guardados en este dispositivo.")
                self.btn_conectar = e.boton("Conectar con Google", self.conectar_con_google, tipo="primario",
                                            alto=dp(38))
                self.tarjeta_nube.add_widget(self.btn_conectar)
            else:
                self._nube_texto("Este dispositivo no está conectado a la nube. Solo el propietario, entrando con su "
                                 "usuario y contraseña, puede conectarlo.")
            return
        if datos["correo"] is None:
            self._nube_texto(f"Este dispositivo es de [b]{negocio['nombre']}[/b] en la nube. Entra con Google para "
                             "invitar por correo.")
            self.btn_entrar_google = e.boton("Entrar con Google", self.entrar_con_google, tipo="primario", alto=dp(38))
            self.tarjeta_nube.add_widget(self.btn_entrar_google)
            return
        if rol not in G.ROLES_INVITABLES:
            self._nube_texto(f"Tu cuenta de Google ({datos['correo']}) no es propietario ni administrador de "
                             f"[b]{negocio['nombre']}[/b].")
            return
        self._nube_texto(f"[b]{negocio['nombre']}[/b] · tú: {datos['correo']} ({P.NOMBRES[rol]})")
        self.btn_invitar = e.boton("+ Invitar por correo", self.abrir_invitar, tipo="primario", alto=dp(38))
        self.tarjeta_nube.add_widget(self.btn_invitar)

        self.tarjeta_nube.add_widget(e.etiqueta("PENDIENTES", "etiqueta", e.TEXTO_TENUE, negrita=True))
        if not datos["pendientes"]:
            self.tarjeta_nube.add_widget(e.etiqueta("No hay invitaciones pendientes.", "pequeno", e.TEXTO_TENUE))
        self.filas_pendientes = {}
        for inv in datos["pendientes"]:
            vence = "Vencida" if inv.get("vencida") else f"Vence el {_fecha(inv.get('vence_en'))}"
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            textos.add_widget(e.celda(inv["correo"], negrita=True))
            textos.add_widget(e.celda(f"{P.NOMBRES.get(inv['rol'], inv['rol'])} · {vence}", estilo="pequeno",
                                      color=e.ROJO if inv.get("vencida") else e.TEXTO_TENUE))
            fila = MDBoxLayout(adaptive_height=True, spacing=dp(10))
            fila.add_widget(textos)
            b = e.boton("Revocar", lambda inv=inv: self._confirmar_nube(
                f"¿Revocar la invitación a {inv['correo']}? El código dejará de servir.", "REVOCAR",
                lambda: G.revocar(inv["id"])), tipo="borde", alto=dp(34), ancho=dp(110))
            b.pos_hint = {"center_y": 0.5}
            fila.add_widget(b)
            self.filas_pendientes[inv["correo"]] = fila
            self.tarjeta_nube.add_widget(fila)

        self.tarjeta_nube.add_widget(e.etiqueta("MIEMBROS EN LA NUBE", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.filas_miembros = {}
        for m in datos["miembros"]:
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            textos.add_widget(e.celda((m.get("nombre") or m["correo"]) + (" (tú)" if m.get("soy_yo") else ""),
                                      negrita=True))
            textos.add_widget(e.celda(f"{m['correo']} · {P.NOMBRES.get(m['rol'], m['rol'])}", estilo="pequeno",
                                      color=e.TEXTO_TENUE))
            fila = MDBoxLayout(adaptive_height=True, spacing=dp(10))
            fila.add_widget(textos)
            if rol == P.PROPIETARIO and not m.get("soy_yo") and m["rol"] != P.PROPIETARIO:
                b = e.boton("Quitar", lambda m=m: self._confirmar_nube(
                    f"¿Quitar a {m['correo']} del negocio? Ya no podrá entrar con Google.", "QUITAR",
                    lambda: G.quitar(m["usuario_id"])), tipo="borde", alto=dp(34), ancho=dp(110))
                b.pos_hint = {"center_y": 0.5}
                fila.add_widget(b)
            self.filas_miembros[m["correo"]] = fila
            self.tarjeta_nube.add_widget(fila)

    def _confirmar_nube(self, texto, verbo, accion):
        def aceptar():
            self.dialog.dismiss()
            self._nube_texto("Un momento…")
            google_login.en_hilo(accion, lambda _: self.cargar_nube(), self._error_nube, _en_principal)

        self.aceptar_nube = aceptar
        self._dialogo("Confirmar", [e.etiqueta(texto, "cuerpo", e.TEXTO)],
                      [("CANCELAR", lambda: self.dialog.dismiss()), (verbo, aceptar)])

    # entrar o conectar con Google

    def entrar_con_google(self):
        self._nube_texto("Se abrió el navegador: entra con tu cuenta de Google y vuelve a SmartCost.")
        google_login.iniciar(lambda s: self._con_sesion(G.abrir_sesion, s), self._error_nube, _en_principal)

    def _con_sesion(self, funcion, s):
        try:
            funcion(s)
        except G.ErrorCuenta as ex:
            return self._error_nube(str(ex))
        self.cargar_nube()

    def conectar_con_google(self):
        self._nube_texto("Se abrió el navegador: entra con tu cuenta de Google y vuelve a SmartCost.")
        google_login.iniciar(self._elegir_conexion, self._error_nube, _en_principal)

    def _elegir_conexion(self, s):
        self._sesion_conexion = s
        self._nube_texto("Revisando tu cuenta…")
        google_login.en_hilo(lambda: G.negocios_propios(s), self._dialogo_conectar, self._error_nube, _en_principal)

    def _dialogo_conectar(self, propios):
        from services import tienda_service
        try:
            sugerido = tienda_service.obtener_datos_tienda().get("nombre_tienda") or ""
        except Exception:  # noqa: BLE001 - solo es una sugerencia
            sugerido = ""
        s = self._sesion_conexion
        cuerpo = [e.etiqueta(f"Cuenta de Google: [b]{s.correo}[/b]. Quedarás como propietario del negocio en la nube.",
                             "cuerpo", e.TEXTO, markup=True)]
        for n in propios:
            cuerpo.append(e.boton(f"Usar «{n['nombre']}»", lambda n=n: self._conectar(negocio=n), tipo="borde",
                                  alto=dp(36)))
        self.campo_negocio_nube = self._campo("Nombre del negocio")
        self.campo_negocio_nube.text = sugerido
        cuerpo += [e.etiqueta("CREAR EL NEGOCIO EN LA NUBE", "etiqueta", e.TEXTO_TENUE, negrita=True),
                   self.campo_negocio_nube, self._error()]
        self._dialogo("Conectar con Google", cuerpo,
                      [("CANCELAR", self._cancelar_conexion),
                       ("CREAR Y CONECTAR", lambda: self._conectar(nombre=self.campo_negocio_nube.text))])
        self.cargar_nube()

    def _cancelar_conexion(self):
        self._sesion_conexion = None
        self.dialog.dismiss()

    def _conectar(self, nombre=None, negocio=None):
        s = self._sesion_conexion
        self.lbl_error.text = "Un momento…"

        def listo(_):
            self.dialog.dismiss()
            self.lbl_mensaje.text = "Dispositivo conectado con Google."
            self.cargar_nube()

        google_login.en_hilo(lambda: G.conectar_dispositivo(s, nombre=nombre, negocio=negocio), listo,
                             lambda m: setattr(self.lbl_error, "text", m), _en_principal)

    # invitar

    def abrir_invitar(self):
        roles = G.ROLES_INVITABLES.get((self.datos_nube or {}).get("rol"), ())
        if not roles:
            return
        self.campo_correo = self._campo("Correo de la persona (su cuenta de Google)")
        selector, self._rol_elegido = self._selector_rol(roles, P.LECTOR)
        ayuda = e.etiqueta("Recibirá un código que solo sirve con ese correo y vence en 7 días.", "pequeno", e.TEXTO)
        self._dialogo("Invitar por correo",
                      [self.campo_correo, e.etiqueta("Rol", "pequeno", e.TEXTO_TENUE), selector, ayuda, self._error()],
                      [("CANCELAR", lambda: self.dialog.dismiss()), ("INVITAR", self._invitar)])

    def _invitar(self):
        correo, rol = self.campo_correo.text, self._rol_elegido()
        self.lbl_error.text = "Un momento…"

        def listo(inv):
            self.dialog.dismiss()
            self._mostrar_invitacion(inv)
            self.cargar_nube()

        google_login.en_hilo(lambda: G.invitar(correo, rol), listo, lambda m: setattr(self.lbl_error, "text", m),
                             _en_principal)

    def _mostrar_invitacion(self, inv):
        """El código se ve solo esta vez (en la nube queda su huella): se envía o se copia ahora."""
        self.invitacion = inv
        quien = (G.sesion.nombre or G.sesion.correo) if G.sesion else "El propietario"
        self.enlace_correo = G.correo_invitacion(inv, quien)
        self.lbl_codigo = e.etiqueta(inv["codigo"], "titulo", e.TEXTO, negrita=True)
        cuerpo = [e.etiqueta(f"Invitación para [b]{inv['correo']}[/b] como {P.NOMBRES.get(inv['rol'], inv['rol'])}. "
                             "Este es el código; no se volverá a mostrar:", "cuerpo", e.TEXTO, markup=True),
                  self.lbl_codigo,
                  e.boton("Enviar por correo", self._enviar_correo, tipo="primario", alto=dp(38)),
                  e.boton("Copiar el código", lambda: self._copiar(inv["codigo"]), tipo="borde", alto=dp(38)),
                  self._error()]
        self.lbl_error.text_color = e.TEXTO_TENUE
        self._dialogo("Invitación creada", cuerpo, [("LISTO", lambda: self.dialog.dismiss())])

    def _enviar_correo(self):
        if not google_login.abrir_enlace(self.enlace_correo):
            self.lbl_error.text = "No hay una app de correo para abrir: copia el código y envíalo por otro medio."

    def _copiar(self, codigo):
        Clipboard.copy(codigo)
        self.lbl_error.text = "Código copiado."
