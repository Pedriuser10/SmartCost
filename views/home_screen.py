"""Inicio: saludo, aviso de unidades por confirmar, indicadores combinados, alertas, accesos
rápidos y herramientas (etapa 5; base del prototipo del 2026-11-27)."""
from datetime import date

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.card import MDCard
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDIcon
from kivymd.uix.progressindicator import MDLinearProgressIndicator
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView

from models import confirmaciones, mermas, storage, ventas as ventas_mod
from services import auth, inicio, perdidas, permisos, rentabilidad as R, ventas as ventas_srv
from views import estilo as e
from views.estado import Recordar
from views.ingenieria_menu_screen import abrir_item
from views.productos_screen import cantidad
from widgets.module_card import ModuleCard

MODULES = [
    ("Calcular costos", "Costo real y margen de cada preparado", "calculator-variant-outline", "#0F766E", "#F0FDFA", "calcular_costos"),
    ("Productos", "Lo que compras y revendes", "package-variant-closed", "#0369A1", "#F0F9FF", "productos"),
    ("Vitrina", "Lo que vendes, con foto y precio", "silverware-fork-knife", "#B45309", "#FFFBEB", "menu_visual"),
    ("Rentabilidad", "Márgenes y sugerencias", "chart-bar", "#1D4ED8", "#EFF6FF", "ingenieria_de_menu"),
    ("Ventas", "Boletas, ingresos y utilidad", "cash-register", "#15803D", "#F0FDF4", "ventas"),
    ("Inventario", "Stock y valor de tus productos", "warehouse", "#0369A1", "#F0F9FF", "inventario"),
    ("Compras", "Reposiciones y costo actualizado", "cart-outline", "#15803D", "#F0FDF4", "compras"),
    ("Recetas y preparados", "Preparados e ingredientes", "book-open-variant", "#C2410C", "#FFF7ED", "mis_recetas"),
    ("Plantillas", "Preparados base para empezar rápido", "file-document-outline", "#6D28D9", "#F5F3FF", "mis_plantillas"),
    ("Usuarios", "Cuentas y permisos", "account-group-outline", "#0F766E", "#F0FDFA", "usuarios"),
    ("Acerca de", "La app y soporte", "information-outline", "#52525B", "#F4F4F5", "acerca_de"),
]

ALERTAS_VISIBLES = 5
CLAVES_KPI = ("ventas", "margen", "mejor", "productos", "ingredientes", "perdidas")  # «ventas»: etapa 11
TIPO_ALERTA = {
    inicio.PERDIDA: ("Pérdida", "rojo"),
    inicio.AGOTADO: ("Sin stock", "rojo"),
    inicio.STOCK_BAJO: ("Stock bajo", "ambar"),
}


def _n(k, singular, plural):
    return f"{k} {singular if k == 1 else plural}"


class HomeScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="inicio", md_bg_color=e.FONDO, **kwargs)
        self._dibujada = Recordar()
        self._todas = False
        self._costos = self._edita = True  # se ajustan al rol en refrescar()
        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(22), padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        cabecera = MDBoxLayout(adaptive_height=True, spacing=dp(12))
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        self.lbl_saludo = e.etiqueta("", "titulo", negrita=True)
        textos.add_widget(self.lbl_saludo)
        textos.add_widget(e.etiqueta("¿Qué quieres hacer hoy?", "cuerpo", e.TEXTO))
        cabecera.add_widget(textos)
        salir = e.boton("Cerrar sesión", self._cerrar_sesion, tipo="borde", alto=dp(36), ancho=dp(140))
        salir.pos_hint = {"center_y": 0.5}
        cabecera.add_widget(salir)
        self.contenido.add_widget(cabecera)

        self.slot_aviso = MDBoxLayout(orientation="vertical", adaptive_height=True)
        self.aviso = self._armar_aviso()
        self.contenido.add_widget(self.slot_aviso)

        self.contenido.add_widget(e.etiqueta("RESUMEN", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.kpis = MDGridLayout(cols=4, spacing=dp(14), adaptive_height=True)
        self.kpi, self._tarjeta_kpi = {}, {}
        for clave in CLAVES_KPI:
            self.kpi[clave] = self._kpi()
            self._tarjeta_kpi[clave] = self.kpis.children[0]  # la recién agregada
        tarjeta_perdidas = self._tarjeta_kpi["perdidas"]
        tarjeta_perdidas.ripple_behavior = True
        tarjeta_perdidas.bind(on_release=lambda *_: self._ir("mermas"))
        tarjeta_ventas = self._tarjeta_kpi["ventas"]
        tarjeta_ventas.ripple_behavior = True
        tarjeta_ventas.bind(on_release=lambda *_: self._ir("ventas"))
        self.contenido.add_widget(self.kpis)

        self.contenido.add_widget(e.etiqueta("ALERTAS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.lista_alertas = e.tarjeta(padding=(0, dp(4)))
        self.contenido.add_widget(self.lista_alertas)

        self.slot_acciones = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(22))
        self.contenido.add_widget(self.slot_acciones)
        self._bloque_acciones = [e.etiqueta("ACCESOS RÁPIDOS", "etiqueta", e.TEXTO_TENUE, negrita=True)]
        self.acciones = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        self._bloque_acciones.append(self.acciones)
        # «Nueva venta» solo para quien vende (propietario y administrador); se agrega en _aplicar_rol
        self.btn_vender = e.boton("Nueva venta", self._nueva_venta, tipo="primario", alto=dp(40))
        for texto, al_tocar, tipo in (("Agregar producto", self._nuevo_producto, "borde"),
                                      ("Registrar compra", self._nueva_compra, "borde"),
                                      ("Calcular un preparado", lambda: self._ir("calcular_costos"), "borde"),
                                      ("Ver rentabilidad", lambda: self._ir("ingenieria_de_menu"), "borde")):
            self.acciones.add_widget(e.boton(texto, al_tocar, tipo=tipo, alto=dp(40)))

        self.contenido.add_widget(e.etiqueta("HERRAMIENTAS", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.grid = MDGridLayout(cols=3, spacing=dp(14), adaptive_height=True)
        self.tarjetas = []
        for titulo, texto, icono, color, fondo, pantalla in MODULES:
            icono_color, cuadro = get_color_from_hex(color), get_color_from_hex(fondo)
            if e.OSCURO:  # modo oscuro: el pastel se vuelve un velo del mismo color y el ícono se aclara
                icono_color, cuadro = e.aclarar(icono_color, 0.45), (*icono_color[:3], 0.22)
            card = ModuleCard(title=titulo, subtitle=texto, icon=icono, icon_color=icono_color, tile_color=cuadro)
            card.bind(on_release=lambda _w, p=pantalla: self._ir(p))
            card.bind(natural=self._igualar_filas)
            self.grid.add_widget(card)
            self.tarjetas.append(card)
        self.contenido.add_widget(self.grid)
        self.bind(width=self._acomodar)

    def _armar_aviso(self):
        aviso = MDCard(style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO, theme_line_color="Custom",
                       line_color=e.BORDE, radius=[dp(12)], orientation="horizontal", padding=(dp(18), dp(16)),
                       spacing=dp(16), size_hint_y=None, height=dp(74), ripple_behavior=True)
        aviso.bind(on_release=lambda *_: self._ir("confirmar_unidades"))
        cuadro = MDBoxLayout(size_hint=(None, None), size=(dp(40), dp(40)), md_bg_color=e.AMBAR_FONDO, radius=[dp(10)],
                             pos_hint={"center_y": 0.5})
        cuadro.add_widget(MDIcon(icon="scale-balance", theme_text_color="Custom", text_color=e.AMBAR,
                                 pos_hint={"center_x": 0.5, "center_y": 0.5}))
        aviso.add_widget(cuadro)
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(7), pos_hint={"center_y": 0.5})
        fila = MDBoxLayout(adaptive_height=True, spacing=dp(4))
        self.fila_aviso = fila
        fila.add_widget(e.etiqueta("Confirma las unidades de tus ingredientes", "cuerpo", negrita=True))
        self.lbl_aviso = e.etiqueta("", "pequeno", e.TEXTO, halign="right")
        fila.add_widget(self.lbl_aviso)
        textos.add_widget(fila)
        self.barra_aviso = MDLinearProgressIndicator(size_hint_y=None, height=dp(6), value=0, indicator_color=e.ACENTO,
                                                     track_color=e.BORDE_SUAVE)
        textos.add_widget(self.barra_aviso)
        aviso.add_widget(textos)
        textos.bind(height=lambda _w, h: setattr(aviso, "height", max(dp(74), h + dp(32))))
        aviso.add_widget(MDIcon(icon="chevron-right", theme_text_color="Custom", text_color=e.GRIS, size_hint_x=None,
                                width=dp(22), pos_hint={"center_y": 0.5}))
        return aviso

    def _kpi(self):
        # como e.tarjeta, pero el alto lo fija _igualar_kpis: las de una misma fila quedan iguales
        t = MDCard(style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO, theme_line_color="Custom",
                   line_color=e.BORDE, radius=[dp(12)], orientation="vertical", size_hint_y=None, height=dp(60),
                   padding=(dp(18), dp(16)), spacing=dp(4))
        t.bind(minimum_height=self._igualar_kpis)
        titulo = e.etiqueta("", "pequeno", e.TEXTO_TENUE)
        valor = e.etiqueta("", "titulo", negrita=True)
        detalle = e.etiqueta("", "pequeno", e.TEXTO, markup=True)
        for w in (titulo, valor, detalle):
            t.add_widget(w)
        t.add_widget(Widget())  # empuja el contenido hacia arriba cuando la fila es más alta
        self.kpis.add_widget(t)
        return titulo, valor, detalle

    def _acomodar(self, *args):
        ancho = self.width
        self.grid.cols = 3 if ancho >= dp(900) else 2 if ancho >= dp(560) else 1
        cols = 6 if ancho >= dp(1300) else 3 if ancho >= dp(760) else 2 if ancho >= dp(330) else 1
        self.kpis.cols = max(1, min(cols, len(self.kpis.children)))
        compacta = ancho < dp(560)
        self.kpis.spacing = dp(10) if compacta else dp(14)
        for clave, (_t, valor, _d) in self.kpi.items():
            tarjeta = self._tarjeta_kpi[clave]
            tarjeta.padding = (dp(14), dp(12)) if compacta else (dp(18), dp(16))
            chica = ("Title", "medium") if clave == "mejor" else ("Title", "large")
            valor.font_style, valor.role = chica if compacta else ("Headline", "small")
        self.acciones.orientation = "vertical" if ancho < dp(600) else "horizontal"
        angosta = ancho < dp(600)
        self.fila_aviso.orientation = "vertical" if angosta else "horizontal"
        self.lbl_aviso.halign = "left" if angosta else "right"
        relleno = dp(36) if ancho >= dp(760) else dp(16)
        self.contenido.padding = (relleno, dp(28) if relleno > dp(20) else dp(20))
        self._igualar_filas()
        self._igualar_kpis()

    def _igualar_kpis(self, *args):
        tarjetas = self.kpis.children[::-1]
        n = self.kpis.cols or 1
        for i in range(0, len(tarjetas), n):
            fila = tarjetas[i:i + n]
            alto = max(t.minimum_height for t in fila)
            for t in fila:
                t.height = alto

    def _igualar_filas(self, *args):
        n = self.grid.cols
        visibles = self.grid.children[::-1]
        for i in range(0, len(visibles), n):
            fila = visibles[i:i + n]
            alto = max(t.natural for t in fila)
            for t in fila:
                t.height = alto

    def on_pre_enter(self, *args):
        self.refrescar(forzar=False)

    def refrescar(self, forzar=True):
        usuario = auth.usuario_actual
        hoy = date.today()  # al cambiar de mes se rearma: «Pérdidas del mes» depende de la fecha
        if not forzar and self._dibujada.igual(usuario, self._todas, hoy):
            return
        if forzar:
            self._dibujada.olvidar()
            self._dibujada.igual(usuario, self._todas, hoy)
        self.lbl_saludo.text = f"Hola, {usuario}" if usuario else "Hola"
        self._aplicar_rol(auth.rol_actual)
        insumos = storage.get_insumos()
        self._actualizar_aviso(insumos)
        datos = inicio.panel()
        self._actualizar_resumen(datos, insumos)
        self._actualizar_perdidas(hoy)
        self._actualizar_ventas(hoy)
        self._actualizar_alertas(datos)

    def _actualizar_ventas(self, hoy):
        """Indicador de la etapa 11: lo vendido este mes (con IVA) y su utilidad, de ventas.json."""
        titulo, valor, detalle = self.kpi["ventas"]
        titulo.text = "Ventas del mes"
        try:
            r = ventas_srv.resumen(ventas_mod.listar(*perdidas.periodo("mes", hoy)))
        except ventas_mod.ErrorVenta:
            valor.text, valor.text_color = "—", e.TITULO
            detalle.text = f"[color={e.hexa(e.ROJO)}]No se pudo leer el archivo de ventas.[/color]"
            return
        valor.text, valor.text_color = e.pesos(r["total"]), e.TITULO
        if r["ventas"]:
            color = e.hexa(e.VERDE if r["utilidad"] >= 0 else e.ROJO)
            detalle.text = (f'[color={color}][b]{e.pesos(r["utilidad"])}[/b][/color] de utilidad · '
                            f'{_n(r["ventas"], "venta", "ventas")}')
        else:
            detalle.text = "Sin ventas registradas este mes."

    def _actualizar_perdidas(self, hoy):
        """Indicador de la etapa 7: lo perdido este mes, leído de mermas.json."""
        titulo, valor, detalle = self.kpi["perdidas"]
        titulo.text = "Pérdidas del mes"
        try:
            registros = mermas.listar(*perdidas.periodo("mes", hoy))
        except mermas.ErrorMerma:
            valor.text, valor.text_color = "—", e.TITULO
            detalle.text = f"[color={e.hexa(e.ROJO)}]No se pudo leer el archivo de mermas.[/color]"
            return
        r = perdidas.resumen(registros)
        valor.text = e.pesos(r["total"])
        valor.text_color = e.ROJO if r["total"] > 0 else e.TITULO
        if r["registros"]:
            principal = mermas.MOTIVOS[r["por_motivo"][0][0]].lower()
            detalle.text = f'{_n(r["registros"], "registro", "registros")} · más por {principal}'
        else:
            detalle.text = "Sin pérdidas registradas este mes."

    def _aplicar_rol(self, rol):
        """El lector no ve costos, márgenes ni pérdidas, ni accesos para modificar; las
        herramientas que muestra son solo las que su rol puede abrir."""
        self._costos = permisos.puede(permisos.VER_COSTOS, rol)
        self._edita = permisos.puede(permisos.EDITAR, rol)
        claves = CLAVES_KPI if self._costos else ("productos",)
        self.kpis.clear_widgets()
        for clave in claves:
            self.kpis.add_widget(self._tarjeta_kpi[clave])
        self.slot_acciones.clear_widgets()
        if self._edita:
            for w in self._bloque_acciones:
                self.slot_acciones.add_widget(w)
        vende = permisos.puede(permisos.VENDER, rol)
        if vende and self.btn_vender.parent is None:
            self.acciones.add_widget(self.btn_vender, index=len(self.acciones.children))  # primero
        elif not vende and self.btn_vender.parent is not None:
            self.acciones.remove_widget(self.btn_vender)
        self.grid.clear_widgets()
        for card, (_t, _x, _i, _c, _f, pantalla) in zip(self.tarjetas, MODULES):
            if permisos.puede_ver(pantalla, rol):
                self.grid.add_widget(card)
        self._acomodar()

    def _actualizar_aviso(self, insumos):
        self.slot_aviso.clear_widgets()
        if not permisos.puede_ver("confirmar_unidades", auth.rol_actual):
            return
        try:
            listos = confirmaciones.resumen(insumos)[confirmaciones.CONFIRMADO]
        except confirmaciones.ErrorConfirmacion:
            return
        total = len(insumos)
        if total == 0 or listos == total:
            return
        self.lbl_aviso.text = f"{listos} de {total} listos · así podrás llevar inventario"
        self.barra_aviso.value = 100 * listos / total
        self.slot_aviso.add_widget(self.aviso)

    def _actualizar_resumen(self, datos, insumos):
        r, stock = datos["rentabilidad"], datos["productos"]
        (t1, v1, d1), (t2, v2, d2) = self.kpi["margen"], self.kpi["mejor"]
        (t3, v3, d3), (t4, v4, d4) = self.kpi["productos"], self.kpi["ingredientes"]
        t1.text, t2.text, t3.text, t4.text = "Margen promedio", "Lo más rentable", "Productos", "Ingredientes registrados"

        if r["total"]:
            promedio = r["margen_promedio"]
            v1.text, v1.text_color = e.porcentaje(promedio), e.TONO[e.tono_margen(promedio)][1]
            n_prod = r["total"] - datos["preparados"]
            partes = f'{_n(datos["preparados"], "preparado", "preparados")} y {_n(n_prod, "producto", "productos")}'
            d1.text = (f'[color={e.hexa(e.ROJO)}][b]{r["con_perdida"]} de {r["total"]}[/b][/color] con pérdida · {partes}'
                       if r["con_perdida"] else partes)
            mejor = r["mas_rentable"]
            v2.text = e.capitalizar(mejor.nombre)
            clase = "preparado" if mejor.tipo == R.PREPARADO else "producto"
            d2.text = (f"[color={e.hexa(e.VERDE)}][b]{e.porcentaje(mejor.margen)}[/b][/color] de margen · {clase} · "
                       f"{e.pesos(mejor.utilidad)} por venta")
        else:
            v1.text, v1.text_color, d1.text = "—", e.TITULO, "Aún no hay preparados ni productos."
            v2.text, d2.text = "—", ""

        if stock is None:
            v3.text, d3.text = "—", f"[color={e.hexa(e.ROJO)}]No se pudo leer el archivo de productos.[/color]"
        elif not stock["total"]:
            v3.text, d3.text = "0", "Agrega lo que compras y revendes."
        else:
            v3.text = str(stock["total"])
            avisos = []
            if stock["agotados"]:
                avisos.append(f'{stock["agotados"]} sin stock')
            if stock["bajo_minimo"]:
                avisos.append(f'{stock["bajo_minimo"]} bajo el mínimo')
            d3.text = (f'[color={e.hexa(e.AMBAR)}][b]{" · ".join(avisos)}[/b][/color]' if avisos else "Stock al día")

        v4.text = str(len(insumos))
        try:
            sin = confirmaciones.resumen(insumos)[confirmaciones.PENDIENTE]
        except confirmaciones.ErrorConfirmacion:
            sin = 0
        d4.text = f"{sin} con la unidad sin confirmar" if sin else "Todas las unidades confirmadas"

    # ---------- alertas ----------

    def _actualizar_alertas(self, datos):
        caja = self.lista_alertas
        caja.clear_widgets()
        filas = []
        if datos["error_productos"]:
            filas.append(self._fila_alerta("Archivo", "rojo", "No se pudo leer el archivo de productos",
                                           datos["error_productos"], lambda: self._ir("productos")))
        alertas = datos["alertas"]
        if not self._costos:  # el lector ve el stock, no las pérdidas
            alertas = [a for a in alertas if a.tipo != inicio.PERDIDA]
        visibles = alertas if self._todas else alertas[:ALERTAS_VISIBLES]
        for a in visibles:
            filas.append(self._fila_desde_alerta(a))
        if not filas:
            texto = ("Todo en orden: sin pérdidas ni productos por reponer." if self._costos
                     else "Todo en orden: sin productos por reponer.")
            filas.append(e.fila_tabla([e.celda(texto, estilo="cuerpo", color=e.TEXTO)]))
        restantes = len(alertas) - len(visibles)
        if restantes > 0:
            filas.append(e.fila_tabla([e.celda(f"Ver {_n(restantes, 'alerta más', 'alertas más')}", estilo="cuerpo",
                                               color=e.ACENTO, negrita=True)], al_tocar=self._ver_todas))
        for i, f in enumerate(filas):
            if i:
                caja.add_widget(e.separador())
            caja.add_widget(f)
        self.filas_alerta = filas

    def _fila_desde_alerta(self, a):
        texto_tipo, tono = TIPO_ALERTA[a.tipo]
        i = a.item
        if a.tipo == inicio.PERDIDA:
            clase = "Preparado" if i.tipo == R.PREPARADO else "Producto"
            detalle = f"{clase} · margen {e.porcentaje(i.margen)} · pierdes {e.pesos(-i.utilidad)} por venta"
        elif a.tipo == inicio.AGOTADO:
            detalle = "Producto · se acabó; anota el nuevo conteo cuando repongas"
        else:
            p = i.origen
            detalle = f'Producto · quedan {cantidad(p["stock"])}; avisas con {cantidad(p["stock_minimo"])}'
        return self._fila_alerta(texto_tipo, tono, e.capitalizar(i.nombre), detalle,
                                 (lambda: abrir_item(self.manager, i)) if self._edita else None)

    def _fila_alerta(self, texto_tipo, tono, titulo, detalle, al_tocar):
        marco = BoxLayout(size_hint=(None, None), size=(dp(92), dp(24)), pos_hint={"center_y": 0.5})
        pildora = e.pildora(texto_tipo, tono)
        pildora.pos_hint = {"center_y": 0.5}
        marco.add_widget(pildora)
        textos = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2), pos_hint={"center_y": 0.5})
        textos.bind(minimum_height=textos.setter("height"))
        textos.add_widget(e.TextoLigero("Body", "medium", text=titulo, bold=True, size_hint_y=None))
        textos.add_widget(e.TextoLigero("Body", "small", text=detalle, text_color=e.TEXTO, size_hint_y=None))
        return e.fila_tabla([marco, textos], al_tocar=al_tocar, alto_min=dp(56))

    def _ver_todas(self):
        self._todas = True
        self.refrescar()

    # ---------- navegación ----------

    def _ir(self, pantalla):
        if self.manager is not None:
            self.manager.current = pantalla

    def _nuevo_producto(self):
        self._ir("productos")
        if self.manager is not None:
            self.manager.get_screen("productos").abrir_dialogo()

    def _nueva_venta(self):
        self._ir("ventas")
        if self.manager is not None:
            self.manager.get_screen("ventas").abrir_caja()

    def _nueva_compra(self):
        self._ir("compras")
        if self.manager is not None:
            self.manager.get_screen("compras").abrir_dialogo()

    def _cerrar_sesion(self):
        from services import cuentas_google, google_login
        self._todas = False
        google_login.cancelar()
        cuentas_google.cerrar_sesion_google()
        auth.cerrar_sesion()
        self.manager.current = "login"
