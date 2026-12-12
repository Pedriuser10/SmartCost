"""Recuadro para elegir la foto de un producto (etapa 9, 2026-12-12).

Mismo funcionamiento que la foto de los preparados en Recetas y preparados (que no se tocó):
- en Android abre la galería del sistema (views/selector_fotos_android.py, sin permisos);
- en el escritorio, el selector de archivos de KivyMD;
- la foto se endereza, se reduce y se guarda sin pisar otra (models/fotos.py), en la misma
  carpeta de fotos de la app. En los datos se guarda solo el nombre del archivo.

Quitar la foto solo la desvincula del producto: el archivo no se borra.
"""
import os

from kivy.metrics import dp
from kivy.utils import platform
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.card import MDCard
from kivymd.uix.fitimage import FitImage
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.relativelayout import MDRelativeLayout

from models import fotos, miniaturas, storage
from views import estilo as e
from views.utils import set_texto_boton

EXTENSIONES_FOTO = (".png", ".jpg", ".jpeg", ".webp")
LADO_VISTA = 720  # px: nítida en el diálogo sin decodificar la foto completa
GRIS = (0.4, 0.45, 0.55, 1)


class CampoFoto(MDBoxLayout):
    """Vista previa tocable + «Cambiar foto» / «Quitar foto». `imagen` es el nombre guardado o None.
    `avisar(texto)` muestra los errores (texto vacío para limpiar)."""

    def __init__(self, imagen=None, avisar=lambda _t: None, **kwargs):
        super().__init__(orientation="vertical", adaptive_height=True, spacing=dp(6), **kwargs)
        self.imagen = imagen
        self.avisar = avisar
        self.file_manager = None

        self.tarjeta = MDCard(size_hint_y=None, height=dp(150), radius=[dp(8)], theme_bg_color="Custom",
                              md_bg_color=e.BORDE_SUAVE, on_release=lambda *_: self.abrir_selector())
        capa = MDRelativeLayout()
        self.vista = FitImage(source="", radius=[dp(8)], opacity=0)
        self.vacio = MDRelativeLayout()
        self.vacio.add_widget(MDIcon(icon="image-plus", theme_font_size="Custom", font_size="40sp",
                                     pos_hint={"center_x": 0.5, "center_y": 0.62},
                                     theme_text_color="Custom", text_color=GRIS))
        self.vacio.add_widget(MDLabel(text="Toca para elegir una foto (opcional)", halign="center",
                                      size_hint_y=None, height=dp(24), pos_hint={"center_y": 0.3},
                                      theme_text_color="Custom", text_color=GRIS))
        capa.add_widget(self.vista)
        capa.add_widget(self.vacio)
        self.tarjeta.add_widget(capa)
        self.add_widget(self.tarjeta)

        self.acciones = MDBoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        self.btn_elegir = e.boton("Elegir foto", self.abrir_selector, tipo="borde", alto=dp(36))
        self.btn_quitar = e.boton("Quitar foto", self.quitar, tipo="borde", alto=dp(36))
        self.acciones.add_widget(self.btn_elegir)
        self.add_widget(self.acciones)
        self._mostrar(storage.ruta_imagen(imagen))

    # ---------- vista ----------

    def _mostrar(self, ruta):
        hay = bool(ruta)
        if hay:
            miniaturas.pedir(ruta, LADO_VISTA, lambda r: setattr(self.vista, "source", r))
        else:
            self.vista.source = ""
        self.vista.opacity = 1 if hay else 0
        self.vacio.opacity = 0 if hay else 1
        set_texto_boton(self.btn_elegir, "Cambiar foto" if hay else "Elegir foto")
        if hay and self.btn_quitar.parent is None:
            self.acciones.add_widget(self.btn_quitar)
        elif not hay and self.btn_quitar.parent is not None:
            self.acciones.remove_widget(self.btn_quitar)

    def quitar(self):
        self.imagen = None
        self._mostrar(None)

    # ---------- elegir ----------

    def abrir_selector(self):
        os.makedirs(storage.imagenes_dir(), exist_ok=True)
        self.avisar("")
        if platform == "android":
            from views.selector_fotos_android import elegir_foto
            elegir_foto(self._foto_de_galeria)
            return
        if not self.file_manager:
            from kivymd.uix.filemanager import MDFileManager
            self.file_manager = MDFileManager(exit_manager=lambda *_: self.file_manager.close(),
                                              select_path=self._archivo_elegido, preview=True,
                                              ext=list(EXTENSIONES_FOTO))
        self.file_manager.show(storage.imagenes_dir())

    def _foto_de_galeria(self, nombre, contenido, error):
        if error:
            self.avisar(f"No se pudo leer la foto: {error}")
        elif contenido is not None:
            self.guardar_foto(nombre, contenido)

    def _archivo_elegido(self, ruta):
        self.file_manager.close()
        if not ruta.lower().endswith(EXTENSIONES_FOTO):
            self.avisar("Elige una imagen PNG, JPG o WEBP.")
            return
        if os.path.dirname(os.path.abspath(ruta)) == os.path.abspath(storage.imagenes_dir()):
            self.imagen = os.path.basename(ruta)  # ya es una foto de la app: no se duplica
            self._mostrar(ruta)
            return
        try:
            with open(ruta, "rb") as f:
                contenido = f.read()
        except OSError as ex:
            self.avisar(f"No se pudo leer la foto: {ex.strerror or ex}")
            return
        self.guardar_foto(os.path.basename(ruta), contenido)

    def guardar_foto(self, nombre, contenido):
        try:
            destino = fotos.guardar(nombre, contenido, storage.imagenes_dir())
        except OSError as ex:
            self.avisar(f"No se pudo guardar la foto: {ex.strerror or ex}")
            return
        self.imagen = os.path.basename(destino)
        self._mostrar(destino)
