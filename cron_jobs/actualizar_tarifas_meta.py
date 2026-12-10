"""Actualiza «Tarifas Meta» desde la tarjeta oficial de precios de Meta (WhatsApp).

Cadencia: 1 vez al día, 06:10. Hace lo mismo que el botón «Actualizar desde Meta» de /whatsapp/tarifas/
(`whatsapp/tarifas_descarga.actualizar`): baja la tarjeta vigente y las anunciadas, agrega las tarifas nuevas con su
vigencia y cierra las anteriores el día previo; nada se borra. Es idempotente: si Meta no cambió nada, no escribe
tarifas y solo deja la fecha de la corrida (la pantalla la muestra como «última vez»). Si Meta no responde o cambió el
formato, no escribe tarifas, deja el motivo en la pantalla y en `logCron`, y sale con código 1.

Sin este cron, las tarifas solo cambian cuando alguien pulsa el botón; el costo estimado de cada envío de plantilla
seguiría usando la tarjeta vieja.
"""
import os
import sys

from django.core.wsgi import get_wsgi_application

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')

application = get_wsgi_application()

from core.funciones import logCron
from whatsapp import tarifas_descarga


def main():
    try:
        resultado = tarifas_descarga.actualizar('cron')
    except tarifas_descarga.ErrorTarifas as ex:
        tarifas_descarga.registrar_fallo('cron', ex)
        logCron('actualizar_tarifas_meta', f'No se actualizó: {ex}', exito=False)
        return 1
    except Exception as ex:
        tarifas_descarga.registrar_fallo('cron', 'Falló en el servidor; no se cambió ninguna tarifa. Revisa el log de '
                                                 'crons.')
        logCron('actualizar_tarifas_meta', f'Error: {type(ex).__name__}: {ex}', exito=False)
        raise
    logCron('actualizar_tarifas_meta', tarifas_descarga.texto_resultado(resultado), exito=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
