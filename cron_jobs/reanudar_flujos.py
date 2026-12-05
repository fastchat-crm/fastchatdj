"""
cron_jobs/reanudar_flujos.py

Envía el siguiente paso de los flujos del chatbot que quedaron en una espera entre mensajes ("Esperar N segundos antes
del siguiente mensaje"). Sin esto, el flujo se queda en la espera hasta que el cliente vuelva a escribir.

- Servicio (lo normal): `reanudar_flujos.service`, en bucle de 1 s.
- Respaldo: `--una-vez` hace una sola vuelta; va en el crontab cada minuto por si el servicio se cae.
"""
import os
import signal
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from crm.reanudar_flujos import bucle, reanudar_vencidos  # noqa: E402

if '--una-vez' in sys.argv:
    reanudar_vencidos()
    sys.exit(0)

_salir = {'pedido': False}


def _parar(*_):
    _salir['pedido'] = True


signal.signal(signal.SIGTERM, _parar)
signal.signal(signal.SIGINT, _parar)
bucle(pausa=1.0, detener=lambda: _salir['pedido'])
