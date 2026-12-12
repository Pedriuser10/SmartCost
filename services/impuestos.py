"""IVA de los precios de venta (etapa 11, 2026-12-12).

Decisión del autor: los precios de venta (de productos y preparados) **incluyen IVA**, igual
que en el diseño de Supabase (20261127000000_ventas_precios.sql). Los costos son netos.
El margen y la utilidad se calculan sobre el precio **sin IVA** (neto):

    neto = precio / (1 + IVA)     utilidad = neto − costo     margen = utilidad / neto × 100

Tasa fija del 19 % (Chile) mientras no exista una configuración del negocio.
"""
from decimal import Decimal

TASA_IVA = Decimal("0.19")


def _d(valor):
    return valor if isinstance(valor, Decimal) else Decimal(str(valor or 0))


def neto(precio):
    """Precio sin IVA (sin redondear: los montos se redondean al mostrarlos)."""
    return _d(precio) / (1 + TASA_IVA)


def iva(precio):
    return _d(precio) - neto(precio)


def margen(precio, costo):
    """Margen (%) sobre el precio neto; 0 si no hay precio."""
    n = neto(precio)
    return (n - _d(costo)) / n * 100 if n > 0 else Decimal(0)
