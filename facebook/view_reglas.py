"""`/facebook/reglas-comentarios/`: URL por red de antes de las reglas de comentarios de Facebook. Solo redirige a Respuestas
automáticas con la red elegida (`/respuestas-automaticas/?red=facebook`); el permiso es la llave
`/respuestas-automaticas/facebook/` (regla B1 de `whatsapp/bandeja.py`)."""
from django.contrib.auth.decorators import login_required

from whatsapp.view_respuestas_automaticas import redirigir_a_respuestas


@login_required
def reglasComentariosFacebookView(request):
    return redirigir_a_respuestas(request, 'facebook')
