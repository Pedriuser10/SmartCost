"""Pruebas de models/miniaturas.py. Solo carpetas temporales."""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from models import miniaturas, rutas  # noqa: E402


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestMiniaturas(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        self.foto = os.path.join(self._tmp.name, "grande.jpg")
        Image.new("RGB", (4000, 3000), (200, 120, 40)).save(self.foto, "JPEG")
        self.png = os.path.join(self._tmp.name, "logo.png")
        Image.new("RGBA", (900, 900), (0, 0, 0, 0)).save(self.png, "PNG")

    def tearDown(self):
        self._tmp.cleanup()

    def test_crea_una_copia_pequena_sin_tocar_la_original(self):
        antes = _sha(self.foto)
        ruta = miniaturas.miniatura(self.foto, 256)
        self.assertNotEqual(ruta, self.foto)
        self.assertTrue(ruta.startswith(miniaturas.carpeta()))
        with Image.open(ruta) as img:
            self.assertLessEqual(max(img.size), 256)
            self.assertEqual(img.size, (256, 192))
        self.assertEqual(_sha(self.foto), antes, "la foto original no cambia")

    def test_se_reutiliza_y_se_rehace_si_la_original_cambia(self):
        primera = miniaturas.miniatura(self.foto, 128)
        momento = os.stat(primera).st_mtime_ns
        self.assertEqual(miniaturas.miniatura(self.foto, 128), primera)
        self.assertEqual(os.stat(primera).st_mtime_ns, momento, "no se regenera si ya existe")
        Image.new("RGB", (800, 600), (0, 0, 0)).save(self.foto, "JPEG")
        os.utime(self.foto, ns=(momento + 10**9, momento + 10**9))
        self.assertNotEqual(miniaturas.miniatura(self.foto, 128), primera)

    def test_png_con_transparencia_y_tamanos_distintos(self):
        a, b = miniaturas.miniatura(self.png, 64), miniaturas.miniatura(self.png, 320)
        self.assertNotEqual(a, b)
        with Image.open(b) as img:
            self.assertEqual((img.mode, img.size), ("RGB", (320, 320)))

    def test_si_falla_usa_la_original(self):
        roto = os.path.join(self._tmp.name, "roto.jpg")
        with open(roto, "wb") as f:
            f.write(b"no es una imagen")
        self.assertEqual(miniaturas.miniatura(roto, 128), roto)
        self.assertIsNone(miniaturas.miniatura(None, 128))


if __name__ == "__main__":
    unittest.main()
