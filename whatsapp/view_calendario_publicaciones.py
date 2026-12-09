"""Calendario de publicaciones: `/publicaciones/calendario/` (Mensajes y publicaciones › Calendario de publicaciones).

Lo que ya salió en las cuentas del cliente, por semana (la de entrada) o por mes, con el mismo calendario que el
Planificador (`whatsapp/calendario_semana.py`). GET: `vista` (semana|mes), `semana` (AAAA-MM-DD), `mes` (AAAA-MM),
`red`, `cuenta` (id) y `tipo`. Mismos permisos que Publicaciones: pasa por `bandeja.con_guardia` con `/publicaciones/` o,
sin ella, con la primera pantalla de publicaciones por red del rol. No llama a las redes: los datos salen de
`calendario_publicaciones.publicaciones_de_rango`. El clic abre la ventana "Publicación y comentarios" de Publicaciones
(Instagram y Facebook) o la publicación en la red. Ver .ai/docs/calendario_publicaciones.md.
"""
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from core.funciones import addData
from seguridad.idioma import con_idioma

from . import bandeja
from . import calendario_publicaciones as datos
from . import calendario_semana as cal_sem
from . import publicaciones_unificadas as pub

URL = '/publicaciones/calendario/'
TITULO = 'Calendario de publicaciones'
DESCRIPCION = 'Lo que ya salió en tus redes, día por día'
URL_PLANIFICADOR = '/publicaciones/planificador/'
NOTA = ('Se actualiza cada noche con lo que entregan las redes (últimos 90 días); las historias, cada hora. '
        'Lo que sale desde el Planificador aparece al momento.')
MAXIMO_ID = 2 ** 31 - 1


def _permiso(rutas):
    """La ruta que concede la pantalla: `/publicaciones/` o, sin ella, la primera de publicaciones por red del rol."""
    if bandeja.puede_abrir(rutas, pub.PREFIJO):
        return pub.PREFIJO
    return next((datos.url_red(red) for red in datos.REDES if red in pub.REDES and bandeja.puede_abrir(rutas, datos.url_red(red))),
                pub.PREFIJO)


@con_idioma
@login_required
@require_GET
def calendarioPublicacionesView(request):
    return bandeja.con_guardia(request, _permiso(bandeja.rutas_del_usuario(request.user)), _render)


def _filtros(request, cuentas):
    red = request.GET.get('red') if request.GET.get('red') in datos.REDES else ''
    tipo = request.GET.get('tipo') if request.GET.get('tipo') in datos.NOMBRE_TIPO else ''
    texto = (request.GET.get('cuenta') or '').strip()
    numero = int(texto) if texto.isascii() and texto.isdigit() and len(texto) <= 10 else 0
    cuenta = numero if 0 < numero <= MAXIMO_ID and any(c.pk == numero for c in cuentas) else None
    return {'red': red, 'cuenta': cuenta, 'tipo': tipo}


def _tarjeta(item, rutas):
    red = item.red
    url, ventana, externo = item.enlace, None, bool(item.enlace)
    if red in ('instagram', 'facebook') and bandeja.puede_abrir(rutas, bandeja.url_comentarios_red(red)):
        url_lista = bandeja.url_comentarios(red) + '?' + urlencode({'criterio': item.id_externo, 'sesion': item.cuenta_id})
        if item.tipo != 'historia' and item.id_externo:
            ventana = SimpleNamespace(url=bandeja.url_comentarios(red), cuenta=item.cuenta_id, publicacion=item.id_externo)
            url, externo = url_lista, False
    if not url:
        url = f'{pub.url_publicaciones_red(red)}?{urlencode({"cuenta": item.cuenta_id})}' if red in pub.REDES else '#'
    momento = timezone.localtime(item.momento) if timezone.is_aware(item.momento) else item.momento
    return SimpleNamespace(
        fecha=momento.date(), hora=f'{momento:%H:%M}', fecha_texto=f'{momento.day} {cal_sem.MESES[momento.month - 1][:3]}', titulo=item.texto or datos.NOMBRE_TIPO[item.tipo], url=url,
        miniatura=item.miniatura, redes=[cal_sem.red(red)], ventana=ventana, externo=externo, activa=False,
        estado=SimpleNamespace(clave=item.tipo, texto=datos.NOMBRE_TIPO.get(item.tipo, 'Publicación'), color='gris'),
        ia=False, ok=item.desde_mensajeria, aviso='', cifras=datos.cifras(item),
        insignia='Desde MensajerIA' if item.desde_mensajeria else '', tipo=item.tipo)


