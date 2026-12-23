"""Aprender de lo aprobado (lote C de aprendizaje de marca, estudio en
`staging_diseno/propuestas/estudio_aprendizaje_marca_2026-12-22.md`): cuando alguien corrige el copy que propuso la IA y
aprueba la pieza, el par «lo que propuso la IA → lo que quedó» se guarda como corrección de su marca
(`MarcaEquipo.preferencias['correcciones']`, las últimas `MAXIMO`) y la IA de texto recibe las `EN_PEDIDO` más
recientes. Encendido por defecto, con interruptor por marca (`preferencias['aprender_correcciones']`); cada corrección se
ve y se quita en Mi marca.

La propuesta de la IA se recuerda al pedir los textos (`recordar_propuesta`, estado compartido por `DIAS` días) y pasa a
la pieza al enviarla (`guardar_en_pieza`, `datos_ia['propuesta_ia']`). Si el texto final se parece poco a lo propuesto
(`PARECIDO_MINIMO`), es otro post y no una corrección: no se guarda."""
import logging
import secrets
from datetime import datetime
from difflib import SequenceMatcher

logger = logging.getLogger(__name__)

MAXIMO = 10
EN_PEDIDO = 2
LARGO = 600
DIAS = 7
PARECIDO_MINIMO = 0.35
CLAVE = 'ci_propuesta_ia:{}'
TEXTO_NO_ENCONTRADA = 'No encontré esa corrección.'


def recordar_propuesta(usuario, resultado):
    """Guarda el copy y los hashtags que acaba de proponer la IA a `usuario` para compararlos al aprobar."""
    from whatsapp import estado_compartido
    copy = str((resultado or {}).get('copy') or '').strip()
    if copy:
        estado_compartido.set(CLAVE.format(usuario.pk), {'copy': copy[:5000],
                                                         'hashtags': str(resultado.get('hashtags') or '')[:1000]},
                              ttl=DIAS * 86400)


def guardar_en_pieza(usuario, pieza):
    """Pasa la última propuesta de la IA de `usuario` a la pieza que envía (`datos_ia['propuesta_ia']`)."""
    from whatsapp import estado_compartido
    from whatsapp.models import PublicacionProgramada
    clave = CLAVE.format(usuario.pk)
    propuesta = estado_compartido.get(clave)
    if not isinstance(propuesta, dict) or not propuesta.get('copy') or pieza is None:
        return None
    datos = dict(PublicacionProgramada.objects.filter(pk=pieza.pk).values_list('datos_ia', flat=True).first() or {})
    datos['propuesta_ia'] = propuesta
    PublicacionProgramada.objects.filter(pk=pieza.pk).update(datos_ia=datos)
    estado_compartido.delete(clave)
    return propuesta


def correcciones_de(marca_equipo):
    preferencias = getattr(marca_equipo, 'preferencias', None)
    lista = preferencias.get('correcciones') if isinstance(preferencias, dict) else None
    return [c for c in lista if isinstance(c, dict)] if isinstance(lista, list) else []


def activo(marca_equipo):
    preferencias = getattr(marca_equipo, 'preferencias', None)
    return not (isinstance(preferencias, dict) and preferencias.get('aprender_correcciones') is False)


def _marca_de_la_pieza(pieza):
    from crm import marcas
    from whatsapp import planificador
    if pieza.marca_id and pieza.marca.status:
        return pieza.marca
    return marcas.marca_por_defecto(marcas.marca_de_cliente(planificador.cliente_de(planificador._destinos_vivos(pieza))))


def registrar(pieza):
    """Tras aprobar una pieza hecha con IA: guarda la corrección en su marca si la hubo. Devuelve la corrección o None."""
    from crm import equipos_marca as eq
    datos = pieza.datos_ia if isinstance(pieza.datos_ia, dict) else {}
    propuesta = str((datos.get('propuesta_ia') or {}).get('copy') or '').strip()
    final = str((datos.get('crear') or {}).get('copy') or pieza.texto or '').strip()
    if not propuesta or not final or propuesta == final:
        return None
    if SequenceMatcher(None, propuesta, final).ratio() < PARECIDO_MINIMO:
        return None
    marca = _marca_de_la_pieza(pieza)
    if marca is None:
        return None
    perfil = marca.perfil
    _voz, base = eq.equipo_de(perfil, marca)
    if base is None:
        return None
    voz = eq.marca_equipo_para_guardar(perfil, base, marca)
    if not activo(voz):
        return None
    correccion = {'id': secrets.token_hex(4), 'antes': propuesta[:LARGO], 'despues': final[:LARGO], 'pieza': pieza.pk,
                  'fecha': datetime.now().isoformat(timespec='minutes'), 'usar': True}
    lista = [c for c in correcciones_de(voz) if c.get('pieza') != pieza.pk]
    preferencias = dict(voz.preferencias) if isinstance(voz.preferencias, dict) else {}
    preferencias['correcciones'] = [correccion, *lista][:MAXIMO]
    voz.preferencias = preferencias
    voz.save(usuario_id=pieza.aprobada_por_id, update_fields=['preferencias'])
    return correccion


def registrar_sin_frenar(pieza):
    """`registrar` para el momento de aprobar: un fallo aquí nunca impide la aprobación, solo queda en el registro."""
    if not getattr(pieza, 'generado_con_ia', False):
        return None
    try:
        return registrar(pieza)
    except Exception as ex:
        logger.warning('Aprender de lo aprobado: no se guardó la corrección de la pieza %s (%s)', pieza.pk, type(ex).__name__)
        return None


def _guardar(perfil, base, usuario, cambiar):
    from crm import equipos_marca as eq
    if base is None:
        raise eq.ErrorEquipo('Todavía no hay un equipo disponible. Avisa al administrador de la plataforma.')
    voz = eq.marca_equipo_para_guardar(perfil, base)
    preferencias = dict(voz.preferencias) if isinstance(voz.preferencias, dict) else {}
    cambiar(preferencias)
    voz.preferencias = preferencias
    voz.save(usuario_id=usuario.id, update_fields=['preferencias'])
    return voz


def cambiar_interruptor(perfil, base, encendido, usuario):
    return _guardar(perfil, base, usuario, lambda p: p.__setitem__('aprender_correcciones', bool(encendido)))


def quitar(perfil, base, correccion_id, usuario):
    from crm import equipos_marca as eq
    actuales = correcciones_de(eq.marca_equipo_de(perfil))
    if not any(c.get('id') == str(correccion_id or '') for c in actuales):
        raise ValueError(TEXTO_NO_ENCONTRADA)
    quedan = [c for c in actuales if c.get('id') != str(correccion_id)]
    return _guardar(perfil, base, usuario, lambda p: p.__setitem__('correcciones', quedan))


def ejemplos_para(marca_equipo):
    """Las correcciones más recientes que la IA de texto recibe como ejemplo (vacío si la marca lo apagó)."""
    if marca_equipo is None or not activo(marca_equipo):
        return []
    return [{'antes': c.get('antes', ''), 'despues': c.get('despues', '')}
            for c in correcciones_de(marca_equipo) if c.get('usar', True)][:EN_PEDIDO]


def datos_pantalla(perfil):
    from crm import equipos_marca as eq
    voz = eq.marca_equipo_de(perfil)
    return {'activo': activo(voz), 'lista': correcciones_de(voz), 'maximo': MAXIMO}
