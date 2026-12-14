-- Pruebas de productos, compras, conteos, mermas, boletas y confirmaciones (pgTAP).
-- Se revierte todo.
--
-- Los valores esperados salen del código de la app (models/productos.py, compras.py,
-- ventas.py y services/inventario_productos.py) con el mismo escenario:
--   ficha: costo $1.000, sin conteo
--   c1  10 u por $12.000 hoy          → stock 10 · costo 1.200 · promedio 1.200
--   c2  10 u por $15.000 hoy          → stock 20 · costo 1.500 · promedio 1.350
--   c3   5 u por $5.000 hace 10 días  → stock 25 · costo 1.500 (más antigua: no lo cambia) · promedio 1.280
--   c4   3 u por $1.000 hoy           → stock 28 · costo 333,3333 · promedio 1.178,5714
--   anula c2 → stock 18 · costo 333,3333 · promedio 1.000
--   anula c4 → stock 15 · costo 1.200 (c4 venía de c2, anulada → c1) · promedio 1.133,3333
--   anula c1 → stock 5 · costo 1.000 (el de la ficha) · promedio 999,9999
--   anula c3 → stock 0 · promedio 1.350 (el que había antes de c3)
--   venta: 3 × $990 (costo 500,12345) + 1 × $4.500 (costo 2.000,33335, aproximado),
--          descuento $490, efectivo $10.000 → subtotal 7.470 · total 6.980 · neto 5.865,55 ·
--          IVA 1.114,45 · costo 3.500,70 · utilidad 2.364,85 · vuelto 3.020
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;

select plan(86);

insert into auth.users (id) values
    ('00000000-0000-4000-8000-000000000001'),  -- propietario
    ('00000000-0000-4000-8000-000000000002'),  -- administrador
    ('00000000-0000-4000-8000-000000000003'),  -- editor
    ('00000000-0000-4000-8000-000000000004'),  -- lector
    ('00000000-0000-4000-8000-000000000009');  -- propietario de OTRO negocio

