"""Mermas y pérdidas (etapa 7): lo que se pierde fuera de las recetas.

Vencidos, rotos, platos devueltos, consumo interno, faltantes. Es distinto de la **merma al
preparar** (D5), que va dentro del costo de cada receta y no se toca aquí.

Decisiones (2026-12-12):
- Archivo aparte, <user_data_dir>/datos/mermas.json, con escritura atómica. Este módulo no
  toca app.json ni productos.json.
- Desde la etapa 10 (inventario), la pérdida de un **producto** descuenta su stock: el registro
  lleva `descuenta_stock: true` y services/perdidas.py mueve el stock al crear, corregir o
  eliminar. Los registros anteriores (sin esa marca) nunca mueven el stock.
- Cada registro guarda una **copia** del nombre, la unidad y el costo unitario del día en
  que se registró. Si después cambia un precio, las pérdidas pasadas no cambian solas.
- Al corregir un registro solo cambian cantidad, motivo, fecha y nota; el costo total se
  recalcula con el costo unitario guardado. Para cambiar qué se perdió, se borra y se
  registra de nuevo.
- Montos y cantidades se guardan como texto decimal ("1950.00") para no arrastrar errores
  de coma flotante.

Si el archivo existe pero no se entiende se avisa con ErrorMerma y **no se sobrescribe**.
"""
import json
import os
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from models import rutas
from models.productos import _a_decimal

NOMBRE_ARCHIVO = "mermas.json"
VERSION = 1
LARGO_NOTA = 200

PRODUCTO, PREPARADO, INGREDIENTE = "producto", "preparado", "ingrediente"
TIPOS = (PRODUCTO, PREPARADO, INGREDIENTE)

MOTIVOS = {
    "vencido": "Vencido",
    "roto": "Roto o dañado",
    "devuelto": "Mal preparado o devuelto",
    "consumo": "Consumo interno",
    "faltante": "Faltante o robo",
    "otro": "Otro",
}

_CENTAVOS = Decimal("0.01")
_UNITARIO = Decimal("0.0001")  # p. ej. $6,5 el gramo: no se redondea a pesos


class ErrorMerma(ValueError):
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
        raise ErrorMerma(f"El archivo de mermas está dañado ({e}); no se modifica.") from None
    if (not isinstance(datos, dict) or datos.get("version") != VERSION
            or not isinstance(datos.get("registros"), list) or not isinstance(datos.get("next_id"), int)):
        raise ErrorMerma("El archivo de mermas tiene un formato desconocido; no se modifica.")
    return datos


def _guardar(datos):
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(archivo(), datos)


def listar(desde=None, hasta=None):
    """Registros entre dos fechas (date, ambas incluidas), del más reciente al más antiguo."""
    registros = cargar()["registros"]
    if desde is not None:
        registros = [r for r in registros if r["fecha"] >= desde.isoformat()]
    if hasta is not None:
        registros = [r for r in registros if r["fecha"] <= hasta.isoformat()]
    return sorted(registros, key=lambda r: (r["fecha"], r["id"]), reverse=True)


def obtener(id_registro):
    return next((r for r in cargar()["registros"] if r["id"] == id_registro), None)


# ---------- validación ----------

def leer_fecha(texto, hoy=None):
    """Acepta 12-12-2026, 12/12/2026 o 2026-12-12. No acepta fechas futuras."""
    hoy = hoy or date.today()
    t = str(texto or "").strip().replace("/", "-")
    if not t:
        return hoy
    for formato in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            f = datetime.strptime(t, formato).date()
            break
        except ValueError:
            continue
    else:
        raise ErrorMerma("Escribe la fecha como día-mes-año, por ejemplo 12-12-2026.")
    if f > hoy:
        raise ErrorMerma("La fecha no puede ser posterior a hoy.")
    return f


def fecha_texto(iso):
    """'2026-12-12' → '12-12-2026'."""
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d-%m-%Y")


def leer_cantidad(valor):
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorMerma("Falta la cantidad.")
    try:
        d = _a_decimal(valor) if isinstance(valor, str) else Decimal(str(valor))
    except InvalidOperation:
        raise ErrorMerma("La cantidad debe ser un número.") from None
    if not d.is_finite():
        raise ErrorMerma("La cantidad debe ser un número.")
    if d <= 0:
        raise ErrorMerma("La cantidad debe ser mayor que cero.")
    return d


def validar(cantidad, motivo, fecha, nota, hoy=None):
    """Campos que el usuario escribe. Devuelve (cantidad Decimal, motivo, fecha date, nota)."""
    if motivo not in MOTIVOS:
        raise ErrorMerma("Elige el motivo de la pérdida.")
    nota = " ".join(str(nota or "").split())
    if len(nota) > LARGO_NOTA:
        raise ErrorMerma(f"La nota puede tener hasta {LARGO_NOTA} caracteres.")
    return leer_cantidad(cantidad), motivo, leer_fecha(fecha, hoy), nota


def costo_total(registro):
    return Decimal(registro["costo_total"])


# ---------- altas, cambios y bajas ----------

def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _numero_texto(d):
    return format(d.normalize(), "f")


def crear(tipo, item_id, nombre, unidad, costo_unitario, aproximado, cantidad, motivo, fecha, nota, hoy=None,
          descuenta_stock=False):
    """Guarda una pérdida con la copia del costo unitario de hoy (lo calcula services/perdidas)."""
    if tipo not in TIPOS:
        raise ErrorMerma("Tipo desconocido.")
    cantidad, motivo, fecha, nota = validar(cantidad, motivo, fecha, nota, hoy)
    todo = cargar()
    unitario = Decimal(str(costo_unitario)).quantize(_UNITARIO)
    registro = {
        "id": todo["next_id"], "fecha": fecha.isoformat(), "tipo": tipo, "item_id": item_id,
        "nombre": nombre, "unidad": unidad, "cantidad": _numero_texto(cantidad), "motivo": motivo,
        "nota": nota, "costo_unitario": str(unitario),
        "costo_total": str((unitario * cantidad).quantize(_CENTAVOS)),
        "aproximado": bool(aproximado), "descuenta_stock": bool(descuenta_stock),
        "fecha_creacion": _ahora(), "fecha_actualizacion": _ahora(),
    }
    todo["registros"].append(registro)
    todo["next_id"] += 1
    _guardar(todo)
    return registro


def actualizar(id_registro, cantidad, motivo, fecha, nota, hoy=None):
    todo = cargar()
    r = next((x for x in todo["registros"] if x["id"] == id_registro), None)
    if r is None:
        raise ErrorMerma("El registro ya no existe.")
    cantidad, motivo, fecha, nota = validar(cantidad, motivo, fecha, nota, hoy)
    r.update({"cantidad": _numero_texto(cantidad), "motivo": motivo, "fecha": fecha.isoformat(), "nota": nota,
              "costo_total": str((Decimal(r["costo_unitario"]) * cantidad).quantize(_CENTAVOS)),
              "fecha_actualizacion": _ahora()})
    _guardar(todo)
    return r


def eliminar(id_registro):
    todo = cargar()
    restantes = [r for r in todo["registros"] if r["id"] != id_registro]
    if len(restantes) == len(todo["registros"]):
        raise ErrorMerma("El registro ya no existe.")
    todo["registros"] = restantes  # next_id no retrocede
    _guardar(todo)
