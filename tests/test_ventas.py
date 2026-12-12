"""Pruebas de ventas e IVA (etapa 11). Solo carpetas temporales."""
import hashlib
import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import productos, rutas, storage, ventas as V  # noqa: E402
from services import impuestos, inventario_productos as inv, permisos, ventas  # noqa: E402

HOY = date(2026, 12, 12)
C = D("0.01")


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        storage.add_insumo("Carne molida", "kg", 6500, 0.05)
        storage.add_insumo("Pescado", "8kg", 120000, 0)
        ins = {i["nombre"]: i for i in storage.get_insumos()}
        self.burger = storage.add_plato("Hamburguesa", 4500, 800)       # costo 0,15×6.500×1,05 + 800 = 1.823,75
        storage.add_insumo_a_plato(self.burger, ins["Carne molida"]["id"], 0.15)
        self.ceviche = storage.add_plato("Ceviche", 12000, 0)            # unidad «8kg» sin confirmar: aproximado
        storage.add_insumo_a_plato(self.ceviche, ins["Pescado"]["id"], 0.2)
        self.coca = productos.crear({"nombre": "Coca-Cola", "costo": 650, "precio_venta": 1200, "unidad_venta": "lata",
                                     "stock": 10})

    def tearDown(self):
        self._tmp.cleanup()

    def vender(self, *pedido, fecha=""):
        return ventas.registrar(list(pedido), fecha, "", hoy=HOY, usuario="dueno")

    def stock(self):
        return productos.obtener(self.coca["id"])["stock"]


class TestImpuestos(unittest.TestCase):
    def test_neto_iva_y_margen(self):
        self.assertEqual(impuestos.neto(1190), D(1000))
        self.assertEqual(impuestos.iva(1190), D(190))
        self.assertEqual(impuestos.margen(1190, 600), D(40))
        self.assertEqual(impuestos.margen(0, 600), D(0))


class TestPermisos(unittest.TestCase):
    def test_solo_propietario_y_administrador_venden(self):
        quien = {r: permisos.puede(permisos.VENDER, r) for r in permisos.ROLES}
        self.assertEqual(quien, {permisos.PROPIETARIO: True, permisos.ADMINISTRADOR: True,
                                 permisos.EDITOR: False, permisos.LECTOR: False})


class TestRegistrar(Base):
    def test_venta_con_producto_y_preparado(self):
        r = self.vender((V.PRODUCTO, self.coca["id"], "2"), (V.PREPARADO, self.burger, "1"))
        self.assertEqual(len(r["lineas"]), 2)
        self.assertEqual(r["total"], "6900.00")
        self.assertEqual(D(r["neto"]), (D(6900) / D("1.19")).quantize(C))
        self.assertEqual(D(r["neto"]) + D(r["iva"]), D(6900))
        self.assertEqual(r["costo"], "3123.75")                          # 2 × 650 + 1.823,75
        self.assertEqual(D(r["utilidad"]), D(r["neto"]) - D("3123.75"))
        self.assertEqual(self.stock(), 8)                                # el producto descuenta
        lineas = {l["tipo"]: l for l in r["lineas"]}
        self.assertTrue(lineas[V.PRODUCTO]["descuenta_stock"])
        self.assertFalse(lineas[V.PREPARADO]["descuenta_stock"])        # los ingredientes no
        self.assertFalse(r["aproximado"])
        self.assertEqual(r["usuario"], "dueno")

    def test_repetidos_se_suman_en_una_linea(self):
        r = self.vender((V.PRODUCTO, self.coca["id"], "1"), (V.PRODUCTO, self.coca["id"], "2"))
        self.assertEqual([l["cantidad"] for l in r["lineas"]], ["3"])
        self.assertEqual(self.stock(), 7)

    def test_preparado_sin_confirmar_queda_aproximado(self):
        r = self.vender((V.PREPARADO, self.ceviche, "1"))
        self.assertTrue(r["aproximado"])

    def test_producto_al_costo_promedio(self):
        inv.registrar_compra(self.coca["id"], "10", "8000", "", hoy=HOY)  # promedio (10·650 + 10·800)/20 = 725
        r = self.vender((V.PRODUCTO, self.coca["id"], "1"))
        self.assertEqual(r["lineas"][0]["costo_unitario"], "725.0000")

    def test_stock_negativo_se_permite_y_sin_conteo_no_cambia(self):
        self.vender((V.PRODUCTO, self.coca["id"], "12"))
        self.assertEqual(self.stock(), -2)
        agua = productos.crear({"nombre": "Agua", "costo": 300, "precio_venta": 800})
        self.vender((V.PRODUCTO, agua["id"], "1"))
        self.assertIsNone(productos.obtener(agua["id"])["stock"])

    def test_errores_no_guardan_ni_mueven_nada(self):
        casos = [[], [(V.PRODUCTO, self.coca["id"], "0")], [(V.PRODUCTO, 999, "1")],
                 [(V.PRODUCTO, self.coca["id"], "abc")]]
        for pedido in casos:
            with self.assertRaises(V.ErrorVenta, msg=str(pedido)):
                ventas.registrar(pedido, "", "", hoy=HOY)
        with self.assertRaises(V.ErrorVenta):
            self.vender((V.PRODUCTO, self.coca["id"], "1"), fecha="31-12-2026")
        self.assertEqual(V.listar(), [])
        self.assertEqual(self.stock(), 10)

    def test_archivo_danado_no_se_sobrescribe(self):
        with open(V.archivo(), "w", encoding="utf-8") as f:
            f.write("[1, 2")
        huella = _sha(V.archivo())
        with self.assertRaises(V.ErrorVenta):
            self.vender((V.PRODUCTO, self.coca["id"], "1"))
        self.assertEqual(_sha(V.archivo()), huella)
        self.assertEqual(self.stock(), 10)

    def test_no_toca_app_json(self):
        antes = _sha(rutas.archivo_app())
        self.vender((V.PREPARADO, self.burger, "3"))
        self.assertEqual(_sha(rutas.archivo_app()), antes)


