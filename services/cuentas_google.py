"""Entrar con Google e invitar por correo (etapa 1 de la nube, 2026-12-12).

Reglas (decisión del autor; ver CONTEXTO_PROYECTO.md, punto 14):
- Cada dispositivo puede quedar **vinculado** a un negocio de la nube
  (<user_data_dir>/datos/negocio_nube.json, sin tokens). Sus datos siguen en el dispositivo:
  la sincronización es la etapa 2.
- Entrar con Google en un dispositivo vinculado: entra quien sea miembro de ese negocio, con
  su rol de la nube. Si no lo es, puede escribir un código de invitación.
- Dispositivo sin vincular:
  * sin cuentas locales (recién instalado): la persona crea su negocio (queda como
    propietaria), entra a uno del que ya es parte, o acepta una invitación;
  * con cuentas locales: solo su propietario local puede vincularlo (Usuarios → Conectar con
    Google). Así nadie con una cuenta de Google cualquiera se queda con los datos del teléfono.
- El rol lo decide siempre el servidor (RLS y funciones); la app también lo revisa.
- El usuario y la contraseña locales siguen funcionando igual (sirven sin internet).
"""
import json
import logging
import os
import threading
import urllib.parse
from dataclasses import dataclass

from models import rutas, usuarios
from services import auth, nube, permisos

log = logging.getLogger("smartcost.cuentas")

ARCHIVO_VINCULO = "negocio_nube.json"
LARGO_NOMBRE = 80

# Lo que debe hacer la pantalla de inicio de sesión después de Google
ENTRAR, ELEGIR, SIN_ACCESO, PROTEGIDO = "entrar", "elegir", "sin_acceso", "protegido"


class ErrorCuenta(Exception):
    pass


@dataclass
class Resultado:
    accion: str
    negocio: dict = None          # {"negocio_id", "nombre", "rol"}
    negocios: list = None         # para ELEGIR
    mensaje: str = ""


sesion = None  # nube.Sesion de quien entró con Google (solo en memoria)


# ---------- vínculo del dispositivo ----------

def _archivo():
    return os.path.join(rutas.datos_dir(), ARCHIVO_VINCULO)


def vinculo():
    """{"negocio_id", "nombre"} o None. Un archivo ilegible se trata como «sin vincular» y no se toca."""
    try:
        with open(_archivo(), encoding="utf-8") as f:
            datos = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeDecodeError) as ex:
        log.warning("Vínculo con la nube ilegible: %s", ex)
        raise ErrorCuenta("El archivo que une este dispositivo con la nube está dañado; no se modifica.") from None
    if not isinstance(datos, dict) or not datos.get("negocio_id"):
        raise ErrorCuenta("El archivo que une este dispositivo con la nube está dañado; no se modifica.")
    return {"negocio_id": str(datos["negocio_id"]), "nombre": str(datos.get("nombre") or "")}


def vinculo_seguro():
    """Como vinculo(), pero None si el archivo está dañado (para decidir qué mostrar)."""
    try:
        return vinculo()
    except ErrorCuenta:
        return None


def _vincular(negocio):
    os.makedirs(rutas.datos_dir(), exist_ok=True)
    rutas.escribir_json_atomico(_archivo(), {"negocio_id": negocio["negocio_id"], "nombre": negocio["nombre"]})


# ---------- entrar ----------

def mis_negocios(s=None):
    filas = nube.rpc(s or sesion, "mis_negocios") or []
    return [{"negocio_id": str(f["negocio_id"]), "nombre": f["nombre"], "rol": f["rol"]} for f in filas]


def despues_de_google(s):
    """Decide qué hacer con la sesión recién abierta. No inicia la sesión local salvo en ENTRAR."""
    global sesion
    if not s.verificado or not s.correo:
        raise ErrorCuenta("Tu cuenta de Google no tiene un correo verificado.")
    sesion = s
    negocios = mis_negocios(s)
    v = vinculo()
    if v:
        propio = next((n for n in negocios if n["negocio_id"] == v["negocio_id"]), None)
        if propio:
            return _entrar(propio)
        return Resultado(SIN_ACCESO, negocio=v, mensaje=(
            f"Tu cuenta no es parte de «{v['nombre']}». Si te invitaron, escribe el código del correo."))
    if usuarios.hay_usuarios():
        return Resultado(PROTEGIDO, mensaje=(
            "Este dispositivo tiene cuentas con usuario y contraseña. Para usar Google aquí, su propietario "
            "debe conectarlo en Usuarios → Conectar con Google."))
    return Resultado(ELEGIR, negocios=negocios)


