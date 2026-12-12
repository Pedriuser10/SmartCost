"""Productos de reventa: lo que el negocio compra y vende tal cual (bebidas, snacks, envasados).

Decisiones del autor (CONTEXTO 8.15, 2026-11-29):
- Se guardan en un archivo aparte, <user_data_dir>/datos/productos.json, con escritura
  atómica. **No se toca app.json** (insumos y preparados siguen igual).
- El stock es un **conteo manual** (cantidad disponible y mínimo); no hay movimientos,
  compras ni ventas todavía. `None` significa "sin conteo".
- Precio con IVA desde la etapa 11 (2026-12-12): el margen usa la misma definición que el
  escandallo, sobre el precio neto: (neto − costo) / neto × 100, y 0 si el precio es 0
  (services/impuestos.py).
- Foto (etapa 9, 2026-12-12): `imagen` guarda solo el nombre del archivo, en la misma carpeta
  de fotos que los preparados (storage.ruta_imagen la resuelve). Si los datos no traen la
  clave «imagen», la foto guardada no cambia. Eliminar un producto no borra el archivo de la
  foto (podría usarla otro producto o un preparado).

- Código de barras (integración del Punto de Venta de Ignacio, 2026-12-12): `codigo_barra` es
  opcional (None = sin código), sin espacios, de hasta 64 letras, números o guiones, y no se
  repite entre productos. Igual que la foto: si los datos no traen la clave, no cambia.

Inventario y compras (etapa 10, 2026-12-12; decisiones del autor, siguiendo 8.14):
- Una compra suma al stock (si no había conteo, el stock parte con la compra) y el costo del
  producto pasa a ser el de la **última compra** (costo de reposición), salvo que la compra
  tenga fecha anterior a la del costo vigente. También se lleva el **costo promedio**
  ponderado (`costo_promedio`), para valorizar el inventario.
- `costo_fecha` y `costo_compra_id` dicen de qué compra viene el costo; si el costo se cambia
  a mano en la ficha, se borran (el costo deja de venir de una compra).
- El stock puede quedar negativo (se avisa); `None` sigue siendo «sin conteo».
- Estas funciones no leen compras.json: services/inventario.py las coordina.

Si el archivo existe pero no se entiende (JSON dañado o versión desconocida) se avisa con
ErrorProducto y **no se sobrescribe**: el usuario no pierde lo que había.
"""
import json
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from models import rutas

NOMBRE_ARCHIVO = "productos.json"
VERSION = 1
LARGO_MAXIMO = 80
LARGO_MAXIMO_IMAGEN = 200

SIN_CONTEO, AGOTADO, BAJO, OK = "sin_conteo", "agotado", "bajo", "ok"


class ErrorProducto(ValueError):
    pass


def archivo():
    return os.path.join(rutas.datos_dir(), NOMBRE_ARCHIVO)


# ---------- lectura y escritura ----------

def cargar():
    ruta = archivo()
    if not os.path.exists(ruta):
        return {"version": VERSION, "productos": [], "next_id": 1}
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorProducto(f"El archivo de productos está dañado ({e}); no se modifica.") from None
    if (not isinstance(datos, dict) or datos.get("version") != VERSION
            or not isinstance(datos.get("productos"), list) or not isinstance(datos.get("next_id"), int)):
        raise ErrorProducto("El archivo de productos tiene un formato desconocido; no se modifica.")
    return datos


def _guardar(datos):
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(archivo(), datos)


def listar():
    """Productos ordenados por nombre (sin distinguir mayúsculas)."""
    return sorted(cargar()["productos"], key=lambda p: p["nombre"].lower())


def obtener(id_producto):
    return next((p for p in cargar()["productos"] if p["id"] == id_producto), None)


# ---------- validación ----------

_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")


