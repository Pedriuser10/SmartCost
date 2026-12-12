"""Pruebas de compras e inventario de productos (etapa 10). Solo carpetas temporales."""
import hashlib
import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import compras, mermas, productos, rutas  # noqa: E402
from services import inventario_productos as inv, perdidas  # noqa: E402

HOY = date(2026, 12, 12)
COCA = {"nombre": "Coca-Cola", "costo": "600", "precio_venta": "1200", "unidad_venta": "lata",
        "stock": "10", "stock_minimo": "6"}


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        self.coca = productos.crear(COCA)

    def tearDown(self):
        self._tmp.cleanup()

    def comprar(self, cantidad, total, fecha="12-12-2026", producto=None):
        return inv.registrar_compra((producto or self.coca)["id"], cantidad, total, fecha, "Distribuidora", "",
                                    hoy=HOY, usuario="dueno")

    def producto(self):
        return productos.obtener(self.coca["id"])


class TestCompra(Base):
    def test_suma_stock_y_usa_el_costo_de_la_ultima_compra(self):
        r = self.comprar("10", "$7.000")
        p = self.producto()
        self.assertEqual((p["stock"], p["costo"], p["costo_promedio"]), (20, 700, 650))
        self.assertEqual((p["costo_fecha"], p["costo_compra_id"]), ("2026-12-12", r["id"]))
        self.assertEqual((r["cantidad"], r["costo_total"], r["costo_unitario"]), ("10", "7000.00", "700.0000"))
        self.assertEqual((r["nombre"], r["unidad"], r["proveedor"], r["anulada"]), ("Coca-Cola", "lata",
                                                                                     "Distribuidora", False))
        self.assertEqual(r["anterior"]["stock"], 10)

    def test_sin_conteo_el_stock_parte_con_la_compra(self):
        p = productos.crear({**COCA, "nombre": "Agua", "stock": ""})
        self.comprar("24", "12000", producto=p)
        self.assertEqual(productos.obtener(p["id"])["stock"], 24)

    def test_compra_con_fecha_anterior_no_pisa_el_costo_nuevo(self):
        self.comprar("10", "7000", fecha="12-12-2026")
        self.comprar("10", "5000", fecha="01-12-2026")
        p = self.producto()
        self.assertEqual(p["costo"], 700)          # sigue la reposición más nueva
        self.assertEqual(p["stock"], 30)
        self.assertEqual(D(str(p["costo_promedio"])).quantize(D("0.01")), D("600.00"))  # (20·650 + 10·500)/30

    def test_con_stock_negativo_el_promedio_es_el_de_la_compra(self):
        productos.mover_stock(self.coca["id"], -12)
        self.comprar("6", "4200")
        p = self.producto()
        self.assertEqual((p["stock"], p["costo_promedio"]), (4, 700))

    def test_costo_unitario_con_decimales(self):
        self.comprar("3", "1000")
        self.assertEqual(self.producto()["costo"], 333.3333)

    def test_compra_gratis_vale(self):
        self.comprar("2", "0")
        self.assertEqual(self.producto()["costo"], 0)

    def test_errores_no_guardan_nada(self):
        antes = self.producto()
        for cantidad, total, fecha in (("0", "100", ""), ("2", "-5", ""), ("2", "abc", ""), ("2", "100", "31-12-2026")):
            with self.assertRaises(compras.ErrorCompra, msg=(cantidad, total, fecha)):
                self.comprar(cantidad, total, fecha)
        with self.assertRaises(compras.ErrorCompra):
            inv.registrar_compra(999, "1", "100", "", hoy=HOY)
        self.assertEqual(compras.listar(), [])
        self.assertEqual(self.producto(), antes)

    def test_archivo_danado_no_se_sobrescribe(self):
        with open(compras.archivo(), "w", encoding="utf-8") as f:
            f.write("{roto")
        huella = _sha(compras.archivo())
        with self.assertRaises(compras.ErrorCompra):
            self.comprar("1", "700")
        self.assertEqual(_sha(compras.archivo()), huella)
        self.assertEqual(self.producto()["stock"], 10)

    def test_cambiar_el_costo_a_mano_lo_desliga_de_la_compra(self):
        self.comprar("10", "7000")
        productos.actualizar(self.coca["id"], {**COCA, "costo": "750", "stock": "20"})
        p = self.producto()
        self.assertEqual((p["costo"], p["costo_compra_id"], p["costo_fecha"]), (750, None, None))
        # editar otro campo sin tocar el costo no lo desliga
        r = self.comprar("1", "800")
        productos.actualizar(self.coca["id"], {**COCA, "costo": "800", "precio_venta": "1300", "stock": "21"})
        self.assertEqual(self.producto()["costo_compra_id"], r["id"])