def _render(request):
    usuario = request.user
    rutas = bandeja.rutas_del_usuario(usuario)
    ahora = timezone.localtime() if timezone.is_aware(timezone.now()) else timezone.now()
    hoy = ahora.date()
    cuentas = datos.cuentas(usuario, rutas)
    filtros = _filtros(request, cuentas)
    vista = 'mes' if request.GET.get('vista') == 'mes' else 'semana'
    rango = cal_sem.rango(vista, request.GET.get('mes' if vista == 'mes' else 'semana'), hoy)
    desde, hasta = cal_sem.limites(rango.dias)
    items = [i for i in datos.publicaciones_de_rango(usuario, desde, hasta, filtros, cuentas) if i.momento is not None]
    tarjetas = [_tarjeta(i, rutas) for i in items]
    dias = cal_sem.armar_dias(rango.dias, tarjetas, hoy, rango.mes)
    consulta = {c: v for c, v in filtros.items() if v}
    extra = f'&{urlencode(consulta)}' if consulta else ''

    def enlace(**cambios):
        return '?' + urlencode({**cambios, **consulta})

    con_cuentas = {datos.RED_DE_PROVEEDOR.get(c.proveedor) for c in cuentas}
    cal = SimpleNamespace(
        vista=vista, dias=dias, semanas=cal_sem.semanas(dias), titulo=rango.titulo, vacio=not tarjetas,
        anterior=enlace(vista=vista, **{rango.clave: rango.anterior}), siguiente=enlace(vista=vista, **{rango.clave: rango.siguiente}),
        hoy=enlace(vista=vista), en_hoy=hoy in rango.dias if vista == 'semana' else rango.valor == f'{hoy:%Y-%m}',
        url_semana=enlace(vista='semana'), url_mes=enlace(vista='mes'), nombres=cal_sem.DIAS_CORTOS, propuestas=0,
        texto_vacio='Sin publicaciones', texto_vacio_rango='No hay publicaciones en este mes.',
        url_planificador=f'{URL_PLANIFICADOR}?{urlencode({"pestana": "plan", "vista": vista, rango.clave: rango.valor})}',
        puede_planificar=bandeja.puede_abrir(rutas, URL_PLANIFICADOR))
    redes = [SimpleNamespace(**vars(cal_sem.red(r)), conectada=r in con_cuentas, activa=filtros['red'] == r,
                             url='?' + urlencode({k: v for k, v in {'vista': vista, rango.clave: rango.valor, 'red': r,
                                                                     'tipo': filtros['tipo']}.items() if v}))
             for r in datos.REDES]
    data = {'titulo': TITULO, 'descripcion': DESCRIPCION, 'ruta': request.path}
    addData(request, data)
    data.update({
        'cal': cal, 'redes_filtro': redes, 'filtros': filtros, 'tipos': datos.TIPOS, 'nota': NOTA,
        'cuentas_filtro': [SimpleNamespace(id=c.pk, nombre=c.nombre, red=cal_sem.red(datos.RED_DE_PROVEEDOR.get(c.proveedor, '')).nombre)
                           for c in cuentas if not filtros['red'] or datos.RED_DE_PROVEEDOR.get(c.proveedor) == filtros['red']],
        'url_todas': '?' + urlencode({k: v for k, v in {'vista': vista, rango.clave: rango.valor, 'tipo': filtros['tipo']}.items() if v}),
        'clave_rango': rango.clave, 'valor_rango': rango.valor, 'hay_filtros': bool(extra), 'sin_cuentas': not cuentas,
        'url_sin_filtros': '?' + urlencode({'vista': vista, rango.clave: rango.valor}),
    })
    return render(request, 'whatsapp/publicaciones/calendario.html', data)
