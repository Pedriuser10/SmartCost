"""Vitrina: lo que se vende, con foto, precio y margen (antes «Menú»).

Desde la etapa 6 también muestra los productos de reventa (con su foto desde la etapa 9, o un ícono) y
un filtro Todo / Preparados / Productos. Los números salen de los mismos cálculos de siempre:
el escandallo para los preparados y productos.margen para los productos.
"""
from kivy.metrics import dp
from kivy.uix.anchorlayout import AnchorLayout
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.card import MDCard
from kivymd.uix.dialog import MDDialog, MDDialogButtonContainer, MDDialogContentContainer, MDDialogHeadlineText
from kivymd.uix.fitimage import FitImage
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView

from models import miniaturas, productos, storage
from services import auth, escandallo, permisos, rentabilidad as R
from views import estado, estilo as e
from views.ingenieria_menu_screen import abrir_item
from views.productos_screen import pildora_stock


LADO_FOTO = 720  # px: nítida en la tarjeta más ancha sin decodificar la foto completa
def _icono_centrado(icono):
    """Ícono gris al centro del recuadro de la foto (preparados sin foto y productos)."""
    caja = AnchorLayout(anchor_x="center", anchor_y="center")
    caja.add_widget(MDIcon(icon=icono, theme_font_size="Custom", font_size="48sp", theme_text_color="Custom",
                           text_color=e.GRIS))
    return caja


DESCRIPCION = ("Lo que vendes, con precio y margen. Toca un preparado para ver su escandallo "
               "o un producto para ver su ficha.")
DESCRIPCION_LECTOR = "Lo que vendes, con foto, precio y stock."


def _acciones(texto_ver, al_ver, al_eliminar):
    """«Ver …» y, si el rol puede eliminar (propietario o admin), «Eliminar» al lado."""
    ver = e.boton(texto_ver, al_ver, tipo="borde", alto=dp(36))
    if not al_eliminar:
        return ver
    fila = MDBoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
    fila.add_widget(ver)
    borrar = e.boton("Eliminar", al_eliminar, tipo="borde", alto=dp(36))
    borrar._txt.text_color = e.ROJO
    fila.add_widget(borrar)
    fila.borrar = borrar
    return fila
FILTROS = [("todo", "Todo"), (R.PREPARADO, "Preparados"), (R.PRODUCTO, "Productos")]


class DishCard(MDCard):
    """Tarjeta de un preparado. Con costos=False (lector) no muestra margen ni costo y no se abre."""

    def __init__(self, plato, resultado, al_ver, costos=True, al_eliminar=None, **kwargs):
        super().__init__(style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO, theme_line_color="Custom",
                         line_color=e.BORDE, radius=[dp(12)], orientation="vertical", size_hint_y=None,
                         height=dp(300), ripple_behavior=costos, **kwargs)
        if costos:
            self.bind(on_release=lambda *_: al_ver(plato))
        self.foto = MDBoxLayout(size_hint_y=None, height=dp(160), md_bg_color=e.BORDE_SUAVE, radius=[dp(12), dp(12), 0, 0])
        ruta = storage.ruta_imagen(plato.get("imagen"))
        if ruta:
            miniaturas.pedir(ruta, LADO_FOTO,
                             lambda r: self.foto.add_widget(FitImage(source=r, radius=[dp(12), dp(12), 0, 0])))
        else:
            self.foto.add_widget(_icono_centrado("silverware-fork-knife"))
        self.add_widget(self.foto)
        self.bind(width=self._proporcion)

        info = MDBoxLayout(orientation="vertical", adaptive_height=True, padding=(dp(16), dp(14), dp(16), dp(16)),
                           spacing=dp(8))
        cabeza = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        cabeza.add_widget(e.etiqueta(e.capitalizar(plato["nombre"]), "subtitulo", negrita=True))
        if costos:
            pill = e.pildora(e.porcentaje(resultado.margen), e.tono_margen(resultado.margen))
            pill.pos_hint = {"top": 1}
            cabeza.add_widget(pill)
        info.add_widget(cabeza)
        info.add_widget(e.etiqueta(e.pesos(plato["precio_venta"]), "titulo", negrita=True))
        if costos:
            nota = "unidades por confirmar" if resultado.avisos else (
                "margen saludable" if resultado.margen >= 30 else "revisa el precio")
            info.add_widget(e.etiqueta(f"Costo real {e.pesos(resultado.costo)} · {nota}", "pequeno", e.TEXTO))
            self.acciones = _acciones("Ver escandallo", lambda: al_ver(plato),
                                      al_eliminar and (lambda: al_eliminar(plato)))
            info.add_widget(self.acciones)
        else:
            info.add_widget(e.etiqueta("Preparado", "pequeno", e.TEXTO))
        self.add_widget(info)
        self.info = info
        info.bind(height=self._proporcion)

    def _proporcion(self, *args):
        self.foto.height = self.width * 9 / 16
        self.height = self.foto.height + self.info.height


