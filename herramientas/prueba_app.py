"""Prueba de regresión de la interfaz: abre la app real y recorre sus pantallas.

Usa una carpeta de datos TEMPORAL (copia de data/ del repositorio) y un usuario ficticio:
nunca lee ni modifica los datos del usuario. Termina con código 1 si algo falla.

Uso, desde la raíz del repositorio (necesita pantalla):
    python3 herramientas/prueba_app.py
    python3 herramientas/prueba_app.py --ancho 432 --alto 900 --capturas /ruta/carpeta

Los valores esperados corresponden a los datos de ejemplo de data/app.json.
"""
import argparse
import os
import shutil
import sys
import tempfile
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--ancho", type=int, default=1280)
parser.add_argument("--alto", type=int, default=860)
parser.add_argument("--capturas", default=None, help="carpeta donde guardar capturas de cada pantalla")
ARGS = parser.parse_args()

sys.path.insert(0, RAIZ)
os.chdir(RAIZ)
os.environ["KIVY_NO_ARGS"] = "1"  # los argumentos son de este script, no de Kivy
from kivy.config import Config  # noqa: E402

Config.set("graphics", "width", str(ARGS.ancho))
Config.set("graphics", "height", str(ARGS.alto))
Config.set("graphics", "resizable", "0")
Config.set("kivy", "log_level", "warning")

import main  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402

CLAVE = "Prueba#2026x"
DATOS = tempfile.mkdtemp(prefix="smartcost_prueba_")
resultados = []

# ---------- nube falsa (Google e invitaciones, 2026-12-12) ----------
# Un Supabase falso en 127.0.0.1 (el mismo de tests/test_nube.py) y un navegador simulado:
# la prueba nunca sale a internet ni abre un navegador de verdad.
import json  # noqa: E402
import threading  # noqa: E402
import urllib.parse  # noqa: E402
import urllib.request  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

from tests.test_nube import ANON, Falso, sesion_json  # noqa: E402

NUBE = {"quien": "duena@ejemplo.cl", "nombre": None, "roles": {}, "pendientes": [], "correos": []}
NEGOCIO_NUBE = "11111111-1111-4111-8111-111111111111"


def _mis_negocios(c):
    rol = NUBE["roles"].get(NUBE["quien"])
    return 200, ([{"negocio_id": NEGOCIO_NUBE, "nombre": NUBE["nombre"], "rol": rol}] if rol else [])


def _crear_negocio(c):
    NUBE["nombre"], NUBE["roles"][NUBE["quien"]] = c["p_nombre"], "propietario"
    return 200, NEGOCIO_NUBE


def _invitar(c):
    inv = {"id": f"inv-{len(NUBE['pendientes']) + 1}", "codigo": "ABCD-1234-EF56", "correo": c["p_correo"],
           "rol": c["p_rol"], "vence_en": "2026-12-19T12:00:00+00:00", "vencida": False}
    NUBE["pendientes"].append(inv)
    return 200, [inv]


def _revocar(c):
    NUBE["pendientes"] = [i for i in NUBE["pendientes"] if i["id"] != c["p_id"]]
    return 204, None


def _miembros(c):
    return 200, [{"usuario_id": f"uid-{n}", "correo": correo, "nombre": "", "rol": rol, "soy_yo": correo == NUBE["quien"]}
                 for n, (correo, rol) in enumerate(sorted(NUBE["roles"].items()))]


SERVIDOR_NUBE = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
SERVIDOR_NUBE.estado = {"peticiones": [], "llamadas": [], "refrescos": 0, "sesion": sesion_json(), "reto": "",
                        "rpc": {"mis_negocios": _mis_negocios, "crear_negocio": _crear_negocio, "invitar": _invitar,
                                "invitaciones_pendientes": lambda c: (200, NUBE["pendientes"]),
                                "revocar_invitacion": _revocar, "miembros_del_negocio": _miembros}}
threading.Thread(target=SERVIDOR_NUBE.serve_forever, daemon=True).start()
with open(os.path.join(DATOS, "nube.json"), "w", encoding="utf-8") as _f:
    json.dump({"url": f"http://127.0.0.1:{SERVIDOR_NUBE.server_port}", "anon_key": ANON}, _f)
os.environ["SMARTCOST_NUBE_CONFIG"] = os.path.join(DATOS, "nube.json")


def navegador_simulado(url):
    """En lugar del navegador: Supabase y Google responden al instante con la cuenta NUBE["quien"]."""
    if url.startswith("mailto:"):
        NUBE["correos"].append(url)
        return True
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    SERVIDOR_NUBE.estado["reto"] = q["code_challenge"]
    SERVIDOR_NUBE.estado["sesion"] = sesion_json(NUBE["quien"])

    def volver():
        urllib.request.urlopen(q["redirect_to"] + "?code=codigo-bueno", timeout=5).close()
    threading.Thread(target=volver, daemon=True).start()
    return True


def verificar(descripcion, condicion, detalle=""):
    resultados.append((bool(condicion), descripcion, detalle))


