"""`/tiktok/publicaciones/`: URL por red de antes de las publicaciones de TikTok. Solo redirige a `/publicaciones/tiktok/`,
con la cuenta si viene; el permiso es esa llave (regla B1 de `whatsapp/bandeja.py`). Ver .ai/docs/tiktok_oauth.md."""
from django.contrib.auth.decorators import login_required

from whatsapp.publicaciones_unificadas import redirigir_desde_red


@login_required
def publicacionesTikTokView(request):
    return redirigir_desde_red(request, 'tiktok')