def _entrar(negocio):
    auth.entrar_con_google(sesion.correo, sesion.nombre, negocio["rol"])
    return Resultado(ENTRAR, negocio=negocio)


def elegir(negocio):
    """Dispositivo sin vincular y sin cuentas: entra a un negocio del que ya es parte y lo vincula."""
    _sin_vincular_y_vacio()
    if negocio["negocio_id"] not in {n["negocio_id"] for n in mis_negocios()}:
        raise ErrorCuenta("Ya no eres parte de ese negocio.")
    _vincular(negocio)
    return _entrar(negocio)


def crear_negocio(nombre):
    """Dispositivo sin vincular y sin cuentas: crea un negocio en la nube (queda como propietario)."""
    _sin_vincular_y_vacio()
    return _entrar(_crear_y_vincular(nombre))


def _crear_y_vincular(nombre):
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        raise ErrorCuenta("Escribe el nombre de tu negocio.")
    if len(nombre) > LARGO_NOMBRE:
        raise ErrorCuenta(f"El nombre puede tener hasta {LARGO_NOMBRE} caracteres.")
    negocio_id = nube.rpc(sesion, "crear_negocio", p_nombre=nombre)
    negocio = {"negocio_id": str(negocio_id), "nombre": nombre, "rol": permisos.PROPIETARIO}
    _vincular(negocio)
    return negocio


def aceptar(codigo):
    """Acepta una invitación. Si el dispositivo no está vinculado (y no tiene cuentas), lo vincula."""
    if not "".join(c for c in str(codigo or "") if c.isalnum()):
        raise ErrorCuenta("Escribe el código de la invitación.")
    filas = nube.rpc(sesion, "aceptar_invitacion", p_codigo=str(codigo))
    if not filas:
        raise ErrorCuenta("El servidor no confirmó la invitación.")
    negocio = {"negocio_id": str(filas[0]["negocio_id"]), "nombre": filas[0]["nombre"], "rol": filas[0]["rol"]}
    v = vinculo()
    if v is None:
        if usuarios.hay_usuarios():
            # quedó como miembro en la nube, pero este dispositivo es de otro negocio local
            return Resultado(PROTEGIDO, negocio=negocio, mensaje=(
                f"Ya eres parte de «{negocio['nombre']}». Este dispositivo tiene cuentas propias: entra desde "
                "otro dispositivo o pide al propietario que lo conecte."))
        _vincular(negocio)
    elif v["negocio_id"] != negocio["negocio_id"]:
        return Resultado(SIN_ACCESO, negocio=v, mensaje=(
            f"Ya eres parte de «{negocio['nombre']}», pero este dispositivo es de «{v['nombre']}»."))
    return _entrar(negocio)


def _sin_vincular_y_vacio():
    if sesion is None:
        raise ErrorCuenta("Entra con Google primero.")
    if vinculo() is not None or usuarios.hay_usuarios():
        raise ErrorCuenta("Este dispositivo ya pertenece a un negocio.")


# ---------- conectar un dispositivo con cuentas locales (propietario local) ----------

def conectar_dispositivo(s, nombre=None, negocio=None):
    """El propietario local (con usuario y contraseña) une este dispositivo a la nube: crea un
    negocio nuevo con `nombre` o elige uno donde ya es propietario."""
    global sesion
    if auth.metodo_actual != auth.LOCAL or auth.rol_actual != permisos.PROPIETARIO:
        raise ErrorCuenta("Solo el propietario, entrando con su usuario y contraseña, conecta el dispositivo.")
    if vinculo() is not None:
        raise ErrorCuenta("Este dispositivo ya está conectado a la nube.")
    if not s.verificado or not s.correo:
        raise ErrorCuenta("Tu cuenta de Google no tiene un correo verificado.")
    sesion = s
    if negocio is not None:
        propio = next((n for n in mis_negocios() if n["negocio_id"] == negocio["negocio_id"]), None)
        if propio is None or propio["rol"] != permisos.PROPIETARIO:
            raise ErrorCuenta("Solo puedes conectar un negocio del que eres propietario.")
        _vincular(propio)
        return propio
    return _crear_y_vincular(nombre)


# ---------- invitaciones (propietario y administrador) ----------

ROLES_INVITABLES = {
    permisos.PROPIETARIO: (permisos.ADMINISTRADOR, permisos.EDITOR, permisos.LECTOR),
    permisos.ADMINISTRADOR: (permisos.EDITOR, permisos.LECTOR),
}