class PruebaApp(main.SmartCostApp):
    @property
    def user_data_dir(self):
        return DATOS

    def build(self):
        raiz = super().build()
        # La app copia data/usuarios.json (cuentas reales del PC) a la carpeta temporal: se borra
        # esa copia para empezar sin cuentas (la primera que se crea es la del propietario)
        copia = os.path.join(DATOS, "datos", "usuarios.json")
        if os.path.exists(copia):
            os.remove(copia)
        return raiz

    def on_start(self):
        from services import google_login
        google_login.abrir_enlace = navegador_simulado
        self.pasos = [getattr(self, n) for n in sorted(dir(self)) if n.startswith("paso_")]
        Clock.schedule_once(lambda dt: self._correr(0), 1.5)

    def _correr(self, i):
        try:
            self.pasos[i]()
        except Exception:
            verificar(f"{self.pasos[i].__name__} sin excepciones", False, traceback.format_exc())
            return self._terminar()
        if i + 1 < len(self.pasos):
            Clock.schedule_once(lambda dt: self._correr(i + 1), 1.0)
        else:
            Clock.schedule_once(lambda dt: self._terminar(), 0.8)

    def _foto(self, nombre):
        if ARGS.capturas:
            os.makedirs(ARGS.capturas, exist_ok=True)
            ruta = os.path.join(ARGS.capturas, f"{nombre}_{ARGS.ancho}.png")
            Clock.schedule_once(lambda dt: Window.screenshot(name=ruta), 0.5)

    def _pantalla(self, nombre):
        return self.root.get_screen(nombre)

    def _plato(self, fragmento):
        from models import storage
        return next(p for p in storage.get_platos() if fragmento in p["nombre"].lower())

    def paso_01_login(self):
        login = self._pantalla("login")
        verificar("arranca en el inicio de sesión", self.root.current == "login")
        verificar("con la nube configurada aparece «Continuar con Google»", login.btn_google.parent is not None)
        login._ir_a(True)
        login.usuario_field.text, login.password_field.text, login.confirmar_field.text = "chef_prueba", CLAVE, CLAVE
        login._enviar()
        verificar("registro de cuenta", "creada" in login.mensaje.text.lower(), login.mensaje.text)
        login.password_field.text = "Otra#Clave1"
        login._enviar()
        verificar("contraseña errónea rechazada", self.root.current == "login" and "intento" in login.mensaje.text)
        login.password_field.text = CLAVE
        login._enviar()

    def paso_02_inicio(self):
        inicio = self._pantalla("inicio")
        verificar("entra al inicio", self.root.current == "inicio")
        verificar("saludo con el usuario", "chef_prueba" in inicio.lbl_saludo.text)
        verificar("aviso de unidades", "0 de 14" in inicio.lbl_aviso.text, inicio.lbl_aviso.text)
        self._foto("01_inicio")

    def paso_02b_navegacion(self):
        barra = self.root.barra
        nombres = {k: i.texto.text for k, i in barra.items.items()}
        verificar("nombres nuevos en la barra", nombres.get("mis_recetas") == "Recetas y preparados"
                  and nombres.get("menu_visual") == "Vitrina" and nombres.get("ingenieria_de_menu") == "Rentabilidad",
                  str(nombres))
        verificar("Inventario, Compras y Mermas ya no están marcados «Pronto» (etapa 10)",
                  not any(barra.items[k].proximamente for k in ("inventario", "compras", "mermas")))
        self.root.ir_a("confirmar_unidades")
        verificar("Unidades se abre desde la barra", self.root.current == "confirmar_unidades")
        verificar("Unidades queda marcada como activa", barra.items["confirmar_unidades"].texto.bold)
        self.root.ir_a("inicio")

    def paso_03_calcular(self):
        self.root.ir_a("calcular_costos")
        calc = self._pantalla("calcular_costos")
        calc._elegir_plato(self._plato("hamburguesa"))
        verificar("costo de la hamburguesa (fórmula histórica)", calc.lbl_costo.text == "$2.656", calc.lbl_costo.text)
        verificar("margen de la hamburguesa (sobre el precio sin IVA, etapa 11)",
                  "29,8 %" in calc.pildora_margen._texto.text, calc.pildora_margen._texto.text)
        ley = {clave: lbl.text for clave, (lbl, _t) in calc.ley.items()}
        partes = sum(calc.__dict__[f"seg_{c}"].size_hint_x for c in ("ins", "mano", "iva", "uti"))
        verificar("la distribución del precio muestra el IVA (16,0 % del precio)", ley.get("iva") == "IVA 16,0 %"
                  and abs(partes - 1) < 0.001, f"{ley} / suma {partes:.4f}")
        calc.seg_porciones.elegir("5")
        verificar("5 porciones", calc.lbl_costo.text == "$13.279", calc.lbl_costo.text)
        calc._restablecer()
        self._foto("02_calcular")

    def paso_04_ceviche_avisos(self):
        calc = self._pantalla("calcular_costos")
        calc._elegir_plato(self._plato("ceviche"))
        avisos = sum(1 for f in calc._filas.values() if f.slot_aviso.children)
        verificar("avisos de paquetes sin confirmar en el ceviche", avisos == 3, str(avisos))
        verificar("alerta de pérdida", bool(calc.slot_perdida.children))

    def paso_05_unidades(self):
        self.root.ir_a("confirmar_unidades")
        from models import storage
        lista = self._pantalla("confirmar_unidades")
        verificar("lista de unidades", "0 de 14" in lista.lbl_listos.text, lista.lbl_listos.text)
        lista._abrir(next(i for i in storage.get_insumos() if i["unidad"] == "2kg"))

    def paso_06_confirmar(self):
        self._pantalla("confirmar_insumo")._confirmar()
        verificar("confirmar una unidad", "1 de 14" in self._pantalla("confirmar_unidades").lbl_listos.text)
        verificar("insignia de Unidades baja a 13",
                  self.root.barra.items["confirmar_unidades"].insignia._texto.text == "13")

    def paso_07_costo_con_confirmacion(self):
        self.root.ir_a("calcular_costos")
        calc = self._pantalla("calcular_costos")
        calc._elegir_plato(self._plato("ceviche"))
        verificar("el ají confirmado (2 kg) baja el costo del ceviche", calc.lbl_costo.text == "$136.270",
                  calc.lbl_costo.text)

    def paso_08_recetas(self):
        self.root.ir_a("mis_recetas")
        recetas = self._pantalla("mis_recetas")
        verificar("tabla de insumos", len(recetas.tabla.children) >= 14, str(len(recetas.tabla.children)))
        self._foto("03_recetas")

    def paso_08b_dialogo_insumo(self):
        from models import storage
        recetas = self._pantalla("mis_recetas")
        recetas.abrir_dialogo(storage.get_insumos()[0])
        verificar("diálogo de edición de insumo", recetas.dialog is not None and recetas.dialog.parent is not None)

    def paso_08c_buscar(self):
        recetas = self._pantalla("mis_recetas")
        if recetas.dialog:
            recetas.dialog.dismiss()
        self._fila_antes = recetas._filas[0][1]
        recetas._buscar(None, "carn")  # filtra 0,25 s después de la última tecla

    def paso_08d_resultado_busqueda(self):
        recetas = self._pantalla("mis_recetas")
        visibles = [w for w in recetas.tabla.children if w in [f for _, f in recetas._filas]]
        verificar("el buscador filtra (carne y carne molida)", len(visibles) == 2, str(len(visibles)))
        recetas._buscar(None, "")
        recetas._aplicar_filtro()
        recetas.on_pre_enter()
        verificar("volver sin cambios no rearma la tabla", recetas._filas[0][1] is self._fila_antes)

    def paso_09_menu(self):
        self._pantalla("mis_recetas").dialog.dismiss()
        self.root.ir_a("menu_visual")
        menu = self._pantalla("menu_visual")
        verificar("tarjetas del menú", len(menu.grid.children) == 3, str(len(menu.grid.children)))
        self._foto("04_menu")

    def paso_09b_miniaturas(self):
        from kivymd.uix.fitimage import FitImage
        from models import miniaturas
        menu = self._pantalla("menu_visual")
        fuentes = [w.source for w in menu.walk() if isinstance(w, FitImage)]
        verificar("la Vitrina muestra miniaturas, no las fotos originales",
                  len(fuentes) == 3 and all(f.startswith(miniaturas.carpeta()) for f in fuentes), str(len(fuentes)))

    def paso_10_ingenieria(self):
        self.root.ir_a("ingenieria_de_menu")
        ing = self._pantalla("ingenieria_de_menu")
        verificar("barras de rentabilidad", len(ing.barras.children) == 3)
        self._foto("05_ingenieria")

    def paso_10b_productos_vacio(self):
        self.root.barra.items["productos"].dispatch("on_release")
        prod = self._pantalla("productos")
        verificar("Productos se abre desde la barra", self.root.current == "productos")
        verificar("sin productos muestra la invitación", "Aún no hay productos" in prod.tabla.children[0].children[0].text)
        prod.abrir_dialogo()
        c = prod.campos
        c["nombre"].text, c["categoria"].text, c["unidad_venta"].text = "Coca-Cola 350 ml", "Bebidas", "lata"
        c["costo"].text, c["precio_venta"].text, c["stock"].text, c["stock_minimo"].text = "650", "$1.200", "4", "6"
        verificar("vista previa del margen (con IVA)", "35,5 %" in prod.lbl_previa.text and "$358" in prod.lbl_previa.text,
                  prod.lbl_previa.text)
        prod._guardar()
        self._foto("06_productos")

    def paso_10c_productos_guardado(self):
        from models import productos
        prod = self._pantalla("productos")
        guardados = productos.listar()
        verificar("el producto queda en productos.json", len(guardados) == 1 and guardados[0]["precio_venta"] == 1200)
        verificar("la tabla muestra el producto", len(prod._filas) == 1)
        verificar("indicadores: margen y stock bajo", prod.kpi["margen"].text == "35,5 %" and prod.kpi["alertas"].text == "1",
                  f'{prod.kpi["margen"].text} / {prod.kpi["alertas"].text}')
        prod.abrir_dialogo(guardados[0])
        prod.campos["nombre"].text = ""
        prod._guardar()
        verificar("no guarda sin nombre", "nombre" in prod.lbl_error.text and productos.listar()[0]["nombre"] == "Coca-Cola 350 ml")
        prod.dialog.dismiss()
        prod._buscar(None, "bebidas")

    def paso_10d_productos_buscar(self):
        prod = self._pantalla("productos")
        filas = [f for _, f in prod._filas]
        verificar("buscar por categoría", sum(1 for w in prod.tabla.children if w in filas) == 1)
        prod.campo_buscar.text = ""

    def paso_10e_rentabilidad_unificada(self):
        self.root.ir_a("ingenieria_de_menu")
        ing = self._pantalla("ingenieria_de_menu")
        verificar("Rentabilidad junta preparados y productos", len(ing.barras.children) == 4,
                  str(len(ing.barras.children)))
        verificar("indicador de pérdidas", ing.kpi["perdida"].text == "2 de 4", ing.kpi["perdida"].text)
        ing._filtrar("producto")
        verificar("filtro Productos", len(ing.barras.children) == 1)
        self._foto("07_rentabilidad")

    def paso_10f_rentabilidad_abre_producto(self):
        from kivymd.uix.boxlayout import MDBoxLayout  # noqa: F401
        ing = self._pantalla("ingenieria_de_menu")
        filas = [w for w in ing.tabla.children if hasattr(w, "_tocable") and w._tocable]
        filas[0].dispatch("on_release")
        prod = self._pantalla("productos")
        verificar("tocar un producto abre su ficha", self.root.current == "productos"
                  and prod.dialog is not None and prod.campos["nombre"].text == "Coca-Cola 350 ml")
        prod.dialog.dismiss()
        ing._filtrar("todo")

    def paso_10g_inicio_combinado(self):
        self.root.ir_a("inicio")
        ini = self._pantalla("inicio")
        verificar("Inicio cuenta preparados y productos", "3 preparados y 1 producto" in ini.kpi["margen"][2].text,
                  ini.kpi["margen"][2].text)
        verificar("Inicio: stock bajo del producto", ini.kpi["productos"][1].text == "1"
                  and "1 bajo el mínimo" in ini.kpi["productos"][2].text, ini.kpi["productos"][2].text)
        textos = [f.children[0].children[-1].text for f in ini.filas_alerta]
        verificar("alertas: 2 pérdidas y 1 stock bajo", len(ini.filas_alerta) == 3 and textos[-1] == "Coca-Cola 350 ml",
                  str(textos))
        self._foto("08_inicio_alertas")

    def paso_10h_inicio_abre_alerta(self):
        ini = self._pantalla("inicio")
        ini.filas_alerta[-1].dispatch("on_release")
        prod = self._pantalla("productos")
        verificar("tocar la alerta abre el producto", self.root.current == "productos"
                  and prod.campos["nombre"].text == "Coca-Cola 350 ml")
        prod.dialog.dismiss()
        self.root.ir_a("inicio")
        ini._nuevo_producto()
        verificar("«Agregar producto» abre la ficha vacía", self.root.current == "productos"
                  and prod.campos["nombre"].text == "")
        prod.dialog.dismiss()

    def paso_10i_vitrina_con_productos(self):
        from views.menu_visual_screen import ProductCard
        self.root.ir_a("menu_visual")
        menu = self._pantalla("menu_visual")
        verificar("la Vitrina suma el producto", len(menu.grid.children) == 4, str(len(menu.grid.children)))
        menu.seg_filtro.elegir("producto")
        tarjetas = list(menu.grid.children)
        verificar("filtro Productos en la Vitrina", len(tarjetas) == 1 and isinstance(tarjetas[0], ProductCard))
        verificar("una tarjeta sola no se estira", menu.grid.cols == 1 or tarjetas[0].width < menu.grid.width * 0.6,
                  f"{tarjetas[0].width:.0f} de {menu.grid.width:.0f}")
        self._foto("09_vitrina_productos")

    def paso_10j_vitrina_abre_producto(self):
        menu = self._pantalla("menu_visual")
        menu.grid.children[0].dispatch("on_release")
        prod = self._pantalla("productos")
        verificar("tocar un producto de la Vitrina abre su ficha", self.root.current == "productos"
                  and prod.campos["nombre"].text == "Coca-Cola 350 ml")
        prod.dialog.dismiss()
        menu.seg_filtro.elegir("preparado")
        verificar("filtro Preparados en la Vitrina", len(menu.grid.children) == 3)
        menu.seg_filtro.elegir("todo")

    def paso_10k_mermas_vacio(self):
        self.root.barra.items["mermas"].dispatch("on_release")
        mer = self._pantalla("mermas")
        verificar("Mermas se abre desde la barra", self.root.current == "mermas")
        verificar("sin pérdidas: $0", mer.kpi["total"].text == "$0" and mer.registros == [], mer.kpi["total"].text)
        mer.abrir_dialogo()
        verificar("el diálogo lista los productos", len(mer.filas_opcion) == 1)
        mer._cambiar_tipo("ingrediente")
        bloqueados = [o for o, _ in mer.filas_opcion if not o.disponible]
        verificar("ingredientes sin confirmar no se pueden elegir", len(bloqueados) >= 5, str(len(bloqueados)))
        mer.seg_tipo.elegir("producto")
        mer.filas_opcion[0][1].dispatch("on_release")
        mer.campos["cantidad"].text = "3"
        mer._elegir_motivo("vencido")
        verificar("vista previa del costo", "$1.950" in mer.lbl_previa.text, mer.lbl_previa.text)
        mer._guardar()

    def paso_10l_mermas_guardada(self):
        from models import mermas, productos
        mer = self._pantalla("mermas")
        verificar("la pérdida queda en mermas.json", len(mermas.listar()) == 1
                  and mermas.listar()[0]["costo_total"] == "1950.00")
        verificar("la pérdida de un producto descuenta su stock (etapa 10)", productos.listar()[0]["stock"] == 1,
                  str(productos.listar()[0]["stock"]))
        verificar("indicadores de Mermas", mer.kpi["total"].text == "$1.950" and mer.kpi["motivo"].text == "Vencido",
                  mer.kpi["total"].text)
        self._foto("10_mermas")
        mer.filas[0].dispatch("on_release")
        mer.campos["cantidad"].text = "4"
        mer._guardar()
        verificar("corregir recalcula con el costo guardado", mermas.listar()[0]["costo_total"] == "2600.00")
        verificar("corregir la pérdida ajusta el stock", productos.listar()[0]["stock"] == 0,
                  str(productos.listar()[0]["stock"]))
        mer.abrir_dialogo()
        mer.campos["cantidad"].text = "1"
        mer._elegir_motivo("roto")
        mer._guardar()
        verificar("no guarda sin elegir qué se perdió", "Elige" in mer.lbl_error.text and len(mermas.listar()) == 1)
        mer.filas_opcion[0][1].dispatch("on_release")
        verificar("elegir en la lista marca la opción", mer._elegida is not None
                  and "Coca-Cola" in mer.lbl_elegida.text and mer.dialog.parent is not None)
        self._foto("11_mermas_dialogo")

    def paso_10m_mermas_cerrar(self):
        self._pantalla("mermas").dialog.dismiss()

    def paso_10n_inicio_perdidas_del_mes(self):
        self.root.ir_a("inicio")
        ini = self._pantalla("inicio")
        _t, valor, detalle = ini.kpi["perdidas"]
        verificar("Inicio: pérdidas del mes", valor.text == "$2.600" and "1 registro" in detalle.text
                  and "vencido" in detalle.text, f"{valor.text} / {detalle.text}")
        self._foto("12_inicio_perdidas")

    def paso_10o_inicio_abre_mermas(self):
        ini = self._pantalla("inicio")
        ini.kpis.children[0].dispatch("on_release")
        verificar("tocar Pérdidas del mes abre Mermas", self.root.current == "mermas")

    def _entrar(self, nombre, clave, nueva=None):
        """Cierra la sesión actual y entra; si la clave es temporal, la cambia por `nueva`."""
        self.root.ir_a("inicio")
        self._pantalla("inicio")._cerrar_sesion()
        login = self._pantalla("login")
        login.usuario_field.text, login.password_field.text = nombre, clave
        login._enviar()
        if nueva:
            login.campo_nueva.text = login.campo_repetir.text = nueva
            login._guardar_clave_nueva()

    def paso_10p_usuarios_panel(self):
        from services import permisos
        self.root.ir_a("usuarios")
        usu = self._pantalla("usuarios")
        verificar("el propietario entra a Usuarios", self.root.current == "usuarios"
                  and self.root.sm.current_screen.name == "usuarios", self.root.sm.current_screen.name)
        verificar("chef_prueba quedó como propietario", usu.usuarios[0]["rol"] == permisos.PROPIETARIO)
        usu.abrir_crear()
        usu.campo_nombre.text, usu.campo_temporal.text = "cajero", "Temporal#2026"
        usu.botones_rol[permisos.LECTOR].dispatch("on_release")
        usu._crear()
        usu.abrir_crear()
        usu.campo_nombre.text, usu.campo_temporal.text = "cocinero", "Temporal#2026"
        usu.botones_rol[permisos.EDITOR].dispatch("on_release")
        usu._crear()
        verificar("crear usuarios desde el panel", [u["rol"] for u in usu.usuarios] ==
                  [permisos.LECTOR, permisos.PROPIETARIO, permisos.EDITOR], str(usu.usuarios))

    def paso_10pa_usuarios_foto(self):
        # en un paso aparte: crear cuentas calcula hashes de contraseña (lento a propósito) y
        # la captura anterior salía con el cuadro viejo
        self._foto("13_usuarios")

    def paso_10q_lector_cambia_clave(self):
        from services import auth
        self._entrar("cajero", "Temporal#2026", nueva="Caja#Segura9")
        verificar("la clave temporal se cambia al entrar", self.root.current == "inicio"
                  and auth.rol_actual == "lector" and not auth.debe_cambiar_clave)
        verificar("«Crear cuenta» ya no aparece", self._pantalla("login").pestana_crear.parent is None)

    def paso_10r_lector_inicio(self):
        ini = self._pantalla("inicio")
        barra = self.root.barra
        verificar("lector: Inicio sin costos ni accesos rápidos", len(ini.kpis.children) == 1
                  and not ini.slot_acciones.children and all("Pérdida" not in str(f.children) for f in ini.filas_alerta))
        visibles = {i.pantalla for i in barra.lista.children if hasattr(i, "pantalla")}
        verificar("lector: la barra solo muestra lo permitido", visibles == {"inicio", "productos", "menu_visual",
                                                                              "acerca_de"}, str(visibles))
        self.root.ir_a("calcular_costos")
        dibujada = self.root.sm.current_screen.name
        verificar("lector: no puede abrir Calcular costos (ni se dibuja)", self.root.current == "inicio"
                  and dibujada == "inicio", f"{self.root.current} / dibujada: {dibujada}")
        self._foto("14_lector_inicio")

    def paso_10s_lector_productos(self):
        self.root.ir_a("productos")
        prod = self._pantalla("productos")
        verificar("lector: Productos sin costos ni botón agregar", not prod._costos and prod.btn_agregar.opacity == 0
                  and prod.btn_agregar.disabled)
        prod.abrir_dialogo(None)
        verificar("lector: no abre la ficha para editar", prod.dialog is None or not prod.dialog.parent)
        self._foto("15_lector_productos")

    def paso_10t_editor_no_elimina(self):
        from kivymd.uix.button import MDButtonText
        self._entrar("cocinero", "Temporal#2026", nueva="Cocina#2026x")
        self.root.ir_a("mermas")
        mer = self._pantalla("mermas")
        verificar("editor: entra a Mermas", self.root.current == "mermas")
        mer.filas[0].dispatch("on_release")
        textos = [w.text for w in mer.dialog.walk() if isinstance(w, MDButtonText)]
        verificar("editor: corrige mermas pero sin «Eliminar»", "GUARDAR" in textos and "ELIMINAR" not in textos,
                  str(textos))
        mer.dialog.dismiss()
        self.root.ir_a("usuarios")
        verificar("editor: no entra a Usuarios", self.root.current != "usuarios", self.root.current)

    def paso_10u_foto_producto(self):
        # el editor (sesión de 10t) le pone foto al producto; la foto se genera aquí, en memoria
        import io
        from PIL import Image, ImageDraw
        from models import productos, storage
        imagen = Image.new("RGB", (1200, 900), (196, 30, 40))
        ImageDraw.Draw(imagen).ellipse((350, 200, 850, 700), fill=(250, 250, 250))
        datos = io.BytesIO()
        imagen.save(datos, "JPEG")
        self.root.ir_a("productos")
        prod = self._pantalla("productos")
        prod._filas[0][1].dispatch("on_release")
        verificar("la ficha muestra «Elegir foto» si no hay foto", prod.campo_foto.imagen is None
                  and prod.campo_foto.btn_quitar.parent is None)
        prod.campo_foto.guardar_foto("coca.jpg", datos.getvalue())
        verificar("la foto elegida se muestra con «Quitar foto»", prod.campo_foto.imagen == "coca.jpg"
                  and prod.campo_foto.btn_quitar.parent is not None)
        prod._guardar()
        guardado = productos.listar()[0]
        verificar("el producto guarda solo el nombre de la foto", guardado["imagen"] == "coca.jpg"
                  and storage.ruta_imagen("coca.jpg") is not None, str(guardado.get("imagen")))

    def paso_10v_productos_con_foto(self):
        # la miniatura se crea en segundo plano: se revisa en el paso siguiente
        self._foto("17_productos_con_foto")

    def paso_10va_miniatura_e_ir_a_vitrina(self):
        from kivymd.uix.fitimage import FitImage
        prod = self._pantalla("productos")
        verificar("miniatura de la foto en la fila del producto",
                  any(isinstance(w, FitImage) for w in prod._filas[0][1].walk()))
        self.root.ir_a("menu_visual")
        menu = self._pantalla("menu_visual")
        menu.seg_filtro.elegir("producto")

    def paso_10w_foto_en_vitrina_foto(self):
        from kivymd.uix.fitimage import FitImage
        menu = self._pantalla("menu_visual")
        tarjeta = menu.grid.children[0]
        verificar("la Vitrina muestra la foto del producto",
                  any(isinstance(w, FitImage) and w.source for w in tarjeta.foto.children))
        self._foto("16_vitrina_foto_producto")

    def paso_10x_quitar_foto(self):
        from models import productos, storage
        menu = self._pantalla("menu_visual")
        menu.seg_filtro.elegir("todo")
        self.root.ir_a("productos")
        prod = self._pantalla("productos")
        prod._filas[0][1].dispatch("on_release")
        verificar("al reabrir la ficha se ve la foto guardada", prod.campo_foto.imagen == "coca.jpg")
        prod.campo_foto.quitar()
        prod._guardar()
        verificar("quitar la foto la desvincula sin borrar el archivo",
                  productos.listar()[0]["imagen"] is None and storage.ruta_imagen("coca.jpg") is not None)

    def paso_10y_inventario(self):
        # sigue la sesión del editor «cocinero»; el producto quedó en 0 por la pérdida corregida
        from models import productos
        self.root.barra.items["inventario"].dispatch("on_release")
        inv = self._pantalla("inventario")
        verificar("Inventario se abre desde la barra", self.root.current == "inventario"
                  and self.root.sm.current_screen.name == "inventario", self.root.current)
        verificar("Inventario lista el producto agotado", len(inv.filas) == 1 and inv.kpi["revisar"].text == "1"
                  and inv.kpi["valor"].text == "$0", f'{inv.kpi["revisar"].text} / {inv.kpi["valor"].text}')
        self._stock_inicial = productos.listar()[0]["stock"]
        self._foto("18_inventario")

    def paso_10z_compra_desde_inventario(self):
        from kivymd.uix.button import MDButtonText
        from models import productos
        inv = self._pantalla("inventario")
        inv.filas[0][1].dispatch("on_release")
        verificar("los movimientos muestran la pérdida", len(inv.filas_movimiento) == 1)
        boton = next(w for w in inv.dialog.walk() if isinstance(w, MDButtonText) and w.text == "REGISTRAR COMPRA")
        boton.parent.dispatch("on_release")
        com = self._pantalla("compras")
        verificar("«Registrar compra» lleva a Compras con el producto elegido", self.root.current == "compras"
                  and com._elegido is not None and com._elegido["nombre"] == "Coca-Cola 350 ml")
        com.campos["cantidad"].text, com.campos["total"].text = "24", "$16.800"
        com.campos["proveedor"].text = "Distribuidora Sur"
        verificar("vista previa: costo por lata y margen nuevo", "$700" in com.lbl_previa.text
                  and "30,6 %" in com.lbl_previa.text, com.lbl_previa.text)
        com._guardar()
        p = productos.listar()[0]
        verificar("la compra suma al stock y actualiza el costo", p["stock"] == self._stock_inicial + 24
                  and p["costo"] == 700, f'{p["stock"]} / {p["costo"]}')

    def paso_10za_compras_tabla(self):
        from kivymd.uix.button import MDButtonText
        com = self._pantalla("compras")
        verificar("Compras muestra la compra y el total", len(com.filas) == 1 and com.kpi["gastado"].text == "$16.800"
                  and com.kpi["proveedor"].text == "Distribuidora Sur", com.kpi["gastado"].text)
        com.filas[0].dispatch("on_release")
        textos = [w.text for w in com.dialog.walk() if isinstance(w, MDButtonText)]
        verificar("editor: ve la compra pero no puede anularla", "ANULAR" not in textos, str(textos))
        com.dialog.dismiss()

    def paso_10zb_compras_foto(self):
        self._foto("19_compras")

    def paso_10zc_propietario_anula(self):
        from kivymd.uix.button import MDButtonText
        from models import compras, productos
        self._entrar("chef_prueba", CLAVE)
        self.root.ir_a("compras")
        com = self._pantalla("compras")
        com.filas[0].dispatch("on_release")
        textos = [w.text for w in com.dialog.walk() if isinstance(w, MDButtonText)]
        verificar("propietario: puede anular la compra", "ANULAR" in textos, str(textos))
        com._anular(com._detalle)
        p = productos.listar()[0]
        verificar("anular devuelve el stock y el costo anterior", p["stock"] == self._stock_inicial
                  and p["costo"] == 650 and compras.listar()[0]["anulada"], f'{p["stock"]} / {p["costo"]}')
        verificar("una compra anulada no suma al total", com.kpi["gastado"].text == "$0"
                  and com.kpi["compras"].text == "0", com.kpi["gastado"].text)

    def paso_10zd_nueva_venta(self):
        # sesión del propietario (10zc); la Coca-Cola quedó con stock 0
        from models import productos, ventas
        self.root.barra.items["ventas"].dispatch("on_release")
        ven = self._pantalla("ventas")
        verificar("Ventas se abre desde la barra", self.root.current == "ventas"
                  and not ven.btn_vender.disabled, self.root.current)
        ven.abrir_caja()
        opciones = {o.nombre: fila for o, fila in ven.filas_opcion}
        verificar("la caja lista productos y preparados", "Coca-Cola 350 ml" in opciones
                  and any(n.lower().startswith("hamburguesa") for n in opciones), str(list(opciones)))
        opciones["Coca-Cola 350 ml"].dispatch("on_release")
        opciones["Coca-Cola 350 ml"].dispatch("on_release")
        next(f for n, f in opciones.items() if n.lower().startswith("hamburguesa")).dispatch("on_release")
        verificar("el carrito suma cantidades y el total con IVA", len(ven.filas_carrito) == 2
                  and ven.lbl_total.text == "Total $6.900", ven.lbl_total.text)
        verificar("avisa que el stock quedará negativo", "quedará con stock −2" in ven.lbl_desglose.text
                  or "quedará con stock -2" in ven.lbl_desglose.text, ven.lbl_desglose.text)
        ven.filas_carrito[0].menos.dispatch("on_release")
        ven.filas_carrito[0].mas.dispatch("on_release")
        ven._guardar()
        venta = ventas.listar()[0]
        verificar("la venta guarda total, IVA y utilidad", len(ventas.listar()) == 1 and venta["total"] == "6900.00"
                  and venta["iva"] == "1101.68", f'{venta["total"]} / {venta["iva"]}')
        verificar("la venta descuenta el stock del producto", productos.listar()[0]["stock"] == -2,
                  str(productos.listar()[0]["stock"]))

    def paso_10ze_ventas_foto(self):
        ven = self._pantalla("ventas")
        verificar("indicadores de Ventas", ven.kpi["total"].text == "$6.900" and ven.kpi["ventas"].text == "1",
                  ven.kpi["total"].text)
        self._foto("20_ventas")

    def paso_10zf_inicio_ventas_del_mes(self):
        self.root.ir_a("inicio")
        ini = self._pantalla("inicio")
        _t, valor, detalle = ini.kpi["ventas"]
        verificar("Inicio muestra «Ventas del mes»", valor.text == "$6.900" and "1 venta" in detalle.text,
                  f"{valor.text} / {detalle.text}")
        verificar("propietario: acceso rápido «Nueva venta»", ini.btn_vender.parent is ini.acciones)

    def paso_10zg_inicio_foto(self):
        self._foto("21_inicio_ventas")

    def paso_10zh_anular_venta(self):
        from kivymd.uix.button import MDButtonText
        from models import productos
        self.root.ir_a("ventas")
        ven = self._pantalla("ventas")
        ven.filas[0].dispatch("on_release")
        textos = [w.text for w in ven.dialog.walk() if isinstance(w, MDButtonText)]
        verificar("propietario: puede anular la venta", "ANULAR" in textos, str(textos))
        ven._anular(ven._detalle_venta)
        verificar("anular la venta devuelve el stock y no suma", productos.listar()[0]["stock"] == 0
                  and ven.kpi["total"].text == "$0", f'{productos.listar()[0]["stock"]} / {ven.kpi["total"].text}')

    # ---------- integración del Punto de Venta de Ignacio (2026-12-12) ----------

    def paso_10zha_ajustes_del_local(self):
        barra = self.root.barra
        visibles = {i.pantalla for i in barra.lista.children if hasattr(i, "pantalla")}
        verificar("propietario: la barra muestra «Ajustes del local»", "ajustes" in visibles, str(visibles))
        self.root.ir_a("ajustes")
        aju = self._pantalla("ajustes")
        for clave, texto in (("nombre_tienda", "Local de prueba"), ("titular", "Titular de prueba"),
                             ("banco", "Banco de prueba"), ("tipo_cuenta", "Vista"), ("numero_cuenta", "123456")):
            aju.campos[clave].text = texto
        aju._guardar()
        verificar("Ajustes guarda los datos del local", "guardados" in aju.lbl_estado.text, aju.lbl_estado.text)

    def paso_10zhaa_ajustes_foto(self):
        self._foto("24_ajustes_local")

    def paso_10zhb_codigo_de_barras(self):
        from models import productos
        self.root.ir_a("productos")
        prod = self._pantalla("productos")
        prod._filas[0][1].dispatch("on_release")
        prod.campos["codigo_barra"].text = "7801234567890"
        prod._guardar()
        coca = productos.listar()[0]
        verificar("la ficha guarda el código de barras", coca["codigo_barra"] == "7801234567890",
                  str(coca.get("codigo_barra")))
        anterior, prod.busqueda = prod.busqueda, "7801234567890"
        verificar("Productos busca por código de barras", prod._visible(coca))
        prod.busqueda = anterior
        self.root.ir_a("ventas")  # la foto de la caja va en el paso siguiente: sin navegar en el mismo paso

    def paso_10zhc_caja_escanea_y_cobra(self):
        ven = self._pantalla("ventas")
        ven.abrir_caja()
        verificar("escanear el código agrega el producto", ven.escanear("7801234567890")
                  and len(ven.filas_carrito) == 1 and ven.campo_buscar.text == "", ven.lbl_error.text)
        ven.escanear("7801234567890")
        verificar("escanear de nuevo suma una unidad", ven.lbl_total.text == "Total $2.400", ven.lbl_total.text)
        verificar("un código desconocido avisa", not ven.escanear("000") and "000" in ven.lbl_error.text)
        ven.campo_descuento.text = "400"
        ven.campo_recibido.text = "5000"
        verificar("descuento y vuelto en efectivo", ven.lbl_total.text == "Total $2.000"
                  and ven.lbl_cobro.text == "Vuelto $3.000", f"{ven.lbl_total.text} / {ven.lbl_cobro.text}")
        ven.seg_medio.elegir("transferencia")
        verificar("transferencia muestra los datos del local", "Banco de prueba" in ven.lbl_cobro.text
                  and "Vista 123456" in ven.lbl_cobro.text and ven.campo_recibido.disabled, ven.lbl_cobro.text)
        self._foto("23_caja_cobro")

    def paso_10zhd_caja_guarda_cobro(self):
        from models import productos, ventas
        ven = self._pantalla("ventas")
        ven._guardar()
        r = ventas.listar()[0]
        verificar("la venta guarda medio de pago y descuento", r["medio_pago"] == "transferencia"
                  and r["descuento"] == "400.00" and r["total"] == "2000.00" and r["recibido"] is None,
                  f'{r["medio_pago"]} / {r["descuento"]} / {r["total"]}')
        verificar("la venta escaneada descuenta el stock", productos.listar()[0]["stock"] == -2,
                  str(productos.listar()[0]["stock"]))
        verificar("la tabla muestra el medio de pago", ven.kpi["total"].text == "$2.000")

    def paso_10zi_editor_no_vende(self):
        self._entrar("cocinero", "Cocina#2026x")
        ini = self._pantalla("inicio")
        verificar("editor: sin acceso rápido «Nueva venta»", ini.btn_vender.parent is None)
        self.root.ir_a("ventas")
        ven = self._pantalla("ventas")
        anterior = ven.dialog
        ven.abrir_caja()
        verificar("editor: ve Ventas pero no puede vender", self.root.current == "ventas" and ven.btn_vender.disabled
                  and ven.dialog is anterior)

    def paso_10zj_editor_vitrina_sin_eliminar(self):
        # sesión del editor (10zi)
        from kivymd.uix.boxlayout import MDBoxLayout
        self.root.ir_a("menu_visual")
        menu = self._pantalla("menu_visual")
        menu.seg_filtro.elegir("todo")
        tarjetas = [t for t in menu.grid.children if hasattr(t, "acciones")]
        verificar("editor: la vitrina no muestra «Eliminar»", tarjetas
                  and not any(isinstance(t.acciones, MDBoxLayout) for t in tarjetas), str(len(tarjetas)))
        visibles = {i.pantalla for i in self.root.barra.lista.children if hasattr(i, "pantalla")}
        self.root.ir_a("ajustes")
        verificar("editor: no ve ni abre «Ajustes del local»", "ajustes" not in visibles
                  and self.root.current != "ajustes", self.root.current)

    def paso_10zk_propietario_vitrina_eliminar(self):
        self._entrar("chef_prueba", CLAVE)
        self.root.ir_a("menu_visual")
        menu = self._pantalla("menu_visual")
        menu.refrescar()
        tarjetas = [t for t in menu.grid.children if hasattr(t, "acciones")]
        verificar("propietario: cada tarjeta de la vitrina tiene «Eliminar»", tarjetas
                  and all(hasattr(t.acciones, "borrar") for t in tarjetas), str(len(tarjetas)))

    def paso_10zl_vitrina_foto(self):
        self._foto("22_vitrina_eliminar")

    def paso_10zm_vitrina_elimina(self):
        from models import productos, storage
        from views.menu_visual_screen import DishCard, ProductCard
        menu = self._pantalla("menu_visual")
        antes = len(storage.get_platos())
        tarjeta = next(t for t in menu.grid.children if isinstance(t, ProductCard))
        tarjeta.acciones.borrar.dispatch("on_release")
        verificar("eliminar pide confirmación antes de borrar", productos.listar() != [] and menu.confirmacion is not None)
        menu.confirmacion.aceptar()
        verificar("la vitrina elimina el producto", productos.listar() == []
                  and not any(isinstance(t, ProductCard) for t in menu.grid.children))
        plato = next(t for t in menu.grid.children if isinstance(t, DishCard))
        plato.acciones.borrar.dispatch("on_release")
        menu.confirmacion.aceptar()
        verificar("la vitrina elimina el preparado", len(storage.get_platos()) == antes - 1
                  and menu.lbl_total.text == f"{antes - 1} en vitrina", menu.lbl_total.text)

    # ---------- modo claro y oscuro (2026-12-12) ----------

    def paso_10zn_elegir_modo_oscuro(self):
        # sesión del propietario (10zk), en la Vitrina
        from views import estilo
        self._modo_inicial = estilo.OSCURO
        self._raiz_antes = self.root
        # en el teléfono la barra va en un panel superpuesto: se cambia el modo con el panel abierto,
        # como lo hace una persona (antes, eso dejaba la app pegada en un ciclo infinito)
        self._con_panel = self.root.barra.parent is not self.root.fila
        if self._con_panel:
            self.root.abrir_panel()
        self.root.barra.seg_tema.elegir("oscuro")

    def paso_10zo_modo_oscuro_aplicado(self):
        import json
        from views import estilo, tema
        # si el sistema ya estaba oscuro no hay nada que redibujar
        verificar("«Oscuro» deja la app en modo oscuro", estilo.OSCURO and self.theme_cls.theme_style == "Dark"
                  and (self.root is not self._raiz_antes or self._modo_inicial), f"{estilo.OSCURO} / {self.theme_cls.theme_style}")
        redibujo = self.root is not self._raiz_antes
        # llegar aquí ya prueba que no quedó pegada; si redibujó, el panel de antes quedó cerrado
        verificar("cambiar de modo con el panel lateral abierto no deja la app pegada y cierra el panel",
                  not (self._con_panel and redibujo) or not self._raiz_antes.panel._is_open,
                  f"panel={self._con_panel} redibujo={redibujo}")
        if self._con_panel and not redibujo:
            self.root.panel.dismiss(animation=False)  # sin cambio de modo el panel sigue abierto: se cierra
        verificar("al cambiar de modo sigue en la misma pantalla y con la sesión", self.root.current == "menu_visual"
                  and self.root.barra.lbl_cuenta.text.startswith("chef_prueba"), self.root.current)
        with open(os.path.join(DATOS, "datos", tema.NOMBRE_ARCHIVO), encoding="utf-8") as f:
            verificar("la elección se guarda en este dispositivo", json.load(f) == {"tema": "oscuro"})
        self._foto("25_vitrina_oscura")

    def paso_10zp_elegir_claro(self):
        self._raiz_antes = self.root
        self.root.barra.seg_tema.elegir("claro")

    def paso_10zq_modo_claro_aplicado(self):
        from views import estilo
        verificar("«Claro» vuelve al modo claro", not estilo.OSCURO and self.root is not self._raiz_antes
                  and self.theme_cls.theme_style == "Light" and estilo.FONDO == estilo.get_color_from_hex("#FAFAFA"))
        self.root.barra.seg_tema.elegir("automatico")

    def paso_10zr_automatico_como_el_sistema(self):
        from views import estilo, tema
        verificar("«Automático» sigue el modo del sistema", estilo.OSCURO == tema.sistema_oscuro() == self._modo_inicial
                  and tema.preferencia() == tema.AUTOMATICO, f"{estilo.OSCURO} / {tema.sistema_oscuro()}")
        verificar("sin cambios en el sistema, no se redibuja", not self.revisar_tema())

    # ---------- Google e invitaciones por correo (2026-12-12) ----------

    def paso_10zs_usuarios_nube(self):
        self.root.ir_a("usuarios")

    def paso_10zt_conectar_con_google(self):
        usuarios = self._pantalla("usuarios")
        verificar("sin conectar, el propietario local ve «Conectar con Google»",
                  getattr(usuarios, "btn_conectar", None) is not None and usuarios.btn_conectar.parent is not None,
                  usuarios.lbl_nube.text)
        usuarios.btn_conectar.dispatch("on_release")

    def paso_10zt2_esperar_google(self):
        pass  # el navegador simulado y la consulta a la nube corren en otros hilos: se les da tiempo

    def paso_10zu_crear_negocio_nube(self):
        usuarios = self._pantalla("usuarios")
        verificar("tras Google se ofrece crear el negocio con el nombre del local",
                  usuarios.campo_negocio_nube.text != "", usuarios.campo_negocio_nube.text)
        usuarios.campo_negocio_nube.text = "Picada de prueba"
        self._foto("26_conectar_google")

    def paso_10zv1_crear_y_conectar(self):
        usuarios = self._pantalla("usuarios")
        usuarios._conectar(nombre=usuarios.campo_negocio_nube.text)

    def paso_10zv2_conectado(self):
        from services import auth, cuentas_google as G
        usuarios = self._pantalla("usuarios")
        verificar("el dispositivo queda conectado al negocio", G.vinculo() == {"negocio_id": NEGOCIO_NUBE,
                                                                              "nombre": "Picada de prueba"})
        verificar("sigue la sesión local del propietario", auth.usuario_actual == "chef_prueba"
                  and auth.metodo_actual == auth.LOCAL)
        verificar("el panel muestra el negocio y el botón de invitar", "Picada de prueba" in usuarios.lbl_nube.text
                  and usuarios.btn_invitar.parent is not None, usuarios.lbl_nube.text)
        usuarios.abrir_invitar()
        usuarios.campo_correo.text = "Nueva@Ejemplo.cl"
        usuarios.botones_rol["editor"].dispatch("on_release")
        usuarios._invitar()

    def paso_10zw_codigo_de_invitacion(self):
        usuarios = self._pantalla("usuarios")
        verificar("la invitación muestra el código", usuarios.lbl_codigo.text == "ABCD-1234-EF56")
        verificar("se pidió con el correo en minúsculas y el rol elegido",
                  [c for f, c in SERVIDOR_NUBE.estado["llamadas"] if f == "invitar"]
                  == [{"p_negocio": NEGOCIO_NUBE, "p_correo": "nueva@ejemplo.cl", "p_rol": "editor"}],
                  str(SERVIDOR_NUBE.estado["llamadas"]))
        usuarios._enviar_correo()
        verificar("«Enviar por correo» abre la app de correo con el código",
                  NUBE["correos"] and NUBE["correos"][-1].startswith("mailto:nueva@ejemplo.cl?")
                  and "ABCD-1234-EF56" in urllib.parse.unquote(NUBE["correos"][-1]))
        self._foto("27_invitacion_creada")

    def paso_10zx_pendientes(self):
        usuarios = self._pantalla("usuarios")
        usuarios.dialog.dismiss()
        verificar("la invitación aparece como pendiente", "nueva@ejemplo.cl" in usuarios.filas_pendientes)
        verificar("el propietario aparece como miembro", "duena@ejemplo.cl" in usuarios.filas_miembros)
        self._foto("28_usuarios_invitaciones")

    def paso_10zy_revocar(self):
        usuarios = self._pantalla("usuarios")
        usuarios.filas_pendientes["nueva@ejemplo.cl"].children[0].dispatch("on_release")
        Clock.schedule_once(lambda dt: usuarios.aceptar_nube(), 0.3)

    def paso_10zz1_revocada(self):
        usuarios = self._pantalla("usuarios")
        verificar("al revocar, la invitación deja de estar pendiente", not NUBE["pendientes"]
                  and not usuarios.filas_pendientes, str(NUBE["pendientes"]))
        # alguien invitado entra con Google en este mismo dispositivo (ya conectado)
        NUBE["roles"]["editor@ejemplo.cl"] = "editor"
        self.root.ir_a("inicio")
        self._pantalla("inicio")._cerrar_sesion()

    def paso_10zz2_entrar_con_google(self):
        NUBE["quien"] = "editor@ejemplo.cl"
        self._pantalla("login").continuar_con_google()

    def paso_10zz3_dentro_con_rol_de_la_nube(self):
        from services import auth, permisos
        verificar("un miembro entra con Google y el rol de la nube", self.root.current == "inicio"
                  and auth.usuario_actual == "editor@ejemplo.cl" and auth.rol_actual == permisos.EDITOR
                  and auth.metodo_actual == auth.GOOGLE, f"{self.root.current} {auth.usuario_actual} {auth.rol_actual}")
        verificar("con Google, el editor tampoco ve Usuarios", "usuarios" not in self._visibles(),
                  str(self._visibles()))
        self.root.ir_a("usuarios")
        verificar("ni puede abrir Usuarios", self.root.current != "usuarios", self.root.current)
        self._pantalla("inicio")._cerrar_sesion()

    def paso_10zz4_ajeno_no_entra(self):
        from services import cuentas_google as G
        verificar("al cerrar sesión se olvida la sesión de Google", G.sesion is None)
        NUBE["quien"] = "ajena@ejemplo.cl"
        self._pantalla("login").continuar_con_google()

    def paso_10zz5_pide_codigo(self):
        from services import auth
        login = self._pantalla("login")
        verificar("una cuenta que no es del negocio no entra y se le pide un código", auth.usuario_actual is None
                  and self.root.current == "login" and login.campo_codigo.parent is not None)
        self._foto("29_google_codigo")
        Clock.schedule_once(lambda dt: login.dialogo_google.dismiss(), 0.7)  # después de la foto

    def paso_10zz6_dispositivo_nuevo(self):
        from services import cuentas_google as G
        login = self._pantalla("login")
        G.sesion = G.nube._sesion(sesion_json("nueva@ejemplo.cl"))
        login._dialogo_nuevo([{"negocio_id": NEGOCIO_NUBE, "nombre": "Picada de prueba", "rol": "lector"}])
        verificar("en un dispositivo nuevo se ofrece entrar, crear el negocio o usar un código",
                  len(login.botones_negocio) == 1 and login.campo_negocio.parent is not None
                  and login.campo_codigo.parent is not None)

    def paso_10zz7_volver_a_entrar(self):
        login = self._pantalla("login")
        login._cancelar_google()
        login.usuario_field.text, login.password_field.text = "chef_prueba", CLAVE
        login._enviar()

    def _visibles(self):
        barra = self.root.barra
        return [k for k, i in barra.items.items() if i.parent is not None]

    def paso_11_cerrar_sesion(self):
        self.root.ir_a("inicio")
        self._pantalla("inicio")._cerrar_sesion()
        verificar("cerrar sesión vuelve al inicio de sesión", self.root.current == "login")
        verificar("sin barra lateral en el inicio de sesión", self.root.barra.parent is not self.root.fila)

    def _terminar(self):
        self.stop()


if __name__ == "__main__":
    try:
        PruebaApp().run()
    finally:
        shutil.rmtree(DATOS, ignore_errors=True)
    fallos = [r for r in resultados if not r[0]]
    for ok, descripcion, detalle in resultados:
        print(f"{'OK   ' if ok else 'FALLA'} {descripcion}" + (f"  [{detalle.strip()}]" if detalle and not ok else ""))
    print(f"\n{len(resultados) - len(fallos)} de {len(resultados)} verificaciones correctas ({ARGS.ancho}×{ARGS.alto}).")
    sys.exit(1 if fallos or not resultados else 0)
