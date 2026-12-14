# Supabase / PostgreSQL de SmartCost

Esquema del servidor central de la arquitectura offline-first (CONTEXTO_PROYECTO.md,
sección 8). **Todavía no está aplicado en ningún proyecto Supabase.** Desde la etapa 1 de
la nube (2026-12-12) la app puede conectarse para las cuentas de Google y las invitaciones, si
la instalación tiene `data/nube.json`; los datos del negocio aún no se sincronizan.

| Archivo | Qué es |
|---|---|
| `migrations/20261126000000_esquema_inicial.sql` | Migración (UP): tablas, restricciones, funciones, triggers, RLS |
| `rollback/20261126000000_esquema_inicial.down.sql` | Reversión (DOWN). **Borra todo**: solo en desarrollo |
| `migrations/20261127000000_ventas_precios.sql` | Venta directa, precio de venta y protección del margen |
| `rollback/20261127000000_ventas_precios.down.sql` | Reversión: deja el esquema exactamente como tras la migración inicial |
| `migrations/20261127000001_ventas_solo_admin.sql` | Solo el propietario y el administrador registran ventas |
| `rollback/20261127000001_ventas_solo_admin.down.sql` | Reversión de la anterior |
| `migrations/20261212000000_invitaciones.sql` | Invitaciones por correo para cuentas de Google |
| `rollback/20261212000000_invitaciones.down.sql` | Reversión de la anterior (los miembros ya aceptados se quedan) |
| `tests/database/*.test.sql` | Pruebas pgTAP (247) |
| `probar_en_contenedor.sh` | Aplica las migraciones, las pruebas, los DOWN y las migraciones otra vez en un Postgres desechable |

## Probar

```bash
bash supabase/probar_en_contenedor.sh
```

Usa Docker con la imagen `public.ecr.aws/supabase/postgres` y un contenedor temporal, sin
puertos ni volúmenes con nombre. No toca ningún proyecto Supabase, ni local ni remoto. Con
un proyecto local de la CLI (`supabase start`) también sirve `supabase test db`.

## Aplicar en un proyecto Supabase

Solo con autorización explícita del propietario del proyecto:
`supabase link --project-ref <ref>` y luego `supabase/migrar_nube.sh` (muestra qué se
aplicaría) y `supabase/migrar_nube.sh --aplicar`. La clave `service_role` nunca va en la app ni
en este repositorio.

**Siempre con `--remote`.** El CLI v3 apunta por defecto a la pila *local*; en este equipo puede
estar corriendo la de otro proyecto. Por eso `config.toml` usa puertos propios (54420–54424):
un comando sin `--remote` no encuentra base y falla sin tocar nada. No correr
`supabase migration repair` ni `db pull` sin revisar a qué base apuntan.

Estado (2026-12-13): las 5 migraciones están aplicadas en el proyecto de la nube; 18 tablas con
RLS, `anon` sin permisos sobre las tablas y `supabase db lint` sin errores. Aún no hay datos
ni la app está conectada (etapas 2 y 3).

## Entrar con Google (etapa 1 de la nube)

Lo configura el dueño del proyecto, en este orden:

1. **Google Cloud** → APIs y servicios → Credenciales → crear un ID de cliente OAuth de tipo
   «Aplicación web». URI de redireccionamiento autorizado:
   `https://<ref>.supabase.co/auth/v1/callback`. (No hace falta la huella de la firma del APK:
   el inicio de sesión pasa por el navegador y Supabase.)
2. **Supabase** → Authentication → Providers → Google: activarlo y pegar el ID y el secreto del
   cliente. El secreto queda solo en Supabase.
3. **Supabase** → Authentication → URL Configuration → Redirect URLs: agregar
   `cl.uct.smartcost://login` (teléfono) y `http://127.0.0.1:53117/smartcost` (PC).
4. Aplicar las migraciones (sección anterior).
5. En la app: copiar `data/nube.example.json` como `data/nube.json` con la Project URL y la clave
   pública `anon` (o «publishable»). Ese archivo no se sube a git; sí va dentro del APK.

## Inventario y costos

Todas las cantidades van en la unidad base del insumo (`g`, `ml` o `unidad`). Dinero y
cantidades se guardan como `numeric`.

