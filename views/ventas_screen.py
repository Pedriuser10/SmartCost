"""Ventas (etapa 11, 2026-12-12): registrar boletas y ver ingresos y utilidad.

La caja arma una venta con productos y preparados (tocar uno lo agrega; − y + cambian la
cantidad). Los precios incluyen IVA; la utilidad se calcula sobre el neto (services/ventas.py).
Registran y anulan solo propietario y administrador; el editor ve la pantalla sin vender.

Del Punto de Venta de Ignacio (integrado el 2026-12-12): escanear un código de barras con un
lector tipo pistola (escribe el código y Enter) agrega el producto; se elige el medio de pago
(efectivo con vuelto, transferencia con los datos del local, tarjeta) y un descuento.
"""
from datetime import date
from decimal import Decimal

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from models import mermas as M, productos as P, ventas as V
from services import auth, perdidas, permisos, tienda_service, ventas
from views import estado, estilo as e
from views.mermas_screen import cantidad

ANCHO_TABLA_COMPLETA = dp(900)
COLUMNAS = [("FECHA", dp(110), "left"), ("DETALLE", None, "left"), ("TOTAL", dp(120), "right"),
            ("UTILIDAD", dp(120), "right")]
NOMBRE_TIPO = {V.PRODUCTO: "Producto", V.PREPARADO: "Preparado"}
OPCIONES_VISIBLES = 6


def _detalle(r):
    partes = [f"{cantidad(l['cantidad'])} × {l['nombre']}" for l in r["lineas"]]
    return ", ".join(partes[:3]) + (f" y {len(partes) - 3} más" if len(partes) > 3 else "")


def _utilidad(r):
    texto = e.pesos(V.dinero(r, "utilidad"))
    return ("≈ " + texto) if r.get("aproximado") else texto


class VentasScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="ventas", md_bg_color=e.FONDO, **kwargs)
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
        textos.add_widget(e.etiqueta("Inicio / Ventas", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Ventas", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Lo que vendes, con IVA incluido, y lo que te deja. Los productos se "
                                     "descuentan del stock.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_vender = e.boton("+ Nueva venta", lambda: self.abrir_caja(), tipo="primario", ancho=dp(200))
        self.btn_vender.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_vender)
        self.contenido.add_widget(self.cabecera)

        self.seg_periodo = e.Segmentado(None, perdidas.PERIODOS, self._cambiar_periodo, activo="mes")
        for b in self.seg_periodo.botones.values():
            b.width = dp(116)
        self.contenido.add_widget(self.seg_periodo)

        self.resumen = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi, self.kpi_detalle = {}, {}
        for clave, titulo in (("total", "Vendido"), ("utilidad", "Utilidad"), ("ventas", "Ventas")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2), pos_hint={"top": 1})
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            detalle = e.etiqueta("", "pequeno", e.TEXTO_TENUE)
            caja.add_widget(valor)
            caja.add_widget(detalle)
            self.kpi[clave], self.kpi_detalle[clave] = valor, detalle
            self.resumen.add_widget(caja)
        self.contenido.add_widget(self.resumen)

        self.panel_top = e.tarjeta(padding=(0, dp(4)))
        self.contenido.add_widget(self.panel_top)

        self.contenido.add_widget(e.etiqueta("BOLETAS", "etiqueta", e.TEXTO_TENUE, negrita=True))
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
            self.registros, self.error = V.listar(*perdidas.periodo(self.periodo, hoy)), None
        except V.ErrorVenta as ex:
            self.registros, self.error = [], str(ex)
        vende = permisos.puede(permisos.VENDER, auth.rol_actual)
        self.btn_vender.disabled = self.error is not None or not vende
        self.btn_vender.opacity = 1 if vende else 0
        r = ventas.resumen(self.registros)
        self.kpi["total"].text = e.pesos(r["total"])
        self.kpi_detalle["total"].text = (f"neto {e.pesos(r['neto'])} · IVA {e.pesos(r['iva'])}" if r["ventas"]
                                          else "sin ventas en el período")
        self.kpi["utilidad"].text = e.pesos(r["utilidad"])
        self.kpi["utilidad"].text_color = e.ROJO if r["utilidad"] < 0 else (e.VERDE if r["utilidad"] > 0 else e.TITULO)
        self.kpi_detalle["utilidad"].text = (f"margen {e.porcentaje(r['margen'])} sobre el neto"
                                             if r["margen"] is not None else "—")
        self.kpi["ventas"].text = str(r["ventas"])
        self.kpi_detalle["ventas"].text = (f"boleta promedio {e.pesos(r['ticket_promedio'])}"
                                           if r["ticket_promedio"] is not None else "—")
        self._pintar_top(r)
        self._pintar_tabla(compacta)

    def _pintar_top(self, r):
        caja = self.panel_top
        caja.clear_widgets()
        caja.add_widget(e.fila_tabla([e.celda("LO QUE MÁS TE DEJA", estilo="etiqueta", color=e.TEXTO_TENUE,
                                              negrita=True)], alto_min=dp(36)))
        filas = []
        for tipo, nombre, cant, total, utilidad, unidad in r["mas_vendidos"]:
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            textos.add_widget(e.celda(nombre, negrita=True))
            textos.add_widget(e.celda(f"{NOMBRE_TIPO[tipo]} · {cantidad(cant)} {unidad} · vendido {e.pesos(total)}",
                                      estilo="pequeno", color=e.TEXTO_TENUE))
            filas.append(e.fila_tabla([textos, e.celda(e.pesos(utilidad), dp(110), "right", negrita=True,
                                                       color=e.VERDE if utilidad >= 0 else e.ROJO)]))
        if not filas:
            filas = [e.fila_tabla([e.celda("Sin ventas en este período.", color=e.TEXTO_TENUE)])]
        for f in filas:
            caja.add_widget(e.separador())
            caja.add_widget(f)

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
            texto = ("Aún no registras ventas." if self.periodo == "todo" else "Sin ventas en este período.")
            self.tabla.add_widget(e.fila_tabla([e.celda(texto, alin="center", color=e.TEXTO_TENUE)], alto_min=dp(64)))
        if any(r.get("aproximado") and not r["anulada"] for r in self.registros):
            self.tabla.add_widget(e.fila_tabla([e.celda(
                "≈ utilidad aproximada: algún preparado tenía unidades sin confirmar.", estilo="pequeno",
                color=e.TEXTO_TENUE)]))

    def _fila(self, r, compacta):
        anulada = r["anulada"]
        color = e.GRIS if anulada else e.TITULO
        cuando = f"{M.fecha_texto(r['fecha'])} {r.get('hora', '')}".strip()
        medio = V.MEDIOS[V.medio(r)]
        total = e.pesos(V.dinero(r, "total"))
        utilidad = "Anulada" if anulada else _utilidad(r)
        color_uti = e.GRIS if anulada else (e.VERDE if V.dinero(r, "utilidad") >= 0 else e.ROJO)
        abrir = lambda r=r: self.abrir_detalle(r)
        if compacta:
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            textos.add_widget(e.celda(total, negrita=True, color=color))
            textos.add_widget(e.celda(_detalle(r), estilo="pequeno", color=e.TEXTO))
            textos.add_widget(e.celda(f"{cuando} · {medio}", estilo="pequeno", color=e.TEXTO_TENUE))
            return e.fila_tabla([textos, e.celda(utilidad, dp(100), "right", negrita=True, color=color_uti)], abrir,
                                relleno=dp(14))
        return e.fila_tabla([
            e.celda(cuando, COLUMNAS[0][1], color=color),
            e.celda(f"{_detalle(r)} · {medio}", color=color),
            e.celda(total, COLUMNAS[2][1], "right", negrita=True, color=color),
            e.celda(utilidad, COLUMNAS[3][1], "right", negrita=True, color=color_uti),
        ], abrir, alto_min=dp(52))

    # ---------- caja: nueva venta ----------

    def abrir_caja(self):
        if not permisos.puede(permisos.VENDER, auth.rol_actual):
            return
        self.carrito = {}       # (tipo, id) → Decimal, en el orden en que se agregan
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        try:
            self._opciones = ventas.opciones()
        except V.ErrorVenta as ex:
            self._opciones = []
            self.lbl_error.text = str(ex)
        self._por_clave = {(o.tipo, o.id): o for o in self._opciones}
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(10), padding=(0, dp(4)))
        self.campo_buscar = MDTextField(MDTextFieldHintText(text="Buscar o escanear código de barras"))
        self.campo_buscar.bind(text=lambda *_: self._pintar_opciones(),
                               on_text_validate=lambda *_: self.escanear(self.campo_buscar.text))
        lista.add_widget(self.campo_buscar)
        self.caja_opciones = MDBoxLayout(orientation="vertical", adaptive_height=True)
        lista.add_widget(self.caja_opciones)
        lista.add_widget(e.etiqueta("EN ESTA VENTA", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.caja_carrito = MDBoxLayout(orientation="vertical", adaptive_height=True)
        lista.add_widget(self.caja_carrito)
        self.lbl_total = e.etiqueta("", "subtitulo", negrita=True)
        self.lbl_desglose = e.etiqueta("", "pequeno", e.TEXTO)
        lista.add_widget(self.lbl_total)
        lista.add_widget(self.lbl_desglose)
        lista.add_widget(e.etiqueta("COBRO", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.medio = V.EFECTIVO
        self.seg_medio = e.Segmentado(None, list(V.MEDIOS.items()), self._elegir_medio, activo=V.EFECTIVO)
        lista.add_widget(self.seg_medio)
        self.campo_descuento = MDTextField(MDTextFieldHintText(text="Descuento en $ (opcional)"))
        self.campo_recibido = MDTextField(MDTextFieldHintText(text="Recibes en efectivo (opcional, para el vuelto)"))
        for campo in (self.campo_descuento, self.campo_recibido):
            campo.bind(text=lambda *_: self._pintar_carrito())
        self.lbl_cobro = e.etiqueta("", "pequeno", e.TEXTO)
        lista.add_widget(self.campo_descuento)
        lista.add_widget(self.campo_recibido)
        lista.add_widget(self.lbl_cobro)
        self.campo_fecha = MDTextField(MDTextFieldHintText(text="Fecha (día-mes-año)"),
                                       text=date.today().strftime("%d-%m-%Y"))
        self.campo_nota = MDTextField(MDTextFieldHintText(text="Nota (opcional)"))
        lista.add_widget(self.campo_fecha)
        lista.add_widget(self.campo_nota)
        lista.add_widget(self.lbl_error)
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(640), max(dp(280), Window.height * 0.62)))
        desplazable.add_widget(lista)
        self.dialog = MDDialog(
            MDDialogHeadlineText(text="Nueva venta"),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: self.dialog.dismiss()),
                MDButton(MDButtonText(text="GUARDAR VENTA"), style="text", on_release=lambda *_: self._guardar()),
            ),
        )
        self._pintar_opciones()
        self._pintar_carrito()
        self.dialog.open()

    def _pintar_opciones(self):
        q = self.campo_buscar.text.strip().lower()
        coinciden = [o for o in self._opciones if q in o.nombre.lower() or (o.codigo and q == o.codigo.lower())]
        self.caja_opciones.clear_widgets()
        self.filas_opcion = []
        for o in coinciden[:OPCIONES_VISIBLES]:
            extra = NOMBRE_TIPO[o.tipo]
            if o.tipo == V.PRODUCTO:
                extra += " · sin conteo" if o.stock is None else f" · stock {cantidad(o.stock)}"
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(1))
            textos.add_widget(e.celda(o.nombre, negrita=True))
            textos.add_widget(e.celda(extra, estilo="pequeno", color=e.TEXTO_TENUE))
            fila = e.fila_tabla([textos, e.celda(e.pesos(o.precio), dp(90), "right")],
                                lambda o=o: self.agregar(o), alto_min=dp(44), relleno=dp(8))
            self.filas_opcion.append((o, fila))
            self.caja_opciones.add_widget(fila)
        restantes = len(coinciden) - OPCIONES_VISIBLES
        if not coinciden:
            texto = f"Sin resultados para «{q}»." if q else "No hay productos ni preparados para vender."
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(texto, color=e.TEXTO_TENUE)], alto_min=dp(40),
                                                       relleno=dp(8)))
        elif restantes > 0:
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(f"y {restantes} más: escribe para buscar",
                                                               estilo="pequeno", color=e.TEXTO_TENUE)],
                                                       alto_min=dp(32), relleno=dp(8)))

    def escanear(self, texto):
        """Enter en el buscador (lo manda el lector): un código exacto agrega el producto y limpia."""
        codigo = "".join(str(texto or "").split())
        if not codigo:
            return False
        o = next((x for x in self._opciones if x.codigo and x.codigo.lower() == codigo.lower()), None)
        if o is None:
            coinciden = [x for x in self._opciones if codigo.lower() in x.nombre.lower()]
            if len(coinciden) == 1:   # Enter con una sola coincidencia por nombre también la agrega
                o = coinciden[0]
        if o is None:
            self.lbl_error.text = f"No hay un producto con el código «{codigo}». Asígnalo en su ficha de Productos."
            return False
        self.agregar(o)
        self.campo_buscar.text = ""
        Clock.schedule_once(lambda *_: setattr(self.campo_buscar, "focus", True), 0)  # listo para el siguiente
        return True

    def _elegir_medio(self, clave):
        self.medio = clave
        self.campo_recibido.disabled = clave != V.EFECTIVO
        self.campo_recibido.opacity = 1 if clave == V.EFECTIVO else 0.4
        self._pintar_carrito()

    def _cobro_texto(self, total):
        """Vuelto en efectivo o datos de la cuenta en transferencia. Lanza ErrorVenta."""
        if self.medio == V.EFECTIVO:
            *_, recibido, vuelto = V.cobro(total, V.EFECTIVO, None, self.campo_recibido.text)
            return f"Vuelto {e.pesos(vuelto)}" if recibido is not None else ""
        if self.medio == V.TRANSFERENCIA:
            filas = tienda_service.datos_transferencia()
            if not filas:
                return "Sin datos de transferencia: anótalos en Ajustes del local."
            return "Transferir a " + " · ".join(f"{t}: {v}" for t, v in filas)
        return "Cobro con tarjeta en tu terminal de pago."

    def agregar(self, opcion, cuanto=1):
        clave = (opcion.tipo, opcion.id)
        nueva = self.carrito.get(clave, Decimal(0)) + Decimal(cuanto)
        if nueva <= 0:
            self.carrito.pop(clave, None)
        else:
            self.carrito[clave] = nueva
        self.lbl_error.text = ""
        self._pintar_carrito()

    def _pintar_carrito(self):
        caja = self.caja_carrito
        caja.clear_widgets()
        self.filas_carrito = []
        if not self.carrito:
            caja.add_widget(e.etiqueta("Toca un producto o preparado de la lista, o escanea su código.", "pequeno",
                                       e.TEXTO_TENUE))
            self.lbl_total.text, self.lbl_desglose.text, self.lbl_cobro.text = "Total $0", "", ""
            return
        pedido = [(t, i, c) for (t, i), c in self.carrito.items()]
        try:
            lineas = ventas.calcular(pedido, self._opciones)
        except V.ErrorVenta as ex:
            self.lbl_error.text = str(ex)
            return
        avisos = []
        for l in lineas:
            o = self._por_clave[(l["tipo"], l["item_id"])]
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(1))
            textos.add_widget(e.celda(l["nombre"], negrita=True))
            textos.add_widget(e.celda(f"{e.pesos(Decimal(l['precio_unitario']))} c/u · {e.pesos(Decimal(l['total']))}",
                                      estilo="pequeno", color=e.TEXTO))
            menos = e.boton("−", lambda o=o: self.agregar(o, -1), tipo="borde", alto=dp(32), ancho=dp(36))
            mas = e.boton("+", lambda o=o: self.agregar(o, 1), tipo="borde", alto=dp(32), ancho=dp(36))
            for b in (menos, mas):
                b.pos_hint = {"center_y": 0.5}
            cant = e.celda(cantidad(l["cantidad"]), dp(36), "center", negrita=True)
            fila = MDBoxLayout(adaptive_height=True, spacing=dp(6), padding=(dp(4), dp(6)))
            fila.add_widget(textos)
            fila.add_widget(menos)
            fila.add_widget(cant)
            fila.add_widget(mas)
            fila.menos, fila.mas = menos, mas
            self.filas_carrito.append(fila)
            caja.add_widget(fila)
            if o.tipo == V.PRODUCTO and o.stock is not None and Decimal(str(o.stock)) - Decimal(l["cantidad"]) < 0:
                avisos.append(f"{o.nombre} quedará con stock {cantidad(Decimal(str(o.stock)) - Decimal(l['cantidad']))}")
            if o.aproximado:
                avisos.append(f"{o.nombre}: costo aproximado (unidades sin confirmar)")
        try:
            t = ventas.totales(lineas, self.campo_descuento.text)
            self.lbl_cobro.text = self._cobro_texto(t["total"])
            self.lbl_cobro.text_color = e.TEXTO
        except V.ErrorVenta as ex:
            t = ventas.totales(lineas)
            self.lbl_cobro.text, self.lbl_cobro.text_color = str(ex), e.ROJO
        self.lbl_total.text = f"Total {e.pesos(t['total'])}"
        partes = [f"IVA incluido {e.pesos(t['iva'])}", f"utilidad {e.pesos(t['utilidad'])}"]
        if t["descuento"]:
            partes.insert(0, f"subtotal {e.pesos(t['subtotal'])} − descuento {e.pesos(t['descuento'])}")
        self.lbl_desglose.text = " · ".join(partes) + ("\n" + "\n".join(avisos) if avisos else "")
        self.lbl_desglose.text_color = e.ROJO if t["utilidad"] < 0 else e.TEXTO

    def _guardar(self):
        try:
            permisos.exigir(permisos.VENDER, auth.rol_actual)
            pedido = [(t, i, c) for (t, i), c in self.carrito.items()]
            recibido = self.campo_recibido.text if self.medio == V.EFECTIVO else None
            ventas.registrar(pedido, self.campo_fecha.text, self.campo_nota.text, usuario=auth.usuario_actual,
                             medio_pago=self.medio, descuento=self.campo_descuento.text, recibido=recibido)
        except (V.ErrorVenta, P.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()

    # ---------- detalle y anulación ----------

    def abrir_detalle(self, r):
        self._detalle_venta = r
        caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6))
        cuando = f"{M.fecha_texto(r['fecha'])} {r.get('hora', '')}".strip()
        quien = f" · {r['usuario']}" if r.get("usuario") else ""
        caja.add_widget(e.etiqueta(cuando + quien, "pequeno", e.TEXTO_TENUE))
        for l in r["lineas"]:
            textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(1))
            textos.add_widget(e.celda(f"{cantidad(l['cantidad'])} × {l['nombre']}", negrita=True))
            textos.add_widget(e.celda(f"{e.pesos(Decimal(l['precio_unitario']))} c/u · costo "
                                      f"{e.pesos(Decimal(l['costo_total']))}" + (" ≈" if l.get("aproximado") else ""),
                                      estilo="pequeno", color=e.TEXTO_TENUE))
            caja.add_widget(e.fila_tabla([textos, e.celda(e.pesos(Decimal(l["total"])), dp(96), "right")],
                                         alto_min=dp(40), relleno=dp(4)))
        caja.add_widget(e.separador())
        montos = [("Total (con IVA)", V.dinero(r, "total")), ("IVA", V.dinero(r, "iva")), ("Neto", V.dinero(r, "neto")),
                  ("Costo", V.dinero(r, "costo")), ("Utilidad", V.dinero(r, "utilidad"))]
        if V.descuento(r):
            montos[:0] = [("Subtotal", V.subtotal(r)), ("Descuento", -V.descuento(r))]
        for etiqueta, monto in montos:
            caja.add_widget(e.fila_tabla([e.celda(etiqueta, color=e.TEXTO),
                                          e.celda(e.pesos(monto), dp(110), "right",
                                                  negrita=etiqueta in ("Total (con IVA)", "Utilidad"))],
                                         alto_min=dp(30), relleno=dp(4)))
        pago = f"Pago: {V.MEDIOS[V.medio(r)]}"
        if r.get("recibido") is not None:
            pago += f" · recibido {e.pesos(V.dinero(r, 'recibido'))} · vuelto {e.pesos(V.dinero(r, 'vuelto'))}"
        caja.add_widget(e.etiqueta(pago, "pequeno", e.TEXTO))
        if r.get("nota"):
            caja.add_widget(e.etiqueta(f"Nota: {r['nota']}", "pequeno", e.TEXTO))
        if r["anulada"]:
            por = f" por {r['anulada_por']}" if r.get("anulada_por") else ""
            caja.add_widget(e.etiqueta(f"Anulada{por}: no cuenta en los totales y devolvió el stock.", "pequeno",
                                       e.ROJO))
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        caja.add_widget(self.lbl_error)
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(520), max(dp(240), Window.height * 0.55)))
        desplazable.add_widget(caja)
        botones = [MDButton(MDButtonText(text="CERRAR"), style="text", on_release=lambda *_: self.dialog.dismiss())]
        if not r["anulada"] and permisos.puede(permisos.VENDER, auth.rol_actual):
            botones.insert(0, MDButton(MDButtonText(text="ANULAR"), style="text",
                                       on_release=lambda *_: self._confirmar_anular(r)))
        self.dialog = MDDialog(MDDialogHeadlineText(text="Venta"), MDDialogContentContainer(desplazable),
                               MDDialogButtonContainer(*botones))
        self.dialog.open()

    def _confirmar_anular(self, r):
        def aceptar(*_):
            confirmacion.dismiss()
            self._anular(r)

        texto = (f"¿Anular la venta de {e.pesos(V.dinero(r, 'total'))} del {M.fecha_texto(r['fecha'])}? Los "
                 "productos vuelven al stock y deja de contar en los totales. Quedará en el historial como anulada.")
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
            permisos.exigir(permisos.VENDER, auth.rol_actual)
            ventas.anular(r["id"], usuario=auth.usuario_actual)
        except (V.ErrorVenta, P.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()
