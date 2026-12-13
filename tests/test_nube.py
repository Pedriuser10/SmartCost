"""Pruebas de Google e invitaciones (services/nube.py y services/cuentas_google.py).

Usan un servidor HTTP falso en 127.0.0.1 que imita a Supabase: no salen a internet ni tocan
ningún proyecto real. Cuentas y correos ficticios; carpeta de datos temporal.
"""
import base64
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import rutas, usuarios  # noqa: E402
from services import auth, cuentas_google as G, google_login, nube, permisos as P  # noqa: E402

ANON = "clave-publica-de-prueba"
NEGOCIO = "11111111-1111-4111-8111-111111111111"
OTRO = "22222222-2222-4222-8222-222222222222"


class Falso(BaseHTTPRequestHandler):
    """Imita las rutas de Supabase que usa la app. El estado vive en la clase del servidor."""

    def log_message(self, *a):
        pass

    def _responder(self, estado, cuerpo=None):
        datos = b"" if cuerpo is None else json.dumps(cuerpo).encode()
        self.send_response(estado)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def _cuerpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        e = self.server.estado
        partes = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(partes.query))
        e["peticiones"].append((partes.path, self.headers.get("apikey"), self.headers.get("Authorization")))
        if self.headers.get("apikey") != ANON:
            return self._responder(401, {"message": "Invalid API key"})
        cuerpo = self._cuerpo()
        if partes.path == "/auth/v1/token" and q.get("grant_type") == "pkce":
            reto = base64.urlsafe_b64encode(hashlib.sha256(cuerpo["code_verifier"].encode()).digest()).rstrip(b"=")
            if cuerpo.get("auth_code") != "codigo-bueno" or reto.decode() != e["reto"]:
                return self._responder(400, {"error_code": "bad_code_verifier", "msg": "code challenge does not match"})
            return self._responder(200, e["sesion"])
        if partes.path == "/auth/v1/token" and q.get("grant_type") == "refresh_token":
            e["refrescos"] += 1
            return self._responder(200, {**e["sesion"], "access_token": "token-nuevo"})
        if partes.path == "/auth/v1/logout":
            return self._responder(204)
        if partes.path.startswith("/rest/v1/rpc/"):
            if self.headers.get("Authorization") not in ("Bearer token-1", "Bearer token-nuevo"):
                return self._responder(401, {"message": "JWT expired"})
            funcion = partes.path.rsplit("/", 1)[1]
            e["llamadas"].append((funcion, cuerpo))
            r = e["rpc"].get(funcion)
            if r is None:
                return self._responder(404, {"code": "PGRST202", "message": "no existe"})
            estado, datos = r(cuerpo) if callable(r) else (200, r)
            return self._responder(estado, datos)
        self._responder(404, {})

    def do_DELETE(self):
        e = self.server.estado
        e["llamadas"].append(("DELETE " + self.path, None))
        self._responder(200, [{"usuario_id": "x"}])


