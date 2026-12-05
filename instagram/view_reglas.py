"""Reglas de comentarios Instagram — wrapper de la vista genérica."""
from django.contrib.auth.decorators import login_required

from core.funciones import secure_module
from whatsapp.view_reglas_comentarios import reglasComentariosView
from whatsapp.view_respuestas_automaticas import redirigir_a_respuestas


def responder(request):
    if request.method == 'GET' and not request.GET.get('action'):
        return redirigir_a_respuestas(request, 'instagram')
    return reglasComentariosView(request, canal='instagram')


@login_required
@secure_module
def reglasComentariosInstagramView(request):
    return responder(request)
