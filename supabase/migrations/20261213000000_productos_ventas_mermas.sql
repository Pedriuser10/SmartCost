-- =============================================================================
-- SmartCost: productos de reventa, compras, mermas, boletas de venta y confirmación
-- de unidades (etapa S1 de la sincronización, 2026-12-13).
--
-- Pone al día el servidor con lo que la app ya hace en sus JSON (etapas 2–11), para que
-- la sincronización (S4) tenga dónde guardar cada dato:
--   productos.json                  → public.productos (+ conteos_productos)
--   compras.json                    → public.compras_productos
--   mermas.json                     → public.mermas
--   ventas.json                     → public.boletas y public.boleta_lineas
--   confirmaciones_unidades.json    → public.confirmaciones_unidades
--
-- Reglas: las mismas de los módulos de la app (models/productos.py, compras.py, mermas.py,
-- ventas.py, services/inventario_productos.py, perdidas.py, ventas.py y permisos.py).
--   * Stock y costos de los productos los calcula SOLO el servidor (8.14, propuesta 3:
--     el servidor es la autoridad y aplica los movimientos en el orden en que llegan).
--     Mismo redondeo que la app: Decimal.quantize, «mitad al par» (privado.redondear_par).
--   * Compras y boletas no se editan: se anulan (quedan en el historial).
--   * Las mermas se corrigen (cantidad, motivo, fecha y nota) y se eliminan (lógicamente).
--   * Un movimiento sobre un producto ya eliminado se acepta pero no mueve su stock, igual
--     que la app: así una venta hecha sin conexión no se pierde porque otro teléfono borró
--     el producto.
--   * Permisos (permisos.py): ver costos, crear y modificar → propietario, administrador y
--     editor; eliminar y anular → propietario y administrador; vender → propietario y
--     administrador. El lector ve los productos (precio y stock), pero no las compras, las
--     mermas ni las ventas, que llevan costos.
--
-- No cambia: la fórmula D5, el escandallo, el cálculo de rentabilidad, la confirmación de
-- unidades de la app ni las tablas existentes (public.ventas, la venta directa de insumos
-- de 20261127000000, queda como estaba y la app no la usa).
--
-- Reversión: supabase/rollback/20261213000000_productos_ventas_mermas.down.sql
-- Esta migración no contiene datos de usuarios ni claves.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Ayudas
-- -----------------------------------------------------------------------------

-- Redondeo «mitad al par» (ROUND_HALF_EVEN), el de Decimal.quantize y round() en la app.
-- round() de Postgres redondea la mitad hacia afuera: 0,00005 → 0,0001 en vez de 0,0000.
create function privado.redondear_par(p numeric, p_decimales integer)
returns numeric
language sql immutable strict set search_path = ''
as $$
    select round(case
        when abs(p * power(10::numeric, p_decimales) - trunc(p * power(10::numeric, p_decimales))) = 0.5
        then (trunc(p * power(10::numeric, p_decimales))
              + case when mod(trunc(p * power(10::numeric, p_decimales)), 2) = 0 then 0 else sign(p) end)
             / power(10::numeric, p_decimales)
        else round(p, p_decimales)
    end, p_decimales)
$$;

-- Las funciones del servidor marcan sus propios cambios de stock y costos, para no subir la
-- versión del producto (no son ediciones del usuario: no deben provocar conflictos).
create function privado.interno(p_activo boolean)
returns void
language sql volatile set search_path = ''
as $$
    select set_config('smartcost.interno', case when p_activo then 'on' else 'off' end, true)
$$;

create function privado.es_interno()
returns boolean
language sql stable set search_path = ''
as $$
    select coalesce(current_setting('smartcost.interno', true), '') = 'on'
$$;

create function privado.puede_eliminar(p_negocio uuid)
returns boolean
language sql stable security definer set search_path = ''
as $$
    select coalesce(privado.rol_en(p_negocio) in ('propietario', 'administrador'), false)
$$;

revoke all on function privado.redondear_par(numeric, integer), privado.interno(boolean),
    privado.es_interno(), privado.puede_eliminar(uuid) from public;
grant execute on function privado.redondear_par(numeric, integer), privado.es_interno(),
    privado.puede_eliminar(uuid) to authenticated;

-- -----------------------------------------------------------------------------
-- Productos de reventa (models/productos.py)
-- -----------------------------------------------------------------------------