| Columna (`insumos`) | Para qué | Quién la cambia |
|---|---|---|
| `stock_actual` | Existencias (puede quedar negativo: aviso) | Compras, consumos, producción |
| `costo_promedio` | Costo promedio ponderado: valoración contable | Cada compra |
| `costo_reposicion` | Último costo conocido: para cotizar | Compras y `actualizar_costo_reposicion()` |
| `costo_actualizado_en` | Fecha de ese costo; más de 30 días ⇒ alerta | Ídem |

- **Compra** (`insert` en `compras_insumos`): un trigger `AFTER INSERT` bloquea el insumo
  con `SELECT … FOR UPDATE`, suma el stock y recalcula el promedio:
  `(stock × promedio + costo_total) / (stock + cantidad)`. Si el stock era 0 o negativo,
  el promedio pasa a ser el costo de la compra. El costo de reposición se reemplaza solo
  si la compra no es más antigua que el costo vigente: así una compra registrada tarde
  (sin conexión) no pisa un precio más nuevo.
- **Consumo** (`insert` en `consumos_insumos`): descuenta el stock y guarda el costo contable
  al promedio vigente. Si el stock queda negativo, se registra y `stock_negativo = true`.
- **Producción** (`registrar_produccion(id, plato, porciones)`): consume cada ingrediente.
  La cantidad es `cantidad × factor de la unidad × porciones × (1 + merma_pct)`. La merma
  se guarda como fracción (0,1 = 10 %), igual que en la app.
  La operación es idempotente por `id`.
- **Alza del proveedor sin compra** (`actualizar_costo_reposicion(insumo, costo)`): cambia
  solo el costo de reposición y su fecha.
- **Cotizador**: la vista `insumos_costos` trae `costo_desactualizado` (más de 30 días),
  `sin_costo_reposicion` y `stock_negativo`. El costo proyectado de un plato se calcula en
  la app (`services/calculo_costos.costo_proyectado_plato`, con `Decimal`).
- Una compra o un consumo **no sube la `version`** del insumo. Así no provoca conflictos
  falsos con ediciones hechas en otro dispositivo. `sync_seq` sí sube, para que todos
  reciban el stock nuevo.
- **Concurrencia**: probada a mano con dos compras simultáneas del mismo insumo. La segunda
  esperó al bloqueo y no se perdió ninguna actualización.

### Insumos actuales (D4/D6)

Los insumos que ya existen conservan `unidad` (texto libre) y `precio` tal cual, que usa la
fórmula actual. Entran al inventario solo cuando se confirme su `unidad_base`, caso por
caso. Hasta entonces una compra sobre ellos se rechaza. La `unidad_base` no se cambia una
vez fijada.

## Venta directa y precio de venta (2026-11-27)

Un artículo de `insumos` (el equivalente de `productos`) puede marcarse `se_vende`, para un
almacén, una tienda o una ferretería. Decisiones del autor:

- `margen_objetivo` en **porcentaje** (30.00 = 30 %), **sobre el precio**, no recargo sobre el costo.
- Los costos se registran **netos** (más flete) y el precio de góndola **incluye IVA**
  (`negocios.tasa_iva`, 19 % por defecto).
- **Precio sugerido** = costo de reposición × (1 + IVA) / (1 − margen/100), redondeado **hacia
  arriba a $10**. Lo recalcula el servidor con cada compra, lista de proveedor o cambio de
  margen o de IVA.
- **El precio de góndola nunca cambia solo.** Si el margen real cae bajo el objetivo, la vista
  `insumos_costos` marca `margen_bajo`, y el propietario o el administrador aprueban el precio
  con `fijar_precio_venta(producto)` (el sugerido) o `fijar_precio_venta(producto, precio)`.
- **Ventas** (`insert` en `ventas`): bloquean el producto con `FOR UPDATE`, descuentan stock y
  guardan el total con IVA, el ingreso neto, el costo de venta al **costo promedio** y la
  utilidad. Usan el precio de góndola salvo que se indique otro (descuento en caja). Un stock
  negativo se registra con aviso. Las ventas son inmutables.
- **Lista del proveedor sin compra:** `actualizar_costo_reposicion()` cambia solo el costo de
  reposición, que recalcula el sugerido. No toca el stock, el promedio ni el precio de góndola.