class TestAnular(Base):
    def test_anular_devuelve_el_stock_y_no_suma(self):
        r = self.vender((V.PRODUCTO, self.coca["id"], "4"), (V.PREPARADO, self.burger, "1"))
        ventas.anular(r["id"], usuario="dueno")
        self.assertEqual(self.stock(), 10)
        a = V.obtener(r["id"])
        self.assertTrue(a["anulada"])
        self.assertEqual(a["anulada_por"], "dueno")
        self.assertEqual(ventas.resumen(V.listar())["ventas"], 0)
        with self.assertRaises(V.ErrorVenta):
            ventas.anular(r["id"])
        self.assertEqual(self.stock(), 10)

    def test_producto_eliminado_solo_se_marca(self):
        r = self.vender((V.PRODUCTO, self.coca["id"], "4"))
        productos.eliminar(self.coca["id"])
        ventas.anular(r["id"])
        self.assertTrue(V.obtener(r["id"])["anulada"])


class TestResumen(Base):
    def test_totales_margen_y_lo_mas_vendido(self):
        self.vender((V.PRODUCTO, self.coca["id"], "2"), (V.PREPARADO, self.burger, "1"))
        self.vender((V.PREPARADO, self.burger, "2"))
        res = ventas.resumen(V.listar())
        self.assertEqual((res["ventas"], res["total"]), (2, D("15900")))
        self.assertEqual(res["ticket_promedio"], D("7950"))
        self.assertEqual(res["margen"], res["utilidad"] / res["neto"] * 100)
        self.assertEqual(res["mas_vendidos"][0][1], "Hamburguesa")      # más utilidad
        self.assertEqual(res["mas_vendidos"][0][2], D(3))

    def test_sin_ventas(self):
        res = ventas.resumen([])
        self.assertEqual((res["ventas"], res["total"], res["margen"], res["ticket_promedio"]), (0, D(0), None, None))


if __name__ == "__main__":
    unittest.main()


