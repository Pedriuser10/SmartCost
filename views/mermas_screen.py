"""Mermas y pérdidas (etapa 7): registrar lo que se pierde fuera de las recetas y ver cuánto cuesta.

Los datos van en datos/mermas.json (models/mermas.py); el costo lo calcula services/perdidas.py
con lo que ya calcula la app. Desde la etapa 10 la pérdida de un producto descuenta su stock
(services/perdidas.py); no toca app.json. Sigue el diseño de
Productos: indicadores, tabla en el escritorio, tarjetas en el teléfono y un diálogo.
"""
from datetime import date
from decimal import Decimal

from kivy.core.window import Window
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from models import mermas as M
from models import productos
from services import auth, perdidas, permisos
from views import estado, estilo as e

ANCHO_TABLA_COMPLETA = dp(900)
COLUMNAS = [("FECHA", dp(96), "left"), ("QUÉ SE PERDIÓ", None, "left"), ("CANTIDAD", dp(110), "right"),
            ("MOTIVO", dp(180), "left"), ("COSTO", dp(110), "right")]
TIPOS = [(M.PRODUCTO, "Producto"), (M.PREPARADO, "Preparado"), (M.INGREDIENTE, "Ingrediente")]
NOMBRE_TIPO = dict(TIPOS)
OPCIONES_VISIBLES = 6


def cantidad(valor):
    """Decimal o texto → '3', '1,5', '1.250'."""
    d = Decimal(str(valor)).normalize()
    entero, _, dec = format(d, "f").partition(".")
    entero = f"{int(entero):,}".replace(",", ".") if entero.lstrip("-").isdigit() else entero
    return entero + ("," + dec if dec else "")


def _costo(r):
    texto = e.pesos(M.costo_total(r))
    return ("≈ " + texto) if r.get("aproximado") else texto


class MermasScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="mermas", md_bg_color=e.FONDO, **kwargs)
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
        textos.add_widget(e.etiqueta("Inicio / Mermas y pérdidas", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Mermas y pérdidas", "titulo", negrita=True))
        textos.add_widget(e.etiqueta("Lo que se pierde fuera de las recetas: vencidos, rotos, devueltos, consumo "
                                     "interno. Los productos perdidos se descuentan del stock.", "cuerpo", e.TEXTO))
        self.cabecera.add_widget(textos)
        self.btn_agregar = e.boton("+ Registrar pérdida", lambda: self.abrir_dialogo(), tipo="primario", ancho=dp(200))
        self.btn_agregar.pos_hint = {"center_y": 0.5}
        self.cabecera.add_widget(self.btn_agregar)
        self.contenido.add_widget(self.cabecera)

        self.seg_periodo = e.Segmentado(None, perdidas.PERIODOS, self._cambiar_periodo, activo="mes")
        for b in self.seg_periodo.botones.values():
            b.width = dp(116)
        self.contenido.add_widget(self.seg_periodo)

        self.resumen = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.kpi = {}
        for clave, titulo in (("total", "Total perdido"), ("registros", "Registros"),
                              ("motivo", "Motivo principal")):
            caja = e.tarjeta(padding=(dp(14), dp(10)), spacing=dp(2), pos_hint={"top": 1})
            caja.add_widget(e.etiqueta(titulo, "pequeno", e.TEXTO_TENUE))
            valor = e.etiqueta("—", "grande", e.TITULO, negrita=True)
            caja.add_widget(valor)
            self.kpi[clave] = valor
            self.resumen.add_widget(caja)
        self.contenido.add_widget(self.resumen)

        self.paneles = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        self.panel_motivos = e.tarjeta(padding=(0, dp(4)), pos_hint={"top": 1})
        self.panel_items = e.tarjeta(padding=(0, dp(4)), pos_hint={"top": 1})
        self.paneles.add_widget(self.panel_motivos)
        self.paneles.add_widget(self.panel_items)
        self.contenido.add_widget(self.paneles)

        self.contenido.add_widget(e.etiqueta("REGISTROS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.tabla = e.tarjeta(padding=0)
        self.contenido.add_widget(self.tabla)
        self.bind(width=self._acomodar)

    # ---------- diseño ----------

    def _acomodar(self, *args):
        ancho = self.width
        self.cabecera.orientation = "horizontal" if ancho >= dp(760) else "vertical"
        self.paneles.orientation = "horizontal" if ancho >= dp(900) else "vertical"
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
            self.registros, self.error = M.listar(*perdidas.periodo(self.periodo, hoy)), None
        except M.ErrorMerma as ex:
            self.registros, self.error = [], str(ex)
        self.btn_agregar.disabled = self.error is not None
        r = perdidas.resumen(self.registros)
        self.kpi["total"].text = e.pesos(r["total"])
        self.kpi["total"].text_color = e.ROJO if r["total"] > 0 else e.TITULO
        self.kpi["registros"].text = str(r["registros"])
        self.kpi["motivo"].text = M.MOTIVOS[r["por_motivo"][0][0]] if r["por_motivo"] else "—"
        self._pintar_motivos(r)
        self._pintar_items(r)
        self._pintar_tabla(compacta)

    def _panel(self, caja, titulo, filas, vacio):
        caja.clear_widgets()
        caja.add_widget(e.fila_tabla([e.celda(titulo, estilo="etiqueta", color=e.TEXTO_TENUE, negrita=True)],
                                     alto_min=dp(36)))
        if not filas:
            filas = [e.fila_tabla([e.celda(vacio, color=e.TEXTO_TENUE)])]
        for f in filas:
            caja.add_widget(e.separador())
            caja.add_widget(f)

    def _pintar_motivos(self, r):
        total = r["total"]
        filas = [e.fila_tabla([
            e.celda(M.MOTIVOS[motivo]),
            e.celda(e.pesos(monto), dp(96), "right", negrita=True),
            e.celda(e.porcentaje(monto / total * 100, 0) if total else "—", dp(56), "right", color=e.TEXTO_TENUE),
        ]) for motivo, monto in r["por_motivo"]]
        self._panel(self.panel_motivos, "POR MOTIVO", filas, "Sin pérdidas en este período.")

    def _pintar_items(self, r):
        filas = []
        for tipo, nombre, monto, cant in r["mas_perdido"]:
            caja = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
            caja.add_widget(e.celda(nombre, negrita=True))
            caja.add_widget(e.celda(f"{NOMBRE_TIPO[tipo]} · {cantidad(cant)} en total", estilo="pequeno",
                                    color=e.TEXTO_TENUE))
            filas.append(e.fila_tabla([caja, e.celda(e.pesos(monto), dp(96), "right", negrita=True)]))
        self._panel(self.panel_items, "LO QUE MÁS SE PIERDE", filas, "Nada por ahora.")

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
            texto = ("Aún no registras pérdidas. Toca «Registrar pérdida» cuando algo se venza, se rompa o se devuelva."
                     if self.periodo == "todo" else "Sin pérdidas registradas en este período.")
            self.tabla.add_widget(e.fila_tabla([e.celda(texto, alin="center", color=e.TEXTO_TENUE)], alto_min=dp(64)))
        if any(r.get("aproximado") for r in self.registros):
            self.tabla.add_widget(e.fila_tabla([e.celda(
                "≈ costo aproximado: el preparado tenía unidades sin confirmar al registrarlo.", estilo="pequeno",
                color=e.TEXTO_TENUE)]))

    def _fila(self, r, compacta):
        que = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(2))
        que.add_widget(e.celda(r["nombre"], negrita=True))
        detalle = NOMBRE_TIPO[r["tipo"]] + (f" · {r['nota']}" if r.get("nota") else "")
        cant = f"{cantidad(r['cantidad'])} {r['unidad']}".strip()
        abrir = lambda r=r: self.abrir_dialogo(r)
        if compacta:
            que.add_widget(e.celda(f"{M.fecha_texto(r['fecha'])} · {M.MOTIVOS[r['motivo']]} · {cant}",
                                   estilo="pequeno", color=e.TEXTO))
            if r.get("nota"):
                que.add_widget(e.celda(r["nota"], estilo="pequeno", color=e.TEXTO_TENUE))
            return e.fila_tabla([que, e.celda(_costo(r), dp(96), "right", negrita=True, color=e.ROJO)], abrir,
                                relleno=dp(14))
        que.add_widget(e.celda(detalle, estilo="pequeno", color=e.TEXTO_TENUE))
        return e.fila_tabla([
            e.celda(M.fecha_texto(r["fecha"]), COLUMNAS[0][1]),
            que,
            e.celda(cant, COLUMNAS[2][1], "right"),
            e.celda(M.MOTIVOS[r["motivo"]], COLUMNAS[3][1]),
            e.celda(_costo(r), COLUMNAS[4][1], "right", negrita=True, color=e.ROJO),
        ], abrir, alto_min=dp(56))

    # ---------- diálogo ----------

    def _campo(self, pista, valor=""):
        campo = MDTextField(MDTextFieldHintText(text=pista), text=valor)
        campo.bind(text=lambda *_: self._vista_previa())
        return campo

    def abrir_dialogo(self, registro=None):
        """Sin registro: registrar una pérdida nueva. Con registro: corregirla o eliminarla."""
        self._editando = registro
        self._elegida = None
        self._motivo = registro["motivo"] if registro else None
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)
        self.lbl_previa = e.etiqueta("", "pequeno", e.TEXTO)
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12), padding=(0, dp(4)))

        if registro is None:
            self._tipo = M.PRODUCTO
            self.seg_tipo = e.Segmentado(None, TIPOS, self._cambiar_tipo, activo=M.PRODUCTO)
            for b in self.seg_tipo.botones.values():
                b.width = dp(100)
            lista.add_widget(self.seg_tipo)
            self.campo_buscar = MDTextField(MDTextFieldHintText(text="Buscar qué se perdió"))
            self.campo_buscar.bind(text=lambda *_: self._pintar_opciones())
            lista.add_widget(self.campo_buscar)
            self.caja_opciones = MDBoxLayout(orientation="vertical", adaptive_height=True)
            lista.add_widget(self.caja_opciones)
            self.lbl_elegida = e.etiqueta("Elige qué se perdió.", "pequeno", e.TEXTO_TENUE)
            lista.add_widget(self.lbl_elegida)
        else:
            lista.add_widget(e.etiqueta(registro["nombre"], "subtitulo", negrita=True))
            lista.add_widget(e.etiqueta(
                f"{NOMBRE_TIPO[registro['tipo']]} · costo guardado {e.pesos(Decimal(registro['costo_unitario']))} "
                f"por {registro['unidad'] or 'unidad'}", "pequeno", e.TEXTO))

        self.campos = {
            "cantidad": self._campo("Cantidad", cantidad(registro["cantidad"]).replace(".", "") if registro else ""),
            "fecha": self._campo("Fecha (día-mes-año)",
                                 M.fecha_texto(registro["fecha"]) if registro else date.today().strftime("%d-%m-%Y")),
            "nota": self._campo("Nota (opcional)", registro.get("nota", "") if registro else ""),
        }
        lista.add_widget(self.campos["cantidad"])
        lista.add_widget(self.lbl_previa)
        lista.add_widget(e.etiqueta("Motivo", "pequeno", e.TEXTO_TENUE))
        self.botones_motivo = {}
        rejilla = MDGridLayout(cols=2, spacing=dp(8), adaptive_height=True)
        for clave, texto in M.MOTIVOS.items():
            b = e.boton(texto, lambda c=clave: self._elegir_motivo(c), tipo="borde", alto=dp(34))
            self.botones_motivo[clave] = b
            rejilla.add_widget(b)
        lista.add_widget(rejilla)
        lista.add_widget(self.campos["fecha"])
        lista.add_widget(self.campos["nota"])
        lista.add_widget(self.lbl_error)
        desplazable = MDScrollView(do_scroll_x=False, size_hint_y=None,
                                   height=min(dp(600), max(dp(260), Window.height * 0.6)))
        desplazable.add_widget(lista)

        botones = [MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: self.dialog.dismiss()),
                   MDButton(MDButtonText(text="GUARDAR"), style="text", on_release=lambda *_: self._guardar())]
        if registro and permisos.puede(permisos.ELIMINAR, auth.rol_actual):  # el editor registra, no elimina
            botones.insert(0, MDButton(MDButtonText(text="ELIMINAR"), style="text",
                                       on_release=lambda *_: self._confirmar_eliminar(registro)))
        self.dialog = MDDialog(
            MDDialogHeadlineText(text="Corregir pérdida" if registro else "Registrar pérdida"),
            MDDialogContentContainer(desplazable),
            MDDialogButtonContainer(*botones),
        )
        if registro is None:
            self._cambiar_tipo(M.PRODUCTO)
        self._elegir_motivo(self._motivo)
        self.dialog.open()

    def _cambiar_tipo(self, tipo):
        self._tipo = tipo
        self._elegida = None
        try:
            self._opciones = perdidas.opciones(tipo)
            self.lbl_error.text = ""
        except (productos.ErrorProducto, M.ErrorMerma) as ex:
            self._opciones = []
            self.lbl_error.text = str(ex)
        self._pintar_opciones()

    def _pintar_opciones(self):
        q = self.campo_buscar.text.strip().lower()
        coinciden = [o for o in self._opciones if q in o.nombre.lower()]
        self.caja_opciones.clear_widgets()
        self.filas_opcion = []
        for o in coinciden[:OPCIONES_VISIBLES]:
            if o.disponible:
                detalle = f"{e.pesos(o.costo_unitario)} por {o.unidad}" + (" · aprox." if o.aproximado else "")
            else:
                detalle = o.bloqueo
            color = e.TITULO if o.disponible else e.GRIS
            fila = e.fila_tabla([e.celda(o.nombre, color=color, negrita=o is self._elegida),
                                 e.celda(detalle, dp(150), "right", "pequeno", e.TEXTO if o.disponible else e.GRIS)],
                                (lambda o=o: self._elegir(o)) if o.disponible else None, alto_min=dp(40), relleno=dp(8))
            if o is self._elegida:
                fila.md_bg_color = fila._base = e.ACENTO_FONDO
            self.filas_opcion.append((o, fila))
            self.caja_opciones.add_widget(fila)
        restantes = len(coinciden) - OPCIONES_VISIBLES
        if not coinciden:
            vacio = {M.PRODUCTO: "No hay productos.", M.PREPARADO: "No hay preparados.",
                     M.INGREDIENTE: "No hay ingredientes."}[self._tipo]
            texto = f"Sin resultados para «{q}»." if q else vacio
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(texto, color=e.TEXTO_TENUE)], alto_min=dp(40),
                                                       relleno=dp(8)))
        elif restantes > 0:
            self.caja_opciones.add_widget(e.fila_tabla([e.celda(f"y {restantes} más: escribe para buscar",
                                                               estilo="pequeno", color=e.TEXTO_TENUE)],
                                                       alto_min=dp(32), relleno=dp(8)))
        self._vista_previa()

    def _elegir(self, opcion):
        self._elegida = opcion
        self.lbl_elegida.text = f"Elegiste: {opcion.nombre}"
        self._pintar_opciones()

    def _elegir_motivo(self, clave):
        self._motivo = clave
        for c, b in self.botones_motivo.items():
            e.estilo_boton(b, "oscuro" if c == clave else "borde")
        self._vista_previa()

    def _unitario(self):
        if self._editando:
            return Decimal(self._editando["costo_unitario"]), self._editando.get("aproximado"), self._editando["unidad"]
        if self._elegida:
            return self._elegida.costo_unitario, self._elegida.aproximado, self._elegida.unidad
        return None, False, ""

    def _vista_previa(self):
        if not hasattr(self, "campos"):
            return
        unitario, aproximado, unidad = self._unitario()
        try:
            cant = M.leer_cantidad(self.campos["cantidad"].text)
        except M.ErrorMerma:
            cant = None
        if unitario is None or cant is None:
            self.lbl_previa.text = ""
            return
        texto = f"Costo de la pérdida: {e.pesos(unitario * cant)} ({cantidad(cant)} {unidad})".replace(" )", ")")
        if aproximado:
            texto += " · aproximado: tiene unidades sin confirmar"
        self.lbl_previa.text = texto

    def _guardar(self):
        c = self.campos
        try:
            permisos.exigir(permisos.EDITAR, auth.rol_actual)
            if self._editando:
                perdidas.corregir(self._editando["id"], c["cantidad"].text, self._motivo, c["fecha"].text, c["nota"].text)
            else:
                if self._elegida is None:
                    raise M.ErrorMerma("Elige qué se perdió.")
                perdidas.registrar(self._tipo, self._elegida.id, c["cantidad"].text, self._motivo, c["fecha"].text,
                                   c["nota"].text)
        except (M.ErrorMerma, productos.ErrorProducto, permisos.SinPermiso) as ex:
            self.lbl_error.text = str(ex)
            return
        self.dialog.dismiss()
        self.refrescar()

    def _confirmar_eliminar(self, r):
        def aceptar(*_):
            confirmacion.dismiss()
            try:
                permisos.exigir(permisos.ELIMINAR, auth.rol_actual)
                perdidas.eliminar(r["id"])
            except (M.ErrorMerma, permisos.SinPermiso) as ex:
                self.lbl_error.text = str(ex)
                return
            self.dialog.dismiss()
            self.refrescar()

        texto = f"¿Eliminar la pérdida de «{r['nombre']}» del {M.fecha_texto(r['fecha'])}?"
        confirmacion = MDDialog(
            MDDialogHeadlineText(text="Confirmar"),
            MDDialogContentContainer(MDLabel(text=texto, adaptive_height=True)),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: confirmacion.dismiss()),
                MDButton(MDButtonText(text="ELIMINAR"), style="text", on_release=aceptar),
            ),
        )
        confirmacion.open()

