-- DOWN de 20261212000000_invitaciones.sql: quita las invitaciones y sus funciones.
-- Los miembros que ya aceptaron una invitación se quedan (son filas normales de miembros).
begin;
drop function public.mis_negocios();
drop function public.miembros_del_negocio(uuid);
drop function public.invitaciones_pendientes(uuid);
drop function public.revocar_invitacion(uuid);
drop function public.aceptar_invitacion(text);
drop function public.invitar(uuid, text, public.rol_negocio);
drop function privado.huella_codigo(text);
drop function privado.puede_invitar(uuid, public.rol_negocio);
drop table public.invitaciones;
commit;
