"""Publicaciones que me gustan (lote A de aprendizaje de marca, estudio en
`staging_diseno/propuestas/estudio_aprendizaje_marca_2026-12-22.md`): hasta `MAXIMO` publicaciones por marca que la IA
toma como ejemplos de estilo al escribir. Se pegan a mano o se eligen del historial importado de las cuentas de esa
marca (`whatsapp.PublicacionImportada`), ordenado por interacción. Nada sale de su cliente: el historial solo se busca
entre las cuentas de la marca y una referencia solo se quita desde su marca."""
from django.db import transaction
from django.db.models import F, Max, Q, Value
from django.db.models.functions import Coalesce

MAXIMO = 8
LARGO_TEXTO = 2200
LARGO_NOTA = 200
LARGO_EJEMPLO = 500
EJEMPLOS_POR_PEDIDO = 3
CANDIDATAS = 24
TEXTO_LLENO = f'Esta marca ya tiene {MAXIMO} publicaciones de referencia. Quita una para agregar otra.'
TEXTO_VACIO = 'Pega el texto de la publicación.'
TEXTO_LARGO = f'El texto puede tener hasta {LARGO_TEXTO} caracteres.'
TEXTO_RED = 'Elige una red de la lista.'
TEXTO_NO_ES_DE_LA_MARCA = 'Esa publicación no es de una cuenta de esta marca.'
TEXTO_REPETIDA = 'Esa publicación ya está entre tus referencias.'
TEXTO_NO_ENCONTRADA = 'No encontré esa publicación de referencia.'


def de_la_marca(marca):
    return marca.referencias.filter(status=True).order_by('orden', 'id')


def _cuentas_de_la_marca(marca):
    from crm import marcas
    propias = Q(marca=marca) | (Q(marca__isnull=True) if marca.por_defecto else Q(pk__in=[]))
    return marcas.cuentas_de(marca.perfil).filter(propias)


def candidatas(marca, limite=CANDIDATAS):
    """Publicaciones del historial de las cuentas de la marca que todavía no son referencias, con más interacción primero."""
    from whatsapp.models import PublicacionImportada
    ya = de_la_marca(marca).exclude(importada__isnull=True).values_list('importada_id', flat=True)
    interaccion = (Coalesce(F('me_gusta'), Value(0)) + Coalesce(F('comentarios'), Value(0))
                   + Coalesce(F('compartidos'), Value(0)) + Coalesce(F('guardados'), Value(0)))
    return (PublicacionImportada.objects.filter(sesion__in=_cuentas_de_la_marca(marca), status=True)
            .exclude(texto='').exclude(pk__in=list(ya)).select_related('sesion')
            .annotate(interaccion=interaccion).order_by('-interaccion', '-publicada_en', '-id')[:limite])


def _hay_lugar(marca):
    if de_la_marca(marca).count() >= MAXIMO:
        raise ValueError(TEXTO_LLENO)


def _siguiente_orden(marca):
    return (de_la_marca(marca).aggregate(mayor=Max('orden'))['mayor'] or 0) + 1


def agregar(marca, red, texto, nota='', usuario_id=None):
    """Una referencia pegada a mano. ValueError con el aviso para la persona si algo no sirve."""
    from crm.models import REDES_REFERENCIA, PublicacionReferencia
    red = str(red or 'general').strip()
    if red not in dict(REDES_REFERENCIA):
        raise ValueError(TEXTO_RED)
    texto = str(texto or '').strip()
    if not texto:
        raise ValueError(TEXTO_VACIO)
    if len(texto) > LARGO_TEXTO:
        raise ValueError(TEXTO_LARGO)
    with transaction.atomic():
        _hay_lugar(marca)
        referencia = PublicacionReferencia(marca=marca, red=red, texto=texto, nota=str(nota or '').strip()[:LARGO_NOTA],
                                           origen='pegada', orden=_siguiente_orden(marca))
        referencia.save(usuario_id=usuario_id)
    return referencia


def agregar_del_historial(marca, importada_id, nota='', usuario_id=None):
    """Una referencia elegida del historial: solo de las cuentas de esta marca y una sola vez."""
    from crm.models import REDES_REFERENCIA, PublicacionReferencia
    from whatsapp.models import PublicacionImportada
    texto_id = str(importada_id or '').strip()
    if not (texto_id.isascii() and texto_id.isdigit() and len(texto_id) <= 18):
        raise ValueError(TEXTO_NO_ES_DE_LA_MARCA)
    importada = PublicacionImportada.objects.filter(pk=int(texto_id), sesion__in=_cuentas_de_la_marca(marca),
                                                    status=True).exclude(texto='').first()
    if importada is None:
        raise ValueError(TEXTO_NO_ES_DE_LA_MARCA)
    if de_la_marca(marca).filter(importada=importada).exists():
        raise ValueError(TEXTO_REPETIDA)
    with transaction.atomic():
        _hay_lugar(marca)
        referencia = PublicacionReferencia(
            marca=marca, red=importada.red if importada.red in dict(REDES_REFERENCIA) else 'general',
            texto=importada.texto[:LARGO_TEXTO], nota=str(nota or '').strip()[:LARGO_NOTA], origen='historial',
            importada=importada, orden=_siguiente_orden(marca))
        referencia.save(usuario_id=usuario_id)
    return referencia


def quitar(marca, referencia_id, usuario_id=None):
    texto_id = str(referencia_id or '').strip()
    referencia = (de_la_marca(marca).filter(pk=int(texto_id)).first()
                  if texto_id.isascii() and texto_id.isdigit() and len(texto_id) <= 18 else None)
    if referencia is None:
        raise ValueError(TEXTO_NO_ENCONTRADA)
    referencia.status = False
    referencia.save(usuario_id=usuario_id, update_fields=['status'])
    return referencia


def ejemplos_para(marca, limite=EJEMPLOS_POR_PEDIDO):
    """[{'red', 'texto'}] para el mensaje de la IA: las primeras referencias de la marca, cada una recortada."""
    if marca is None:
        return []
    return [{'red': r.get_red_display(), 'texto': r.texto[:LARGO_EJEMPLO]} for r in de_la_marca(marca)[:limite]]
