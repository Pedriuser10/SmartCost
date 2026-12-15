"""Pantalla Punto de Venta (POS) para PC — SmartCost."""
from decimal import Decimal

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDIconButton
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDIcon
from kivymd.uix.screen import MDScreen
from kivymd.uix.textfield import MDTextField
from services import pos_service, tienda_service
from kivymd.uix.boxlayout import MDBoxLayout
from services import pos_service
from views import estilo as e
from models import storage
from services import pos_service, tienda_service


class VentasPOSScreen(MDScreen):
    def __init__(self, **kw):
        super().__init__(name="ventas_pos", md_bg_color=e.FONDO, **kw)
        self.carrito = {}  # {insumo_id: {"producto": dict, "cantidad": int}}
        self.medio_pago = "efectivo"
        self.descuento = Decimal("0")
        self._construir_ui()

    def on_enter(self, *args):
        Clock.schedule_once(lambda *_: self._enfocar_buscador(), 0.15)
        self._actualizar_resultados("")

    def _enfocar_buscador(self):
        self.campo_busqueda.focus = True

    def _construir_ui(self):
        raiz = MDBoxLayout(orientation="horizontal", padding=dp(20), spacing=dp(20), md_bg_color=e.FONDO)

        # ================= COLUMNA IZQUIERDA (65%) =================
        izq = MDBoxLayout(orientation="vertical", size_hint_x=0.65, spacing=dp(14))

        # Encabezado superior con acceso a Historial y Asignar Código
        barra_top = MDBoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        barra_top.add_widget(e.etiqueta("Punto de Venta", "titulo", negrita=True))
        barra_top.add_widget(e.boton("Vincular código", self._abrir_modal_vincular, tipo="borde", alto=dp(36), ancho=dp(145)))
        barra_top.add_widget(e.boton("Historial ventas", self._abrir_historial, tipo="borde", alto=dp(36), ancho=dp(150)))
        izq.add_widget(barra_top)

        # Barra de búsqueda / Escáner (como en el mockup)
        caja_busqueda = MDCard(
            style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO,
            theme_line_color="Custom", line_color=e.BORDE, radius=[dp(12)],
            size_hint_y=None, height=dp(52), padding=(dp(14), dp(4)), spacing=dp(8)
        )
        caja_busqueda.add_widget(MDIcon(icon="magnify", theme_text_color="Custom", text_color=e.TEXTO_TENUE, pos_hint={"center_y": 0.5}))
        self.campo_busqueda = MDTextField(
            hint_text="Escanear código de barras o buscar producto por nombre...",
            mode="filled", theme_bg_color="Custom", fill_color_normal=(0, 0, 0, 0),
            fill_color_focus=(0, 0, 0, 0), line_color_normal=(0, 0, 0, 0),
            line_color_focus=(0, 0, 0, 0), pos_hint={"center_y": 0.5},
        )
        self.campo_busqueda.bind(on_text_validate=self._al_presionar_enter)
        self.campo_busqueda.bind(text=self._al_escribir_busqueda)
        caja_busqueda.add_widget(self.campo_busqueda)

        btn_scan = MDIconButton(icon="barcode-scan", theme_text_color="Custom", text_color=e.ACENTO, pos_hint={"center_y": 0.5})
        btn_scan.bind(on_release=lambda *_: self._enfocar_buscador())
        caja_busqueda.add_widget(btn_scan)
        izq.add_widget(caja_busqueda)

        # Lista desplegable rápida de coincidencias al escribir nombre
        self.panel_sugerencias = MDBoxLayout(orientation="vertical",
            md_bg_color=e.BLANCO, radius=[dp(10)],
            size_hint_y=None, height=dp(0), opacity=0, disabled=True, padding=dp(6)
        )
        # Lista desplegable rápida de coincidencias al escribir nombre
        self.panel_sugerencias = MDBoxLayout(
            orientation="vertical",
            md_bg_color=e.BLANCO,
            radius=[dp(10)],
            size_hint_y=None,
            height=dp(0),
            opacity=0,
            disabled=True,
            padding=dp(6),
        )
        scroll_sug = ScrollView(do_scroll_x=False)
        self.lista_sugerencias = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
        scroll_sug.add_widget(self.lista_sugerencias)
        self.panel_sugerencias.add_widget(scroll_sug)
        izq.add_widget(self.panel_sugerencias)
        
        # Lista principal: Productos escaneados / agregados al carrito (tarjetas como en tu foto)
        self.lbl_estado_carrito = e.etiqueta("Escanea un producto o búscalo arriba para iniciar la venta", "pequeno", e.TEXTO_TENUE)
        izq.add_widget(self.lbl_estado_carrito)

        scroll_carrito = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.lista_carrito = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12), padding=(0, dp(4)))
        scroll_carrito.add_widget(self.lista_carrito)
        izq.add_widget(scroll_carrito)

        raiz.add_widget(izq)

        # ================= COLUMNA DERECHA: RESUMEN VENTA (35%) =================
        der = MDCard(
            style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO,
            theme_line_color="Custom", line_color=e.BORDE, radius=[dp(16)],
            orientation="vertical", size_hint_x=0.35, padding=dp(22), spacing=dp(14)
        )

        der.add_widget(e.etiqueta("Resumen Venta", "titulo", negrita=True))
        der.add_widget(e.separador())

        # Filas de montos (Subtotal, Descuento, Total estimado)
        self.lbl_subtotal = self._fila_resumen(der, "Subtotal", "$0")
        self.lbl_descuento = self._fila_resumen(der, "Descuento", "$0")
        self.lbl_estimado = self._fila_resumen(der, "Total estimado", "$0")

        der.add_widget(e.separador())

        # Fila Total grande
        fila_total = MDBoxLayout(size_hint_y=None, height=dp(42))
        fila_total.add_widget(e.etiqueta("Total", "grande", negrita=True))
        self.lbl_total = e.etiqueta("$0", "titulo", color=e.ACENTO, negrita=True, halign="right")
        fila_total.add_widget(self.lbl_total)
        der.add_widget(fila_total)

        # Selector de Medio de Pago
        der.add_widget(e.etiqueta("Medio de pago", "etiqueta", e.TEXTO_TENUE, negrita=True))
        self.seg_pago = e.Segmentado(
            None,
            [("efectivo", "Efectivo"), ("tarjeta", "Tarjeta / MP"), ("transferencia", "Transf.")],
            self._cambiar_medio_pago,
            activo="efectivo",
        )
        der.add_widget(self.seg_pago)

        # Espacio flexible para empujar los botones abajo
        der.add_widget(BoxLayout())

        # Botón limpiar carrito
        der.add_widget(e.boton("Limpiar carrito", self._limpiar_carrito, tipo="borde", alto=dp(38)))

        # Botón principal Procesar Venta (con el verde ACENTO de SmartCost)
        self.btn_procesar = e.boton("Procesar Venta", self._iniciar_cobro, tipo="primario", alto=dp(50))
        der.add_widget(self.btn_procesar)

        raiz.add_widget(der)
        self.add_widget(raiz)

    def _fila_resumen(self, contenedor, titulo, valor_inicial):
        fila = MDBoxLayout(size_hint_y=None, height=dp(28))
        fila.add_widget(e.etiqueta(titulo, "cuerpo", e.TEXTO))
        lbl_val = e.etiqueta(valor_inicial, "cuerpo", e.TITULO, negrita=True, halign="right")
        fila.add_widget(lbl_val)
        contenedor.add_widget(fila)
        return lbl_val

    # ---------- LÓGICA DE ESCANEO Y BÚSQUEDA ----------

    def _buscar_todo_pos(self, q):
        """Combina productos de reventa (SQLite POS) y preparados (storage.get_platos)."""
        db = pos_service.obtener_db()
        resultados = list(db.buscar_productos_pos(q))
        termino = (q or "").strip().lower()
        for plato in storage.get_platos():
            nombre = plato.get("nombre", "")
            sku_plato = f"PLAT-{plato['id']}"
            if not termino or termino in nombre.lower() or termino in sku_plato.lower():
                resultados.append({
                    "id": -int(plato["id"]),
                    "plato_id": plato["id"],
                    "es_plato": True,
                    "nombre": f"{nombre} (Preparado)",
                    "codigo_barra": sku_plato,
                    "stock_actual": 999,
                    "precio_venta": plato.get("precio_venta", 0),
                })
        return resultados

    def _al_presionar_enter(self, campo):
        texto = (campo.text or "").strip()
        if not texto:
            return
        resultados = self._buscar_todo_pos(texto)
        if resultados:
            self._agregar_al_carrito(resultados[0])
            campo.text = ""
            self._ocultar_sugerencias()
        Clock.schedule_once(lambda *_: self._enfocar_buscador(), 0.05)

    def _al_escribir_busqueda(self, campo, texto):
        q = (texto or "").strip()
        if len(q) < 2:
            self._ocultar_sugerencias()
            return
        self._actualizar_resultados(q)

    def _actualizar_resultados(self, q):
        if not q:
            self._ocultar_sugerencias()
            return
        resultados = self._buscar_todo_pos(q)
        self.lista_sugerencias.clear_widgets()
        if not resultados:
            self._ocultar_sugerencias()
            return

        for prod in resultados[:6]:
            stock_col = "Receta" if prod.get("es_plato") else f"Stock: {prod['stock_actual']}"
            fila = e.fila_tabla(
                [
                    e.celda(f"{prod['nombre']}  [color=#71717A]({prod['codigo_barra']})[/color]", markup=True),
                    e.celda(stock_col, ancho=dp(90), color=e.TEXTO_TENUE, estilo="pequeno"),
                    e.celda(e.pesos(prod["precio_venta"]), ancho=dp(90), alin="right", negrita=True, color=e.ACENTO),
                ],
                al_tocar=lambda p=prod: self._seleccionar_sugerencia(p),
                alto_min=dp(38),
                relleno=dp(10),
            )
            self.lista_sugerencias.add_widget(fila)

        self.panel_sugerencias.height = min(dp(190), dp(42) * len(resultados[:6]) + dp(12))
        self.panel_sugerencias.opacity = 1
        self.panel_sugerencias.disabled = False

    def _seleccionar_sugerencia(self, prod):
        self._agregar_al_carrito(prod)
        self.campo_busqueda.text = ""
        self._ocultar_sugerencias()
        Clock.schedule_once(lambda *_: self._enfocar_buscador(), 0.05)

    def _ocultar_sugerencias(self):
        self.panel_sugerencias.height = dp(0)
        self.panel_sugerencias.opacity = 0
        self.panel_sugerencias.disabled = True

    # ---------- CARRITO DE COMPRAS ----------

    def _agregar_al_carrito(self, prod):
        pid = prod["id"]
        if pid in self.carrito:
            self.carrito[pid]["cantidad"] += 1
        else:
            self.carrito[pid] = {"producto": prod, "cantidad": 1}
        self._refrescar_carrito()

    def _modificar_cantidad(self, pid, delta):
        if pid not in self.carrito:
            return
        nueva = self.carrito[pid]["cantidad"] + delta
        if nueva <= 0:
            del self.carrito[pid]
        else:
            self.carrito[pid]["cantidad"] = nueva
        self._refrescar_carrito()
        self._enfocar_buscador()

    def _limpiar_carrito(self):
        self.carrito.clear()
        self.descuento = Decimal("0")
        self._refrescar_carrito()
        self._enfocar_buscador()

    def _refrescar_carrito(self):
        self.lista_carrito.clear_widgets()
        subtotal = Decimal("0")
        total_items = 0

        for pid, entry in self.carrito.items():
            prod = entry["producto"]
            cant = entry["cantidad"]
            precio_u = Decimal(str(prod["precio_venta"]))
            total_linea = precio_u * Decimal(cant)
            subtotal += total_linea
            total_items += cant

            # Tarjeta blanca idéntica a tu mockup
            card = MDCard(
                style="outlined", theme_bg_color="Custom", md_bg_color=e.BLANCO,
                theme_line_color="Custom", line_color=e.BORDE, radius=[dp(14)],
                orientation="horizontal", size_hint_y=None, height=dp(84),
                padding=(dp(16), dp(12)), spacing=dp(14)
            )

            # Ícono de producto en caja suave
            caja_icono = MDBoxLayout(
                size_hint=(None, None), size=(dp(54), dp(54)),
                md_bg_color=e.ACENTO_FONDO, radius=[dp(10)], pos_hint={"center_y": 0.5}
            )
            caja_icono.add_widget(MDIcon(icon="package-variant", theme_text_color="Custom", text_color=e.ACENTO, pos_hint={"center_x": 0.5, "center_y": 0.5}))
            card.add_widget(caja_icono)

            # Nombre + SKU + En stock
            info = MDBoxLayout(orientation="vertical", pos_hint={"center_y": 0.5}, adaptive_height=True, spacing=dp(3))
            info.add_widget(e.etiqueta(prod["nombre"], "subtitulo", e.TITULO, negrita=True))
            stock_txt = f"En stock ({prod['stock_actual']})" if prod["stock_actual"] > 0 else "Sin stock"
            info.add_widget(e.etiqueta(f"SKU: {prod['codigo_barra']} • {stock_txt}", "pequeno", e.TEXTO_TENUE))
            card.add_widget(info)

            # Controles - / cantidad / +
            controles = MDBoxLayout(size_hint=(None, None), size=(dp(116), dp(36)), spacing=dp(4), pos_hint={"center_y": 0.5})
            btn_menos = MDIconButton(icon="minus-circle-outline", theme_text_color="Custom", text_color=e.TEXTO)
            btn_menos.bind(on_release=lambda *_, i=pid: self._modificar_cantidad(i, -1))
            lbl_cant = e.etiqueta(str(cant), "subtitulo", e.TITULO, negrita=True, halign="center")
            btn_mas = MDIconButton(icon="plus-circle-outline", theme_text_color="Custom", text_color=e.ACENTO)
            btn_mas.bind(on_release=lambda *_, i=pid: self._modificar_cantidad(i, 1))
            controles.add_widget(btn_menos)
            controles.add_widget(lbl_cant)
            controles.add_widget(btn_mas)
            card.add_widget(controles)

            # Precio total de la línea
            lbl_precio = e.etiqueta(e.pesos(total_linea), "grande", e.TITULO, negrita=True, halign="right", size_hint_x=None, width=dp(110))
            lbl_precio.pos_hint = {"center_y": 0.5}
            card.add_widget(lbl_precio)

            self.lista_carrito.add_widget(card)

        total_final = max(Decimal("0"), subtotal - self.descuento)
        self.lbl_subtotal.text = e.pesos(subtotal)
        self.lbl_descuento.text = e.pesos(self.descuento)
        self.lbl_estimado.text = e.pesos(total_final)
        self.lbl_total.text = e.pesos(total_final)
        self.lbl_estado_carrito.text = (
            f"{total_items} producto(s) en la venta actual"
            if total_items else "Escanea un producto o búscalo arriba para iniciar la venta"
        )

    def _cambiar_medio_pago(self, clave):
        self.medio_pago = clave
        self._enfocar_buscador()

    # ---------- COBRO, CALCULADORA DE VUELTO Y MERCADO PAGO ----------

    def _total_actual(self):
        subtotal = sum(
            Decimal(str(x["producto"]["precio_venta"])) * Decimal(x["cantidad"])
            for x in self.carrito.values()
        )
        return max(Decimal("0"), subtotal - self.descuento)

    def _iniciar_cobro(self):
        if not self.carrito:
            return
        total = self._total_actual()
        if self.medio_pago == "efectivo":
            self._abrir_modal_efectivo(total)
        else:
            self._abrir_modal_terminal(total)

    def _abrir_modal_efectivo(self, total):
        modal = ModalView(size_hint=(None, None), size=(dp(420), dp(360)), background_color=(0, 0, 0, 0))
        caja = MDCard(
            style="filled", theme_bg_color="Custom", md_bg_color=e.BLANCO,
            radius=[dp(16)], orientation="vertical", padding=dp(24), spacing=dp(14)
        )
        caja.add_widget(e.etiqueta("Pago en Efectivo — Vuelto", "titulo", negrita=True))
        caja.add_widget(e.etiqueta(f"Total a cobrar: {e.pesos(total)}", "grande", e.ACENTO, negrita=True))

        campo_pago = MDTextField(hint_text="¿Con cuánto paga el cliente? (ej. 20000)", input_filter="int", mode="outlined")
        lbl_vuelto = e.etiqueta("Vuelto a entregar: $0", "grande", e.VERDE, negrita=True)
        lbl_error = e.etiqueta("", "pequeno", e.ROJO)

        def calcular_vuelto(*_):
            txt = (campo_pago.text or "").strip()
            if not txt:
                lbl_vuelto.text = "Vuelto a entregar: $0"
                lbl_error.text = ""
                return
            pagado = Decimal(txt)
            vuelto = pagado - total
            if vuelto < 0:
                lbl_vuelto.text = f"Faltan: {e.pesos(abs(vuelto))}"
                lbl_vuelto.text_color = e.ROJO
            else:
                lbl_vuelto.text = f"Vuelto a entregar: {e.pesos(vuelto)}"
                lbl_vuelto.text_color = e.VERDE
                lbl_error.text = ""

        campo_pago.bind(text=calcular_vuelto)
        caja.add_widget(campo_pago)
        caja.add_widget(lbl_vuelto)
        caja.add_widget(lbl_error)
        caja.add_widget(BoxLayout())

        botones = MDBoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        botones.add_widget(e.boton("Cancelar", modal.dismiss, tipo="borde", alto=dp(42)))

        def confirmar():
            txt = (campo_pago.text or "").strip()
            pagado = Decimal(txt) if txt else total
            if pagado < total:
                lbl_error.text = "El monto recibido es menor al total de la venta."
                return
            modal.dismiss()
            self._finalizar_venta_db()

        botones.add_widget(e.boton("Confirmar Venta", confirmar, tipo="primario", alto=dp(42)))
        caja.add_widget(botones)
        modal.add_widget(caja)
        modal.open()
        Clock.schedule_once(lambda *_: setattr(campo_pago, "focus", True), 0.1)

    def _abrir_modal_terminal(self, total):
        es_transferencia = self.medio_pago == "transferencia"
        titulo_mp = "Datos para Transferencia" if es_transferencia else "Terminal Mercado Pago / Tarjeta"
        alto_modal = dp(430) if es_transferencia else dp(310)

        modal = ModalView(size_hint=(None, None), size=(dp(440), alto_modal), background_color=(0, 0, 0, 0))
        caja = MDBoxLayout(
            md_bg_color=e.BLANCO, radius=[dp(16)],
            orientation="vertical", padding=dp(24), spacing=dp(12)
        )
        caja.add_widget(e.etiqueta(titulo_mp, "titulo", negrita=True))
        caja.add_widget(e.etiqueta(f"Total a transferir: {e.pesos(total)}" if es_transferencia else f"Monto enviado a cobro: {e.pesos(total)}", "grande", e.ACENTO, negrita=True))

        if es_transferencia:
            datos = tienda_service.obtener_datos_tienda()
            if datos.get("numero_cuenta") or datos.get("rut"):
                ficha = MDBoxLayout(
                    md_bg_color=e.FONDO, line_color=e.BORDE, line_width=1, radius=[dp(10)],
                    orientation="vertical", adaptive_height=True, padding=dp(14), spacing=dp(4)
                )
                if datos.get("nombre_tienda"):
                    ficha.add_widget(e.etiqueta(datos["nombre_tienda"], "subtitulo", e.TITULO, negrita=True))
                for etiqueta_campo, clave in (
                    ("Titular", "titular"),
                    ("RUT", "rut"),
                    ("Banco", "banco"),
                    ("Tipo", "tipo_cuenta"),
                    ("N° Cuenta", "numero_cuenta"),
                    ("Correo", "correo"),
                ):
                    if datos.get(clave):
                        ficha.add_widget(e.etiqueta(f"{etiqueta_campo}: {datos[clave]}", "cuerpo", e.TEXTO))
                caja.add_widget(ficha)
            else:
                caja.add_widget(e.etiqueta(
                    "Aún no has configurado los datos de transferencia de tu local.",
                    "cuerpo", e.AMBAR_TEXTO
                ))
                caja.add_widget(e.boton(
                    "Ir a Ajustes para agregar datos",
                    lambda: (modal.dismiss(), setattr(self.manager, "current", "ajustes")),
                    tipo="borde", alto=dp(38)
                ))
        else:
            caja.add_widget(e.etiqueta(
                "Ingresa el monto en tu máquina Mercado Pago antes de cerrar la venta.",
                "cuerpo", e.TEXTO
            ))

        caja.add_widget(BoxLayout())

        botones = MDBoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        botones.add_widget(e.boton("Cancelar", modal.dismiss, tipo="borde", alto=dp(42)))
        botones.add_widget(e.boton("Transferencia Recibida" if es_transferencia else "Pago Aprobado", lambda: (modal.dismiss(), self._finalizar_venta_db()), tipo="primario", alto=dp(42)))
        caja.add_widget(botones)
        modal.add_widget(caja)
        modal.open()

    def _finalizar_venta_db(self):
        db = pos_service.obtener_db()
        items_productos = []
        items_platos = []
        for pid, entry in self.carrito.items():
            prod = entry["producto"]
            item_dict = {
                "insumo_id": abs(pid),
                "cantidad": entry["cantidad"],
                "precio_unitario": prod["precio_venta"],
                "nombre": prod["nombre"],
            }
            if prod.get("es_plato") or pid < 0:
                items_platos.append(item_dict)
            else:
                items_productos.append(item_dict)

        if items_productos:
            db.procesar_carrito_pos(items_productos, medio_pago=self.medio_pago, descuento_total=self.descuento)
            pos_service.descontar_stock_en_productos(items_productos)

        if items_platos:
            from models import storage
            from datetime import datetime
            ventas = storage.get_ventas() if hasattr(storage, "get_ventas") else []
            subtotal_platos = sum(i["cantidad"] * i["precio_unitario"] for i in items_platos)
            desc = self.descuento if not items_productos else 0
            total_platos = max(0, subtotal_platos - desc)
            nueva_venta = {
                "id": (ventas[-1]["id"] + 1) if ventas else 1,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "medio_pago": self.medio_pago,
                "descuento": desc,
                "total": total_platos,
                "items": [
                    {
                        "nombre": i["nombre"],
                        "cantidad": i["cantidad"],
                        "precio_unitario": i["precio_unitario"],
                        "subtotal": i["cantidad"] * i["precio_unitario"],
                    }
                    for i in items_platos
                ],
            }
            if hasattr(storage, "add_venta"):
                storage.add_venta(nueva_venta)
            elif hasattr(storage, "guardar_ventas"):
                ventas.append(nueva_venta)
                storage.guardar_ventas(ventas)

        self._limpiar_carrito()
        self.lbl_estado_carrito.text = "✓ Venta procesada y registrada en el historial"
    # ---------- VINCULAR CÓDIGO DE BARRAS E HISTORIAL ----------

    def _abrir_modal_vincular(self):
        db = pos_service.obtener_db()
        productos = db.buscar_productos_pos("")
        if not productos:
            return
        seleccionado = {"id": productos[0]["id"]}

        modal = ModalView(size_hint=(None, None), size=(dp(440), dp(340)), background_color=(0, 0, 0, 0))
        caja = MDCard(
            style="filled", theme_bg_color="Custom", md_bg_color=e.BLANCO,
            radius=[dp(16)], orientation="vertical", padding=dp(24), spacing=dp(12)
        )
        caja.add_widget(e.etiqueta("Vincular Código de Barras", "titulo", negrita=True))
        caja.add_widget(e.etiqueta(f"Producto actual: {productos[0]['nombre']} (ID {productos[0]['id']})", "cuerpo", e.TEXTO))

        campo_id = MDTextField(text=str(productos[0]["id"]), hint_text="ID del producto", input_filter="int", mode="outlined")
        campo_cod = MDTextField(hint_text="Escanea el código de barras aquí...", mode="outlined")
        lbl_msg = e.etiqueta("", "pequeno", e.ROJO)

        caja.add_widget(campo_id)
        caja.add_widget(campo_cod)
        caja.add_widget(lbl_msg)
        caja.add_widget(BoxLayout())

        def guardar():
            try:
                db.asignar_codigo_barra(int(campo_id.text), campo_cod.text)
                modal.dismiss()
                self._enfocar_buscador()
            except Exception as err:
                lbl_msg.text = str(err)

        botones = MDBoxLayout(size_hint_y=None, height=dp(42), spacing=dp(10))
        botones.add_widget(e.boton("Cerrar", modal.dismiss, tipo="borde", alto=dp(40)))
        botones.add_widget(e.boton("Guardar Código", guardar, tipo="primario", alto=dp(40)))
        caja.add_widget(botones)
        modal.add_widget(caja)
        modal.open()
        Clock.schedule_once(lambda *_: setattr(campo_cod, "focus", True), 0.1)

    def _abrir_historial(self):
        db = pos_service.obtener_db()
        ventas = db.historial_ventas_pos(25)
        modal = ModalView(size_hint=(0.75, 0.78), background_color=(0, 0, 0, 0))
        caja = MDCard(
            style="filled", theme_bg_color="Custom", md_bg_color=e.BLANCO,
            radius=[dp(16)], orientation="vertical", padding=dp(24), spacing=dp(12)
        )
        top = MDBoxLayout(size_hint_y=None, height=dp(40))
        top.add_widget(e.etiqueta("Historial de Ventas (Local / Offline)", "titulo", negrita=True))
        top.add_widget(e.boton("Cerrar", modal.dismiss, tipo="borde", alto=dp(36), ancho=dp(100)))
        caja.add_widget(top)

        scroll = ScrollView(do_scroll_x=False)
        lista = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6))
        if not ventas:
            lista.add_widget(e.etiqueta("Aún no hay ventas registradas.", "cuerpo", e.TEXTO_TENUE))
        for v in ventas:
            lista.add_widget(e.fila_tabla([
                e.celda(v["vendido_en"][:16].replace("T", " "), ancho=dp(135), estilo="pequeno", color=e.TEXTO_TENUE),
                e.celda(v["detalle"] or "", estilo="cuerpo"),
                e.celda(v["medio_pago"].upper(), ancho=dp(100), estilo="etiqueta", color=e.ACENTO, negrita=True),
                e.celda(e.pesos(v["total_ticket"]), ancho=dp(100), alin="right", negrita=True),
            ], alto_min=dp(44)))
            lista.add_widget(e.separador())
        scroll.add_widget(lista)
        caja.add_widget(scroll)
        modal.add_widget(caja)
        modal.open()