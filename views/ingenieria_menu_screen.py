"""Rentabilidad (antes «Ingeniería de menú»): margen de preparados y productos con línea base en 0 %.

Etapa 4: la lista combinada sale de services/rentabilidad.py, que solo lee el escandallo y
productos.json. El id interno de la pantalla («ingenieria_de_menu») no cambia.
"""
from decimal import Decimal

from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView

from services import rentabilidad as R
from views import estado, estilo as e

ROJO_BARRA = e.get_color_from_hex("#FCA5A5")
COLUMNAS = [("NOMBRE", None, "left"), ("TIPO", dp(96), "left"), ("PRECIO", dp(96), "right"),
            ("COSTO", dp(96), "right"), ("MARGEN", dp(96), "right"), ("SUGERENCIA", dp(300), "left")]
FILTROS = [("todo", "Todo"), (R.PREPARADO, "Preparados"), (R.PRODUCTO, "Productos")]
TIPO = {R.PREPARADO: ("Preparado", "acento"), R.PRODUCTO: ("Producto", "gris")}



class BarraMargen(Widget):
    """Barra horizontal desde la línea de 0 %: verde si es positiva, rojo suave si es negativa."""

    def __init__(self, margen, minimo, maximo, **kw):
        super().__init__(size_hint_y=None, height=dp(24), **kw)
        self.margen, self.minimo, self.maximo = float(margen), float(minimo), float(maximo)
        self.bind(pos=self._dibujar, size=self._dibujar)

    def _dibujar(self, *args):
        self.canvas.clear()
        rango = (self.maximo - self.minimo) or 1.0

        def x_de(v):
            v = max(self.minimo, min(self.maximo, v))
            return self.x + (v - self.minimo) / rango * self.width

        cero, fin = x_de(0), x_de(self.margen)
        with self.canvas:
            Color(*e.FONDO)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(4)])
            Color(*(e.VERDE if self.margen >= 0 else ROJO_BARRA))
            izq = min(cero, fin)
            RoundedRectangle(pos=(izq, self.y + dp(3)), size=(max(abs(fin - cero), dp(2)), self.height - dp(6)),
                             radius=[dp(3)])
            Color(*e.TEXTO_TENUE)
            Rectangle(pos=(cero, self.y - dp(4)), size=(dp(1), self.height + dp(8)))


class IngenieriaMenuScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="ingenieria_de_menu", md_bg_color=e.FONDO, **kwargs)
        self.recortada = False
        self.filtro = "todo"
        self._dibujada = estado.Recordar()
        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(20), padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        textos.add_widget(e.etiqueta("Inicio / Rentabilidad", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Rentabilidad", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Margen de tus preparados y productos, con la fórmula actual de costos, sobre el precio sin IVA.",
                                     "cuerpo", e.TEXTO))
        self.contenido.add_widget(textos)

        # indicadores
        self.indicadores = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi = {}
        for clave, titulo in (("margen", "Margen promedio"), ("perdida", "Con pérdida"), ("mejor", "Más rentable")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2))
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            caja.add_widget(valor)
            self.kpi[clave] = valor
            self.indicadores.add_widget(caja)
        self.contenido.add_widget(self.indicadores)

        self.seg_filtro = e.Segmentado(None, FILTROS, self._filtrar, activo="todo")
        for b in self.seg_filtro.botones.values():
            b.width = dp(124)
        self.contenido.add_widget(self.seg_filtro)

        self.grafico = e.tarjeta(padding=(dp(20), dp(18)), spacing=dp(14))
        enc = self.enc_grafico = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        enc.add_widget(e.etiqueta("Margen de cada uno", "subtitulo", negrita=True))
        self.seg_escala = e.Segmentado(None, [("prop", "Proporcional"), ("rec", "Recortada ±100 %")],
                                       self._escala, activo="prop")
        for b in self.seg_escala.botones.values():
            b.width = dp(140)
        enc.add_widget(self.seg_escala)
        self.grafico.add_widget(enc)
        self.barras = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12))
        self.grafico.add_widget(self.barras)
        self.lbl_eje = e.etiqueta("", "pequeno", e.TEXTO_TENUE)
        self.grafico.add_widget(self.lbl_eje)
        self.contenido.add_widget(self.grafico)

        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)
        self.bind(width=self._acomodar)

    def _acomodar(self, *args):
        relleno = dp(36) if self.width >= dp(760) else dp(16)
        self.contenido.padding = (relleno, dp(28) if relleno > dp(20) else dp(20))
        self.enc_grafico.orientation = "horizontal" if self.width >= dp(600) else "vertical"
        # En el teléfono el nombre del más rentable va en letra de cuerpo para no partir palabras
        self.kpi["mejor"].font_style, self.kpi["mejor"].role = (
            ("Title", "large") if self.width >= dp(760) else ("Body", "large"))
        compacta = self.width < dp(900)
        if compacta != getattr(self, "_compacta", None):
            self._compacta = compacta
            if self.manager is not None:
                self.refrescar()

    def on_pre_enter(self, *args):
        self.refrescar(forzar=False)

    def _escala(self, clave):
        self.recortada = clave == "rec"
        self.refrescar()

    def _filtrar(self, clave):
        self.filtro = clave
        self.refrescar()

    @staticmethod
    def _nombre(item):
        return e.capitalizar(item.nombre) if item.tipo == R.PREPARADO else item.nombre

    def refrescar(self, forzar=True):
        compacta = self.width < dp(900)
        if self._dibujada.igual(self.recortada, compacta, self.filtro) and not forzar:
            return
        if forzar:
            self._dibujada.olvidar()
            self._dibujada.igual(self.recortada, compacta, self.filtro)
        todos, error = R.items()
        for clave, texto in FILTROS:
            n = len(R.filtrar(todos, clave))
            e.set_texto_boton(self.seg_filtro.botones[clave], f"{texto} ({n})")
        lista = R.filtrar(todos, self.filtro)
        self._pintar_indicadores(R.resumen(lista))
        self.barras.clear_widgets()
        self.tabla.clear_widgets()
        if error:
            self.tabla.add_widget(e.fila_tabla([e.celda(f"Productos: {error}", alin="center", color=e.ROJO)],
                                               alto_min=dp(56)))
        if not lista:
            vacio = {"todo": "Aún no hay preparados ni productos.",
                     R.PREPARADO: "Aún no hay preparados. Créalos en Recetas y preparados.",
                     R.PRODUCTO: "Aún no hay productos. Agrégalos en Productos."}[self.filtro]
            self.barras.add_widget(e.etiqueta(vacio, "cuerpo", e.TEXTO))
            self.lbl_eje.text = ""
            return
        margenes = [i.margen for i in lista]
        minimo = Decimal(-100) if self.recortada else min(Decimal(0), *margenes)
        maximo = Decimal(100) if self.recortada else max(Decimal(0), *margenes)
        for item in lista:
            fila = MDBoxLayout(size_hint_y=None, height=dp(24), spacing=dp(12))
            fila.add_widget(e.celda(self._nombre(item), dp(120) if compacta else dp(180)))
            fila.add_widget(BarraMargen(item.margen, minimo, maximo))
            fila.add_widget(e.celda(e.porcentaje(item.margen), dp(84), "right", negrita=True,
                                    color=e.TONO[e.tono_margen(item.margen)][1]))
            self.barras.add_widget(fila)
        self.lbl_eje.text = (f"Escala de {e.porcentaje(minimo)} a {e.porcentaje(maximo)}; la línea marca el 0 %."
                             + (" Las barras que superan ±100 % llegan al borde." if self.recortada else ""))
        if not compacta:
            self.tabla.add_widget(e.encabezado_tabla(COLUMNAS))
        for item in lista:
            self.tabla.add_widget(self._fila(item, compacta))

    def _pintar_indicadores(self, r):
        mp = r["margen_promedio"]
        self.kpi["margen"].text = e.porcentaje(mp) if mp is not None else "—"
        self.kpi["margen"].text_color = e.TONO[e.tono_margen(mp)][1] if mp is not None else e.TITULO
        self.kpi["perdida"].text = f"{r['con_perdida']} de {r['total']}"
        self.kpi["perdida"].text_color = e.ROJO if r["con_perdida"] else e.TITULO
        mejor = r["mas_rentable"]
        self.kpi["mejor"].text = self._nombre(mejor) if mejor else "—"

    def _fila(self, item, compacta):
        pill = e.pildora(e.porcentaje(item.margen), e.tono_margen(item.margen))
        tipo = e.pildora(*TIPO[item.tipo])
        abrir = lambda i=item: self._abrir(i)
        if compacta:
            caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
            caja.add_widget(e.celda(self._nombre(item), negrita=True))
            caja.add_widget(e.celda(f"Venta {e.pesos(item.precio)} · costo {e.pesos(item.costo)}", estilo="pequeno",
                                    color=e.TEXTO))
            pills = MDBoxLayout(adaptive_size=True, spacing=dp(6))
            pills.add_widget(pill)
            pills.add_widget(tipo)
            caja.add_widget(pills)
            caja.add_widget(e.celda(R.sugerencia(item), estilo="pequeno", color=e.TITULO))
            return e.fila_tabla([caja], abrir, relleno=dp(14))
        margen = MDBoxLayout(size_hint_y=None, height=dp(26))
        margen.add_widget(Widget())
        margen.add_widget(pill)
        return e.fila_tabla([
            e.celda(self._nombre(item), negrita=True),
            e.celda(MDBoxLayout(tipo, size_hint_y=None, height=dp(26)), COLUMNAS[1][1]),
            e.celda(e.pesos(item.precio), COLUMNAS[2][1], "right"),
            e.celda(e.pesos(item.costo), COLUMNAS[3][1], "right"),
            e.celda(margen, COLUMNAS[4][1]),
            e.celda(R.sugerencia(item), COLUMNAS[5][1], color=e.get_color_from_hex("#3F3F46")),
        ], abrir, alto_min=dp(52))

    def _abrir(self, item):
        abrir_item(self.manager, item)


def abrir_item(manager, item):
    """Un preparado abre su escandallo; un producto, su ficha en Productos (también desde el inicio)."""
    if manager is None:
        return
    if item.tipo == R.PREPARADO:
        manager.get_screen("calcular_costos").seleccionar_plato_externo(item.origen)
        manager.current = "calcular_costos"
    else:
        manager.current = "productos"
        manager.get_screen("productos").abrir_dialogo(item.origen)
