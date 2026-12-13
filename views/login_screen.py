"""Pantalla de inicio de sesión y registro (diseño aprobado en el prototipo del 2026-11-26).

Fondo claro con puntos, la marca arriba a la izquierda, pestañas "Iniciar sesión" /
"Crear cuenta" en la misma pantalla y campos con etiqueta e ícono. Solo cambia la
presentación: las reglas (services/auth.py), los intentos y el bloqueo siguen iguales.

Roles (2026-12-12): «Crear cuenta» solo aparece mientras no exista ninguna cuenta (esa
primera es la del propietario). Quien entra con una contraseña temporal debe cambiarla
antes de seguir.

Google (2026-12-12): si la instalación tiene data/nube.json aparece «Continuar con Google».
Las reglas de quién entra y con qué rol están en services/cuentas_google.py; aquí solo se
muestran los pasos (dispositivo nuevo: crear negocio, elegir uno o usar un código).
"""
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.image import Image
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.card import MDCard
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText, MDTextFieldLeadingIcon, MDTextFieldTrailingIcon
from kivy.utils import get_color_from_hex

from services import auth, cuentas_google as G, google_login, nube
from services.analytics_service import registrar_evento
from services.permisos import NOMBRES as P_NOMBRES
from views import estilo as e
from views import marca
from views import fondo
from views.fondo import FONDO, FondoPuntos
from views.utils import alto_segun_texto

FONDO_PESTANAS = get_color_from_hex("#EEF2F5")
BLANCO = (1, 1, 1, 1)
TEXTO = marca.TEXTO
TEXTO_ETIQUETA = get_color_from_hex("#2A3646")
TEXTO_SUAVE = marca.TEXTO_SUAVE
ACENTO = marca.TURQUESA_OSCURO           # texto blanco encima: 4,9:1
DESHABILITADO = get_color_from_hex("#E3E8EE")
VERDE = get_color_from_hex("#1B6B43")
ROJO = get_color_from_hex("#9B1C14")
FONDO_ERROR = get_color_from_hex("#FDECEA")
FONDO_EXITO = get_color_from_hex("#E3F3EA")
BORDE_CAMPO = get_color_from_hex("#D5DDE6")
SOBRE_ACENTO = (1, 1, 1, 1)              # texto del botón principal (blanco en los dos modos)

_CLARO = {n: globals()[n] for n in ("FONDO_PESTANAS", "BLANCO", "TEXTO", "TEXTO_ETIQUETA", "TEXTO_SUAVE", "ACENTO",
                                    "DESHABILITADO", "VERDE", "ROJO", "FONDO_ERROR", "FONDO_EXITO", "BORDE_CAMPO")}
_OSCURO = {n: get_color_from_hex(c) for n, c in (
    ("FONDO_PESTANAS", "#26262C"), ("BLANCO", "#1C1C21"), ("TEXTO", "#F4F4F5"), ("TEXTO_ETIQUETA", "#E4E4E7"),
    ("TEXTO_SUAVE", "#A1A1AA"), ("ACENTO", "#0E7C7B"), ("DESHABILITADO", "#2A2A31"), ("VERDE", "#4ADE80"),
    ("ROJO", "#F87171"), ("FONDO_ERROR", "#3A1517"), ("FONDO_EXITO", "#0F2A1A"), ("BORDE_CAMPO", "#3F3F46"))}


def aplicar_paleta(oscuro):
    """Modo oscuro (2026-12-12): views/tema.py la llama antes de dibujar la pantalla."""
    global FONDO
    globals().update(_OSCURO if oscuro else _CLARO)
    FONDO = fondo.FONDO


def _etiqueta(texto="", estilo=("Body", "medium"), color=None, negrita=False, **kw):
    color = TEXTO if color is None else color
    return alto_segun_texto(MDLabel(text=texto, font_style=estilo[0], role=estilo[1], bold=negrita,
                                    theme_text_color="Custom", text_color=color, **kw))


