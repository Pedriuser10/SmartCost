"""Lógica de autenticación pura (sin KivyMD): validación, hash, bloqueo y verificación.

Medidas de seguridad:
- Contraseñas con hash PBKDF2-HMAC-SHA256 (600.000 iteraciones) y sal aleatoria única por usuario.
- Política de contraseña fuerte (largo, mayúscula, minúscula, número, símbolo, no común).
- Comparación en tiempo constante (hmac.compare_digest).
- Mensaje genérico: no revela si falló el usuario o la contraseña.
- Bloqueo temporal tras varios intentos fallidos (frena la fuerza bruta).
- El hash se actualiza solo si algún día se suben las iteraciones.

Roles (2026-12-12, services/permisos.py): cada cuenta tiene un rol. Las cuentas que ya
existían no tenían: la primera que inicia sesión queda como propietario y las demás como
lector, hasta que el propietario les asigne otro. «Crear cuenta» solo sirve si no hay
ninguna cuenta (esa primera queda como propietario); después las crea el propietario o un
administrador con una contraseña temporal que hay que cambiar al entrar.

Google (2026-12-12, services/cuentas_google.py): también se puede entrar con una cuenta de
Google; el rol lo da el servidor. No cambia nada de las cuentas locales (hash, sal, bloqueo).
`metodo_actual` dice cómo se entró: las funciones que piden la contraseña propia (cambiarla,
traspasar la propiedad) solo sirven con una cuenta local.
"""
import hashlib
import hmac
import os
import re
import time

from models import usuarios
from services import permisos
from services.permisos import LECTOR, PROPIETARIO, ROLES

MIN_USUARIO = 3
MAX_USUARIO = 20
MIN_PASSWORD = 8
MAX_PASSWORD = 64
ITERACIONES = 600_000      # recomendación OWASP para PBKDF2-HMAC-SHA256
MAX_INTENTOS = 5           # intentos fallidos antes de bloquear
BLOQUEO_SEGUNDOS = 300     # 5 minutos

_RE_USUARIO = re.compile(r"^[A-Za-z0-9_.]+$")
_COMUNES = {
    "12345678", "123456789", "1234567890", "password", "password1", "password123",
    "contraseña", "contrasena", "qwerty123", "qwertyui", "abc12345", "iloveyou",
    "admin123", "admin1234", "bienvenido", "chile2024", "chile2025", "chile2026",
    "smartcost", "smartcost1", "smartcost123",
}

# Usuario con sesión iniciada (None si nadie ha entrado), su rol y si debe cambiar la clave
usuario_actual = None
rol_actual = None
LOCAL, GOOGLE = "local", "google"
metodo_actual = None
debe_cambiar_clave = False


def _hash(password, salt_bytes, iteraciones):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iteraciones).hex()


def requisitos_password(password, nombre=""):
    """Lista de (descripción, cumple) para mostrar el avance mientras se escribe."""
    nombre = nombre.strip().lower()
    return [
        (f"{MIN_PASSWORD}+ caracteres", len(password) >= MIN_PASSWORD),
        ("una mayúscula", any(c.isupper() for c in password)),
        ("una minúscula", any(c.islower() for c in password)),
        ("un número", any(c.isdigit() for c in password)),
        ("un símbolo (!@#$...)", any(not c.isalnum() for c in password)),
        ("no contiene tu usuario", not nombre or nombre not in password.lower()),
        ("no es una clave común", password.lower() not in _COMUNES),
    ]


def validar_usuario(nombre):
    if len(nombre) < MIN_USUARIO or len(nombre) > MAX_USUARIO:
        return False, f"El usuario debe tener entre {MIN_USUARIO} y {MAX_USUARIO} caracteres."
    if not _RE_USUARIO.match(nombre):
        return False, "El usuario solo puede tener letras, números, punto y guion bajo."
    return True, ""


def validar_password(password, nombre=""):
    if len(password) > MAX_PASSWORD:
        return False, f"La contraseña no puede superar {MAX_PASSWORD} caracteres."
    faltantes = [txt for txt, ok in requisitos_password(password, nombre) if not ok]
    if faltantes:
        return False, "La contraseña no cumple: " + ", ".join(faltantes) + "."
    return True, ""


def registrar(nombre, password, confirmacion):
    """Crea un usuario. Devuelve (ok, mensaje)."""
    nombre = nombre.strip()
    ok, msg = validar_usuario(nombre)
    if not ok:
        return False, msg
    ok, msg = validar_password(password, nombre)
    if not ok:
        return False, msg
    if password != confirmacion:
        return False, "Las contraseñas no coinciden."
    if usuarios.hay_usuarios():
        return False, "Las cuentas nuevas las crea el propietario o un administrador desde Usuarios."
    salt = os.urandom(16)
    usuarios.add_usuario(nombre, salt.hex(), _hash(password, salt, ITERACIONES), ITERACIONES, rol=PROPIETARIO)
    return True, "Cuenta creada como propietario. Ya puedes iniciar sesión."


def registro_abierto():
    """«Crear cuenta» solo se ofrece mientras no exista ninguna cuenta."""
    return not usuarios.hay_usuarios()


