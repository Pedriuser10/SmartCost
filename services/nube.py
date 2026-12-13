"""Conexión con Supabase para las cuentas de Google y las invitaciones (etapa 1 de la nube).

Decisión del autor (2026-12-12): las personas entran con Google y el propietario o un
administrador las invita por correo. En esta etapa la nube solo guarda cuentas, negocios,
miembros e invitaciones (supabase/migrations/20261212000000_invitaciones.sql); los datos
del negocio siguen en cada teléfono.

Seguridad:
- Inicio de sesión con OAuth y PKCE: la app nunca ve la contraseña de Google. El navegador
  va a Supabase, Supabase a Google, y vuelve a la app con un código de un solo uso que la app
  canjea junto a su `code_verifier`, que nunca salió del teléfono.
- La configuración (`data/nube.json`) solo lleva la URL del proyecto y la clave pública
  `anon`: la seguridad la dan las políticas RLS y las funciones del servidor. La clave
  `service_role` nunca va en la app.
- La sesión (tokens) vive solo en memoria: no se guarda en el teléfono. Al cerrar la app o
  la sesión, hay que volver a entrar con Google.
- Los tokens nunca se escriben en el registro ni en los mensajes de error.

Sin Kivy: se puede probar con un servidor falso (tests/test_nube.py).
"""
import base64
import hashlib
import json
import logging
import os
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from models import rutas

log = logging.getLogger("smartcost.nube")

ARCHIVO_CONFIG = "nube.json"
TIEMPO_ESPERA = 20          # segundos por petición
MARGEN_EXPIRACION = 60      # se refresca el token si le queda menos de esto

SIN_CONEXION = "No hay conexión con el servidor. Revisa tu internet e intenta de nuevo."


class ErrorNube(Exception):
    """Error con un mensaje para el usuario (nunca incluye tokens)."""

    def __init__(self, mensaje, codigo=None, estado=None):
        super().__init__(mensaje)
        self.codigo, self.estado = codigo, estado


# ---------- configuración ----------

def _ruta_config():
    return os.environ.get("SMARTCOST_NUBE_CONFIG") or os.path.join(rutas.ORIGEN_DIR, ARCHIVO_CONFIG)


def config():
    """{"url": ..., "anon_key": ...} o None si la nube no está configurada en esta instalación."""
    try:
        with open(_ruta_config(), encoding="utf-8") as f:
            datos = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeDecodeError) as ex:
        log.warning("Configuración de la nube ilegible: %s", ex)
        return None
    url = str(datos.get("url") or "").strip().rstrip("/")
    clave = str(datos.get("anon_key") or "").strip()
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
        return None  # solo HTTPS (o un servidor local de pruebas)
    if not clave:
        return None
    return {"url": url, "anon_key": clave}


def configurada():
    return config() is not None


def _config_o_error():
    c = config()
    if c is None:
        raise ErrorNube("Esta instalación no está conectada a la nube (falta data/nube.json).")
    return c


# ---------- HTTP ----------

def _contexto_ssl():
    try:
        import certifi  # en el APK viene incluido; Android no trae los certificados para Python
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _pedir(metodo, ruta, cuerpo=None, token=None, encabezados=None, parametros=None):
    """Petición JSON a Supabase. Devuelve el JSON (o None). Lanza ErrorNube con un mensaje legible."""
    c = _config_o_error()
    url = c["url"] + ruta
    if parametros:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(parametros)
    datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    pedido = urllib.request.Request(url, data=datos, method=metodo)
    pedido.add_header("apikey", c["anon_key"])
    pedido.add_header("Authorization", f"Bearer {token or c['anon_key']}")
    pedido.add_header("Accept", "application/json")
    if datos is not None:
        pedido.add_header("Content-Type", "application/json")
    for k, v in (encabezados or {}).items():
        pedido.add_header(k, v)
    contexto = _contexto_ssl() if url.startswith("https://") else None
    try:
        with urllib.request.urlopen(pedido, timeout=TIEMPO_ESPERA, context=contexto) as r:
            texto = r.read().decode("utf-8")
    except urllib.error.HTTPError as ex:
        raise _error_http(ex) from None
    except (urllib.error.URLError, OSError, TimeoutError) as ex:
        log.info("Sin conexión con la nube: %s", type(ex).__name__)
        raise ErrorNube(SIN_CONEXION) from None
    if not texto.strip():
        return None
    try:
        return json.loads(texto)
    except ValueError:
        raise ErrorNube("El servidor respondió algo que no se entiende.") from None


