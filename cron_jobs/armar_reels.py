"""
cron_jobs/armar_reels.py

Arma los videos de los reels que están en cola en el planificador de contenido, de a uno en todo el servidor, y borra
los MP4 que ya cumplieron su plazo (30 días después de publicados, 24 horas después de descartados). Toda la lógica vive
en `whatsapp/reel_cola.py` (candado de archivo, reserva atómica con lease de 10 minutos, `nice -n 19`, `-threads 2` y
tope de 5 minutos por video); este archivo solo la llama y deja el resumen en el log de crons cuando hizo algo.
También da de baja los borradores de «Crear con IA» sin actividad en 30 días y borra sus imágenes
(`whatsapp/funciones_borradores_ia.limpiar_vencidos`, de a 50 por corrida). Antes revisa los clips de video con IA que se están generando (`whatsapp/reel_clip.py`, con su propio candado): una
consulta corta a MiniMax por clip y, si terminó, la descarga; así ningún worker web espera al proveedor.

Se ejecuta cada minuto (el candado lo pone el propio comando: si otra corrida sigue armando, esta sale sin hacer nada):
  * * * * * /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/armar_reels.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.reel_clip import procesar_clips
from whatsapp.funciones_borradores_ia import limpiar_vencidos as limpiar_borradores
from whatsapp.reel_cola import limpiar_videos, procesar_cola

PROCESO = 'Armado de reels del planificador'


def revisar_clips():
    try:
        clips = procesar_clips()
    except Exception as ex:
        logCron(PROCESO, f'Clips con IA: {type(ex).__name__}', exito=False)
        return
    if clips['listos'] or clips['errores']:
        logCron(PROCESO, f"Clips con IA — listos: {clips['listos']}, con error: {clips['errores']}",
                exito=not clips['errores'])


def borradores_vencidos():
    try:
        dados_de_baja = limpiar_borradores()
    except Exception as ex:
        logCron(PROCESO, f'Borradores de Crear con IA: {type(ex).__name__}', exito=False)
        return
    if dados_de_baja:
        logCron(PROCESO, f'Borradores de Crear con IA sin actividad en 30 días dados de baja: {dados_de_baja}', exito=True)


def run():
    revisar_clips()
    borradores_vencidos()
    try:
        resumen = procesar_cola()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    if resumen['ocupado']:
        return
    try:
        borrados = limpiar_videos()
    except Exception as ex:
        borrados = 0
        logCron(PROCESO, f'Limpieza de videos: {type(ex).__name__}', exito=False)
    if resumen['errores']:
        logCron(PROCESO, f"Con error: {resumen['errores']}", exito=False)
    if resumen['listos'] or resumen['errores'] or resumen['descartados'] or resumen['recuperados'] or borrados:
        logCron(PROCESO, f"Finalizado — listos: {resumen['listos']}, con error: {resumen['errores']}, "
                         f"descartados: {resumen['descartados']}, recuperados: {resumen['recuperados']}, "
                         f"archivos borrados: {borrados}", exito=True)


if __name__ == '__main__':
    run()
