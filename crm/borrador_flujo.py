"""Borrador del flujo de un departamento ("departamento sombra").

El borrador es una copia del departamento en las mismas tablas: un `DepartamentoChatBot` con `borrador_de` apuntando
al real, más sus pasos (cada uno con `origen` = paso real que reemplaza) y conexiones. El editor visual y el formulario
de pasos trabajan sobre la copia igual que sobre el real, dentro de `con_borradores()`. Fuera de ese bloque los gestores
`objects` no devuelven copias, así que el motor, los listados, las cuentas, los agentes y las exportaciones nunca las ven.
La copia no está ligada a ninguna cuenta.

- `crear_borrador(real)`: copia el flujo vigente. Si ya hay copia, la devuelve.
- `resumen_cambios(copia)`: "esto es lo que pasará" (nuevos, modificados, borrados, conexiones, conversaciones
  afectadas y avisos) sin escribir nada.
- `publicar(copia)`: aplica el diff al real conservando los id de los pasos que siguen, guarda una
  `VersionFlujoChatbot`, sube `version_flujo` y elimina la copia. Si el real cambió desde que se abrió el borrador
  (otra pantalla editó el flujo vivo), se niega con `ConflictoBorrador`.
- `descartar(copia)`: elimina la copia.

Las copias se eliminan de verdad (no `status=False`): son un área de trabajo, no un registro que haya que conservar;
lo que queda para auditar es la `VersionFlujoChatbot` de cada publicación.
"""
import contextvars

from django.db import OperationalError, transaction
from django.db.models import F

from .models import (ConexionNodoChatbot, DepartamentoChatBot, EstadoFlujoChatbot, OpcionDepartamentoChatBot,
                     VersionFlujoChatbot, con_borradores)

_publicando = contextvars.ContextVar('publicando_borrador_flujo', default=False)

EXCLUIR_NODO = {'id', 'departamento', 'opcion_padre', 'origen', 'status', 'usuario_creacion', 'fecha_registro',
                'usuario_modificacion', 'fecha_modificacion'}
EXCLUIR_DEPTO = {'id', 'borrador_de', 'version_flujo', 'status', 'usuario_creacion', 'fecha_registro',
                 'usuario_modificacion', 'fecha_modificacion', 'es_default'}
CAMPOS_CONEXION = ('orden', 'descripcion')
NOMBRES_CAMPO = {
    'nombre': 'nombre', 'respuesta': 'mensaje', 'tipo_nodo': 'tipo', 'config': 'configuración',
    'es_inicio': 'inicio del flujo', 'boton_id': 'ID del botón', 'endpoint': 'endpoint', 'orden': 'orden',
    'variable_destino': 'variable', 'validacion_tipo': 'validación', 'validacion_expresion': 'validación',
    'mensaje_error': 'mensaje de error', 'reintentos_max': 'reintentos', 'opcion_padre': 'paso padre',
}
IGNORAR_EN_RESUMEN = {'posicion_x', 'posicion_y'}


class ConflictoBorrador(Exception):
    pass


def campos_nodo():
    return [f.attname for f in OpcionDepartamentoChatBot._meta.concrete_fields if f.name not in EXCLUIR_NODO]


def campos_depto():
    return [f.attname for f in DepartamentoChatBot._meta.concrete_fields if f.name not in EXCLUIR_DEPTO]


def borrador_de(real):
    with con_borradores():
        return DepartamentoChatBot.objects.filter(borrador_de=real).order_by('id').first()


