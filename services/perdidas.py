"""Costo de cada pérdida y totales por período (etapa 7).

No modifica el escandallo, las confirmaciones ni app.json. Desde la etapa 10, la pérdida de un
producto descuenta su stock (y corregirla o eliminarla lo ajusta); las anteriores no.

Costo unitario de lo que se puede registrar:
- Producto: su costo de compra, por su unidad de venta.
- Preparado: el costo real del escandallo para 1 porción (ingredientes con merma D5 + mano
  de obra), con la fórmula actual. Si tiene unidades sin confirmar se registra igual, pero
  marcado como «aproximado».
- Ingrediente: solo si su unidad está CONFIRMADA. Costo por unidad de receta (kg, l,
  unidad…) = factor de esa unidad × precio ÷ (contenido × factor del contenido), el mismo
  de confirmaciones.interpretar(). Sin la merma al preparar: lo que se bota es el
  ingrediente tal como se compró. Si no está confirmada no se puede registrar, para no
  repetir el error de sumar un paquete completo.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from models import confirmaciones, mermas, productos, storage
from services import escandallo
from services.calculo_costos import UNIDADES

PERIODOS = [("mes", "Este mes"), ("anterior", "Mes anterior"), ("todo", "Todo")]


@dataclass
class Opcion:
    tipo: str
    id: int
    nombre: str
    unidad: str
    costo_unitario: Decimal = None
    aproximado: bool = False
    bloqueo: str = ""        # por qué no se puede registrar (vacío si se puede)

    @property
    def disponible(self):
        return not self.bloqueo


def _d(valor):
    return Decimal(str(valor or 0))


def opciones(tipo):
    """Lo que se puede elegir al registrar, ordenado por nombre."""
    if tipo == mermas.PRODUCTO:
        lista = [Opcion(tipo, p["id"], p["nombre"], p.get("unidad_venta") or "unidad", _d(p["costo"]))
                 for p in productos.listar()]
    elif tipo == mermas.PREPARADO:
        lista = []
        for p in storage.get_platos():
            r = escandallo.calcular(p)
            lista.append(Opcion(tipo, p["id"], p["nombre"], "porción", r.costo, aproximado=r.avisos > 0))
    elif tipo == mermas.INGREDIENTE:
        try:
            datos = confirmaciones.cargar()
        except confirmaciones.ErrorConfirmacion:
            datos = {"confirmaciones": {}}
        lista = []
        for i in storage.get_insumos():
            conf = confirmaciones.confirmacion(i, datos)
            if conf is None:
                lista.append(Opcion(tipo, i["id"], i["nombre"], "", bloqueo="Confirma su unidad primero"))
                continue
            por_base = confirmaciones.interpretar(i, conf["unidad_base"], conf["contenido"],
                                                  conf["unidad_contenido"], conf["unidad_receta"])
            unidad = conf["unidad_receta"]
            lista.append(Opcion(tipo, i["id"], i["nombre"], unidad, UNIDADES[unidad][2] * por_base))
    else:
        raise mermas.ErrorMerma("Tipo desconocido.")
    return sorted(lista, key=lambda o: o.nombre.lower())


def registrar(tipo, item_id, cantidad, motivo, fecha, nota, hoy=None):
    """Calcula el costo de hoy y guarda la pérdida. Lanza ErrorMerma con un mensaje para el usuario."""
    try:
        opcion = next((o for o in opciones(tipo) if o.id == item_id), None)
    except productos.ErrorProducto as ex:
        raise mermas.ErrorMerma(str(ex)) from None
    if opcion is None:
        raise mermas.ErrorMerma("Elige qué se perdió.")
    if not opcion.disponible:
        raise mermas.ErrorMerma(f"{opcion.nombre}: {opcion.bloqueo.lower()} en Unidades.")
    descuenta = tipo == mermas.PRODUCTO
    registro = mermas.crear(tipo, item_id, opcion.nombre, opcion.unidad, opcion.costo_unitario, opcion.aproximado,
                            cantidad, motivo, fecha, nota, hoy, descuenta_stock=descuenta)
    if descuenta:
        try:
            productos.mover_stock(item_id, -Decimal(registro["cantidad"]))
        except (OSError, productos.ErrorProducto):
            mermas.eliminar(registro["id"])  # sin stock movido no queda la pérdida a medias
            raise
    return registro


def _mover(registro, delta):
    """Ajusta el stock si el registro lo descuenta; si el producto ya no existe, no hace nada."""
    if registro.get("descuenta_stock") and registro["tipo"] == mermas.PRODUCTO and delta:
        try:
            productos.mover_stock(registro["item_id"], delta)
        except productos.ErrorProducto:
            pass


def corregir(id_registro, cantidad, motivo, fecha, nota, hoy=None):
    """Corrige cantidad, motivo, fecha y nota; si descuenta stock, ajusta la diferencia."""
    anterior = mermas.obtener(id_registro)
    if anterior is None:
        raise mermas.ErrorMerma("El registro ya no existe.")
    nuevo = mermas.actualizar(id_registro, cantidad, motivo, fecha, nota, hoy)
    _mover(nuevo, Decimal(anterior["cantidad"]) - Decimal(nuevo["cantidad"]))
    return nuevo


def eliminar(id_registro):
    """Elimina la pérdida; si había descontado stock, lo devuelve."""
    registro = mermas.obtener(id_registro)
    if registro is None:
        raise mermas.ErrorMerma("El registro ya no existe.")
    mermas.eliminar(id_registro)
    _mover(registro, Decimal(registro["cantidad"]))


def periodo(clave, hoy=None):
    """(desde, hasta) del período; (None, None) para «todo»."""
    hoy = hoy or date.today()
    inicio_mes = hoy.replace(day=1)
    if clave == "mes":
        return inicio_mes, hoy
    if clave == "anterior":
        fin = inicio_mes - timedelta(days=1)
        return fin.replace(day=1), fin
    return None, None


def resumen(registros):
    total = sum((mermas.costo_total(r) for r in registros), Decimal(0))
    por_motivo = defaultdict(Decimal)
    por_item = {}
    for r in registros:
        c = mermas.costo_total(r)
        por_motivo[r["motivo"]] += c
        clave = (r["tipo"], r["item_id"])
        nombre, suma, cant = por_item.get(clave, (r["nombre"], Decimal(0), Decimal(0)))
        por_item[clave] = (nombre, suma + c, cant + Decimal(r["cantidad"]))  # nombre del registro más reciente
    motivos = sorted(por_motivo.items(), key=lambda t: (-t[1], t[0]))
    items = sorted(((tipo, nombre, suma, cant) for (tipo, _id), (nombre, suma, cant) in por_item.items()),
                   key=lambda t: (-t[2], t[1].lower()))
    return {
        "total": total,
        "registros": len(registros),
        "por_motivo": motivos,                      # [(motivo, total)] de mayor a menor
        "mas_perdido": items[:5],                   # [(tipo, nombre, total, cantidad)]
        "aproximados": sum(1 for r in registros if r.get("aproximado")),
    }
