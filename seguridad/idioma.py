"""Español / English solo en las pantallas que ven los revisores (Meta, Google, TikTok, LinkedIn), sin LocaleMiddleware.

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
    '%1 de %2 hashtags',
    '%s archivos elegidos',
    '%s caracteres',
    '%s cuentas',
    '%s cuentas elegidas.',
    '%s hashtags',
    '(sin texto)',
    '1 cuenta',
    '1 cuenta elegida.',
    ': comentario de %s',
    'A mano',
    'Ahora',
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
    'Comprobado',
    'Comprobando %1 de %2…',
    'Comprobando con Meta…',
    'Comprobando…',
    'Comprobar',
    'Con IA',
    'Con el visto ya funciona en MensajerIA. Con el reloj, la red lo permite y lo estamos sumando.',
    'Con la cuenta conectada, crea <a href="/facebook/reglas-comentarios/">reglas de comentarios</a> para responder solo y mandar un DM a quien comenta.',
    'Con la cuenta conectada, crea <a href="/instagram/reglas-comentarios/">reglas de comentarios</a> para responder solo y mandar un DM a quien comenta.',
    'Conecta',
    'Conecta Facebook en 5 minutos',
    'Conecta Instagram en 5 minutos',
    'Conecta una cuenta',
    'Conecta una red nueva',
    'Código de la red: %s.',
    'Desde aquí conectas tus cuentas de Facebook. Los mensajes y comentarios llegan a tu bandeja y el agente IA los responde.',
    'Desde aquí conectas tus cuentas de Instagram. Los mensajes y comentarios llegan a tu bandeja y el agente IA los responde.',
    'El comentario de %1 dejará de verse en la publicación de %2. Puedes volver a mostrarlo cuando quieras.',
    'El comentario de %1 volverá a verse en la publicación de %2.',
    'El servidor tardó demasiado en responder. Inténtalo de nuevo; si sigue igual, revisa tu conexión.',
    'Eliminada',
    'Elige un comentario para responder',
    'Entendido',
    'Enviar',
    'Error al enviar plantilla.',
    'Error de red',
    'Error de red al cambiar el estado.',
    'Escribe el mensaje directo.',
    'Escribe la respuesta.',
    'Escribe un mensaje privado',
    'Escribe una idea corta o el título de la pieza.',
    'Escribe una respuesta pública',
    'Esta plantilla no requiere variables.',
    'Esta versión sale solo en %s.',
    'Falta activar:',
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
    'Listo para publicar',
    'Listo: %1 correctos y %2 con fallas o sin comprobar.',
    'Lo que ya funciona y lo que viene',
    'Los datos no coinciden.',
    'Mensaje',
    'Mensaje de la red: «%s».',
    'Mensaje directo a %s',
    'Mensaje directo enviado',
    'Meta no permitió completar la conexión.',
    'Mostrar',
    'Mostrar comentario',
    'Ninguna cuenta elegida todavía.',
    'No hay plantillas aprobadas disponibles.',
    'No pudimos abrir estos comentarios: vuelve a iniciar sesión o pide acceso a tu administrador. Recarga la página.',
    'No pudimos cargar las cifras. Revisa tu conexión y vuelve a intentarlo.',
    'No pudimos cargar los comentarios. Revisa tu conexión y vuelve a intentarlo.',
    'No pudimos completar la acción. Revisa tu conexión y vuelve a intentarlo.',
    'No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.',
    'No pudimos reproducir el video aquí.',
    'No pudimos revisar las campañas. Revisa tu conexión y vuelve a intentarlo.',
    'No se pudo cambiar el estado.',
    'No se pudo completar la propuesta. Inténtalo de nuevo.',
    'No se pudo comprobar',
    'No se pudo comprobar. Inténtalo de nuevo.',
    'No se pudo verificar',
    'Nuevo',
    'Oculta',
    'Ocultar',
    'Ocultar comentario',
    'Ocultar publicación',
    'Oculto',
    'Pensando...',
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
    'Se detuvo en el permiso %s: espera unos minutos y vuelve a comprobar.',
    'Se publicará en %s debajo de su comentario: la verá cualquiera que abra la publicación.',
    'Sesión desconectada.',
    'Short',
    'Siguiente',
    'Siguiente paso',
    'Siguiente: contenido',
    'Siguiente: cuándo',
    'Siguiente: dónde',
    'Sin cambios: en %s sale el texto general.',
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
    'Consultando tu cuenta de TikTok…',
    'El video dura %s: debe durar de 3 s a 10 min.',
    'El video pesa más de %s MB: súbelo más liviano.',
    'Elige la cuenta de TikTok en el paso 2: aquí verás sus opciones.',
    'Elige una sola cuenta de TikTok por pieza: cada cuenta tiene sus propias opciones.',
    'No se pudo consultar TikTok. Vuelve a intentarlo.',
    'Para guardar falta:',
    'Sube el video en MP4, MOV o WebM.',
    'TikTok no deja publicar directo ahora: envíalo como borrador',
    'TikTok no deja publicar directo en esta cuenta en este momento: envíalo como borrador o vuelve a intentarlo más tarde.',
    'Tu cuenta de TikTok publica videos de hasta %1: este dura %2.',
    'Vista previa del video elegido: así se publica.',
    'deja una sola cuenta de TikTok',
    'elige quién puede verlo en TikTok',
    'elige una cuenta de TikTok',
    'espera las opciones de tu cuenta de TikTok',
    'indica si el contenido comercial es de tu marca o de un tercero',
    'sube tu video',
    'Cargando…',
    'El cliente solo agradeció o se despidió.',
    'El cliente solo agradeció: puedes cerrar la conversación',
    'Ficha del contacto',
    'La IA leyó que el cliente solo agradeció o se despidió.',
    'Mantener abierta',
    'No pudimos cambiar el asesor.',
    'No pudimos cargar el historial.',
    'No pudimos cargar la ficha.',
    'No pudimos cargar la información. Inténtalo de nuevo.',
    'No pudimos cargar las notas.',
    'No pudimos guardar.',
    'No pudimos guardar. Inténtalo de nuevo.',
    'No pudimos mover la oportunidad.',
    'Plegar',
    'Solo agradeció',
    '¿Cerramos la conversación?',
    'El video dura %1: un reel dura de 3 a %2 s.',
    'Un reel es vertical 9:16 (1080 × 1920). Tu video es %1 × %2.',
    'Un reel mide al menos 540 × 960 (mejor 1080 × 1920). Tu video es %1 × %2.',
    'Un reel se sube en MP4 o MOV.',
    'sube tu video vertical',
    'Respuesta automática «%s»',
    'Ver la regla',
    'Respondió el comentario',
    'Le escribió por privado',
    'No se envió nada: la regla solo puso una etiqueta o la red rechazó el envío.',
    '%1: el reel se sube en MP4 o MOV; tu video es %2.',
    '%1: el reel debe durar de %2',
    'tu video dura %s.',
    'Facebook: el reel es vertical 9:16; tu video es %1 × %2.',
    'Facebook: el reel mide al menos 540 × 960; tu video es %1 × %2.',
    'elige al menos una cuenta',
)


MULTIDIOMA = False
GRUPO_REVISION = 'Revisión de apps'


def ingles_permitido(request):
    """True si esta petición puede verse en inglés: con `MULTIDIOMA` encendido, cualquiera; apagado, solo un superusuario
    o un usuario del grupo `GRUPO_REVISION` (el que graba los videos de revisión de Google, TikTok, LinkedIn o Meta).
    Los clientes no ven ningún cambio: siguen en español y sin selector. Solo se llama con la cookie en `en`, así la
    consulta del grupo (una por petición) no corre en las visitas normales."""
    if MULTIDIOMA:
        return True
    usuario = getattr(request, 'user', None)
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        return False
    if getattr(usuario, 'is_superuser', False):
        return True
    if not hasattr(request, '_revision_de_apps'):
        grupos = getattr(usuario, 'groups', None)
        request._revision_de_apps = bool(grupos is not None and grupos.filter(name=GRUPO_REVISION).exists())
    return request._revision_de_apps


def idioma_pedido(request):
    """'en' o 'es' según la cookie; cualquier otro valor cuenta como español. Con `MULTIDIOMA` apagado (pedido del dueño,
    2026-12-05: "solo español para todo") siempre español y sin selector, salvo para quien graba los videos de revisión
    (`ingles_permitido`): ellos pasan a inglés con `/idioma/en/` (cookie `idioma=en`) y vuelven con `/idioma/es/`."""
    if request.COOKIES.get(COOKIE, '') != INGLES:
        return 'es'
    return INGLES if ingles_permitido(request) else 'es'


def con_idioma(vista):
    """Corre `vista` en el idioma de la cookie y deja la petición marcada para mostrar el selector."""
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        codigo = idioma_pedido(request)
        request.selector_idioma = MULTIDIOMA or codigo == INGLES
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