def crear_borrador(real, request=None):
    if real.borrador_de_id:
        raise ValueError('No se puede abrir un borrador de un borrador.')
    with transaction.atomic(), con_borradores():
        DepartamentoChatBot.todos.select_for_update().get(pk=real.pk)
        existente = DepartamentoChatBot.objects.filter(borrador_de=real).order_by('id').first()
        if existente:
            return existente
        copia = DepartamentoChatBot(borrador_de=real, version_flujo=real.version_flujo, es_default=False,
                                    **{c: getattr(real, c) for c in campos_depto()})
        copia.save(request=request)
        mapa = {}
        reales = list(OpcionDepartamentoChatBot.objects.filter(departamento=real, status=True).order_by('orden', 'id'))
        for n in reales:
            nuevo = OpcionDepartamentoChatBot(departamento=copia, origen_id=n.id, **{c: getattr(n, c) for c in campos_nodo()})
            nuevo.save(request=request)
            mapa[n.id] = nuevo
        for n in reales:
            padre = mapa.get(n.opcion_padre_id)
            if padre:
                mapa[n.id].opcion_padre_id = padre.id
                mapa[n.id].save(request=request, update_fields=['opcion_padre'])
        for c in ConexionNodoChatbot.objects.filter(nodo_origen__departamento=real, status=True):
            if c.nodo_origen_id in mapa and c.nodo_destino_id in mapa:
                ConexionNodoChatbot(nodo_origen=mapa[c.nodo_origen_id], nodo_destino=mapa[c.nodo_destino_id],
                                    etiqueta=c.etiqueta, orden=c.orden, descripcion=c.descripcion).save(request=request)
        return copia


def descartar(copia):
    if not copia.borrador_de_id:
        raise ValueError('Solo se descarta una copia de borrador.')
    with transaction.atomic(), con_borradores():
        DepartamentoChatBot.todos.filter(pk=copia.pk, borrador_de__isnull=False).delete()


def _clave_copia(nodo, reales_ids):
    return ('r', nodo.origen_id) if nodo.origen_id in reales_ids else ('n', nodo.id)


def _diff(copia):
    real = DepartamentoChatBot.todos.get(pk=copia.borrador_de_id)
    reales = {n.id: n for n in OpcionDepartamentoChatBot.objects.filter(departamento=real, status=True)}
    copias = list(OpcionDepartamentoChatBot.objects.filter(departamento=copia, status=True).order_by('orden', 'id'))
    claves = {n.id: _clave_copia(n, reales) for n in copias}
    usados = {clave[1] for clave in claves.values() if clave[0] == 'r'}
    nuevos, modificados = [], []
    campos = campos_nodo()
    for n in copias:
        if claves[n.id][0] == 'n':
            nuevos.append(n)
            continue
        r = reales[n.origen_id]
        cambiados = [c for c in campos if getattr(n, c) != getattr(r, c)]
        padre = claves.get(n.opcion_padre_id)
        padre_real = ('r', r.opcion_padre_id) if r.opcion_padre_id else None
        if padre != padre_real:
            cambiados.append('opcion_padre')
        if cambiados:
            modificados.append((n, r, cambiados))
    borrados = [r for rid, r in reales.items() if rid not in usados]
    deseadas = {}
    for c in ConexionNodoChatbot.objects.filter(nodo_origen__departamento=copia, status=True).order_by('orden', 'id'):
        if c.nodo_origen_id in claves and c.nodo_destino_id in claves:
            deseadas[(claves[c.nodo_origen_id], claves[c.nodo_destino_id], c.etiqueta)] = c
    actuales = {(('r', c.nodo_origen_id), ('r', c.nodo_destino_id), c.etiqueta): c
                for c in ConexionNodoChatbot.objects.filter(nodo_origen__departamento=real, status=True)}
    return {'real': real, 'reales': reales, 'copias': copias, 'claves': claves, 'nuevos': nuevos,
            'modificados': modificados, 'borrados': borrados, 'deseadas': deseadas, 'actuales': actuales}


def _avisos(d):
    avisos = []
    if not any(n.es_inicio for n in d['copias']) and d['copias']:
        avisos.append('Ningún paso está marcado como inicio: el bot empezará por el primer paso sin padre.')
    for n in d['copias']:
        if n.tipo_nodo == 'horario':
            etiquetas = {k[2] for k in d['deseadas'] if k[0] == d['claves'][n.id]}
            faltan = [e for e in ('en_horario', 'fuera_horario') if e not in etiquetas]
            if faltan:
                avisos.append(f'"{n.nombre}" no tiene la salida {" ni ".join(faltan)}: seguirá por la salida sin etiqueta.')
    return avisos