create table public.productos (
    id               uuid primary key default gen_random_uuid(),   -- el cliente envía su UUID
    negocio_id       uuid not null references public.negocios (id) on delete restrict,
    nombre           text not null check (btrim(nombre) <> '' and char_length(nombre) <= 80),
    categoria        text not null default '' check (char_length(categoria) <= 80),
    unidad_venta     text not null default 'unidad'
                     check (btrim(unidad_venta) <> '' and char_length(unidad_venta) <= 80),
    precio_venta     numeric(18, 6) not null default 0 check (precio_venta >= 0),   -- con IVA
    costo            numeric(18, 6) not null default 0 check (costo >= 0),          -- neto: de reposición
    -- De qué compra viene el costo; si el usuario cambia el costo a mano, se borran
    costo_fecha      date,
    costo_compra_id  uuid,
    costo_promedio   numeric(18, 6) check (costo_promedio >= 0),   -- NULL: aún sin compras
    stock            numeric(18, 6),                               -- NULL: sin conteo; puede ser negativo
    stock_minimo     numeric(18, 6) check (stock_minimo >= 0),
    imagen           text check (imagen is null or (
                         char_length(imagen) between 1 and 200 and imagen !~ '[/\\]'
                         and imagen not in ('.', '..'))),   -- el texto de Postgres no admite \0
    codigo_barra     text check (codigo_barra is null or codigo_barra ~ '^[[:alnum:]._-]{1,64}$'),
    -- Sincronización
    version          integer not null default 1,
    sync_seq         bigint not null default 0,
    ultima_op        uuid,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    created_by       uuid,
    updated_by       uuid,
    deleted_at       timestamptz,
    unique (negocio_id, id)
);
-- Nombre y código de barras no se repiten entre los productos vigentes de un negocio
create unique index productos_nombre_uq on public.productos (negocio_id, lower(nombre))
    where deleted_at is null;
create unique index productos_codigo_uq on public.productos (negocio_id, codigo_barra)
    where deleted_at is null and codigo_barra is not null;
create index productos_sync_idx on public.productos (negocio_id, sync_seq);

create function privado.antes_de_escribir_producto()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if tg_op = 'INSERT' then
        new.version         := 1;
        new.created_at      := now();
        new.created_by      := auth.uid();
        new.deleted_at      := null;
        -- Un producto nuevo no trae compras: su costo es el de la ficha
        new.costo_fecha     := null;
        new.costo_compra_id := null;
        new.costo_promedio  := null;
    else
        if new.id <> old.id or new.negocio_id <> old.negocio_id then
            raise exception 'No se puede cambiar el id ni el negocio' using errcode = '42501';
        end if;
        if old.deleted_at is not null then
            raise exception 'El registro está eliminado' using errcode = '42501';
        end if;
        if not privado.es_interno() then
            -- Edición del usuario: sube la versión (detección de conflictos, D7.2)
            if new.deleted_at is not null and auth.uid() is not null then
                if not privado.puede_eliminar(new.negocio_id) then
                    raise exception 'Tu rol no permite eliminar este registro' using errcode = '42501';
                end if;
                new.deleted_at := now();
            end if;
            -- Costo cambiado a mano: ya no viene de una compra (productos.actualizar)
            if new.costo is distinct from old.costo then
                new.costo_fecha     := null;
                new.costo_compra_id := null;
            end if;
            new.version := old.version + 1;
        else
            new.version := old.version;
        end if;
        new.created_at := old.created_at;
        new.created_by := old.created_by;
    end if;
    new.updated_at := now();
    if not privado.es_interno() then
        new.updated_by := auth.uid();
    end if;
    new.sync_seq := nextval('public.sync_seq');
    return new;
end
$$;

create trigger antes_de_escribir before insert or update on public.productos
    for each row execute function privado.antes_de_escribir_producto();

-- Bloquea el producto (SELECT … FOR UPDATE). NULL si no existe o está eliminado: en ese
-- caso el movimiento se guarda igual pero no mueve stock (como la app).
create function privado.bloquear_producto(p_producto uuid)
returns public.productos
language plpgsql security definer set search_path = ''
as $$
declare
    v public.productos;
begin
    select * into v from public.productos where id = p_producto for update;
    if not found or v.deleted_at is not null then
        return null;
    end if;
    return v;
end
$$;

-- productos.mover_stock: suma (o resta) al stock contado; sin conteo (NULL) no cambia.
create function privado.mover_stock(p_producto uuid, p_delta numeric)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
    v public.productos;
begin
    if p_delta = 0 then
        return;
    end if;
    v := privado.bloquear_producto(p_producto);
    if v.id is null or v.stock is null then
        return;
    end if;
    perform privado.interno(true);
    update public.productos set stock = privado.redondear_par(v.stock + p_delta, 4) where id = p_producto;
    perform privado.interno(false);
end
$$;

-- Conteo manual del stock (el campo «stock» de la ficha). Inmutable: cada conteo queda en
-- el historial y fija el stock en el orden en que llega al servidor.
create table public.conteos_productos (
    id           uuid primary key default gen_random_uuid(),   -- UUID del cliente: idempotencia
    negocio_id   uuid not null,
    producto_id  uuid not null,
    stock        numeric(18, 6) check (stock >= 0),            -- NULL: vuelve a «sin conteo»
    contado_en   timestamptz not null default now(),
    sync_seq     bigint not null default 0,
    ultima_op    uuid,
    created_at   timestamptz not null default now(),
    created_by   uuid,
    foreign key (negocio_id, producto_id) references public.productos (negocio_id, id) on delete restrict
);
create index conteos_producto_idx on public.conteos_productos (producto_id, contado_en);
create index conteos_sync_idx on public.conteos_productos (negocio_id, sync_seq);

create function privado.aplicar_conteo()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
    v public.productos;
begin
    new.created_at := now();
    new.created_by := auth.uid();
    new.sync_seq   := nextval('public.sync_seq');
    if new.contado_en > now() + interval '1 day' then
        raise exception 'La fecha del conteo está en el futuro' using errcode = '22007';
    end if;
    v := privado.bloquear_producto(new.producto_id);
    if v.id is not null then
        perform privado.interno(true);
        update public.productos set stock = new.stock where id = new.producto_id;
        perform privado.interno(false);
    end if;
    return new;