create schema pruebas;
grant usage on schema pruebas to authenticated;
create function pruebas.como(p_usuario uuid) returns void language plpgsql as $$
begin
    perform set_config('request.jwt.claims',
                       json_build_object('sub', p_usuario, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', p_usuario::text, true);
    perform set_config('role', 'authenticated', true);
end $$;
create table pruebas.ids (clave text primary key, id uuid);
grant select, insert on pruebas.ids to authenticated;
create function pruebas.id(p text) returns uuid language sql stable as $$
    select id from pruebas.ids where clave = p
$$;
create function pruebas.prod() returns public.productos language sql stable as $$
    select * from public.productos where id = pruebas.id('bebida')
$$;
create function pruebas.comprar(p_clave text, p_cantidad numeric, p_total numeric, p_fecha date)
returns void language plpgsql as $$
declare v uuid := gen_random_uuid();
begin
    insert into pruebas.ids values (p_clave, v);
    insert into public.compras_productos (id, negocio_id, producto_id, cantidad, costo_total, fecha)
    values (v, pruebas.id('negocio'), pruebas.id('bebida'), p_cantidad, p_total, p_fecha);
end $$;
create function pruebas.estado() returns text language sql stable as $$
    select format('stock=%s costo=%s promedio=%s compra=%s fecha=%s',
                  p.stock::numeric(18, 4), p.costo::numeric(18, 4), p.costo_promedio::numeric(18, 4),
                  coalesce((select k.clave from pruebas.ids k where k.id = p.costo_compra_id), '-'),
                  coalesce(p.costo_fecha::text, '-'))
    from public.productos p where p.id = pruebas.id('bebida')
$$;
create function pruebas.venta(p_id uuid) returns jsonb language sql stable as $$
    select jsonb_build_object(
        'id', p_id, 'negocio_id', pruebas.id('negocio'), 'fecha', current_date, 'hora', '12:30',
        'medio_pago', 'efectivo', 'descuento', '490', 'recibido', '10000', 'usuario', 'Caja 1',
        'lineas', jsonb_build_array(
            jsonb_build_object('tipo', 'producto', 'item_id', pruebas.id('bebida'), 'nombre', 'Bebida',
                               'unidad', 'unidad', 'cantidad', '3', 'precio_unitario', '990',
                               'costo_unitario', '500.12345', 'aproximado', false),
            jsonb_build_object('tipo', 'preparado', 'item_id', pruebas.id('sandwich'), 'nombre', 'Sándwich',
                               'unidad', 'unidad', 'cantidad', '1', 'precio_unitario', '4500',
                               'costo_unitario', '2000.33335', 'aproximado', true)))
$$;
create function pruebas.anular(p uuid) returns void language sql as $$
    select from public.anular_compra_producto(p)
$$;
grant execute on all functions in schema pruebas to authenticated;

-- Redondeo «mitad al par», el de Decimal.quantize
select is(privado.redondear_par(0.00005, 4), 0.0000, 'mitad al par: 0,00005 → 0,0000');
select is(privado.redondear_par(0.00015, 4), 0.0002, 'mitad al par: 0,00015 → 0,0002');
select is(privado.redondear_par(-0.00015, 4), -0.0002, 'mitad al par con negativos');
select is(privado.redondear_par(500.12345, 4), 500.1234, '500,12345 → 500,1234 (como la app)');
select is(privado.redondear_par(1.23456, 4), 1.2346, 'lo que no es mitad redondea normal');

select pruebas.como('00000000-0000-4000-8000-000000000001');
insert into pruebas.ids values ('negocio', public.crear_negocio('Almacén de prueba'));
insert into public.miembros (negocio_id, usuario_id, rol) values
    (pruebas.id('negocio'), '00000000-0000-4000-8000-000000000002', 'administrador'),
    (pruebas.id('negocio'), '00000000-0000-4000-8000-000000000003', 'editor'),
    (pruebas.id('negocio'), '00000000-0000-4000-8000-000000000004', 'lector');
insert into pruebas.ids values ('bebida', gen_random_uuid()), ('sandwich', gen_random_uuid()),
    ('harina', gen_random_uuid());
insert into public.platos (id, negocio_id, nombre, precio_venta)
    values (pruebas.id('sandwich'), pruebas.id('negocio'), 'Sándwich', 4500);
insert into public.insumos (id, negocio_id, nombre, unidad, precio)
    values (pruebas.id('harina'), pruebas.id('negocio'), 'Harina', '25 kg', 20000);

-- ---------- productos ----------
select pruebas.como('00000000-0000-4000-8000-000000000004');
select throws_ok($$ insert into public.productos (negocio_id, nombre) values (pruebas.id('negocio'), 'X') $$,
    '42501', null, 'el lector no crea productos');

select pruebas.como('00000000-0000-4000-8000-000000000003');
select lives_ok($$ insert into public.productos (id, negocio_id, nombre, costo, precio_venta, codigo_barra)
    values (pruebas.id('bebida'), pruebas.id('negocio'), 'Bebida', 1000, 1990, '7801234') $$,
    'el editor crea un producto');
select is((pruebas.prod()).stock, null, 'un producto nuevo queda sin conteo');
select is((pruebas.prod()).version, 1, 'versión 1');
select throws_ok($$ insert into public.productos (negocio_id, nombre) values (pruebas.id('negocio'), 'BEBIDA') $$,
    '23505', null, 'el nombre no se repite (sin distinguir mayúsculas)');
select throws_ok($$ insert into public.productos (negocio_id, nombre, codigo_barra)
    values (pruebas.id('negocio'), 'Otra', '7801234') $$, '23505', null, 'el código de barras no se repite');
select throws_ok($$ insert into public.productos (negocio_id, nombre, codigo_barra)
    values (pruebas.id('negocio'), 'Otra', 'con espacio') $$, '23514', null, 'código de barras inválido');
select throws_ok($$ insert into public.productos (negocio_id, nombre, imagen)
    values (pruebas.id('negocio'), 'Otra', '../x.png') $$, '23514', null, 'la foto no puede ser una ruta');
select throws_ok($$ update public.productos set stock = 5 where id = pruebas.id('bebida') $$,
    '42501', null, 'el cliente no escribe el stock directamente');
select throws_ok($$ update public.productos set costo_promedio = 5 where id = pruebas.id('bebida') $$,
    '42501', null, 'ni el costo promedio');

-- ---------- compras ----------
select lives_ok($$ select pruebas.comprar('c1', 10, 12000, current_date) $$, 'el editor registra una compra');
select is(pruebas.estado(), format('stock=10.0000 costo=1200.0000 promedio=1200.0000 compra=c1 fecha=%s', current_date),
    'c1: el conteo parte con la compra; costo y promedio 1.200');
select is((pruebas.prod()).version, 1, 'una compra no sube la versión del producto');
select is((select c.anterior from public.compras_productos c where c.id = pruebas.id('c1')),
    '{"costo": 1000, "stock": null, "costo_fecha": null, "costo_promedio": null, "costo_compra_id": null}'::jsonb,
    'la compra guarda lo que había, para deshacerla');
select is((select (c.nombre, c.unidad, c.costo_unitario, c.cambia_costo)::text from public.compras_productos c
    where c.id = pruebas.id('c1')), '(Bebida,unidad,1200.0000,t)', 'copia nombre y unidad; costo unitario calculado');
select pruebas.comprar('c2', 10, 15000, current_date);
select is(pruebas.estado(), format('stock=20.0000 costo=1500.0000 promedio=1350.0000 compra=c2 fecha=%s', current_date),
    'c2: promedio ponderado 1.350 y reposición 1.500');
select pruebas.comprar('c3', 5, 5000, current_date - 10);
select is(pruebas.estado(), format('stock=25.0000 costo=1500.0000 promedio=1280.0000 compra=c2 fecha=%s', current_date),
    'c3 con fecha anterior: suma stock y promedio, pero no pisa el costo');
select is((select c.cambia_costo from public.compras_productos c where c.id = pruebas.id('c3')), false,
    'c3 queda marcada como que no cambió el costo');
select pruebas.comprar('c4', 3, 1000, current_date);
select is(pruebas.estado(), format('stock=28.0000 costo=333.3333 promedio=1178.5714 compra=c4 fecha=%s', current_date),
    'c4: costo unitario 333,3333 (4 decimales, como la app)');
select throws_ok($$ select pruebas.comprar('cx', 1, 100, current_date + 5) $$, '22007', null,
    'una compra no puede tener fecha futura');
select throws_ok($$ select pruebas.comprar('cy', 0, 100, current_date) $$, '23514', null,
    'la cantidad comprada debe ser mayor que cero');
select throws_ok($$ update public.compras_productos set nota = 'x' where id = pruebas.id('c1') $$,
    '42501', null, 'una compra no se edita');
select throws_ok($$ select public.anular_compra_producto(pruebas.id('c2')) $$, '42501', null,
    'el editor no anula compras');

select pruebas.como('00000000-0000-4000-8000-000000000002');
select lives_ok($$ select public.anular_compra_producto(pruebas.id('c2')) $$, 'el administrador anula c2');
select is(pruebas.estado(), format('stock=18.0000 costo=333.3333 promedio=1000.0000 compra=c4 fecha=%s', current_date),
    'anular c2: descuenta su stock y su parte del promedio; el costo sigue siendo el de c4');
select lives_ok($$ select public.anular_compra_producto(pruebas.id('c2')) $$, 'anular de nuevo no falla (reintento)');
select is(pruebas.estado(), format('stock=18.0000 costo=333.3333 promedio=1000.0000 compra=c4 fecha=%s', current_date),
    'y no descuenta dos veces');
select pruebas.anular(pruebas.id('c4'));
select is(pruebas.estado(), format('stock=15.0000 costo=1200.0000 promedio=1133.3333 compra=c1 fecha=%s', current_date),
    'anular c4: su costo venía de c2 (anulada), así que vuelve al de c1');
select pruebas.anular(pruebas.id('c1'));
select is(pruebas.estado(), 'stock=5.0000 costo=1000.0000 promedio=999.9999 compra=- fecha=-',
    'anular c1: vuelve al costo de la ficha');
select pruebas.anular(pruebas.id('c3'));
select is(pruebas.estado(), 'stock=0.0000 costo=1000.0000 promedio=1350.0000 compra=- fecha=-',
    'anular c3: stock 0 y el promedio que había antes de c3');
select is((select count(*)::int from public.compras_productos where anulada_en is not null), 4,
    'las compras anuladas quedan en el historial');

-- ---------- conteo manual ----------
select pruebas.como('00000000-0000-4000-8000-000000000003');
select lives_ok($$ insert into public.conteos_productos (negocio_id, producto_id, stock)
    values (pruebas.id('negocio'), pruebas.id('bebida'), 20) $$, 'el editor cuenta el stock');
select is((pruebas.prod()).stock, 20.0::numeric, 'el conteo fija el stock');
select is((pruebas.prod()).version, 1, 'el conteo no sube la versión');

-- ---------- edición, costo manual y versión ----------
select lives_ok($$ update public.productos set precio_venta = 2090, ultima_op = gen_random_uuid()
    where id = pruebas.id('bebida') $$, 'el editor cambia el precio');
select is((pruebas.prod()).version, 2, 'una edición del usuario sube la versión');
select pruebas.comprar('c5', 10, 9000, current_date);
select is(((pruebas.prod()).costo_compra_id = pruebas.id('c5')), true, 'el costo viene de c5');
update public.productos set costo = 950 where id = pruebas.id('bebida');
select is(((pruebas.prod()).costo_fecha, (pruebas.prod()).costo_compra_id)::text, '(,)',
    'costo cambiado a mano: deja de venir de una compra');
select is((pruebas.prod()).stock, 30.0::numeric, 'stock antes de vender: 30');

-- ---------- mermas ----------
select lives_ok($$ insert into pruebas.ids values ('m1', gen_random_uuid());
    insert into public.mermas (id, negocio_id, tipo, producto_id, nombre, unidad, cantidad, motivo, costo_unitario,
                               descuenta_stock)
    values (pruebas.id('m1'), pruebas.id('negocio'), 'producto', pruebas.id('bebida'), 'Bebida', 'unidad', 2,
            'roto', 1350, true) $$, 'el editor registra una pérdida de producto');
select is((pruebas.prod()).stock, 28.0::numeric, 'la pérdida descuenta el stock');
select is((select costo_total from public.mermas where id = pruebas.id('m1')), 2700.00::numeric(18, 2),
    'costo total = costo unitario × cantidad');
select lives_ok($$ update public.mermas set cantidad = 3 where id = pruebas.id('m1') $$, 'el editor la corrige');
select is((pruebas.prod()).stock, 27.0::numeric, 'corregir ajusta solo la diferencia');
select is((select version from public.mermas where id = pruebas.id('m1')), 2, 'corregir sube la versión');
select throws_ok($$ update public.mermas set nombre = 'Otra' where id = pruebas.id('m1') $$, '42501', null,
    'para cambiar qué se perdió se borra y se registra de nuevo');
select throws_ok($$ update public.mermas set deleted_at = now() where id = pruebas.id('m1') $$, '42501', null,
    'el editor no elimina pérdidas');
select lives_ok($$ insert into public.mermas (negocio_id, tipo, plato_id, cantidad, motivo, costo_unitario,
    aproximado) values (pruebas.id('negocio'), 'preparado', pruebas.id('sandwich'), 1, 'devuelto', 2000.3334, true) $$,
    'pérdida de un preparado');
select throws_ok($$ insert into public.mermas (negocio_id, tipo, plato_id, cantidad, motivo, costo_unitario,
    descuenta_stock) values (pruebas.id('negocio'), 'preparado', pruebas.id('sandwich'), 1, 'otro', 1, true) $$,
    '23514', null, 'solo la pérdida de un producto descuenta stock');
select throws_ok($$ insert into public.mermas (negocio_id, tipo, insumo_id, cantidad, motivo, costo_unitario)
    values (pruebas.id('negocio'), 'ingrediente', pruebas.id('harina'), 1, 'inventado', 1) $$,
    '23514', null, 'el motivo es de la lista');

select pruebas.como('00000000-0000-4000-8000-000000000002');
select lives_ok($$ update public.mermas set deleted_at = now() where id = pruebas.id('m1') $$,
    'el administrador elimina la pérdida');
select is((pruebas.prod()).stock, 30.0::numeric, 'eliminarla devuelve el stock');
select throws_ok($$ update public.mermas set cantidad = 1 where id = pruebas.id('m1') $$, '42501', null,
    'una pérdida eliminada no se edita');

-- ---------- ventas ----------
insert into pruebas.ids values ('v1', gen_random_uuid());

select pruebas.como('00000000-0000-4000-8000-000000000003');
select throws_ok($$ select public.registrar_venta(pruebas.venta(pruebas.id('v1'))) $$, '42501', null,
    'el editor no vende');
select throws_ok($$ insert into public.boletas (id, negocio_id, fecha, hora, subtotal, total, neto, iva, costo,
    utilidad, medio_pago) values (gen_random_uuid(), pruebas.id('negocio'), current_date, '10:00', 1, 1, 1, 0, 0, 1,
    'efectivo') $$, '42501', null, 'una boleta solo se registra con registrar_venta()');

select pruebas.como('00000000-0000-4000-8000-000000000002');
select lives_ok($$ select public.registrar_venta(pruebas.venta(pruebas.id('v1'))) $$, 'el administrador vende');
select is((select (subtotal, descuento, total, neto, iva, costo, utilidad, recibido, vuelto, aproximado)::text
    from public.boletas where id = pruebas.id('v1')),
    '(7470.00,490.00,6980.00,5865.55,1114.45,3500.70,2364.85,10000.00,3020.00,t)',
    'los totales salen igual que en la app');
select is((select string_agg(format('%s/%s/%s/%s', precio_unitario, total, costo_unitario, costo_total), ' ' order by orden)
    from public.boleta_lineas where boleta_id = pruebas.id('v1')),
    '990.0000/2970.00/500.1234/1500.37 4500.0000/4500.00/2000.3334/2000.33', 'y las líneas también');
select is((pruebas.prod()).stock, 27.0::numeric, 'la venta descuenta el stock del producto');
select lives_ok($$ select public.registrar_venta(pruebas.venta(pruebas.id('v1'))) $$,
    'registrar de nuevo la misma venta no falla (reintento)');
select is((pruebas.prod()).stock, 27.0::numeric, 'y no descuenta dos veces');
select is((select count(*)::int from public.boletas), 1, 'queda una sola boleta');
select throws_ok($$ select public.registrar_venta(jsonb_set(pruebas.venta(gen_random_uuid()), '{descuento}', '"99999"')) $$,
    '22023', null, 'el descuento no puede superar el total');
select throws_ok($$ select public.registrar_venta(jsonb_set(pruebas.venta(gen_random_uuid()), '{recibido}', '"100"')) $$,
    '22023', null, 'lo recibido debe alcanzar');
select lives_ok($$ select public.anular_venta(pruebas.id('v1')) $$, 'el administrador anula la venta');
select is((pruebas.prod()).stock, 30.0::numeric, 'anular devuelve el stock');
select lives_ok($$ select public.anular_venta(pruebas.id('v1')) $$, 'anular de nuevo no falla');
select is((pruebas.prod()).stock, 30.0::numeric, 'y no devuelve dos veces');

-- ---------- eliminar un producto ----------
select pruebas.como('00000000-0000-4000-8000-000000000003');
select throws_ok($$ update public.productos set deleted_at = now() where id = pruebas.id('bebida') $$, '42501', null,
    'el editor no elimina productos');
select pruebas.como('00000000-0000-4000-8000-000000000002');
select lives_ok($$ update public.productos set deleted_at = now() where id = pruebas.id('bebida') $$,
    'el administrador elimina el producto');
insert into pruebas.ids values ('v2', gen_random_uuid());
select lives_ok($$ select public.registrar_venta(pruebas.venta(pruebas.id('v2'))) $$,
    'una venta de un producto ya eliminado (hecha sin conexión) se acepta igual');
select is((pruebas.prod()).stock, 30.0::numeric, 'pero no mueve el stock del producto eliminado');
select lives_ok($$ insert into public.productos (negocio_id, nombre) values (pruebas.id('negocio'), 'Bebida') $$,
    'el nombre de un producto eliminado se puede volver a usar');

-- ---------- confirmación de unidades ----------
select pruebas.como('00000000-0000-4000-8000-000000000003');
select lives_ok($$ insert into public.confirmaciones_unidades (insumo_id, negocio_id, nombre, unidad_original,
    precio_al_confirmar, unidad_base, contenido, unidad_contenido, unidad_receta, costo_por_unidad_base, huella)
    values (pruebas.id('harina'), pruebas.id('negocio'), 'Harina', '25 kg', 20000, 'g', 25, 'kg', 'g', 0.8, 'abc') $$,
    'el editor confirma una unidad');
select lives_ok($$ update public.confirmaciones_unidades set confirmada = false where insumo_id = pruebas.id('harina') $$,
    'y la puede quitar');
select is((select version from public.confirmaciones_unidades where insumo_id = pruebas.id('harina')), 2,
    'quitarla sube la versión');

-- ---------- quién ve qué ----------
select pruebas.como('00000000-0000-4000-8000-000000000004');
select is((select count(*)::int from public.productos), 2, 'el lector ve los productos');
select is((select count(*)::int from public.compras_productos) + (select count(*)::int from public.mermas)
          + (select count(*)::int from public.boletas), 0, 'pero no compras, mermas ni ventas (llevan costos)');
select pruebas.como('00000000-0000-4000-8000-000000000009');
select is((select count(*)::int from public.productos) + (select count(*)::int from public.boletas)
          + (select count(*)::int from public.confirmaciones_unidades), 0, 'otro negocio no ve nada');
select throws_ok($$ select public.anular_venta(pruebas.id('v2')) $$, '23503', null,
    'ni puede anular una venta ajena');

reset role;
select is((select count(*)::int from information_schema.role_table_grants where grantee = 'anon'
    and table_name in ('productos', 'conteos_productos', 'compras_productos', 'mermas', 'boletas', 'boleta_lineas',
                       'confirmaciones_unidades')), 0, 'anon no tiene permisos sobre las tablas nuevas');

select * from finish();
rollback;
