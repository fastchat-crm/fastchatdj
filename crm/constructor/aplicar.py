"""Aplicar y deshacer un paquete del Constructor con IA (lote C1: etiquetas, pipeline y respuestas rápidas).

- `resumen(paquete)`: "Esto es lo que pasará", sin escribir.
- `aplicar(paquete, usuario)`: todo o nada en una transacción, con el paquete bloqueado (`select_for_update`). Si ya no
  está en borrador no hace nada. Si un dato del cliente cambió desde la revisión (huellas), cancela y pide revisar.
- `resumen_deshacer(paquete)` y `deshacer(paquete, usuario)`: borrado lógico de lo creado y vuelta al valor anterior de
  lo cambiado. No quita lo que ya se usó (etiqueta con contactos, pipeline con tarjetas) ni pisa lo editado a mano.

Orden (§ 9.4 del diseño): etiquetas → pipeline → respuestas; deshacer en el orden inverso. Lo creado queda a nombre del
dueño de la cuenta, como si lo hubiera creado él. Ver .ai/docs/constructor_ia.md.
"""
import hashlib
import json
import logging

from django.db import transaction
from django.utils import timezone

from crm.constructor.acceso import ErrorConstructor, exigir_cambiar

logger = logging.getLogger(__name__)

ORDEN_PARTES = ('etiquetas', 'ventas', 'respuestas')
NOMBRE_PARTE = {'ventas': 'Ventas', 'etiquetas': 'Etiquetas', 'respuestas': 'Respuestas'}
ETIQUETA_ACCION = {'crear': 'Nuevo', 'cambiar': 'Cambia', 'reutilizar': 'Ya existe', 'reactivar': 'Se reactiva'}
TEXTO_NO_PENDIENTE = 'Este borrador ya no está pendiente: no se aplicó nada.'
TEXTO_NADA_MARCADO = 'No hay nada marcado para aplicar.'
TEXTO_NO_APLICADO = 'Esta configuración no está aplicada: no hay nada que deshacer.'
TEXTO_CAMBIO = ('Algo cambió en tu cuenta desde que preparaste el borrador: «{titulo}». No se aplicó nada. '
                'Vuelve a generar la parte {parte} y revísala de nuevo.')
TEXTO_FALLO = 'No se pudo aplicar «{titulo}». No se aplicó nada; inténtalo de nuevo.'
TEXTO_NADA_RESPONDE = 'Nada responderá a tus clientes hasta que tú lo enciendas.'


class CambioDetectado(ErrorConstructor):
    pass


def _modelos():
    from whatsapp.models import EtiquetaContacto, PipelineVenta, RespuestaRapidaSesion
    return {'etiqueta': EtiquetaContacto, 'pipeline': PipelineVenta, 'respuesta_sesion': RespuestaRapidaSesion}


def foto(tipo, objeto):
    """Lo que el constructor mira de un objeto para saber si cambió."""
    if tipo == 'etiqueta':
        return {'nombre': objeto.nombre, 'color': objeto.color, 'descripcion': objeto.descripcion,
                'status': objeto.status}
    if tipo == 'pipeline':
        etapas = [[e.nombre, e.orden, e.color, e.probabilidad_cierre, e.es_ganado, e.es_perdido, e.status]
                  for e in objeto.etapas.order_by('id')]
        return {'nombre': objeto.nombre, 'descripcion': objeto.descripcion, 'status': objeto.status, 'etapas': etapas}
    if tipo == 'respuesta_sesion':
        return {'titulo': objeto.titulo, 'cuerpo': objeto.cuerpo, 'status': objeto.status, 'sesion_id': objeto.sesion_id}
    raise ValueError(f'Tipo desconocido: {tipo}')


