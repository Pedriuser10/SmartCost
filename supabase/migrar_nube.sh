#!/usr/bin/env bash
# Aplica las migraciones de SmartCost al proyecto de Supabase en la NUBE (el enlazado con
# «supabase link --project-ref <ref>»). Siempre con --remote: nunca a una pila local.
#
#   supabase/migrar_nube.sh            muestra qué se aplicaría (no cambia nada)
#   supabase/migrar_nube.sh --aplicar  lo aplica, tras pedir confirmación
#
# Las pruebas de la base NO se corren aquí: van en el contenedor desechable
# (supabase/probar_en_contenedor.sh), nunca contra el proyecto real.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -s supabase/.temp/project-ref ]]; then
    echo "Este repositorio no está enlazado a un proyecto. Primero:" >&2
    echo "  supabase login && supabase link --project-ref <ref>" >&2
    exit 1
fi
ref="$(cat supabase/.temp/project-ref)"

echo "Proyecto: $ref"
echo "== Migraciones (local = repositorio, remote = nube) =="
supabase migration list --remote
echo "== Lo que se aplicaría =="
supabase db push --remote --dry-run

if [[ "${1:-}" != "--aplicar" ]]; then
    echo "(Simulación: no se cambió nada. Para aplicar: supabase/migrar_nube.sh --aplicar)"
    exit 0
fi

read -r -p "¿Aplicar estas migraciones en el proyecto $ref? Escribe «si»: " respuesta
if [[ "$respuesta" != "si" ]]; then
    echo "Cancelado: no se cambió nada."
    exit 1
fi
supabase db push --remote --yes
supabase migration list --remote
