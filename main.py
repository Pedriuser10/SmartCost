from kivymd.app import MDApp
from kivy.uix.screenmanager import SlideTransition
from views.login_screen import LoginScreen
from views.home_screen import HomeScreen 
from views.module_screen import ModuleScreen
from views.cost_calculator_screen import CostCalculatorScreen
from views.recetas_screen import RecetasScreen
from views.productos_screen import ProductosScreen
from views.mermas_screen import MermasScreen
from views.usuarios_screen import UsuariosScreen
from views.compras_screen import ComprasScreen
from views.inventario_screen import InventarioScreen
from views.ventas_screen import VentasScreen
from views.ajustes_screen import AjustesScreen
from views.ingenieria_menu_screen import IngenieriaMenuScreen
from views.menu_visual_screen import MenuVisualScreen
from views.plantillas_screen import PlantillasScreen
from views.unidades_screen import ConfirmarInsumoScreen, UnidadesScreen
from views.barra_lateral import Contenedor, GestorPantallas
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.modalview import ModalView
from kivymd.uix.dialog import MDDialog
from kivymd.uix.filemanager import MDFileManager
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.screen import MDScreen
from kivymd.uix.label import MDLabel
from kivy.clock import Clock
from kivy.utils import platform
from models import rutas
from services.analytics_service import registrar_evento
from views import estilo as e, tema

TECLA_ATRAS = 27  # botón Atrás de Android (Escape en el PC)
PANTALLAS_RAIZ = ("login", "inicio")  # desde aquí, Atrás deja que Android salga de la app


def cerrar_ventana_superior():
    """Cierra el diálogo, menú o selector de archivos abierto encima de la app. True si había uno."""
    for widget in Window.children:  # el primero es el que está más arriba
        # Mientras dura la animación de cierre siguen en la ventana: se saltan para que un
        # segundo Atrás rápido navegue en vez de "cerrar" otra vez lo que ya se está cerrando
        if getattr(widget, "_is_open", True) is False or getattr(widget, "_cerrando_por_atras", False):
            continue
        if isinstance(widget, (MDDialog, MDDropdownMenu)):
            _marcar_cerrando(widget)
            widget.dismiss()
            return True
        if isinstance(widget, ModalView):
            # ModalView sigue «abierto» hasta que termina su animación de cierre: sin esta marca, el
            # bucle de redibujar() lo cerraba sin fin y la app quedaba pegada (panel lateral del teléfono)
            _marcar_cerrando(widget)
            selector = next((w for w in widget.walk(restrict=True) if isinstance(w, MDFileManager)), None)
            if selector is not None:
                selector.close()  # para subir de carpeta está la flecha de su propia barra
            else:
                widget.dismiss()
            return True
    return False


def _marcar_cerrando(widget):
    """Marca la ventana como «cerrándose» mientras dura la animación. Se limpia después porque
    algunas se vuelven a abrir (el panel lateral es siempre el mismo)."""
    widget._cerrando_por_atras = True
    Clock.schedule_once(lambda dt: setattr(widget, "_cerrando_por_atras", False), 1.0)


def pantalla_error_datos(mensaje):
    """Se muestra en lugar de la app si no se pudieron preparar los datos: así no se
    lee ni se escribe nada hasta resolverlo (no se crea una base de usuarios vacía)."""
    screen = MDScreen(md_bg_color=e.FONDO)
    screen.add_widget(MDLabel(
        text=f"SmartCost no pudo abrir sus datos y se detuvo para no perder información.\n\n{mensaje}",
        halign="center", padding=(dp(24), dp(24)),
        theme_text_color="Custom", text_color=e.ROJO,
    ))
    return screen


