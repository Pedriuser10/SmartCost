"""Firma barata de los datos, para que una pantalla no se reconstruya si nada cambió.

Armar una pantalla con KivyMD cuesta (cientos de widgets); leer los datos no. Cada
pantalla recuerda la firma con la que se dibujó y, al volver a entrar, solo se rearma si
la firma (o su propio estado: pestaña, filtro, ancho…) es distinta. Las pantallas que
editan datos siguen llamando a su refrescar() directamente, como siempre.
"""
import os

from models import compras, confirmaciones, mermas, productos, rutas, ventas
from services import auth


def _marca(ruta):
    try:
        st = os.stat(ruta)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def firma():
    """Cambia cada vez que se guarda app.json, las confirmaciones, los productos, las mermas, las compras, una foto
    o cuando entra otro usuario."""
    return (_marca(rutas.archivo_app()), _marca(confirmaciones.archivo()), _marca(productos.archivo()),
            _marca(mermas.archivo()), _marca(compras.archivo()), _marca(ventas.archivo()), _marca(rutas.imagenes_dir()),
            auth.usuario_actual, auth.rol_actual)  # otro usuario o rol: la pantalla se rearma


class Recordar:
    """Uso: `if self._dibujada.igual(clave): return` al inicio de refrescar(..., forzar=False)."""

    def __init__(self):
        self.clave = object()

    def igual(self, *estado):
        clave = (firma(),) + estado
        if clave == self.clave:
            return True
        self.clave = clave
        return False

    def olvidar(self):
        self.clave = object()
