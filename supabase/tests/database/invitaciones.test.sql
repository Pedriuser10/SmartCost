-- Pruebas de invitaciones por correo (pgTAP). Todo ocurre dentro de una transacción que se
-- revierte al final: no deja datos. Usuarios y correos ficticios.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;

select plan(32);

-- ---------- preparación ----------
-- auth.users.email_confirmed_at existe en Supabase; la imagen de las pruebas trae una tabla
-- antigua sin ella y probar_en_contenedor.sh la agrega en el contenedor desechable.
insert into auth.users (id, email, email_confirmed_at, raw_user_meta_data) values
    ('00000000-0000-4000-8000-000000000001', 'duena@ejemplo.cl', now(), '{"full_name": "Dueña"}'),
    ('00000000-0000-4000-8000-000000000002', 'admin@ejemplo.cl', now(), '{}'),
    ('00000000-0000-4000-8000-000000000003', 'nueva@ejemplo.cl', now(), '{"full_name": "Persona Nueva"}'),
    ('00000000-0000-4000-8000-000000000004', 'otra@ejemplo.cl',  now(), '{}'),
    ('00000000-0000-4000-8000-000000000005', 'sinverificar@ejemplo.cl', null, '{}'),
    ('00000000-0000-4000-8000-000000000006', 'editor@ejemplo.cl', now(), '{}');

create schema pruebas;
grant usage on schema pruebas to authenticated, anon;
create function pruebas.como(p_usuario uuid) returns void language plpgsql as $$
begin
    perform set_config('request.jwt.claims',
                       json_build_object('sub', p_usuario, 'role', 'authenticated')::text, true);
    perform set_config('request.jwt.claim.sub', p_usuario::text, true);
    perform set_config('role', 'authenticated', true);
end $$;
create table pruebas.ids (clave text primary key, id uuid, texto text);
grant select, insert, update on pruebas.ids to authenticated;
create function pruebas.id(p text) returns uuid language sql stable as $$ select id from pruebas.ids where clave = p $$;
create function pruebas.texto(p text) returns text language sql stable as $$ select texto from pruebas.ids where clave = p $$;

select pruebas.como('00000000-0000-4000-8000-000000000001');
insert into pruebas.ids (clave, id) values ('negocio', public.crear_negocio('Almacén de prueba'));
insert into public.miembros (negocio_id, usuario_id, rol) values
    (pruebas.id('negocio'), '00000000-0000-4000-8000-000000000002', 'administrador'),
    (pruebas.id('negocio'), '00000000-0000-4000-8000-000000000006', 'editor');

-- ---------- invitar ----------
insert into pruebas.ids (clave, id, texto)
select 'inv1', i.id, i.codigo from public.invitar(pruebas.id('negocio'), '  Nueva@Ejemplo.CL ', 'editor') i;

select matches(pruebas.texto('inv1'), '^[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}$', 'el código tiene la forma XXXX-XXXX-XXXX');
select is((select correo from public.invitaciones_pendientes(pruebas.id('negocio'))), 'nueva@ejemplo.cl',
          'el correo se guarda en minúsculas y sin espacios');
select is((select count(*)::int from public.invitaciones_pendientes(pruebas.id('negocio'))), 1,
          'el propietario ve la invitación pendiente');

reset role;
select is((select count(*)::int from public.invitaciones
           where codigo_hash = convert_to(pruebas.texto('inv1'), 'UTF8')
              or encode(codigo_hash, 'escape') like '%' || replace(pruebas.texto('inv1'), '-', '') || '%'), 0,
          'en la base queda solo la huella del código, no el código');
select pruebas.como('00000000-0000-4000-8000-000000000001');

select throws_ok($$ select * from public.invitar(pruebas.id('negocio'), 'x@ejemplo.cl', 'propietario') $$,
                 '42501', null, 'nadie invita a otro propietario (solo por transferencia)');
select throws_ok($$ select * from public.invitar(pruebas.id('negocio'), 'no-es-correo', 'lector') $$,
                 '22023', null, 'un correo inválido se rechaza');
select throws_ok($$ select * from public.invitar(pruebas.id('negocio'), 'admin@ejemplo.cl', 'lector') $$,
                 '23505', null, 'no se invita a quien ya es parte del negocio');
select lives_ok($$ select * from public.invitar(pruebas.id('negocio'), 'otra@ejemplo.cl', 'administrador') $$,
                'el propietario invita a un administrador');

select pruebas.como('00000000-0000-4000-8000-000000000002');
select lives_ok($$ select * from public.invitar(pruebas.id('negocio'), 'lector1@ejemplo.cl', 'lector') $$,
                'el administrador invita a un lector');
select throws_ok($$ select * from public.invitar(pruebas.id('negocio'), 'admin2@ejemplo.cl', 'administrador') $$,
                 '42501', null, 'el administrador no invita administradores');
select throws_ok($$ select public.revocar_invitacion(
                        (select id from public.invitaciones_pendientes(pruebas.id('negocio')) where correo = 'otra@ejemplo.cl')) $$,
                 '42501', null, 'el administrador no revoca la invitación de un administrador');

select pruebas.como('00000000-0000-4000-8000-000000000006');
select throws_ok($$ select * from public.invitar(pruebas.id('negocio'), 'z@ejemplo.cl', 'lector') $$,
                 '42501', null, 'el editor no invita');