end
$$;

create trigger aplicar_conteo before insert on public.conteos_productos
    for each row execute function privado.aplicar_conteo();

-- -----------------------------------------------------------------------------
-- Compras de productos (models/compras.py y services/inventario_productos.py)
-- -----------------------------------------------------------------------------

create table public.compras_productos (
    id              uuid primary key default gen_random_uuid(),   -- UUID del cliente: idempotencia
    negocio_id      uuid not null,
    producto_id     uuid not null,
    nombre          text not null default '',          -- copia del día (la pone el servidor)
    unidad          text not null default 'unidad',
    cantidad        numeric(18, 6) not null check (cantidad > 0),
    costo_total     numeric(18, 2) not null check (costo_total >= 0),
    costo_unitario  numeric(18, 4) generated always as
                    (privado.redondear_par(costo_total / nullif(cantidad, 0), 4)) stored,
    fecha           date not null default current_date,
    proveedor       text not null default '' check (char_length(proveedor) <= 80),
    nota            text not null default '' check (char_length(nota) <= 200),
    -- Lo que la compra cambió, para deshacerlo al anularla (los pone el servidor)
    anterior        jsonb,
    cambia_costo    boolean not null default false,
    usuario         text,                              -- nombre visible de quien la registró
    anulada_en      timestamptz,
    anulada_por     uuid,
    sync_seq        bigint not null default 0,
    ultima_op       uuid,
    created_at      timestamptz not null default now(),
    created_by      uuid,
    unique (negocio_id, id),
    foreign key (negocio_id, producto_id) references public.productos (negocio_id, id) on delete restrict
);
create index compras_productos_idx on public.compras_productos (producto_id, fecha);
create index compras_productos_sync_idx on public.compras_productos (negocio_id, sync_seq);

-- BEFORE INSERT: aplica productos.efecto_compra.
--   stock nuevo     = cantidad si no había conteo; si no, stock + cantidad
--   costo promedio  = costo unitario si el stock previo era NULL, 0 o negativo; si no,
--                     (promedio × stock + unitario × cantidad) / (stock + cantidad)
--   costo (reposición), su fecha y su compra: solo si la compra no es más antigua que el costo vigente
create function privado.aplicar_compra_producto()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
    v          public.productos;
    v_unitario numeric;
    v_previo   numeric;
    v_promedio numeric;
begin
    new.created_at  := now();
    new.created_by  := auth.uid();
    new.sync_seq    := nextval('public.sync_seq');
    new.anulada_en  := null;
    new.anulada_por := null;
    new.anterior    := null;
    new.cambia_costo := false;
    if new.cantidad is null or new.cantidad <= 0 then
        raise exception 'La cantidad comprada debe ser mayor que cero' using errcode = '23514';
    end if;
    v_unitario := privado.redondear_par(new.costo_total / new.cantidad, 4);
    if new.fecha > current_date + 1 then
        raise exception 'La fecha de compra no puede ser posterior a hoy' using errcode = '22007';
    end if;
    v := privado.bloquear_producto(new.producto_id);
    if v.id is null then
        return new;                   -- producto eliminado: queda la compra, sin efecto
    end if;
    new.nombre := v.nombre;
    new.unidad := v.unidad_venta;
    new.anterior := jsonb_build_object(
        'costo', v.costo, 'costo_fecha', v.costo_fecha, 'costo_compra_id', v.costo_compra_id,
        'costo_promedio', v.costo_promedio, 'stock', v.stock);
    v_previo := coalesce(v.stock, 0);
    if v.stock is null or v_previo <= 0 then
        v_promedio := v_unitario;
    else
        v_promedio := (coalesce(v.costo_promedio, v.costo) * v_previo + v_unitario * new.cantidad)
                      / (v_previo + new.cantidad);
    end if;
    new.cambia_costo := v.costo_fecha is null or new.fecha >= v.costo_fecha;
    perform privado.interno(true);
    update public.productos set
        stock           = privado.redondear_par(case when v.stock is null then new.cantidad
                                                     else v_previo + new.cantidad end, 4),
        costo_promedio  = privado.redondear_par(v_promedio, 4),
        costo           = case when new.cambia_costo then v_unitario else costo end,
        costo_fecha     = case when new.cambia_costo then new.fecha else costo_fecha end,
        costo_compra_id = case when new.cambia_costo then new.id else costo_compra_id end
    where id = new.producto_id;
    perform privado.interno(false);
    return new;
end
$$;

create trigger aplicar_compra before insert on public.compras_productos
    for each row execute function privado.aplicar_compra_producto();

-- La anulación (única modificación posible) también avanza sync_seq.
create function privado.antes_de_anular()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if not privado.es_interno() then
        raise exception 'Use la función de anular' using errcode = '42501';
    end if;
    new.sync_seq := nextval('public.sync_seq');
    return new;
end
$$;

create trigger antes_de_anular before update on public.compras_productos
    for each row execute function privado.antes_de_anular();