def sesion_json(correo="duena@ejemplo.cl", verificado=True):
    return {"access_token": "token-1", "refresh_token": "refresco-1", "expires_in": 3600,
            "user": {"id": "uid-1", "email": correo, "user_metadata": {"full_name": "Dueña Prueba"},
                     "email_confirmed_at": "2026-12-12T00:00:00Z" if verificado else None}}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        rutas.configurar(self._tmp.name)
        os.makedirs(rutas.datos_dir())
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
        self.servidor.estado = {"peticiones": [], "llamadas": [], "rpc": {}, "refrescos": 0,
                                "sesion": sesion_json(), "reto": ""}
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self._activo = True
        config = os.path.join(self._tmp.name, "nube.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({"url": f"http://127.0.0.1:{self.servidor.server_port}", "anon_key": ANON}, f)
        self._env = os.environ.get("SMARTCOST_NUBE_CONFIG")
        os.environ["SMARTCOST_NUBE_CONFIG"] = config
        self._iter = auth.ITERACIONES
        auth.ITERACIONES = 1000
        auth.cerrar_sesion()
        G.sesion = None

    def detener_servidor(self):
        if self._activo:
            self.servidor.shutdown()
            self.servidor.server_close()
            self._activo = False

    def tearDown(self):
        self.detener_servidor()
        if self._env is None:
            os.environ.pop("SMARTCOST_NUBE_CONFIG", None)
        else:
            os.environ["SMARTCOST_NUBE_CONFIG"] = self._env
        auth.ITERACIONES = self._iter
        auth.cerrar_sesion()
        G.sesion = None
        self._tmp.cleanup()

    @property
    def e(self):
        return self.servidor.estado

    def iniciar_google(self, correo="duena@ejemplo.cl", verificado=True):
        self.e["sesion"] = sesion_json(correo, verificado)
        verifier, reto = nube.pkce()
        self.e["reto"] = reto
        return nube.canjear("codigo-bueno", verifier)

    def cuenta_local(self, rol=P.PROPIETARIO):
        self.assertTrue(auth.registrar("duena", "Prueba#2026x", "Prueba#2026x")[0])
        self.assertTrue(auth.iniciar_sesion("duena", "Prueba#2026x")[0])
        self.assertEqual(auth.rol_actual, rol)


class TestConexion(Base):
    def test_sin_configuracion_no_hay_nube(self):
        os.environ["SMARTCOST_NUBE_CONFIG"] = os.path.join(self._tmp.name, "no_existe.json")
        self.assertFalse(nube.configurada())
        with self.assertRaises(nube.ErrorNube):
            nube.url_google("cl.uct.smartcost://login", "x")

    def test_solo_https(self):
        with open(os.environ["SMARTCOST_NUBE_CONFIG"], "w", encoding="utf-8") as f:
            json.dump({"url": "http://ejemplo.cl", "anon_key": ANON}, f)
        self.assertFalse(nube.configurada())

    def test_pkce_s256(self):
        verifier, reto = nube.pkce()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        esperado = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(reto, esperado)
        self.assertNotEqual(nube.pkce()[0], verifier, "cada intento usa un verifier nuevo")

    def test_url_google(self):
        url = nube.url_google("cl.uct.smartcost://login", "RETO")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.assertTrue(url.startswith(f"http://127.0.0.1:{self.servidor.server_port}/auth/v1/authorize?"))
        self.assertEqual(q, {"provider": "google", "redirect_to": "cl.uct.smartcost://login",
                             "code_challenge": "RETO", "code_challenge_method": "s256"})

    def test_leer_retorno(self):
        self.assertEqual(nube.leer_retorno("cl.uct.smartcost://login?code=abc"), "abc")
        with self.assertRaisesRegex(nube.ErrorNube, "Cancelaste"):
            nube.leer_retorno("cl.uct.smartcost://login#error=access_denied&error_description=x")
        with self.assertRaises(nube.ErrorNube):
            nube.leer_retorno("cl.uct.smartcost://login")

    def test_canjear_y_datos_de_la_sesion(self):
        s = self.iniciar_google("Duena@Ejemplo.cl")
        self.assertEqual((s.correo, s.nombre, s.verificado), ("duena@ejemplo.cl", "Dueña Prueba", True))
        self.assertNotIn("token-1", repr(s), "los tokens no aparecen al mostrar la sesión")
        ruta, apikey, _ = self.e["peticiones"][-1]
        self.assertEqual((ruta, apikey), ("/auth/v1/token", ANON))

    def test_verifier_equivocado(self):
        self.e["reto"] = nube.pkce()[1]
        with self.assertRaises(nube.ErrorNube) as ctx:
            nube.canjear("codigo-bueno", nube.pkce()[0])
        self.assertEqual(ctx.exception.estado, 400)

    def test_rpc_usa_el_token_y_refresca_si_vence(self):
        s = self.iniciar_google()
        self.e["rpc"]["mis_negocios"] = []
        nube.rpc(s, "mis_negocios")
        self.assertEqual(self.e["peticiones"][-1][2], "Bearer token-1")
        s.expira = 0
        nube.rpc(s, "mis_negocios")
        self.assertEqual(self.e["refrescos"], 1)
        self.assertEqual(self.e["peticiones"][-1][2], "Bearer token-nuevo")

    def test_errores_legibles(self):
        s = self.iniciar_google()
        self.e["rpc"]["invitar"] = lambda c: (403, {"code": "42501", "message": "Tu rol no permite invitar con ese rol"})
        with self.assertRaisesRegex(nube.ErrorNube, "Tu rol no permite"):
            nube.rpc(s, "invitar")
        with self.assertRaisesRegex(nube.ErrorNube, "Falta aplicar la migración"):
            nube.rpc(s, "no_existe")
        s.access_token = "token-viejo"
        with self.assertRaisesRegex(nube.ErrorNube, "Vuelve a entrar con Google"):
            nube.rpc(s, "mis_negocios")

    def test_sin_conexion(self):
        s = self.iniciar_google()
        self.detener_servidor()
        with self.assertRaisesRegex(nube.ErrorNube, "No hay conexión"):
            nube.rpc(s, "mis_negocios")


class TestEntrar(Base):
    def test_dispositivo_nuevo_crea_su_negocio(self):
        self.e["rpc"].update(mis_negocios=[], crear_negocio=NEGOCIO)
        r = G.despues_de_google(self.iniciar_google())
        self.assertEqual(r.accion, G.ELEGIR)
        self.assertIsNone(auth.usuario_actual, "todavía no entra: debe elegir")
        r = G.crear_negocio("  Almacén   La Esquina ")
        self.assertEqual(r.accion, G.ENTRAR)
        self.assertEqual(self.e["llamadas"][-1], ("crear_negocio", {"p_nombre": "Almacén La Esquina"}))
        self.assertEqual((auth.usuario_actual, auth.rol_actual, auth.metodo_actual),
                         ("duena@ejemplo.cl", P.PROPIETARIO, auth.GOOGLE))
        self.assertEqual(G.vinculo(), {"negocio_id": NEGOCIO, "nombre": "Almacén La Esquina"})
        with open(os.path.join(rutas.datos_dir(), G.ARCHIVO_VINCULO), encoding="utf-8") as f:
            self.assertNotIn("token", f.read(), "el vínculo no guarda tokens")

    def test_dispositivo_vinculado_entra_con_el_rol_de_la_nube(self):
        G._vincular({"negocio_id": NEGOCIO, "nombre": "Almacén"})
        self.e["rpc"]["mis_negocios"] = [{"negocio_id": NEGOCIO, "nombre": "Almacén", "rol": "editor"}]
        r = G.despues_de_google(self.iniciar_google("editor@ejemplo.cl"))
        self.assertEqual(r.accion, G.ENTRAR)
        self.assertEqual((auth.usuario_actual, auth.rol_actual), ("editor@ejemplo.cl", P.EDITOR))
        self.assertFalse(auth.debe_cambiar_clave)

    def test_no_miembro_no_entra_y_puede_usar_un_codigo(self):
        G._vincular({"negocio_id": NEGOCIO, "nombre": "Almacén"})
        self.e["rpc"]["mis_negocios"] = [{"negocio_id": OTRO, "nombre": "Otro", "rol": "propietario"}]
        r = G.despues_de_google(self.iniciar_google("nueva@ejemplo.cl"))
        self.assertEqual(r.accion, G.SIN_ACCESO)
        self.assertIsNone(auth.usuario_actual)
        self.e["rpc"]["aceptar_invitacion"] = [{"negocio_id": NEGOCIO, "nombre": "Almacén", "rol": "lector"}]
        r = G.aceptar("abcd-1234-ef56")
        self.assertEqual(r.accion, G.ENTRAR)
        self.assertEqual(auth.rol_actual, P.LECTOR)
        self.assertEqual(self.e["llamadas"][-1], ("aceptar_invitacion", {"p_codigo": "abcd-1234-ef56"}))

    def test_codigo_de_otro_negocio_no_entra_aqui(self):
        G._vincular({"negocio_id": NEGOCIO, "nombre": "Almacén"})
        self.e["rpc"].update(mis_negocios=[], aceptar_invitacion=[{"negocio_id": OTRO, "nombre": "Otro", "rol": "editor"}])
        G.despues_de_google(self.iniciar_google("nueva@ejemplo.cl"))
        r = G.aceptar("AAAA-BBBB-CCCC")
        self.assertEqual(r.accion, G.SIN_ACCESO)
        self.assertIsNone(auth.usuario_actual)
        self.assertEqual(G.vinculo()["negocio_id"], NEGOCIO, "el vínculo no cambia")

    def test_dispositivo_con_cuentas_locales_queda_protegido(self):
        self.cuenta_local()
        auth.cerrar_sesion()
        self.e["rpc"].update(mis_negocios=[{"negocio_id": OTRO, "nombre": "Otro", "rol": "propietario"}],
                             crear_negocio=NEGOCIO)
        r = G.despues_de_google(self.iniciar_google("ajena@ejemplo.cl"))
        self.assertEqual(r.accion, G.PROTEGIDO)
        self.assertIsNone(auth.usuario_actual)
        with self.assertRaises(G.ErrorCuenta):
            G.crear_negocio("Me quedo con todo")
        with self.assertRaises(G.ErrorCuenta):
            G.elegir({"negocio_id": OTRO, "nombre": "Otro", "rol": "propietario"})
        self.assertIsNone(G.vinculo())

    def test_correo_sin_verificar(self):
        with self.assertRaisesRegex(G.ErrorCuenta, "verificado"):
            G.despues_de_google(self.iniciar_google(verificado=False))

    def test_vinculo_danado_no_se_toca(self):
        ruta = os.path.join(rutas.datos_dir(), G.ARCHIVO_VINCULO)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("{roto")
        self.e["rpc"]["mis_negocios"] = []
        with self.assertRaisesRegex(G.ErrorCuenta, "dañado"):
            G.despues_de_google(self.iniciar_google())
        with open(ruta, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{roto")

    def test_google_no_cambia_ni_traspasa_claves(self):
        auth.entrar_con_google("editor@ejemplo.cl", "", P.PROPIETARIO)
        self.assertIn("Google", auth.cambiar_clave("a", "b", "b")[1])
        self.assertIn("usuario y contraseña", auth.transferir_propiedad("x", "y")[1])
        with self.assertRaises(ValueError):
            auth.entrar_con_google("x@ejemplo.cl", "", "jefe")

    def test_el_login_local_sigue_igual(self):
        self.cuenta_local()
        self.assertEqual(auth.metodo_actual, auth.LOCAL)
        auth.cerrar_sesion()
        self.assertIsNone(auth.metodo_actual)


class TestConectarEInvitar(Base):
    def conectado(self, rol="propietario"):
        G._vincular({"negocio_id": NEGOCIO, "nombre": "Almacén"})
        self.e["rpc"]["mis_negocios"] = [{"negocio_id": NEGOCIO, "nombre": "Almacén", "rol": rol}]
        G.sesion = self.iniciar_google()

    def test_propietario_local_conecta_el_dispositivo(self):
        self.cuenta_local()
        self.e["rpc"].update(mis_negocios=[], crear_negocio=NEGOCIO)
        negocio = G.conectar_dispositivo(self.iniciar_google(), nombre="Almacén")
        self.assertEqual(negocio["rol"], P.PROPIETARIO)
        self.assertEqual(G.vinculo()["negocio_id"], NEGOCIO)
        self.assertEqual(auth.usuario_actual, "duena", "sigue con su sesión local")
        with self.assertRaisesRegex(G.ErrorCuenta, "ya está conectado"):
            G.conectar_dispositivo(self.iniciar_google(), nombre="Otro")

    def test_solo_el_propietario_local_conecta(self):
        self.cuenta_local()
        usuarios.actualizar_usuario("duena", rol=P.ADMINISTRADOR)
        auth.cerrar_sesion()
        auth.iniciar_sesion("duena", "Prueba#2026x")
        with self.assertRaisesRegex(G.ErrorCuenta, "Solo el propietario"):
            G.conectar_dispositivo(self.iniciar_google(), nombre="Almacén")
        auth.entrar_con_google("duena@ejemplo.cl", "", P.PROPIETARIO)
        with self.assertRaisesRegex(G.ErrorCuenta, "usuario y contraseña"):
            G.conectar_dispositivo(self.iniciar_google(), nombre="Almacén")

    def test_conectar_a_un_negocio_existente_solo_si_es_propietario(self):
        self.cuenta_local()
        self.e["rpc"]["mis_negocios"] = [{"negocio_id": OTRO, "nombre": "Otro", "rol": "editor"}]
        with self.assertRaisesRegex(G.ErrorCuenta, "propietario"):
            G.conectar_dispositivo(self.iniciar_google(), negocio={"negocio_id": OTRO, "nombre": "Otro"})
        self.assertIsNone(G.vinculo())

    def test_invitar_y_correo(self):
        self.conectado()
        self.e["rpc"]["invitar"] = [{"id": "inv-1", "codigo": "ABCD-1234-EF56", "correo": "nueva@ejemplo.cl",
                                     "rol": "editor", "vence_en": "2026-12-19T00:00:00Z"}]
        inv = G.invitar("  Nueva@Ejemplo.cl ", P.EDITOR)
        self.assertEqual(self.e["llamadas"][-1], ("invitar", {"p_negocio": NEGOCIO, "p_correo": "nueva@ejemplo.cl",
                                                             "p_rol": "editor"}))
        enlace = G.correo_invitacion(inv, "Dueña Prueba")
        partes = urllib.parse.urlsplit(enlace)
        self.assertEqual((partes.scheme, partes.path), ("mailto", "nueva@ejemplo.cl"))
        q = dict(urllib.parse.parse_qsl(partes.query))
        self.assertIn("Almacén", q["subject"])
        self.assertIn("ABCD-1234-EF56", q["body"])
        self.assertIn("Continuar con Google", q["body"])
        self.assertNotIn("+", partes.query, "los espacios van como %20 (algunas apps muestran el «+»)")

    def test_limites_de_rol_al_invitar(self):
        self.conectado("administrador")
        with self.assertRaisesRegex(G.ErrorCuenta, "Tu rol no permite"):
            G.invitar("a@ejemplo.cl", P.ADMINISTRADOR)
        with self.assertRaisesRegex(G.ErrorCuenta, "Tu rol no permite"):
            G.invitar("a@ejemplo.cl", P.PROPIETARIO)
        with self.assertRaisesRegex(G.ErrorCuenta, "Solo el propietario quita"):
            G.quitar("uid-2")
        self.assertFalse(any(f == "invitar" for f, _ in self.e["llamadas"]), "ni siquiera se pidió al servidor")

    def test_editor_no_gestiona(self):
        self.conectado("editor")
        for accion in (lambda: G.invitar("a@ejemplo.cl", P.LECTOR), G.pendientes, G.miembros):
            with self.assertRaisesRegex(G.ErrorCuenta, "Solo el propietario o un administrador"):
                accion()

    def test_pendientes_revocar_miembros_quitar(self):
        self.conectado()
        self.e["rpc"].update(invitaciones_pendientes=[{"id": "inv-1", "correo": "a@ejemplo.cl"}],
                             revocar_invitacion=None, miembros_del_negocio=[{"usuario_id": "uid-1"}])
        self.e["rpc"]["revocar_invitacion"] = lambda c: (204, None)
        self.assertEqual(len(G.pendientes()), 1)
        G.revocar("inv-1")
        self.assertEqual(self.e["llamadas"][-1], ("revocar_invitacion", {"p_id": "inv-1"}))
        self.assertEqual(len(G.miembros()), 1)
        G.quitar("uid-2")
        self.assertIn(f"negocio_id=eq.{NEGOCIO}", self.e["llamadas"][-1][0])

    def test_sin_vinculo_no_se_invita(self):
        G.sesion = self.iniciar_google()
        with self.assertRaisesRegex(G.ErrorCuenta, "Conecta este dispositivo"):
            G.invitar("a@ejemplo.cl", P.LECTOR)


class TestNavegador(Base):
    """Flujo completo en el PC: navegador simulado que vuelve a 127.0.0.1 con el código."""

    def entrar(self, codigo="codigo-bueno"):
        import queue
        import urllib.request
        cola = queue.Queue()

        def abrir(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            self.assertEqual(q["redirect_to"], google_login.RETORNO_PC)
            self.e["reto"] = q["code_challenge"]  # Supabase recuerda el reto del intento

            def volver():
                with urllib.request.urlopen(f"{google_login.RETORNO_PC}?code={codigo}", timeout=5) as r:
                    cola.put(("pagina", r.read().decode()))
            threading.Thread(target=volver, daemon=True).start()
            return True

        google_login.iniciar(lambda s: cola.put(("listo", s)), lambda m: cola.put(("error", m)),
                             lambda f, *a: f(*a), abrir=abrir)
        eventos = dict(cola.get(timeout=10) for _ in range(2))
        return eventos

    def tearDown(self):
        google_login.cancelar()
        super().tearDown()

    def test_vuelta_del_navegador(self):
        eventos = self.entrar()
        self.assertIn("Listo", eventos["pagina"])
        self.assertEqual(eventos["listo"].correo, "duena@ejemplo.cl")
        self.assertFalse(google_login.esperando())

    def test_dos_veces_seguidas_libera_el_puerto(self):
        self.entrar()
        import time
        time.sleep(0.3)
        self.assertEqual(self.entrar()["listo"].correo, "duena@ejemplo.cl")

    def test_codigo_ajeno_no_sirve(self):
        eventos = self.entrar(codigo="codigo-de-otro")
        self.assertIn("error", eventos)

    def test_sin_navegador(self):
        errores = []
        google_login.iniciar(lambda s: None, errores.append, lambda f, *a: f(*a), abrir=lambda url: False)
        self.assertEqual(errores, ["No se pudo abrir el navegador."])
        self.assertFalse(google_login.esperando())

    def test_en_hilo_entrega_errores_como_mensaje(self):
        import queue
        cola = queue.Queue()

        def falla():
            raise G.ErrorCuenta("mensaje claro")

        google_login.en_hilo(falla, cola.put, lambda m: cola.put(("error", m)), lambda f, *a: f(*a))
        self.assertEqual(cola.get(timeout=5), ("error", "mensaje claro"))
        google_login.en_hilo(lambda: 1 / 0, cola.put, lambda m: cola.put(("error", m)), lambda f, *a: f(*a))
        self.assertEqual(cola.get(timeout=5), ("error", google_login.ERROR_INESPERADO))


class TestPanel(Base):
    def test_panel_segun_el_estado(self):
        self.assertEqual(G.panel()["negocio"], None)
        G._vincular({"negocio_id": NEGOCIO, "nombre": "Almacén"})
        self.assertIsNone(G.panel()["correo"], "sin Google: solo se ofrece entrar")
        self.e["rpc"].update(mis_negocios=[{"negocio_id": NEGOCIO, "nombre": "Almacén", "rol": "administrador"}],
                             invitaciones_pendientes=[{"id": "i"}], miembros_del_negocio=[{"usuario_id": "u"}])
        G.abrir_sesion(self.iniciar_google())
        datos = G.panel()
        self.assertEqual((datos["rol"], len(datos["pendientes"]), len(datos["miembros"])), ("administrador", 1, 1))
        self.e["rpc"]["mis_negocios"] = [{"negocio_id": NEGOCIO, "nombre": "Almacén", "rol": "lector"}]
        self.assertEqual(G.panel()["pendientes"], [], "un lector no recibe la lista")

    def test_cerrar_sesion_google_no_espera_a_la_red(self):
        G.sesion = self.iniciar_google()
        self.detener_servidor()
        import time
        t = time.time()
        G.cerrar_sesion_google()
        self.assertIsNone(G.sesion)
        self.assertLess(time.time() - t, 0.5)


if __name__ == "__main__":
    unittest.main()
