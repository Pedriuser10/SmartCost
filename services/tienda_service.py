"""Datos del local y de la cuenta para cobrar por transferencia (aporte de Ignacio, 2026-12-12).

Integración en SmartCost:
- Archivo aparte, <user_data_dir>/datos/datos_tienda.json, con escritura atómica y permisos
  privados (son datos bancarios). Si existe pero no se entiende, se avisa con ErrorTienda y
  **no se sobrescribe**, igual que productos.json y ventas.json.
- Solo propietario y administrador los ven y los cambian (pantalla «ajustes» en
  services/permisos.PANTALLAS_GESTION); la caja de Ventas los muestra al cobrar por transferencia.
"""
import json
import os

from models import rutas

NOMBRE_ARCHIVO = "datos_tienda.json"
CAMPOS = ("nombre_tienda", "titular", "rut", "banco", "tipo_cuenta", "numero_cuenta", "correo")
LARGO_MAXIMO = 120


class ErrorTienda(ValueError):
    pass


def _ruta_config():
    return os.path.join(rutas.datos_dir(), NOMBRE_ARCHIVO)


def obtener_datos_tienda():
    """Los datos guardados (texto vacío en lo que falte). Lanza ErrorTienda si el archivo está dañado."""
    vacio = {c: "" for c in CAMPOS}
    ruta = _ruta_config()
    if not os.path.exists(ruta):
        return vacio
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (ValueError, UnicodeDecodeError) as e:
        raise ErrorTienda(f"El archivo de datos del local está dañado ({e}); no se modifica.") from None
    if not isinstance(datos, dict):
        raise ErrorTienda("El archivo de datos del local tiene un formato desconocido; no se modifica.")
    return {c: str(datos.get(c) or "") for c in CAMPOS}


def guardar_datos_tienda(datos):
    obtener_datos_tienda()  # si el archivo actual está dañado, no se sobrescribe
    limpio = {c: " ".join(str(datos.get(c) or "").split()) for c in CAMPOS}
    largo = next((c for c, v in limpio.items() if len(v) > LARGO_MAXIMO), None)
    if largo:
        raise ErrorTienda(f"Cada dato puede tener hasta {LARGO_MAXIMO} caracteres.")
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(_ruta_config(), limpio, privado=True)
    return limpio


def datos_transferencia():
    """Líneas para mostrar al cobrar por transferencia; vacío si no hay datos o el archivo falla."""
    try:
        d = obtener_datos_tienda()
    except ErrorTienda:
        return []
    filas = [("Titular", d["titular"]), ("RUT", d["rut"]), ("Banco", d["banco"]),
             ("Cuenta", " ".join(x for x in (d["tipo_cuenta"], d["numero_cuenta"]) if x)), ("Correo", d["correo"])]
    return [(t, v) for t, v in filas if v]
