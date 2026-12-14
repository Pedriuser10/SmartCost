-- DOWN de 20261213000000_productos_ventas_mermas.sql
-- Se ejecuta a mano y SOLO en desarrollo: BORRA los productos, sus compras y conteos, las
-- mermas, las boletas y las confirmaciones de unidades guardadas en el servidor.
begin;
-- Primero las funciones que devuelven filas de estas tablas, luego las tablas (con sus
-- triggers) y al final las funciones de trigger y las ayudas.
drop function public.registrar_venta(jsonb), public.anular_venta(uuid), public.anular_compra_producto(uuid),
    privado.bloquear_producto(uuid);
drop table public.confirmaciones_unidades, public.boleta_lineas, public.boletas, public.mermas,
    public.compras_productos, public.conteos_productos, public.productos;
drop function privado.antes_de_escribir_confirmacion(), privado.mover_stock_merma(),
    privado.antes_de_escribir_merma(), privado.antes_de_anular(), privado.aplicar_compra_producto(),
    privado.aplicar_conteo(), privado.mover_stock(uuid, numeric), privado.antes_de_escribir_producto(),
    privado.puede_eliminar(uuid), privado.es_interno(), privado.interno(boolean),
    privado.redondear_par(numeric, integer);
commit;