- **Alerta de precio desactualizado:** umbral por negocio en `negocios.dias_alerta_precio`
  (30 por defecto).
- Unidades de longitud nuevas: `m` y `cm`.

Columnas nuevas de la vista `insumos_costos`: `se_vende`, `margen_objetivo`, `precio_venta`,
`precio_sugerido`, `precio_actualizado_en`, `margen_real`, `margen_bajo` y `sin_precio_venta`.

## Permisos

Se aplica solo lo aprobado (✅ / ❌ de la matriz de 8.1). **Lo que sigue está denegado
porque está ⏳ o ➜ sin confirmar.** Cada punto se habilita con una migración nueva cuando
se decida:

| Operación | Hoy |
|---|---|
| Administrador edita nombre o moneda del negocio | Denegado |
| Archivar o eliminar el negocio; transferir la propiedad | Denegado a todos (falta el procedimiento) |
| Editor y lector ven la lista de miembros | Solo ven su propia fila |
| Administrador crea administradores, cambia roles o quita miembros | Denegado |
| Cualquiera sale del negocio por su cuenta | Denegado |
| Editor elimina insumos o platos | Denegado (sí puede quitar un ingrediente de una receta) |
| Restaurar registros eliminados | Denegado a todos |
| Lector ve costos y márgenes | **Permitido** (RLS filtra filas, no columnas; ver 8.1) |
| Corregir o anular una compra o un consumo | Denegado (son inmutables; falta decidir el flujo) |

Aprobado el 2026-11-26: propietario, administrador y editor registran compras, consumos,
producciones y precios de mercado; el lector solo consulta.

Aprobado el 2026-11-27: solo el propietario y el administrador aprueban el precio de góndola
y **registran ventas**. El editor no vende. Anular o corregir una venta queda denegado.

## Productos, compras, mermas y ventas de la app (S1, 2026-12-13)

`20261213000000_productos_ventas_mermas.sql` pone al día el servidor con lo que la app ya
guarda en sus JSON, para que la sincronización tenga dónde guardarlo:

| JSON de la app | Tabla | Cómo se escribe |
|---|---|---|
| `productos.json` | `productos` | insert/update por columnas; stock y costos de compras los calcula el servidor |
| (campo «stock» de la ficha) | `conteos_productos` | insert: fija el stock en el orden en que llega |
| `compras.json` | `compras_productos` | insert; anular con `anular_compra_producto(id)` |
| `mermas.json` | `mermas` | insert; corregir cantidad, motivo, fecha y nota; borrado lógico |
| `ventas.json` | `boletas` + `boleta_lineas` | solo `registrar_venta(jsonb)` y `anular_venta(id)` |
| `confirmaciones_unidades.json` | `confirmaciones_unidades` | una por insumo; `confirmada = false` al quitarla |

- Mismas reglas y mismo redondeo que la app («mitad al par», `privado.redondear_par`). Las
  pruebas (`productos_ventas.test.sql`) usan valores calculados con el código de la app.
- Las funciones del servidor que mueven stock o costos no suben la `version` del producto,
  para no crear conflictos falsos. Las ediciones del usuario sí la suben.
- Registrar y anular son idempotentes: un reintento de la cola no aplica nada dos veces.
- Un movimiento sobre un producto ya eliminado se guarda igual, pero no mueve su stock (igual
  que la app). Así no se pierde una venta hecha sin conexión.
- Permisos: crear y modificar, propietario, administrador y editor; eliminar y anular,
  propietario y administrador; vender, propietario y administrador. El lector ve los
  productos, pero no las compras, las mermas ni las ventas, porque llevan costos.
- `public.ventas` (venta directa de insumos, 2026-11-27) queda igual y la app no la usa.

## Pendiente

- Primera subida de los datos de un teléfono (S4): las compras antiguas no deben volver a
  sumar stock. Hace falta una carga inicial que copie el estado tal como está.
- Migrar los datos reales: requiere el informe de duplicados y unidades (D3/D6).
- Cliente de sincronización (cola de `models/db.py` → API REST de Supabase).
- Pantallas de venta y de precios (lista con «margen bajo» y botón para aprobar el sugerido).
- Ajustes del negocio (IVA, umbral) en la base local: hoy viven en la tabla `ajustes` de
  SQLite y no se sincronizan.
- Supabase Storage para las fotos.
