"""Constructor con IA: `/crm/constructor/` (Asistente IA › Constructor con IA). Lote C1b: la pantalla del lote C1a.

Pestañas (GET `pestana`): negocio (rubro y cómo contarlo: escribirlo o las 6 preguntas, con lo del Perfil de empresa
precargado), revision ("Esto es lo que pasará", por parte, con casillas, volver a generar y aplicar) e historial (lo
aplicado, con su propio "esto es lo que pasará" antes de deshacer). POST (`action`): preparar, regenerar:<parte>,
marcar, aplicar, deshacer y descartar, con CSRF y de vuelta con un mensaje.

El cliente es siempre el del usuario (`constructor.acceso`): el paquete de otro cliente responde igual que uno
inexistente. Preparan, aplican y deshacen el dueño o un supervisor; el asesor solo ve (un POST suyo no hace nada y vuelve
a la pantalla con el aviso). La
pantalla nunca muestra clave, modelo, tokens ni costos: usa solo la parte `cliente` de lo que devuelve `generar`. Ver
.ai/docs/constructor_ia.md.
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import render

from core.funciones import addData, log, secure_module
from public.registro_seguro import PARA_CONSTRUCTOR, aviso_confirmar, correo_sin_confirmar

from . import ia_disponible
from .constructor import aplicar as ap
from .constructor import esquemas, generar
from .constructor.acceso import TEXTO_SIN_PERMISO, ErrorConstructor, SinPermiso, acceso, paquete_de

URL = '/crm/constructor/'
PESTANAS = ('negocio', 'revision', 'historial')
RUBROS = (('restaurante', 'Restaurante', 'fa fa-utensils'), ('clinica', 'Clínica', 'fa fa-stethoscope'),
          ('tienda', 'Tienda', 'fa fa-bag-shopping'), ('servicios', 'Servicios', 'fa fa-briefcase'),
          ('educacion', 'Educación', 'fa fa-graduation-cap'), ('otro', 'Otro', 'fa fa-shapes'))
PARTES = (('ventas', 'Ventas', 'fa fa-filter-circle-dollar'), ('etiquetas', 'Etiquetas', 'fa fa-tags'),
          ('respuestas', 'Respuestas rápidas', 'fa fa-bolt'))
NOMBRE_PARTE = {clave: nombre for clave, nombre, _icono in PARTES}
ACCIONES_DESHACER = {'quitar': 'Se quita', 'restaurar': 'Vuelve a como estaba', 'se_queda': 'Se queda'}
MAX_HISTORIAL = 10
TEXTO_SIN_PERFIL = 'El dueño de la cuenta aún no tiene su perfil de empresa.'
TEXTO_PLANTILLA = 'Puedes seguir con "Usar solo la plantilla": arma el borrador sin usar IA.'


def _volver(pestana):
    return HttpResponseRedirect(f'{URL}?{urlencode({"pestana": pestana})}')


def _respuestas_iniciales(perfil, borrador):
    """Las 6 respuestas de la entrevista: las del último borrador o, si no hay, lo que ya está en el Perfil de empresa."""
    guardadas = list(((borrador.entrada if borrador else None) or {}).get('respuestas') or [])
    if any(guardadas):
        return (guardadas + [''] * len(esquemas.PREGUNTAS))[:len(esquemas.PREGUNTAS)]
    if perfil is None:
        return [''] * len(esquemas.PREGUNTAS)
    from .models import MarcaEquipo
    lugar = f' En {perfil.localidad}.' if perfil.localidad else ''
    oferta = [p.nombre for p in perfil.get_productos()[:3]] + [s.nombre for s in perfil.get_servicios()[:3]]
    voz = MarcaEquipo.objects.filter(perfil=perfil, status=True).values_list('tono', flat=True).first() or ''
    return [((perfil.descripcion_empresa or '') + lugar).strip(), ', '.join(oferta[:3]), perfil.publico_objetivo or '',
            '', '', voz]


def _evidencia(item):
    evidencia = item['evidencia']
    if evidencia['texto']:
        return {'tipo': 'sugerencia', 'texto': evidencia['texto']}
    if not evidencia['donde']:
        return {'tipo': 'origen', 'texto': evidencia['cita']}
    return {'tipo': 'cita', 'texto': evidencia['cita'], 'donde': evidencia['donde']}


def _revision(paquete):
    """La revisión por parte, lista para la plantilla."""
    datos = ap.resumen(paquete)
    partes_entrada = (paquete.entrada or {}).get('partes') or {}
    partes = []
    for clave, nombre, icono in PARTES:
        items = [dict(item, evidencia_vista=_evidencia(item)) for item in datos['partes'].get(clave, [])]
        origen = (partes_entrada.get(clave) or {}).get('origen')
        partes.append({'clave': clave, 'nombre': nombre, 'icono': icono, 'items': items,
                       'avisos': datos['avisos'].get(clave, []),
                       'origen': {'ia': 'Preparado con IA', 'plantilla': 'Sale de la plantilla del rubro'}.get(origen, ''),
                       'marcados': sum(1 for i in items if i['marcado'] and i['accion'] != 'reutilizar')})
    sin_marcar = sum(1 for parte in partes for item in parte['items']
                     if item['accion'] == 'cambiar' and not item['marcado'])
    if sin_marcar == 1:
        datos['texto'] += ' Hay 1 cambio sobre lo tuyo sin marcar: revísalo y márcalo solo si lo quieres.'
    elif sin_marcar:
        datos['texto'] += (f' Hay {sin_marcar} cambios sobre lo tuyo sin marcar: revísalos y marca solo los que '
                           'quieras.')
    return {'texto': datos['texto'], 'partes': partes, 'totales': datos['totales']}


def _nombre(usuario):
    if usuario is None:
        return ''
    return usuario.get_full_name() or usuario.username


def _historial(perfil, puede_cambiar):
    from .models import PaqueteConstructor
    filas = []
    for paquete in (PaqueteConstructor.objects.filter(perfil=perfil, status=True, estado__in=('aplicado', 'deshecho'))
                    .select_related('aplicado_por', 'deshecho_por').order_by('-aplicado_en', '-id')[:MAX_HISTORIAL]):
        creados = paquete.elementos.filter(status=True).exclude(huella_aplicada='')
        fila = {'paquete': paquete, 'aplicado_por': _nombre(paquete.aplicado_por),
                'deshecho_por': _nombre(paquete.deshecho_por), 'rubro': dict((r[0], r[1]) for r in RUBROS)[paquete.rubro],
                'creados': creados.filter(accion__in=('crear', 'reactivar')).count(),
                'cambiados': creados.filter(accion='cambiar').count(), 'deshacer': None}
        if paquete.estado == 'aplicado':
            plan = ap.resumen_deshacer(paquete)
            cuentas = {pk: (propuesta or {}).get('sesion_nombre', '')
                       for pk, propuesta in creados.values_list('pk', 'propuesta')}
            fila['deshacer'] = {'texto': plan['texto'], 'puede': puede_cambiar,
                                'elementos': [dict(e, accion_texto=ACCIONES_DESHACER[e['accion']],
                                                   parte_nombre=NOMBRE_PARTE.get(e['parte'], ''),
                                                   cuenta=cuentas.get(e['id'], ''))
                                              for e in plan['elementos']]}
        filas.append(fila)
    return filas


def _contexto(request, pestana, previo=None):
    from whatsapp.models import SesionWhatsApp
    from .models import PaqueteConstructor
    datos = acceso(request.user)
    perfil = datos['perfil']
    borrador = (PaqueteConstructor.objects.filter(perfil=perfil, status=True, estado='borrador').order_by('-id').first()
                if perfil else None)
    data = {'titulo': 'Constructor con IA', 'descripcion': 'Deja lista tu cuenta: tú revisas y decides qué se aplica',
            'ruta': request.path, 'pestana': pestana, 'rol': datos['rol'], 'puede_cambiar': datos['puede_cambiar'],
            'sin_perfil': perfil is None and datos['rol'] != 'dueno', 'borrador': borrador, 'rubros': RUBROS}
    previo = previo or {}
    respuestas = previo.get('respuestas') or _respuestas_iniciales(perfil, borrador)
    data['preguntas'] = [{'numero': n, 'texto': texto, 'respuesta': respuestas[n - 1]}
                         for n, texto in enumerate(esquemas.PREGUNTAS, 1)]
    data['rubro_elegido'] = previo.get('rubro') or (borrador.rubro if borrador else '')
    data['fuente'] = previo.get('fuente') or ('entrevista' if borrador and borrador.fuente == 'entrevista' else 'texto')
    data['texto'] = previo.get('texto', ((borrador.entrada if borrador else None) or {}).get('texto', ''))
    data['max_texto'], data['max_respuesta'], data['max_indicacion'] = (esquemas.MAX_TEXTO, esquemas.MAX_RESPUESTA,
                                                                        esquemas.MAX_INDICACION)
    if perfil is not None:
        cupo = generar.cupo(perfil)
        _clave, aviso_ia = generar.clave_para(perfil, ia_disponible.es_admin(request.user, request))
        elegidas = set(((borrador.entrada if borrador else None) or {}).get('cuentas') or [])
        data.update({
            'cupo': cupo, 'ia_disponible': aviso_ia is None, 'aviso_ia': aviso_ia,
            'cuentas': [{'id': s.pk, 'nombre': s.nombre, 'elegida': not elegidas or s.pk in elegidas}
                        for s in SesionWhatsApp.objects.filter(usuario_id=perfil.usuario_id, status=True).order_by('id')],
            'historial': _historial(perfil, datos['puede_cambiar']),
        })
    else:
        data.update({'cupo': None, 'ia_disponible': False, 'aviso_ia': '', 'cuentas': [], 'historial': []})
    data['revision'] = _revision(borrador) if borrador else None
    addData(request, data)
    return data


@login_required
@secure_module
def constructor_view(request):
    if request.method == 'POST':
        return _post(request)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    pestana = request.GET.get('pestana') if request.GET.get('pestana') in PESTANAS else 'negocio'
    return render(request, 'crm/constructor/index.html', _contexto(request, pestana))


def _sincronizar_marcas(request, paquete):
    """Deja marcados solo los elementos con su casilla enviada (los "Ya existe" no llevan casilla y no se tocan)."""
    enviados = set(request.POST.getlist('marcados'))
    for elemento in paquete.elementos.filter(status=True).exclude(accion='reutilizar'):
        deseado = str(elemento.pk) in enviados
        if elemento.marcado != deseado:
            ap.marcar(paquete, request.user, elemento.pk, deseado)


def _preparar(request):
    respuestas = [request.POST.get(f'respuesta_{n}', '') for n in range(1, len(esquemas.PREGUNTAS) + 1)]
    fuente = request.POST.get('fuente') if request.POST.get('fuente') in ('texto', 'entrevista') else 'texto'
    previo = {'rubro': request.POST.get('rubro', ''), 'fuente': fuente, 'texto': request.POST.get('texto', ''),
              'respuestas': respuestas}
    solo_plantilla = request.POST.get('modo') == 'plantilla'
    if solo_plantilla:
        try:
            esquemas.limpiar_entrada(fuente, request.POST.get('texto', ''), respuestas)
        except esquemas.ErrorEntrada:
            fuente = 'plantilla'
    try:
        resultado = generar.preparar(request.user, request.POST.get('rubro', ''), fuente,
                                     texto=request.POST.get('texto', ''), respuestas=respuestas,
                                     cuentas=request.POST.getlist('cuentas'), solo_plantilla=solo_plantilla)
    except SinPermiso:
        raise
    except (ErrorConstructor, esquemas.ErrorEntrada) as ex:
        messages.error(request, ia_disponible.mensaje(ex, request))
        if getattr(ex, 'plantilla', False):
            messages.info(request, TEXTO_PLANTILLA)
        return render(request, 'crm/constructor/index.html', _contexto(request, 'negocio', previo))
    log('Preparó un borrador con el Constructor con IA', request, 'add', obj=resultado['paquete'].pk)
    messages.success(request, 'Tu borrador está listo. Revisa lo que pasará y marca lo que quieras aplicar.')
    for parte in resultado['cliente']['partes']:
        for aviso in parte['avisos'][:1]:
            if aviso.startswith('No se pudo usar la IA'):
                messages.warning(request, aviso)
    return _volver('revision')


def _sin_permiso(request):
    messages.error(request, TEXTO_SIN_PERMISO)
    return _volver(request.POST.get('pestana') if request.POST.get('pestana') in PESTANAS else 'revision')


ACCIONES_CON_CORREO_CONFIRMADO = ('preparar', 'regenerar', 'aplicar')


def _post(request):
    if not acceso(request.user)['puede_cambiar']:
        return _sin_permiso(request)
    accion, parte = request.POST.get('action', ''), ''
    if accion.startswith('regenerar:'):
        accion, parte = accion.split(':', 1)
    if accion in ACCIONES_CON_CORREO_CONFIRMADO and correo_sin_confirmar(request.user):
        messages.error(request, aviso_confirmar(PARA_CONSTRUCTOR))
        return _volver(request.POST.get('pestana') if request.POST.get('pestana') in PESTANAS else 'negocio')
    try:
        if accion == 'preparar':
            return _preparar(request)
        if accion not in ('regenerar', 'marcar', 'aplicar', 'deshacer', 'descartar'):
            raise ErrorConstructor('Acción no válida.')
        paquete = paquete_de(request.user, request.POST.get('paquete'))
        if accion == 'deshacer':
            resultado = ap.deshacer(paquete, request.user)
            if resultado['deshecho']:
                log('Deshizo una configuración del Constructor con IA', request, 'change', obj=paquete.pk)
                messages.success(request, resultado['mensaje'])
                for queda in resultado['se_quedan']:
                    messages.warning(request, f'«{queda["titulo"]}»: {queda["motivo"]}')
            else:
                messages.info(request, resultado['mensaje'])
            return _volver('historial')
        if accion == 'descartar':
            if ap.descartar(paquete, request.user):
                messages.success(request, 'Descartaste el borrador. No se aplicó nada.')
            else:
                messages.info(request, 'Este borrador ya no está pendiente.')
            return _volver('negocio')
        if paquete.estado == 'borrador':
            _sincronizar_marcas(request, paquete)
        if accion == 'marcar':
            messages.success(request, 'Guardamos lo que marcaste. Puedes seguir después.')
        elif accion == 'regenerar':
            resultado = generar.regenerar(request.user, paquete, parte, request.POST.get(f'indicacion_{parte}', ''),
                                          solo_plantilla=paquete.fuente == 'plantilla')
            messages.success(request, 'Volvimos a preparar esta parte. ' + resultado['cliente']['cupo'])
        else:
            resultado = ap.aplicar(paquete, request.user)
            if resultado['aplicado']:
                log('Aplicó una configuración del Constructor con IA', request, 'change', obj=paquete.pk)
                messages.success(request, resultado['mensaje'])
                return _volver('historial')
            messages.info(request, resultado['mensaje'])
    except SinPermiso:
        return _sin_permiso(request)
    except ErrorConstructor as ex:
        messages.error(request, ia_disponible.mensaje(ex, request))
        if getattr(ex, 'plantilla', False) and accion == 'regenerar':
            messages.info(request, 'Si quieres, descarta el borrador y prepara otro con "Usar solo la plantilla".')
    return _volver('revision')
