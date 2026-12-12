"""Inventario (etapa 10, 2026-12-12): stock de los productos de reventa.

El stock sube con las compras y baja con las pérdidas (y se puede corregir contando, en la
ficha del producto). Se valoriza a costo promedio. Tocar un producto muestra sus últimos
movimientos y permite registrar una compra. Solo productos: los ingredientes quedan para
una etapa siguiente.
"""
from decimal import Decimal

from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView

from models import compras as C, mermas as M, productos as P
from services import auth, inventario_productos as inv, permisos
from views import estado, estilo as e
from views.mermas_screen import cantidad
from views.productos_screen import pildora_stock

ANCHO_TABLA_COMPLETA = dp(900)
COLUMNAS = [("PRODUCTO", None, "left"), ("STOCK", dp(150), "right"), ("MÍNIMO", dp(80), "right"),
            ("COSTO PROMEDIO", dp(130), "right"), ("VALOR", dp(120), "right")]
ORDEN = {P.AGOTADO: 0, P.BAJO: 1, P.SIN_CONTEO: 2, P.OK: 3}


def _derecha(widget, alto=dp(26)):
    caja = MDBoxLayout(size_hint_y=None, height=alto)
    caja.add_widget(Widget())
    caja.add_widget(widget)
    return caja


class InventarioScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="inventario", md_bg_color=e.FONDO, **kwargs)
        self.dialog = None
        self.error = None
        self._dibujada = estado.Recordar()

        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(16),
                                     padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        self.cabecera = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        textos.add_widget(e.etiqueta("Inicio / Inventario", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Inventario", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Stock de tus productos: sube con las compras y baja con las pérdidas. "
                                     "Valorizado a costo promedio.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_compra = e.boton("+ Registrar compra", lambda: self._ir_a_compra(), tipo="primario", ancho=dp(200))
        self.btn_compra.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_compra)
        self.contenido.add_widget(self.cabecera)

        self.resumen = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi, self.kpi_detalle = {}, {}
        for clave, titulo in (("valor", "Valor del inventario"), ("bajo", "Bajo el mínimo"),
                              ("revisar", "Agotados o negativos")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2), pos_hint={"top": 1})
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            detalle = e.etiqueta("", "pequeno", e.TEXTO_TENUE)
            caja.add_widget(valor)
            caja.add_widget(detalle)
            self.kpi[clave], self.kpi_detalle[clave] = valor, detalle
            self.resumen.add_widget(caja)
        self.contenido.add_widget(self.resumen)

        self.contenido.add_widget(e.etiqueta("PRODUCTOS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)
        self.bind(width=self._acomodar)

    # ---------- diseño ----------

    def _acomodar(self, *args):
        ancho = self.width
        self.cabecera.orientation = "horizontal" if ancho >= dp(760) else "vertical"
        self.resumen.orientation = "horizontal" if ancho >= dp(330) else "vertical"
        self.resumen.spacing = dp(12) if ancho >= dp(560) else dp(8)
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

    def refrescar(self, forzar=True):
        compacta = self.width < ANCHO_TABLA_COMPLETA
        if forzar:
            self._dibujada.olvidar()
        if self._dibujada.igual(compacta) and not forzar:
            return
        try:
            self.productos, self.error = P.listar(), None
        except P.ErrorProducto as ex:
            self.productos, self.error = [], str(ex)
        self.btn_compra.disabled = self.error is not None or not permisos.puede(permisos.EDITAR, auth.rol_actual)
        r = inv.resumen(self.productos)
        self.kpi["valor"].text = e.pesos(r["valor"])
        self.kpi_detalle["valor"].text = (f"{r['contados']} de {r['total']} productos con stock contado"
                                          if r["total"] else "Agrega productos para empezar.")
        self.kpi["bajo"].text = str(r["bajo_minimo"])
        self.kpi["bajo"].text_color = e.AMBAR if r["bajo_minimo"] else e.TITULO
        self.kpi_detalle["bajo"].text = "conviene reponer" if r["bajo_minimo"] else "todo sobre el mínimo"
        revisar = r["agotados"] + r["negativos"]
        self.kpi["revisar"].text = str(revisar)
        self.kpi["revisar"].text_color = e.ROJO if revisar else e.TITULO
        if r["negativos"]:
            self.kpi_detalle["revisar"].text = f"{r['negativos']} con stock negativo: cuenta de nuevo"
        else:
            self.kpi_detalle["revisar"].text = "sin stock: conviene reponer" if revisar else "sin quiebres de stock"
        self._pintar_tabla(compacta)

    def _pintar_tabla(self, compacta):
        self.tabla.clear_widgets()
        self.filas = []
        if self.error:
            self.tabla.add_widget(e.fila_tabla([e.celda(self.error, alin="center", color=e.ROJO)], alto_min=dp(64)))
            return
        if not compacta:
            self.tabla.add_widget(e.encabezado_tabla(COLUMNAS))
        lista = sorted(self.productos, key=lambda p: (ORDEN[P.estado_stock(p)], p["nombre"].lower()))
        for p in lista:
            fila = self._fila(p, compacta)
            self.filas.append((p, fila))
            self.tabla.add_widget(fila)
        if not lista:
            self.tabla.add_widget(e.fila_tabla([e.celda("Aún no hay productos. Agrégalos en Productos.", alin="center",
                                                        color=e.TEXTO_TENUE)], alto_min=dp(64)))

    def _fila(self, p, compacta):
        nombre = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        nombre.add_widget(e.celda(p["nombre"], negrita=True))
        unidad = p.get("unidad_venta") or "unidad"
        nombre.add_widget(e.celda(" · ".join(x for x in (p.get("categoria"), f"por {unidad}") if x), estilo="pequeno",
                                  color=e.TEXTO_TENUE))
        promedio, valor = P.costo_promedio(p), P.valor_inventario(p)
        minimo = "—" if p.get("stock_minimo") is None else cantidad(p["stock_minimo"])
        stock = "—" if p.get("stock") is None else cantidad(p["stock"])
        abrir = lambda p=p: self.abrir_movimientos(p)
        if compacta:
            nombre.add_widget(e.celda(f"Stock {stock} · mínimo {minimo} · prom. {e.pesos(promedio)}", estilo="pequeno",
                                      color=e.TEXTO))
            pills = MDBoxLayout(adaptive_size=True)
            pills.add_widget(pildora_stock(p))
            nombre.add_widget(pills)
            return e.fila_tabla([nombre, e.celda(e.pesos(valor), dp(96), "right", negrita=True)], abrir, relleno=dp(14))
        return e.fila_tabla([
            nombre,
            e.celda(_derecha(pildora_stock(p)), COLUMNAS[1][1]),
            e.celda(minimo, COLUMNAS[2][1], "right"),
            e.celda(e.pesos(promedio), COLUMNAS[3][1], "right"),
            e.celda(e.pesos(valor), COLUMNAS[4][1], "right", negrita=True),
        ], abrir, alto_min=dp(56))

    # ---------- movimientos ----------

    def abrir_movimientos(self, p):
        self._producto = p
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6))
        stock = "sin conteo" if p.get("stock") is None else f"{cantidad(p['stock'])} {p.get('unidad_venta') or 'unidad'}"
        caja.add_widget(e.etiqueta(f"Stock {stock} · costo {e.pesos(p['costo'])} · promedio "
                                   f"{e.pesos(P.costo_promedio(p))}", "cuerpo", e.TEXTO))
        caja.add_widget(e.etiqueta("ÚLTIMOS MOVIMIENTOS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        try:
            movs = inv.movimientos(p["id"])
        except (C.ErrorCompra, M.ErrorMerma) as ex:
            movs = []
            caja.add_widget(e.etiqueta(str(ex), "pequeno", e.ROJO))
        self.filas_movimiento = []
        for fecha, tipo, texto, delta, r in movs:
            if delta > 0:
                signo, color = "+" + cantidad(delta), e.VERDE
            elif delta < 0:
                signo, color = "−" + cantidad(-delta), e.ROJO
            else:
                signo, color = "sin efecto", e.GRIS
            detalle = M.fecha_texto(fecha)
            if tipo == "compra" and not r["anulada"]:
                detalle += f" · {e.pesos(Decimal(r['costo_unitario']))} c/u"
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            textos.add_widget(e.celda(texto, negrita=True, color=e.GRIS if delta == 0 else e.TITULO))
            textos.add_widget(e.celda(detalle, estilo="pequeno", color=e.TEXTO_TENUE))
            fila = e.fila_tabla([textos, e.celda(signo, dp(90), "right", negrita=True, color=color)], alto_min=dp(44),
                                relleno=dp(4))
            self.filas_movimiento.append(fila)
            caja.add_widget(fila)
        if not movs:
            caja.add_widget(e.etiqueta("Sin compras ni pérdidas registradas todavía. El stock viene del conteo "
                                       "de la ficha.", "pequeno", e.TEXTO_TENUE))
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(480), max(dp(220), Window.height * 0.5)))
        desplazable.add_widget(caja)
        botones = [MDButton(MDButtonText(text="CERRAR"), style="text", on_release=lambda *_: self.dialog.dismiss())]
        if permisos.puede(permisos.EDITAR, auth.rol_actual):
            botones.insert(0, MDButton(MDButtonText(text="REGISTRAR COMPRA"), style="text",
                                       on_release=lambda *_: self._ir_a_compra(p["id"])))
        self.dialog = MDDialog(MDDialogHeadlineText(text=p["nombre"]), MDDialogContentContainer(desplazable),
                               MDDialogButtonContainer(*botones))
        self.dialog.open()

    def _ir_a_compra(self, producto_id=None):
        if self.dialog is not None:
            self.dialog.dismiss()
        self.manager.current = "compras"
        self.manager.get_screen("compras").abrir_dialogo(producto_id)