-- Anular una compra (inventario_productos.anular_compra): solo propietario y administrador.
-- Idempotente: si ya estaba anulada, la devuelve tal cual (un reintento de la cola).
create function public.anular_compra_producto(p_compra uuid)
returns public.compras_productos
language plpgsql security definer set search_path = ''
as $$
declare
    c          public.compras_productos;
    previa     public.compras_productos;
    v          public.productos;
    v_nuevo    numeric;
    v_promedio numeric;
    v_destino  jsonb;
    v_vistos   uuid[];
    v_ant      jsonb;
begin
    select * into c from public.compras_productos where id = p_compra for update;
    if not found or privado.rol_en(c.negocio_id) is null then
        raise exception 'La compra no existe' using errcode = '23503';
    end if;
    if not privado.puede_eliminar(c.negocio_id) then
        raise exception 'Solo el propietario o un administrador anulan compras' using errcode = '42501';
    end if;
    if c.anulada_en is not null then
        return c;
    end if;
    perform privado.interno(true);
    update public.compras_productos set anulada_en = now(), anulada_por = auth.uid()
    where id = p_compra returning * into c;

    v := privado.bloquear_producto(c.producto_id);
    v_ant := c.anterior;
    if v.id is not null and v_ant is not null then
        -- Stock y promedio (efecto_anulacion)
        if v.stock is not null then
            v_nuevo := v.stock - c.cantidad;
            if v_nuevo > 0 and v.stock > 0 then
                v_promedio := (coalesce(v.costo_promedio, v.costo) * v.stock - c.costo_unitario * c.cantidad) / v_nuevo;
                v_promedio := case when v_promedio >= 0 then privado.redondear_par(v_promedio, 4)
                                   else (v_ant ->> 'costo_promedio')::numeric end;
            else
                v_promedio := (v_ant ->> 'costo_promedio')::numeric;
            end if;
            update public.productos set
                costo_promedio = v_promedio,
                -- si el conteo empezó con esta compra y nada más lo movió, vuelve a «sin conteo»
                stock = case when v_ant -> 'stock' = 'null'::jsonb and v_nuevo = 0 then null
                             else privado.redondear_par(v_nuevo, 4) end
            where id = v.id;
        end if;
        -- Costo: si venía de esta compra, vuelve al anterior; si ese venía de otra compra ya
        -- anulada, sigue hacia atrás hasta uno vigente o uno puesto a mano
        if v.costo_compra_id = c.id then
            v_destino := v_ant;
            v_vistos := array[c.id];
            while (v_destino ->> 'costo_compra_id') is not null
                  and not ((v_destino ->> 'costo_compra_id')::uuid = any (v_vistos)) loop
                select * into previa from public.compras_productos
                where id = (v_destino ->> 'costo_compra_id')::uuid;
                exit when not found or previa.anulada_en is null;
                v_vistos := v_vistos || previa.id;
                v_destino := previa.anterior;
            end loop;
            update public.productos set
                costo           = coalesce((v_destino ->> 'costo')::numeric, 0),
                costo_fecha     = (v_destino ->> 'costo_fecha')::date,
                costo_compra_id = (v_destino ->> 'costo_compra_id')::uuid
            where id = v.id;
        end if;
    end if;
    perform privado.interno(false);
    return c;
end
$$;

-- -----------------------------------------------------------------------------
-- Mermas y pérdidas (models/mermas.py y services/perdidas.py)
-- -----------------------------------------------------------------------------

create table public.mermas (
    id               uuid primary key default gen_random_uuid(),
    negocio_id       uuid not null references public.negocios (id) on delete restrict,
    tipo             text not null check (tipo in ('producto', 'preparado', 'ingrediente')),
    producto_id      uuid,
    plato_id         uuid,
    insumo_id        uuid,
    nombre           text not null default '',     -- copia del día
    unidad           text not null default '',
    cantidad         numeric(18, 6) not null check (cantidad > 0),
    motivo           text not null check (motivo in ('vencido', 'roto', 'devuelto', 'consumo', 'faltante', 'otro')),
    nota             text not null default '' check (char_length(nota) <= 200),
    costo_unitario   numeric(18, 4) not null check (costo_unitario >= 0),   -- copia del costo del día
    costo_total      numeric(18, 2) generated always as
                     (privado.redondear_par(costo_unitario * cantidad, 2)) stored,
    aproximado       boolean not null default false,
    descuenta_stock  boolean not null default false,
    fecha            date not null default current_date,
    -- Sincronización
    version          integer not null default 1,
    sync_seq         bigint not null default 0,
    ultima_op        uuid,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    created_by       uuid,
    updated_by       uuid,
    deleted_at       timestamptz,
    -- Exactamente un ítem, el del tipo; solo la pérdida de un producto descuenta stock
    check ((tipo = 'producto')    = (producto_id is not null)),
    check ((tipo = 'preparado')   = (plato_id is not null)),
    check ((tipo = 'ingrediente') = (insumo_id is not null)),
    check (not descuenta_stock or tipo = 'producto'),
    foreign key (negocio_id, producto_id) references public.productos (negocio_id, id) on delete restrict,
    foreign key (negocio_id, plato_id)    references public.platos    (negocio_id, id) on delete restrict,
    foreign key (negocio_id, insumo_id)   references public.insumos   (negocio_id, id) on delete restrict
);
create index mermas_fecha_idx on public.mermas (negocio_id, fecha);
create index mermas_sync_idx on public.mermas (negocio_id, sync_seq);