def iniciar_sesion(nombre, password):
    """Verifica credenciales. Devuelve (ok, mensaje)."""
    global usuario_actual
    nombre = nombre.strip()
    if not nombre or not password:
        return False, "Ingresa usuario y contraseña."

    datos = usuarios.get_usuario(nombre)
    if not datos:
        # Hace el mismo trabajo que un login real para que el tiempo de respuesta
        # no delate si el usuario existe o no.
        _hash(password, b"\x00" * 16, ITERACIONES)
        return False, "Usuario o contraseña incorrectos."

    ahora = time.time()
    if datos.get("bloqueado_hasta", 0) > ahora:
        minutos = int((datos["bloqueado_hasta"] - ahora) // 60) + 1
        return False, f"Cuenta bloqueada por demasiados intentos. Intenta en {minutos} min."

    iteraciones = datos.get("iteraciones", 200_000)  # cuentas creadas con la versión anterior
    calculado = _hash(password, bytes.fromhex(datos["salt"]), iteraciones)
    if not hmac.compare_digest(datos["hash"], calculado):
        intentos = datos.get("intentos_fallidos", 0) + 1
        if intentos >= MAX_INTENTOS:
            usuarios.actualizar_usuario(nombre, intentos_fallidos=0, bloqueado_hasta=ahora + BLOQUEO_SEGUNDOS)
            return False, f"Demasiados intentos. Cuenta bloqueada {BLOQUEO_SEGUNDOS // 60} minutos."
        usuarios.actualizar_usuario(nombre, intentos_fallidos=intentos)
        restantes = MAX_INTENTOS - intentos
        return False, f"Usuario o contraseña incorrectos. Te quedan {restantes} intento(s)."

    if datos.get("activo", True) is False:
        usuarios.actualizar_usuario(nombre, intentos_fallidos=0)
        return False, "Esta cuenta está desactivada. Pide al propietario que la active."

    # Login correcto: se reinician los contadores y se sube el hash si quedó con menos iteraciones
    cambios = {"intentos_fallidos": 0, "bloqueado_hasta": 0}
    if iteraciones < ITERACIONES:
        salt = os.urandom(16)
        cambios.update(salt=salt.hex(), hash=_hash(password, salt, ITERACIONES), iteraciones=ITERACIONES)
    rol = datos.get("rol")
    if rol not in ROLES:  # cuenta anterior a los roles
        rol = LECTOR if usuarios.hay_rol(PROPIETARIO) else PROPIETARIO
        cambios["rol"] = rol
    usuarios.actualizar_usuario(nombre, **cambios)
    global rol_actual, debe_cambiar_clave, metodo_actual
    usuario_actual, rol_actual, metodo_actual = datos["nombre"], rol, LOCAL
    debe_cambiar_clave = bool(datos.get("debe_cambiar_clave"))
    return True, f"Bienvenido, {usuario_actual}."


def cerrar_sesion():
    global usuario_actual, rol_actual, debe_cambiar_clave, metodo_actual
    usuario_actual, rol_actual, debe_cambiar_clave, metodo_actual = None, None, False, None


def entrar_con_google(correo, nombre, rol):
    """Sesión de alguien que entró con Google; `rol` viene del servidor (miembros del negocio)."""
    global usuario_actual, rol_actual, debe_cambiar_clave, metodo_actual
    if rol not in ROLES:
        raise ValueError(f"Rol desconocido: {rol}")
    usuario_actual, rol_actual, debe_cambiar_clave, metodo_actual = correo, rol, False, GOOGLE
    return True, f"Bienvenido, {nombre or correo}."


# ---------- cuenta propia ----------

def cambiar_clave(actual, nueva, confirmacion):
    """Cambia la contraseña del usuario con sesión iniciada. Devuelve (ok, mensaje)."""
    global debe_cambiar_clave
    if not usuario_actual:
        return False, "No hay una sesión iniciada."
    if metodo_actual != LOCAL:
        return False, "Entraste con Google: tu contraseña se cambia en tu cuenta de Google."
    datos = usuarios.get_usuario(usuario_actual)
    if not datos or not hmac.compare_digest(
            datos["hash"], _hash(actual, bytes.fromhex(datos["salt"]), datos.get("iteraciones", 200_000))):
        return False, "La contraseña actual no es correcta."
    ok, msg = validar_password(nueva, usuario_actual)
    if not ok:
        return False, msg
    if nueva != confirmacion:
        return False, "Las contraseñas no coinciden."
    if nueva == actual:
        return False, "La contraseña nueva debe ser distinta de la actual."
    salt = os.urandom(16)
    usuarios.actualizar_usuario(usuario_actual, salt=salt.hex(), hash=_hash(nueva, salt, ITERACIONES),
                                iteraciones=ITERACIONES, debe_cambiar_clave=False)
    debe_cambiar_clave = False
    return True, "Contraseña actualizada."


# ---------- gestión de usuarios (propietario y administrador) ----------

def listar_usuarios():
    """Datos para el panel de Usuarios, sin hash ni sal."""
    campos = ("nombre", "rol", "activo", "debe_cambiar_clave", "fecha_creacion")
    return [{c: u.get(c) for c in campos} | {"activo": u.get("activo", True) is not False}
            for u in usuarios.listar()]


def _objetivo(nombre):
    """Valida que el usuario actual puede gestionar a `nombre`. Devuelve (datos, mensaje_error)."""
    if not permisos.puede(permisos.GESTIONAR_USUARIOS, rol_actual):
        return None, "Solo el propietario o un administrador gestionan usuarios."
    datos = usuarios.get_usuario(nombre or "")
    if not datos:
        return None, "Ese usuario ya no existe."
    if datos["nombre"].lower() == (usuario_actual or "").lower():
        return None, "No puedes cambiar tu propia cuenta desde aquí."
    if not permisos.puede_gestionar(rol_actual, datos.get("rol") or LECTOR):
        return None, f"Tu rol no permite gestionar a un {permisos.NOMBRES.get(datos.get('rol'), 'usuario').lower()}."
    return datos, ""


def crear_usuario(nombre, password_temporal, rol):
    """Crea una cuenta con contraseña temporal (se cambia al entrar). Devuelve (ok, mensaje)."""
    if not permisos.puede(permisos.GESTIONAR_USUARIOS, rol_actual):
        return False, "Solo el propietario o un administrador gestionan usuarios."
    if rol not in permisos.roles_que_asigna(rol_actual):
        return False, "Tu rol no puede crear usuarios con ese rol."
    nombre = (nombre or "").strip()
    ok, msg = validar_usuario(nombre)
    if not ok:
        return False, msg
    ok, msg = validar_password(password_temporal, nombre)
    if not ok:
        return False, msg
    if usuarios.get_usuario(nombre):
        return False, "Ese usuario ya existe."
    salt = os.urandom(16)
    usuarios.add_usuario(nombre, salt.hex(), _hash(password_temporal, salt, ITERACIONES), ITERACIONES,
                         rol=rol, debe_cambiar_clave=True)
    return True, f"Cuenta «{nombre}» creada como {permisos.NOMBRES[rol].lower()}. Deberá cambiar la contraseña al entrar."


def cambiar_rol(nombre, rol_nuevo):
    datos, error = _objetivo(nombre)
    if error:
        return False, error
    if rol_nuevo not in permisos.roles_que_asigna(rol_actual):
        return False, "Tu rol no puede asignar ese rol."
    usuarios.actualizar_usuario(datos["nombre"], rol=rol_nuevo)
    return True, f"«{datos['nombre']}» ahora es {permisos.NOMBRES[rol_nuevo].lower()}."


def activar(nombre, activo):
    datos, error = _objetivo(nombre)
    if error:
        return False, error
    usuarios.actualizar_usuario(datos["nombre"], activo=bool(activo))
    return True, f"«{datos['nombre']}» {'activada' if activo else 'desactivada'}."


def quitar_usuario(nombre):
    datos, error = _objetivo(nombre)
    if error:
        return False, error
    usuarios.eliminar_usuario(datos["nombre"])
    return True, f"Cuenta «{datos['nombre']}» eliminada."


def restablecer_clave(nombre, password_temporal):
    """Para quien olvidó su contraseña: se le pone una temporal que deberá cambiar."""
    datos, error = _objetivo(nombre)
    if error:
        return False, error
    ok, msg = validar_password(password_temporal, datos["nombre"])
    if not ok:
        return False, msg
    salt = os.urandom(16)
    usuarios.actualizar_usuario(datos["nombre"], salt=salt.hex(), hash=_hash(password_temporal, salt, ITERACIONES),
                                iteraciones=ITERACIONES, debe_cambiar_clave=True, intentos_fallidos=0,
                                bloqueado_hasta=0)
    return True, f"Contraseña temporal puesta a «{datos['nombre']}». Deberá cambiarla al entrar."


def transferir_propiedad(nombre, password_propia):
    """El propietario cede la propiedad a otra cuenta activa y pasa a administrador.
    Exige su propia contraseña: es un procedimiento explícito (D1)."""
    global rol_actual
    if rol_actual != PROPIETARIO:
        return False, "Solo el propietario puede traspasar la propiedad."
    if metodo_actual != LOCAL:
        return False, "Para traspasar la propiedad entra con tu usuario y contraseña."
    datos = usuarios.get_usuario(nombre or "")
    if not datos or datos["nombre"].lower() == (usuario_actual or "").lower():
        return False, "Elige otra cuenta."
    if datos.get("activo", True) is False:
        return False, "Esa cuenta está desactivada."
    propio = usuarios.get_usuario(usuario_actual)
    if not hmac.compare_digest(propio["hash"], _hash(password_propia, bytes.fromhex(propio["salt"]),
                                                     propio.get("iteraciones", 200_000))):
        return False, "Tu contraseña no es correcta."
    usuarios.actualizar_usuario(datos["nombre"], rol=PROPIETARIO)
    usuarios.actualizar_usuario(usuario_actual, rol=permisos.ADMINISTRADOR)
    rol_actual = permisos.ADMINISTRADOR
    return True, f"«{datos['nombre']}» es ahora el propietario. Tú quedas como administrador."
