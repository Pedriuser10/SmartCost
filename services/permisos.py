"""Roles y permisos dentro de la app (D1, CONTEXTO 8.1; decisiones del autor del 2026-12-12).

Roles: propietario, administrador, editor y lector.
- Propietario: todo, incluida la gestión de usuarios y el traspaso de la propiedad.
- Administrador: todo lo del negocio y gestiona editores y lectores; no toca al propietario
  ni a otros administradores (lo derivado de D1; crear administradores queda para el
  propietario).
- Editor: ve costos, crea y modifica (productos, ingredientes, preparados, recetas, precios,
  fotos, unidades, plantillas) y registra mermas; **no elimina** nada.
- Ventas (etapa 11): registrarlas y anularlas solo propietario y administrador (lo aprobado
  el 2026-11-27 para Supabase). El editor puede ver la pantalla de Ventas, pero no vende.
- Lector: solo consulta y **no ve costos ni márgenes**: entra al Inicio, a Productos y a la
  Vitrina, con precios de venta y stock.

Mientras los datos vivan en archivos del dispositivo, esto ordena quién hace qué pero no
protege frente a quien tenga acceso técnico al teléfono; la protección completa llega con
Supabase (RLS), como dice D1.
"""
PROPIETARIO, ADMINISTRADOR, EDITOR, LECTOR = "propietario", "administrador", "editor", "lector"
ROLES = (PROPIETARIO, ADMINISTRADOR, EDITOR, LECTOR)
NOMBRES = {PROPIETARIO: "Propietario", ADMINISTRADOR: "Administrador", EDITOR: "Editor", LECTOR: "Lector"}
DESCRIPCIONES = {
    PROPIETARIO: "Control total, incluidos los usuarios",
    ADMINISTRADOR: "Todo el negocio; gestiona editores y lectores",
    EDITOR: "Crea y modifica, registra mermas; no elimina",
    LECTOR: "Solo consulta productos, vitrina y stock; no ve costos",
}

VER_COSTOS, EDITAR, ELIMINAR, GESTIONAR_USUARIOS = "ver_costos", "editar", "eliminar", "gestionar_usuarios"
VENDER = "vender"
_PERMISOS = {
    VER_COSTOS: {PROPIETARIO, ADMINISTRADOR, EDITOR},
    EDITAR: {PROPIETARIO, ADMINISTRADOR, EDITOR},
    ELIMINAR: {PROPIETARIO, ADMINISTRADOR},
    GESTIONAR_USUARIOS: {PROPIETARIO, ADMINISTRADOR},
    VENDER: {PROPIETARIO, ADMINISTRADOR},
}
_MENSAJES = {
    VER_COSTOS: "Tu rol no permite ver costos.",
    EDITAR: "Tu rol solo permite consultar.",
    ELIMINAR: "Solo el propietario o un administrador pueden eliminar.",
    GESTIONAR_USUARIOS: "Solo el propietario o un administrador gestionan usuarios.",
    VENDER: "Solo el propietario o un administrador registran ventas.",
}

# Pantallas a las que entra el lector (las demás muestran costos o sirven para modificar)
PANTALLAS_LECTOR = {"login", "inicio", "productos", "menu_visual", "acerca_de"}
# Ajustes del local (datos bancarios para cobrar por transferencia): solo propietario y admin
PANTALLAS_GESTION = {"usuarios", "ajustes"}


class SinPermiso(PermissionError):
    pass


def puede(accion, rol):
    return rol in _PERMISOS[accion]


def exigir(accion, rol):
    """Lanza SinPermiso con un mensaje para el usuario si el rol no alcanza."""
    if not puede(accion, rol):
        raise SinPermiso(_MENSAJES[accion])


def puede_ver(pantalla, rol):
    if rol not in ROLES:
        return pantalla == "login"
    if pantalla in PANTALLAS_GESTION:
        return puede(GESTIONAR_USUARIOS, rol)
    if rol == LECTOR:
        return pantalla in PANTALLAS_LECTOR
    return True


def roles_que_asigna(rol):
    """Roles que `rol` puede dar al crear o cambiar a otro usuario. El rol propietario nunca
    se asigna así: solo se traspasa (protección contra escalada de privilegios)."""
    if rol == PROPIETARIO:
        return (ADMINISTRADOR, EDITOR, LECTOR)
    if rol == ADMINISTRADOR:
        return (EDITOR, LECTOR)
    return ()


def puede_gestionar(rol, rol_objetivo):
    """Si `rol` puede cambiar, bloquear o quitar a un usuario con `rol_objetivo`."""
    return rol_objetivo in roles_que_asigna(rol)
