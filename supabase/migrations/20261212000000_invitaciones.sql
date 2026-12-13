-- =============================================================================
-- SmartCost: invitaciones por correo y cuentas de Google (etapa 1 de la nube)
--
-- Decisión del autor (2026-12-12): las personas entran con su cuenta de Google y el
-- propietario (o un administrador) las invita por correo. Esta etapa solo maneja cuentas
-- y miembros; los datos del negocio siguen en cada teléfono hasta la etapa 2.
--
-- Cómo funciona:
--   * invitar(): crea una invitación para un correo y un rol, y devuelve un código de 12
--     caracteres (XXXX-XXXX-XXXX) que se muestra una sola vez. En la base solo queda su
--     huella SHA-256. Vence a los 7 días. Una nueva invitación al mismo correo reemplaza
--     la anterior.
--   * aceptar_invitacion(): la persona entra con Google y escribe el código. Solo sirve si
--     el correo verificado de su cuenta es el de la invitación: un código reenviado a otra
--     persona no le sirve.
--   * Los mismos límites de D1 que miembros_agregar: el propietario invita cualquier rol
--     salvo propietario; el administrador solo editores y lectores; nadie invita propietarios.
--   * La tabla no se lee ni se escribe directamente: todo pasa por estas funciones.
--
-- Solo usa funciones del núcleo de PostgreSQL (gen_random_uuid, sha256), sin extensiones.
-- Reversión: supabase/rollback/20261212000000_invitaciones.down.sql
-- =============================================================================

create table public.invitaciones (
    id            uuid primary key default gen_random_uuid(),
    negocio_id    uuid not null references public.negocios (id) on delete restrict,
    correo        text not null check (
                      correo = lower(btrim(correo))
                      and length(correo) <= 254
                      and correo ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
    rol           public.rol_negocio not null check (rol <> 'propietario'),
    codigo_hash   bytea not null unique,
    creada_por    uuid not null references auth.users (id) on delete restrict,
    creada_en     timestamptz not null default now(),
    vence_en      timestamptz not null,
    aceptada_por  uuid references auth.users (id) on delete restrict,
    aceptada_en   timestamptz,
    revocada_por  uuid references auth.users (id) on delete restrict,
    revocada_en   timestamptz,
    check ((aceptada_en is null) = (aceptada_por is null)),
    check ((revocada_en is null) = (revocada_por is null)),
    check (aceptada_en is null or revocada_en is null)
);
-- Una sola invitación vigente por correo en cada negocio
create unique index invitaciones_pendiente_unica on public.invitaciones (negocio_id, correo)
    where aceptada_en is null and revocada_en is null;

alter table public.invitaciones enable row level security;
revoke all on public.invitaciones from anon, authenticated;
-- Sin políticas: nadie la lee ni la escribe por la API; solo las funciones de abajo.

-- ¿Puede el usuario autenticado invitar a alguien con este rol? (igual que miembros_agregar)
create function privado.puede_invitar(p_negocio uuid, p_rol public.rol_negocio)
returns boolean
language sql stable security definer set search_path = ''
as $$
    select coalesce(
        (privado.rol_en(p_negocio) = 'propietario' and p_rol <> 'propietario')
        or (privado.rol_en(p_negocio) = 'administrador' and p_rol in ('editor', 'lector')),
        false)
$$;

create function privado.huella_codigo(p_codigo text)
returns bytea
language sql immutable set search_path = ''
as $$
    -- se ignoran mayúsculas, espacios y guiones: «abcd-1234-ef56» = «ABCD1234EF56»
    select sha256(convert_to(upper(regexp_replace(coalesce(p_codigo, ''), '[^A-Za-z0-9]', '', 'g')), 'UTF8'))
$$;

-- Invitar: devuelve el código (solo esta vez)
create function public.invitar(p_negocio uuid, p_correo text, p_rol public.rol_negocio)
returns table (id uuid, codigo text, correo text, rol public.rol_negocio, vence_en timestamptz)
language plpgsql security definer set search_path = ''
as $$
declare
    v_correo text := lower(btrim(coalesce(p_correo, '')));
    v_codigo text;
    v_id     uuid;
    v_vence  timestamptz := now() + interval '7 days';
begin
    if auth.uid() is null then
        raise exception 'Hay que iniciar sesión para invitar' using errcode = '42501';
    end if;
    if not privado.puede_invitar(p_negocio, p_rol) then
        raise exception 'Tu rol no permite invitar con ese rol' using errcode = '42501';
    end if;
    if length(v_correo) > 254 or v_correo !~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$' then
        raise exception 'El correo no es válido' using errcode = '22023';
    end if;
    if exists (select 1 from public.miembros m join auth.users u on u.id = m.usuario_id
               where m.negocio_id = p_negocio and lower(u.email) = v_correo) then
        raise exception 'Esa persona ya es parte del negocio' using errcode = '23505';
    end if;
    if (select count(*) from public.invitaciones i
        where i.negocio_id = p_negocio and i.aceptada_en is null and i.revocada_en is null
          and i.vence_en > now()) >= 50 then
        raise exception 'Hay demasiadas invitaciones pendientes; revoca algunas' using errcode = '54000';
    end if;

    -- la invitación anterior al mismo correo deja de servir
    update public.invitaciones i set revocada_en = now(), revocada_por = auth.uid()
    where i.negocio_id = p_negocio and i.correo = v_correo and i.aceptada_en is null and i.revocada_en is null;

    v_codigo := upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12));  -- 48 bits al azar
    insert into public.invitaciones (negocio_id, correo, rol, codigo_hash, creada_por, vence_en)
    values (p_negocio, v_correo, p_rol, privado.huella_codigo(v_codigo), auth.uid(), v_vence)
    returning invitaciones.id into v_id;

    return query select v_id,
        substr(v_codigo, 1, 4) || '-' || substr(v_codigo, 5, 4) || '-' || substr(v_codigo, 9, 4),
        v_correo, p_rol, v_vence;
