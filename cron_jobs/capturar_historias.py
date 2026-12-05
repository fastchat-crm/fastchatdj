"""
cron_jobs/capturar_historias.py

Copia las historias activas de Instagram y Facebook a `HistoriaSocial`: Graph las entrega solo 24 horas.
Cada corrida recorre las cuentas activas, guarda las nuevas y marca las ya vistas; correrlo seguido no duplica.
Un fallo de una cuenta no corta a las demás y los logs no llevan tokens.

Se ejecuta cada hora, con candado:
  0 * * * * /usr/bin/flock -n /run/lock/fastchat-historias.lock /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/capturar_historias.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.historias_sociales import capturar_todas, limpiar_vencidas

PROCESO = 'Captura de historias sociales'


def run():
    try:
        resumen = capturar_todas()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    for sesion_id, causa in resumen['errores']:
        logCron(PROCESO, f'Cuenta {sesion_id}: {causa}', exito=False)
    try:
        borradas = limpiar_vencidas()
    except Exception as ex:
        borradas = 0
        logCron(PROCESO, f'Limpieza de historias vencidas: {type(ex).__name__}', exito=False)
    if resumen['pendientes']:
        logCron(PROCESO, f"Se acabó el tiempo de la corrida: {resumen['pendientes']} cuenta(s) quedaron pendientes", exito=False)
    logCron(PROCESO, f"Finalizado — cuentas: {resumen['cuentas']}, historias nuevas: {resumen['creadas']}, "
                     f"vistas de nuevo: {resumen['actualizadas']}, con error: {len(resumen['errores'])}, "
                     f"pendientes: {resumen['pendientes']}, vencidas borradas: {borradas}", exito=True)


if __name__ == '__main__':
    run()
