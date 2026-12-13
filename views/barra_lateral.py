"""Navegación principal: barra lateral fija en pantallas anchas y panel deslizable en el teléfono."""
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import ScreenManager
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDIconButton
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.scrollview import MDScrollView

from models import confirmaciones, storage
from services import auth, permisos
from views import estilo as e
from views import marca

ANCHO_BARRA = dp(240)
ANCHO_ESCRITORIO = dp(900)
SIN_NAVEGACION = ("login",)

PROXIMAMENTE = "proximamente"  # módulo futuro: se muestra atenuado y no navega
GRUPOS = [
    (None, [("inicio", "Inicio", "view-grid-outline")]),
    ("CATÁLOGO", [
        ("productos", "Productos", "package-variant-closed"),
        ("mis_recetas", "Recetas y preparados", "book-open-variant"),
        ("menu_visual", "Vitrina", "storefront-outline"),
    ]),
    ("ANÁLISIS", [
        ("calcular_costos", "Calcular costos", "calculator-variant-outline"),
        ("ingenieria_de_menu", "Rentabilidad", "chart-bar"),
    ]),
    ("OPERACIÓN", [
        ("ventas", "Ventas", "cash-register"),
        ("inventario", "Inventario", "warehouse"),
        ("compras", "Compras", "cart-outline"),
        ("mermas", "Mermas y pérdidas", "delete-outline"),
    ]),
    ("HERRAMIENTAS", [
        ("confirmar_unidades", "Unidades", "scale-balance"),
        ("mis_plantillas", "Plantillas", "file-document-outline"),
        ("usuarios", "Usuarios", "account-group-outline"),
        ("ajustes", "Ajustes del local", "cog-outline"),
        ("acerca_de", "Acerca de", "information-outline"),
    ]),
]
SECCION_DE = {"confirmar_insumo": "confirmar_unidades", "configuracion": "inicio"}


class ItemNavegacion(MDCard):
    """Entrada de la barra. Las de módulos futuros se ven atenuadas con «Pronto» y no navegan."""

    def __init__(self, pantalla, texto, icono, al_tocar, proximamente=False, **kw):
        super().__init__(style="filled", theme_bg_color="Custom", md_bg_color=e.BLANCO, radius=[dp(8)],
                         orientation="horizontal", size_hint_y=None, height=dp(40), padding=(dp(10), 0),
                         spacing=dp(10), **kw)
        self.pantalla = pantalla
        self.icono = MDIcon(icon=icono, theme_text_color="Custom", size_hint_x=None, width=dp(20),
                            pos_hint={"center_y": 0.5}, theme_font_size="Custom", font_size="18sp")
        self.texto = MDLabel(text=texto, font_style="Body", role="medium", theme_text_color="Custom",
                             pos_hint={"center_y": 0.5})
        self.insignia = e.pildora("", "ambar")
        self.insignia.pos_hint = {"center_y": 0.5}
        self.add_widget(self.icono)
        self.add_widget(self.texto)
        self.proximamente = proximamente
        if proximamente:
            self.ripple_behavior = False
            self.disabled = True
            pronto = e.pildora("Pronto", "gris")
            pronto.pos_hint = {"center_y": 0.5}
            self.add_widget(pronto)
        else:
            self.bind(on_release=lambda *_: al_tocar(pantalla))
        self.marcar(False)

    def marcar(self, activo):
        if self.proximamente:
            self.md_bg_color = e.BLANCO
            self.icono.text_color = self.texto.text_color = e.GRIS
            return
        self.md_bg_color = e.ACENTO_FONDO if activo else e.BLANCO
        color = e.ACENTO if activo else e.TEXTO_BOTON
        self.icono.text_color = color
        self.texto.text_color = color
        self.texto.bold = activo

    def poner_insignia(self, n):
        if self.insignia.parent:
            self.remove_widget(self.insignia)
        if n:
            e.cambiar_pildora(self.insignia, str(n), "ambar")
            self.add_widget(self.insignia)


