from django import template

register = template.Library()


@register.simple_tag
def aviso_sin_correo():
    """'' si el correo de la plataforma funciona; si no, el texto que dice a quién escribir para confirmar."""
    from public.registro_seguro import aviso_sin_correo as texto, correo_disponible
    return '' if correo_disponible() else texto()