create function privado.antes_de_escribir_merma()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if new.fecha > current_date + 1 then
        raise exception 'La fecha no puede ser posterior a hoy' using errcode = '22007';
    end if;
    if tg_op = 'INSERT' then
        new.version    := 1;
        new.created_at := now();
        new.created_by := auth.uid();
        new.deleted_at := null;
    else
        if new.id <> old.id or new.negocio_id <> old.negocio_id then
            raise exception 'No se puede cambiar el id ni el negocio' using errcode = '42501';
        end if;
        if old.deleted_at is not null then
            raise exception 'El registro está eliminado' using errcode = '42501';
        end if;
        if new.deleted_at is not null then
            if not privado.puede_eliminar(new.negocio_id) then
                raise exception 'Tu rol no permite eliminar este registro' using errcode = '42501';
            end if;
            new.deleted_at := now();
        end if;
        new.version    := old.version + 1;
        new.created_at := old.created_at;
        new.created_by := old.created_by;
    end if;
    new.updated_at := now();
    new.updated_by := auth.uid();
    new.sync_seq   := nextval('public.sync_seq');
    return new;
end
$$;

create trigger antes_de_escribir before insert or update on public.mermas
    for each row execute function privado.antes_de_escribir_merma();

-- AFTER: la pérdida de un producto descuenta su stock; corregirla ajusta la diferencia y
-- eliminarla lo devuelve (perdidas.registrar, corregir y eliminar).
create function privado.mover_stock_merma()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if not new.descuenta_stock then
        return null;
    end if;
    if tg_op = 'INSERT' then
        perform privado.mover_stock(new.producto_id, -new.cantidad);
    elsif new.deleted_at is not null then
        perform privado.mover_stock(new.producto_id, old.cantidad);
    else
        perform privado.mover_stock(new.producto_id, old.cantidad - new.cantidad);
    end if;
    return null;
end
$$;

create trigger mover_stock after insert or update on public.mermas
    for each row execute function privado.mover_stock_merma();

-- -----------------------------------------------------------------------------
-- Boletas de venta (models/ventas.py y services/ventas.py)
-- -----------------------------------------------------------------------------

create table public.boletas (
    id           uuid primary key,                      -- UUID del cliente: idempotencia
    negocio_id   uuid not null references public.negocios (id) on delete restrict,
    fecha        date not null,
    hora         text not null check (hora ~ '^[0-2][0-9]:[0-5][0-9]$'),
    subtotal     numeric(18, 2) not null,               -- suma de las líneas, con IVA
    descuento    numeric(18, 2) not null default 0 check (descuento >= 0),
    total        numeric(18, 2) not null,               -- cobrado, con IVA
    neto         numeric(18, 2) not null,
    iva          numeric(18, 2) not null,
    costo        numeric(18, 2) not null,
    utilidad     numeric(18, 2) not null,
    aproximado   boolean not null default false,
    medio_pago   text not null check (medio_pago in ('efectivo', 'transferencia', 'tarjeta')),
    recibido     numeric(18, 2) check (recibido >= 0),
    vuelto       numeric(18, 2),
    nota         text not null default '' check (char_length(nota) <= 200),
    usuario      text,                                  -- nombre visible de quien vendió
    anulada_en   timestamptz,
    anulada_por  uuid,
    sync_seq     bigint not null default 0,
    ultima_op    uuid,
    created_at   timestamptz not null default now(),
    created_by   uuid,
    unique (negocio_id, id),
    check (descuento <= subtotal and total = subtotal - descuento),
    check (medio_pago = 'efectivo' or recibido is null),
    check (recibido is null or (recibido >= total and vuelto = recibido - total))
);
create index boletas_fecha_idx on public.boletas (negocio_id, fecha);
create index boletas_sync_idx on public.boletas (negocio_id, sync_seq);

create table public.boleta_lineas (
    id               uuid primary key default gen_random_uuid(),
    negocio_id       uuid not null,
    boleta_id        uuid not null,
    orden            smallint not null check (orden between 1 and 50),
    tipo             text not null check (tipo in ('producto', 'preparado')),
    producto_id      uuid,
    plato_id         uuid,
    nombre           text not null default '',
    unidad           text not null default '',
    cantidad         numeric(18, 6) not null check (cantidad > 0),
    precio_unitario  numeric(18, 4) not null check (precio_unitario >= 0),   -- con IVA
    total            numeric(18, 2) not null,
    costo_unitario   numeric(18, 4) not null check (costo_unitario >= 0),    -- neto
    costo_total      numeric(18, 2) not null,
    aproximado       boolean not null default false,
    descuenta_stock  boolean not null default false,
    unique (boleta_id, orden),
    check ((tipo = 'producto') = (producto_id is not null)),
    check ((tipo = 'preparado') = (plato_id is not null)),
    check (descuenta_stock = (tipo = 'producto')),
    foreign key (negocio_id, boleta_id)   references public.boletas   (negocio_id, id) on delete restrict,
    foreign key (negocio_id, producto_id) references public.productos (negocio_id, id) on delete restrict,
    foreign key (negocio_id, plato_id)    references public.platos    (negocio_id, id) on delete restrict
);
create index boleta_lineas_boleta_idx on public.boleta_lineas (boleta_id);

