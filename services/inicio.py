"""Inicio (etapa 5): indicadores combinados y alertas. Solo lee, no calcula nada nuevo.

Los márgenes salen de services/rentabilidad.py (que a su vez usa el escandallo y
productos.margen) y el stock de productos.estado_stock. Las unidades por confirmar se
siguen mostrando en el aviso propio del inicio, por eso no se repiten como alerta.
"""
from dataclasses import dataclass

from models import productos
from services import rentabilidad as R

PERDIDA, AGOTADO, STOCK_BAJO = "perdida", "agotado", "stock_bajo"


@dataclass
class Alerta:
    tipo: str        # PERDIDA, AGOTADO o STOCK_BAJO
    item: R.Item     # el preparado o producto al que se refiere (tocarla lo abre)


def alertas(lista):
    """Primero las pérdidas (de la peor a la menor), luego sin stock y al final stock bajo."""
    perdidas = sorted((i for i in lista if i.margen < 0), key=lambda i: (i.margen, i.nombre.lower()))
    resultado = [Alerta(PERDIDA, i) for i in perdidas]
    prods = sorted((i for i in lista if i.tipo == R.PRODUCTO), key=lambda i: i.nombre.lower())
    estados = [(i, productos.estado_stock(i.origen)) for i in prods]
    resultado += [Alerta(AGOTADO, i) for i, est in estados if est == productos.AGOTADO]
    resultado += [Alerta(STOCK_BAJO, i) for i, est in estados if est == productos.BAJO]
    return resultado


def panel(formula="actual"):
    """Todo lo que muestra el inicio, leído una sola vez.

    Si productos.json está dañado se muestran igual los preparados y el error aparte.
    """
    lista, error = R.items(formula)
    prods = [i.origen for i in lista if i.tipo == R.PRODUCTO]
    return {
        "rentabilidad": R.resumen(lista),
        "preparados": sum(1 for i in lista if i.tipo == R.PREPARADO),
        "productos": None if error else productos.resumen(prods),
        "alertas": alertas(lista),
        "error_productos": error,
    }
