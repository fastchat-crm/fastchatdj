from django import template

register = template.Library()


@register.filter
def permisos_en_cache(sesion):
    """Permisos por función de la cuenta según la caché (`whatsapp.permisos_cuenta`); nunca llama a Meta."""
    from whatsapp.permisos_cuenta import permisos_en_cache as leer
    try:
        return leer(sesion)
    except Exception:
        return None


@register.filter
def verificacion_en_cache(sesion):
    """"Funciona: Sí / No" de una cuenta de WhatsApp, TikTok, LinkedIn o YouTube según la caché
    (`whatsapp.verificar_cuenta`); nunca llama a la red."""
    from whatsapp.verificar_cuenta import verificacion_en_cache as leer
    try:
        return leer(sesion)
    except Exception:
        return None