create trigger antes_de_anular before update on public.boletas
    for each row execute function privado.antes_de_anular();

-- Registrar una venta (ventas.registrar + ventas.crear): solo propietario y administrador.
-- El cliente manda las líneas con su precio y su costo unitario del día; los totales los
-- calcula el servidor igual que la app. Idempotente por p_venta->>'id'.
--   p_venta = {id, negocio_id, fecha, hora, nota, usuario, medio_pago, descuento, recibido,
--              lineas: [{tipo, item_id, nombre, unidad, cantidad, precio_unitario,
--                        costo_unitario, aproximado}]}
create function public.registrar_venta(p_venta jsonb)
returns public.boletas
language plpgsql security definer set search_path = ''
as $$
declare
    b          public.boletas;
    v_negocio  uuid := (p_venta ->> 'negocio_id')::uuid;
    v_id       uuid := (p_venta ->> 'id')::uuid;
    v_iva      numeric;
    v_lineas   jsonb := p_venta -> 'lineas';
    l          jsonb;
    i          integer := 0;
    v_cant     numeric;
    v_precio   numeric;
    v_costo_u  numeric;
    v_sub      numeric := 0;
    v_costo    numeric := 0;
    v_aprox    boolean := false;
    v_desc     numeric := coalesce(nullif(p_venta ->> 'descuento', '')::numeric, 0);
    v_rec      numeric := nullif(p_venta ->> 'recibido', '')::numeric;
    v_total    numeric;
    v_neto     numeric;
    v_medio    text := coalesce(p_venta ->> 'medio_pago', 'efectivo');
begin
    if v_id is null or v_negocio is null then
        raise exception 'Faltan el id o el negocio de la venta' using errcode = '22023';
    end if;
    select * into b from public.boletas where id = v_id;
    if found then
        if privado.rol_en(b.negocio_id) is null then
            raise exception 'La venta no existe' using errcode = '23503';
        end if;
        return b;                                   -- reintento: ya estaba registrada
    end if;
    if coalesce(privado.rol_en(v_negocio)::text, '') not in ('propietario', 'administrador') then
        raise exception 'Solo el propietario o un administrador registran ventas' using errcode = '42501';
    end if;
    if jsonb_typeof(v_lineas) is distinct from 'array' or jsonb_array_length(v_lineas) = 0 then
        raise exception 'Agrega al menos un producto o preparado' using errcode = '22023';
    end if;
    if jsonb_array_length(v_lineas) > 50 then
        raise exception 'Una venta puede tener hasta 50 líneas' using errcode = '22023';
    end if;
    if (p_venta ->> 'fecha')::date > current_date + 1 then
        raise exception 'La fecha no puede ser posterior a hoy' using errcode = '22007';
    end if;
    if v_medio not in ('efectivo', 'transferencia', 'tarjeta') then
        raise exception 'Medio de pago desconocido' using errcode = '22023';
    end if;
    select n.tasa_iva into v_iva from public.negocios n where n.id = v_negocio;

    -- Totales (ventas.linea y ventas.crear): precio y costo a 4 decimales, montos a 2
    for l in select * from jsonb_array_elements(v_lineas) loop
        v_cant := (l ->> 'cantidad')::numeric;
        v_precio := privado.redondear_par((l ->> 'precio_unitario')::numeric, 4);
        v_costo_u := privado.redondear_par((l ->> 'costo_unitario')::numeric, 4);
        if v_cant is null or v_cant <= 0 then
            raise exception 'La cantidad debe ser mayor que cero' using errcode = '22023';
        end if;
        v_sub := v_sub + privado.redondear_par(v_precio * v_cant, 2);
        v_costo := v_costo + privado.redondear_par(v_costo_u * v_cant, 2);
        v_aprox := v_aprox or coalesce((l ->> 'aproximado')::boolean, false);
    end loop;
    v_desc := privado.redondear_par(v_desc, 2);
    if v_desc > v_sub then
        raise exception 'El descuento no puede ser mayor que el total' using errcode = '22023';
    end if;
    v_total := v_sub - v_desc;
    if v_medio <> 'efectivo' then
        v_rec := null;
    elsif v_rec is not null then
        v_rec := privado.redondear_par(v_rec, 2);
        if v_rec < v_total then
            raise exception 'Lo recibido no alcanza para pagar el total' using errcode = '22023';
        end if;
    end if;
    v_neto := privado.redondear_par(v_total / (1 + v_iva), 2);

    insert into public.boletas (id, negocio_id, fecha, hora, subtotal, descuento, total, neto, iva, costo,
                                utilidad, aproximado, medio_pago, recibido, vuelto, nota, usuario, ultima_op,
                                sync_seq, created_by)
    values (v_id, v_negocio, (p_venta ->> 'fecha')::date, p_venta ->> 'hora', v_sub, v_desc, v_total, v_neto,
            v_total - v_neto, v_costo, v_neto - v_costo, v_aprox, v_medio, v_rec,
            case when v_rec is null then null else v_rec - v_total end,
            coalesce(p_venta ->> 'nota', ''), p_venta ->> 'usuario', (p_venta ->> 'ultima_op')::uuid,
            nextval('public.sync_seq'), auth.uid())
    returning * into b;

    for l in select * from jsonb_array_elements(v_lineas) loop
        i := i + 1;
        v_cant := (l ->> 'cantidad')::numeric;
        v_precio := privado.redondear_par((l ->> 'precio_unitario')::numeric, 4);
        v_costo_u := privado.redondear_par((l ->> 'costo_unitario')::numeric, 4);
        insert into public.boleta_lineas (negocio_id, boleta_id, orden, tipo, producto_id, plato_id, nombre,
                                          unidad, cantidad, precio_unitario, total, costo_unitario, costo_total,
                                          aproximado, descuenta_stock)
        values (v_negocio, v_id, i, l ->> 'tipo',
                case when l ->> 'tipo' = 'producto' then (l ->> 'item_id')::uuid end,
                case when l ->> 'tipo' = 'preparado' then (l ->> 'item_id')::uuid end,
                coalesce(l ->> 'nombre', ''), coalesce(l ->> 'unidad', ''), v_cant, v_precio,
                privado.redondear_par(v_precio * v_cant, 2), v_costo_u, privado.redondear_par(v_costo_u * v_cant, 2),
                coalesce((l ->> 'aproximado')::boolean, false), l ->> 'tipo' = 'producto');
        if l ->> 'tipo' = 'producto' then
            perform privado.mover_stock((l ->> 'item_id')::uuid, -v_cant);
        end if;
    end loop;
    return b;