class TestAnular(Base):
    def test_anular_deshace_stock_costo_y_promedio(self):
        antes = self.producto()
        r = self.comprar("10", "7000")
        inv.anular_compra(r["id"], usuario="dueno")
        p = self.producto()
        self.assertEqual((p["stock"], p["costo"], p["costo_compra_id"]), (10, 600, None))
        self.assertIsNone(antes.get("costo_promedio"))           # antes valía el costo de la ficha, 600
        self.assertEqual(productos.costo_promedio(p), D(600))
        a = compras.obtener(r["id"])
        self.assertTrue(a["anulada"])
        self.assertEqual(a["anulada_por"], "dueno")

    def test_anular_la_ultima_vuelve_al_costo_de_la_anterior(self):
        r1 = self.comprar("10", "7000")
        r2 = self.comprar("10", "8000")
        inv.anular_compra(r2["id"])
        p = self.producto()
        self.assertEqual((p["stock"], p["costo"], p["costo_compra_id"]), (20, 700, r1["id"]))
        self.assertEqual(p["costo_promedio"], 650)

    def test_anular_una_antigua_no_cambia_el_costo_vigente(self):
        r1 = self.comprar("10", "7000")
        r2 = self.comprar("10", "8000")
        inv.anular_compra(r1["id"])
        p = self.producto()
        self.assertEqual((p["stock"], p["costo"], p["costo_compra_id"]), (20, 800, r2["id"]))
        # y anular después la vigente salta la anulada y vuelve al costo de antes de ambas
        inv.anular_compra(r2["id"])
        p = self.producto()
        self.assertEqual((p["stock"], p["costo"], p["costo_compra_id"]), (10, 600, None))

    def test_si_el_conteo_empezo_con_la_compra_vuelve_a_sin_conteo(self):
        p = productos.crear({**COCA, "nombre": "Agua", "stock": ""})
        r = self.comprar("24", "12000", producto=p)
        inv.anular_compra(r["id"])
        self.assertIsNone(productos.obtener(p["id"])["stock"])

    def test_no_se_anula_dos_veces(self):
        r = self.comprar("10", "7000")
        inv.anular_compra(r["id"])
        with self.assertRaises(compras.ErrorCompra):
            inv.anular_compra(r["id"])
        self.assertEqual(self.producto()["stock"], 10)

    def test_producto_eliminado_solo_se_marca(self):
        r = self.comprar("10", "7000")
        productos.eliminar(self.coca["id"])
        inv.anular_compra(r["id"])
        self.assertTrue(compras.obtener(r["id"])["anulada"])

    def test_las_anuladas_no_suman_al_gasto(self):
        self.comprar("10", "7000")
        r = self.comprar("10", "8000")
        inv.anular_compra(r["id"])
        self.assertEqual(inv.gastado(compras.listar()), D("7000"))


class TestMermasDescuentan(Base):
    def test_registrar_corregir_y_eliminar_mueven_el_stock(self):
        r = perdidas.registrar(mermas.PRODUCTO, self.coca["id"], "4", "vencido", "", "", hoy=HOY)
        self.assertTrue(r["descuenta_stock"])
        self.assertEqual(self.producto()["stock"], 6)
        perdidas.corregir(r["id"], "1", "vencido", "", "", hoy=HOY)
        self.assertEqual(self.producto()["stock"], 9)
        perdidas.eliminar(r["id"])
        self.assertEqual(self.producto()["stock"], 10)

    def test_puede_quedar_negativo(self):
        perdidas.registrar(mermas.PRODUCTO, self.coca["id"], "12", "faltante", "", "", hoy=HOY)
        self.assertEqual(self.producto()["stock"], -2)
        self.assertEqual(inv.resumen()["negativos"], 1)

    def test_sin_conteo_no_cambia(self):
        p = productos.crear({**COCA, "nombre": "Agua", "stock": ""})
        perdidas.registrar(mermas.PRODUCTO, p["id"], "2", "roto", "", "", hoy=HOY)
        self.assertIsNone(productos.obtener(p["id"])["stock"])

    def test_mermas_antiguas_no_mueven_el_stock(self):
        vieja = mermas.crear(mermas.PRODUCTO, self.coca["id"], "Coca-Cola", "lata", 600, False, "3", "vencido", "",
                             "", hoy=HOY)  # como las de la etapa 7: sin descuenta_stock
        perdidas.corregir(vieja["id"], "5", "vencido", "", "", hoy=HOY)
        perdidas.eliminar(vieja["id"])
        self.assertEqual(self.producto()["stock"], 10)

    def test_preparados_no_tocan_productos(self):
        antes = productos.cargar()
        with self.assertRaises(mermas.ErrorMerma):
            perdidas.registrar(mermas.PREPARADO, 999, "1", "vencido", "", "", hoy=HOY)
        self.assertEqual(productos.cargar(), antes)


class TestConsultas(Base):
    def test_valor_y_resumen(self):
        productos.crear({**COCA, "nombre": "Agua", "stock": ""})
        productos.crear({**COCA, "nombre": "Jugo", "stock": "0"})
        self.comprar("10", "7000")
        res = inv.resumen()
        self.assertEqual(res["valor"], D(20 * 650))
        self.assertEqual((res["total"], res["contados"], res["agotados"], res["negativos"]), (3, 2, 1, 0))

    def test_movimientos_del_producto(self):
        r = self.comprar("10", "7000", fecha="10-12-2026")
        perdidas.registrar(mermas.PRODUCTO, self.coca["id"], "2", "roto", "11-12-2026", "", hoy=HOY)
        inv.anular_compra(r["id"])
        movs = inv.movimientos(self.coca["id"])
        self.assertEqual([(m[1], m[3]) for m in movs], [("merma", D(-2)), ("compra", D(0))])
        self.assertEqual(movs[1][2], "Compra anulada")

    def test_vista_previa(self):
        unitario, margen = inv.vista_previa(self.producto(), "10", "$8.400")
        self.assertEqual(unitario, D("840"))
        self.assertEqual(margen.quantize(D("0.1")), D("16.7"))   # sobre el precio sin IVA (etapa 11)
        self.assertIsNone(inv.vista_previa(self.producto(), "", "100"))


if __name__ == "__main__":
    unittest.main()
