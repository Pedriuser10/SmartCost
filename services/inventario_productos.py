"""Inventario y compras de PRODUCTOS de reventa en los JSON locales (etapa 10, 2026-12-12).

Único lugar donde cambian el stock y el costo de un producto fuera de su ficha:
- registrar_compra: suma al stock, actualiza el costo de reposición y el promedio.
- anular_compra: deshace lo anterior (solo propietario y administrador, ver permisos).
- Las mermas de productos registradas desde esta etapa descuentan el stock; las ajusta
  services/perdidas.py con productos.mover_stock.

No toca app.json, el escandallo, la fórmula D5 ni los ingredientes. Es distinto de
services/inventario.py (reglas puras de los insumos para SQLite/Supabase, PR #6, sin conectar),
pero sigue sus mismas reglas: la reposición no la pisa una compra con fecha anterior y, si el
stock previo es 0 o negativo, el promedio pasa a ser el costo de la compra.

Orden de escritura (dos archivos): primero el registro y luego el producto; si falla el
producto, el registro se deshace. Así no queda stock movido sin su compra.
"""
from decimal import Decimal

from models import compras as C, mermas as M, productos as P

NEGATIVO = "negativo"


def _producto(producto_id):
    try:
        return P.obtener(producto_id)
    except P.ErrorProducto as ex:
        raise C.ErrorCompra(str(ex)) from None


def vista_previa(producto, cantidad, costo_total):
    """(costo unitario, margen nuevo) mientras se escribe, o None si los datos aún no sirven."""
    try:
        cant = C._como_compra(M.leer_cantidad, cantidad)
        total = C.leer_monto(costo_total)
    except C.ErrorCompra:
        return None
    unitario = C.costo_unitario(cant, total)
    return unitario, P.margen({**producto, "costo": unitario})


def registrar_compra(producto_id, cantidad, costo_total, fecha, proveedor="", nota="", hoy=None, usuario=None):
    """Valida, guarda la compra y actualiza el producto. Lanza ErrorCompra con un mensaje para el usuario."""
    cantidad, total, fecha, proveedor, nota = C.validar(cantidad, costo_total, fecha, proveedor, nota, hoy)
    producto = _producto(producto_id)
    if producto is None:
        raise C.ErrorCompra("Elige el producto que compraste.")
    compra_id = C.proximo_id()
    cambios, cambia = P.efecto_compra(producto, cantidad, C.costo_unitario(cantidad, total), fecha.isoformat(),
                                      compra_id)
    registro = C.crear(producto, cantidad, total, fecha, proveedor, nota, P.foto_costos(producto), cambia,
                       usuario, id_esperado=compra_id)
    try:
        P.aplicar(producto_id, cambios)
    except (OSError, P.ErrorProducto):
        C.quitar(registro["id"])
        raise
    return registro


def _costo_a_restaurar(registro):
    """Costo que tenía el producto antes de la compra; si venía de otra compra ya anulada,
    sigue hacia atrás hasta uno vigente (o uno puesto a mano)."""
    destino, vistos = registro["anterior"], {registro["id"]}
    while destino.get("costo_compra_id") and destino["costo_compra_id"] not in vistos:
        previa = C.obtener(destino["costo_compra_id"])
        if previa is None or not previa["anulada"]:
            break
        vistos.add(previa["id"])
        destino = previa["anterior"]
    return {k: destino.get(k) for k in ("costo", "costo_fecha", "costo_compra_id")}


def efecto_anulacion(producto, registro):
    """Campos del producto al anular la compra (no guarda)."""
    cantidad, unitario = Decimal(registro["cantidad"]), Decimal(registro["costo_unitario"])
    cambios = {}
    stock = producto.get("stock")
    if stock is not None:
        actual = Decimal(str(stock))
        nuevo = actual - cantidad
        if nuevo > 0 and actual > 0:
            promedio = (P.costo_promedio(producto) * actual - unitario * cantidad) / nuevo
            cambios["costo_promedio"] = P._guardable(promedio) if promedio >= 0 else registro["anterior"]["costo_promedio"]
        else:
            cambios["costo_promedio"] = registro["anterior"]["costo_promedio"]
        # si el conteo empezó con esta compra y nada más lo movió, vuelve a «sin conteo»
        cambios["stock"] = None if (registro["anterior"]["stock"] is None and nuevo == 0) else P._guardable(nuevo)
    if producto.get("costo_compra_id") == registro["id"]:
        cambios.update(_costo_a_restaurar(registro))
    return cambios


def anular_compra(compra_id, usuario=None):
    registro = C.obtener(compra_id)
    if registro is None:
        raise C.ErrorCompra("La compra ya no existe.")
    if registro["anulada"]:
        raise C.ErrorCompra("La compra ya estaba anulada.")
    producto = _producto(registro["producto_id"])  # None si el producto se eliminó: solo se marca
    C.marcar_anulada(compra_id, usuario)
    if producto is not None:
        try:
            P.aplicar(producto["id"], efecto_anulacion(producto, registro))
        except (OSError, P.ErrorProducto):
            C.desmarcar_anulada(compra_id)
            raise
    return C.obtener(compra_id)


# ---------- consultas ----------

def resumen(lista=None):
    """Totales de la pantalla Inventario."""
    lista = P.listar() if lista is None else lista
    estados = [P.estado_stock(p) for p in lista]
    return {
        "valor": sum((P.valor_inventario(p) for p in lista), Decimal(0)),
        "contados": sum(1 for p in lista if p.get("stock") is not None),
        "total": len(lista),
        "bajo_minimo": estados.count(P.BAJO),
        "agotados": sum(1 for p in lista if p.get("stock") is not None and p["stock"] == 0),
        "negativos": sum(1 for p in lista if p.get("stock") is not None and p["stock"] < 0),
    }


def movimientos(producto_id, limite=20):
    """Últimas compras y mermas del producto: [(fecha_iso, tipo, texto, cantidad_con_signo, registro)]."""
    lista = []
    for r in C.listar(producto_id=producto_id):
        lista.append((r["fecha"], "compra", "Compra anulada" if r["anulada"] else "Compra",
                      Decimal(0) if r["anulada"] else Decimal(r["cantidad"]), r))
    for r in M.listar():
        if r["tipo"] == M.PRODUCTO and r["item_id"] == producto_id:
            signo = -Decimal(r["cantidad"]) if r.get("descuenta_stock") else Decimal(0)
            lista.append((r["fecha"], "merma", f"Pérdida · {M.MOTIVOS.get(r['motivo'], r['motivo']).lower()}", signo, r))
    lista.sort(key=lambda t: (t[0], t[1] == "compra", t[4]["id"]), reverse=True)
    return lista[:limite]


def gastado(registros):
    """Total de compras no anuladas."""
    return sum((C.total(r) for r in registros if not r["anulada"]), Decimal(0))
