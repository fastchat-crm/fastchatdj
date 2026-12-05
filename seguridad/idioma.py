"""Español / English solo en las pantallas que ve el revisor de Meta (App Review), sin LocaleMiddleware.

El idioma se guarda en la cookie `idioma` (es|en). `con_idioma` envuelve SOLO las vistas de esas pantallas: con la
cookie en `en` activa el inglés mientras corre la vista y lo desactiva al terminar; sin cookie (o con `es`) la vista
corre igual que siempre. Marca la petición para que la plantilla muestre el selector. `cambiar_idioma_view`
(`/idioma/<es|en>/`) pone la cookie y vuelve a la página de origen, solo si es de este sitio.

Catálogos: `<app>/locale/en/LC_MESSAGES/django.po` (+ `.mo`) en seguridad, public, whatsapp, facebook e instagram; los
msgid son el texto en español de siempre. Las plantillas de `/templates` de la raíz usan el catálogo de la app más
cercana (public para `templates/public`, whatsapp para `templates/whatsapp`, seguridad para las bases).
`TEXTOS_JS` son los textos que se dibujan desde JavaScript: la etiqueta `{% textos_idioma %}` los entrega traducidos
y `fcT('texto')` los lee en el navegador.
"""
from functools import wraps

from django.http import Http404, HttpResponseRedirect
from django.http.response import HttpResponseBase
from django.utils import translation
from django.utils.cache import patch_vary_headers

from seguridad.redireccion import url_interna

COOKIE = 'idioma'
IDIOMAS = ('es', 'en')
INGLES = 'en'
DURACION_COOKIE = 365 * 24 * 60 * 60