class SmartCostApp(MDApp):
    def build(self):
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "Teal"  # turquesa de la marca (views/marca.py)

        # Los datos (cuentas, recetas, fotos) viven en user_data_dir para sobrevivir a las actualizaciones
        try:
            rutas.configurar(self.user_data_dir)  # Kivy crea la carpeta si no existe
        except OSError as e:
            return pantalla_error_datos(f"No se pudo crear la carpeta de datos: {e}")
        if not rutas.migrar():
            return pantalla_error_datos(rutas.error)

        # El teclado del teléfono desplaza la pantalla para no tapar el campo que se está escribiendo
        Window.softinput_mode = "below_target"
        Window.bind(on_keyboard=self._tecla)

        # Modo claro u oscuro (views/tema.py): antes de dibujar, porque cada pantalla lee los colores al crearse
        self._preferencia_sesion = tema.preferencia()
        self.oscuro = tema.aplicar(tema.quiere_oscuro(self._preferencia_sesion), self)
        if platform == "android":  # el teléfono puede cambiar de modo con la app abierta
            Clock.schedule_interval(lambda dt: self.revisar_tema(), 2)

        registrar_evento("app_abierta", {"pantalla_inicial": "login"})
        return self._construir()

    def _construir(self):
        """Crea todas las pantallas con la paleta vigente."""
        sm = GestorPantallas(transition=SlideTransition(duration=0.18))  # por defecto 0.4 s
        pantallas = [LoginScreen, HomeScreen, CostCalculatorScreen, RecetasScreen, IngenieriaMenuScreen, MenuVisualScreen, PlantillasScreen,
                     UnidadesScreen, ConfirmarInsumoScreen, ProductosScreen, MermasScreen, UsuariosScreen, ComprasScreen, InventarioScreen, VentasScreen,
                     AjustesScreen]

   
        for pantalla in pantallas:
            sm.add_widget(pantalla())
            
       
        sm.add_widget(ModuleScreen(
            name="configuracion", 
            title="Configuración", 
            description="Ajusta parámetros, unidades y moneda"
        ))
        
        sm.add_widget(ModuleScreen(
            name="acerca_de", 
            title="Acerca de", 
            description="Gestión de costos y rentabilidad para pequeños negocios: cafeterías, minimarkets, almacenes y locales de comida. Python + Kivy/KivyMD + JSON."
        ))
        
        self.sm = sm
        return Contenedor(sm)

    # ---------- modo claro u oscuro ----------

    def elegir_tema(self, modo):
        """Desde la barra lateral: guarda la elección de este dispositivo y redibuja si cambia el modo."""
        try:
            tema.guardar_preferencia(modo)
        except OSError:
            pass  # sin poder guardar, igual se aplica mientras la app siga abierta
        self._preferencia_sesion = modo
        Clock.schedule_once(lambda dt: self.revisar_tema(modo), 0.05)  # deja terminar el toque

    def revisar_tema(self, modo=None):
        """Si el modo que corresponde no es el que se ve, redibuja la app. True si redibujó."""
        oscuro = tema.quiere_oscuro(modo if modo is not None else self._preferencia_sesion)
        if oscuro == self.oscuro or not hasattr(self, "sm"):
            return False
        self.redibujar(oscuro)
        return True

    def on_resume(self):
        self.revisar_tema()  # al volver de Ajustes del teléfono

    def redibujar(self, oscuro):
        """Vuelve a crear las pantallas con la otra paleta, en la misma pantalla y con la misma sesión."""
        for w in list(Window.children):  # panel lateral y otros ModalView: se van ya, sin animación
            if isinstance(w, ModalView) and w._is_open:
                w.dismiss(animation=False, force=True)
        for _ in range(20):  # diálogos y menús abiertos encima (con tope: nunca sin fin)
            if not cerrar_ventana_superior():
                break
        actual = self.sm.current
        self.oscuro = tema.aplicar(oscuro, self)
        viejo = self.root
        nuevo = self._construir()
        Window.remove_widget(viejo)
        self.root = nuevo
        Window.add_widget(nuevo)
        if actual != "login" and self.sm.has_screen(actual):
            self.sm.transition.duration, duracion = 0, self.sm.transition.duration
            self.sm.current = actual
            self.sm.transition.duration = duracion

    def _tecla(self, window, tecla, *args):
        """Atrás cierra lo que esté abierto o vuelve al inicio, en vez de cerrar la app."""
        sm = getattr(self, "sm", None)
        if tecla != TECLA_ATRAS or sm is None:
            return False
        if cerrar_ventana_superior():
            return True
        if sm.current in PANTALLAS_RAIZ:
            return False  # Android sale de la app como siempre
        sm.current = "inicio"
        return True

if __name__ == "__main__":
    SmartCostApp().run()