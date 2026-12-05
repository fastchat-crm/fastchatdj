#!/usr/bin/env bash
# Actualiza fastchat en ESTE servidor (producción): código, dependencias,
# respaldo de la base de datos y migraciones. No reinicia servicios salvo que
# se pida --reiniciar (usa reiniciar_servicios.sh).
#
# Uso (como root):
#   ./actualizar.sh                         respaldo + migraciones + verificación
#   ./actualizar.sh --pull                  además trae código con git pull --ff-only
#   ./actualizar.sh --dependencias          además instala requirements.txt (muestra antes qué cambia)
#   ./actualizar.sh --estaticos             además collectstatic
#   ./actualizar.sh --node                  además npm install en fastchatnj (puede subir Baileys)
#   ./actualizar.sh --reiniciar             al final ejecuta reiniciar_servicios.sh
#   ./actualizar.sh --sin-respaldo          no hace pg_dump (no recomendado)
#   ./actualizar.sh --permitir-destructivas aplica migraciones que borran campos o modelos
#
# Las migraciones no se versionan en git (ver README): se generan aquí con
# makemigrations. Si el plan borra o renombra campos o modelos, el script se
# detiene salvo --permitir-destructivas, porque eso puede perder datos.
set -euo pipefail

DJ=/home/fastchat/fastchatdj
NJ=/home/fastchat/fastchatnj
PY="$DJ/venv/bin/python"
PIP="$DJ/venv/bin/pip"
ENV_FILE=/etc/fastchatdj.env
RESPALDOS=/home/db_repository/fastchat
NODE_BIN=/root/.nvm/versions/node/v23.11.0/bin

PULL=0; DEPENDENCIAS=0; ESTATICOS=0; NODE=0; REINICIAR=0; RESPALDO=1; DESTRUCTIVAS=0
for arg in "$@"; do
    case "$arg" in
        --pull) PULL=1 ;;
        --dependencias) DEPENDENCIAS=1 ;;
        --estaticos) ESTATICOS=1 ;;
        --node) NODE=1 ;;
        --reiniciar) REINICIAR=1 ;;
        --sin-respaldo) RESPALDO=0 ;;
        --permitir-destructivas) DESTRUCTIVAS=1 ;;
        -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $arg (usa --help)"; exit 2 ;;
    esac
done

paso() { echo; echo "==> $*"; }
manage() { (cd "$DJ" && "$PY" manage.py "$@"); }

if [ "$(id -u)" != 0 ]; then
    echo "Ejecutar como root (los servicios y la base corren como root)."
    exit 1
fi

# Mismo entorno que los servicios systemd (EnvironmentFile).
if [ -f "$ENV_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    set +a
fi

paso "Estado del código"
cd "$DJ"
echo "fastchatdj: rama $(git branch --show-current), commit $(git rev-parse --short HEAD), archivos con cambios locales: $(git status --short | wc -l)"
echo "fastchatnj: rama $(git -C "$NJ" branch --show-current), commit $(git -C "$NJ" rev-parse --short HEAD), archivos con cambios locales: $(git -C "$NJ" status --short | wc -l)"

if [ "$PULL" = 1 ]; then
    paso "Traer código (git pull --ff-only); se detiene si hay conflicto con cambios locales"
    git -C "$DJ" pull --ff-only
    git -C "$NJ" pull --ff-only
fi

paso "Dependencias de Python: qué cambiaría"
CAMBIOS=$("$PIP" install --dry-run -q -r "$DJ/requirements.txt" 2>&1 | grep -i "would install" || true)
if [ -z "$CAMBIOS" ]; then
    echo "Nada que instalar."
elif [ "$DEPENDENCIAS" = 1 ]; then
    echo "$CAMBIOS"
    "$PIP" install -q -r "$DJ/requirements.txt"
else
    echo "$CAMBIOS"
    echo "No se instalan sin --dependencias."
fi

paso "Verificación de Django antes de migrar"
manage check

if [ "$RESPALDO" = 1 ]; then
    paso "Respaldo de la base de datos"
    UMASK_ANTERIOR=$(umask)
    umask 077
    mkdir -p "$RESPALDOS"
    ARCHIVO="$RESPALDOS/fastchat_$(date +%Y%m%d_%H%M%S).dump"
    # Credenciales leídas de la configuración de Django al ejecutar; no se
    # imprimen. Solo se aceptan líneas 'export PG...' para no evaluar ruido.
    VARS_PG=$(cd "$DJ" && "$PY" - <<'PYEOF' 2>/dev/null | grep -E '^export PG[A-Z]+=' || true
import os
import shlex

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()
from django.conf import settings

db = settings.DATABASES['default']
pares = {
    'PGDATABASE': db.get('NAME') or '',
    'PGUSER': db.get('USER') or '',
    'PGPASSWORD': db.get('PASSWORD') or '',
    'PGHOST': db.get('HOST') or 'localhost',
    'PGPORT': str(db.get('PORT') or '5432'),
}
for clave, valor in pares.items():
    print(f'export {clave}={shlex.quote(str(valor))}')
PYEOF
)
    if [ -z "$VARS_PG" ]; then
        echo "No se pudieron leer los datos de la base. Abortando antes de migrar."
        exit 1
    fi
    eval "$VARS_PG"
    pg_dump -Fc -f "$ARCHIVO"
    unset PGPASSWORD
    umask "$UMASK_ANTERIOR"
    echo "Respaldo listo: $ARCHIVO ($(du -h "$ARCHIVO" | cut -f1))"
    echo "Restaurar (si hiciera falta): pg_restore --clean --if-exists -d <base> $ARCHIVO"
fi

paso "Migraciones: qué se generaría"
PLAN=$(manage makemigrations --dry-run --noinput 2>&1) || { echo "$PLAN"; exit 1; }
echo "$PLAN"
if echo "$PLAN" | grep -Eqi "remove field|delete model|remove index|remove constraint|rename field|rename model"; then
    if [ "$DESTRUCTIVAS" != 1 ]; then
        echo
        echo "El plan borra o renombra campos o modelos (puede perder datos)."
        echo "Revisa el plan y, si es correcto, vuelve a correr con --permitir-destructivas."
        exit 3
    fi
fi

paso "Generar migraciones"
manage makemigrations --noinput

paso "Plan de migración"
manage migrate --plan

paso "Aplicar migraciones"
manage migrate --noinput

paso "Verificación de Django después de migrar"
manage check

if [ "$ESTATICOS" = 1 ]; then
    paso "Archivos estáticos"
    manage collectstatic --noinput
fi

if [ "$NODE" = 1 ]; then
    paso "Dependencias de Node (fastchatnj)"
    (cd "$NJ" && PATH="$NODE_BIN:$PATH" npm install --omit=dev)
    echo "Versión de Baileys instalada: $(grep -m1 '"version"' "$NJ/node_modules/baileys/package.json")"
fi

if [ "$REINICIAR" = 1 ]; then
    "$DJ/reiniciar_servicios.sh"
else
    paso "Listo"
    echo "Los cambios se aplican al reiniciar: $DJ/reiniciar_servicios.sh"
fi