class BarraLateral(MDBoxLayout):
    def __init__(self, al_navegar, **kw):
        super().__init__(orientation="vertical", size_hint_x=None, width=ANCHO_BARRA,
                         padding=(dp(12), dp(18)), spacing=dp(4), md_bg_color=e.BLANCO, **kw)
        self._al_navegar = al_navegar
        with self.canvas.after:
            Color(*e.BORDE)
            self._borde = Rectangle()
        self.bind(pos=self._dibujar_borde, size=self._dibujar_borde)

        marca_fila = MDBoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10), padding=(dp(6), 0, 0, dp(14)))
        sello = MDBoxLayout(size_hint=(None, None), size=(dp(32), dp(32)), padding=dp(4),
                            md_bg_color=marca.AZUL_OSCURO, radius=[dp(9)], pos_hint={"center_y": 0.5})
        sello.add_widget(Image(source=marca.LOGO))
        marca_fila.add_widget(sello)
        textos = MDBoxLayout(orientation="vertical", pos_hint={"center_y": 0.5}, adaptive_height=True)
        textos.add_widget(e.etiqueta(marca.nombre_marca(), "subtitulo", negrita=True, markup=True))
        textos.add_widget(e.etiqueta("Costos y rentabilidad", "pequeno", e.TEXTO_TENUE))
        marca_fila.add_widget(textos)
        self.add_widget(marca_fila)

        # quién entró y con qué rol
        self.lbl_cuenta = e.etiqueta("", "pequeno", e.TEXTO_TENUE, markup=True)
        self.lbl_cuenta.padding = (dp(6), 0, 0, dp(6))
        self.add_widget(self.lbl_cuenta)

        self.items = {}
        self._grupos = []  # (título, [ítems]) para ocultar los grupos que quedan vacíos según el rol
        desplazable = MDScrollView(do_scroll_x=False, bar_width=dp(2))
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        self.lista = lista
        for titulo, grupo in GRUPOS:
            etiqueta = None
            if titulo:
                etiqueta = MDLabel(text=titulo, font_style="Label", role="medium", bold=True,
                                   theme_text_color="Custom", text_color=e.GRIS, size_hint_y=None,
                                   height=dp(30), padding=(dp(10), dp(6), 0, 0))
                lista.add_widget(etiqueta)
            items = []
            for pantalla, texto, icono, *extra in grupo:
                item = ItemNavegacion(pantalla, texto, icono, self._al_navegar, proximamente=bool(extra))
                self.items[pantalla] = item
                items.append(item)
                lista.add_widget(item)
            self._grupos.append((etiqueta, items))
        self._rol_mostrado = object()
        desplazable.add_widget(lista)
        self.add_widget(desplazable)

        self.aviso = e.tarjeta(padding=dp(12), spacing=dp(6))
        self.aviso.md_bg_color = e.FONDO
        fila = MDBoxLayout(adaptive_height=True)
        fila.add_widget(e.etiqueta("Unidades", "pequeno", negrita=True))
        self.pildora_pendientes = e.pildora("", "ambar")
        fila.add_widget(self.pildora_pendientes)
        self.aviso.add_widget(fila)
        self.aviso.add_widget(e.etiqueta("Confírmalas para corregir los costos de los ingredientes comprados por paquete.",
                                         "pequeno", e.TEXTO))
        self.aviso.add_widget(e.boton("Confirmar unidades", lambda: self._al_navegar("confirmar_unidades"),
                                      tipo="borde", alto=dp(32)))
        self.add_widget(self.aviso)

        # Apariencia (2026-12-12): automático (como el teléfono), claro u oscuro; vale para todos los roles
        from views import tema
        apariencia = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4), padding=(0, dp(8), 0, 0))
        apariencia.add_widget(e.etiqueta("APARIENCIA", "pequeno", e.GRIS, negrita=True))
        self.seg_tema = e.Segmentado(None, list(tema.MODOS.items()), self._elegir_tema, activo=tema.preferencia())
        for b in self.seg_tema.botones.values():
            b._txt.font_style, b._txt.role = "Label", "medium"
            b.width = (ANCHO_BARRA - dp(30)) / 3
        apariencia.add_widget(self.seg_tema)
        self.add_widget(apariencia)

    def _elegir_tema(self, modo):
        from kivymd.app import MDApp
        app = MDApp.get_running_app()
        if hasattr(app, "elegir_tema"):
            app.elegir_tema(modo)

    def _dibujar_borde(self, *args):
        self._borde.pos = (self.right - dp(1), self.y)
        self._borde.size = (dp(1), self.height)

    def _aplicar_rol(self):
        """Muestra solo lo que el rol puede abrir (los módulos «Pronto» se ven igual)."""
        rol = auth.rol_actual
        if rol == self._rol_mostrado:
            return
        self._rol_mostrado = rol
        nombre = auth.usuario_actual or ""
        self.lbl_cuenta.text = f"{nombre} · [b]{permisos.NOMBRES.get(rol, '')}[/b]" if rol else ""
        self.lista.clear_widgets()
        for etiqueta, items in self._grupos:
            visibles = [i for i in items if i.proximamente and rol != permisos.LECTOR
                        or not i.proximamente and permisos.puede_ver(i.pantalla, rol)]
            if visibles and etiqueta is not None:
                self.lista.add_widget(etiqueta)
            for i in visibles:
                self.lista.add_widget(i)

    def actualizar(self, pantalla):
        self._aplicar_rol()
        seccion = SECCION_DE.get(pantalla, pantalla)
        for clave, item in self.items.items():
            item.marcar(clave == seccion)
        try:
            r = confirmaciones.resumen(storage.get_insumos())
            pendientes = r[confirmaciones.PENDIENTE] + r[confirmaciones.REVISAR]
        except Exception:
            pendientes = 0
        self.items["confirmar_unidades"].poner_insignia(pendientes)
        mostrar = bool(pendientes) and permisos.puede_ver("confirmar_unidades", auth.rol_actual)
        self.aviso.opacity = 1 if mostrar else 0
        self.aviso.disabled = not mostrar
        e.cambiar_pildora(self.pildora_pendientes, f"{pendientes} pendientes", "ambar")


