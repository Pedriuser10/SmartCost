"""Sistema visual del rediseño (prototipo aprobado el 2026-11-27): colores y piezas comunes."""
from decimal import Decimal

from kivy.graphics import Color, Rectangle, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import ColorProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.utils import get_color_from_hex
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonText
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel

from views.utils import alto_segun_texto, set_texto_boton

# Dos paletas (modo claro y modo oscuro, 2026-12-12). La clara es la del prototipo aprobado; la
# oscura usa los mismos tonos de zinc y acentos más luminosos para leerse sobre fondo oscuro.
# views/tema.py elige una al abrir la app (como el teléfono, o la que elija el usuario) y llama
# a aplicar_paleta(); las pantallas leen e.FONDO, e.TEXTO, etc. al dibujarse.
# BLANCO es la superficie de tarjetas, filas y campos (blanca en claro, gris muy oscuro en oscuro);
# para texto o íconos encima de un botón de acento se usa SOBRE_ACENTO.
PALETAS = {
    "claro": {
        "FONDO": "#FAFAFA", "BLANCO": "#FFFFFF", "BORDE": "#E4E4E7", "BORDE_SUAVE": "#F4F4F5",
        "TITULO": "#18181B", "TEXTO": "#52525B", "TEXTO_TENUE": "#71717A", "GRIS": "#A1A1AA",
        "GRIS_CLARO": "#D4D4D8", "ACENTO": "#0F766E", "ACENTO_FONDO": "#F0FDFA", "VERDE": "#15803D",
        "VERDE_FONDO": "#F0FDF4", "AMBAR": "#B45309", "AMBAR_FONDO": "#FFFBEB", "AMBAR_TEXTO": "#92400E",
        "AMBAR_BORDE": "#FDE68A", "ROJO": "#B91C1C", "ROJO_FONDO": "#FEF2F2", "ROJO_BARRA": "#FCA5A5",
        "NEGRO": "#18181B", "SOBRE_NEGRO": "#FFFFFF", "SOBRE_ACENTO": "#FFFFFF", "TEXTO_BOTON": "#3F3F46",
    },
    "oscuro": {
        "FONDO": "#0F0F12", "BLANCO": "#1C1C21", "BORDE": "#34343B", "BORDE_SUAVE": "#26262C",
        "TITULO": "#F4F4F5", "TEXTO": "#C9C9D1", "TEXTO_TENUE": "#A1A1AA", "GRIS": "#71717A",
        "GRIS_CLARO": "#52525B", "ACENTO": "#2DD4BF", "ACENTO_FONDO": "#0D2E2B", "VERDE": "#4ADE80",
        "VERDE_FONDO": "#0F2A1A", "AMBAR": "#FBBF24", "AMBAR_FONDO": "#2E2410", "AMBAR_TEXTO": "#FCD34D",
        "AMBAR_BORDE": "#6B5212", "ROJO": "#F87171", "ROJO_FONDO": "#3A1517", "ROJO_BARRA": "#7F1D1D",
        "NEGRO": "#E4E4E7", "SOBRE_NEGRO": "#18181B", "SOBRE_ACENTO": "#042F2E", "TEXTO_BOTON": "#E4E4E7",
    },
}
OSCURO = False


def aplicar_paleta(oscuro):
    """Cambia los colores del módulo. Lo que ya está dibujado no cambia: views/tema.py redibuja la app."""
    global OSCURO, TONO
    OSCURO = bool(oscuro)
    for nombre, codigo in PALETAS["oscuro" if oscuro else "claro"].items():
        globals()[nombre] = get_color_from_hex(codigo)
    TONO = {
        "verde": (VERDE_FONDO, VERDE),
        "ambar": (AMBAR_FONDO, AMBAR_TEXTO),
        "rojo": (ROJO_FONDO, ROJO),
        "acento": (ACENTO_FONDO, ACENTO),
        "gris": (BORDE_SUAVE, TEXTO),
    }


def aclarar(color, cuanto):
    """Mezcla el color con blanco (0 = igual, 1 = blanco). Para íconos de color sobre fondo oscuro."""
    return tuple(c + (1 - c) * cuanto for c in color[:3]) + (1,)


def hexa(color):
    """Color → «#RRGGBB» para el markup [color=…] de Kivy."""
    return "#" + "".join(f"{round(c * 255):02X}" for c in color[:3])


aplicar_paleta(False)

ESTILOS = {
    "titulo": ("Headline", "small"), "subtitulo": ("Title", "medium"), "cuerpo": ("Body", "medium"),
    "grande": ("Title", "large"), "pequeno": ("Body", "small"), "etiqueta": ("Label", "large"),
}