def _a_decimal(texto):
    """Lee números escritos a la chilena: "$1.290" → 1290, "12.500" → 12500, "1,5" → 1.5.
    Un punto seguido de grupos de 3 dígitos es separador de miles; si no, es decimal ("1.5")."""
    t = texto.strip().replace("$", "").replace(" ", "")
    if _MILES.match(t):
        t = t.replace(".", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    return Decimal(t)


def _numero(valor, campo, opcional=False):
    """Número no negativo desde un número o un texto (ver _a_decimal). Devuelve int si es
    entero, si no float."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if opcional:
            return None
        raise ErrorProducto(f"Falta {campo}.")
    if isinstance(valor, bool):
        raise ErrorProducto(f"{campo.capitalize()} debe ser un número.")
    try:
        d = _a_decimal(valor) if isinstance(valor, str) else Decimal(str(valor))
    except InvalidOperation:
        raise ErrorProducto(f"{campo.capitalize()} debe ser un número.") from None
    if not d.is_finite():
        raise ErrorProducto(f"{campo.capitalize()} debe ser un número.")
    if d < 0:
        raise ErrorProducto(f"{campo.capitalize()} no puede ser negativo.")
    return int(d) if d == d.to_integral_value() else float(d)


def validar(datos, productos=(), id_propio=None):
    """Devuelve los campos limpios del producto o lanza ErrorProducto con un mensaje para el usuario."""
    nombre = " ".join(str(datos.get("nombre") or "").split())
    if not nombre:
        raise ErrorProducto("Escribe el nombre del producto.")
    if len(nombre) > LARGO_MAXIMO:
        raise ErrorProducto(f"El nombre puede tener hasta {LARGO_MAXIMO} caracteres.")
    if any(p["nombre"].lower() == nombre.lower() and p["id"] != id_propio for p in productos):
        raise ErrorProducto(f"Ya existe un producto llamado «{nombre}».")
    limpio = {
        "nombre": nombre,
        "categoria": " ".join(str(datos.get("categoria") or "").split())[:LARGO_MAXIMO],
        "unidad_venta": " ".join(str(datos.get("unidad_venta") or "").split())[:LARGO_MAXIMO] or "unidad",
        "costo": _numero(datos.get("costo"), "el costo de compra"),
        "precio_venta": _numero(datos.get("precio_venta"), "el precio de venta"),
        "stock": _numero(datos.get("stock"), "el stock", opcional=True),
        "stock_minimo": _numero(datos.get("stock_minimo"), "el stock mínimo", opcional=True),
    }
    if "imagen" in datos:
        limpio["imagen"] = _imagen(datos["imagen"])
    if "codigo_barra" in datos:
        codigo = limpio["codigo_barra"] = _codigo_barra(datos["codigo_barra"])
        otro = codigo and next((p for p in productos if p.get("codigo_barra") == codigo and p["id"] != id_propio), None)
        if otro:
            raise ErrorProducto(f"El código {codigo} ya es de «{otro['nombre']}».")
    return limpio


LARGO_MAXIMO_CODIGO = 64


def _codigo_barra(valor):
    """Código de barras limpio o None. Los lectores tipo pistola lo «escriben» como un teclado."""
    if valor is None:
        return None
    codigo = "".join(str(valor).split())
    if not codigo:
        return None
    if len(codigo) > LARGO_MAXIMO_CODIGO or not all(c.isalnum() or c in "-_." for c in codigo):
        raise ErrorProducto(f"El código de barras admite hasta {LARGO_MAXIMO_CODIGO} letras, números o guiones.")
    return codigo


def por_codigo(codigo):
    """El producto con ese código de barras, o None."""
    try:
        codigo = _codigo_barra(codigo)
    except ErrorProducto:
        return None
    if not codigo:
        return None
    return next((p for p in cargar()["productos"] if p.get("codigo_barra") == codigo), None)


def _imagen(valor):
    """Nombre de archivo de la foto, o None. Solo un nombre: nunca una ruta (ni «..»)."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if not isinstance(valor, str):
        raise ErrorProducto("La foto no es válida.")
    nombre = valor.strip()
    if ("/" in nombre or "\\" in nombre or nombre in (".", "..") or len(nombre) > LARGO_MAXIMO_IMAGEN
            or "\x00" in nombre):
        raise ErrorProducto("La foto no es válida.")
    return nombre


# ---------- altas, cambios y bajas ----------

def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def crear(datos):
    todo = cargar()
    limpio = validar(datos, todo["productos"])
    producto = {"id": todo["next_id"], "imagen": None, "codigo_barra": None, **limpio,
                "fecha_creacion": _ahora(), "fecha_actualizacion": _ahora()}
    todo["productos"].append(producto)
    todo["next_id"] += 1
    _guardar(todo)
    return producto


def actualizar(id_producto, datos):
    todo = cargar()
    producto = next((p for p in todo["productos"] if p["id"] == id_producto), None)
    if producto is None:
        raise ErrorProducto("El producto ya no existe.")
    limpio = validar(datos, todo["productos"], id_propio=id_producto)
    if _d(limpio["costo"]) != _d(producto["costo"]):  # costo cambiado a mano: ya no viene de una compra
        producto["costo_fecha"] = producto["costo_compra_id"] = None
    producto.update(limpio)
    producto["fecha_actualizacion"] = _ahora()
    _guardar(todo)
    return producto


def eliminar(id_producto):
    todo = cargar()
    restantes = [p for p in todo["productos"] if p["id"] != id_producto]
    if len(restantes) == len(todo["productos"]):
        raise ErrorProducto("El producto ya no existe.")
    todo["productos"] = restantes  # next_id no retrocede: un id nunca se reutiliza
    _guardar(todo)


# ---------- inventario (etapa 10) ----------

def _guardable(d):
    """Decimal → int si es entero, si no float con 4 decimales (mismo formato que el formulario)."""
    d = Decimal(d)
    return int(d) if d == d.to_integral_value() else float(round(d, 4))


def _buscar(todo, id_producto):
    producto = next((p for p in todo["productos"] if p["id"] == id_producto), None)
    if producto is None:
        raise ErrorProducto("El producto ya no existe.")
    return producto


def foto_costos(producto):
    """Lo que una compra cambia, para poder deshacerlo al anularla."""
    return {k: producto.get(k) for k in ("costo", "costo_fecha", "costo_compra_id", "costo_promedio", "stock")}


def costo_promedio(producto):
    """Promedio ponderado; si todavía no hay compras, el costo de la ficha."""
    prom = producto.get("costo_promedio")
    return _d(producto["costo"]) if prom is None else _d(prom)


def efecto_compra(producto, cantidad, costo_unitario, fecha_iso, compra_id):
    """Campos nuevos del producto tras una compra (no guarda). Devuelve (cambios, cambia_costo)."""
    cantidad, costo_unitario = Decimal(cantidad), Decimal(costo_unitario)
    stock = producto.get("stock")
    previo = _d(stock)
    if stock is None or previo <= 0:
        promedio = costo_unitario
    else:
        promedio = (costo_promedio(producto) * previo + costo_unitario * cantidad) / (previo + cantidad)
    cambios = {"stock": _guardable(cantidad if stock is None else previo + cantidad),
               "costo_promedio": _guardable(promedio)}
    vigente = producto.get("costo_fecha")
    cambia = vigente is None or fecha_iso >= vigente  # una compra con fecha atrasada no pisa un costo más nuevo
    if cambia:
        cambios.update(costo=_guardable(costo_unitario), costo_fecha=fecha_iso, costo_compra_id=compra_id)
    return cambios, cambia


def aplicar(id_producto, cambios):
    """Guarda campos calculados por services/inventario (stock y costos)."""
    todo = cargar()
    producto = _buscar(todo, id_producto)
    producto.update(cambios)
    producto["fecha_actualizacion"] = _ahora()
    _guardar(todo)
    return producto


def mover_stock(id_producto, delta):
    """Suma (o resta) al stock contado. Sin conteo (None) no cambia. Devuelve el producto."""
    todo = cargar()
    producto = _buscar(todo, id_producto)
    if producto.get("stock") is not None:
        producto["stock"] = _guardable(_d(producto["stock"]) + Decimal(delta))
        producto["fecha_actualizacion"] = _ahora()
        _guardar(todo)
    return producto


def valor_inventario(producto):
    """Stock × costo promedio; 0 sin conteo o con stock negativo."""
    stock = producto.get("stock")
    if stock is None or stock <= 0:
        return Decimal(0)
    return _d(stock) * costo_promedio(producto)


# ---------- cálculos ----------

def _d(valor):
    return Decimal(str(valor or 0))


def utilidad(producto):
    """Lo que queda por unidad: precio sin IVA − costo."""
    from services import impuestos
    return impuestos.neto(producto["precio_venta"]) - _d(producto["costo"])


def margen(producto):
    """Mismo criterio que el escandallo: sobre el precio sin IVA; 0 si no hay precio."""
    from services import impuestos
    return impuestos.margen(producto["precio_venta"], producto["costo"])


def estado_stock(producto):
    stock, minimo = producto.get("stock"), producto.get("stock_minimo")
    if stock is None:
        return SIN_CONTEO
    if stock <= 0:
        return AGOTADO
    if minimo is not None and stock <= minimo:
        return BAJO
    return OK


def resumen(lista=None):
    """Totales para el encabezado: cantidad, margen promedio y alertas de stock."""
    lista = listar() if lista is None else lista
    margenes = [margen(p) for p in lista]
    estados = [estado_stock(p) for p in lista]
    return {
        "total": len(lista),
        "margen_promedio": sum(margenes) / len(margenes) if margenes else None,
        "con_perdida": sum(1 for m in margenes if m < 0),
        "bajo_minimo": estados.count(BAJO),
        "agotados": estados.count(AGOTADO),
        "sin_conteo": estados.count(SIN_CONTEO),
    }
