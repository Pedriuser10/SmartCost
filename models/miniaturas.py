"""Miniaturas de las fotos de los platos, para no decodificar fotos de cámara completas.

Una foto de 50 MP ocupa ~200 MB al decodificarla, aunque se muestre en 40 px. Aquí se
genera una copia pequeña UNA vez (en <datos>/miniaturas/) y la interfaz usa esa copia.
Las fotos originales nunca se modifican. Si la original cambia, su miniatura se rehace.
"""
import hashlib
import io
import logging
import os
import threading

from models import rutas

log = logging.getLogger("smartcost.miniaturas")

CALIDAD = 82


def carpeta():
    return os.path.join(rutas.datos_dir(), "miniaturas")


def ruta_miniatura(original, lado):
    """Ruta donde vive la miniatura de `original` para `lado` px (no la crea)."""
    st = os.stat(original)
    clave = f"{os.path.abspath(original)}|{st.st_size}|{st.st_mtime_ns}|{lado}"
    nombre = hashlib.sha1(clave.encode("utf-8")).hexdigest()[:20]
    return os.path.join(carpeta(), f"{nombre}_{lado}.jpg")


def _generar(original, destino, lado):
    from PIL import Image, ImageOps
    with Image.open(original) as img:
        if img.format == "JPEG":
            img.draft("RGB", (lado * 2, lado * 2))  # decodifica directo a 1/2…1/8: mucho más rápido
        img = ImageOps.exif_transpose(img)
        img.thumbnail((lado, lado))
        if img.mode in ("RGBA", "LA", "P"):
            fondo = Image.new("RGB", img.size, (255, 255, 255))
            img = img.convert("RGBA")
            fondo.paste(img, mask=img.split()[-1])
            img = fondo
        elif img.mode != "RGB":
            img = img.convert("RGB")
        salida = io.BytesIO()
        img.save(salida, "JPEG", quality=CALIDAD, optimize=True)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    rutas.escribir_atomico(destino, salida.getvalue())


def miniatura(original, lado):
    """Ruta de la miniatura (la crea si falta). Si algo falla, devuelve la original."""
    if not original:
        return None
    try:
        destino = ruta_miniatura(original, lado)
        if not os.path.exists(destino):
            _generar(original, destino, lado)
        return destino
    except Exception as e:
        log.warning("No se pudo crear la miniatura (%s); se usa la foto original", e)
        return original


def pedir(original, lado, al_listo):
    """Entrega la miniatura a `al_listo(ruta)`: al instante si ya existe, o al terminar de
    crearla en segundo plano (el callback se ejecuta en el hilo principal de Kivy)."""
    if not original:
        return
    try:
        destino = ruta_miniatura(original, lado)
    except OSError:
        al_listo(original)
        return
    if os.path.exists(destino):
        al_listo(destino)
        return
    from kivy.clock import Clock

    def trabajar():
        ruta = miniatura(original, lado)
        Clock.schedule_once(lambda dt: al_listo(ruta))

    threading.Thread(target=trabajar, daemon=True).start()
