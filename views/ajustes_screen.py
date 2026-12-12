"""Pantalla de Ajustes del Local y Datos de Transferencia."""
from kivy.metrics import dp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.screen import MDScreen
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from services import tienda_service
from views import estilo as e


class AjustesScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(name="Ajustes", md_bg_color=e.FONDO, **kwargs)
        scroll = MDScrollView(do_scroll_x=False)
        self.contenido = MDBoxLayout(
            orientation="vertical", adaptive_height=True, spacing=dp(16), padding=(dp(36), dp(28))
        )
        scroll.add_widget(self.contenido)
        self.add_widget(scroll)

        self.contenido.add_widget(e.etiqueta("Inicio / Ajustes del Local", "pequeno", e.TEXTO_TENUE))
        self.contenido.add_widget(e.etiqueta("Ajustes del Local", "titulo", negrita=True))
        self.contenido.add_widget(
            e.etiqueta("Configura el nombre de tu tienda y los datos bancarios para cobrar por transferencia.", "cuerpo", e.TEXTO)
        )

        tarjeta = e.tarjeta(padding=dp(24), spacing=dp(14))

        self.campos = {
            "nombre_tienda": MDTextField(MDTextFieldHintText(text="Nombre de la tienda o local")),
            "titular": MDTextField(MDTextFieldHintText(text="Nombre del titular de la cuenta")),
            "rut": MDTextField(MDTextFieldHintText(text="RUT del titular (ej. 12.345.678-9)")),
            "banco": MDTextField(MDTextFieldHintText(text="Banco (ej. BancoEstado, Banco de Chile, Santander)")),
            "tipo_cuenta": MDTextField(MDTextFieldHintText(text="Tipo de cuenta (ej. CuentaRUT, Vista, Corriente)")),
            "numero_cuenta": MDTextField(MDTextFieldHintText(text="Número de cuenta")),
            "correo": MDTextField(MDTextFieldHintText(text="Correo para comprobantes (opcional)")),
        }

        for campo in self.campos.values():
            tarjeta.add_widget(campo)

        self.lbl_estado = e.etiqueta("", "pequeno", e.VERDE, negrita=True)
        tarjeta.add_widget(self.lbl_estado)

        btn_guardar = e.boton("Guardar datos del local", self._guardar, tipo="primario", alto=dp(46))
        tarjeta.add_widget(btn_guardar)

        self.contenido.add_widget(tarjeta)

    def on_pre_enter(self, *args):
        datos = tienda_service.obtener_datos_tienda()
        for clave, campo in self.campos.items():
            campo.text = datos.get(clave, "")
        self.lbl_estado.text = ""

    def _guardar(self):
        datos = {clave: (campo.text or "").strip() for clave, campo in self.campos.items()}
        tienda_service.guardar_datos_tienda(datos)
        self.lbl_estado.text = "✓ Datos guardados. Ya aparecen al cobrar por transferencia en el POS."