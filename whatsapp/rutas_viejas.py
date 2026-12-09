"""Rutas de cuentas y guías por red que pasaron a colgar del conector único (2026-12-09, «Conexión y guía únicas»).

`/<red>/sesiones/` vive ahora en `/whatsapp/sesiones/<red>/` y `/<red>/centro/` (y `/crm/centro/`) en
`/whatsapp/centro/<red>/`, así el módulo único de cada uno (`/whatsapp/sesiones/`, `/whatsapp/centro/`) da el permiso por
prefijo y los módulos por red se pueden desactivar. `a_la_ruta_nueva` atiende las URLs viejas: redirige a la nueva con la
misma consulta (302 en GET, 307 en los demás métodos para no perder el cuerpo).
"""
from django.http import HttpResponseRedirect

REDES_CUENTAS = ('instagram', 'facebook', 'tiktok', 'youtube', 'linkedin')
REDES_GUIAS = ('instagram', 'facebook', 'tiktok', 'crm')
RUTA_NUEVA = {
    **{f'/{red}/sesiones/': f'/whatsapp/sesiones/{red}/' for red in REDES_CUENTAS},
    **{f'/{red}/centro/': f'/whatsapp/centro/{red}/' for red in REDES_GUIAS},
}


def a_la_ruta_nueva(request, *args, **kwargs):
    destino = RUTA_NUEVA.get(request.path, '/whatsapp/sesiones/')
    consulta = request.GET.urlencode()
    respuesta = HttpResponseRedirect(f'{destino}?{consulta}' if consulta else destino)
    if request.method != 'GET':
        respuesta.status_code = 307
    return respuesta
