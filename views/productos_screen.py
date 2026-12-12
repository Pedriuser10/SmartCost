"""Productos (etapa 3): lo que el negocio compra y vende tal cual, con margen y stock contado a mano.

Los datos viven en datos/productos.json (models/productos.py). Esta pantalla no toca
app.json ni el escandallo. Sigue el diseño de Recetas y preparados: tabla en el escritorio,
tarjetas apiladas en el teléfono, y un diálogo para crear, editar o eliminar.
Etapa 9 (2026-12-12): foto opcional del producto (views/campo_foto.py), miniatura en la fila.
"""
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.card import MDCard
from kivymd.uix.fitimage import FitImage
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from models import miniaturas, productos as P, storage
from services import auth, permisos
from views import estado, estilo as e
from views.campo_foto import CampoFoto

ANCHO_TABLA_COMPLETA = dp(900)
COLUMNAS = [("PRODUCTO", None, "left"), ("COSTO", dp(100), "right"), ("PRECIO DE VENTA", dp(130), "right"),
            ("MARGEN", dp(96), "right"), ("STOCK", dp(150), "right")]
COLUMNAS_SIN_COSTOS = [("PRODUCTO", None, "left"), ("PRECIO DE VENTA", dp(130), "right"), ("STOCK", dp(150), "right")]
LADO_MINIATURA = 160  # px: la foto de la fila mide 40 dp
FILTROS = [("todos", "Todos"), ("alertas", "Stock bajo"), ("perdida", "Con pérdida")]


def cantidad(n):
    """24 → "24"; 1.5 → "1,5"."""
    if n is None:
        return "—"
    return f"{n:,.0f}".replace(",", ".") if float(n).is_integer() else f"{n:,.2f}".rstrip("0").replace(".", ",")


def _texto_campo(valor):
    return "" if valor is None else (str(int(valor)) if float(valor).is_integer() else str(valor).replace(".", ","))


def pildora_stock(p):
    est = P.estado_stock(p)
    if est == P.SIN_CONTEO:
        return e.pildora("Sin conteo", "gris")
    if est == P.AGOTADO:
        if p["stock"] < 0:  # se permite (etapa 10) y se avisa: hay que contar de nuevo
            return e.pildora(f"Revisar · {cantidad(p['stock'])}", "rojo")
        return e.pildora("Agotado", "rojo")
    if est == P.BAJO:
        return e.pildora(f"Bajo · quedan {cantidad(p['stock'])}", "ambar")
    return e.pildora(f"{cantidad(p['stock'])} en stock", "verde")


class ProductosScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="productos", md_bg_color=e.FONDO, **kwargs)
        self.busqueda = ""
        self.filtro = "todos"
        self.dialog = None
        self._editando = None
        self._filas = []
        self._encabezado = None
        self._dibujada = estado.Recordar()
        self._costos = self._edita = self._elimina = True  # se ajustan al rol en refrescar()
        self._filtrar_luego = Clock.create_trigger(lambda dt: self._aplicar_filtro(), 0.25)

        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16),
                                     padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        # cabecera
        self.cabecera = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        textos.add_widget(e.etiqueta("Inicio / Productos", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Productos", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Lo que compras y vendes tal cual: bebidas, snacks, envasados.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_agregar = e.boton("+ Agregar producto", lambda: self.abrir_dialogo(), tipo="primario", ancho=dp(190))
        self.btn_agregar.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_agregar)
        self.contenido.add_widget(self.cabecera)

        # resumen
        self.resumen = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi, self._caja_kpi = {}, {}
        for clave, titulo in (("total", "Productos"), ("margen", "Margen promedio"), ("alertas", "Stock bajo")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2))
            self._caja_kpi[clave] = caja
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            caja.add_widget(valor)
            self.kpi[clave] = valor
            self.resumen.add_widget(caja)
        self.contenido.add_widget(self.resumen)

        # filtros y buscador
        self.barra = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        self.seg_filtro = e.Segmentado(None, FILTROS, self._cambiar_filtro, activo="todos")
        for b in self.seg_filtro.botones.values():
            b.width = dp(120)
        self.barra.add_widget(self.seg_filtro)
        self.barra.add_widget(Widget())
        buscador = MDCard(style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO, theme_line_color="Custom",
                          line_color=e.BORDE, radius=[dp(8)], size_hint=(None, None), size=(dp(240), dp(38)),
                          padding=(dp(10), 0), spacing=dp(6))
        buscador.add_widget(MDIcon(icon="magnify", theme_text_color="Custom", text_color=e.GRIS, size_hint_x=None,
                                   width=dp(18), pos_hint={"center_y": 0.5}, theme_font_size="Custom", font_size="17sp"))
        self.campo_buscar = TextInput(hint_text="Buscar…", multiline=False,
                                      background_normal="", background_active="", background_color=(0, 0, 0, 0),
                                      foreground_color=e.TITULO, cursor_color=e.ACENTO, font_size="14sp",
                                      padding=(0, dp(10), 0, 0), write_tab=False)
        self.campo_buscar.bind(text=self._buscar)
        buscador.add_widget(self.campo_buscar)
        self.barra.add_widget(buscador)
        self.contenido.add_widget(self.barra)

        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)
        self.bind(width=self._acomodar)

    # ---------- diseño ----------

    def _acomodar(self, *args):
        ancho = self.width
        self.cabecera.orientation = "horizontal" if ancho >= dp(760) else "vertical"
        self.barra.orientation = "horizontal" if ancho >= dp(900) else "vertical"
        relleno = dp(36) if ancho >= dp(760) else dp(16)
        self.contenido.padding = (relleno, dp(28) if relleno > dp(20) else dp(20))
        compacta = ancho < ANCHO_TABLA_COMPLETA
        if compacta != getattr(self, "_compacta", None):
            self._compacta = compacta
            if self.manager is not None:
                self.refrescar()

    # ---------- datos ----------

    def on_pre_enter(self, *args):
        self.refrescar(forzar=False)

    def _cambiar_filtro(self, clave):
        self.filtro = clave
        self._aplicar_filtro()

    def _buscar(self, _w, texto):
        self.busqueda = texto.strip().lower()
        self._filtrar_luego()

    def refrescar(self, forzar=True):
        compacta = self.width < ANCHO_TABLA_COMPLETA
        if self._dibujada.igual(compacta) and not forzar:
            self._aplicar_filtro()
            return
        if forzar:
            self._dibujada.olvidar()
            self._dibujada.igual(compacta)
        self._aplicar_rol(auth.rol_actual)
        self.error = None
        try:
            lista = P.listar()
        except P.ErrorProducto as ex:
            self.error, lista = str(ex), []
        self.btn_agregar.disabled = self.error is not None or not self._edita
        r = P.resumen(lista)
        self.kpi["total"].text = str(r["total"])
        mp = r["margen_promedio"]
        self.kpi["margen"].text = e.porcentaje(mp) if mp is not None else "—"
        self.kpi["margen"].text_color = e.TONO[e.tono_margen(mp)][1] if mp is not None else e.TITULO
        alertas = r["bajo_minimo"] + r["agotados"]
        self.kpi["alertas"].text = str(alertas)
        self.kpi["alertas"].text_color = e.AMBAR_TEXTO if alertas else e.TITULO
        self._encabezado = None if compacta else e.encabezado_tabla(COLUMNAS if self._costos else COLUMNAS_SIN_COSTOS)
        self._filas = [(p, self._fila(p, compacta)) for p in lista]
        self._aplicar_filtro()

    def _aplicar_rol(self, rol):
        """Lector: sin costos, márgenes ni botones para modificar. Editor: sin «Eliminar»."""
        self._costos = permisos.puede(permisos.VER_COSTOS, rol)
        self._edita = permisos.puede(permisos.EDITAR, rol)
        self._elimina = permisos.puede(permisos.ELIMINAR, rol)
        self.btn_agregar.opacity = 1 if self._edita else 0
        caja = self._caja_kpi["margen"]
        if self._costos and caja.parent is None:
            self.resumen.add_widget(caja, index=1)
        elif not self._costos and caja.parent is not None:
            self.resumen.remove_widget(caja)
        boton = self.seg_filtro.botones["perdida"]
        if self._costos and boton.parent is None:
            self.seg_filtro.add_widget(boton)
        elif not self._costos and boton.parent is not None:
            self.seg_filtro.remove_widget(boton)
            if self.filtro == "perdida":
                self.seg_filtro.elegir("todos")

    def _visible(self, p):
        q = self.busqueda
        if (q and q not in p["nombre"].lower() and q not in (p.get("categoria") or "").lower()
                and q != (p.get("codigo_barra") or "").lower()):  # también por código de barras
            return False
        if self.filtro == "alertas":
            return P.estado_stock(p) in (P.BAJO, P.AGOTADO)
        if self.filtro == "perdida":
            return P.margen(p) < 0
        return True

    def _aplicar_filtro(self):
        self.tabla.clear_widgets()
        if self.error:
            self.tabla.add_widget(e.fila_tabla([e.celda(self.error, alin="center", color=e.ROJO)], alto_min=dp(64)))
            return
        if self._encabezado is not None:
            self.tabla.add_widget(self._encabezado)
        visibles = [f for p, f in self._filas if self._visible(p)]
        for fila in visibles:
            self.tabla.add_widget(fila)
        if not visibles:
            if not self._filas:
                texto = "Aún no hay productos. Agrega lo que vendes tal cual, como bebidas o snacks."
            elif self.busqueda:
                texto = f"Sin resultados para «{self.busqueda}»."
            else:
                texto = "Ningún producto en este grupo."
            self.tabla.add_widget(e.fila_tabla([e.celda(texto, alin="center", color=e.TEXTO_TENUE)], alto_min=dp(64)))

    def _con_foto(self, p, textos):
        """Antepone la miniatura de la foto (40 dp) si el producto tiene una."""
        ruta = storage.ruta_imagen(p.get("imagen"))
        if not ruta:
            return textos
        caja = MDBoxLayout(spacing=dp(10), adaptive_height=True)
        hueco = MDBoxLayout(size_hint=(None, None), size=(dp(40), dp(40)), radius=[dp(6)],
                            md_bg_color=e.BORDE_SUAVE, pos_hint={"center_y": 0.5})
        miniaturas.pedir(ruta, LADO_MINIATURA, lambda r: hueco.add_widget(FitImage(source=r, radius=[dp(6)])))
        textos.pos_hint = {"center_y": 0.5}
        caja.add_widget(hueco)
        caja.add_widget(textos)
        return caja

    def _fila(self, p, compacta):
        m = P.margen(p)
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        textos.add_widget(e.celda(p["nombre"], negrita=True))
        detalle = " · ".join(x for x in (p.get("categoria"), f"por {p.get('unidad_venta') or 'unidad'}") if x)
        textos.add_widget(e.celda(detalle, estilo="pequeno", color=e.TEXTO_TENUE))
        nombre = self._con_foto(p, textos)
        pill = e.pildora(e.porcentaje(m), e.tono_margen(m))
        abrir = (lambda p=p: self.abrir_dialogo(p)) if self._edita else None
        if not self._costos:
            return self._fila_sin_costos(p, nombre, compacta)
        if compacta:
            caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
            caja.add_widget(nombre)
            caja.add_widget(e.celda(f"Venta {e.pesos(p['precio_venta'])} · costo {e.pesos(p['costo'])}",
                                    estilo="pequeno", color=e.TEXTO))
            pills = MDBoxLayout(adaptive_size=True, spacing=dp(6))
            pills.add_widget(pill)
            pills.add_widget(pildora_stock(p))
            caja.add_widget(pills)
            return e.fila_tabla([caja], abrir, relleno=dp(14))
        margen = MDBoxLayout(size_hint_y=None, height=dp(26))
        margen.add_widget(Widget())
        margen.add_widget(pill)
        stock = MDBoxLayout(size_hint_y=None, height=dp(26))
        stock.add_widget(Widget())
        stock.add_widget(pildora_stock(p))
        return e.fila_tabla([
            nombre,
            e.celda(e.pesos(p["costo"]), COLUMNAS[1][1], "right"),
            e.celda(e.pesos(p["precio_venta"]), COLUMNAS[2][1], "right"),
            e.celda(margen, COLUMNAS[3][1]),
            e.celda(stock, COLUMNAS[4][1]),
        ], abrir, alto_min=dp(56))

    def _fila_sin_costos(self, p, nombre, compacta):
        """Para el lector: nombre, precio de venta y stock; no se abre la ficha."""
        if compacta:
            caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
            caja.add_widget(nombre)
            caja.add_widget(e.celda(f"Precio {e.pesos(p['precio_venta'])}", estilo="pequeno", color=e.TEXTO))
            pills = MDBoxLayout(adaptive_size=True)
            pills.add_widget(pildora_stock(p))
            caja.add_widget(pills)
            return e.fila_tabla([caja], None, relleno=dp(14))
        stock = MDBoxLayout(size_hint_y=None, height=dp(26))
        stock.add_widget(Widget())
        stock.add_widget(pildora_stock(p))
        return e.fila_tabla([
            nombre,
            e.celda(e.pesos(p["precio_venta"]), COLUMNAS_SIN_COSTOS[1][1], "right"),
            e.celda(stock, COLUMNAS_SIN_COSTOS[2][1]),
        ], None, alto_min=dp(56))

    # ---------- diálogo ----------

    def _campo(self, pista, valor=""):
        campo = MDTextField(MDTextFieldHintText(text=pista), text=valor)
        campo.bind(text=lambda *_: self._vista_previa())
        return campo

    def abrir_dialogo(self, p=None):
        if not self._edita:
            return
        self._editando = p
        v = p or {}
        self.campos = {
            "nombre": self._campo("Nombre", v.get("nombre", "")),
            "categoria": self._campo("Categoría (opcional): bebidas, snacks…", v.get("categoria", "")),
            "unidad_venta": self._campo("Se vende por: unidad, lata, kg…", v.get("unidad_venta", "unidad")),
            "costo": self._campo("Costo de compra de cada una", _texto_campo(v.get("costo"))),
            "precio_venta": self._campo("Precio de venta (con IVA)", _texto_campo(v.get("precio_venta"))),
            "stock": self._campo("Stock contado (vacío si no lo cuentas)", _texto_campo(v.get("stock"))),
            "stock_minimo": self._campo("Avisar cuando queden (opcional)", _texto_campo(v.get("stock_minimo"))),
            # integración con el Punto de Venta de Ignacio: el lector tipo pistola escribe el código aquí
            "codigo_barra": self._campo("Código de barras (opcional, escanéalo aquí)", v.get("codigo_barra") or ""),
        }
        self.lbl_previa = e.etiqueta("", "pequeno", e.TEXTO)
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(14), padding=(0, dp(4)))
        self.campo_foto = CampoFoto(v.get("imagen"), avisar=lambda t: setattr(self.lbl_error, "text", t))
        lista.add_widget(self.campo_foto)
        for campo in self.campos.values():
            lista.add_widget(campo)
        lista.add_widget(self.lbl_previa)
        lista.add_widget(self.lbl_error)
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(560), max(dp(240), Window.height * 0.55)))
        desplazable.add_widget(lista)

        botones = [MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: self.dialog.dismiss()),
                   MDButton(MDButtonText(text="GUARDAR"), style="text", on_release=lambda *_: self._guardar())]
        if p and self._elimina:
            botones.insert(0, MDButton(MDButtonText(text="ELIMINAR"), style="text",
                                       on_release=lambda *_: self._confirmar_eliminar(p)))
        self.dialog = MDDialog(
            MDDialogHeadlineText(text="Editar producto" if p else "Nuevo producto"),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(*botones),
        )
        self._vista_previa()
        self.dialog.open()

    def _datos_formulario(self):
        return {k: c.text for k, c in self.campos.items()}

    def _vista_previa(self):
        """Margen y utilidad mientras se escribe, con la misma lectura de montos que al guardar."""
        if not hasattr(self, "lbl_previa"):
            return
        try:
            limpio = P.validar({**self._datos_formulario(), "nombre": "x"})
        except P.ErrorProducto:
            self.lbl_previa.text = ""
            return
        m, u = P.margen(limpio), P.utilidad(limpio)
        self.lbl_previa.text = (f"Margen {e.porcentaje(m)} · {'ganas' if u >= 0 else 'pierdes'} "
                                f"{e.pesos(abs(u))} por {limpio['unidad_venta']}")
        self.lbl_previa.text_color = e.TONO[e.tono_margen(m)][1]

    def _guardar(self):
        try:
            permisos.exigir(permisos.EDITAR, auth.rol_actual)
            if self._editando:
                P.actualizar(self._editando["id"], {**self._datos_formulario(), "imagen": self.campo_foto.imagen})
            else:
                P.crear({**self._datos_formulario(), "imagen": self.campo_foto.imagen})
        except (P.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()

    def _confirmar_eliminar(self, p):
        def aceptar(*_):
            confirmacion.dismiss()
            try:
                permisos.exigir(permisos.ELIMINAR, auth.rol_actual)
                P.eliminar(p["id"])
            except (P.ErrorProducto, permisos.SinPermiso) as ex:
                self.lbl_error.text = str(ex)
                return
            self.dialog.dismiss()
            self.refrescar()

        confirmacion = MDDialog(
            MDDialogHeadlineText(text="Confirmar"),
            MDDialogContentContainer(MDLabel(text=f"¿Eliminar el producto «{p['nombre']}»?", adaptive_height=True)),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: confirmacion.dismiss()),
                MDButton(MDButtonText(text="ELIMINAR"), style="text", on_release=aceptar),
            ),
        )
        confirmacion.open()
