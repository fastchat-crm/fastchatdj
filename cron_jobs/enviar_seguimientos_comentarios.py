"""
cron_jobs/enviar_seguimientos_comentarios.py

Mensajes de seguimiento de las reglas de comentarios (Instagram y Facebook).

Cuando una persona toca el botón del DM de apertura y recibe el Mensaje DM, la
regla puede programar un segundo mensaje N minutos después. Este cron lo envía
si la persona no escribió desde entonces (si escribió, la atiende el agente) y
si no pasaron más de 23h (Meta cierra la ventana de 24h). La lógica vive en
`whatsapp.funciones_comentarios.enviar_seguimientos_pendientes`.

Se ejecuta cada 5 minutos.
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.funciones_comentarios import enviar_seguimientos_pendientes

PROCESO = 'Seguimientos de reglas de comentarios'


def run():
    try:
        enviados, cancelados, fallidos = enviar_seguimientos_pendientes()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {ex}', exito=False)
        return
    if enviados or cancelados or fallidos:
        logCron(PROCESO, f'Enviados: {enviados}, cancelados: {cancelados}, fallidos: {fallidos}',
                exito=not fallidos)


if __name__ == '__main__':
    run()
