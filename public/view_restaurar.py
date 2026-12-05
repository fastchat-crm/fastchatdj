from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse

AVISO_FORMULARIO_NUEVO = (
    'Por seguridad, cambiamos la forma de recuperar tu clave: ingresa tu usuario y tu correo en '
    '<a href="{url}">el nuevo formulario</a> y te enviaremos un enlace para crear una nueva.'
)


def restaurar(request):
    """`/restorepass/`, la ruta vieja de "¿Olvidaste tu contraseña?".

    No cambia claves ni consulta el correo (antes ponía una clave aleatoria que nadie
    recibía: cualquiera que supiera el correo bloqueaba la cuenta). La recuperación es el
    enlace de un solo uso de `autenticacion/recuperar_clave.py`. Ver docs/SEGURIDAD.md, 2.16.
    """
    url = reverse('auth_recuperar')
    if request.method == 'POST':
        # Páginas viejas aún abiertas: su JS muestra `error` cuando `resp` es False.
        return JsonResponse({'resp': False, 'url': url, 'error': AVISO_FORMULARIO_NUEVO.format(url=url)})
    return HttpResponseRedirect(url)
