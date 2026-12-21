"""
cron_jobs/renovar_tokens_instagram.py

Renueva el token de 60 días de las cuentas de Instagram conectadas con Instagram Login (`ConfigInstagram.via='instagram'`)
antes de que venza: las que vencen en 15 días o menos (`instagram.login_instagram.renovar_tokens`). Si Instagram no
responde, se reintenta en la próxima corrida; si lo rechaza, la cuenta queda con el aviso y, con un error de token, pasa
a «Volver a conectar». Un fallo de una cuenta no corta a las demás y los logs no llevan tokens.

Se ejecuta una vez al día, con candado:
  20 4 * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-renovar_tokens_instagram.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/renovar_tokens_instagram.py >> /var/log/fastchat_crons.log 2>&1
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from instagram.login_instagram import renovar_tokens

PROCESO = 'Renovación de tokens de Instagram'


def run():
    try:
        resumen = renovar_tokens()
    except Exception as ex:
        logCron(PROCESO, f'Error inesperado: {type(ex).__name__}', exito=False)
        return
    fallidas = resumen['red'] + resumen['rechazado'] + resumen['error']
    logCron(PROCESO, f"Finalizado — cuentas: {resumen['cuentas']}, renovadas: {resumen['renovado']}, "
                     f"sin respuesta: {resumen['red']}, rechazadas: {resumen['rechazado']}, "
                     f"sin token: {resumen['sin_token']}, con error: {resumen['error']}", exito=not fallidas)


if __name__ == '__main__':
    run()
