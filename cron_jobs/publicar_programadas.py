"""
cron_jobs/publicar_programadas.py

Publica en Facebook e Instagram las piezas aprobadas del planificador de contenido cuando llega su hora y borra las
imágenes publicadas hace más de 30 días. Toda la lógica vive en `whatsapp/planificador_publicar.py` (reserva
atómica, tolerancia, reintentos, conciliación del contenedor de Instagram); este archivo solo la llama y deja el
resumen en el log de crons. Los logs no llevan tokens.

Se ejecuta cada minuto, con candado (antes cada 5: una pieza vencida esperaba hasta 5 minutos; pedido del dueño del
2026-12-04). Una pasada sin novedades no suma filas: `logCron` no repite el mismo detalle en 3 horas:
  * * * * * /usr/bin/flock -n /run/lock/fastchat-publicar-programadas.lock /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/publicar_programadas.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.planificador_publicar import limpiar_medios, publicar_pendientes

PROCESO = 'Publicación programada de contenido'


def run():
    try:
        resumen = publicar_pendientes()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    try:
        borradas = limpiar_medios()
    except Exception as ex:
        borradas = 0
        logCron(PROCESO, f'Limpieza de imágenes publicadas: {type(ex).__name__}', exito=False)
    if resumen['errores'] or resumen['revisar']:
        logCron(PROCESO, f"Con error: {resumen['errores']}, para revisar a mano: {resumen['revisar']}", exito=False)
    logCron(PROCESO, f"Finalizado — publicadas: {resumen['publicadas']}, reintentos: {resumen['reintentos']}, "
                     f"pospuestas: {resumen['pospuestas']}, vencidas: {resumen['vencidas']}, "
                     f"conciliadas: {resumen['conciliadas']}, pendientes: {resumen['pendientes']}, "
                     f"imágenes borradas: {borradas}", exito=True)


if __name__ == '__main__':
    run()
