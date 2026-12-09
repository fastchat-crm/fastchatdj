"""Guía de LinkedIn: pestaña de la Guía de redes en `/whatsapp/centro/linkedin/`."""
from django.contrib.auth.decorators import login_required

from core.funciones import secure_module
from whatsapp.view_centro import _render_centro


@login_required
@secure_module
def centroLinkedInView(request):
    return _render_centro(request, 'linkedin')
