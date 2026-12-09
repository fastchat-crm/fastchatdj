"""
cron_jobs/importar_historial.py

Importa en segundo plano el historial de publicaciones de las cuentas conectadas (Instagram, Facebook, TikTok, YouTube y
LinkedIn). Toda la lógica vive en `whatsapp/historial_publicaciones.py` (`procesar_pendientes`): cada corrida toma hasta
3 importaciones vencidas y hace una tanda de pocas páginas de cada una (sin hilos, unos 40 segundos como máximo), con un
candado por cuenta en Redis; el cursor queda en la base, así cada tanda sigue donde quedó la anterior. Este archivo solo
la llama y deja el resumen en el log de crons cuando hizo algo. Los logs no llevan tokens. Detalle en
.ai/docs/historial_publicaciones.md.

Se ejecuta cada minuto, con candado de archivo (no instalado; lo instala el dueño):
  * * * * * /usr/bin/flock -n /run/lock/fastchat-importar-historial.lock nice -n 10 /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/importar_historial.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.historial_publicaciones import procesar_pendientes

PROCESO = 'Importación del historial de publicaciones'


def run():
    try:
        resumen = procesar_pendientes()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    if resumen['tandas'] or resumen['errores']:
        logCron(PROCESO, f"Tandas: {resumen['tandas']}, terminadas: {resumen['terminadas']}, en pausa por cupo: "
                         f"{resumen['pausadas']}, con error: {resumen['errores']}, cuentas ocupadas: {resumen['ocupadas']}",
                exito=not resumen['errores'])


if __name__ == '__main__':
    run()
