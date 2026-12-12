"""Compras (etapa 10, 2026-12-12): lo que se compra para revender.

Cada compra suma al stock del producto y su costo pasa a ser el de la última compra; el
promedio se lleva para valorizar el inventario (services/inventario_productos.py). Una
compra no se edita: se anula (solo propietario y administrador) y se registra de nuevo.
Sigue el diseño de Mermas y pérdidas: período, indicadores, tabla y un diálogo.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from kivy.core.window import Window
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from models import compras as C, mermas as M, productos as P
from services import auth, inventario_productos as inv, perdidas, permisos
from views import estado, estilo as e
from views.mermas_screen import cantidad

ANCHO_TABLA_COMPLETA = dp(900)
COLUMNAS = [("FECHA", dp(96), "left"), ("PRODUCTO", None, "left"), ("CANTIDAD", dp(110), "right"),
            ("COSTO C/U", dp(110), "right"), ("TOTAL", dp(120), "right")]
OPCIONES_VISIBLES = 6


def _stock(p):
    return "sin conteo" if p.get("stock") is None else f"stock {cantidad(p['stock'])}"


class ComprasScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="compras", md_bg_color=e.FONDO, **kwargs)
        self.periodo = "mes"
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
        textos.add_widget(e.etiqueta("Inicio / Compras", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Compras", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Lo que compras para revender. Cada compra suma al stock y el costo del "
                                     "producto pasa a ser el de la última compra.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_agregar = e.boton("+ Registrar compra", lambda: self.abrir_dialogo(), tipo="primario", ancho=dp(200))
        self.btn_agregar.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_agregar)
        self.contenido.add_widget(self.cabecera)

        self.seg_periodo = e.Segmentado(None, perdidas.PERIODOS, self._cambiar_periodo, activo="mes")
        for b in self.seg_periodo.botones.values():
            b.width = dp(116)
        self.contenido.add_widget(self.seg_periodo)

        self.resumen = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi = {}
        for clave, titulo in (("gastado", "Total comprado"), ("compras", "Compras"), ("proveedor", "Proveedor principal")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2), pos_hint={"top": 1})
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            caja.add_widget(valor)
            self.kpi[clave] = valor
            self.resumen.add_widget(caja)
        self.contenido.add_widget(self.resumen)

        self.contenido.add_widget(e.etiqueta("REGISTROS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)
        self.bind(width=self._acomodar)

    # ---------- diseño ----------

    def _acomodar(self, *args):
        ancho = self.width
        self.cabecera.orientation = "horizontal" if ancho >= dp(760) else "vertical"
        self.resumen.orientation = "horizontal" if ancho >= dp(330) else "vertical"
        self.resumen.spacing = dp(12) if ancho >= dp(560) else dp(8)
        # en el teléfono un nombre de proveedor largo se partía a media palabra: letra más chica
        self.kpi["proveedor"].role = "large" if ancho >= dp(760) else "small"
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

    def _cambiar_periodo(self, clave):
        self.periodo = clave
        self.refrescar(forzar=False)

    def refrescar(self, forzar=True):
        compacta = self.width < ANCHO_TABLA_COMPLETA
        hoy = date.today()
        if forzar:
            self._dibujada.olvidar()
        if self._dibujada.igual(compacta, self.periodo, hoy) and not forzar:
            return
        try:
            self.registros, self.error = C.listar(*perdidas.periodo(self.periodo, hoy)), None
        except C.ErrorCompra as ex:
            self.registros, self.error = [], str(ex)
        self.btn_agregar.disabled = self.error is not None
        vigentes = [r for r in self.registros if not r["anulada"]]
        self.kpi["gastado"].text = e.pesos(inv.gastado(vigentes))
        self.kpi["compras"].text = str(len(vigentes))
        por_proveedor = defaultdict(Decimal)
        for r in vigentes:
            if r.get("proveedor"):
                por_proveedor[r["proveedor"]] += C.total(r)
        self.kpi["proveedor"].text = (max(por_proveedor.items(), key=lambda t: (t[1], t[0]))[0]
                                      if por_proveedor else "—")
        self._pintar_tabla(compacta)

    def _pintar_tabla(self, compacta):
        self.tabla.clear_widgets()
        self.filas = []
        if self.error:
            self.tabla.add_widget(e.fila_tabla([e.celda(self.error, alin="center", color=e.ROJO)], alto_min=dp(64)))
            return
        if not compacta:
            self.tabla.add_widget(e.encabezado_tabla(COLUMNAS))
        for r in self.registros:
            fila = self._fila(r, compacta)
            self.filas.append(fila)
            self.tabla.add_widget(fila)
        if not self.registros:
            texto = ("Aún no registras compras. Toca «Registrar compra» cuando repongas un producto."
                     if self.periodo == "todo" else "Sin compras registradas en este período.")
            self.tabla.add_widget(e.fila_tabla([e.celda(texto, alin="center", color=e.TEXTO_TENUE)], alto_min=dp(64)))

    def _fila(self, r, compacta):
        que = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        color = e.GRIS if r["anulada"] else e.TITULO
        que.add_widget(e.celda(r["nombre"], negrita=True, color=color))
        detalle = " · ".join(x for x in (r.get("proveedor"), r.get("nota")) if x)
        cant = f"{cantidad(r['cantidad'])} {r['unidad']}"
        total = "Anulada" if r["anulada"] else e.pesos(C.total(r))
        abrir = lambda r=r: self.abrir_detalle(r)
        if compacta:
            que.add_widget(e.celda(f"{M.fecha_texto(r['fecha'])} · {cant} · {e.pesos(Decimal(r['costo_unitario']))} c/u",
                                   estilo="pequeno", color=e.TEXTO))
            if detalle:
                que.add_widget(e.celda(detalle, estilo="pequeno", color=e.TEXTO_TENUE))
            return e.fila_tabla([que, e.celda(total, dp(96), "right", negrita=True, color=color)], abrir,
                                relleno=dp(14))
        que.add_widget(e.celda(detalle or "Sin proveedor", estilo="pequeno", color=e.TEXTO_TENUE))
        return e.fila_tabla([
            e.celda(M.fecha_texto(r["fecha"]), COLUMNAS[0][1], color=color),
            que,
            e.celda(cant, COLUMNAS[2][1], "right", color=color),
            e.celda(e.pesos(Decimal(r["costo_unitario"])), COLUMNAS[3][1], "right", color=color),
            e.celda(total, COLUMNAS[4][1], "right", negrita=True, color=color),
        ], abrir, alto_min=dp(56))

    # ---------- registrar ----------

    def _campo(self, pista, valor=""):
        campo = MDTextField(MDTextFieldHintText(text=pista), text=valor)
        campo.bind(text=lambda *_: self._vista_previa())
        return campo

    def abrir_dialogo(self, producto_id=None):
        """Registrar una compra; con producto_id llega ya elegido (desde Inventario)."""
        if not permisos.puede(permisos.EDITAR, auth.rol_actual):
            return
        self._elegido = None
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        self.lbl_previa = e.etiqueta("", "pequeno", e.TEXTO)
        try:
            self._productos = P.listar()
        except P.ErrorProducto as ex:
            self._productos = []
            self.lbl_error.text = str(ex)
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12), padding=(0, dp(4)))
        self.campo_buscar = MDTextField(MDTextFieldHintText(text="Buscar el producto"))
        self.campo_buscar.bind(text=lambda *_: self._pintar_opciones())
        lista.add_widget(self.campo_buscar)
        self.caja_opciones = MDBoxLayout(orientation="vertical", adaptive_height=True)
        lista.add_widget(self.caja_opciones)
        self.lbl_elegido = e.etiqueta("Elige el producto que compraste.", "pequeno", e.TEXTO_TENUE)
        lista.add_widget(self.lbl_elegido)
        self.campos = {
            "cantidad": self._campo("Cantidad comprada"),
            "total": self._campo("Total pagado"),
            "fecha": self._campo("Fecha (día-mes-año)", date.today().strftime("%d-%m-%Y")),
            "proveedor": self._campo("Proveedor (opcional)"),
            "nota": self._campo("Nota (opcional): factura, boleta…"),
        }
        lista.add_widget(self.campos["cantidad"])
        lista.add_widget(self.campos["total"])
        lista.add_widget(self.lbl_previa)
        lista.add_widget(self.campos["fecha"])
        lista.add_widget(self.campos["proveedor"])
        lista.add_widget(self.campos["nota"])
        lista.add_widget(self.lbl_error)
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(600), max(dp(260), Window.height * 0.6)))
        desplazable.add_widget(lista)
        self.dialog = MDDialog(
            MDDialogHeadlineText(text="Registrar compra"),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: self.dialog.dismiss()),
                MDButton(MDButtonText(text="GUARDAR"), style="text", on_release=lambda *_: self._guardar()),
            ),
        )
        elegido = next((p for p in self._productos if p["id"] == producto_id), None)
        if elegido:
            self._elegir(elegido)
        else:
            self._pintar_opciones()
        self.dialog.open()

    def _pintar_opciones(self):
        q = self.campo_buscar.text.strip().lower()
        coinciden = [p for p in self._productos if q in p["nombre"].lower()]
        self.caja_opciones.clear_widgets()
        self.filas_opcion = []
        for p in coinciden[:OPCIONES_VISIBLES]:
            marcado = self._elegido is not None and p["id"] == self._elegido["id"]
            fila = e.fila_tabla([e.celda(p["nombre"], negrita=marcado),
                                 e.celda(f"{_stock(p)} · {e.pesos(p['costo'])}", dp(160), "right", "pequeno", e.TEXTO)],
                                lambda p=p: self._elegir(p), alto_min=dp(40), relleno=dp(8))
            if marcado:
                fila.md_bg_color = fila._base = e.ACENTO_FONDO
            self.filas_opcion.append((p, fila))
            self.caja_opciones.add_widget(fila)
        restantes = len(coinciden) - OPCIONES_VISIBLES
        if not coinciden:
            texto = f"Sin resultados para «{q}»." if q else "No hay productos: agrégalos en Productos."
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(texto, color=e.TEXTO_TENUE)], alto_min=dp(40),
                                                       relleno=dp(8)))
        elif restantes > 0:
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(f"y {restantes} más: escribe para buscar",
                                                               estilo="pequeno", color=e.TEXTO_TENUE)],
                                                       alto_min=dp(32), relleno=dp(8)))
        self._vista_previa()

    def _elegir(self, producto):
        self._elegido = producto
        self.lbl_elegido.text = (f"Elegiste: {producto['nombre']} ({_stock(producto)}, costo actual "
                                 f"{e.pesos(producto['costo'])} por {producto.get('unidad_venta') or 'unidad'})")
        self._pintar_opciones()

    def _vista_previa(self):
        if not hasattr(self, "campos") or self._elegido is None:
            if hasattr(self, "lbl_previa"):
                self.lbl_previa.text = ""
            return
        p = self._elegido
        previa = inv.vista_previa(p, self.campos["cantidad"].text, self.campos["total"].text)
        if previa is None:
            self.lbl_previa.text = ""
            return
        unitario, margen = previa
        try:
            cant = M.leer_cantidad(self.campos["cantidad"].text)
        except M.ErrorMerma:
            return
        stock = "empieza en " + cantidad(cant) if p.get("stock") is None else \
            f"{cantidad(p['stock'])} → {cantidad(Decimal(str(p['stock'])) + cant)}"
        self.lbl_previa.text = (f"Costo por {p.get('unidad_venta') or 'unidad'}: {e.pesos(unitario)} · margen "
                                f"{e.porcentaje(P.margen(p))} → {e.porcentaje(margen)} · stock {stock}")
        self.lbl_previa.text_color = e.TONO[e.tono_margen(margen)][1]

    def _guardar(self):
        c = self.campos
        try:
            permisos.exigir(permisos.EDITAR, auth.rol_actual)
            if self._elegido is None:
                raise C.ErrorCompra("Elige el producto que compraste.")
            inv.registrar_compra(self._elegido["id"], c["cantidad"].text, c["total"].text, c["fecha"].text,
                                 c["proveedor"].text, c["nota"].text, usuario=auth.usuario_actual)
        except (C.ErrorCompra, P.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()

    # ---------- detalle y anulación ----------

    def abrir_detalle(self, r):
        self._detalle = r
        lineas = [
            (r["nombre"], "subtitulo", e.TITULO, True),
            (f"{M.fecha_texto(r['fecha'])} · {cantidad(r['cantidad'])} {r['unidad']} · total {e.pesos(C.total(r))} "
             f"· {e.pesos(Decimal(r['costo_unitario']))} c/u", "cuerpo", e.TEXTO, False),
        ]
        if r.get("proveedor"):
            lineas.append((f"Proveedor: {r['proveedor']}", "pequeno", e.TEXTO, False))
        if r.get("nota"):
            lineas.append((f"Nota: {r['nota']}", "pequeno", e.TEXTO, False))
        if r.get("usuario"):
            lineas.append((f"Registrada por {r['usuario']}", "pequeno", e.TEXTO_TENUE, False))
        if r["anulada"]:
            quien = f" por {r['anulada_por']}" if r.get("anulada_por") else ""
            lineas.append((f"Anulada{quien}: ya no cuenta en el stock ni en el costo.", "pequeno", e.ROJO, False))
        elif not r.get("cambia_costo"):
            lineas.append(("No cambió el costo: tenía fecha anterior a la del costo vigente.", "pequeno",
                           e.TEXTO_TENUE, False))
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(8))
        for texto, estilo_txt, color, negrita in lineas:
            caja.add_widget(e.etiqueta(texto, estilo_txt, color, negrita=negrita))
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        caja.add_widget(self.lbl_error)
        botones = [MDButton(MDButtonText(text="CERRAR"), style="text", on_release=lambda *_: self.dialog.dismiss())]
        if not r["anulada"] and permisos.puede(permisos.ELIMINAR, auth.rol_actual):  # el editor registra, no anula
            botones.insert(0, MDButton(MDButtonText(text="ANULAR"), style="text",
                                       on_release=lambda *_: self._confirmar_anular(r)))
        self.dialog = MDDialog(MDDialogHeadlineText(text="Compra"), MDDialogContentContainer(caja),
                               MDDialogButtonContainer(*botones))
        self.dialog.open()

    def _confirmar_anular(self, r):
        def aceptar(*_):
            confirmacion.dismiss()
            self._anular(r)

        texto = (f"¿Anular la compra de {cantidad(r['cantidad'])} {r['unidad']} de «{r['nombre']}» del "
                 f"{M.fecha_texto(r['fecha'])}? Se descuenta del stock y el costo vuelve al de antes. "
                 "Quedará en el historial como anulada.")
        confirmacion = MDDialog(
            MDDialogHeadlineText(text="Confirmar"),
            MDDialogContentContainer(MDLabel(text=texto, adaptive_height=True)),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: confirmacion.dismiss()),
                MDButton(MDButtonText(text="ANULAR"), style="text", on_release=aceptar),
            ),
        )
        confirmacion.open()

    def _anular(self, r):
        try:
            permisos.exigir(permisos.ELIMINAR, auth.rol_actual)
            inv.anular_compra(r["id"], usuario=auth.usuario_actual)
        except (C.ErrorCompra, P.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()