class GestorPantallas(ScreenManager):
    """ScreenManager con guardia de permisos: revisa el rol ANTES de la transición, así una
    pantalla no permitida nunca llega a dibujarse (se llegue por la barra, un acceso rápido,
    una alerta o el botón Atrás). Corregir después del cambio dejaba la pantalla prohibida
    visible a mitad de la animación."""

    def on_current(self, instance, valor):
        rol = auth.rol_actual
        if not permisos.puede_ver(valor, rol):
            destino = "inicio" if rol else "login"
            if valor != destino:
                self.current = destino  # vuelve a llamar a on_current con el destino permitido
                return
        super().on_current(instance, valor)


class Contenedor(FloatLayout):
    """Raíz de la app: barra lateral + gestor de pantallas. Se comporta como el ScreenManager."""

    def __init__(self, sm, **kw):
        super().__init__(**kw)
        self.sm = sm
        self.fila = MDBoxLayout(md_bg_color=e.FONDO)
        self.fila.add_widget(sm)
        self.add_widget(self.fila)
        self.barra = BarraLateral(self.ir_a)
        self.panel = ModalView(size_hint=(None, 1), width=ANCHO_BARRA, pos_hint={"x": 0, "y": 0},
                               background_color=(0, 0, 0, 0), overlay_color=(0, 0, 0, 0.35))
        self.btn_menu = MDIconButton(icon="menu", style="filled", theme_bg_color="Custom", md_bg_color=e.TITULO,
                                     theme_icon_color="Custom", icon_color=e.BLANCO,
                                     pos_hint={"x": 0.03, "y": 0.02})
        self.btn_menu.bind(on_release=lambda *_: self.abrir_panel())
        sm.bind(current=self._actualizar)
        self.bind(width=self._actualizar)

    @property
    def current(self):
        return self.sm.current

    @current.setter
    def current(self, valor):
        self.sm.current = valor

    def get_screen(self, nombre):
        return self.sm.get_screen(nombre)

    def ir_a(self, pantalla):
        self.panel.dismiss()
        if self.sm.has_screen(pantalla):
            self.sm.current = pantalla

    def abrir_panel(self):
        if self.barra.parent:
            self.barra.parent.remove_widget(self.barra)
        self.panel.add_widget(self.barra)
        self.barra.actualizar(self.sm.current)
        self.panel.open()

    def _actualizar(self, *args):
        visible = self.sm.current not in SIN_NAVEGACION
        escritorio = self.width >= ANCHO_ESCRITORIO
        if visible and escritorio:
            if self.barra.parent is not self.fila:
                if self.barra.parent:
                    self.barra.parent.remove_widget(self.barra)
                self.fila.add_widget(self.barra, index=len(self.fila.children))
        elif self.barra.parent is self.fila:
            self.fila.remove_widget(self.barra)
        quiere_boton = visible and not escritorio
        if quiere_boton and self.btn_menu.parent is None:
            self.add_widget(self.btn_menu)
        elif not quiere_boton and self.btn_menu.parent is not None:
            self.remove_widget(self.btn_menu)
        if visible:
            self.barra.actualizar(self.sm.current)
