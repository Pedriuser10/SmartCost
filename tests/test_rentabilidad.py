"""Pruebas de services/rentabilidad.py (etapa 4). Solo carpetas temporales."""
import hashlib
import os
import sys
import tempfile
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import productos, rutas, storage  # noqa: E402
from services import escandallo, rentabilidad as R  # noqa: E402


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        storage.add_insumo("Carne molida", "kg", 6500, 0.05)
        storage.add_insumo("Pan hamburguesa", "un", 350, 0.02)
        storage.add_insumo("Pescado", "8kg", 120000, 0)
        ins = {i["nombre"]: i["id"] for i in storage.get_insumos()}
        self.burger = storage.add_plato("Hamburguesa", 4500, 800)
        storage.add_insumo_a_plato(self.burger, ins["Carne molida"], 0.15)
        storage.add_insumo_a_plato(self.burger, ins["Pan hamburguesa"], 1)
        self.ceviche = storage.add_plato("Ceviche", 12000, 4990)
        storage.add_insumo_a_plato(self.ceviche, ins["Pescado"], 1)
        self.bebida = productos.crear({"nombre": "Bebida lata", "costo": 650, "precio_venta": 1200})
        self.chicle = productos.crear({"nombre": "Chicle", "costo": 300, "precio_venta": 250})

    def tearDown(self):
        self._tmp.cleanup()


class TestItems(Base):
    def test_junta_preparados_y_productos_ordenados_por_margen(self):
        lista, error = R.items()
        self.assertIsNone(error)
        self.assertEqual([(i.tipo, i.nombre) for i in lista], [
            (R.PREPARADO, "Hamburguesa"), (R.PRODUCTO, "Bebida lata"),   # 51,5 % y 45,8 %
            (R.PRODUCTO, "Chicle"), (R.PREPARADO, "Ceviche")])
        margenes = [i.margen for i in lista]
        self.assertEqual(margenes, sorted(margenes, reverse=True))

    def test_los_preparados_traen_los_valores_del_escandallo_sin_cambios(self):
        lista, _ = R.items()
        esperado = {p["id"]: r for p, r in escandallo.resumen_platos()}
        for i in (x for x in lista if x.tipo == R.PREPARADO):
            r = esperado[i.id]
            self.assertEqual((i.precio, i.costo, i.margen, i.avisos), (r.precio, r.costo, r.margen, r.avisos))
        ceviche = next(i for i in lista if i.id == self.ceviche and i.tipo == R.PREPARADO)
        self.assertEqual(ceviche.avisos, 1, "el pescado de 8 kg sigue marcado sin confirmar")

    def test_los_productos_usan_el_mismo_margen(self):
        lista, _ = R.items()
        bebida = next(i for i in lista if i.tipo == R.PRODUCTO and i.id == self.bebida["id"])
        self.assertEqual((bebida.precio, bebida.costo), (D(1200), D(650)))
        self.assertEqual(bebida.utilidad.quantize(D("0.01")), D("358.40"))   # sobre el neto (etapa 11)
        self.assertEqual(bebida.margen, productos.margen(self.bebida))

    def test_formula_propuesta_solo_cambia_los_preparados(self):
        actual = {(i.tipo, i.id): i.costo for i in R.items()[0]}
        propuesta = {(i.tipo, i.id): i.costo for i in R.items("propuesta")[0]}
        self.assertEqual(actual[(R.PRODUCTO, self.bebida["id"])], propuesta[(R.PRODUCTO, self.bebida["id"])])
        self.assertNotEqual(actual[(R.PREPARADO, self.burger)], propuesta[(R.PREPARADO, self.burger)])

    def test_solo_lee_los_archivos(self):
        app, prod = rutas.archivo_app(), productos.archivo()
        antes = (_sha(app), _sha(prod))
        R.items()
        self.assertEqual((_sha(app), _sha(prod)), antes)

    def test_productos_danados_no_esconden_los_preparados(self):
        with open(productos.archivo(), "w", encoding="utf-8") as f:
            f.write("{roto")
        lista, error = R.items()
        self.assertIn("dañado", error)
        self.assertEqual({i.tipo for i in lista}, {R.PREPARADO})
        self.assertEqual(len(lista), 2)


class TestFiltroResumenSugerencia(Base):
    def test_filtrar(self):
        lista, _ = R.items()
        self.assertEqual(len(R.filtrar(lista, "todo")), 4)
        self.assertEqual({i.tipo for i in R.filtrar(lista, R.PRODUCTO)}, {R.PRODUCTO})
        self.assertEqual(len(R.filtrar(lista, R.PREPARADO)), 2)

    def test_resumen(self):
        lista, _ = R.items()
        r = R.resumen(lista)
        self.assertEqual((r["total"], r["con_perdida"]), (4, 2))
        self.assertEqual(r["mas_rentable"].nombre, "Hamburguesa")
        self.assertEqual(r["margen_promedio"], sum(i.margen for i in lista) / 4)
        vacio = R.resumen([])
        self.assertIsNone(vacio["margen_promedio"])
        self.assertIsNone(vacio["mas_rentable"])

    def test_sugerencias(self):
        lista, _ = R.items()
        por_nombre = {i.nombre: R.sugerencia(i) for i in lista}
        self.assertEqual(por_nombre["Bebida lata"], "Margen saludable")
        self.assertEqual(por_nombre["Hamburguesa"], "Margen saludable")
        self.assertIn("costo de compra supera", por_nombre["Chicle"])
        self.assertIn("confirma las unidades", por_nombre["Ceviche"])
        tipo = R.Item(R.PREPARADO, 1, "x", D(100), D(85), D(15))
        self.assertEqual(R.sugerencia(tipo), "Margen ajustado: revisa el precio")


if __name__ == "__main__":
    unittest.main()
