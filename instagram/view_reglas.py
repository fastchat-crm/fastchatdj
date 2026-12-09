"""`/instagram/reglas-comentarios/`: URL por red de antes de las reglas de comentarios de Instagram. Solo redirige a Respuestas
automáticas con la red elegida (`/respuestas-automaticas/?red=instagram`); el permiso es la llave
`/respuestas-automaticas/instagram/` (regla B1 de `whatsapp/bandeja.py`)."""
from django.contrib.auth.decorators import login_required

from whatsapp.view_respuestas_automaticas import redirigir_a_respuestas


@login_required
def reglasComentariosInstagramView(request):
    return redirigir_a_respuestas(request, 'instagram')