end
$$;

-- Aceptar: con la cuenta de Google (correo verificado) que recibió la invitación
create function public.aceptar_invitacion(p_codigo text)
returns table (negocio_id uuid, nombre text, rol public.rol_negocio)
language plpgsql security definer set search_path = ''
as $$
declare
    v_correo text;
    v_inv    public.invitaciones;
    v_rol    public.rol_negocio;
begin
    if auth.uid() is null then
        raise exception 'Hay que iniciar sesión para aceptar una invitación' using errcode = '42501';
    end if;
    select lower(u.email) into v_correo from auth.users u
    where u.id = auth.uid() and u.email_confirmed_at is not null;
    if v_correo is null then
        raise exception 'Tu cuenta no tiene un correo verificado' using errcode = '42501';
    end if;

    select i.* into v_inv from public.invitaciones i
    join public.negocios n on n.id = i.negocio_id and n.deleted_at is null
    where i.codigo_hash = privado.huella_codigo(p_codigo)
      and i.correo = v_correo and i.aceptada_en is null and i.revocada_en is null and i.vence_en > now()
    for update of i;
    if not found then
        -- mismo mensaje para todo: no revela si el código existe o para quién era
        raise exception 'El código no es válido, ya se usó, venció o es para otro correo' using errcode = 'P0002';
    end if;

    select m.rol into v_rol from public.miembros m
    where m.negocio_id = v_inv.negocio_id and m.usuario_id = auth.uid();
    if v_rol is null then  -- si ya era miembro, conserva su rol
        insert into public.miembros (negocio_id, usuario_id, rol) values (v_inv.negocio_id, auth.uid(), v_inv.rol);
        v_rol := v_inv.rol;
    end if;
    update public.invitaciones i set aceptada_en = now(), aceptada_por = auth.uid() where i.id = v_inv.id;

    return query select n.id, n.nombre, v_rol from public.negocios n where n.id = v_inv.negocio_id;
end
$$;

create function public.revocar_invitacion(p_id uuid)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
    v_inv public.invitaciones;
begin
    select * into v_inv from public.invitaciones i
    where i.id = p_id and i.aceptada_en is null and i.revocada_en is null for update;
    if not found or not privado.puede_invitar(v_inv.negocio_id, v_inv.rol) then
        raise exception 'No hay una invitación pendiente que puedas revocar' using errcode = '42501';
    end if;
    update public.invitaciones i set revocada_en = now(), revocada_por = auth.uid() where i.id = p_id;
end
$$;

-- Lo que ve el panel Usuarios (propietario y administrador): nunca la huella del código
create function public.invitaciones_pendientes(p_negocio uuid)
returns table (id uuid, correo text, rol public.rol_negocio, creada_en timestamptz, vence_en timestamptz,
               vencida boolean)
language plpgsql stable security definer set search_path = ''
as $$
begin
    if coalesce(privado.rol_en(p_negocio)::text, '') not in ('propietario', 'administrador') then
        raise exception 'Solo el propietario o un administrador ven las invitaciones' using errcode = '42501';
    end if;
    return query
        select i.id, i.correo, i.rol, i.creada_en, i.vence_en, i.vence_en <= now()
        from public.invitaciones i
        where i.negocio_id = p_negocio and i.aceptada_en is null and i.revocada_en is null
        order by i.creada_en desc;
end
$$;

-- Miembros con su correo y nombre de Google (auth.users no se expone por la API)
create function public.miembros_del_negocio(p_negocio uuid)
returns table (usuario_id uuid, correo text, nombre text, rol public.rol_negocio, soy_yo boolean)
language plpgsql stable security definer set search_path = ''
as $$
begin
    if coalesce(privado.rol_en(p_negocio)::text, '') not in ('propietario', 'administrador') then
        raise exception 'Solo el propietario o un administrador ven los miembros' using errcode = '42501';
    end if;
    return query
        select m.usuario_id, lower(u.email)::text,
               coalesce(u.raw_user_meta_data ->> 'full_name', u.raw_user_meta_data ->> 'name', '')::text,
               m.rol, m.usuario_id = auth.uid()
        from public.miembros m join auth.users u on u.id = m.usuario_id
        where m.negocio_id = p_negocio
        order by m.rol, lower(u.email);
end
$$;

-- Negocios de la persona que inició sesión, con su rol en cada uno
create function public.mis_negocios()
returns table (negocio_id uuid, nombre text, rol public.rol_negocio)
language sql stable security definer set search_path = ''
as $$
    select n.id, n.nombre, m.rol
    from public.miembros m join public.negocios n on n.id = m.negocio_id
    where m.usuario_id = (select auth.uid()) and n.deleted_at is null
    order by n.nombre
$$;

revoke all on function privado.puede_invitar(uuid, public.rol_negocio), privado.huella_codigo(text) from public;
revoke all on function public.invitar(uuid, text, public.rol_negocio), public.aceptar_invitacion(text),
    public.revocar_invitacion(uuid), public.invitaciones_pendientes(uuid), public.miembros_del_negocio(uuid),
    public.mis_negocios() from public, anon;
grant execute on function public.invitar(uuid, text, public.rol_negocio), public.aceptar_invitacion(text),
    public.revocar_invitacion(uuid), public.invitaciones_pendientes(uuid), public.miembros_del_negocio(uuid),
    public.mis_negocios() to authenticated;
