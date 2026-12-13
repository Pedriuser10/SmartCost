"""Modo claro y modo oscuro (2026-12-12, pedido del autor): «como los teléfonos».

- Por defecto la app sigue el modo del teléfono («automático»). El usuario puede fijarlo en
  «claro» u «oscuro»; la elección vale para este dispositivo y se guarda en
  <user_data_dir>/datos/preferencias.json (escritura atómica; si el archivo no se entiende se
  usa «automático» y no se sobrescribe hasta que el usuario elija otra vez).
- Android no reinicia la app al cambiar el modo del sistema (el manifiesto declara uiMode), así
  que main.py vuelve a preguntar al volver a la app y cada pocos segundos mientras está abierta.
- En el PC no hay un modo del sistema que leer: «automático» es claro, salvo que la variable de
  entorno SMARTCOST_TEMA_SISTEMA diga «oscuro» (sirve para las pruebas).
- Cambiar de modo redibuja la app (main.py): los colores se leen al dibujar cada pantalla.
"""
import json
import logging
import os

from kivy.utils import platform

from models import rutas
from views import estilo, fondo, marca

log = logging.getLogger(__name__)

NOMBRE_ARCHIVO = "preferencias.json"
AUTOMATICO, CLARO, OSCURO = "automatico", "claro", "oscuro"
MODOS = {AUTOMATICO: "Automático", CLARO: "Claro", OSCURO: "Oscuro"}


def _archivo():
    return os.path.join(rutas.datos_dir(), NOMBRE_ARCHIVO)


def _leer():
    try:
        with open(_archivo(), encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else None
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, UnicodeDecodeError) as ex:
        log.warning("Preferencias ilegibles (%s); se usa el modo automático", ex)
        return None


def preferencia():
    datos = _leer() or {}
    modo = datos.get("tema")
    return modo if modo in MODOS else AUTOMATICO


def guardar_preferencia(modo):
    if modo not in MODOS:
        raise ValueError(f"Modo desconocido: {modo}")
    datos = _leer()
    if datos is None:   # archivo dañado: se reemplaza solo porque el usuario eligió de nuevo
        datos = {}
    datos["tema"] = modo
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(_archivo(), datos)


def sistema_oscuro():
    """¿El teléfono está en modo oscuro? En el PC, según SMARTCOST_TEMA_SISTEMA."""
    if platform != "android":
        return os.environ.get("SMARTCOST_TEMA_SISTEMA", "").lower() == OSCURO
    try:
        from jnius import autoclass
        actividad = autoclass("org.kivy.android.PythonActivity").mActivity
        config = autoclass("android.content.res.Configuration")
        modo = actividad.getResources().getConfiguration().uiMode & config.UI_MODE_NIGHT_MASK
        return modo == config.UI_MODE_NIGHT_YES
    except Exception as ex:  # sin Java disponible: claro, como siempre
        log.warning("No se pudo leer el modo del sistema: %s", ex)
        return False


def quiere_oscuro(modo=None):
    modo = preferencia() if modo is None else modo
    return sistema_oscuro() if modo == AUTOMATICO else modo == OSCURO


def aplicar(oscuro, app=None):
    """Pone la paleta en todos los módulos con colores propios. No redibuja (ver main.py)."""
    estilo.aplicar_paleta(oscuro)
    marca.aplicar_paleta(oscuro)
    fondo.aplicar_paleta(oscuro)
    from views import login_screen, unidades_screen  # importan marca y fondo
    login_screen.aplicar_paleta(oscuro)
    unidades_screen.aplicar_paleta(oscuro)
    if app is not None:
        app.theme_cls.theme_style = "Dark" if oscuro else "Light"
    return oscuro
