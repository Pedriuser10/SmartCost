"""Ventas (etapa 11, 2026-12-12): boletas con productos y preparados.

Decisiones del autor:
- Una venta tiene una o más líneas: productos de reventa (descuentan su stock) y preparados
  (registran ingreso y costo del escandallo; no descuentan ingredientes, que aún no tienen
  inventario).
- Los precios **incluyen IVA** (19 %, services/impuestos.py). Cada venta guarda el total con
  IVA, el neto, el IVA, el costo y la utilidad (neto − costo).
- Costo de venta: productos al **costo promedio** (como el diseño de Supabase); preparados al
  costo del escandallo del día («aproximado» si tiene unidades sin confirmar).
- Registran y anulan solo propietario y administrador. Una venta no se edita: se **anula**
  (queda en el historial) y devuelve el stock.
- Archivo aparte, <user_data_dir>/datos/ventas.json, con escritura atómica. Si existe pero no
  se entiende se avisa con ErrorVenta y **no se sobrescribe**. Montos como texto decimal.

Este módulo solo guarda registros; el stock lo mueve services/ventas.py.
"""
import json
import os
from datetime import datetime
from decimal import Decimal

from models import mermas, rutas

NOMBRE_ARCHIVO = "ventas.json"
VERSION = 1
LARGO_NOTA = 200
MAX_LINEAS = 50

PRODUCTO, PREPARADO = "producto", "preparado"
TIPOS = (PRODUCTO, PREPARADO)

_CENTAVOS = Decimal("0.01")
_UNITARIO = Decimal("0.0001")


class ErrorVenta(ValueError):
    pass


def archivo():
    return os.path.join(rutas.datos_dir(), NOMBRE_ARCHIVO)


# ---------- lectura y escritura ----------

def cargar():
    ruta = archivo()
    if not os.path.exists(ruta):
        return {"version": VERSION, "registros": [], "next_id": 1}
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorVenta(f"El archivo de ventas está dañado ({e}); no se modifica.") from None
    if (not isinstance(datos, dict) or datos.get("version") != VERSION
            or not isinstance(datos.get("registros"), list) or not isinstance(datos.get("next_id"), int)):
        raise ErrorVenta("El archivo de ventas tiene un formato desconocido; no se modifica.")
    return datos


def _guardar(datos):
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(archivo(), datos)


def listar(desde=None, hasta=None, incluir_anuladas=True):
    """Ventas entre dos fechas (date, ambas incluidas), de la más reciente a la más antigua."""
    registros = cargar()["registros"]
    if desde is not None:
        registros = [r for r in registros if r["fecha"] >= desde.isoformat()]
    if hasta is not None:
        registros = [r for r in registros if r["fecha"] <= hasta.isoformat()]
    if not incluir_anuladas:
        registros = [r for r in registros if not r["anulada"]]
    return sorted(registros, key=lambda r: (r["fecha"], r["id"]), reverse=True)


def obtener(id_venta):
    return next((r for r in cargar()["registros"] if r["id"] == id_venta), None)


# ---------- validación ----------

def leer_cantidad(valor):
    try:
        return mermas.leer_cantidad(valor)
    except mermas.ErrorMerma as ex:
        raise ErrorVenta(str(ex)) from None


def leer_fecha(texto, hoy=None):
    try:
        return mermas.leer_fecha(texto, hoy)
    except mermas.ErrorMerma as ex:
        raise ErrorVenta(str(ex)) from None


def limpiar_nota(nota):
    nota = " ".join(str(nota or "").split())
    if len(nota) > LARGO_NOTA:
        raise ErrorVenta(f"La nota puede tener hasta {LARGO_NOTA} caracteres.")
    return nota


def dinero(registro, campo):
    return Decimal(registro[campo])


# ---------- altas y anulación ----------

def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _texto(d):
    return format(Decimal(d).normalize(), "f")


def linea(tipo, item_id, nombre, unidad, cantidad, precio_unitario, costo_unitario, aproximado):
    """Arma una línea con sus montos (Decimal → texto). precio con IVA, costo neto."""
    if tipo not in TIPOS:
        raise ErrorVenta("Tipo desconocido.")
    cantidad = Decimal(cantidad)
    precio = Decimal(precio_unitario).quantize(_UNITARIO)
    costo = Decimal(costo_unitario).quantize(_UNITARIO)
    return {
        "tipo": tipo, "item_id": item_id, "nombre": nombre, "unidad": unidad, "cantidad": _texto(cantidad),
        "precio_unitario": str(precio), "total": str((precio * cantidad).quantize(_CENTAVOS)),
        "costo_unitario": str(costo), "costo_total": str((costo * cantidad).quantize(_CENTAVOS)),
        "aproximado": bool(aproximado), "descuenta_stock": tipo == PRODUCTO,
    }


def crear(lineas, fecha, nota, neto_de, usuario=None):
    """Guarda la venta. `neto_de(total)` quita el IVA (services/impuestos.neto)."""
    if not lineas:
        raise ErrorVenta("Agrega al menos un producto o preparado.")
    if len(lineas) > MAX_LINEAS:
        raise ErrorVenta(f"Una venta puede tener hasta {MAX_LINEAS} líneas.")
    total = sum((Decimal(l["total"]) for l in lineas), Decimal(0))
    costo = sum((Decimal(l["costo_total"]) for l in lineas), Decimal(0))
    neto = Decimal(neto_de(total)).quantize(_CENTAVOS)
    todo = cargar()
    registro = {
        "id": todo["next_id"], "fecha": fecha.isoformat(), "hora": datetime.now().strftime("%H:%M"),
        "lineas": lineas, "total": str(total.quantize(_CENTAVOS)), "neto": str(neto),
        "iva": str((total - neto).quantize(_CENTAVOS)), "costo": str(costo.quantize(_CENTAVOS)),
        "utilidad": str((neto - costo).quantize(_CENTAVOS)),
        "aproximado": any(l["aproximado"] for l in lineas), "nota": nota, "usuario": usuario,
        "anulada": False, "fecha_anulacion": None, "anulada_por": None, "fecha_creacion": _ahora(),
    }
    todo["registros"].append(registro)
    todo["next_id"] += 1
    _guardar(todo)
    return registro


def _marcar(id_venta, anulada, usuario=None):
    todo = cargar()
    r = next((x for x in todo["registros"] if x["id"] == id_venta), None)
    if r is None:
        raise ErrorVenta("La venta ya no existe.")
    if anulada and r["anulada"]:
        raise ErrorVenta("La venta ya estaba anulada.")
    r.update(anulada=anulada, fecha_anulacion=_ahora() if anulada else None, anulada_por=usuario if anulada else None)
    _guardar(todo)
    return r


def marcar_anulada(id_venta, usuario=None):
    return _marcar(id_venta, True, usuario)


def desmarcar_anulada(id_venta):
    """Solo para deshacer una anulación si falló devolver el stock."""
    return _marcar(id_venta, False)


def quitar(id_venta):
    """Solo para deshacer una venta recién creada si falló descontar el stock."""
    todo = cargar()
    todo["registros"] = [r for r in todo["registros"] if r["id"] != id_venta]
    _guardar(todo)