def resumen_cambios(copia):
    with con_borradores():
        d = _diff(copia)
        borrados_ids = [r.id for r in d['borrados']]
        estados = EstadoFlujoChatbot.objects.filter(status=True, departamento=d['real'], finalizado=False,
                                                    en_handoff=False, nodo_actual__isnull=False)
        etiquetas = dict(OpcionDepartamentoChatBot.TIPOS_NODO)
        nuevas = [k for k in d['deseadas'] if k not in d['actuales']]
        quitadas = [k for k in d['actuales'] if k not in d['deseadas']]
        return {
            'nuevos': [{'id': n.id, 'nombre': n.nombre, 'tipo': etiquetas.get(n.tipo_nodo, n.tipo_nodo)} for n in d['nuevos']],
            'modificados': [{'id': n.id, 'nombre': n.nombre,
                             'campos': sorted({NOMBRES_CAMPO.get(c.replace('_id', ''), 'diseño')
                                               for c in cambios if c not in IGNORAR_EN_RESUMEN})}
                            for n, _r, cambios in d['modificados'] if set(cambios) - IGNORAR_EN_RESUMEN],
            'borrados': [{'id': r.id, 'nombre': r.nombre, 'tipo': etiquetas.get(r.tipo_nodo, r.tipo_nodo)} for r in d['borrados']],
            'conexiones_nuevas': len(nuevas),
            'conexiones_quitadas': len(quitadas),
            'en_curso': estados.count(),
            'en_paso_borrado': estados.filter(nodo_actual_id__in=borrados_ids).count() if borrados_ids else 0,
            'avisos': _avisos(d),
            'conflicto': copia.version_flujo != d['real'].version_flujo,
            'version_publicada': d['real'].version_flujo,
        }


def marcas_por_nodo(copia):
    """{id de la copia: 'nuevo' | 'editado'} para pintar el lienzo del borrador."""
    with con_borradores():
        d = _diff(copia)
        marcas = {n.id: 'nuevo' for n in d['nuevos']}
        for n, _r, cambios in d['modificados']:
            if set(cambios) - IGNORAR_EN_RESUMEN:
                marcas[n.id] = 'editado'
        return marcas


def foto_flujo(real):
    nodos = []
    for n in OpcionDepartamentoChatBot.objects.filter(departamento=real, status=True).order_by('orden', 'id'):
        fila = {'id': n.id, 'opcion_padre_id': n.opcion_padre_id}
        fila.update({c: getattr(n, c) for c in campos_nodo()})
        nodos.append(fila)
    conexiones = [{'origen': c.nodo_origen_id, 'destino': c.nodo_destino_id, 'etiqueta': c.etiqueta, 'orden': c.orden}
                  for c in ConexionNodoChatbot.objects.filter(nodo_origen__departamento=real, status=True)
                  .order_by('nodo_origen', 'orden', 'id')]
    return {'nodos': nodos, 'conexiones': conexiones}


