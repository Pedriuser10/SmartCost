"""Puente entre Productos (models/productos.py) y el motor POS offline (models/db.py)."""
import os
from decimal import Decimal

from models import productos as P
from models import rutas
from models.db import BaseLocal, ruta_base

_db = None


def obtener_db():
    global _db
    if _db is None:
        carpeta = os.path.dirname(rutas.archivo_app())
        os.makedirs(carpeta, exist_ok=True)
        _db = BaseLocal(ruta_base(carpeta))
    sincronizar_productos_al_pos(_db)
    return _db


def sincronizar_productos_al_pos(db=None):
    """Mantiene SQLite (POS) sincronizado con los productos creados en la pantalla Productos."""
    db = db or obtener_db()
    existentes = {i["nombre"].strip().lower(): i for i in db.get_insumos()}
    for prod in P.listar():
        clave = prod["nombre"].strip().lower()
        precio_v = Decimal(str(prod.get("precio_venta") or 0))
        costo_c = float(prod.get("costo") or 0)
        codigo = (prod.get("codigo_barra") or "").strip() or None
        stock_json = prod.get("stock")

        if clave not in existentes:
            nuevo_id = db.add_insumo(prod["nombre"], prod.get("unidad_venta", "unidad"), costo_c, 0)
            db.set_unidad_base(nuevo_id, "unidad")
            db.configurar_venta(nuevo_id, True, Decimal("30"))
            if precio_v > 0:
                db.fijar_precio_venta(nuevo_id, precio_v)
            if codigo:
                try:
                    db.asignar_codigo_barra(nuevo_id, codigo)
                except Exception:
                    pass
            if stock_json is not None and float(stock_json) > 0:
                db.registrar_compra(nuevo_id, stock_json, "unidad", Decimal(str(costo_c)) * Decimal(str(stock_json)))
        else:
            iid = existentes[clave]["id"]
            db.update_insumo(iid, prod["nombre"], prod.get("unidad_venta", "unidad"), costo_c, 0)
            if precio_v > 0:
                db.fijar_precio_venta(iid, precio_v)
            if codigo:
                try:
                    db.asignar_codigo_barra(iid, codigo)
                except Exception:
                    pass
            if stock_json is not None:
                db._con.execute("UPDATE insumos SET stock_actual = ? WHERE id = ?", (str(stock_json), iid))


def descontar_stock_en_productos(items_vendidos):
    """Descuenta en productos.json las unidades vendidas en el POS para que la pantalla Productos baje su stock."""
    lista = P.listar()
    por_nombre = {p["nombre"].strip().lower(): p for p in lista}
    for item in items_vendidos:
        clave = item["nombre"].strip().lower()
        prod = por_nombre.get(clave)
        if prod and prod.get("stock") is not None:
            nuevo_stock = max(0, float(prod["stock"]) - float(item["cantidad"]))
            datos = {
                "nombre": prod["nombre"],
                "categoria": prod.get("categoria") or "",
                "unidad_venta": prod.get("unidad_venta") or "unidad",
                "costo": prod["costo"],
                "precio_venta": prod["precio_venta"],
                "stock": nuevo_stock,
                "stock_minimo": prod.get("stock_minimo"),
                "codigo_barra": prod.get("codigo_barra") or "",
            }
            P.actualizar(prod["id"], datos)