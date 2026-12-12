"""
Pantalla 'Mis Plantillas':
1) Generador de combinaciones: arma un plato eligiendo proteína + guarnición + salsa.
2) Importador CSV: carga muchas recetas propias de una vez desde un archivo.
3) Accesos rápidos: un puñado de recetas típicas listas con un toque.
"""
import csv
import io
import os
from collections import OrderedDict

from kivy.metrics import dp
from kivymd.uix.screen import MDScreen
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.label import MDLabel
from kivymd.uix.textfield import MDTextField , MDTextFieldHintText
from kivymd.uix.card import MDCard
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.filemanager import MDFileManager
from models import storage
from services.calculo_costos import costo_real_plato, margen
from services.plantillas import PLANTILLAS
from services.combinaciones import PROTEINAS, GUARNICIONES, SALSAS
from kivymd.uix.button import MDButton, MDButtonText
from views.utils import set_texto_boton, alto_segun_texto, alto_segun_contenido

COLUMNAS_CSV = {"plato", "precio_venta", "mano_obra", "insumo", "unidad", "precio", "merma_pct", "cantidad"}


def leer_csv_recetas(ruta):
    """Lee el CSV completo y devuelve {plato: {precio_venta, mano_obra, insumos}}.

    Acepta el formato de Excel en español (separador ';' y coma decimal) y archivos en
    Latin-1. Si una fila es inválida lanza ValueError con su número de línea, sin haber
    importado nada (se valida todo antes de crear platos).
    """
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            texto = f.read()
    except UnicodeDecodeError:
        with open(ruta, encoding="latin-1") as f:
            texto = f.read()
    lineas = texto.splitlines()
    encabezado = lineas[0] if lineas else ""
    separador = ";" if encabezado.count(";") > encabezado.count(",") else ","

    def numero(valor, campo, obligatorio=True):
        valor = (valor or "").strip()
        if not valor and not obligatorio:
            return 0.0
        if separador == ";":
            valor = valor.replace(",", ".")  # coma decimal
        try:
            return float(valor)
        except ValueError:
            raise ValueError(f"'{campo}' debe ser un número (valor: '{valor}')") from None

    lector = csv.DictReader(io.StringIO(texto, newline=""), delimiter=separador)  # admite campos entre comillas con saltos de línea
    columnas = {(c or "").strip().lower() for c in (lector.fieldnames or [])}
    faltan = COLUMNAS_CSV - columnas
    if faltan:
        raise ValueError("faltan columnas: " + ", ".join(sorted(faltan)))

    platos_data = OrderedDict()
    for n, fila in enumerate(lector, start=2):
        fila = {(k or "").strip().lower(): (v or "").strip() for k, v in fila.items() if k}
        if not any(fila.values()):
            continue  # fila vacía
        try:
            nombre_plato = fila["plato"]
            if not nombre_plato or not fila["insumo"]:
                raise ValueError("falta el nombre del preparado o del ingrediente")
            if nombre_plato not in platos_data:
                platos_data[nombre_plato] = {
                    "precio_venta": numero(fila["precio_venta"], "precio_venta"),
                    "mano_obra": numero(fila.get("mano_obra"), "mano_obra", obligatorio=False),
                    "insumos": [],
                }
            platos_data[nombre_plato]["insumos"].append({
                "nombre": fila["insumo"],
                "unidad": fila["unidad"],
                "precio": numero(fila["precio"], "precio"),
                "merma_pct": numero(fila.get("merma_pct"), "merma_pct", obligatorio=False),
                "cantidad": numero(fila["cantidad"], "cantidad"),
            })
        except ValueError as e:
            raise ValueError(f"fila {n}: {e}") from None
    return platos_data

