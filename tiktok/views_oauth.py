"""Pantallas de la conexión de TikTok por OAuth: cuentas conectadas, inicio de sesión y vuelta.

Envoltorios de `whatsapp/view_cuentas_oauth.py` detrás de `bandeja.con_guardia` con el permiso de `/whatsapp/sesiones/tiktok/`
(la regla de `secure_module`, sin módulo propio). Sin credenciales de plataforma el administrador ve "Falta configurar"
y el resto "Conectar": al pulsar sale un mensaje claro, nunca un 500. Ver .ai/docs/tiktok_oauth.md.
"""
from django.contrib.auth.decorators import login_required
from django.views.decorators.cache import never_cache

from whatsapp import bandeja
from whatsapp import view_cuentas_oauth as comunes

RED = 'tiktok'
RUTA_PERMISO = '/whatsapp/sesiones/tiktok/'


@login_required
@never_cache
def conectarView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, comunes.cuentas, RED)


@login_required
@never_cache
def oauthInicioView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, comunes.oauth_inicio, RED)


@login_required
@never_cache
def oauthCallbackView(request):
    return bandeja.con_guardia(request, RUTA_PERMISO, comunes.oauth_callback, RED)