def huella(valor):
    return hashlib.sha256(json.dumps(valor, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def titulo(elemento):
    propuesta = elemento.propuesta or {}
    return propuesta.get('nombre') or propuesta.get('titulo') or elemento.tipo


def _orden(elemento):
    return ORDEN_PARTES.index(elemento.parte) if elemento.parte in ORDEN_PARTES else len(ORDEN_PARTES), elemento.orden, elemento.id


def _objeto(elemento):
    if not elemento.objeto_id:
        return None
    return _modelos()[elemento.tipo].objects.filter(pk=elemento.objeto_id).first()


def _evidencia_cliente(evidencia):
    evidencia = evidencia or {}
    if evidencia.get('fuente') in (None, '', 'sugerencia'):
        return {'texto': 'Sugerencia general', 'cita': '', 'donde': ''}
    return {'texto': '', 'cita': evidencia.get('cita', ''), 'donde': evidencia.get('donde', '')}


def _detalle(elemento):
    propuesta = elemento.propuesta or {}
    if elemento.tipo == 'pipeline':
        return 'Etapas: ' + ' → '.join(e['nombre'] for e in propuesta.get('etapas', []))
    if elemento.tipo == 'etiqueta':
        return propuesta.get('descripcion', '')
    return propuesta.get('cuerpo', '')


def _plural(n, uno, varios):
    return f'{n} {uno if n == 1 else varios}'


def resumen(paquete):
    """"Esto es lo que pasará": cada elemento con su etiqueta, su evidencia y su antes y después, y los totales de lo
    marcado. No escribe. Sin claves, modelos, tokens ni costos."""
    elementos = sorted(paquete.elementos.filter(status=True), key=_orden)
    partes, cuenta = {}, {'crear': 0, 'cambiar': 0, 'reutilizar': 0, 'reactivar': 0}
    for elemento in elementos:
        anterior = elemento.valor_anterior or {}
        item = {
            'id': elemento.pk, 'parte': elemento.parte, 'tipo': elemento.tipo, 'accion': elemento.accion,
            'etiqueta': ETIQUETA_ACCION[elemento.accion], 'marcado': elemento.marcado, 'titulo': titulo(elemento),
            'detalle': _detalle(elemento), 'evidencia': _evidencia_cliente(elemento.evidencia),
            'aplicado': bool(elemento.huella_aplicada),
            'cuenta': (elemento.propuesta or {}).get('sesion_nombre', ''),
            'antes': anterior.get('cuerpo', '') if elemento.accion == 'cambiar' else '',
            'despues': (elemento.propuesta or {}).get('cuerpo', '') if elemento.accion == 'cambiar' else '',
        }
        partes.setdefault(elemento.parte, []).append(item)
        if elemento.marcado:
            cuenta[elemento.accion] += 1
    avisos = {parte: list(datos.get('avisos', [])) for parte, datos in (paquete.entrada.get('partes') or {}).items()
              if datos.get('avisos')}
    nuevas, cambios, usadas = cuenta['crear'] + cuenta['reactivar'], cuenta['cambiar'], cuenta['reutilizar']
    crear = ('No se creará nada' if not nuevas else 'Se creará 1 cosa' if nuevas == 1 else f'Se crearán {nuevas} cosas')
    cambiar = ('no cambiará nada de lo tuyo' if not cambios else 'cambiará 1 cosa tuya' if cambios == 1
               else f'cambiarán {cambios} cosas tuyas')
    texto = f'{crear} y {cambiar}.'
    if usadas:
        texto += ' Se usará 1 cosa que ya tienes.' if usadas == 1 else f' Se usarán {usadas} cosas que ya tienes.'
    return {'estado': paquete.estado, 'partes': partes, 'avisos': avisos, 'totales': cuenta,
            'texto': f'{texto} {TEXTO_NADA_RESPONDE}'}


def _dueno_id(paquete):
    return paquete.perfil.usuario_id


def _verificar(elemento, dueno_id):
    """Lanza `CambioDetectado` si lo que el cliente tenía cambió desde la revisión."""
    from whatsapp.models import EtiquetaContacto, RespuestaRapidaSesion, SesionWhatsApp
    propuesta = elemento.propuesta or {}
    cambio = CambioDetectado(TEXTO_CAMBIO.format(titulo=titulo(elemento), parte=NOMBRE_PARTE.get(elemento.parte, '')))
    if elemento.tipo == 'respuesta_sesion' and not SesionWhatsApp.objects.filter(
            pk=propuesta.get('sesion_id'), usuario_id=dueno_id, status=True).exists():
        raise cambio
    if elemento.accion == 'crear':
        if elemento.tipo == 'etiqueta' and EtiquetaContacto.objects.filter(
                usuario_creacion_id=dueno_id, nombre__iexact=propuesta['nombre']).exists():
            raise cambio
        if elemento.tipo == 'respuesta_sesion' and RespuestaRapidaSesion.objects.filter(
                sesion_id=propuesta['sesion_id'], status=True, titulo__iexact=propuesta['titulo']).exists():
            raise cambio
        return
    objeto = _objeto(elemento)
    if objeto is None or foto(elemento.tipo, objeto) != elemento.valor_anterior:
        raise cambio


def _guardar(objeto, usuario_id):
    objeto.save(usuario_id=usuario_id)
    return objeto


def _aplicar_uno(elemento, dueno_id, usuario):
    from whatsapp.models import EtapaPipeline, EtiquetaContacto, PipelineVenta, RespuestaRapidaSesion
    propuesta = elemento.propuesta
    objeto = _objeto(elemento)
    if elemento.accion == 'reutilizar':
        pass
    elif elemento.tipo == 'etiqueta' and elemento.accion == 'crear':
        objeto = _guardar(EtiquetaContacto(nombre=propuesta['nombre'], color=propuesta['color'],
                                           descripcion=propuesta['descripcion']), dueno_id)
    elif elemento.tipo == 'etiqueta' and elemento.accion == 'reactivar':
        objeto.status, objeto.color, objeto.descripcion = True, propuesta['color'], propuesta['descripcion']
        _guardar(objeto, usuario.pk)
    elif elemento.tipo == 'pipeline' and elemento.accion == 'crear':
        objeto = _guardar(PipelineVenta(nombre=propuesta['nombre'], descripcion=propuesta['descripcion']), dueno_id)
        for orden, etapa in enumerate(propuesta['etapas'], 1):
            _guardar(EtapaPipeline(pipeline=objeto, nombre=etapa['nombre'], orden=orden, color=etapa['color'],
                                   probabilidad_cierre=etapa['probabilidad_cierre'], es_ganado=etapa['es_ganado'],
                                   es_perdido=etapa['es_perdido']), dueno_id)
    elif elemento.tipo == 'respuesta_sesion' and elemento.accion == 'crear':
        objeto = _guardar(RespuestaRapidaSesion(sesion_id=propuesta['sesion_id'], titulo=propuesta['titulo'],
                                                cuerpo=propuesta['cuerpo']), dueno_id)
    elif elemento.tipo == 'respuesta_sesion' and elemento.accion == 'cambiar':
        objeto.cuerpo = propuesta['cuerpo']
        _guardar(objeto, usuario.pk)
    else:
        raise ValueError(f'Acción no soportada: {elemento.tipo} {elemento.accion}')
    from django.contrib.contenttypes.models import ContentType
    objeto.refresh_from_db()
    elemento.objeto_tipo = ContentType.objects.get_for_model(type(objeto))
    elemento.objeto_id = objeto.pk
    elemento.huella_aplicada = huella(foto(elemento.tipo, objeto))
    elemento.save(usuario_id=usuario.pk)
    return objeto


def aplicar(paquete, usuario):
    """Aplica lo marcado, todo o nada. Devuelve {'aplicado', 'mensaje', 'totales'}. Lanza `SinPermiso`,
    `CambioDetectado` (algo cambió desde la revisión) o `ErrorConstructor` (dice qué falló)."""
    from crm.models import PaqueteConstructor
    exigir_cambiar(usuario, paquete.perfil)
    with transaction.atomic():
        bloqueado = PaqueteConstructor.objects.select_for_update().select_related('perfil').get(pk=paquete.pk)
        if bloqueado.estado != 'borrador' or not bloqueado.status:
            return {'aplicado': False, 'mensaje': TEXTO_NO_PENDIENTE, 'totales': {}}
        elementos = sorted(bloqueado.elementos.select_for_update().filter(status=True, marcado=True), key=_orden)
        if not elementos:
            raise ErrorConstructor(TEXTO_NADA_MARCADO)
        dueno_id = _dueno_id(bloqueado)
        for elemento in elementos:
            _verificar(elemento, dueno_id)
        totales = {'crear': 0, 'cambiar': 0, 'reutilizar': 0, 'reactivar': 0}
        for elemento in elementos:
            try:
                _aplicar_uno(elemento, dueno_id, usuario)
            except ErrorConstructor:
                raise
            except Exception:
                logger.exception('Constructor: falló al aplicar el elemento %s del paquete %s', elemento.pk, bloqueado.pk)
                raise ErrorConstructor(TEXTO_FALLO.format(titulo=titulo(elemento)))
            totales[elemento.accion] += 1
        bloqueado.estado, bloqueado.aplicado_en, bloqueado.aplicado_por = 'aplicado', timezone.now(), usuario
        bloqueado.huella = huella([[e.parte, e.tipo, e.accion, e.propuesta] for e in elementos])
        bloqueado.save(usuario_id=usuario.pk)
    paquete.refresh_from_db()
    nuevas = totales['crear'] + totales['reactivar']
    return {'aplicado': True, 'totales': totales,
            'mensaje': f'Listo: se crearon {nuevas} y cambiaron {totales["cambiar"]}. {TEXTO_NADA_RESPONDE}'}


def _plan_de(elemento):
    """(accion, motivo) al deshacer un elemento: 'quitar', 'restaurar', 'se_queda' o 'nada'."""
    from whatsapp.models import ConversacionEnPipeline
    if elemento.accion == 'reutilizar' or not elemento.objeto_id or not elemento.huella_aplicada:
        return 'nada', ''
    objeto = _objeto(elemento)
    if objeto is None:
        return 'nada', 'Ya no existe.'
    if huella(foto(elemento.tipo, objeto)) != elemento.huella_aplicada:
        return 'se_queda', 'Lo cambiaste después; no se tocó.'
    if elemento.tipo == 'etiqueta' and elemento.accion == 'crear':
        usos = objeto.contactos.count()
        if usos:
            return 'se_queda', (f'Esta etiqueta ya la {"tiene 1 contacto" if usos == 1 else f"tienen {usos} contactos"}; '
                                'no se quitó.')
    if elemento.tipo == 'pipeline':
        tarjetas = ConversacionEnPipeline.objects.filter(etapa__pipeline=objeto, status=True).count()
        if tarjetas:
            return 'se_queda', f'Este pipeline ya tiene {_plural(tarjetas, "tarjeta", "tarjetas")}; no se quitó.'
    return ('quitar', '') if elemento.accion == 'crear' else ('restaurar', '')


def _aplicados(paquete):
    return sorted(paquete.elementos.filter(status=True, objeto_id__isnull=False).exclude(huella_aplicada=''),
                  key=_orden, reverse=True)


def resumen_deshacer(paquete):
    """"Esto es lo que pasará" al deshacer: qué se quita, qué vuelve a como estaba y qué se queda y por qué. No escribe."""
    elementos, cuenta = [], {'quitar': 0, 'restaurar': 0, 'se_queda': 0}
    for elemento in _aplicados(paquete):
        accion, motivo = _plan_de(elemento)
        if accion == 'nada':
            continue
        cuenta[accion] += 1
        elementos.append({'id': elemento.pk, 'parte': elemento.parte, 'tipo': elemento.tipo, 'titulo': titulo(elemento),
                          'accion': accion, 'marcado': accion != 'se_queda', 'motivo': motivo})
    texto = (f'Se quitarán {cuenta["quitar"]}, volverán a como estaban {cuenta["restaurar"]} '
             f'y se quedarán {cuenta["se_queda"]}.')
    return {'estado': paquete.estado, 'elementos': elementos, 'totales': cuenta, 'texto': texto}


def _deshacer_uno(elemento, accion, usuario):
    objeto = _objeto(elemento)
    anterior = elemento.valor_anterior or {}
    if elemento.tipo == 'pipeline':
        for etapa in objeto.etapas.filter(status=True):
            etapa.status = False
            _guardar(etapa, usuario.pk)
        objeto.status = False
    elif accion == 'quitar':
        objeto.status = False
    elif elemento.tipo == 'etiqueta':
        objeto.status, objeto.color, objeto.descripcion = anterior['status'], anterior['color'], anterior['descripcion']
    else:
        objeto.titulo, objeto.cuerpo = anterior['titulo'], anterior['cuerpo']
    _guardar(objeto, usuario.pk)


def deshacer(paquete, usuario):
    """Deshace un paquete aplicado. Devuelve {'deshecho', 'mensaje', 'se_quedan': [{'titulo', 'motivo'}]}."""
    from crm.models import PaqueteConstructor
    exigir_cambiar(usuario, paquete.perfil)
    with transaction.atomic():
        bloqueado = PaqueteConstructor.objects.select_for_update().select_related('perfil').get(pk=paquete.pk)
        if bloqueado.estado != 'aplicado' or not bloqueado.status:
            return {'deshecho': False, 'mensaje': TEXTO_NO_APLICADO, 'se_quedan': []}
        cuenta, se_quedan = {'quitar': 0, 'restaurar': 0}, []
        for elemento in _aplicados(bloqueado):
            accion, motivo = _plan_de(elemento)
            if accion == 'se_queda':
                se_quedan.append({'titulo': titulo(elemento), 'motivo': motivo})
            elif accion in cuenta:
                _deshacer_uno(elemento, accion, usuario)
                cuenta[accion] += 1
        bloqueado.estado, bloqueado.deshecho_en, bloqueado.deshecho_por = 'deshecho', timezone.now(), usuario
        bloqueado.save(usuario_id=usuario.pk)
    paquete.refresh_from_db()
    mensaje = f'Listo: se quitaron {cuenta["quitar"]} y volvieron a como estaban {cuenta["restaurar"]}.'
    if se_quedan:
        mensaje += f' Se quedaron {len(se_quedan)}: mira el detalle.'
    return {'deshecho': True, 'mensaje': mensaje, 'se_quedan': se_quedan}


def marcar(paquete, usuario, elemento_id, marcado):
    """Marca o desmarca un elemento de un borrador del mismo paquete, con el paquete bloqueado y solo si sigue en
    borrador. Solo escribe `marcado`."""
    from crm.models import PaqueteConstructor
    exigir_cambiar(usuario, paquete.perfil)
    with transaction.atomic():
        bloqueado = PaqueteConstructor.objects.select_for_update().get(pk=paquete.pk)
        if bloqueado.estado != 'borrador' or not bloqueado.status:
            paquete.estado = bloqueado.estado
            raise ErrorConstructor('Este borrador ya no está pendiente.')
        elemento = (bloqueado.elementos.filter(status=True, pk=elemento_id).first()
                    if str(elemento_id).isdigit() else None)
        if elemento is None:
            raise ErrorConstructor('No encontramos ese elemento en el borrador.')
        elemento.marcado = bool(marcado)
        elemento.save(usuario_id=usuario.pk, update_fields=['marcado'])
    return elemento


def descartar(paquete, usuario):
    exigir_cambiar(usuario, paquete.perfil)
    with transaction.atomic():
        actualizado = type(paquete).objects.filter(pk=paquete.pk, estado='borrador').update(estado='descartado')
    paquete.refresh_from_db()
    return bool(actualizado)
