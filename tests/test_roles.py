"""Pruebas de roles y permisos (services/permisos.py y la gestión en services/auth.py).

Usan una carpeta temporal y cuentas ficticias: nunca leen el usuarios.json real.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import rutas, usuarios  # noqa: E402
from services import auth, permisos as P  # noqa: E402

CLAVE = "Prueba#2026x"
TEMPORAL = "Temporal#2026"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        self._iter = auth.ITERACIONES
        auth.ITERACIONES = 1000  # solo para que las pruebas sean rápidas
        auth.cerrar_sesion()

    def tearDown(self):
        auth.ITERACIONES = self._iter
        auth.cerrar_sesion()
        self._tmp.cleanup()

    def entrar(self, nombre, clave=CLAVE):
        auth.cerrar_sesion()
        return auth.iniciar_sesion(nombre, clave)

    def cuenta_antigua(self, nombre):
        """Cuenta creada antes de los roles: sin rol, activo ni debe_cambiar_clave."""
        salt = os.urandom(16)
        usuarios.add_usuario(nombre, salt.hex(), auth._hash(CLAVE, salt, 1000), 1000)
        usuarios.actualizar_usuario(nombre, rol=None)
        datos = usuarios._cargar()
        for k in ("rol", "activo", "debe_cambiar_clave"):
            datos[nombre.lower()].pop(k)
        usuarios._guardar(datos)


class TestPermisos(unittest.TestCase):
    def test_matriz(self):
        self.assertTrue(all(P.puede(P.EDITAR, r) for r in (P.PROPIETARIO, P.ADMINISTRADOR, P.EDITOR)))
        self.assertFalse(P.puede(P.EDITAR, P.LECTOR))
        self.assertFalse(P.puede(P.ELIMINAR, P.EDITOR), "el editor registra pero no elimina")
        self.assertFalse(P.puede(P.VER_COSTOS, P.LECTOR), "el lector no ve costos")
        self.assertFalse(P.puede(P.GESTIONAR_USUARIOS, P.EDITOR))
        with self.assertRaises(P.SinPermiso):
            P.exigir(P.ELIMINAR, P.EDITOR)
        self.assertFalse(P.puede(P.EDITAR, None))

    def test_pantallas(self):
        self.assertTrue(P.puede_ver("productos", P.LECTOR))
        for pantalla in ("calcular_costos", "ingenieria_de_menu", "mermas", "mis_recetas", "confirmar_unidades",
                         "usuarios"):
            self.assertFalse(P.puede_ver(pantalla, P.LECTOR), pantalla)
        self.assertTrue(P.puede_ver("mermas", P.EDITOR))
        self.assertFalse(P.puede_ver("usuarios", P.EDITOR))
        self.assertTrue(P.puede_ver("usuarios", P.ADMINISTRADOR))
        self.assertFalse(P.puede_ver("inicio", None))

    def test_nadie_asigna_propietario(self):
        for r in P.ROLES:
            self.assertNotIn(P.PROPIETARIO, P.roles_que_asigna(r))
        self.assertEqual(P.roles_que_asigna(P.ADMINISTRADOR), (P.EDITOR, P.LECTOR))
        self.assertFalse(P.puede_gestionar(P.ADMINISTRADOR, P.ADMINISTRADOR))
        self.assertFalse(P.puede_gestionar(P.ADMINISTRADOR, P.PROPIETARIO))


class TestRegistroYMigracion(Base):
    def test_primera_cuenta_es_propietario_y_luego_se_cierra(self):
        self.assertTrue(auth.registro_abierto())
        ok, _ = auth.registrar("duena", CLAVE, CLAVE)
        self.assertTrue(ok)
        self.assertFalse(auth.registro_abierto())
        ok, msg = auth.registrar("otro", CLAVE, CLAVE)
        self.assertFalse(ok)
        self.assertIn("Usuarios", msg)
        self.assertTrue(self.entrar("duena")[0])
        self.assertEqual(auth.rol_actual, P.PROPIETARIO)

    def test_cuentas_antiguas_la_primera_que_entra_es_propietario(self):
        self.cuenta_antigua("ana")
        self.cuenta_antigua("beto")
        self.entrar("beto")
        self.assertEqual(auth.rol_actual, P.PROPIETARIO)
        self.entrar("ana")
        self.assertEqual(auth.rol_actual, P.LECTOR)
        self.entrar("beto")
        self.assertEqual(auth.rol_actual, P.PROPIETARIO, "el rol queda guardado")

    def test_cerrar_sesion_borra_el_rol(self):
        auth.registrar("duena", CLAVE, CLAVE)
        self.entrar("duena")
        auth.cerrar_sesion()
        self.assertIsNone(auth.rol_actual)


class TestGestion(Base):
    def setUp(self):
        super().setUp()
        auth.registrar("duena", CLAVE, CLAVE)
        self.entrar("duena")

    def test_crear_con_clave_temporal_que_se_cambia_al_entrar(self):
        ok, msg = auth.crear_usuario("cajero", TEMPORAL, P.LECTOR)
        self.assertTrue(ok, msg)
        self.assertTrue(self.entrar("cajero", TEMPORAL)[0])
        self.assertTrue(auth.debe_cambiar_clave)
        self.assertFalse(auth.cambiar_clave("mala", CLAVE, CLAVE)[0])
        self.assertFalse(auth.cambiar_clave(TEMPORAL, TEMPORAL, TEMPORAL)[0], "debe ser distinta")
        self.assertTrue(auth.cambiar_clave(TEMPORAL, CLAVE, CLAVE)[0])
        self.assertFalse(auth.debe_cambiar_clave)
        self.assertTrue(self.entrar("cajero")[0])
        self.assertFalse(auth.debe_cambiar_clave)

    def test_nadie_crea_propietarios_y_el_admin_tiene_limites(self):
        self.assertFalse(auth.crear_usuario("otro", TEMPORAL, P.PROPIETARIO)[0])
        auth.crear_usuario("admin1", TEMPORAL, P.ADMINISTRADOR)
        auth.crear_usuario("admin2", TEMPORAL, P.ADMINISTRADOR)
        auth.crear_usuario("editor1", TEMPORAL, P.EDITOR)
        self.entrar("admin1", TEMPORAL)
        self.assertFalse(auth.crear_usuario("admin3", TEMPORAL, P.ADMINISTRADOR)[0])
        self.assertTrue(auth.crear_usuario("lector1", TEMPORAL, P.LECTOR)[0])
        self.assertFalse(auth.cambiar_rol("admin2", P.LECTOR)[0], "no toca a otros administradores")
        self.assertFalse(auth.quitar_usuario("duena")[0], "no toca al propietario")
        self.assertTrue(auth.cambiar_rol("editor1", P.LECTOR)[0])
        self.assertFalse(auth.cambiar_rol("lector1", P.ADMINISTRADOR)[0])

    def test_editor_y_lector_no_gestionan(self):
        auth.crear_usuario("editor1", TEMPORAL, P.EDITOR)
        auth.crear_usuario("lector1", TEMPORAL, P.LECTOR)
        self.entrar("editor1", TEMPORAL)
        self.assertFalse(auth.crear_usuario("x_x", TEMPORAL, P.LECTOR)[0])
        self.assertFalse(auth.activar("lector1", False)[0])
        self.assertEqual(len(usuarios.listar()), 3)

    def test_no_se_gestiona_a_si_mismo(self):
        self.assertFalse(auth.cambiar_rol("duena", P.LECTOR)[0])
        self.assertFalse(auth.quitar_usuario("duena")[0])

    def test_desactivar_impide_entrar_y_quitar_borra(self):
        auth.crear_usuario("cajero", TEMPORAL, P.LECTOR)
        self.assertTrue(auth.activar("cajero", False)[0])
        ok, msg = self.entrar("cajero", TEMPORAL)
        self.assertFalse(ok)
        self.assertIn("desactivada", msg)
        self.entrar("duena")
        auth.activar("cajero", True)
        self.assertTrue(self.entrar("cajero", TEMPORAL)[0])
        self.entrar("duena")
        self.assertTrue(auth.quitar_usuario("cajero")[0])
        self.assertIsNone(usuarios.get_usuario("cajero"))

    def test_restablecer_clave(self):
        auth.crear_usuario("cajero", TEMPORAL, P.LECTOR)
        self.assertTrue(auth.restablecer_clave("cajero", "Nueva#Temporal9")[0])
        self.assertTrue(self.entrar("cajero", "Nueva#Temporal9")[0])
        self.assertTrue(auth.debe_cambiar_clave)

    def test_transferir_propiedad(self):
        auth.crear_usuario("socio", TEMPORAL, P.ADMINISTRADOR)
        self.assertFalse(auth.transferir_propiedad("socio", "mala")[0])
        ok, _ = auth.transferir_propiedad("socio", CLAVE)
        self.assertTrue(ok)
        self.assertEqual(auth.rol_actual, P.ADMINISTRADOR)
        roles = {u["nombre"]: u["rol"] for u in auth.listar_usuarios()}
        self.assertEqual(roles, {"duena": P.ADMINISTRADOR, "socio": P.PROPIETARIO})
        self.assertEqual(sum(r == P.PROPIETARIO for r in roles.values()), 1, "siempre un propietario")

    def test_listar_no_entrega_hash_ni_sal(self):
        auth.crear_usuario("cajero", TEMPORAL, P.LECTOR)
        for u in auth.listar_usuarios():
            self.assertNotIn("hash", u)
            self.assertNotIn("salt", u)


if __name__ == "__main__":
    unittest.main()
