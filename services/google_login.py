"""Abrir el navegador para entrar con Google y recibir la vuelta (etapa 1 de la nube, 2026-12-12).

- Android: el navegador vuelve con el enlace `cl.uct.smartcost://login?code=...`, que el
  sistema entrega a la app (filtro en recursos/android/filtros_intent.xml).
- PC: un servidor mínimo en 127.0.0.1 (solo la propia máquina) recibe la vuelta una vez y
  se apaga. Vence a los 5 minutos.

Solo se acepta la vuelta de un intento en curso, y el código sirve únicamente junto al
`code_verifier` de ese intento, que no sale de este proceso.

Sin Kivy: quien llama entrega `en_principal(funcion, *args)` para volver al hilo de la
interfaz (en la app, Clock.schedule_once).
"""
import logging
import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

from services import cuentas_google, nube

log = logging.getLogger("smartcost.google")

ESQUEMA_ANDROID = "cl.uct.smartcost"
RETORNO_ANDROID = f"{ESQUEMA_ANDROID}://login"
PUERTO_PC = 53117
RETORNO_PC = f"http://127.0.0.1:{PUERTO_PC}/smartcost"
ESPERA_PC = 300  # segundos

PAGINA_LISTA = ("<!doctype html><meta charset='utf-8'><title>SmartCost</title>"
                "<body style='font-family:sans-serif;text-align:center;padding:3em'>"
                "<h2>{titulo}</h2><p>Ya puedes cerrar esta pestaña y volver a SmartCost.</p></body>")

ERROR_INESPERADO = "Algo falló al conectar con la nube. Intenta de nuevo."


def mensaje_de(ex):
    if isinstance(ex, (nube.ErrorNube, cuentas_google.ErrorCuenta)):
        return str(ex)
    log.exception("Error inesperado en la nube")
    return ERROR_INESPERADO


def en_hilo(funcion, al_listo, al_fallar, en_principal):
    """Corre `funcion()` fuera del hilo de la interfaz (la red puede tardar) y avisa en el principal."""
    def correr():
        try:
            resultado = funcion()
        except Exception as ex:  # noqa: BLE001 - todo error se muestra como mensaje
            en_principal(al_fallar, mensaje_de(ex))
        else:
            en_principal(al_listo, resultado)
    hilo = threading.Thread(target=correr, daemon=True, name="smartcost-nube")
    hilo.start()
    return hilo


def es_android():
    # python-for-android define esta variable; kivy.utils.platform la usa para lo mismo
    return "ANDROID_ARGUMENT" in os.environ


def abrir_enlace(url):
    """Abre un enlace (navegador o app de correo). Devuelve False si no hay con qué abrirlo."""
    if es_android():
        try:
            from jnius import autoclass, cast
            Intent = autoclass("android.content.Intent")
            Uri = autoclass("android.net.Uri")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            accion = Intent.ACTION_SENDTO if url.startswith("mailto:") else Intent.ACTION_VIEW
            intent = Intent(accion, Uri.parse(url))
            cast("android.app.Activity", PythonActivity.mActivity).startActivity(intent)
            return True
        except Exception as ex:  # noqa: BLE001 - p. ej. ninguna app de correo instalada
            log.warning("No se pudo abrir el enlace: %s", type(ex).__name__)
            return False
    import webbrowser
    return bool(webbrowser.open(url))


class _Intento:
    def __init__(self, verifier, al_listo, al_fallar, en_principal):
        self.verifier, self.al_listo, self.al_fallar, self.en_principal = verifier, al_listo, al_fallar, en_principal
        self.terminado = False

    def recibir(self, url_retorno):
        """Vuelta del navegador: canjea el código fuera del hilo de la interfaz."""
        if self.terminado:
            return
        self.terminado = True
        try:
            codigo = nube.leer_retorno(url_retorno)
        except nube.ErrorNube as ex:
            self.en_principal(self.al_fallar, str(ex))
            return
        en_hilo(lambda: nube.canjear(codigo, self.verifier), self.al_listo, self.al_fallar, self.en_principal)

    def fallar(self, mensaje):
        if not self.terminado:
            self.terminado = True
            self.en_principal(self.al_fallar, mensaje)


_actual = None
_servidor = None
_escuchando_android = False


def iniciar(al_listo, al_fallar, en_principal, abrir=None):
    """Abre el navegador. `al_listo(sesion)` o `al_fallar(mensaje)` se llaman en el hilo principal.
    `abrir` reemplaza a abrir_enlace (pruebas)."""
    global _actual
    cancelar()
    verifier, reto = nube.pkce()
    _actual = _Intento(verifier, al_listo, al_fallar, en_principal)
    try:
        if es_android():
            _escuchar_android()
            url = nube.url_google(RETORNO_ANDROID, reto)
        else:
            _escuchar_pc(_actual)
            url = nube.url_google(RETORNO_PC, reto)
    except (nube.ErrorNube, OSError) as ex:
        cancelar()
        al_fallar(str(ex) if isinstance(ex, nube.ErrorNube) else
                  "No se pudo preparar el inicio de sesión (¿hay otra ventana de SmartCost esperando a Google?).")
        return
    if not (abrir or abrir_enlace)(url):
        cancelar()
        al_fallar("No se pudo abrir el navegador.")


def cancelar():
    global _actual, _servidor
    if _actual is not None:
        _actual.terminado = True
        _actual = None
    if _servidor is not None:
        servidor, _servidor = _servidor, None
        _apagar(servidor)


def esperando():
    return _actual is not None and not _actual.terminado


# ---------- Android ----------

def _escuchar_android():
    global _escuchando_android
    if _escuchando_android:
        return
    from android import activity  # módulo de python-for-android
    activity.bind(on_new_intent=_nuevo_intent)
    _escuchando_android = True


def _nuevo_intent(intent):
    """El sistema entrega el enlace de vuelta (la actividad es singleTask: no se crea otra)."""
    try:
        datos = intent.getData()
        url = datos.toString() if datos is not None else ""
    except Exception:  # noqa: BLE001
        return
    if url.startswith(RETORNO_ANDROID) and _actual is not None:
        _actual.recibir(url)


# ---------- PC ----------

def _apagar(servidor):
    """Detiene el servidor y libera el puerto (en otro hilo: shutdown espera al bucle)."""
    def apagar():
        servidor.shutdown()
        servidor.server_close()
    threading.Thread(target=apagar, daemon=True).start()


def _escuchar_pc(intento):
    global _servidor

    class Retorno(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass  # la dirección lleva el código: no se registra

        def do_GET(self):
            partes = urllib.parse.urlsplit(self.path)
            if partes.path != "/smartcost":
                self.send_response(404)
                self.end_headers()
                return
            ok = "code=" in partes.query
            cuerpo = PAGINA_LISTA.format(titulo="Listo" if ok else "No se completó el inicio de sesión").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            intento.recibir(RETORNO_PC + "?" + partes.query)
            cancelar_servidor()

    def cancelar_servidor():
        global _servidor
        if _servidor is servidor:
            _servidor = None
        _apagar(servidor)

    servidor = HTTPServer(("127.0.0.1", PUERTO_PC), Retorno)
    _servidor = servidor
    threading.Thread(target=servidor.serve_forever, daemon=True, name="smartcost-google").start()

    def vencer():
        if _servidor is servidor:
            cancelar_servidor()
            intento.fallar("El inicio de sesión con Google tardó demasiado. Intenta de nuevo.")
    temporizador = threading.Timer(ESPERA_PC, vencer)
    temporizador.daemon = True
    temporizador.start()
