"""Pruebas de services/inicio.py (etapa 5). Solo carpetas temporales."""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import productos, rutas, storage  # noqa: E402
from services import inicio, rentabilidad as R  # noqa: E402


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
        ins = {i["nombre"]: i["id"] for i in storage.get_insumos()}
        burger = storage.add_plato("Hamburguesa", 4500, 800)
        storage.add_insumo_a_plato(burger, ins["Carne molida"], 0.15)
        ceviche = storage.add_plato("Ceviche", 12000, 4990)
        storage.add_insumo_a_plato(ceviche, ins["Pescado"], 1)  # pérdida: suma el paquete de 8 kg
        productos.crear({"nombre": "Bebida lata", "costo": 650, "precio_venta": 1200, "stock": 24, "stock_minimo": 6})
        productos.crear({"nombre": "Chicle", "costo": 300, "precio_venta": 250, "stock": 2, "stock_minimo": 5})
        productos.crear({"nombre": "Agua", "costo": 400, "precio_venta": 900, "stock": 0})
        productos.crear({"nombre": "Pan amasado", "costo": 150, "precio_venta": 250})  # sin conteo

    def tearDown(self):
        self._tmp.cleanup()


class TestAlertas(Base):
    def test_orden_perdidas_luego_sin_stock_luego_stock_bajo(self):
        a = inicio.panel()["alertas"]
        self.assertEqual([(x.tipo, x.item.nombre) for x in a], [
            (inicio.PERDIDA, "Ceviche"), (inicio.PERDIDA, "Chicle"),
            (inicio.AGOTADO, "Agua"), (inicio.STOCK_BAJO, "Chicle")])

    def test_cada_alerta_trae_el_item_para_abrirlo(self):
        a = inicio.panel()["alertas"]
        self.assertEqual(a[0].item.tipo, R.PREPARADO)
        self.assertEqual(a[2].item.tipo, R.PRODUCTO)
        self.assertEqual(a[2].item.origen["nombre"], "Agua")

    def test_sin_problemas_no_hay_alertas(self):
        self.assertEqual(inicio.alertas([]), [])


class TestPanel(Base):
    def test_indicadores_combinados(self):
        p = inicio.panel()
        self.assertEqual(p["rentabilidad"]["total"], 6)
        self.assertEqual(p["preparados"], 2)
        self.assertEqual(p["rentabilidad"]["con_perdida"], 2)
        self.assertEqual(p["rentabilidad"]["mas_rentable"].nombre, "Hamburguesa")
        s = p["productos"]
        self.assertEqual((s["total"], s["agotados"], s["bajo_minimo"], s["sin_conteo"]), (4, 1, 1, 1))
        self.assertIsNone(p["error_productos"])

    def test_solo_lee_los_archivos(self):
        app, prod = rutas.archivo_app(), productos.archivo()
        antes = (_sha(app), _sha(prod))
        inicio.panel()
        self.assertEqual((_sha(app), _sha(prod)), antes)

    def test_productos_danados(self):
        with open(productos.archivo(), "w", encoding="utf-8") as f:
            f.write("{roto")
        p = inicio.panel()
        self.assertIn("dañado", p["error_productos"])
        self.assertIsNone(p["productos"])
        self.assertEqual(p["preparados"], 2)
        self.assertEqual([x.item.nombre for x in p["alertas"]], ["Ceviche"])


if __name__ == "__main__":
    unittest.main()
