from django.shortcuts import render

from core.funciones import addData
from seguridad.landing_config import contexto_landing
from seguridad.view_index import index


def landing_view(request):
    data = {
        'titulo': 'MensajerIA',
        'url_auth': True,
    }
    addData(request, data)
    data.update(contexto_landing(data.get('confi')))
    return render(request, 'public/landing/landing.html', data)


def home_view(request):
    if request.user.is_authenticated and request.GET.get('vista') != 'landing':
        return index(request)
    return landing_view(request)
