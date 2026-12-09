"""`/instagram/publicaciones/`: URL por red de antes de las publicaciones de Instagram. Solo redirige a `/publicaciones/instagram/`,
con la cuenta si viene; el permiso es esa llave (regla B1 de `whatsapp/bandeja.py`)."""
from django.contrib.auth.decorators import login_required

from whatsapp.publicaciones_unificadas import redirigir_desde_red


@login_required
def publicacionesView(request):
    return redirigir_desde_red(request, 'instagram')
