"""Pruebas de models/mermas.py y services/perdidas.py (etapa 7). Solo carpetas temporales."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import confirmaciones, mermas, productos, rutas, storage  # noqa: E402
from services import escandallo, perdidas  # noqa: E402

HOY = date(2026, 12, 12)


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
        self.ins = {i["nombre"]: i for i in storage.get_insumos()}
        self.burger = storage.add_plato("Hamburguesa", 4500, 800)
        storage.add_insumo_a_plato(self.burger, self.ins["Carne molida"]["id"], 0.15)
        self.bebida = productos.crear({"nombre": "Bebida lata", "costo": 650, "precio_venta": 1200,
                                       "unidad_venta": "lata"})

    def tearDown(self):
        self._tmp.cleanup()

    def registrar(self, tipo, item_id, cantidad="1", motivo="vencido", fecha="12-12-2026", nota=""):
        return perdidas.registrar(tipo, item_id, cantidad, motivo, fecha, nota, hoy=HOY)


class TestCostos(Base):
    def test_producto_usa_su_costo_de_compra(self):
        r = self.registrar(mermas.PRODUCTO, self.bebida["id"], "3")
        self.assertEqual((r["nombre"], r["unidad"], r["costo_total"]), ("Bebida lata", "lata", "1950.00"))

    def test_preparado_usa_el_costo_del_escandallo(self):
        esperado = escandallo.calcular(storage.get_plato(self.burger)).costo
        r = self.registrar(mermas.PREPARADO, self.burger, "2")
        self.assertEqual(D(r["costo_total"]), (esperado * 2).quantize(D("0.01")))
        self.assertFalse(r["aproximado"], "«kg» se costea bien aunque no esté confirmado")
        ceviche = storage.add_plato("Ceviche", 12000, 0)
        storage.add_insumo_a_plato(ceviche, self.ins["Pescado"]["id"], 1)
        self.assertTrue(self.registrar(mermas.PREPARADO, ceviche)["aproximado"],
                        "el pescado de «8kg» suma el paquete: mismo aviso que el escandallo")

    def test_ingrediente_sin_confirmar_no_se_puede(self):
        with self.assertRaises(mermas.ErrorMerma) as e:
            self.registrar(mermas.INGREDIENTE, self.ins["Pescado"]["id"], "0,5")
        self.assertIn("confirma su unidad", str(e.exception))
        self.assertEqual(mermas.listar(), [])

    def test_ingrediente_confirmado_por_unidad_de_receta_sin_merma(self):
        confirmaciones.confirmar(self.ins["Pescado"], "g", "8", "kg", "kg")  # $120.000 = 8 kg
        r = self.registrar(mermas.INGREDIENTE, self.ins["Pescado"]["id"], "0,5")
        self.assertEqual((r["unidad"], r["costo_unitario"], r["costo_total"]), ("kg", "15000.0000", "7500.00"))
        confirmaciones.confirmar(self.ins["Carne molida"], "g", "1", "kg", "kg")
        r = self.registrar(mermas.INGREDIENTE, self.ins["Carne molida"]["id"], "2")
        self.assertEqual(r["costo_total"], "13000.00", "sin el 5 % de merma al preparar")

    def test_el_costo_queda_fijo_aunque_cambie_el_precio(self):
        r = self.registrar(mermas.PRODUCTO, self.bebida["id"], "2")
        productos.actualizar(self.bebida["id"], {**self.bebida, "costo": 900})
        self.assertEqual(mermas.obtener(r["id"])["costo_total"], "1300.00")
        corregido = mermas.actualizar(r["id"], "4", "roto", "10-12-2026", "", hoy=HOY)
        self.assertEqual(corregido["costo_total"], "2600.00", "recalcula con el costo guardado, no el nuevo")

    def test_solo_escribe_mermas_json(self):
        app, prod = rutas.archivo_app(), productos.archivo()
        antes = (_sha(app), _sha(prod))
        self.registrar(mermas.PRODUCTO, self.bebida["id"])
        self.registrar(mermas.PREPARADO, self.burger)
        self.assertEqual((_sha(app), _sha(prod)), antes)
        self.assertEqual(productos.obtener(self.bebida["id"])["stock"], None, "no descuenta stock")


class TestValidacion(Base):
    def test_errores(self):
        casos = [({"cantidad": ""}, "Falta"), ({"cantidad": "0"}, "mayor que cero"), ({"cantidad": "abc"}, "número"),
                 ({"motivo": "x"}, "motivo"), ({"fecha": "31-02-2026"}, "día-mes-año"),
                 ({"fecha": "13-12-2026"}, "posterior"), ({"nota": "x" * 201}, "200")]
        for cambio, texto in casos:
            datos = {"cantidad": "1", "motivo": "vencido", "fecha": "12-12-2026", "nota": "", **cambio}
            with self.assertRaises(mermas.ErrorMerma, msg=str(cambio)) as e:
                self.registrar(mermas.PRODUCTO, self.bebida["id"], **datos)
            self.assertIn(texto, str(e.exception), cambio)
        with self.assertRaises(mermas.ErrorMerma):
            self.registrar(mermas.PRODUCTO, 999)
        self.assertEqual(mermas.listar(), [])

    def test_fechas_y_cantidades_a_la_chilena(self):
        self.assertEqual(mermas.leer_fecha("1/12/2026", HOY), date(2026, 12, 1))
        self.assertEqual(mermas.leer_fecha("2026-11-30", HOY), date(2026, 11, 30))
        self.assertEqual(mermas.leer_fecha("", HOY), HOY)
        self.assertEqual(mermas.fecha_texto("2026-12-01"), "01-12-2026")
        self.assertEqual(mermas.leer_cantidad("1,5"), D("1.5"))

    def test_archivo_danado_no_se_sobrescribe(self):
        with open(mermas.archivo(), "w", encoding="utf-8") as f:
            f.write("{roto")
        with self.assertRaises(mermas.ErrorMerma):
            self.registrar(mermas.PRODUCTO, self.bebida["id"])
        with open(mermas.archivo(), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{roto")

    def test_eliminar_y_ids_no_se_reutilizan(self):
        a = self.registrar(mermas.PRODUCTO, self.bebida["id"])
        mermas.eliminar(a["id"])
        b = self.registrar(mermas.PRODUCTO, self.bebida["id"])
        self.assertGreater(b["id"], a["id"])
        with self.assertRaises(mermas.ErrorMerma):
            mermas.eliminar(a["id"])
        with open(mermas.archivo(), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], 1)


class TestPeriodosYResumen(Base):
    def test_periodos(self):
        self.assertEqual(perdidas.periodo("mes", HOY), (date(2026, 12, 1), HOY))
        self.assertEqual(perdidas.periodo("anterior", HOY), (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(perdidas.periodo("anterior", date(2027, 1, 5)), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(perdidas.periodo("todo", HOY), (None, None))

    def test_listar_por_periodo_y_resumen(self):
        self.registrar(mermas.PRODUCTO, self.bebida["id"], "3", "vencido", "02-12-2026")
        self.registrar(mermas.PRODUCTO, self.bebida["id"], "1", "roto", "12-12-2026")
        self.registrar(mermas.PRODUCTO, self.bebida["id"], "5", "vencido", "30-11-2026")
        este_mes = mermas.listar(*perdidas.periodo("mes", HOY))
        self.assertEqual([r["fecha"] for r in este_mes], ["2026-12-12", "2026-12-02"])
        r = perdidas.resumen(este_mes)
        self.assertEqual((r["total"], r["registros"]), (D("2600.00"), 2))
        self.assertEqual(r["por_motivo"], [("vencido", D("1950.00")), ("roto", D("650.00"))])
        self.assertEqual(r["mas_perdido"], [(mermas.PRODUCTO, "Bebida lata", D("2600.00"), D("4"))])
        self.assertEqual(perdidas.resumen([])["total"], D(0))


if __name__ == "__main__":
    unittest.main()