class TestCobroYCodigo(Base):
    """Integración del Punto de Venta de Ignacio (2026-12-12): medio de pago, descuento y código de barras."""

    def cobrar(self, *pedido, **cobro):
        return ventas.registrar(list(pedido), "", "", hoy=HOY, usuario="dueno", **cobro)

    def test_descuento_baja_total_neto_y_utilidad(self):
        r = self.cobrar((V.PRODUCTO, self.coca["id"], "2"), medio_pago=V.TARJETA, descuento="$400")
        self.assertEqual((r["subtotal"], r["descuento"], r["total"]), ("2400.00", "400.00", "2000.00"))
        self.assertEqual(D(r["neto"]), (D(2000) / D("1.19")).quantize(C))
        self.assertEqual(D(r["utilidad"]), D(r["neto"]) - D(1300))
        self.assertEqual((r["medio_pago"], r["recibido"], r["vuelto"]), (V.TARJETA, None, None))
        top = ventas.resumen(V.listar())["mas_vendidos"][0]
        self.assertEqual(top[3], D(2000))                     # el descuento se reparte en lo más vendido
        self.assertEqual(ventas.resumen(V.listar())["por_medio"], {V.TARJETA: D(2000)})

    def test_efectivo_guarda_el_vuelto(self):
        r = self.cobrar((V.PRODUCTO, self.coca["id"], "1"), medio_pago=V.EFECTIVO, recibido="5.000")
        self.assertEqual((r["recibido"], r["vuelto"]), ("5000.00", "3800.00"))

    def test_cobros_invalidos_no_guardan_ni_mueven_stock(self):
        for cobro in ({"descuento": "3000"}, {"descuento": "-1"}, {"descuento": "abc"},
                      {"medio_pago": V.EFECTIVO, "recibido": "100"}, {"medio_pago": "cheque"}):
            with self.assertRaises(V.ErrorVenta, msg=str(cobro)):
                self.cobrar((V.PRODUCTO, self.coca["id"], "2"), **cobro)
        self.assertEqual(V.listar(), [])
        self.assertEqual(self.stock(), 10)

    def test_ventas_antiguas_sin_cobro_se_leen_como_efectivo(self):
        r = self.vender((V.PRODUCTO, self.coca["id"], "1"))
        for clave in ("subtotal", "descuento", "medio_pago", "recibido", "vuelto"):
            r.pop(clave)
        self.assertEqual((V.medio(r), V.descuento(r), V.subtotal(r)), (V.EFECTIVO, D(0), D(1200)))

    def test_codigo_de_barras_en_producto_y_caja(self):
        productos.actualizar(self.coca["id"], {**productos.obtener(self.coca["id"]), "codigo_barra": " 7801610 001 "})
        self.assertEqual(productos.obtener(self.coca["id"])["codigo_barra"], "7801610001")
        self.assertEqual(productos.por_codigo("7801610001")["id"], self.coca["id"])
        self.assertIsNone(productos.por_codigo("999"))
        opcion = next(o for o in ventas.opciones() if o.tipo == V.PRODUCTO)
        self.assertEqual(opcion.codigo, "7801610001")
        with self.assertRaises(productos.ErrorProducto):        # no se repite entre productos
            productos.crear({"nombre": "Sprite", "costo": 600, "precio_venta": 1100, "codigo_barra": "7801610001"})
        with self.assertRaises(productos.ErrorProducto):
            productos.crear({"nombre": "Fanta", "costo": 600, "precio_venta": 1100, "codigo_barra": "78/01"})
        fanta = productos.crear({"nombre": "Fanta", "costo": 600, "precio_venta": 1100, "codigo_barra": ""})
        self.assertIsNone(fanta["codigo_barra"])
        sin_clave = {k: v for k, v in productos.obtener(self.coca["id"]).items() if k != "codigo_barra"}
        productos.actualizar(self.coca["id"], sin_clave)        # sin la clave, el código no cambia
        self.assertEqual(productos.obtener(self.coca["id"])["codigo_barra"], "7801610001")
        productos.listar()                                      # el archivo sigue siendo válido


class TestDatosDelLocal(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_guardar_leer_y_no_sobrescribir_si_esta_danado(self):
        from services import tienda_service as T
        self.assertEqual(T.obtener_datos_tienda()["banco"], "")
        self.assertEqual(T.datos_transferencia(), [])
        T.guardar_datos_tienda({"titular": "  Local  de prueba ", "banco": "Banco X", "numero_cuenta": "123",
                                "tipo_cuenta": "Vista", "otra": "no se guarda"})
        self.assertEqual(T.obtener_datos_tienda()["titular"], "Local de prueba")
        self.assertIn(("Cuenta", "Vista 123"), T.datos_transferencia())
        ruta = os.path.join(rutas.datos_dir(), T.NOMBRE_ARCHIVO)
        self.assertEqual(os.stat(ruta).st_mode & 0o777, 0o600)  # datos bancarios: archivo privado
        with open(ruta, "w") as f:
            f.write("{roto")
        antes = _sha(ruta)
        with self.assertRaises(T.ErrorTienda):
            T.guardar_datos_tienda({"titular": "otro"})
        self.assertEqual(_sha(ruta), antes)
        self.assertEqual(T.datos_transferencia(), [])

    def test_solo_propietario_y_admin_ven_ajustes(self):
        quien = {r: permisos.puede_ver("ajustes", r) for r in permisos.ROLES}
        self.assertEqual(quien, {permisos.PROPIETARIO: True, permisos.ADMINISTRADOR: True,
                                 permisos.EDITOR: False, permisos.LECTOR: False})
