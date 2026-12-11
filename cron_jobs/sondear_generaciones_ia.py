"""
cron_jobs/sondear_generaciones_ia.py

Termina en segundo plano los videos con IA de «Generar con IA» (`/publicaciones/generar-con-ia/`) aunque la persona haya
recargado o se haya ido: consulta al proveedor cada tarea en curso, descarga el clip, registra el consumo una sola vez,
lo deja en su borrador y avisa con la campana y un push. Toda la lógica vive en `whatsapp/generaciones_ia_fondo.py`;
este archivo solo la llama y deja el resumen en el log de crons cuando hizo algo.

Se ejecuta cada minuto con su candado `flock` (si una corrida sigue descargando, la siguiente sale sin hacer nada):
  * * * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-sondear-generaciones-ia.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/sondear_generaciones_ia.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp.generaciones_ia_fondo import sondear_pendientes

PROCESO = 'Generaciones con IA en segundo plano'


def run():
    try:
        resumen = sondear_pendientes()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    if resumen['listos'] or resumen['errores']:
        logCron(PROCESO, f"Videos con IA — listos: {resumen['listos']}, con error: {resumen['errores']}, "
                         f"avisos: {resumen['avisos']}, en curso: {resumen['en_curso']}", exito=not resumen['errores'])


if __name__ == '__main__':
    run()