def _error_http(ex):
    """Traduce la respuesta de error de Supabase (PostgREST o GoTrue) a un mensaje."""
    try:
        cuerpo = json.loads(ex.read().decode("utf-8") or "{}")
    except (ValueError, OSError, UnicodeDecodeError):
        cuerpo = {}
    finally:
        ex.close()
    if not isinstance(cuerpo, dict):
        cuerpo = {}
    codigo = cuerpo.get("code") or cuerpo.get("error_code") or cuerpo.get("error")
    mensaje = cuerpo.get("message") or cuerpo.get("msg") or cuerpo.get("error_description")
    if ex.code in (401, 403) and codigo not in ("42501",):
        mensaje = "La sesión con Google venció o no es válida. Vuelve a entrar con Google."
    elif ex.code == 404 and codigo == "PGRST202":
        mensaje = "El servidor no tiene las funciones de invitaciones. Falta aplicar la migración."
    elif not mensaje or ex.code >= 500:
        mensaje = "El servidor no pudo completar la operación. Intenta más tarde."
    log.info("Error de la nube: HTTP %s, código %s", ex.code, codigo)
    return ErrorNube(str(mensaje), codigo=codigo, estado=ex.code)


# ---------- inicio de sesión con Google (OAuth + PKCE) ----------

def pkce():
    """(verifier, challenge) para un intento de inicio de sesión (RFC 7636, método S256)."""
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return verifier, challenge


def url_google(redirect_to, challenge):
    """Dirección que se abre en el navegador para entrar con Google."""
    c = _config_o_error()
    q = urllib.parse.urlencode({"provider": "google", "redirect_to": redirect_to, "code_challenge": challenge,
                                "code_challenge_method": "s256"})
    return f"{c['url']}/auth/v1/authorize?{q}"


def leer_retorno(url_retorno):
    """Del enlace con que vuelve el navegador, el código de un solo uso. Lanza ErrorNube si trae un error."""
    partes = urllib.parse.urlsplit(url_retorno)
    q = dict(urllib.parse.parse_qsl(partes.query))
    q.update(urllib.parse.parse_qsl(partes.fragment))
    if q.get("error") or q.get("error_description"):
        if q.get("error") == "access_denied":
            raise ErrorNube("Cancelaste el inicio de sesión con Google.")
        raise ErrorNube("Google no completó el inicio de sesión. Intenta de nuevo.")
    codigo = q.get("code")
    if not codigo:
        raise ErrorNube("El inicio de sesión no devolvió un código. Intenta de nuevo.")
    return codigo


@dataclass
class Sesion:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expira: float
    usuario_id: str
    correo: str
    nombre: str
    verificado: bool


def _sesion(datos):
    if not isinstance(datos, dict) or not datos.get("access_token") or not isinstance(datos.get("user"), dict):
        raise ErrorNube("El servidor no devolvió una sesión válida.")
    u = datos["user"]
    meta = u.get("user_metadata") or {}
    return Sesion(
        access_token=datos["access_token"], refresh_token=datos.get("refresh_token") or "",
        expira=time.time() + int(datos.get("expires_in") or 3600),
        usuario_id=str(u.get("id") or ""), correo=str(u.get("email") or "").strip().lower(),
        nombre=str(meta.get("full_name") or meta.get("name") or "").strip(),
        verificado=bool(u.get("email_confirmed_at") or u.get("confirmed_at")),
    )


def canjear(codigo, verifier):
    """Canjea el código del retorno por una sesión."""
    return _sesion(_pedir("POST", "/auth/v1/token", {"auth_code": codigo, "code_verifier": verifier},
                          parametros={"grant_type": "pkce"}))


def refrescar(sesion):
    nueva = _sesion(_pedir("POST", "/auth/v1/token", {"refresh_token": sesion.refresh_token},
                           parametros={"grant_type": "refresh_token"}))
    sesion.__dict__.update(nueva.__dict__)
    return sesion


def _vigente(sesion):
    if sesion is None:
        raise ErrorNube("Entra con Google para usar esta función.")
    if sesion.expira - time.time() < MARGEN_EXPIRACION and sesion.refresh_token:
        refrescar(sesion)
    return sesion


def salir(sesion):
    """Cierra la sesión en el servidor (si no hay conexión, igual se olvida en la app)."""
    if sesion is None:
        return
    try:
        _pedir("POST", "/auth/v1/logout", token=sesion.access_token)
    except ErrorNube:
        pass


# ---------- funciones del servidor ----------

def rpc(sesion, funcion, **parametros):
    s = _vigente(sesion)
    return _pedir("POST", f"/rest/v1/rpc/{urllib.parse.quote(funcion)}", parametros, token=s.access_token)


def quitar_miembro(sesion, negocio_id, usuario_id):
    """Solo el propietario (política miembros_quitar). True si se quitó."""
    s = _vigente(sesion)
    filas = _pedir("DELETE", "/rest/v1/miembros", token=s.access_token,
                   encabezados={"Prefer": "return=representation"},
                   parametros={"negocio_id": f"eq.{negocio_id}", "usuario_id": f"eq.{usuario_id}"})
    return bool(filas)