def publicar(copia, request=None):
    if not copia.borrador_de_id:
        raise ValueError('Solo se publica una copia de borrador.')
    marca = _publicando.set(True)
    try:
        with transaction.atomic(), con_borradores():
            real = DepartamentoChatBot.todos.select_for_update().get(pk=copia.borrador_de_id)
            list(OpcionDepartamentoChatBot.todos.select_for_update().filter(departamento=real).values_list('id', flat=True))
            copia = DepartamentoChatBot.todos.select_for_update().filter(pk=copia.pk, borrador_de=real).first()
            if copia is None:
                raise ConflictoBorrador('Este borrador ya se publicó o se descartó en otra pestaña o por otra persona. '
                                        'Recarga el editor para ver el flujo actual.')
            if copia.version_flujo != real.version_flujo:
                raise ConflictoBorrador('El flujo publicado cambió después de abrir este borrador (otra persona u otra '
                                        'pantalla lo editó). Descarta el borrador y vuelve a abrirlo.')
            resumen = resumen_cambios(copia)
            d = _diff(copia)
            campos = campos_nodo()
            mapa = {}
            for n in d['copias']:
                clave = d['claves'][n.id]
                if clave[0] == 'r':
                    r = d['reales'][clave[1]]
                    cambiados = [c for c in campos if getattr(n, c) != getattr(r, c)]
                    for c in cambiados:
                        setattr(r, c, getattr(n, c))
                    if cambiados:
                        r.save(request=request)
                    mapa[n.id] = r
                else:
                    nuevo = OpcionDepartamentoChatBot(departamento=real, **{c: getattr(n, c) for c in campos})
                    nuevo.save(request=request)
                    mapa[n.id] = nuevo
            for n in d['copias']:
                destino = mapa[n.id]
                padre = mapa[n.opcion_padre_id].id if n.opcion_padre_id in mapa else None
                if destino.opcion_padre_id != padre:
                    destino.opcion_padre_id = padre
                    destino.save(request=request, update_fields=['opcion_padre'])
            borrados_ids = [r.id for r in d['borrados']]
            for r in d['borrados']:
                r.status = False
                r.save(request=request, update_fields=['status'])
            if borrados_ids:
                EstadoFlujoChatbot.objects.filter(nodo_actual_id__in=borrados_ids).update(nodo_actual=None, intentos=0)

            def real_id(clave):
                return clave[1] if clave[0] == 'r' else mapa[clave[1]].id

            deseadas = {(real_id(o), real_id(de), etq): c for (o, de, etq), c in d['deseadas'].items()}
            existentes = {(c.nodo_origen_id, c.nodo_destino_id, c.etiqueta): c
                          for c in ConexionNodoChatbot.todos.filter(nodo_origen__departamento=real)}
            for clave, c in deseadas.items():
                actual = existentes.get(clave)
                if actual is None:
                    ConexionNodoChatbot(nodo_origen_id=clave[0], nodo_destino_id=clave[1], etiqueta=clave[2],
                                        orden=c.orden, descripcion=c.descripcion).save(request=request)
                elif not actual.status or any(getattr(actual, f) != getattr(c, f) for f in CAMPOS_CONEXION):
                    actual.status = True
                    for f in CAMPOS_CONEXION:
                        setattr(actual, f, getattr(c, f))
                    actual.save(request=request)
            for clave, actual in existentes.items():
                if actual.status and clave not in deseadas:
                    actual.status = False
                    actual.save(request=request, update_fields=['status'])
            real.version_flujo = real.version_flujo + 1
            real.save(request=request, update_fields=['version_flujo'])
            VersionFlujoChatbot(departamento=real, numero=real.version_flujo, grafo=foto_flujo(real),
                                resumen=resumen).save(request=request)
            DepartamentoChatBot.todos.filter(pk=copia.pk).delete()
            return resumen
    except OperationalError as ex:
        raise ConflictoBorrador('No se pudo publicar porque alguien está editando este flujo en este momento. '
                                'Espera unos segundos y vuelve a intentarlo; tu borrador sigue guardado.') from ex
    finally:
        _publicando.reset(marca)


def marcar_cambio_en_vivo(departamento_id):
    """Sube la versión del real cuando su flujo se edita fuera del borrador, para que un borrador abierto antes no lo
    pise al publicar."""
    if _publicando.get() or not departamento_id:
        return
    DepartamentoChatBot.todos.filter(pk=departamento_id, borrador_de__isnull=True).update(
        version_flujo=F('version_flujo') + 1)


def _al_guardar_nodo(sender, instance, **kwargs):
    marcar_cambio_en_vivo(instance.departamento_id)


def _al_guardar_conexion(sender, instance, **kwargs):
    depto = OpcionDepartamentoChatBot.todos.filter(pk=instance.nodo_origen_id).values_list('departamento_id', flat=True).first()
    marcar_cambio_en_vivo(depto)


def conectar_senales():
    from django.db.models.signals import post_delete, post_save
    for nombre, senal in (('guardar', post_save), ('borrar', post_delete)):
        senal.connect(_al_guardar_nodo, sender=OpcionDepartamentoChatBot, dispatch_uid=f'borrador_flujo_nodo_{nombre}')
        senal.connect(_al_guardar_conexion, sender=ConexionNodoChatbot, dispatch_uid=f'borrador_flujo_conexion_{nombre}')

