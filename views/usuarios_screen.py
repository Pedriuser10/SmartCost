"""Usuarios (roles, 2026-12-12): quién entra a la app y qué puede hacer.

Solo para propietario y administrador (el guardia de navegación no deja entrar a los demás).
Las reglas están en services/auth.py y services/permisos.py; esta pantalla solo las usa:
- crear cuentas con una contraseña temporal que se cambia al entrar;
- cambiar el rol, activar o desactivar, restablecer la contraseña o quitar una cuenta, según
  lo que el rol permita (el administrador solo gestiona editores y lectores);
- cambiar la propia contraseña y, el propietario, traspasar la propiedad.
"""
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

from services import auth, permisos as P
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

    def refrescar(self, forzar=True):
        compacta = self.width < ANCHO_TABLA_COMPLETA
        if forzar:
            self._dibujada.olvidar()
        if self._dibujada.igual(compacta, self._version) and not forzar:
            return
        rol = auth.rol_actual
        self.lbl_mi_cuenta.text = f"Entraste como [b]{auth.usuario_actual}[/b] · {P.NOMBRES.get(rol, '')}"
        self.acciones_cuenta.clear_widgets()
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
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(520), max(dp(240), Window.height * 0.55)))
        desplazable.add_widget(caja)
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