class ProductCard(MDCard):
    """Igual que DishCard, para un producto de reventa: su foto (o un ícono) y su stock."""

    def __init__(self, producto, al_ver, costos=True, edita=True, al_eliminar=None, **kwargs):
        super().__init__(style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO, theme_line_color="Custom",
                         line_color=e.BORDE, radius=[dp(12)], orientation="vertical", size_hint_y=None,
                         height=dp(300), ripple_behavior=edita, **kwargs)
        if edita:
            self.bind(on_release=lambda *_: al_ver(producto))
        self.foto = MDBoxLayout(size_hint_y=None, height=dp(160), md_bg_color=e.BORDE_SUAVE, radius=[dp(12), dp(12), 0, 0])
        ruta = storage.ruta_imagen(producto.get("imagen"))  # foto opcional desde la etapa 9
        if ruta:
            miniaturas.pedir(ruta, LADO_FOTO,
                             lambda r: self.foto.add_widget(FitImage(source=r, radius=[dp(12), dp(12), 0, 0])))
        else:
            self.foto.add_widget(_icono_centrado("package-variant-closed"))
        self.add_widget(self.foto)
        self.bind(width=self._proporcion)

        margen = productos.margen(producto)
        info = MDBoxLayout(orientation="vertical", adaptive_height=True, padding=(dp(16), dp(14), dp(16), dp(16)),
                           spacing=dp(8))
        cabeza = MDBoxLayout(adaptive_height=True, spacing=dp(10))
        cabeza.add_widget(e.etiqueta(producto["nombre"], "subtitulo", negrita=True))
        if costos:
            pill = e.pildora(e.porcentaje(margen), e.tono_margen(margen))
            pill.pos_hint = {"top": 1}
            cabeza.add_widget(pill)
        info.add_widget(cabeza)
        info.add_widget(e.etiqueta(e.pesos(producto["precio_venta"]), "titulo", negrita=True))
        if costos:
            nota = "margen saludable" if margen >= 30 else "revisa el precio"
            info.add_widget(e.etiqueta(f"Producto · compra {e.pesos(producto['costo'])} · {nota}", "pequeno", e.TEXTO))
        else:
            info.add_widget(e.etiqueta("Producto", "pequeno", e.TEXTO))
        stock = pildora_stock(producto)
        info.add_widget(stock)
        if edita:
            self.acciones = _acciones("Ver ficha", lambda: al_ver(producto),
                                      al_eliminar and (lambda: al_eliminar(producto)))
            info.add_widget(self.acciones)
        self.add_widget(info)
        self.info = info
        info.bind(height=self._proporcion)

    _proporcion = DishCard._proporcion


class MenuVisualScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="menu_visual", md_bg_color=e.FONDO, **kwargs)
        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(20), padding=(dp(36), dp(28)))
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        cabecera = MDBoxLayout(adaptive_height=True)
        textos = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        textos.add_widget(e.etiqueta("Inicio / Vitrina", "pequeno", e.TEXTO_TENUE))
        textos.add_widget(e.etiqueta("Vitrina", "titulo", negrita=True))
        self.lbl_descripcion = e.etiqueta(DESCRIPCION, "cuerpo", e.TEXTO)
        textos.add_widget(self.lbl_descripcion)
        cabecera.add_widget(textos)
        self.lbl_total = e.etiqueta("", "cuerpo", e.TEXTO, halign="right", pos_hint={"center_y": 0.3})
        self.lbl_total.size_hint_x, self.lbl_total.width = None, dp(100)
        cabecera.add_widget(self.lbl_total)
        self.contenido.add_widget(cabecera)

        self.filtro = "todo"
        self.seg_filtro = e.Segmentado(None, FILTROS, self._filtrar, activo="todo")
        for b in self.seg_filtro.botones.values():
            b.width = dp(124)
        self.contenido.add_widget(self.seg_filtro)
        self.lbl_error = e.etiqueta("", "pequeno", e.ROJO)  # se agrega solo si productos.json falla

        self.grid = MDGridLayout(cols=3, spacing=dp(18), adaptive_height=True, col_force_default=True)
        self.grid.bind(width=self._ancho_tarjetas, cols=self._ancho_tarjetas)
        self.contenido.add_widget(self.grid)
        self.bind(width=self.ajustar_columnas)
        self._dibujada = estado.Recordar()

    def _ancho_tarjetas(self, *args):
        """Ancho fijo por columna: una sola tarjeta no se estira a todo el ancho."""
        n = self.grid.cols or 1
        self.grid.col_default_width = max(dp(10), (self.grid.width - self.grid.spacing[0] * (n - 1)) / n)

    def ajustar_columnas(self, *args):
        ancho = self.width
        self.grid.cols = 3 if ancho > dp(1000) else 2 if ancho > dp(560) else 1
        relleno = dp(36) if ancho >= dp(760) else dp(16)
        self.contenido.padding = (relleno, dp(28) if relleno > dp(20) else dp(20))

    def on_pre_enter(self, *args):
        self.refrescar(forzar=False)

    def refrescar(self, forzar=True):
        if forzar:
            self._dibujada.olvidar()
        if self._dibujada.igual(self.filtro) and not forzar:
            return
        self.grid.clear_widgets()
        resumen = {p["id"]: r for p, r in escandallo.resumen_platos()}
        platos = storage.get_platos()
        try:
            prods, self.lbl_error.text = productos.listar(), ""
        except productos.ErrorProducto as ex:
            prods, self.lbl_error.text = [], f"No se pudieron mostrar los productos: {ex}"
        if self.lbl_error.parent:
            self.contenido.remove_widget(self.lbl_error)
        if self.lbl_error.text:
            self.contenido.add_widget(self.lbl_error, index=self.contenido.children.index(self.grid) + 1)
        cuentas = {"todo": len(platos) + len(prods), R.PREPARADO: len(platos), R.PRODUCTO: len(prods)}
        for clave, texto in FILTROS:
            e.set_texto_boton(self.seg_filtro.botones[clave], f"{texto} ({cuentas[clave]})")
        n = cuentas[self.filtro]
        self.lbl_total.text = f"{n} en vitrina"
        rol = auth.rol_actual
        costos, edita = permisos.puede(permisos.VER_COSTOS, rol), permisos.puede(permisos.EDITAR, rol)
        elimina = permisos.puede(permisos.ELIMINAR, rol)  # el editor modifica, no elimina
        self.lbl_descripcion.text = DESCRIPCION if costos else DESCRIPCION_LECTOR
        if self.filtro != R.PRODUCTO:
            for plato in platos:
                self.grid.add_widget(DishCard(plato, resumen[plato["id"]], self._ver_detalle, costos,
                                              al_eliminar=self._eliminar_plato if elimina else None))
        if self.filtro != R.PREPARADO:
            for p in prods:
                self.grid.add_widget(ProductCard(p, self._ver_producto, costos, edita,
                                                 al_eliminar=self._eliminar_producto if elimina else None))
        if not self.grid.children:
            texto = {"todo": "Aún no tienes nada en la vitrina. Crea preparados en Recetas y preparados o agrega productos.",
                     R.PREPARADO: "Aún no tienes preparados. Créalos en Recetas y preparados.",
                     R.PRODUCTO: "Aún no tienes productos. Agrégalos en Productos."}[self.filtro]
            self.grid.add_widget(e.etiqueta(texto, "cuerpo", e.TEXTO))

    def _filtrar(self, clave):
        self.filtro = clave
        self.refrescar(forzar=False)

    def _confirmar(self, texto, accion):
        """Pide confirmación; el permiso se vuelve a revisar al borrar, no solo al mostrar el botón."""
        def aceptar(*_):
            self.confirmacion.dismiss()
            try:
                permisos.exigir(permisos.ELIMINAR, auth.rol_actual)
                accion()
            except (productos.ErrorProducto, permisos.SinPermiso) as ex:
                self.lbl_error.text = str(ex)
                if not self.lbl_error.parent:
                    self.contenido.add_widget(self.lbl_error, index=self.contenido.children.index(self.grid) + 1)
                return
            self.refrescar()

        self.confirmacion = MDDialog(
            MDDialogHeadlineText(text="Confirmar"),
            MDDialogContentContainer(MDLabel(text=texto, adaptive_height=True)),
            MDDialogButtonContainer(
                MDButton(MDButtonText(text="CANCELAR"), style="text", on_release=lambda *_: self.confirmacion.dismiss()),
                MDButton(MDButtonText(text="ELIMINAR"), style="text", on_release=aceptar),
            ),
        )
        self.confirmacion.aceptar = aceptar
        self.confirmacion.open()

    def _eliminar_plato(self, plato):
        # mismo borrado y mismo texto que en Recetas y preparados
        self._confirmar(f"¿Eliminar el preparado '{plato['nombre']}' y su receta?",
                        lambda: storage.delete_plato(plato["id"]))

    def _eliminar_producto(self, producto):
        # mismo borrado que en Productos: el historial de compras y ventas se conserva
        self._confirmar(f"¿Eliminar el producto «{producto['nombre']}»?", lambda: productos.eliminar(producto["id"]))

    def _ver_producto(self, producto):
        abrir_item(self.manager, R.Item(R.PRODUCTO, producto["id"], producto["nombre"], 0, 0, 0, 0, producto))

    def _ver_detalle(self, plato):
        calculadora = self.manager.get_screen("calcular_costos")
        calculadora.seleccionar_plato_externo(plato)
        self.manager.current = "calcular_costos"
