"""Reglas de comentarios Facebook — wrapper de la vista genérica."""
from django.contrib.auth.decorators import login_required

from core.funciones import secure_module
from whatsapp.view_reglas_comentarios import reglasComentariosView
from whatsapp.view_respuestas_automaticas import redirigir_a_respuestas


def responder(request):
    if request.method == 'GET' and not request.GET.get('action'):
        return redirigir_a_respuestas(request, 'facebook')
    return reglasComentariosView(request, canal='facebook')


@login_required
@secure_module
def reglasComentariosFacebookView(request):
    return responder(request)
