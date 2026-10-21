"""
cron_jobs/reconciliar_comentarios.py

Red de seguridad del webhook de comentarios (Instagram y Facebook).

Meta no avisa por webhook de una parte de los comentarios: los colapsados en
"ver más", los de cuentas nuevas o sin seguidores y los que filtra. Esos
comentarios nunca recibían la respuesta ni el DM de las reglas.

Cada corrida revisa, por sesión con reglas activas, las publicaciones recientes
(o la publicación fija de la regla) y pasa por el motor de reglas los
comentarios de las últimas 24h que no están en BD, no son de la propia cuenta y
que la cuenta todavía no respondió. Lo que ya llegó por webhook se saltea
(`comment_id` único), así que correrlo seguido no duplica nada.

Se ejecuta cada 10 minutos.
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.funciones_comentarios import reconciliar_comentarios_sesion
from whatsapp.models import CANALES_CON_ACCIONES, ReglaComentario, SesionWhatsApp

PROCESO = 'Reconciliación de comentarios sociales'

HORAS_HACIA_ATRAS = 24
MAX_PUBLICACIONES = 10
MAX_ACCIONES_POR_SESION = 30


def run():
    pares = (ReglaComentario.objects
             .filter(status=True, activa=True, canal__in=CANALES_CON_ACCIONES,
                     sesion__status=True, sesion__activo=True)
             .values_list('sesion_id', 'canal')
             .distinct())
    pares = sorted(set(pares))
    logCron(PROCESO, f'Iniciando — {len(pares)} sesión(es) con reglas activas', exito=True)

    total = 0
    for sesion_id, canal in pares:
        sesion = (SesionWhatsApp.objects
                  .select_related('config_instagram', 'config_messenger')
                  .filter(pk=sesion_id).first())
        if not sesion:
            continue
        try:
            procesados, error = reconciliar_comentarios_sesion(
                sesion, canal,
                horas=HORAS_HACIA_ATRAS,
                max_publicaciones=MAX_PUBLICACIONES,
                max_acciones=MAX_ACCIONES_POR_SESION,
            )
        except Exception as ex:
            logCron(PROCESO, f'Sesión {sesion_id} ({canal}): error inesperado {ex}', exito=False)
            continue
        total += procesados
        if error:
            logCron(PROCESO, f'Sesión {sesion_id} ({canal}): {procesados} recuperado(s), Graph respondió: {error}',
                    exito=False)
        elif procesados:
            logCron(PROCESO, f'Sesión {sesion_id} ({canal}): {procesados} comentario(s) recuperado(s)', exito=True)

    logCron(PROCESO, f'Finalizado — comentarios recuperados: {total}', exito=True)


if __name__ == '__main__':
    run()
