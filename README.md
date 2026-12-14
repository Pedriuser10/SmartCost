# SmartCost

App para calcular el costo real de lo que se vende y controlar la rentabilidad, el stock y
las ventas de pequeños negocios: restaurantes, cafeterías, minimarkets y almacenes. Hecha en Python con Kivy/KivyMD; funciona en el PC
(Linux) y en Android.

Proyecto desarrollado para la asignatura **Desarrollo Móvil (TINF1119V)**,
Evaluación Integrada RA1. Desarrollado en Chile.

> **Estado: en desarrollo.** La app abre y se usa en Android, pero algunas
> funciones están incompletas o tienen limitaciones (ver
> [Limitaciones conocidas](#limitaciones-conocidas)).

## Funcionalidades

Para pequeños negocios: restaurantes, cafeterías, minimarkets y almacenes que venden
**productos de reventa** y **preparados**.

| Módulo | Qué hace |
|---|---|
| **Login y usuarios** | Cuentas locales con contraseña segura (PBKDF2-HMAC-SHA256, sal por usuario, bloqueo tras 5 intentos). Roles propietario, administrador, editor y lector, y panel de Usuarios |
| **Inicio** | Indicadores (margen, lo más rentable, stock, ingredientes, pérdidas del mes), alertas y accesos rápidos |
| **Productos** | Productos de reventa con costo, precio con IVA, stock, mínimo, foto y código de barras |
| **Inventario y compras** | Compras de productos: suman stock y actualizan el costo de reposición y el promedio. Se anulan, no se editan |
| **Ventas** | Boletas con productos y preparados: IVA 19 %, medio de pago, descuento y vuelto. Se anulan y devuelven el stock |
| **Recetas y preparados** | Ingredientes y preparados con su receta, foto y escandallo (costo con merma) |
| **Unidades** | Confirmación, caso por caso, de la unidad de cada ingrediente (D4/D6) |
| **Mermas y pérdidas** | Vencidos, rotos, devueltos, consumo interno y faltantes, con su costo del día |
| **Vitrina** | Carta visual con fotos de preparados y productos |
| **Rentabilidad** | Ranking por margen de productos y preparados, gráfico y sugerencias |
| **Plantillas** | Recetas típicas, generador de combinaciones e importación desde CSV |
| **Ajustes** | Datos bancarios para cobrar por transferencia |

Otros detalles:

- **Modo claro, oscuro o automático** (sigue al sistema), en la barra lateral → Apariencia.
- **Entrar con Google e invitaciones por correo:** construido, pero apagado hasta configurar
  Supabase (ver `supabase/README.md`, sección «Entrar con Google»).
- **Fotos:** en Android se eligen desde la galería del sistema (no requiere permisos), se
  enderezan según la cámara (EXIF) y se reducen a 1600 px.
- **Botón Atrás de Android:** cierra el diálogo abierto o vuelve al inicio.
- **Datos persistentes:** se guardan fuera de la carpeta de la app, así que se conservan al
  actualizarla (ver [Dónde se guardan los datos](#dónde-se-guardan-los-datos)).

## Tecnologías

- Python 3, [Kivy](https://kivy.org) 2.3.1 y [KivyMD](https://github.com/kivymd/KivyMD) 2.0.0
- `materialyoucolor` 3.0.4, `asynckivy` 0.6.4, `asyncgui` 0.6.3 (dependencias de KivyMD)
- Pillow (procesamiento de fotos)
- Datos en archivos JSON en el dispositivo. La base SQLite local (`models/db.py`) y la nube
  (Supabase/PostgreSQL, `supabase/`) están en construcción y la app aún no las usa (ver
  CONTEXTO_PROYECTO.md, sección 8.16)
- Android: [Buildozer](https://github.com/kivy/buildozer) 1.6.0 y python-for-android, API 33, arquitectura arm64-v8a

## Estructura del proyecto

```
SmartCost/
├── main.py                 # punto de entrada: tema, migración de datos, pantallas y botón Atrás
├── buildozer.spec          # configuración para compilar el APK
├── requirements.txt        # dependencias para ejecutar en el PC
├── models/                 # datos, sin interfaz: un archivo JSON por módulo (escritura atómica)
│   ├── rutas.py            # dónde viven los datos, migración inicial y guardado atómico
│   ├── storage.py          # ingredientes, preparados y recetas (app.json)
│   ├── productos.py, compras.py, ventas.py, mermas.py, confirmaciones.py, usuarios.py
│   ├── fotos.py, miniaturas.py
│   └── db.py               # base SQLite local (en construcción, sin conectar)
├── services/               # lógica de negocio pura, sin Kivy
│   ├── escandallo.py, calculo_costos.py, rentabilidad.py, impuestos.py, inicio.py
│   ├── inventario_productos.py, ventas.py, perdidas.py, permisos.py, auth.py
│   └── nube.py, cuentas_google.py, google_login.py   # Supabase (apagado sin configuración)
├── views/                  # una clase por pantalla (KivyMD 2.0); estilo.py y tema.py
├── data/                   # datos de ejemplo que se copian en el primer arranque
├── supabase/               # esquema PostgreSQL, reversas, pruebas pgTAP y scripts
├── tests/                  # pruebas unitarias (unittest)
├── herramientas/           # prueba_app.py (recorrido de la interfaz), informe_costos.py, generar_marca.py
└── recursos/               # marca y configuración de Android
```

## Ejecutar en el PC

```bash
pip install -r requirements.txt
python main.py
```

En Linux puede hacer falta `xsel` para el portapapeles (`sudo dnf install xsel` en Fedora).

> Nota: la app se ha usado en el PC con KivyMD instalado desde la rama `master` de
> GitHub (2.0.1.dev0) y Python 3.14. La instalación limpia con `pip install -r
> requirements.txt` (KivyMD 2.0.0 de PyPI) no se ha verificado; KivyMD 2.0.0 instala
> también `materialshapes`, que necesita `pycairo` (y las bibliotecas de desarrollo de
> cairo en Linux).

## Compilar el APK para Android

```bash
buildozer android debug
```

El APK queda en `bin/`. Para instalarlo como actualización sin perder los datos del
teléfono: `adb install -r bin/smartcost-1.0-arm64-v8a-debug.apk`.

Notas de la configuración actual (`buildozer.spec`):

- Las versiones de `kivymd`, `materialyoucolor`, `asynckivy` y `asyncgui` están fijadas a
  propósito: con otras combinaciones la app se cerraba al abrir
  (`No module named 'materialyoucolor.dynamiccolor.color_spec'`).
- `data/usuarios.json` se excluye del APK para no empaquetar las cuentas del PC.
- El APK de depuración se firma con la clave debug local; para instalarlo como
  actualización tiene que firmarse con la misma clave que la versión instalada.

## Dónde se guardan los datos

Los datos del usuario se guardan en `<user_data_dir>/datos/`:

- **Android:** `/data/data/cl.uct.smartcost/files/datos/` (privado de la app)
- **Linux:** `~/.config/smartcost/datos/`

En el primer arranque se copian ahí los datos de ejemplo de `data/` (nunca se sobrescribe
un archivo que ya exista). La carpeta de la app no sirve para guardar datos: en Android se
borra y se vuelve a extraer en cada actualización. Si la carpeta de datos no se puede
preparar, la app muestra un error y no lee ni escribe nada, para no crear una base de
cuentas vacía.

`data/usuarios.json` no se versiona (está en `.gitignore`): contiene los hashes de las
contraseñas de las cuentas locales.

## Fórmulas

```
costo_real = Σ(cantidad_insumo × precio_unitario × (1 + merma)) + mano_de_obra
neto       = precio_venta / 1,19          (los precios de venta incluyen IVA)
margen %   = ((neto - costo_real) / neto) × 100
```

La cantidad de cada insumo va en la misma unidad en que está su precio.
Clasificación: **> 30 % bueno (verde)**, **10–30 % regular (amarillo)**, **< 10 % malo (rojo)**.

## Importar recetas desde CSV

Una fila por cada insumo de cada plato:

```csv
plato,precio_venta,mano_obra,insumo,unidad,precio,merma_pct,cantidad
Cazuela,6000,500,Carne de vacuno,kg,7500,8,0.18
Cazuela,6000,500,Papa,kg,700,10,0.15
```

También acepta el formato de Excel en español (separador `;` y coma decimal) y archivos
en Latin-1. Si una fila es inválida, indica el número de fila y no importa nada.

## Decisiones de diseño (POO)

- **Separación lógica/interfaz:** `models/` y `services/` no dependen de Kivy y se pueden
  probar con datos puros. Las pantallas de `views/` solo llaman a esas funciones; nunca
  leen ni escriben los JSON directamente.
- **Una clase por pantalla**, heredando de `MDScreen`, cada una dueña de su propio estado
  (por ejemplo, `RecetasScreen` mantiene `self.modo` para alternar entre insumos y platos).
- **`DishCard` y `ModuleCard`** como widgets reutilizables (heredan de `MDCard`), en vez de
  repetir el mismo layout en cada pantalla.
- **Rutas de datos centralizadas** en `models/rutas.py`, con guardado atómico (archivo
  temporal + `os.replace`) para que un cierre inesperado no deje un JSON a medias.

## Pruebas

```bash
# Pruebas unitarias (no abren la interfaz)
python3 -m unittest discover -s tests

# Recorrido automático de la interfaz con datos aislados (abre una ventana).
# Con LIBGL_ALWAYS_SOFTWARE=1 dibuja por software: con algunas GPU Intel evita cuelgues.
LIBGL_ALWAYS_SOFTWARE=1 python3 herramientas/prueba_app.py --ancho 432 --alto 900

# Base de datos: aplica las migraciones en un Postgres desechable (Docker), corre las
# pruebas pgTAP, aplica las reversas y vuelve a aplicar. No toca ningún proyecto real.
bash supabase/probar_en_contenedor.sh
```

Además se prueba a mano en un teléfono Android 16 (arm64).

## Limitaciones conocidas

- **Importar CSV en Android:** desde Android 13 no se puede leer un CSV de Descargas sin el
  selector de documentos del sistema; por ahora la importación funciona en el PC.
- **Sin sincronización todavía:** cada teléfono tiene sus propios datos. La sincronización
  con Supabase está en construcción (CONTEXTO_PROYECTO.md, 8.16).
- La tasa de IVA es fija (19 %).
- Usar una plantilla o importar el mismo CSV dos veces crea platos duplicados.
- Al iniciar sesión la pantalla se detiene uno o dos segundos (cálculo del hash de la
  contraseña en el hilo de la interfaz).
- No hay inicio de sesión con huella digital.
- Los ingredientes con la unidad sin confirmar (p. ej. precio por «8kg» y cantidad 1) dan un
  costo «aproximado»: hay que confirmarla en Unidades.

## Mejoras futuras

- Editar la cantidad de un insumo ya asociado a un plato (hoy solo se puede quitar y volver a agregar)
- Reportes por período y costos fijos prorrateados
- Exportar el dashboard a PDF o Excel
- Sincronizar entre dispositivos con Supabase (en construcción)
