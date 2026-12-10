"""Dirección anterior `/crm/mi-equipo-de-marca/`: desde 2026-12-09 hay una sola Mi marca (`/crm/perfil_empresa/`,
pedido del dueño, como PostIA). Publicaciones, Video e Imágenes están en su pestaña «Cómo escribe la IA» y los
especialistas en «Especialistas» (`crm/funciones_marca_ia.py`). Aquí solo se redirige, con la pestaña que se pedía, para
que no se rompan enlaces guardados ni los de otras pantallas.
"""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect

URL_MI_MARCA = '/crm/perfil_empresa/'
PESTANA_NUEVA = {'publicaciones': '#mm-ia', 'video': '#mm-ia', 'imagenes': '#mm-ia', 'expertos': '#mm-especialistas'}


@login_required
def mi_equipo_view(request):
    return HttpResponseRedirect(URL_MI_MARCA + PESTANA_NUEVA.get(request.GET.get('pestana'), ''))