def _crear_plato_con_insumos(nombre, precio_venta, mano_obra, lista_insumos):
    """
    lista_insumos: [{"nombre","unidad","precio","merma_pct","cantidad"}, ...]
    Crea los insumos que falten, el plato, y la receta completa.
    """
    insumos_existentes = {i["nombre"].lower(): i for i in storage.get_insumos()}
    ids_por_nombre = {}

    for ins in lista_insumos:
        if ins["cantidad"] <= 0:
            continue  # ej. "Sin salsa"
        clave = ins["nombre"].lower()
        if clave in insumos_existentes:
            ids_por_nombre[clave] = insumos_existentes[clave]["id"]
        else:
            storage.add_insumo(ins["nombre"], ins["unidad"], ins["precio"], ins["merma_pct"] / 100)
            nuevo = next(i for i in storage.get_insumos() if i["nombre"].lower() == clave)
            ids_por_nombre[clave] = nuevo["id"]
            insumos_existentes[clave] = nuevo

    plato_id = storage.add_plato(nombre, precio_venta, mano_obra)
    for ins in lista_insumos:
        if ins["cantidad"] <= 0:
            continue
        storage.add_insumo_a_plato(plato_id, ids_por_nombre[ins["nombre"].lower()], ins["cantidad"])
    return plato_id


class PlantillasScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="mis_plantillas", md_bg_color=(0.95, 0.95, 0.95, 1), **kwargs)
        self.menu = None
        self.file_manager = None
        self._proteina = None
        self._guarnicion = None
        self._salsa = SALSAS[0]  # "Sin salsa" por defecto

        root = MDBoxLayout(orientation="vertical", padding=dp(24), spacing=dp(14))

        back = MDButton(MDButtonText(text="‹  Volver al inicio"), style="text", size_hint_y=None, height=dp(48))
        back.bind(on_release=lambda *_: setattr(self.manager, "current", "inicio"))
        root.add_widget(back)

        root.add_widget(
            MDLabel(text="Mis Plantillas", font_style="Headline", role="medium", bold=True, size_hint_y=None, height=dp(52),
                    theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1))
        )

        self.estado_label = alto_segun_texto(MDLabel(
            text="", theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1),
        ), dp(30))
        root.add_widget(self.estado_label)

        scroll = MDScrollView()
        contenido = MDBoxLayout(orientation="vertical", spacing=dp(20), size_hint_y=None, padding=(0, dp(6)))
        contenido.bind(minimum_height=contenido.setter("height"))

        contenido.add_widget(self._seccion_generador())
        contenido.add_widget(self._seccion_importar_csv())
        contenido.add_widget(self._seccion_accesos_rapidos())

        scroll.add_widget(contenido)
        root.add_widget(scroll)

        self.add_widget(root)

    # ---------- Sección 1: generador de combinaciones ----------

    def _seccion_generador(self):
        # Alto adaptable: en un teléfono los textos ocupan más líneas que en el PC
        card = MDCard(
            orientation="vertical", size_hint_y=None, height=dp(100),
            padding=dp(16), spacing=dp(10), theme_bg_color="Custom", md_bg_color=(1, 1, 1, 1), radius=[dp(10)],
        )
        card.add_widget(alto_segun_texto(MDLabel(
            text="Generador de combinaciones", bold=True, font_style="Title", role="large",
            theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1),
        ), dp(30)))
        card.add_widget(alto_segun_texto(MDLabel(
            text=f"{len(PROTEINAS)} proteínas × {len(GUARNICIONES)} guarniciones × {len(SALSAS)} salsas "
                 f"= {len(PROTEINAS) * len(GUARNICIONES) * len(SALSAS)} preparados posibles.",
            theme_text_color="Secondary",
        ), dp(24)))

        # Uno debajo del otro: en una sola fila no caben en el ancho de un teléfono
        selectores = MDBoxLayout(orientation="vertical", size_hint_y=None, adaptive_height=True, spacing=dp(8))
        self.btn_proteina = MDButton(MDButtonText(text="Proteína"), style="outlined", size_hint_y=None, height=dp(48),
                                     theme_width="Custom", size_hint_x=1)
        self.btn_guarnicion = MDButton(MDButtonText(text="Guarnición"), style="outlined", size_hint_y=None, height=dp(48),
                                       theme_width="Custom", size_hint_x=1)
        self.btn_salsa = MDButton(MDButtonText(text="Salsa (opcional)"), style="outlined", size_hint_y=None, height=dp(48),
                                  theme_width="Custom", size_hint_x=1)
        self.btn_proteina.bind(on_release=lambda b: self._abrir_selector(b, PROTEINAS, self._set_proteina))
        self.btn_guarnicion.bind(on_release=lambda b: self._abrir_selector(b, GUARNICIONES, self._set_guarnicion))
        self.btn_salsa.bind(on_release=lambda b: self._abrir_selector(b, SALSAS, self._set_salsa))
        selectores.add_widget(self.btn_proteina)
        selectores.add_widget(self.btn_guarnicion)
        selectores.add_widget(self.btn_salsa)
        card.add_widget(selectores)

        self.nombre_combo_field = MDTextField(MDTextFieldHintText(text="Nombre del preparado (se sugiere solo)"))
        self.precio_combo_field = MDTextField(MDTextFieldHintText(text="Precio de venta (con IVA)"), input_filter="float")
        card.add_widget(self.nombre_combo_field)
        card.add_widget(self.precio_combo_field)

        crear_btn = MDButton(MDButtonText(text="CREAR PREPARADO CON ESTA COMBINACIÓN"), style="filled", size_hint_y=None, height=dp(48))
        crear_btn.bind(on_release=lambda x: self._crear_combo())
        card.add_widget(crear_btn)
        return alto_segun_contenido(card)

    def _abrir_selector(self, boton, lista, callback):
        items = [{"text": item["nombre"], "on_release": lambda i=item: callback(i)} for item in lista]
        self.menu = MDDropdownMenu(caller=boton, items=items, width_mult=4)
        self.menu.open()

    def _set_proteina(self, item):
        self._proteina = item
        set_texto_boton(self.btn_proteina, item["nombre"])
        self.menu.dismiss()
        self._sugerir_nombre()

    def _set_guarnicion(self, item):
        self._guarnicion = item
        set_texto_boton(self.btn_guarnicion, item["nombre"])
        self.menu.dismiss()
        self._sugerir_nombre()

    def _set_salsa(self, item):
        self._salsa = item
        set_texto_boton(self.btn_salsa, item["nombre"])
        self.menu.dismiss()
        self._sugerir_nombre()

    def _sugerir_nombre(self):
        if not (self._proteina and self._guarnicion):
            return
        nombre = f"{self._proteina['nombre']} con {self._guarnicion['nombre']}"
        if self._salsa and self._salsa["nombre"] != "Sin salsa":
            nombre += f" y {self._salsa['nombre']}"
        self.nombre_combo_field.text = nombre

    def _crear_combo(self):
        if not (self._proteina and self._guarnicion):
            self.estado_label.text_color = (0.9, 0.3, 0.3, 1)
            self.estado_label.text = "Elige al menos proteína y guarnición."
            return
        nombre = self.nombre_combo_field.text.strip()
        try:
            precio_venta = float(self.precio_combo_field.text or 0)
        except ValueError:
            precio_venta = 0
        if not nombre or precio_venta <= 0:
            self.estado_label.text_color = (0.9, 0.3, 0.3, 1)
            self.estado_label.text = "Falta el nombre o un precio de venta válido."
            return

        insumos = [self._proteina, self._guarnicion]
        if self._salsa:
            insumos.append(self._salsa)

        _crear_plato_con_insumos(nombre, precio_venta, mano_obra=400, lista_insumos=insumos)

        self.estado_label.text_color = (0.2, 0.8, 0.4, 1)
        self.estado_label.text = f"'{nombre}' se creó con su receta. Revísalo en Recetas y preparados."
        self.precio_combo_field.text = ""

    # ---------- Sección 2: importar desde CSV ----------

    def _seccion_importar_csv(self):
        card = MDCard(
            orientation="vertical", size_hint_y=None, height=dp(100),
            padding=dp(16), spacing=dp(8), theme_bg_color="Custom", md_bg_color=(1, 1, 1, 1), radius=[dp(10)],
        )
        card.add_widget(alto_segun_texto(MDLabel(
            text="Importar recetas desde CSV", bold=True, font_style="Title", role="large",
            theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1),
        ), dp(30)))
        card.add_widget(alto_segun_texto(MDLabel(
            text="El archivo debe tener columnas: plato (nombre del preparado), precio_venta, mano_obra, "
                 "insumo, unidad, precio, merma_pct, cantidad. Una fila por cada "
                 "ingrediente de cada preparado (el mismo nombre se repite en varias filas).",
            theme_text_color="Secondary",
        )))
        btn = MDButton(MDButtonText(text="ELEGIR ARCHIVO CSV"), style="outlined", size_hint_y=None, height=dp(48))
        btn.bind(on_release=lambda x: self._abrir_selector_csv())
        card.add_widget(btn)
        return alto_segun_contenido(card)

    def _abrir_selector_csv(self):
        if not self.file_manager:
            self.file_manager = MDFileManager(
                exit_manager=lambda *x: self.file_manager.close(),
                select_path=self._csv_elegido,
                ext=[".csv"],
            )
        self.file_manager.show(os.path.expanduser("~"))

    def _csv_elegido(self, ruta):
        self.file_manager.close()
        if not ruta.lower().endswith(".csv"):
            self.estado_label.text_color = (0.9, 0.3, 0.3, 1)
            self.estado_label.text = "Ese archivo no es un .csv"
            return

        try:
            platos_data = leer_csv_recetas(ruta)
        except (OSError, ValueError) as e:
            self.estado_label.text_color = (0.9, 0.3, 0.3, 1)
            self.estado_label.text = f"Error leyendo el CSV: {e}"
            return
        if not platos_data:
            self.estado_label.text_color = (0.9, 0.3, 0.3, 1)
            self.estado_label.text = "El CSV no tiene filas con recetas."
            return

        for nombre_plato, datos in platos_data.items():
            _crear_plato_con_insumos(nombre_plato, datos["precio_venta"], datos["mano_obra"], datos["insumos"])

        self.estado_label.text_color = (0.2, 0.8, 0.4, 1)
        self.estado_label.text = f"Se importaron {len(platos_data)} preparado(s) desde el CSV."

    # ---------- Sección 3: accesos rápidos (recetas típicas) ----------

    def _seccion_accesos_rapidos(self):
        contenedor = MDBoxLayout(orientation="vertical", spacing=dp(10), size_hint_y=None)
        contenedor.bind(minimum_height=contenedor.setter("height"))
        contenedor.add_widget(MDLabel(
            text="Accesos rápidos", bold=True, font_style="Title", role="large",
            theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1), size_hint_y=None, height=dp(30),
        ))
        for plantilla in PLANTILLAS:
            contenedor.add_widget(self._tarjeta_plantilla(plantilla))
        return contenedor

    def _tarjeta_plantilla(self, plantilla):
        card = MDCard(
            orientation="vertical", size_hint_y=None, height=dp(100),
            padding=dp(12), spacing=dp(4), theme_bg_color="Custom", md_bg_color=(1, 1, 1, 1), radius=[dp(10)],
        )
        card.add_widget(alto_segun_texto(MDLabel(text=plantilla["nombre"], bold=True,
                                                 theme_text_color="Custom", text_color=(0.1, 0.1, 0.1, 1)), dp(24)))
        card.add_widget(alto_segun_texto(MDLabel(
            text=f"{len(plantilla['insumos'])} ingredientes  ·  venta sugerida ${plantilla['precio_venta_sugerido']:,.0f}",
            theme_text_color="Secondary",
        ), dp(24)))
        usar_btn = MDButton(MDButtonText(text="USAR ESTA PLANTILLA"), style="filled", size_hint_y=None, height=dp(48))
        usar_btn.bind(on_release=lambda *_: self._usar_plantilla(plantilla))
        card.add_widget(usar_btn)
        return alto_segun_contenido(card)

    def _usar_plantilla(self, plantilla):
        insumos = [
            {"nombre": i["nombre"], "unidad": i["unidad"], "precio": i["precio_referencia"],
             "merma_pct": i["merma_pct"], "cantidad": i["cantidad"]}
            for i in plantilla["insumos"]
        ]
        _crear_plato_con_insumos(
            plantilla["nombre"], plantilla["precio_venta_sugerido"], plantilla["mano_obra_sugerida"], insumos
        )
        self.estado_label.text_color = (0.2, 0.8, 0.4, 1)
        self.estado_label.text = f"'{plantilla['nombre']}' se agregó con su receta completa."