select throws_ok($$ select * from public.invitaciones_pendientes(pruebas.id('negocio')) $$,
                 '42501', null, 'el editor no ve las invitaciones');
select throws_ok($$ select * from public.miembros_del_negocio(pruebas.id('negocio')) $$,
                 '42501', null, 'el editor no ve la lista de miembros');
select throws_ok($$ select count(*) from public.invitaciones $$, '42501', null,
                 'la tabla de invitaciones no se lee directamente');

-- ---------- aceptar ----------
select pruebas.como('00000000-0000-4000-8000-000000000004');
select throws_ok(format($$ select * from public.aceptar_invitacion(%L) $$, pruebas.texto('inv1')),
                 'P0002', null, 'otra cuenta no puede usar un código que no es para su correo');

select pruebas.como('00000000-0000-4000-8000-000000000005');
select throws_ok(format($$ select * from public.aceptar_invitacion(%L) $$, pruebas.texto('inv1')),
                 '42501', null, 'una cuenta sin correo verificado no acepta invitaciones');

select pruebas.como('00000000-0000-4000-8000-000000000003');
select throws_ok($$ select * from public.aceptar_invitacion('0000-0000-0000') $$,
                 'P0002', null, 'un código inventado no sirve');
select results_eq(
    format($$ select nombre, rol::text from public.aceptar_invitacion(%L) $$,
           lower(replace(pruebas.texto('inv1'), '-', ' '))),
    $$ values ('Almacén de prueba'::text, 'editor'::text) $$,
    'la persona invitada acepta (sin importar mayúsculas, espacios ni guiones) y queda como editor');
select is((select rol::text from public.mis_negocios() where negocio_id = pruebas.id('negocio')), 'editor',
          'mis_negocios muestra el negocio con su rol');
select throws_ok(format($$ select * from public.aceptar_invitacion(%L) $$, pruebas.texto('inv1')),
                 'P0002', null, 'un código ya usado no sirve otra vez');
select is((select count(*)::int from public.mis_negocios()), 1, 'la persona nueva es parte de un solo negocio');

-- ---------- reemplazar, revocar y vencer ----------
select pruebas.como('00000000-0000-4000-8000-000000000001');
insert into pruebas.ids (clave, texto) select 'otra1', i.codigo from public.invitar(pruebas.id('negocio'), 'otra@ejemplo.cl', 'lector') i;
select is((select rol::text from public.invitaciones_pendientes(pruebas.id('negocio')) where correo = 'otra@ejemplo.cl'),
          'lector', 'invitar otra vez al mismo correo reemplaza la invitación anterior');
select is((select count(*)::int from public.invitaciones_pendientes(pruebas.id('negocio')) where correo = 'otra@ejemplo.cl'),
          1, 'queda una sola invitación pendiente por correo');
select lives_ok($$ select public.revocar_invitacion(
                       (select id from public.invitaciones_pendientes(pruebas.id('negocio')) where correo = 'otra@ejemplo.cl')) $$,
                'el propietario revoca una invitación');
select pruebas.como('00000000-0000-4000-8000-000000000004');
select throws_ok(format($$ select * from public.aceptar_invitacion(%L) $$, pruebas.texto('otra1')),
                 'P0002', null, 'una invitación revocada no sirve');

select pruebas.como('00000000-0000-4000-8000-000000000001');
insert into pruebas.ids (clave, texto) select 'otra2', i.codigo from public.invitar(pruebas.id('negocio'), 'otra@ejemplo.cl', 'lector') i;
reset role;
update public.invitaciones set vence_en = now() - interval '1 minute' where correo = 'otra@ejemplo.cl' and revocada_en is null;
select pruebas.como('00000000-0000-4000-8000-000000000004');
select throws_ok(format($$ select * from public.aceptar_invitacion(%L) $$, pruebas.texto('otra2')),
                 'P0002', null, 'una invitación vencida no sirve');
select pruebas.como('00000000-0000-4000-8000-000000000001');
select is((select vencida from public.invitaciones_pendientes(pruebas.id('negocio')) where correo = 'otra@ejemplo.cl'),
          true, 'el panel marca la invitación como vencida');

-- ---------- miembros ----------
select is((select count(*)::int from public.miembros_del_negocio(pruebas.id('negocio'))), 4,
          'el propietario ve a los cuatro miembros');
select results_eq(
    $$ select correo, nombre, rol::text, soy_yo from public.miembros_del_negocio(pruebas.id('negocio'))
       where correo in ('duena@ejemplo.cl', 'nueva@ejemplo.cl') order by correo $$,
    $$ values ('duena@ejemplo.cl'::text, 'Dueña'::text, 'propietario'::text, true),
              ('nueva@ejemplo.cl', 'Persona Nueva', 'editor', false) $$,
    'la lista trae correo, nombre de Google, rol y quién soy yo');

-- ---------- sin sesión ----------
reset role;
select set_config('request.jwt.claims', '', true);
select set_config('request.jwt.claim.sub', '', true);
set local role anon;
select throws_ok($$ select * from public.invitar(gen_random_uuid(), 'a@b.cl', 'lector') $$, '42501', null,
                 'sin sesión no se invita');
select throws_ok($$ select * from public.aceptar_invitacion('AAAA-BBBB-CCCC') $$, '42501', null,
                 'sin sesión no se acepta');

select * from finish();
rollback;