def pesos(valor):
    """$1.234 (CLP sin decimales, punto de miles); −$1.234 si es negativo."""
    v = int(Decimal(str(valor)).quantize(Decimal("1")))
    return ("−$" if v < 0 else "$") + f"{abs(v):,}".replace(",", ".")


def porcentaje(valor, decimales=1):
    v = Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales))
    texto = f"{abs(v):,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if v < 0 else "") + texto + " %"


def capitalizar(texto):
    texto = (texto or "").strip()
    return texto[:1].upper() + texto[1:]


def tono_margen(margen):
    return "verde" if margen >= 30 else "ambar" if margen >= 0 else "rojo"


def etiqueta(texto, estilo="cuerpo", color=None, negrita=False, **kw):
    fuente, rol = ESTILOS[estilo]
    color = TITULO if color is None else color
    return alto_segun_texto(MDLabel(text=texto, font_style=fuente, role=rol, bold=negrita,
                                    theme_text_color="Custom", text_color=color, **kw))


def tarjeta(**kw):
    kw.setdefault("orientation", "vertical")
    t = MDCard(style="outlined", theme_bg_color="Custom", md_bg_color=BLANCO, theme_line_color="Custom",
               line_color=BORDE, radius=[dp(12)], size_hint_y=None, height=dp(60), **kw)
    t.bind(minimum_height=t.setter("height"))
    return t


# ---------- piezas livianas para tablas y listas ----------
# Las filas de una tabla se crean por decenas cada vez que cambian los datos. Los widgets de
# KivyMD (tarjeta con onda, etiqueta temática) cuestan varias veces más que los de Kivy, y
# en el teléfono eso se nota. Estas versiones se ven igual y usan las mismas fuentes.

class TextoLigero(Label):
    """Como MDLabel con font_style/role fijos, pero sin el sistema de temas."""
    text_color = ColorProperty((0, 0, 0, 1))

    def __init__(self, fuente="Body", rol="medium", ajustar=True, **kw):
        kw.setdefault("text_color", TITULO)  # de la paleta vigente, no la de cuando se cargó el módulo
        from kivymd.app import MDApp
        estilo = MDApp.get_running_app().theme_cls.font_styles[fuente][rol]
        kw.setdefault("font_name", estilo["font-name"])
        kw.setdefault("font_size", estilo["font-size"])  # KivyMD ya lo entrega en px (con sp aplicado)
        kw.setdefault("valign", "middle")
        super().__init__(**kw)
        self.color = self.disabled_color = self.text_color  # igual aunque la fila esté deshabilitada
        self.bind(text_color=self.setter("color"), color=self.setter("disabled_color"))
        if ajustar:  # texto que se parte en líneas según el ancho, alto según el texto
            self.bind(width=lambda w, a: setattr(w, "text_size", (a, None)),
                      texture_size=lambda w, t: setattr(w, "height", t[1]))
        else:  # del tamaño justo de su texto
            self.size_hint = (None, None)
            self.bind(texture_size=self.setter("size"))


class _ConFondo:
    md_bg_color = ColorProperty((0, 0, 0, 0))

    def _pintar_fondo(self, radio=0):
        with self.canvas.before:
            self._color_fondo = Color(rgba=self.md_bg_color)
            self._fondo = RoundedRectangle(radius=[radio]) if radio else Rectangle()
        self.bind(pos=self._mover_fondo, size=self._mover_fondo,
                  md_bg_color=lambda w, c: setattr(self._color_fondo, "rgba", c))

    def _mover_fondo(self, *args):
        self._fondo.pos, self._fondo.size = self.pos, self.size


class CajaPildora(_ConFondo, BoxLayout):
    def __init__(self, fondo, **kw):
        super().__init__(size_hint=(None, None), padding=(dp(8), dp(3)), md_bg_color=fondo, **kw)
        self._pintar_fondo(dp(10))
        self.bind(minimum_size=self.setter("size"))