def _campo(icono, password=False):
    """Campo con ícono a la izquierda (y ojito a la derecha si es contraseña)."""
    partes = [MDTextFieldLeadingIcon(icon=icono)]
    ojo = None
    if password:
        ojo = MDTextFieldTrailingIcon(icon="eye-off")
        partes.append(ojo)
    campo = MDTextField(*partes, mode="outlined", password=password, theme_bg_color="Custom",
                        fill_color_normal=BLANCO, fill_color_focus=BLANCO, theme_line_color="Custom",
                        line_color_normal=BORDE_CAMPO, line_color_focus=ACENTO)
    return campo, ojo


def _en_principal(funcion, *args):
    """Vuelve al hilo de la interfaz (la red y el navegador responden desde otros hilos)."""
    Clock.schedule_once(lambda dt: funcion(*args), 0)


def _con_etiqueta(texto, campo, ayuda=None):
    caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(7))
    caja.add_widget(_etiqueta(texto, ("Body", "medium"), TEXTO_ETIQUETA, negrita=True))
    caja.add_widget(campo)
    if ayuda is not None:
        caja.add_widget(ayuda)
    return caja


class LoginScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="login", md_bg_color=FONDO, **kwargs)
        self.modo_registro = False
        self.add_widget(FondoPuntos())

        # En un ScrollView: si no cabe (teléfono chico o teclado abierto) se desplaza
        self.scroll = MDScrollView(do_scroll_x=False)
        raiz = MDBoxLayout(orientation="vertical", padding=(dp(24), dp(24), dp(24), dp(20)),
                           spacing=dp(22), size_hint_y=None)
        self.raiz = raiz

        # Marca
        fila_marca = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        sello = MDBoxLayout(size_hint=(None, None), size=(dp(44), dp(44)), padding=dp(6),
                            md_bg_color=marca.AZUL_OSCURO, radius=[dp(12)])
        sello.add_widget(Image(source=marca.LOGO))
        fila_marca.add_widget(sello)
        textos_marca = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(1),
                                   pos_hint={"center_y": 0.5})
        textos_marca.add_widget(_etiqueta(marca.nombre_marca(), ("Title", "large"), negrita=True, markup=True))
        textos_marca.add_widget(_etiqueta("Costos y rentabilidad para tu negocio", ("Body", "small"), TEXTO_SUAVE))
        fila_marca.add_widget(textos_marca)
        raiz.add_widget(fila_marca)

        # Título
        bloque_titulo = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(8),
                                    padding=(0, dp(14), 0, 0))
        self.titulo = _etiqueta("", ("Headline", "small"), negrita=True)
        self.bajada = _etiqueta("", ("Body", "large"), TEXTO_SUAVE)
        bloque_titulo.add_widget(self.titulo)
        bloque_titulo.add_widget(self.bajada)
        raiz.add_widget(bloque_titulo)

        # Pestañas
        pestanas = MDBoxLayout(size_hint_y=None, height=dp(52), padding=dp(4), spacing=dp(4),
                               md_bg_color=FONDO_PESTANAS, radius=[dp(14)])
        self.pestana_entrar = self._pestana("Iniciar sesión", False)
        self.pestana_crear = self._pestana("Crear cuenta", True)
        pestanas.add_widget(self.pestana_entrar)
        pestanas.add_widget(self.pestana_crear)
        self.pestanas = pestanas
        raiz.add_widget(pestanas)

        # Formulario
        form = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16))
        self.usuario_field, _ = _campo("account-outline")
        self.ayuda_usuario = _etiqueta("3 a 20 caracteres: letras, números, punto o guion bajo.",
                                       ("Body", "small"), TEXTO_SUAVE)
        self.slot_ayuda_usuario = MDBoxLayout(orientation="vertical", adaptive_height=True)
        form.add_widget(_con_etiqueta("Usuario", self.usuario_field, self.slot_ayuda_usuario))

        self.password_field, self.ojo_password = _campo("lock-outline", password=True)
        form.add_widget(_con_etiqueta("Contraseña", self.password_field))

        # Solo al crear cuenta: requisitos y repetir contraseña
        self.slot_crear = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16))
        self.requisitos = MDGridLayout(cols=2, adaptive_height=True, spacing=(dp(10), dp(6)))
        self.confirmar_field, self.ojo_confirmar = _campo("lock-outline", password=True)
        self.ayuda_repetir = _etiqueta("", ("Body", "small"), TEXTO_SUAVE)
        self.bloque_crear = [self.requisitos, _con_etiqueta("Repetir contraseña", self.confirmar_field,
                                                            self.ayuda_repetir)]
        form.add_widget(self.slot_crear)

        # Mensaje de error o de éxito
        self.slot_mensaje = MDBoxLayout(orientation="vertical", adaptive_height=True)
        self.caja_mensaje = MDBoxLayout(adaptive_height=True, spacing=dp(8), padding=(dp(12), dp(10)),
                                        radius=[dp(10)])
        self.icono_mensaje = MDIcon(icon="alert-circle-outline", theme_text_color="Custom",
                                    size_hint_x=None, width=dp(22), pos_hint={"center_y": 0.5})
        self.mensaje = _etiqueta("", ("Body", "medium"))
        self.caja_mensaje.add_widget(self.icono_mensaje)
        self.caja_mensaje.add_widget(self.mensaje)
        form.add_widget(self.slot_mensaje)

        # Tarjeta tocable en vez de MDButton: así el texto va centrado con la flecha a la derecha
        # (MDButton de KivyMD 2.0 alinea su contenido a la izquierda)
        self.txt_accion = MDLabel(text="", adaptive_size=True, font_style="Title", role="medium", bold=True,
                                  theme_text_color="Custom", text_color=SOBRE_ACENTO, pos_hint={"center_y": 0.5})
        self.ico_accion = MDIcon(icon="arrow-right", theme_text_color="Custom", text_color=SOBRE_ACENTO,
                                 size_hint_x=None, width=dp(24), pos_hint={"center_y": 0.5})
        self.btn_accion = MDCard(style="filled", theme_bg_color="Custom", md_bg_color=ACENTO,
                                 size_hint_y=None, height=dp(54), radius=[dp(14)], padding=(dp(16), 0),
                                 spacing=dp(8))
        for w in (Widget(), self.txt_accion, self.ico_accion, Widget()):
            self.btn_accion.add_widget(w)
        self.btn_accion.bind(on_release=lambda *_: self._enviar())
        form.add_widget(self.btn_accion)

        # Continuar con Google (solo si esta instalación está conectada a la nube)
        self.slot_google = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16))
        separador = MDBoxLayout(size_hint_y=None, height=dp(20), spacing=dp(10))
        for w in (MDBoxLayout(size_hint_y=None, height=dp(1), md_bg_color=BORDE_CAMPO, pos_hint={"center_y": 0.5}),
                  MDLabel(text="o", adaptive_width=True, font_style="Body", role="medium", theme_text_color="Custom",
                          text_color=TEXTO_SUAVE, pos_hint={"center_y": 0.5}),
                  MDBoxLayout(size_hint_y=None, height=dp(1), md_bg_color=BORDE_CAMPO, pos_hint={"center_y": 0.5})):
            separador.add_widget(w)
        self.txt_google = MDLabel(text="Continuar con Google", adaptive_size=True, font_style="Title",
                                  role="medium", bold=True, theme_text_color="Custom", text_color=TEXTO,
                                  pos_hint={"center_y": 0.5})
        self.btn_google = MDCard(style="outlined", theme_bg_color="Custom", md_bg_color=BLANCO,
                                 theme_line_color="Custom", line_color=BORDE_CAMPO, size_hint_y=None, height=dp(54),
                                 radius=[dp(14)], padding=(dp(16), 0), spacing=dp(10))
        for w in (Widget(), MDIcon(icon="google", theme_text_color="Custom", text_color=TEXTO, size_hint_x=None,
                                   width=dp(24), pos_hint={"center_y": 0.5}), self.txt_google, Widget()):
            self.btn_google.add_widget(w)
        self.btn_google.bind(on_release=lambda *_: self.continuar_con_google())
        self.bloque_google = [separador, self.btn_google]
        form.add_widget(self.slot_google)
        raiz.add_widget(form)

        raiz.add_widget(Widget())  # empuja el pie hacia abajo cuando sobra espacio

        # Pie
        linea = MDBoxLayout(size_hint_y=None, height=dp(1), md_bg_color=FONDO_PESTANAS)
        raiz.add_widget(linea)
        pie = MDBoxLayout(size_hint_y=None, height=dp(24), spacing=dp(6))
        pie.add_widget(MDIcon(icon="shield-check-outline", theme_text_color="Custom", text_color=VERDE,
                              size_hint_x=None, width=dp(20), pos_hint={"center_y": 0.5}))
        pie.add_widget(MDLabel(text="Tus datos se guardan en este teléfono", font_style="Body", role="small",
                               theme_text_color="Custom", text_color=TEXTO_SUAVE, pos_hint={"center_y": 0.5}))
        pie.add_widget(Image(source=marca.BANDERA_CHILE, size_hint=(None, None), size=(dp(18), dp(12)),
                             pos_hint={"center_y": 0.5}))
        chile = MDLabel(text="Hecho en Chile", font_style="Body", role="small", adaptive_width=True,
                        theme_text_color="Custom", text_color=TEXTO_SUAVE, pos_hint={"center_y": 0.5})
        pie.add_widget(chile)
        raiz.add_widget(pie)

        self.scroll.add_widget(raiz)
        self.add_widget(self.scroll)
        # Ocupa al menos toda la pantalla (pie abajo) y crece si el contenido no cabe
        raiz.bind(minimum_height=self._ajustar_alto)
        self.scroll.bind(height=self._ajustar_alto)

        # Ojito: el MDTextField se queda con los toques y dibuja el ícono por su cuenta, así que
        # se escucha en el campo y se revisa si el toque cayó en la zona derecha
        self.password_field.bind(on_touch_down=self._tocar_campo)
        self.confirmar_field.bind(on_touch_down=self._tocar_campo)
        for campo in (self.usuario_field, self.password_field, self.confirmar_field):
            campo.bind(text=lambda *_: self._actualizar())
        # Enter en la contraseña también envía el formulario
        self.password_field.bind(on_text_validate=lambda *_: self._enviar())
        self.confirmar_field.bind(on_text_validate=lambda *_: self._enviar())

        self._aplicar_modo()

    # ---------- armado ----------

    def _pestana(self, texto, crear):
        txt = MDButtonText(text=texto, theme_text_color="Custom", bold=True,
                           pos_hint={"center_x": 0.5, "center_y": 0.5})
        b = MDButton(txt, style="filled", theme_bg_color="Custom", theme_width="Custom", theme_height="Custom",
                     size_hint=(1, None), height=dp(44), radius=[dp(10)])
        b._txt = txt
        b.bind(on_release=lambda *_: self._ir_a(crear))
        return b

    def _ajustar_alto(self, *args):
        self.raiz.height = max(self.scroll.height, self.raiz.minimum_height)

    # ---------- estado ----------

    def on_pre_enter(self, *args):
        self._limpiar()
        self._ocultar_passwords()
        self._mostrar_registro(auth.registro_abierto())
        self.slot_google.clear_widgets()
        if nube.configurada():
            for w in self.bloque_google:
                self.slot_google.add_widget(w)

    def _mostrar_registro(self, abierto):
        """Con cuentas creadas, «Crear cuenta» desaparece: las nuevas se crean en Usuarios."""
        if abierto and self.pestana_crear.parent is None:
            self.pestanas.add_widget(self.pestana_crear)
        elif not abierto and self.pestana_crear.parent is not None:
            self.pestanas.remove_widget(self.pestana_crear)
            if self.modo_registro:
                self._cambiar_modo()

    def _ir_a(self, crear):
        if crear != self.modo_registro:
            self._cambiar_modo()

    def _cambiar_modo(self):
        self.modo_registro = not self.modo_registro
        self.confirmar_field.text = ""
        self.password_field.text = ""
        self._ocultar_passwords()
        self._mensaje("", ROJO)
        self._aplicar_modo()

    def _aplicar_modo(self):
        crear = self.modo_registro
        self.titulo.text = "Crea tu cuenta" if crear else "Accede a tus costos"
        self.bajada.text = ("Empieza a calcular el costo real de lo que vendes." if crear
                            else "Calcula, organiza y haz crecer tu negocio.")
        self.txt_accion.text = "Crear cuenta" if crear else "Iniciar sesión"
        for pestana, activa in ((self.pestana_entrar, not crear), (self.pestana_crear, crear)):
            pestana.md_bg_color = BLANCO if activa else FONDO_PESTANAS
            pestana._txt.text_color = TEXTO if activa else TEXTO_SUAVE
        self.slot_ayuda_usuario.clear_widgets()
        self.slot_crear.clear_widgets()
        if crear:
            self.slot_ayuda_usuario.add_widget(self.ayuda_usuario)
            for w in self.bloque_crear:
                self.slot_crear.add_widget(w)
        self._actualizar()

    def _actualizar(self):
        """Requisitos de la contraseña, coincidencia y botón (solo cambia algo al crear cuenta)."""
        if not self.modo_registro:
            self._boton_habilitado(True)
            return
        usuario, clave, repetir = self.usuario_field.text, self.password_field.text, self.confirmar_field.text
        self.requisitos.clear_widgets()
        todos = True
        for texto, cumple in auth.requisitos_password(clave, usuario):
            ok = bool(clave) and cumple
            todos = todos and ok
            fila = MDBoxLayout(adaptive_height=True, spacing=dp(6))
            fila.add_widget(MDIcon(icon="check-circle-outline" if ok else "circle-outline",
                                   theme_text_color="Custom", text_color=VERDE if ok else TEXTO_SUAVE,
                                   font_size="16sp", size_hint=(None, None), size=(dp(18), dp(18)),
                                   pos_hint={"center_y": 0.5}))
            fila.add_widget(_etiqueta(texto, ("Body", "small"), VERDE if ok else TEXTO_SUAVE))
            self.requisitos.add_widget(fila)
        usuario_ok = auth.validar_usuario(usuario.strip())[0]
        self.ayuda_usuario.text_color = ROJO if usuario and not usuario_ok else TEXTO_SUAVE
        coincide = bool(repetir) and repetir == clave
        self.ayuda_repetir.text = ("" if not repetir else
                                   "Las contraseñas coinciden." if coincide else "Las contraseñas no coinciden.")
        self.ayuda_repetir.text_color = VERDE if coincide else ROJO
        self._boton_habilitado(usuario_ok and todos and coincide)

    def _boton_habilitado(self, habilitado):
        self.btn_accion.disabled = not habilitado
        self.btn_accion.md_bg_color = ACENTO if habilitado else DESHABILITADO
        color = SOBRE_ACENTO if habilitado else TEXTO_SUAVE
        self.txt_accion.text_color = color
        self.ico_accion.text_color = color

    def _ocultar_passwords(self):
        for campo, ojo in ((self.password_field, self.ojo_password), (self.confirmar_field, self.ojo_confirmar)):
            campo.password = True
            ojo.icon = "eye-off"

    def _tocar_campo(self, campo, touch):
        """Si el toque cae sobre el ojito (extremo derecho del campo), muestra/oculta las contraseñas."""
        if not campo.get_root_window() or not campo.collide_point(*touch.pos):
            return False
        if touch.x < campo.right - dp(56):
            return False  # toque normal en el campo: se deja escribir
        mostrar = self.password_field.password  # si estaba oculta, ahora se muestra
        for c, ojo in ((self.password_field, self.ojo_password), (self.confirmar_field, self.ojo_confirmar)):
            c.password = not mostrar
            ojo.icon = "eye-off" if not mostrar else "eye"
        return True

    def _limpiar(self):
        for f in (self.usuario_field, self.password_field, self.confirmar_field):
            f.text = ""
        self._mensaje("", ROJO)

    def _mensaje(self, texto, color):
        self.slot_mensaje.clear_widgets()
        if not texto:
            return
        exito = color == VERDE
        self.caja_mensaje.md_bg_color = FONDO_EXITO if exito else FONDO_ERROR
        self.icono_mensaje.icon = "check-circle-outline" if exito else "alert-circle-outline"
        self.icono_mensaje.text_color = color
        self.mensaje.text = texto
        self.mensaje.text_color = color
        self.slot_mensaje.add_widget(self.caja_mensaje)

    # ---------- acciones ----------

    def _enviar(self):
        if self.btn_accion.disabled:
            return  # crear cuenta con datos incompletos (también al pulsar Enter)
        usuario, clave = self.usuario_field.text, self.password_field.text
        if self.modo_registro:
            ok, msg = auth.registrar(usuario, clave, self.confirmar_field.text)
            if ok:
                self._cambiar_modo()          # vuelve al login con el mensaje de éxito
                self.usuario_field.text = usuario.strip()
                self._mensaje(msg, VERDE)
            else:
                self._mensaje(msg, ROJO)
        else:
            ok, msg = auth.iniciar_sesion(usuario, clave)
            if ok:
                registrar_evento("login_exitoso")  # sin nombre de usuario: dato personal
                if auth.debe_cambiar_clave:
                    self.password_field.text = ""
                    self._pedir_clave_nueva(clave)
                else:
                    self.manager.current = "inicio"
            else:
                registrar_evento("login_fallido", {"motivo": msg})
                self.password_field.text = ""   # nunca se deja la clave fallida en pantalla
                self._mensaje(msg, ROJO)

    # ---------- contraseña temporal ----------

    def _pedir_clave_nueva(self, temporal):
        """Diálogo obligatorio: sin cambiar la contraseña temporal no se entra (Salir cierra la sesión)."""
        self._temporal = temporal
        self.campo_nueva = MDTextField(MDTextFieldHintText(text="Contraseña nueva"), password=True)
        self.campo_repetir = MDTextField(MDTextFieldHintText(text="Repetir contraseña nueva"), password=True)
        self.lbl_clave = _etiqueta("8 a 64 caracteres, con mayúscula, minúscula, número y símbolo.",
                                   ("Body", "small"), TEXTO_SUAVE)
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12))
        for w in (_etiqueta("Tu cuenta tiene una contraseña temporal. Elige una nueva para continuar.",
                            ("Body", "medium")), self.campo_nueva, self.campo_repetir, self.lbl_clave):
            caja.add_widget(w)
        self.dialogo_clave = MDDialog(
            MDDialogHeadlineText(text="Cambia tu contraseña"),
            MDDialogContentContainer(caja),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="SALIR"), style="text", on_release=lambda *_: self._salir_sin_cambiar()),
                MDButton(MDButtonText(text="GUARDAR"), style="text", on_release=lambda *_: self._guardar_clave_nueva()),
            ),
            auto_dismiss=False,
        )
        self.dialogo_clave.open()

    def _guardar_clave_nueva(self):
        ok, msg = auth.cambiar_clave(self._temporal, self.campo_nueva.text, self.campo_repetir.text)
        if not ok:
            self.lbl_clave.text, self.lbl_clave.text_color = msg, ROJO
            return
        self._temporal = None
        self.dialogo_clave.dismiss()
        self.manager.current = "inicio"

    def _salir_sin_cambiar(self):
        self._temporal = None
        auth.cerrar_sesion()
        self.dialogo_clave.dismiss()
        self._mensaje("Debes cambiar la contraseña temporal para entrar.", ROJO)


    # ---------- Google (etapa 1 de la nube) ----------

    def continuar_con_google(self):
        if google_login.esperando():
            return
        self._mensaje("Se abrió el navegador: entra con tu cuenta de Google y vuelve a SmartCost.", VERDE)
        google_login.iniciar(self._google_listo, self._google_error, _en_principal)

    def _google_listo(self, sesion):
        self._mensaje("Revisando tu cuenta…", VERDE)
        google_login.en_hilo(lambda: G.despues_de_google(sesion), self._resultado_google, self._google_error,
                             _en_principal)

    def _google_error(self, mensaje):
        self._mensaje(mensaje, ROJO)

    def _resultado_google(self, r):
        if r.accion == G.ENTRAR:
            registrar_evento("login_google")  # sin correo: dato personal
            self._mensaje("", ROJO)
            self.manager.current = "inicio"
        elif r.accion == G.ELEGIR:
            self._mensaje("", ROJO)
            self._dialogo_nuevo(r.negocios)
        elif r.accion == G.SIN_ACCESO:
            self._mensaje("", ROJO)
            self._dialogo_codigo(r.mensaje)
        else:  # PROTEGIDO
            G.cerrar_sesion_google()
            self._mensaje(r.mensaje, ROJO)

    def _dialogo_google(self, titulo, cuerpo, botones):
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12), padding=(0, dp(4)))
        self.lbl_error_google = e.etiqueta("", "pequeno", e.ROJO)
        for w in [*cuerpo, self.lbl_error_google]:
            caja.add_widget(w)
        maximo = min(dp(440), max(dp(240), Window.height * 0.6))
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None, height=maximo)
        desplazable.add_widget(caja)
        caja.bind(height=lambda *_: setattr(desplazable, "height", min(caja.height, maximo)))
        self.dialogo_google = MDDialog(
            MDDialogHeadlineText(text=titulo),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(*[MDButton(MDButtonText(text=t), style="text", on_release=lambda *_, f=f: f())
                                      for t, f in botones]),
            auto_dismiss=False,
        )
        self.dialogo_google.open()

    def _cancelar_google(self):
        G.cerrar_sesion_google()
        self.dialogo_google.dismiss()

    def _accion_google(self, funcion):
        """Corre una acción de la nube desde un diálogo; al terminar, sigue como tras entrar."""
        if getattr(self, "_ocupado_google", False):
            return
        self._ocupado_google = True
        self.lbl_error_google.text = "Un momento…"

        def listo(r):
            self._ocupado_google = False
            self.dialogo_google.dismiss()
            self._resultado_google(r)

        def fallo(mensaje):
            self._ocupado_google = False
            self.lbl_error_google.text = mensaje

        google_login.en_hilo(funcion, listo, fallo, _en_principal)

    def _campo_codigo(self):
        self.campo_codigo = MDTextField(MDTextFieldHintText(text="Código de invitación (XXXX-XXXX-XXXX)"))
        self.campo_codigo.bind(on_text_validate=lambda *_: self._usar_codigo())
        return self.campo_codigo

    def _usar_codigo(self):
        codigo = self.campo_codigo.text
        self._accion_google(lambda: G.aceptar(codigo))

    def _dialogo_nuevo(self, negocios):
        """Dispositivo recién instalado: entrar a un negocio propio, crear uno o usar un código."""
        cuerpo = [e.etiqueta(f"Entraste como [b]{G.sesion.correo}[/b]. Este dispositivo todavía no es de ningún "
                             "negocio.", "cuerpo", e.TEXTO, markup=True)]
        if negocios:
            cuerpo.append(e.etiqueta("ENTRAR A UN NEGOCIO DEL QUE ERES PARTE", "etiqueta", e.TEXTO_TENUE, negrita=True))
            self.botones_negocio = []
            for n in negocios:
                b = e.boton(f"{n['nombre']} · {P_NOMBRES.get(n['rol'], n['rol'])}",
                            lambda n=n: self._accion_google(lambda: G.elegir(n)), tipo="borde", alto=dp(38))
                self.botones_negocio.append(b)
                cuerpo.append(b)
        self.campo_negocio = MDTextField(MDTextFieldHintText(text="Nombre de tu negocio"))
        cuerpo += [e.etiqueta("CREAR MI NEGOCIO (QUEDAS COMO PROPIETARIO)", "etiqueta", e.TEXTO_TENUE, negrita=True),
                   self.campo_negocio,
                   e.boton("Crear negocio", self._crear_negocio, tipo="primario", alto=dp(38)),
                   e.etiqueta("¿TE INVITARON? ESCRIBE EL CÓDIGO DEL CORREO", "etiqueta", e.TEXTO_TENUE, negrita=True),
                   self._campo_codigo(),
                   e.boton("Usar código", self._usar_codigo, tipo="borde", alto=dp(38))]
        self._dialogo_google("Bienvenido a SmartCost", cuerpo, [("CANCELAR", self._cancelar_google)])

    def _crear_negocio(self):
        nombre = self.campo_negocio.text
        self._accion_google(lambda: G.crear_negocio(nombre))

    def _dialogo_codigo(self, mensaje):
        self._dialogo_google("Código de invitación", [e.etiqueta(mensaje, "cuerpo", e.TEXTO), self._campo_codigo()],
                             [("CANCELAR", self._cancelar_google), ("USAR CÓDIGO", self._usar_codigo)])
