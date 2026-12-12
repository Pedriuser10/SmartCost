"""Compras de productos de reventa (etapa 10, 2026-12-12).

Decisiones del autor:
- Solo productos de reventa en esta etapa (los ingredientes quedan para después).
- Archivo aparte, <user_data_dir>/datos/compras.json, con escritura atómica. Si existe pero no
  se entiende se avisa con ErrorCompra y **no se sobrescribe**.
- Una compra no se edita: se **anula** (queda en el historial marcada) y se registra de
  nuevo. Anular solo pueden el propietario y el administrador.
- Cada registro guarda una copia del nombre y la unidad del producto, el costo unitario y lo
  que el producto tenía antes (`anterior`), para poder deshacer la compra al anularla.
- Montos y cantidades como texto decimal, igual que en mermas.json.

Este módulo solo guarda registros; el efecto en el stock y el costo lo coordina
services/inventario.py.
"""
import json
import os
from datetime import datetime
from decimal import Decimal, InvalidOperation

from models import mermas, rutas
from models.productos import _a_decimal

NOMBRE_ARCHIVO = "compras.json"
VERSION = 1
LARGO_NOTA = 200
LARGO_PROVEEDOR = 80

_CENTAVOS = Decimal("0.01")
_UNITARIO = Decimal("0.0001")


class ErrorCompra(ValueError):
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
        raise ErrorCompra(f"El archivo de compras está dañado ({e}); no se modifica.") from None
    if (not isinstance(datos, dict) or datos.get("version") != VERSION
            or not isinstance(datos.get("registros"), list) or not isinstance(datos.get("next_id"), int)):
        raise ErrorCompra("El archivo de compras tiene un formato desconocido; no se modifica.")
    return datos


def _guardar(datos):
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(archivo(), datos)


def listar(desde=None, hasta=None, producto_id=None, incluir_anuladas=True):
    """Compras entre dos fechas (date, ambas incluidas), de la más reciente a la más antigua."""
    registros = cargar()["registros"]
    if desde is not None:
        registros = [r for r in registros if r["fecha"] >= desde.isoformat()]
    if hasta is not None:
        registros = [r for r in registros if r["fecha"] <= hasta.isoformat()]
    if producto_id is not None:
        registros = [r for r in registros if r["producto_id"] == producto_id]
    if not incluir_anuladas:
        registros = [r for r in registros if not r["anulada"]]
    return sorted(registros, key=lambda r: (r["fecha"], r["id"]), reverse=True)


def obtener(id_compra):
    return next((r for r in cargar()["registros"] if r["id"] == id_compra), None)


def proximo_id():
    return cargar()["next_id"]


# ---------- validación ----------

def _como_compra(funcion, *args):
    """Reutiliza la lectura de fechas y cantidades de mermas con el error de compras."""
    try:
        return funcion(*args)
    except mermas.ErrorMerma as ex:
        raise ErrorCompra(str(ex)) from None


def leer_monto(valor):
    """Total pagado, a la chilena ("$12.500"). Puede ser 0 (una muestra o un regalo)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorCompra("Falta el total pagado.")
    try:
        d = _a_decimal(valor) if isinstance(valor, str) else Decimal(str(valor))
    except InvalidOperation:
        d = None
    if d is None or not d.is_finite() or d < 0:
        raise ErrorCompra("El total pagado debe ser un número mayor o igual a cero.")
    return d


def validar(cantidad, costo_total, fecha, proveedor, nota, hoy=None):
    """Campos que escribe el usuario. Devuelve (cantidad, costo_total, fecha, proveedor, nota)."""
    cantidad = _como_compra(mermas.leer_cantidad, cantidad)
    total = leer_monto(costo_total)
    fecha = _como_compra(mermas.leer_fecha, fecha, hoy)
    proveedor = " ".join(str(proveedor or "").split())
    nota = " ".join(str(nota or "").split())
    if len(proveedor) > LARGO_PROVEEDOR:
        raise ErrorCompra(f"El proveedor puede tener hasta {LARGO_PROVEEDOR} caracteres.")
    if len(nota) > LARGO_NOTA:
        raise ErrorCompra(f"La nota puede tener hasta {LARGO_NOTA} caracteres.")
    return cantidad, total, fecha, proveedor, nota


def costo_unitario(cantidad, total):
    return (Decimal(total) / Decimal(cantidad)).quantize(_UNITARIO)


def total(registro):
    return Decimal(registro["costo_total"])


# ---------- altas y anulación ----------

def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _texto(d):
    return format(Decimal(d).normalize(), "f")


def crear(producto, cantidad, costo_total, fecha, proveedor, nota, anterior, cambia_costo, usuario=None, id_esperado=None):
    """Guarda la compra ya validada (cantidad y total Decimal, fecha date). Devuelve el registro."""
    todo = cargar()
    if id_esperado is not None and todo["next_id"] != id_esperado:
        raise ErrorCompra("Otra compra se registró al mismo tiempo; vuelve a intentarlo.")
    registro = {
        "id": todo["next_id"], "fecha": fecha.isoformat(), "producto_id": producto["id"],
        "nombre": producto["nombre"], "unidad": producto.get("unidad_venta") or "unidad",
        "cantidad": _texto(cantidad), "costo_total": str(Decimal(costo_total).quantize(_CENTAVOS)),
        "costo_unitario": str(costo_unitario(cantidad, costo_total)), "proveedor": proveedor, "nota": nota,
        "anterior": anterior, "cambia_costo": bool(cambia_costo), "usuario": usuario,
        "anulada": False, "fecha_anulacion": None, "anulada_por": None,
        "fecha_creacion": _ahora(),
    }
    todo["registros"].append(registro)
    todo["next_id"] += 1
    _guardar(todo)
    return registro


def marcar_anulada(id_compra, usuario=None):
    todo = cargar()
    r = next((x for x in todo["registros"] if x["id"] == id_compra), None)
    if r is None:
        raise ErrorCompra("La compra ya no existe.")
    if r["anulada"]:
        raise ErrorCompra("La compra ya estaba anulada.")
    r.update(anulada=True, fecha_anulacion=_ahora(), anulada_por=usuario)
    _guardar(todo)
    return r


def desmarcar_anulada(id_compra):
    """Solo para deshacer una anulación si falló guardar el producto."""
    todo = cargar()
    r = next((x for x in todo["registros"] if x["id"] == id_compra), None)
    if r is not None:
        r.update(anulada=False, fecha_anulacion=None, anulada_por=None)
        _guardar(todo)


def quitar(id_compra):
    """Solo para deshacer un registro recién creado si falló guardar el producto."""
    todo = cargar()
    todo["registros"] = [r for r in todo["registros"] if r["id"] != id_compra]
    _guardar(todo)