class FilaLigera(_ConFondo, ButtonBehavior, BoxLayout):
    """Fila de tabla tocable; al presionarla se oscurece un poco en vez de la onda de MDCard."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self._base = self.md_bg_color
        self._pintar_fondo()

    def on_state(self, w, estado):
        if self._tocable:
            self.md_bg_color = BORDE_SUAVE if estado == "down" else self._base


def pildora(texto, tono):
    fondo, color = TONO[tono]
    caja = CajaPildora(fondo)
    caja._texto = TextoLigero("Label", "large", ajustar=False, text=texto, bold=True, text_color=color)
    caja.add_widget(caja._texto)
    return caja


def cambiar_pildora(caja, texto, tono):
    fondo, color = TONO[tono]
    caja.md_bg_color = fondo
    caja._texto.text = texto
    caja._texto.text_color = color


def boton(texto, al_tocar, tipo="borde", alto=dp(38), ancho=None):
    """tipo: 'primario' (relleno verde), 'borde' (blanco con borde) u 'oscuro' (segmento activo)."""
    txt = MDButtonText(text=texto, theme_text_color="Custom", bold=True,
                       pos_hint={"center_x": 0.5, "center_y": 0.5})
    b = MDButton(txt, style="filled", theme_bg_color="Custom", theme_width="Custom", theme_height="Custom",
                 theme_line_color="Custom", size_hint=(None if ancho else 1, None), height=alto, radius=[dp(8)])
    if ancho:
        b.width = ancho
    b._txt = txt
    b.bind(on_release=lambda *_: al_tocar())
    estilo_boton(b, tipo)
    return b


def estilo_boton(b, tipo):
    fondo, texto, borde = {
        "primario": (ACENTO, SOBRE_ACENTO, ACENTO),
        "borde": (BLANCO, TEXTO_BOTON, BORDE),
        "oscuro": (NEGRO, SOBRE_NEGRO, NEGRO),
        "plano": (BLANCO, TEXTO, BLANCO),
    }[tipo]
    b.md_bg_color, b._txt.text_color, b.line_color = fondo, texto, borde


class Segmentado(MDBoxLayout):
    """Grupo de opciones excluyentes (como 1x · 5x · 10x)."""

    def __init__(self, titulo, opciones, al_elegir, activo=None, **kw):
        super().__init__(adaptive_width=True, size_hint_y=None, height=dp(38), padding=dp(3), spacing=dp(2),
                         md_bg_color=BLANCO, radius=[dp(9)], **kw)
        self._al_elegir = al_elegir
        self.botones = {}
        if titulo:
            self.add_widget(MDLabel(text=titulo, adaptive_width=True, font_style="Body", role="small",
                                    theme_text_color="Custom", text_color=TEXTO_TENUE, padding=(dp(8), 0),
                                    pos_hint={"center_y": 0.5}))
        for clave, texto in opciones:
            b = boton(texto, lambda c=clave: self.elegir(c), tipo="plano", alto=dp(32), ancho=dp(12) + dp(8) * len(texto))
            b._txt.font_style, b._txt.role = "Label", "large"
            self.botones[clave] = b
            self.add_widget(b)
        self.marcar(activo)

    def marcar(self, activo):
        self.activo = activo
        for clave, b in self.botones.items():
            estilo_boton(b, "oscuro" if clave == activo else "plano")

    def elegir(self, clave):
        self.marcar(clave)
        self._al_elegir(clave)


def celda(contenido, ancho=None, alin="left", estilo="cuerpo", color=None, negrita=False, markup=False):
    """Celda de tabla: texto o widget, con ancho fijo opcional."""
    if isinstance(contenido, str):
        fuente, rol = ESTILOS[estilo]
        w = TextoLigero(fuente, rol, text=contenido, bold=negrita, halign=alin, markup=markup,
                        text_color=TITULO if color is None else color, size_hint_y=None)
    else:
        w = contenido
    w.pos_hint = {"center_y": 0.5}
    if ancho:
        w.size_hint_x, w.width = None, ancho
    return w


def fila_tabla(celdas, al_tocar=None, alto_min=dp(44), relleno=dp(18)):
    f = FilaLigera(md_bg_color=BLANCO, orientation="horizontal", padding=(relleno, dp(8)), spacing=dp(10),
                   size_hint_y=None, height=alto_min)
    f._tocable = al_tocar is not None
    for c in celdas:
        f.add_widget(c)
    f.bind(minimum_height=lambda w, h: setattr(w, "height", max(alto_min, h)))
    if al_tocar:
        f.bind(on_release=lambda *_: al_tocar())
    return f


def encabezado_tabla(columnas, relleno=dp(18)):
    """columnas: [(TEXTO, ancho o None, alineación)]."""
    caja = MDBoxLayout(size_hint_y=None, height=dp(34), padding=(relleno, 0), spacing=dp(10), md_bg_color=FONDO)
    for texto, ancho, alin in columnas:
        caja.add_widget(celda(texto, ancho, alin, "etiqueta", TEXTO_TENUE, negrita=True))
    return caja


def separador():
    return MDBoxLayout(size_hint_y=None, height=dp(1), md_bg_color=BORDE_SUAVE)


__all__ = ["pesos", "porcentaje", "capitalizar", "tono_margen", "etiqueta", "tarjeta", "pildora",
           "cambiar_pildora", "boton", "estilo_boton", "Segmentado", "set_texto_boton", "celda", "fila_tabla",
           "encabezado_tabla", "separador"]
