#!/usr/bin/env bash
# Reinicia los servicios de fastchat en ESTE servidor y verifica que todo
# responda.
#
# Reinicia:  fastchatdj.service        (gunicorn: web HTTP, socket fastchatdj.sock)
#            fastchatdjdaphne.service  (Daphne: WebSockets del chat, daphne.sock)
#            fastchatnj.service        (Node/Baileys: WhatsApp por QR)
# Solo verifica (los comparten otras apps del servidor, no se reinician):
#            redis-server (WebSockets, caché y cola de Node), Weaviate (RAG,
#            Docker en 127.0.0.1:8080), nginx (se recarga solo con --nginx).
# No aplican: Celery (fastchat no lo usa) y Tika (es remoto, se configura en
#            Configuración → tika_url; es opcional para extraer documentos).
#
# Uso (como root):
#   ./reiniciar_servicios.sh                  verifica Django, reinicia y comprueba
#   ./reiniciar_servicios.sh --sin-node       no reinicia Node (no corta sesiones de WhatsApp por QR)
#   ./reiniciar_servicios.sh --nginx          además valida y recarga nginx
#   ./reiniciar_servicios.sh --solo-verificar no reinicia nada, solo comprueba
set -uo pipefail

DJ=/home/fastchat/fastchatdj
PY="$DJ/venv/bin/python"
ENV_FILE=/etc/fastchatdj.env
DOMINIO="${DOMINIO:-mensajeria.broktech.com.ec}"
SERVICIOS=(fastchatdj.service fastchatdjdaphne.service fastchatnj.service)

SIN_NODE=0; NGINX=0; SOLO_VERIFICAR=0
for arg in "$@"; do
    case "$arg" in
        --sin-node) SIN_NODE=1 ;;
        --nginx) NGINX=1 ;;
        --solo-verificar) SOLO_VERIFICAR=1 ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $arg (usa --help)"; exit 2 ;;
    esac
done

if [ "$(id -u)" != 0 ]; then
    echo "Ejecutar como root."
    exit 1
fi

FALLAS=0
ok()  { printf '  %-34s OK     %s\n' "$1" "${2:-}"; }
mal() { printf '  %-34s FALLA  %s\n' "$1" "${2:-}"; FALLAS=$((FALLAS + 1)); }

if [ "$SOLO_VERIFICAR" != 1 ]; then
    echo "==> Verificación de Django (si falla, no se reinicia nada)"
    if ! (cd "$DJ" && { [ -f "$ENV_FILE" ] && set -a && . "$ENV_FILE" && set +a; true; } && "$PY" manage.py check); then
        echo "Django no pasa 'manage.py check': no se reinicia para no dejar caído el sitio."
        exit 1
    fi

    if [ "$NGINX" = 1 ]; then
        echo "==> nginx"
        # 'nginx -s reload' funciona aunque el master se haya iniciado a mano
        # fuera de systemd (caso actual de este servidor).
        nginx -t && nginx -s reload || { echo "nginx -t o la recarga fallaron: no se recargó."; FALLAS=$((FALLAS + 1)); }
    fi

    for servicio in "${SERVICIOS[@]}"; do
        if [ "$servicio" = fastchatnj.service ] && [ "$SIN_NODE" = 1 ]; then
            echo "==> $servicio: omitido (--sin-node)"
            continue
        fi
        echo "==> Reiniciando $servicio"
        systemctl restart "$servicio" || echo "    systemctl restart devolvió error"
    done
fi

echo "==> Esperando a que respondan"
for _ in $(seq 1 60); do
    if curl -s -o /dev/null --max-time 2 http://127.0.0.1:3000/health \
        && curl -s -o /dev/null --max-time 3 --unix-socket /run/sockets/daphne.sock http://localhost/login/ \
        && curl -s -o /dev/null --max-time 3 --resolve "$DOMINIO:443:127.0.0.1" "https://$DOMINIO/login/"; then
        break
    fi
    sleep 1
done

echo "==> Servicios"
for unidad in "${SERVICIOS[@]}" fastchatdj.socket enviar_mensaje_despedida.timer redis-server.service docker.service; do
    estado=$(systemctl is-active "$unidad" 2>/dev/null)
    if [ "$estado" = active ]; then ok "$unidad"; else mal "$unidad" "$estado"; fi
done
# nginx: en este servidor el master se inició a mano (fuera de systemd), así
# que la unidad puede figurar "failed" aunque sirva. Vale si escucha en 443.
if [ "$(systemctl is-active nginx.service 2>/dev/null)" = active ]; then
    ok "nginx.service"
elif pgrep -f "nginx: master" >/dev/null && ss -ltn | grep -q ':443 '; then
    ok "nginx" "corre fuera de systemd (iniciado a mano); 'systemctl reload' no aplica"
else
    mal "nginx" "no está corriendo"
fi

echo "==> Respuestas"
codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 --resolve "$DOMINIO:443:127.0.0.1" "https://$DOMINIO/login/")
[ "$codigo" = 200 ] && ok "Web $DOMINIO/login/" "HTTP $codigo" || mal "Web $DOMINIO/login/" "HTTP $codigo"

codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --unix-socket /run/sockets/daphne.sock http://localhost/login/)
case "$codigo" in 200|301|302) ok "Daphne (daphne.sock)" "HTTP $codigo" ;; *) mal "Daphne (daphne.sock)" "HTTP $codigo" ;; esac

codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --unix-socket /run/sockets/fastchatdj.sock http://localhost/login/)
case "$codigo" in 200|301|302) ok "Gunicorn (fastchatdj.sock)" "HTTP $codigo" ;; *) mal "Gunicorn (fastchatdj.sock)" "HTTP $codigo" ;; esac

codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:3000/health)
[ "$codigo" = 200 ] && ok "Node Baileys /health" "HTTP $codigo" || mal "Node Baileys /health" "HTTP $codigo"

if redis-cli -h 127.0.0.1 ping 2>/dev/null | grep -q PONG; then ok "Redis" "PONG"; else mal "Redis" "sin respuesta"; fi

codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:8080/v1/.well-known/ready)
[ "$codigo" = 200 ] && ok "Weaviate (RAG)" "HTTP $codigo" || mal "Weaviate (RAG)" "HTTP $codigo"

echo
if [ "$FALLAS" -eq 0 ]; then
    echo "Todo responde."
    exit 0
fi
echo "$FALLAS verificación(es) fallaron. Revisar: journalctl -u <servicio> -n 100 --no-pager"
exit 1