end
$$;

-- Anular una venta (ventas.anular): devuelve el stock. Idempotente.
create function public.anular_venta(p_boleta uuid)
returns public.boletas
language plpgsql security definer set search_path = ''
as $$
declare
    b public.boletas;
    l public.boleta_lineas;
begin
    select * into b from public.boletas where id = p_boleta for update;
    if not found or privado.rol_en(b.negocio_id) is null then
        raise exception 'La venta no existe' using errcode = '23503';
    end if;
    if coalesce(privado.rol_en(b.negocio_id)::text, '') not in ('propietario', 'administrador') then
        raise exception 'Solo el propietario o un administrador anulan ventas' using errcode = '42501';
    end if;
    if b.anulada_en is not null then
        return b;
    end if;
    perform privado.interno(true);
    update public.boletas set anulada_en = now(), anulada_por = auth.uid() where id = p_boleta returning * into b;
    perform privado.interno(false);
    for l in select * from public.boleta_lineas where boleta_id = p_boleta and descuenta_stock order by orden loop
        perform privado.mover_stock(l.producto_id, l.cantidad);
    end loop;
    return b;
end
$$;

-- -----------------------------------------------------------------------------
-- Confirmación de unidades (models/confirmaciones.py): una por insumo
-- -----------------------------------------------------------------------------

create table public.confirmaciones_unidades (
    insumo_id              uuid primary key,
    negocio_id             uuid not null,
    confirmada             boolean not null default true,   -- false: el usuario la quitó
    nombre                 text not null,                   -- datos del insumo al confirmar
    unidad_original        text not null default '',
    precio_al_confirmar    numeric(18, 6) not null check (precio_al_confirmar >= 0),
    unidad_base            text not null check (unidad_base in ('g', 'ml', 'unidad', 'm')),
    contenido              numeric(18, 6) not null check (contenido > 0),
    unidad_contenido       text not null,
    unidad_receta          text not null,
    costo_por_unidad_base  numeric(18, 6) not null check (costo_por_unidad_base >= 0),
    huella                 text not null,
    confirmado_en          timestamptz not null default now(),
    -- Sincronización
    version                integer not null default 1,
    sync_seq               bigint not null default 0,
    ultima_op              uuid,
    created_at             timestamptz not null default now(),
    updated_at             timestamptz not null default now(),
    created_by             uuid,
    updated_by             uuid,
    foreign key (negocio_id, insumo_id) references public.insumos (negocio_id, id) on delete restrict
);
create index confirmaciones_sync_idx on public.confirmaciones_unidades (negocio_id, sync_seq);

create function privado.antes_de_escribir_confirmacion()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
    if tg_op = 'INSERT' then
        new.version    := 1;
        new.created_at := now();
        new.created_by := auth.uid();
    else
        if new.insumo_id <> old.insumo_id or new.negocio_id <> old.negocio_id then
            raise exception 'No se puede cambiar el insumo ni el negocio' using errcode = '42501';
        end if;
        new.version    := old.version + 1;
        new.created_at := old.created_at;
        new.created_by := old.created_by;
    end if;
    new.updated_at := now();
    new.updated_by := auth.uid();
    new.sync_seq   := nextval('public.sync_seq');
    return new;
end
$$;

create trigger antes_de_escribir before insert or update on public.confirmaciones_unidades
    for each row execute function privado.antes_de_escribir_confirmacion();

-- Las funciones de trigger e internas no se llaman directamente
revoke all on function privado.antes_de_escribir_producto(), privado.bloquear_producto(uuid),
    privado.mover_stock(uuid, numeric), privado.aplicar_conteo(), privado.aplicar_compra_producto(),
    privado.antes_de_anular(), privado.antes_de_escribir_merma(), privado.mover_stock_merma(),
    privado.antes_de_escribir_confirmacion() from public;

