"""Guía de YouTube: pestaña de la Guía de redes en `/whatsapp/centro/youtube/`."""
from django.contrib.auth.decorators import login_required

from core.funciones import secure_module
from whatsapp.view_centro import _render_centro


@login_required
@secure_module
def centroYouTubeView(request):
    return _render_centro(request, 'youtube')
