"""Ventas (etapa 11, 2026-12-12): qué se puede vender, registrar, anular y resumir.

Productos: precio de venta de la ficha (con IVA) y costo de venta al costo promedio; descuentan
su stock (puede quedar negativo, se avisa). Preparados: precio de la receta y costo del
escandallo de 1 porción con la fórmula actual (D5), «aproximado» si tiene unidades sin
confirmar; no descuentan ingredientes. Ver models/ventas.py para las decisiones.

Orden de escritura: primero la venta y luego el stock; si falla el stock, se deshace lo hecho.
"""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from models import productos, storage, ventas as V
from services import escandallo, impuestos


@dataclass
class Opcion:
    tipo: str
    id: int
    nombre: str
    unidad: str
    precio: Decimal          # con IVA
    costo: Decimal           # neto, por unidad
    aproximado: bool = False
    stock: object = None     # productos: stock contado o None
    codigo: str = None       # productos: código de barras, si tiene


def _d(valor):
    return Decimal(str(valor or 0))


def opciones():
    """Productos y preparados, ordenados por nombre. Lanza ErrorVenta si productos.json está dañado."""
    try:
        prods = productos.listar()
    except productos.ErrorProducto as ex:
        raise V.ErrorVenta(str(ex)) from None
    lista = [Opcion(V.PRODUCTO, p["id"], p["nombre"], p.get("unidad_venta") or "unidad", _d(p["precio_venta"]),
                    productos.costo_promedio(p), stock=p.get("stock"), codigo=p.get("codigo_barra"))
             for p in prods]
    for p in storage.get_platos():
        r = escandallo.calcular(p)
        lista.append(Opcion(V.PREPARADO, p["id"], p["nombre"], "porción", _d(p["precio_venta"]), r.costo,
                            aproximado=r.avisos > 0))
    return sorted(lista, key=lambda o: (o.nombre.lower(), o.tipo))


def _agrupar(pedido):
    """[(tipo, id, cantidad)] → {(tipo, id): Decimal} sumando repetidos, en el orden de llegada."""
    agrupado = {}
    for tipo, item_id, cantidad in pedido:
        clave = (tipo, item_id)
        agrupado[clave] = agrupado.get(clave, Decimal(0)) + V.leer_cantidad(cantidad)
    return agrupado


def calcular(pedido, disponibles=None):
    """Líneas listas para guardar y totales, sin guardar nada. Lanza ErrorVenta."""
    disponibles = {(o.tipo, o.id): o for o in (opciones() if disponibles is None else disponibles)}
    lineas = []
    for (tipo, item_id), cantidad in _agrupar(pedido).items():
        o = disponibles.get((tipo, item_id))
        if o is None:
            raise V.ErrorVenta("Uno de los artículos ya no existe; quítalo de la venta.")
        lineas.append(V.linea(tipo, item_id, o.nombre, o.unidad, cantidad, o.precio, o.costo, o.aproximado))
    return lineas


def totales(lineas, descuento=None):
    """Totales de una venta sin guardar. Con descuento inválido lanza ErrorVenta."""
    subtotal = sum((Decimal(l["total"]) for l in lineas), Decimal(0))
    _medio, descuento, total, _r, _v = V.cobro(subtotal, V.EFECTIVO, descuento)
    costo = sum((Decimal(l["costo_total"]) for l in lineas), Decimal(0))
    neto = impuestos.neto(total)
    return {"subtotal": subtotal, "descuento": descuento, "total": total, "neto": neto, "iva": total - neto,
            "costo": costo, "utilidad": neto - costo}


def _mover(lineas, signo):
    """Mueve el stock de las líneas de productos; devuelve las movidas (para deshacer)."""
    movidas = []
    for l in lineas:
        if not l.get("descuenta_stock"):
            continue
        if productos.obtener(l["item_id"]) is None:  # se eliminó: no hay stock que mover
            continue                                 # (un archivo dañado sí lanza ErrorProducto)
        productos.mover_stock(l["item_id"], signo * Decimal(l["cantidad"]))
        movidas.append(l)
    return movidas


def registrar(pedido, fecha="", nota="", hoy=None, usuario=None, medio_pago=V.EFECTIVO, descuento=None,
              recibido=None):
    """pedido: [(tipo, id, cantidad)]. Guarda la venta y descuenta el stock. Lanza ErrorVenta."""
    fecha = V.leer_fecha(fecha, hoy)
    nota = V.limpiar_nota(nota)
    lineas = calcular(pedido)
    registro = V.crear(lineas, fecha, nota, impuestos.neto, usuario, medio_pago, descuento, recibido)
    movidas = []
    try:
        for l in lineas:
            movidas += _mover([l], -1)
    except (OSError, productos.ErrorProducto):
        _mover(movidas, +1)
        V.quitar(registro["id"])
        raise
    return registro


def anular(id_venta, usuario=None):
    registro = V.obtener(id_venta)
    if registro is None:
        raise V.ErrorVenta("La venta ya no existe.")
    if registro["anulada"]:
        raise V.ErrorVenta("La venta ya estaba anulada.")
    V.marcar_anulada(id_venta, usuario)
    try:
        _mover(registro["lineas"], +1)
    except (OSError, productos.ErrorProducto):
        V.desmarcar_anulada(id_venta)
        raise
    return V.obtener(id_venta)


def resumen(registros):
    """Totales de las ventas no anuladas del período."""
    vigentes = [r for r in registros if not r["anulada"]]
    suma = {c: sum((V.dinero(r, c) for r in vigentes), Decimal(0)) for c in ("total", "neto", "iva", "costo", "utilidad")}
    por_item = defaultdict(lambda: [None, Decimal(0), Decimal(0), Decimal(0), ""])  # nombre, cantidad, total, utilidad, unidad
    por_medio = defaultdict(lambda: Decimal(0))
    for r in vigentes:
        por_medio[V.medio(r)] += V.dinero(r, "total")
        sub = V.subtotal(r)
        factor = V.dinero(r, "total") / sub if sub > 0 else Decimal(1)  # el descuento se reparte
        for l in r["lineas"]:
            item = por_item[(l["tipo"], l["item_id"])]
            cobrado = Decimal(l["total"]) * factor
            neto_linea = impuestos.neto(cobrado)
            item[0] = item[0] or l["nombre"]
            item[1] += Decimal(l["cantidad"])
            item[2] += cobrado
            item[3] += neto_linea - Decimal(l["costo_total"])
            item[4] = l["unidad"]
    mas_vendidos = sorted(((tipo, *datos) for (tipo, _id), datos in por_item.items()), key=lambda t: (-t[3], t[1].lower()))
    return {
        **suma,
        "ventas": len(vigentes),
        "margen": suma["utilidad"] / suma["neto"] * 100 if suma["neto"] > 0 else None,
        "ticket_promedio": suma["total"] / len(vigentes) if vigentes else None,
        "mas_vendidos": mas_vendidos[:5],       # [(tipo, nombre, cantidad, total, utilidad, unidad)]
        "aproximadas": sum(1 for r in vigentes if r.get("aproximado")),
        "por_medio": dict(por_medio),           # {medio: total cobrado}
        "descuentos": sum((V.descuento(r) for r in vigentes), Decimal(0)),
    }
