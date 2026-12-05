"""Etiquetas del selector Español / English (ver `seguridad/idioma.py`)."""
from django import template
from django.utils.html import json_script
from django.utils.safestring import mark_safe
from django.utils.translation import get_language, gettext

from seguridad.idioma import INGLES, TEXTOS_JS

register = template.Library()

FUNCION_JS = ('<script>window.fcT=function(t){try{if(!window.fcTextos){var e=document.getElementById('
              '"fc-textos-idioma");window.fcTextos=e?JSON.parse(e.textContent):{};}'
              'return Object.prototype.hasOwnProperty.call(window.fcTextos,t)?window.fcTextos[t]:t;}catch(x){return t;}};'
              'window.fcF=function(t,a,b){return String(window.fcT(t)).replace(/%(s|1|2)/g,function(m,k){'
              'return String(k==="2"?b:a);});};</script>')


@register.filter
def traducir(valor):
    """Traduce un texto que llega de la vista o de la base (título, menú) si está en el catálogo; si no, lo deja."""
    if not isinstance(valor, str) or not valor:
        return valor
    return gettext(valor)


@register.simple_tag
def textos_idioma():
    """Textos de JavaScript traducidos (vacío en español) y la función `fcT` que los lee."""
    textos = {}
    if get_language() == INGLES:
        textos = {texto: gettext(texto) for texto in TEXTOS_JS if gettext(texto) != texto}
    return json_script(textos, 'fc-textos-idioma') + mark_safe(FUNCION_JS)


@register.simple_tag
def idioma_html():
    """Valor para `<html lang>`: en o es."""
    return 'en' if get_language() == INGLES else 'es'
