"""Rentabilidad unificada (etapa 4): preparados y productos de reventa en una sola lista.

Solo lee. Los preparados salen de escandallo.resumen_platos() (costos, margen y avisos de
unidades tal cual, sin recalcular nada aquí) y los productos de productos.margen(), que usa
la misma definición. Desde la etapa 11 el precio incluye IVA y el margen y la utilidad se
calculan sobre el precio neto (services/impuestos.py). Se compara margen y utilidad por
unidad, no ganancia total (eso lo muestran las Ventas).
"""
from dataclasses import dataclass, field
from decimal import Decimal

from models import productos
from services import escandallo, impuestos

PREPARADO, PRODUCTO = "preparado", "producto"


@dataclass
class Item:
    tipo: str            # PREPARADO o PRODUCTO
    id: int
    nombre: str
    precio: Decimal
    costo: Decimal
    margen: Decimal
    avisos: int = 0      # unidades sin confirmar (solo preparados)
    origen: dict = field(default=None, repr=False)

    @property
    def utilidad(self):
        """Por unidad, sobre el precio sin IVA (etapa 11)."""
        return impuestos.neto(self.precio) - self.costo


def _d(valor):
    return Decimal(str(valor or 0))


def items(formula="actual"):
    """(lista ordenada de mayor a menor margen, error de productos o None).

    Si productos.json está dañado se devuelven igual los preparados y el error aparte, para
    que la pantalla lo muestre sin esconder el resto.
    """
    lista = [Item(PREPARADO, p["id"], p["nombre"], r.precio, r.costo, r.margen, r.avisos, p)
             for p, r in escandallo.resumen_platos(formula)]
    error = None
    try:
        for p in productos.listar():
            lista.append(Item(PRODUCTO, p["id"], p["nombre"], _d(p["precio_venta"]), _d(p["costo"]),
                              productos.margen(p), 0, p))
    except productos.ErrorProducto as ex:
        error = str(ex)
    lista.sort(key=lambda i: (-i.margen, i.nombre.lower()))
    return lista, error


def filtrar(lista, tipo):
    """tipo: 'todo', PREPARADO o PRODUCTO."""
    return list(lista) if tipo == "todo" else [i for i in lista if i.tipo == tipo]


def resumen(lista):
    margenes = [i.margen for i in lista]
    return {
        "total": len(lista),
        "margen_promedio": sum(margenes) / len(margenes) if margenes else None,
        "con_perdida": sum(1 for m in margenes if m < 0),
        "mas_rentable": max(lista, key=lambda i: (i.margen, -len(i.nombre))) if lista else None,
    }


def sugerencia(item):
    """Texto de la columna SUGERENCIA. Los de preparados son los mismos de antes de la etapa 4."""
    m = item.margen
    if m >= 30:
        return "Margen saludable"
    if m >= 10:
        return "Margen ajustado: revisa el precio"
    if m >= 0:
        return "Margen bajo: sube el precio o baja costos"
    if item.tipo == PRODUCTO:
        return "Pérdida: el costo de compra supera al precio; revisa el precio de venta"
    if item.avisos:
        return "Pérdida: confirma las unidades de sus ingredientes (hoy suma paquetes completos) o sube el precio"
    return "Pérdida: sube el precio o revisa el costo de los ingredientes"