TEXTOS_JS = (
    ' directo',
    '%1 de %2 caracteres',
    '%s archivos elegidos',
    '%s cuentas elegidas.',
    '(sin texto)',
    '1 cuenta elegida.',
    ': comentario de %s',
    'Anterior',
    'Antes de empezar',
    'Aquí conectas tus redes y ves el estado de cada cuenta. Todo lo que te escriban llega a la misma bandeja y lo atiende tu agente IA o tu equipo.',
    'Cada tarjeta dice lo que podrás hacer con esa red: conversaciones, publicaciones, reels, historias o videos.',
    'Cada tarjeta es una cuenta. El interruptor la pausa sin borrarla y el menú ⋮ te lleva a sus conversaciones, comentarios y publicaciones.',
    'Cada tarjeta es una cuenta. El interruptor la pausa sin borrarla. En el menú ⋮ tienes Probar conexión y Diagnóstico.',
    'Cancelar',
    'Cargando plantillas...',
    'Carrusel',
    'Cerrar',
    'Completa este dato.',
    'Completa todas las variables del cuerpo.',
    'Con el visto ya funciona en MensajerIA. Con el reloj, la red lo permite y lo estamos sumando.',
    'Con la cuenta conectada, crea <a href="/facebook/reglas-comentarios/">reglas de comentarios</a> para responder solo y mandar un DM a quien comenta.',
    'Con la cuenta conectada, crea <a href="/instagram/reglas-comentarios/">reglas de comentarios</a> para responder solo y mandar un DM a quien comenta.',
    'Conecta',
    'Conecta Facebook en 5 minutos',
    'Conecta Instagram en 5 minutos',
    'Conecta una cuenta',
    'Conecta una red nueva',
    'Desde aquí conectas tus cuentas de Facebook. Los mensajes y comentarios llegan a tu bandeja y el agente IA los responde.',
    'Desde aquí conectas tus cuentas de Instagram. Los mensajes y comentarios llegan a tu bandeja y el agente IA los responde.',
    'El comentario de %1 dejará de verse en la publicación de %2. Puedes volver a mostrarlo cuando quieras.',
    'El comentario de %1 volverá a verse en la publicación de %2.',
    'El servidor tardó demasiado en responder. Inténtalo de nuevo; si sigue igual, revisa tu conexión.',
    'Elige un comentario para responder',
    'Entendido',
    'Enviar',
    'Error al enviar plantilla.',
    'Error de red',
    'Error de red al cambiar el estado.',
    'Escribe el mensaje directo.',
    'Escribe la respuesta.',
    'Escribe un mensaje privado',
    'Escribe una respuesta pública',
    'Esta plantilla no requiere variables.',
    'Filtra por En línea, Por configurar, Fuera de línea o Con incidencias. Si una cuenta tiene incidencias, ábrela y usa Diagnóstico.',
    'Historia',
    'Imagen',
    'Imagen actual. Sube otra para reemplazarla.',
    'Imagen nueva: %s. Se guarda con el borrador y reemplaza a la actual.',
    'Imagen nueva: %s. Se guarda con el borrador.',
    'La página se recargará con la cuenta elegida.',
    'La página se recargará mostrando «%s».',
    'La sesión dejará de procesar mensajes y de consumir API/IA. El socket sigue conectado; podés reactivarla cuando quieras.',
    'La sesión dejará de recibir y enviar mensajes hasta que la reconectes.',
    'Las redes que llegan pronto dicen qué falta. Si una sale como no disponible, pide al responsable de tu equipo que la active.',
    'Lo que ya funciona y lo que viene',
    'Los datos no coinciden.',
    'Mensaje',
    'Mensaje directo a %s',
    'Mensaje directo enviado',
    'Meta no permitió completar la conexión.',
    'Mostrar',
    'Mostrar comentario',
    'Ninguna cuenta elegida todavía.',
    'No hay plantillas aprobadas disponibles.',
    'No pudimos abrir estos comentarios: vuelve a iniciar sesión o pide acceso a tu administrador. Recarga la página.',
    'No pudimos cargar los comentarios. Revisa tu conexión y vuelve a intentarlo.',
    'No pudimos completar la acción. Revisa tu conexión y vuelve a intentarlo.',
    'No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.',
    'No pudimos reproducir el video aquí.',
    'No se pudo cambiar el estado.',
    'Nuevo',
    'Ocultar',
    'Ocultar comentario',
    'Ocultar publicación',
    'Oculto',
    'Próximamente o no disponible',
    'Publicación',
    'Publicar',
    'Reel',
    'Responder',
    'Responder a %s',
    'Respondido',
    'Respuesta',
    'Revisa el estado',
    'Revisa el formato de este dato.',
    'Revisa estos requisitos. Es lo único que necesitas tener listo.',
    'Revisa los datos marcados:',
    'Saltar',
    'Se publicará en %s debajo de su comentario: la verá cualquiera que abra la publicación.',
    'Sesión desconectada.',
    'Short',
    'Siguiente',
    'Siguiente paso',
    'Sin comentarios guardados',
    'Sin vista previa',
    'Solo lo verá %1. %2 permite un mensaje por comentario y hasta 7 días después; si responde, la conversación sigue en Conversaciones.',
    'Sí, cambiar',
    'Sí, continuar',
    'Sí, desconectar',
    'Sí, pausar',
    'Texto',
    'Toca aquí y elige la red. Cada una trae su guía paso a paso.',
    'Toca aquí. Adentro, el botón <b>Guíame</b> te lleva campo por campo.',
    'Toca la tarjeta y sigue los pasos de esa red. Con <b>Elegir otra red</b> vuelves a esta lista.',
    'Todas tus redes en un solo lugar',
    'Tu cuenta está desactivada. Pide ayuda al administrador de tu equipo.',
    'Tu navegador bloqueó el popup. Permite ventanas emergentes.',
    'Tu respuesta',
    'Tus cuentas',
    'Tus cuentas conectadas',
    'Usuario o contraseña incorrectos. Revísalos e inténtalo de nuevo.',
    'Ver conversación',
    'Ver en %s',
    'Ver publicación',
    'Video',
    'WhatsApp enlazado:',
    'comentario',
    'comentarios',
    'nuevo',
    'nuevos',
    'responde a %s',
    'responde a otro comentario',
    '¿Cambiar de cuenta?',
    '¿Desconectar %s?',
    '¿Pausar %s?',
    '¿Qué red conecto?',
)


def idioma_pedido(request):
    """'en' o 'es' según la cookie; cualquier otro valor cuenta como español."""
    valor = request.COOKIES.get(COOKIE, '')
    return valor if valor in IDIOMAS else 'es'


def con_idioma(vista):
    """Corre `vista` en el idioma de la cookie y deja la petición marcada para mostrar el selector."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        codigo = idioma_pedido(request)
        request.selector_idioma = True
        request.idioma = codigo
        if codigo != INGLES:
            respuesta = vista(request, *args, **kwargs)
        else:
            with translation.override(INGLES):
                respuesta = vista(request, *args, **kwargs)
                if callable(getattr(respuesta, 'render', None)) and not getattr(respuesta, 'is_rendered', True):
                    respuesta.render()
        if isinstance(respuesta, HttpResponseBase):
            patch_vary_headers(respuesta, ('Cookie',))
        return respuesta
    return envoltura


def cambiar_idioma_view(request, codigo):
    """Pone la cookie `idioma` y vuelve a `next` (o al Referer), solo si es una ruta de este sitio."""
    if codigo not in IDIOMAS:
        raise Http404
    destino = url_interna(request, request.GET.get('next') or request.META.get('HTTP_REFERER'), por_defecto='/')
    respuesta = HttpResponseRedirect(destino)
    respuesta.set_cookie(COOKIE, codigo, max_age=DURACION_COOKIE, samesite='Lax', secure=request.is_secure(),
                         httponly=True)
    return respuesta