revoke all on function public.anular_compra_producto(uuid), public.registrar_venta(jsonb),
    public.anular_venta(uuid) from public, anon;
grant execute on function public.anular_compra_producto(uuid), public.registrar_venta(jsonb),
    public.anular_venta(uuid) to authenticated;

-- -----------------------------------------------------------------------------
-- Permisos de tabla y RLS
-- -----------------------------------------------------------------------------

-- Igual que en el esquema inicial: se quita todo y se concede por columna. El cliente
-- nunca escribe versión, fechas del servidor, autoría, sync_seq, stock calculado ni costos
-- de compras. Nadie borra filas físicamente.
revoke all on public.productos, public.conteos_productos, public.compras_productos, public.mermas,
    public.boletas, public.boleta_lineas, public.confirmaciones_unidades from anon, authenticated;

grant select on public.productos, public.conteos_productos, public.compras_productos, public.mermas,
    public.boletas, public.boleta_lineas, public.confirmaciones_unidades to authenticated;

grant insert (id, negocio_id, nombre, categoria, unidad_venta, precio_venta, costo, stock, stock_minimo,
              imagen, codigo_barra, ultima_op) on public.productos to authenticated;
grant update (nombre, categoria, unidad_venta, precio_venta, costo, stock_minimo, imagen, codigo_barra,
              deleted_at, ultima_op) on public.productos to authenticated;
grant insert (id, negocio_id, producto_id, stock, contado_en, ultima_op)
    on public.conteos_productos to authenticated;
grant insert (id, negocio_id, producto_id, cantidad, costo_total, fecha, proveedor, nota, usuario, ultima_op)
    on public.compras_productos to authenticated;
grant insert (id, negocio_id, tipo, producto_id, plato_id, insumo_id, nombre, unidad, cantidad, motivo, nota,
              costo_unitario, aproximado, descuenta_stock, fecha, ultima_op) on public.mermas to authenticated;
grant update (cantidad, motivo, nota, fecha, deleted_at, ultima_op) on public.mermas to authenticated;
grant insert (insumo_id, negocio_id, confirmada, nombre, unidad_original, precio_al_confirmar, unidad_base,
              contenido, unidad_contenido, unidad_receta, costo_por_unidad_base, huella, confirmado_en, ultima_op)
    on public.confirmaciones_unidades to authenticated;
grant update (confirmada, nombre, unidad_original, precio_al_confirmar, unidad_base, contenido,
              unidad_contenido, unidad_receta, costo_por_unidad_base, huella, confirmado_en, ultima_op)
    on public.confirmaciones_unidades to authenticated;
-- boletas y boleta_lineas: solo mediante registrar_venta() y anular_venta()

alter table public.productos               enable row level security;
alter table public.conteos_productos       enable row level security;
alter table public.compras_productos       enable row level security;
alter table public.mermas                  enable row level security;
alter table public.boletas                 enable row level security;
alter table public.boleta_lineas           enable row level security;
alter table public.confirmaciones_unidades enable row level security;

-- Productos: todos los miembros los ven (el lector, precio y stock); crean y modifican
-- propietario, administrador y editor; eliminar lo controla el trigger.
create policy productos_ver on public.productos for select to authenticated
    using (privado.rol_en(negocio_id) is not null);
create policy productos_crear on public.productos for insert to authenticated
    with check (privado.puede_editar(negocio_id));
create policy productos_modificar on public.productos for update to authenticated
    using (privado.puede_editar(negocio_id)) with check (privado.puede_editar(negocio_id));

create policy conteos_ver on public.conteos_productos for select to authenticated
    using (privado.rol_en(negocio_id) is not null);
create policy conteos_registrar on public.conteos_productos for insert to authenticated
    with check (privado.puede_editar(negocio_id));

-- Compras, mermas y ventas llevan costos: no las ve el lector (permisos.VER_COSTOS).
create policy compras_productos_ver on public.compras_productos for select to authenticated
    using (privado.puede_editar(negocio_id));
create policy compras_productos_registrar on public.compras_productos for insert to authenticated
    with check (privado.puede_editar(negocio_id));

create policy mermas_ver on public.mermas for select to authenticated
    using (privado.puede_editar(negocio_id));
create policy mermas_registrar on public.mermas for insert to authenticated
    with check (privado.puede_editar(negocio_id));
create policy mermas_corregir on public.mermas for update to authenticated
    using (privado.puede_editar(negocio_id)) with check (privado.puede_editar(negocio_id));

-- El editor ve la pantalla de Ventas, pero no vende (permisos.VENDER)
create policy boletas_ver on public.boletas for select to authenticated
    using (privado.puede_editar(negocio_id));
create policy boleta_lineas_ver on public.boleta_lineas for select to authenticated
    using (privado.puede_editar(negocio_id));

create policy confirmaciones_ver on public.confirmaciones_unidades for select to authenticated
    using (privado.rol_en(negocio_id) is not null);
create policy confirmaciones_registrar on public.confirmaciones_unidades for insert to authenticated
    with check (privado.puede_editar(negocio_id));
create policy confirmaciones_modificar on public.confirmaciones_unidades for update to authenticated
    using (privado.puede_editar(negocio_id)) with check (privado.puede_editar(negocio_id));
