"""Pantalla "Pauta con IA" (lote P2a, Monitor). Datos y reglas en `whatsapp/pauta_monitor.py`.

Rutas: el cliente la abre en Campañas (`/whatsapp/campanas/pauta-ia/`); el Administrador, en Plataforma › Resultados de
clientes (`/seguridad/pauta-ia/`), con el selector de cliente. El alcance es el de "Resultados de pauta"
(`view_resultados._alcance` y `resultados.cuentas_publicitarias`): en perfil Normal solo las cuentas propias o las que
supervisa; los asesores reciben 403; un `act_` ajeno no encuentra nada. Pestañas: Alertas y recomendaciones, Cómo
funciona y, solo para el Administrador, Estado (ahí sí se ven la clave y el modelo de la última lectura con IA).

POST (`action`): `decidir` (Lo haré o Descartar) y `leer_ia` (Leer con IA). Solo en perfil Normal (el dueño de la cuenta
y sus supervisores); cada acción vuelve a comprobar que el hallazgo es de una cuenta del alcance (contra IDOR). Ninguna
acción escribe en Meta. El cliente nunca ve claves, modelos ni costos de IA.
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, secure_module

from . import estado_compartido
from . import pauta_monitor as pm
from . import resultados as res
from .view_resultados import SIN_ACCESO, _alcance, _entero

PLANTILLA = 'whatsapp/pauta_ia/pauta_ia.html'
URL_CLIENTE, URL_ADMIN = '/whatsapp/campanas/pauta-ia/', '/seguridad/pauta-ia/'
TITULO = 'Pauta con IA'
DESCRIPCION = 'Alertas y recomendaciones de tus anuncios de Meta, sin cambiar nada en Meta'
ESTADOS_FILTRO = (('nuevo', 'Nuevas'), ('lo_hare', 'Lo haré'), ('descartado', 'Descartadas'))
DECISIONES = {'lo_hare': 'lo_hare', 'descartar': 'descartado'}
ORDEN_NIVEL = {'aviso': 0, 'alerta': 1, 'oportunidad': 2}
MAX_TARJETAS = 50
SOLO_CLIENTE = 'Estas acciones las hace el dueño de la cuenta o un supervisor desde su perfil Normal.'


def _prohibido(request, mensaje=SIN_ACCESO):
    data = {'titulo': TITULO, 'ruta': request.path, 'prohibido': True, 'mensaje': mensaje}
    addData(request, data)
    return render(request, PLANTILLA, data, status=403)


def hallazgos_visibles(sesiones, act):
    from .models import HallazgoPauta
    return HallazgoPauta.objects.filter(status=True, sesion__in=sesiones, cuenta_publicitaria=act).select_related('sesion')


def nuevas_de(sesiones, act, hoy=None):
    """Cuántas alertas y oportunidades nuevas y recientes tiene la cuenta publicitaria (para el aviso de "Resultados de pauta")."""
    hoy = hoy or res.hoy_local()
    return hallazgos_visibles(sesiones, act).filter(estado='nuevo', hasta__gte=pm.desde_recientes(hoy)).count()


def _tarjetas(sesiones, act, estado, hoy):
    filas = hallazgos_visibles(sesiones, act).filter(estado=estado)
    if estado == 'nuevo':
        filas = filas.filter(hasta__gte=pm.desde_recientes(hoy))
    filas = sorted(filas.order_by('-hasta', '-id')[:MAX_TARJETAS], key=lambda h: (ORDEN_NIVEL.get(h.nivel, 9), -h.hasta.toordinal(), -h.pk))
    return [{'h': h, **pm.describir(h.tipo, h.anuncio_nombre, h.evidencia),
             'ia': [p for p in h.texto_ia.split('\n\n') if p]} for h in filas]


def _volver(request, act, estado):
    datos = {'cuenta_publicitaria': act, 'estado': estado}
    return HttpResponseRedirect(f'{request.path}?{urlencode(datos)}')


def _accion(request, sesiones, comun, acts):
    if comun['es_admin']:
        messages.error(request, SOLO_CLIENTE)
        return HttpResponseRedirect(request.path)
    act = request.POST.get('cuenta_publicitaria') if request.POST.get('cuenta_publicitaria') in acts else ''
    estado = request.POST.get('estado') if request.POST.get('estado') in dict(ESTADOS_FILTRO) else 'nuevo'
    if not act:
        messages.error(request, 'No encontramos esa cuenta publicitaria.')
        return HttpResponseRedirect(request.path)
    accion = request.POST.get('action')
    if accion == 'decidir':
        decision = DECISIONES.get(request.POST.get('decision'))
        hallazgo = hallazgos_visibles(sesiones, act).filter(pk=_entero(request.POST.get('hallazgo'))).first()
        if decision is None or hallazgo is None or hallazgo.tipo == 'datos_incompletos':
            messages.error(request, 'No encontramos esa recomendación.')
            return _volver(request, act, estado)
        hallazgo.estado, hallazgo.decidido_por, hallazgo.decidido_en = decision, request.user, timezone.now()
        hallazgo.save(update_fields=['estado', 'decidido_por', 'decidido_en'])
        messages.success(request, 'Quedó en tu lista como "Lo haré". Nada cambió en Meta.' if decision == 'lo_hare'
                         else 'Recomendación descartada. Nada cambió en Meta.')
        return _volver(request, act, estado)
    if accion == 'leer_ia':
        hoy = res.hoy_local()
        recientes = list(hallazgos_visibles(sesiones, act).filter(estado__in=('nuevo', 'lo_hare'),
                                                              hasta__gte=pm.desde_recientes(hoy))
                         .order_by('-hasta', '-id'))
        try:
            from crm import marcas
            with marcas.usando(marcas.marca_propia_de_cuenta(recientes[0].sesion) if recientes else None):
                resultado = pm.leer_con_ia(recientes, act, hoy)
        except pm.ErrorLectura as error:
            from crm.ia_disponible import mensaje
            messages.warning(request, mensaje(error, request))
            return _volver(request, act, estado)
        texto = f"La IA explicó {resultado['explicados']} hallazgo{'s' if resultado['explicados'] != 1 else ''}."
        if resultado['descartados']:
            texto += (f" {resultado['descartados']} explicación{'es' if resultado['descartados'] != 1 else ''} se "
                      "descartó porque citaba números que no están en la evidencia.")
        messages.success(request, texto)
        return _volver(request, act, estado)
    messages.error(request, 'Acción no reconocida.')
    return _volver(request, act, estado)


def _estado_admin(acts, hoy):
    filas = []
    for act in acts:
        filas.append({'act': act, 'revision': estado_compartido.get(pm.clave_revision(act)) or {},
                      'lecturas': pm.lecturas_de_hoy(act, hoy), 'maximo': pm.MAX_LECTURAS_DIA,
                      'ultima': estado_compartido.get(pm.clave_ultima_lectura(act)) or {}})
    return filas


def pauta_ia(request):
    sesiones, comun = _alcance(request)
    if sesiones is None:
        return _prohibido(request)
    acts, ajenas, sin_token = res.cuentas_publicitarias(sesiones)
    if request.method == 'POST':
        return _accion(request, sesiones, comun, acts)
    act = request.GET.get('cuenta_publicitaria') if request.GET.get('cuenta_publicitaria') in acts else (acts[0] if acts else '')
    estado = request.GET.get('estado') if request.GET.get('estado') in dict(ESTADOS_FILTRO) else 'nuevo'
    hoy = res.hoy_local()
    tarjetas = _tarjetas(sesiones, act, estado, hoy) if act else []
    revision = estado_compartido.get(pm.clave_revision(act)) if act else None
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path, **comun, 'act': act, 'acts': acts, 'ajenas': ajenas, 'invalidas': res.cuentas_invalidas(sesiones),
            'sin_token': sin_token, 'estado': estado, 'estados': ESTADOS_FILTRO, 'tarjetas': tarjetas,
            'puede_decidir': not comun['es_admin'], 'umbrales': pm.umbrales(), 'max_lecturas': pm.MAX_LECTURAS_DIA,
            'lecturas_hoy': pm.lecturas_de_hoy(act, hoy) if act else 0,
            'sin_chat': (revision or {}).get('sin_chat') or [],
            'estado_admin': _estado_admin(acts, hoy) if comun['es_admin'] else [],
            'ia_aviso': _aviso_ia(request, sesiones, act) if act and tarjetas and not comun['es_admin'] else ''}
    addData(request, data)
    return render(request, PLANTILLA, data)


def _aviso_ia(request, sesiones, act):
    """'' si se sabe de antemano que la marca puede leer con IA (`crm.ia_disponible`, con la caché corta); si no, la
    razón exacta para quien mira. El servidor lo vuelve a revisar al leer."""
    from crm import claves_defecto, ia_disponible
    hallazgo = hallazgos_visibles(sesiones, act).select_related('sesion').first()
    perfil = pm.perfil_de(hallazgo.sesion) if hallazgo is not None else None
    if perfil is None:
        return ''
    return ia_disponible.texto(ia_disponible.estado(perfil.pk, claves_defecto.GENERAL),
                               ia_disponible.es_admin(request.user, request))


pautaIaView = login_required(secure_module(pauta_ia))