def _negocio_gestionable():
    v = vinculo()
    if v is None:
        raise ErrorCuenta("Conecta este dispositivo con Google para invitar por correo.")
    if sesion is None:
        raise ErrorCuenta("Entra con Google para invitar por correo.")
    rol = next((n["rol"] for n in mis_negocios() if n["negocio_id"] == v["negocio_id"]), None)
    if rol not in ROLES_INVITABLES:
        raise ErrorCuenta("Solo el propietario o un administrador invitan por correo.")
    return v, rol


def abrir_sesion(s):
    """Quien ya entró (p. ej. con contraseña) se identifica con Google para gestionar invitaciones.
    No cambia la sesión de la app: el rol en la nube lo vuelve a pedir cada acción."""
    global sesion
    if not s.verificado or not s.correo:
        raise ErrorCuenta("Tu cuenta de Google no tiene un correo verificado.")
    sesion = s


def panel():
    """Todo lo que muestra la sección de la nube en Usuarios. Sin vínculo o sin sesión devuelve
    solo eso (la pantalla ofrece conectar o entrar)."""
    v = vinculo()
    datos = {"negocio": v, "correo": sesion.correo if sesion else None, "rol": None,
             "pendientes": [], "miembros": []}
    if v is None or sesion is None:
        return datos
    datos["rol"] = next((n["rol"] for n in mis_negocios() if n["negocio_id"] == v["negocio_id"]), None)
    if datos["rol"] in ROLES_INVITABLES:
        datos["pendientes"] = nube.rpc(sesion, "invitaciones_pendientes", p_negocio=v["negocio_id"]) or []
        datos["miembros"] = nube.rpc(sesion, "miembros_del_negocio", p_negocio=v["negocio_id"]) or []
    return datos


def negocios_propios(s):
    """Negocios donde la cuenta de Google es propietaria (para conectar un dispositivo)."""
    return [n for n in mis_negocios(s) if n["rol"] == permisos.PROPIETARIO]


def invitar(correo, rol):
    v, mi_rol = _negocio_gestionable()
    correo = str(correo or "").strip().lower()
    if rol not in ROLES_INVITABLES[mi_rol]:
        raise ErrorCuenta("Tu rol no permite invitar con ese rol.")
    filas = nube.rpc(sesion, "invitar", p_negocio=v["negocio_id"], p_correo=correo, p_rol=rol)
    if not filas:
        raise ErrorCuenta("El servidor no creó la invitación.")
    return {**filas[0], "negocio": v["nombre"]}


def pendientes():
    v, _ = _negocio_gestionable()
    return nube.rpc(sesion, "invitaciones_pendientes", p_negocio=v["negocio_id"]) or []


def revocar(id_invitacion):
    _negocio_gestionable()
    nube.rpc(sesion, "revocar_invitacion", p_id=id_invitacion)


def miembros():
    v, _ = _negocio_gestionable()
    return nube.rpc(sesion, "miembros_del_negocio", p_negocio=v["negocio_id"]) or []


def quitar(usuario_id):
    v, mi_rol = _negocio_gestionable()
    if mi_rol != permisos.PROPIETARIO:
        raise ErrorCuenta("Solo el propietario quita miembros.")
    if not nube.quitar_miembro(sesion, v["negocio_id"], usuario_id):
        raise ErrorCuenta("No se pudo quitar: puede que ya no sea miembro o que sea el propietario.")


def correo_invitacion(invitacion, quien):
    """Enlace mailto: con el correo listo para enviarlo desde la app de correo del teléfono."""
    rol = permisos.NOMBRES.get(invitacion["rol"], invitacion["rol"]).lower()
    asunto = f"Te invito a {invitacion['negocio']} en SmartCost"
    cuerpo = (
        f"Hola:\n\n{quien} te invita a «{invitacion['negocio']}» en SmartCost como {rol}.\n\n"
        "1. Instala SmartCost y ábrelo.\n"
        "2. Toca «Continuar con Google» y entra con esta misma dirección de correo.\n"
        f"3. Escribe este código de invitación: {invitacion['codigo']}\n\n"
        "El código vence en 7 días y solo sirve para tu correo.\n"
    )
    return "mailto:{}?{}".format(urllib.parse.quote(invitacion["correo"], safe="@"),
                                 urllib.parse.urlencode({"subject": asunto, "body": cuerpo},
                                                        quote_via=urllib.parse.quote))


def cerrar_sesion_google():
    """Olvida la sesión al instante; el aviso al servidor va en otro hilo (sin internet no espera)."""
    global sesion
    anterior, sesion = sesion, None
    if anterior is not None:
        threading.Thread(target=nube.salir, args=(anterior,), daemon=True).start()
