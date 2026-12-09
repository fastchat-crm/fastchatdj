from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def primer_no_leido(mensajes, conversacion):
    """Id del primer mensaje del cliente sin leer (el divisor "Nuevo"), o None. Es igual para todo el equipo:
    usa `leido`, sin tabla por asesor."""
    for mensaje in mensajes:
        if not mensaje.leido and mensaje.remitente == conversacion.contacto_numero:
            return mensaje.pk
    return None


def _notas(contexto, conversacion):
    estado = contexto.render_context
    if 'fch_notas' not in estado:
        from whatsapp.notas_actividades import notas_de
        estado['fch_notas'] = notas_de(conversacion)
    return estado['fch_notas']


def _pintar(nota):
    autor = (nota.usuario_creacion.get_full_name() or nota.usuario_creacion.username) if nota.usuario_creacion else 'Alguien del equipo'
    return format_html(
        '<div class="fch-nota fch-nota-chat"><p class="fch-nota-etiqueta mb-1"><i class="fa fa-lock me-2" aria-hidden="true"></i>'
        'Nota interna · solo tu equipo · {} · {}</p><p class="mb-0">{}</p></div>',
        autor, nota.fecha_registro.strftime('%d/%m %H:%M'), nota.texto)


@register.simple_tag(takes_context=True)
def notas_antes(context, mensaje, conversacion):
    """Notas internas posteriores al mensaje anterior y no posteriores a este, ya escapadas, en ámbar y aparte del chat
    del cliente. Una nota nunca es un `MensajeWhatsApp`, así que no hay camino que la envíe."""
    pendientes = _notas(context, conversacion)
    salida = []
    while pendientes and pendientes[0].fecha_registro <= mensaje.fecha:
        salida.append(_pintar(pendientes.pop(0)))
    return _unir(salida)


@register.simple_tag(takes_context=True)
def notas_restantes(context, conversacion):
    pendientes = _notas(context, conversacion)
    salida = [_pintar(n) for n in pendientes]
    del pendientes[:]
    return _unir(salida)


def _unir(items):
    return mark_safe(''.join(str(i) for i in items))


def _bandera_html(pais):
    if not pais:
        return ''
    return format_html('<span class="iti__flag iti__{} fc-bandera" role="img" aria-label="{}" title="{}"></span>',
                       pais['iso'], pais['nombre'], pais['nombre'])


@register.simple_tag
def bandera(contacto):
    """Bandera del país del teléfono del contacto (sprite de `static/telinput`), con el país como texto alternativo; vacío
    si el número no es un teléfono o su prefijo no es reconocible. Usa `contacto.sesion`, que la lista ya trae."""
    from whatsapp.banderas import pais_de_contacto
    return _bandera_html(pais_de_contacto(contacto))


@register.simple_tag
def bandera_pais(pais):
    return _bandera_html(pais)


@register.simple_tag
def pais_contacto(contacto):
    from whatsapp.banderas import pais_de_contacto
    return pais_de_contacto(contacto) or {}
