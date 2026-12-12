"""Pruebas de models/productos.py (etapa 2). Solo carpetas temporales."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import productos as P, rutas  # noqa: E402

BEBIDA = {"nombre": "Coca-Cola 350 ml", "categoria": "Bebidas", "unidad_venta": "lata",
          "costo": "650", "precio_venta": "$1.200", "stock": "24", "stock_minimo": "6"}


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())

    def tearDown(self):
        self._tmp.cleanup()


class TestArchivo(Base):
    def test_sin_archivo_no_hay_productos_y_no_se_crea_nada(self):
        self.assertEqual(P.listar(), [])
        self.assertFalse(os.path.exists(P.archivo()))

    def test_crear_guarda_en_productos_json_y_no_toca_app_json(self):
        app = rutas.archivo_app()
        with open(app, "w", encoding="utf-8") as f:
            json.dump({"insumos": [], "platos": []}, f)
        antes = _sha(app)
        p = P.crear(BEBIDA)
        self.assertEqual(_sha(app), antes)
        with open(P.archivo(), encoding="utf-8") as f:
            datos = json.load(f)
        self.assertEqual(datos["version"], 1)
        self.assertEqual(datos["next_id"], 2)
        self.assertEqual(datos["productos"][0]["id"], p["id"])

    def test_json_danado_no_se_sobrescribe(self):
        with open(P.archivo(), "w", encoding="utf-8") as f:
            f.write("{ esto no es json")
        antes = _sha(P.archivo())
        with self.assertRaises(P.ErrorProducto):
            P.listar()
        with self.assertRaises(P.ErrorProducto):
            P.crear(BEBIDA)
        self.assertEqual(_sha(P.archivo()), antes)

    def test_version_desconocida_no_se_sobrescribe(self):
        with open(P.archivo(), "w", encoding="utf-8") as f:
            json.dump({"version": 99, "productos": [], "next_id": 1}, f)
        antes = _sha(P.archivo())
        with self.assertRaises(P.ErrorProducto):
            P.crear(BEBIDA)
        self.assertEqual(_sha(P.archivo()), antes)


class TestAltasCambiosBajas(Base):
    def test_crear_limpia_y_convierte_los_campos(self):
        p = P.crear({**BEBIDA, "nombre": "  Coca-Cola   350 ml "})
        self.assertEqual(p["nombre"], "Coca-Cola 350 ml")
        self.assertEqual((p["costo"], p["precio_venta"], p["stock"], p["stock_minimo"]), (650, 1200, 24, 6))
        self.assertEqual(p["unidad_venta"], "lata")
        self.assertIsNone(p["imagen"])

    def test_stock_vacio_es_sin_conteo_y_unidad_por_defecto(self):
        p = P.crear({"nombre": "Pan amasado", "costo": "150", "precio_venta": "250", "stock": "", "unidad_venta": ""})
        self.assertIsNone(p["stock"])
        self.assertIsNone(p["stock_minimo"])
        self.assertEqual(p["unidad_venta"], "unidad")

    def test_decimales_con_coma_y_numeros(self):
        p = P.crear({"nombre": "Queso a granel", "costo": 8990.5, "precio_venta": "12.990", "stock": "1,5"})
        self.assertEqual((p["costo"], p["precio_venta"], p["stock"]), (8990.5, 12990, 1.5))

    def test_errores_de_validacion(self):
        casos = [({"nombre": "  "}, "nombre"), ({"nombre": "x" * 81}, "80"),
                 ({"costo": "-1"}, "negativo"), ({"precio_venta": "abc"}, "número"),
                 ({"precio_venta": ""}, "Falta"), ({"stock": "-3"}, "negativo"),
                 ({"costo": "NaN"}, "número"), ({"costo": True}, "número")]
        for cambio, texto in casos:
            with self.subTest(cambio=cambio):
                with self.assertRaises(P.ErrorProducto) as cm:
                    P.crear({**BEBIDA, **cambio})
                self.assertIn(texto, str(cm.exception))
        self.assertFalse(os.path.exists(P.archivo()), "un error no deja archivo a medias")

    def test_nombre_repetido_sin_importar_mayusculas(self):
        P.crear(BEBIDA)
        with self.assertRaises(P.ErrorProducto):
            P.crear({**BEBIDA, "nombre": "COCA-COLA 350 ML"})

    def test_actualizar_mantiene_id_y_permite_su_propio_nombre(self):
        p = P.crear(BEBIDA)
        q = P.actualizar(p["id"], {**BEBIDA, "precio_venta": "1300"})
        self.assertEqual((q["id"], q["precio_venta"], q["fecha_creacion"]), (p["id"], 1300, p["fecha_creacion"]))
        self.assertEqual(P.obtener(p["id"])["precio_venta"], 1300)

    def test_actualizar_a_un_nombre_ajeno_falla(self):
        P.crear(BEBIDA)
        otro = P.crear({**BEBIDA, "nombre": "Fanta 350 ml"})
        with self.assertRaises(P.ErrorProducto):
            P.actualizar(otro["id"], {**BEBIDA})

    def test_eliminar_y_los_ids_no_se_reutilizan(self):
        a = P.crear(BEBIDA)
        P.eliminar(a["id"])
        self.assertIsNone(P.obtener(a["id"]))
        b = P.crear(BEBIDA)
        self.assertGreater(b["id"], a["id"])
        with self.assertRaises(P.ErrorProducto):
            P.eliminar(a["id"])
        with self.assertRaises(P.ErrorProducto):
            P.actualizar(a["id"], BEBIDA)

    def test_listar_ordena_por_nombre(self):
        for n in ("yogur", "Agua", "galletas"):
            P.crear({**BEBIDA, "nombre": n})
        self.assertEqual([p["nombre"] for p in P.listar()], ["Agua", "galletas", "yogur"])


class TestFoto(Base):
    def test_sin_foto_al_crear(self):
        self.assertIsNone(P.crear(BEBIDA)["imagen"])

    def test_crear_y_cambiar_la_foto(self):
        p = P.crear({**BEBIDA, "imagen": "coca.jpg"})
        self.assertEqual(P.obtener(p["id"])["imagen"], "coca.jpg")
        P.actualizar(p["id"], {**BEBIDA, "imagen": "coca_1.jpg"})
        self.assertEqual(P.obtener(p["id"])["imagen"], "coca_1.jpg")

    def test_actualizar_sin_la_clave_conserva_la_foto(self):
        p = P.crear({**BEBIDA, "imagen": "coca.jpg"})
        P.actualizar(p["id"], {**BEBIDA, "precio_venta": "1500"})
        self.assertEqual(P.obtener(p["id"])["imagen"], "coca.jpg")

    def test_quitar_la_foto(self):
        p = P.crear({**BEBIDA, "imagen": "coca.jpg"})
        P.actualizar(p["id"], {**BEBIDA, "imagen": ""})
        self.assertIsNone(P.obtener(p["id"])["imagen"])

    def test_la_foto_es_solo_un_nombre_de_archivo(self):
        for malo in ("../app.json", "fotos/coca.jpg", "..\\x.png", "..", 5, "a" * 201):
            with self.assertRaises(P.ErrorProducto, msg=repr(malo)):
                P.crear({**BEBIDA, "nombre": "x", "imagen": malo})
        self.assertEqual(P.listar(), [])


class TestCalculos(Base):
    def test_margen_igual_que_el_escandallo(self):
        p = {"costo": 650, "precio_venta": 1200}   # precio con IVA: neto 1.008,40 (etapa 11)
        self.assertEqual(P.utilidad(p).quantize(Decimal("0.01")), Decimal("358.40"))
        self.assertAlmostEqual(float(P.margen(p)), 35.5417, places=3)
        self.assertEqual(P.margen({"costo": 100, "precio_venta": 0}), Decimal(0))
        self.assertLess(P.margen({"costo": 1500, "precio_venta": 1200}), 0)

    def test_estado_de_stock(self):
        self.assertEqual(P.estado_stock({"stock": None, "stock_minimo": 5}), P.SIN_CONTEO)
        self.assertEqual(P.estado_stock({"stock": 0, "stock_minimo": None}), P.AGOTADO)
        self.assertEqual(P.estado_stock({"stock": 5, "stock_minimo": 5}), P.BAJO)
        self.assertEqual(P.estado_stock({"stock": 6, "stock_minimo": 5}), P.OK)
        self.assertEqual(P.estado_stock({"stock": 3, "stock_minimo": None}), P.OK)

    def test_resumen(self):
        P.crear(BEBIDA)                                                                     # ok, 45,8 %
        P.crear({**BEBIDA, "nombre": "Chicle", "costo": "300", "precio_venta": "200", "stock": "2"})  # pérdida, bajo
        P.crear({**BEBIDA, "nombre": "Agua", "stock": "0"})                                  # agotado
        P.crear({**BEBIDA, "nombre": "Pan", "stock": ""})                                    # sin conteo
        r = P.resumen()
        self.assertEqual((r["total"], r["con_perdida"], r["bajo_minimo"], r["agotados"], r["sin_conteo"]),
                         (4, 1, 1, 1, 1))
        self.assertIsNone(P.resumen([])["margen_promedio"])


if __name__ == "__main__":
    unittest.main()
