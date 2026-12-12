"""Persistencia local de datos del local y cuenta de transferencia."""
import json
import os
from models import rutas
def _ruta_config():
    carpeta = os.path.dirname(rutas.archivo_app())
    os.makedirs(carpeta, exist_ok=True)
    return os.path.join(carpeta, "datos_tienda.json")


def obtener_datos_tienda():
    ruta = _ruta_config()
    if not os.path.exists(ruta):
        return {
            "nombre_tienda": "",
            "titular": "",
            "rut": "",
            "banco": "",
            "tipo_cuenta": "",
            "numero_cuenta": "",
            "correo": "",
        }
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_datos_tienda(datos):
    with open(_ruta_config(), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)