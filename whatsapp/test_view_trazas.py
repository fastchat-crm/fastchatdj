"""Pruebas del alcance de `whatsapp/view_trazas.py` (docs/SEGURIDAD.md, 2.17): las trazas las ve el
superusuario, o el dueño o supervisor de la sesión (incluidas las pausadas), además de las del
webservice de sus API keys; un asesor no.

Sin base de datos (la del servidor es la de producción): las consultas se resuelven en memoria,
con las funciones reales de `permisos_sesion` y `SesionWhatsApp.rol_de_usuario`, y cualquier
intento de abrir la base hace fallar la prueba. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest whatsapp.test_view_trazas -v
"""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models import Q
from django.http import HttpResponse
from django.template import Context, Template
from django.test import RequestFactory
from django.utils import timezone

from crm.models import ApiKeyIA, ConsumoTokenIA
from whatsapp import view_trazas
from whatsapp.models import SesionWhatsApp, TrazaMensajeIA

USUARIO, OTRO_EQUIPO, ASESOR, ADMIN = 7, 8, 13, 1
LOOKUPS = ('in', 'icontains', 'gte')


def _id(valor):
    return getattr(valor, 'pk', valor)


def _valor(fila, partes):
    """Sigue `partes` por atributos; si falta el atributo usa `<parte>_id` (una FK)."""
    for parte in partes:
        fila = getattr(fila, parte) if hasattr(fila, parte) else getattr(fila, f'{parte}_id')
    return fila


def _cumple_tupla(fila, clave, esperado):
    partes = clave.split('__')
    relacionadas = getattr(fila, partes[0], None)
    if isinstance(relacionadas, list) and len(partes) > 1:
        return any(_cumple_tupla(r, '__'.join(partes[1:]), esperado) for r in relacionadas)
    operador = partes.pop() if partes[-1] in LOOKUPS else 'exact'
    actual = _id(_valor(fila, partes))
    if operador == 'in':
        return actual in [_id(e) for e in esperado]
    if operador == 'icontains':
        return esperado.lower() in (actual or '').lower()
    if operador == 'gte':
        return actual >= esperado
    return actual == _id(esperado)


def _cumple(fila, condicion):
    if not isinstance(condicion, Q):
        return _cumple_tupla(fila, *condicion)
    if condicion.connector == Q.OR:
        cumple = any(_cumple(fila, hijo) for hijo in condicion.children)
    else:
        # Como en Django: dentro de un filter(), las condiciones sobre una relación múltiple
        # (miembros de la sesión) deben cumplirse en la MISMA fila relacionada.
        por_relacion, resto = {}, []
        for hijo in condicion.children:
            relacion = hijo[0].split('__', 1)[0] if isinstance(hijo, tuple) else ''
            if '__' in (hijo[0] if isinstance(hijo, tuple) else '') and isinstance(getattr(fila, relacion, None), list):
                por_relacion.setdefault(relacion, []).append((hijo[0].split('__', 1)[1], hijo[1]))
            else:
                resto.append(hijo)
        cumple = all(_cumple(fila, hijo) for hijo in resto) and all(
            any(all(_cumple_tupla(r, c, v) for c, v in condiciones) for r in getattr(fila, relacion))
            for relacion, condiciones in por_relacion.items())
    return cumple != condicion.negated


class Consulta:
    """QuerySet en memoria con lo que usan view_trazas y permisos_sesion."""

    def __init__(self, filas):
        self.filas = list(filas)

    def filter(self, *condiciones, **campos):
        condicion = Q(*condiciones, **campos)
        return Consulta(f for f in self.filas if _cumple(f, condicion))

    def select_related(self, *campos):
        return self

    def order_by(self, *campos):
        return self

    def values_list(self, campo, flat=False):
        return Consulta(getattr(f, campo) for f in self.filas)

    def values(self, campo):
        return Valores(self.filas, campo)

    def first(self):
        return self.filas[0] if self.filas else None

    def count(self):
        return len(self.filas)

    def __iter__(self):
        return iter(self.filas)

    def __getitem__(self, indice):
        return self.filas[indice]


class Valores:
    def __init__(self, filas, campo):
        self.filas, self.campo = filas, campo

    def __iter__(self):
        return (getattr(f, self.campo) for f in self.filas)

    def annotate(self, **agregados):
        totales = {}
        for fila in self.filas:
            clave = getattr(fila, self.campo)
            totales[clave] = totales.get(clave, 0) + 1
        return [{self.campo: clave, 'total': total} for clave, total in totales.items()]


class PlantillaFalsa:
    def __init__(self):
        self.trazas = None

    def render(self, contexto, request=None):
        self.trazas = {t.pk for t in contexto['trazas']}
        return 'timeline'


class SesionFalsa(SimpleNamespace):
    def rol_de_usuario(self, usuario):
        return SesionWhatsApp.rol_de_usuario(self, usuario)


def _sesion(pk, dueno, activo=True, miembros=()):
    perfiles = [SimpleNamespace(usuario_id=u, status=estado, rol=rol) for u, estado, rol in miembros]
    return SesionFalsa(pk=pk, id=pk, usuario_id=dueno, status=True, activo=activo, nombre=f'Sesión {pk}',
                       numero=f'59399000000{pk}', perfilsesionwhatsapp=perfiles,
                       perfilsesionwhatsapp_set=Consulta(perfiles))


def _traza(pk, sesion=None, apikey=None, conversacion=None, mensaje=None, numero=None,
           etapa='mensaje_recibido', nivel='info'):
    return SimpleNamespace(pk=pk, id=pk, sesion_id=sesion, apikey_id=apikey, conversacion_id=conversacion,
                           mensaje_id=mensaje, numero=numero, etapa=etapa, nivel=nivel, fecha=timezone.now())


def _usuario(pk, superusuario=False):
    return SimpleNamespace(pk=pk, id=pk, is_superuser=superusuario, is_authenticated=True, is_staff=True)


def _vista_sin_decoradores():
    """trazasView sin @login_required ni @secure_module: el acceso al módulo no es lo que se prueba."""
    envoltura = view_trazas.trazasView.__wrapped__
    for celda in envoltura.__closure__:
        if getattr(celda.cell_contents, '__name__', '') == 'trazasView':
            return celda.cell_contents
    raise AssertionError('No se encontró la vista sin decoradores')


class AlcanceTrazasTest(unittest.TestCase):
    """USUARIO: dueño de 1 y 4 (pausada), supervisor de 2 y 6 (pausada), asesor en 5 y con perfil
    inactivo en 7. La 3 es de OTRO_EQUIPO, donde ASESOR es asesor. API key 10 de USUARIO, 11 ajena."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        sesiones = [
            _sesion(1, USUARIO),
            _sesion(2, 9, miembros=[(USUARIO, True, 'supervisor')]),
            _sesion(3, OTRO_EQUIPO, miembros=[(ASESOR, True, 'asesor')]),
            _sesion(4, USUARIO, activo=False),
            _sesion(5, 9, miembros=[(USUARIO, True, 'asesor'), (12, True, 'supervisor')]),
            _sesion(6, 9, activo=False, miembros=[(USUARIO, True, 'supervisor')]),
            _sesion(7, 9, miembros=[(USUARIO, False, 'supervisor'), (12, True, 'asesor')]),
        ]
        trazas = [
            _traza(1, sesion=1, conversacion=100, numero='593990000001'),
            _traza(2, sesion=2, conversacion=200, numero='593990000002'),
            _traza(3, sesion=3, conversacion=300, numero='593990000003'),
            _traza(4, apikey=10, numero='0999111', etapa='ws_request'),
            _traza(5, apikey=11, numero='0999111', etapa='ws_request'),
            _traza(6, sesion=3, conversacion=300, mensaje=600, nivel='error'),
            _traza(7, sesion=5, conversacion=500, numero='593990000005'),
            _traza(8, sesion=4, conversacion=400, numero='593990000004'),
            _traza(9, sesion=6, conversacion=650),
            _traza(10, sesion=7, conversacion=700),
        ]
        apikeys = [SimpleNamespace(pk=10, id=10, status=True, perfil=SimpleNamespace(usuario_id=USUARIO)),
                   SimpleNamespace(pk=11, id=11, status=True, perfil=SimpleNamespace(usuario_id=OTRO_EQUIPO))]
        self.parchear(mock.patch.object(SesionWhatsApp, 'objects', Consulta(sesiones)))
        self.parchear(mock.patch.object(TrazaMensajeIA, 'objects', Consulta(trazas)))
        self.parchear(mock.patch.object(ApiKeyIA, 'objects', Consulta(apikeys)))
        self.parchear(mock.patch.object(ConsumoTokenIA, 'objects', Consulta([])))
        self.parchear(mock.patch.object(view_trazas, 'addData'))
        self.parchear(mock.patch.object(view_trazas, 'leer_sesion_id', return_value=None))
        self.parchear(mock.patch.object(
            view_trazas, 'paginador', side_effect=lambda request, listado, n, data, url: data.update(listado=listado)))
        self.render = self.parchear(mock.patch.object(view_trazas, 'render', return_value=HttpResponse('listado')))
        self.plantilla = PlantillaFalsa()
        self.parchear(mock.patch.object(view_trazas, 'get_template', return_value=self.plantilla))
        self.vista = _vista_sin_decoradores()

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La vista intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def pedir(self, usuario, **parametros):
        request = RequestFactory(SERVER_NAME='127.0.0.1').get('/whatsapp/trazas/', parametros)
        request.user = usuario
        request.session = {}
        return self.vista(request)

    def resumen(self, usuario):
        respuesta = json.loads(self.pedir(usuario, action='resumen_vivo').content)
        self.assertTrue(respuesta['result'], respuesta)
        return {fila['sesion_id'] for fila in respuesta['sesiones']}

    def timeline(self, usuario, **criterio):
        respuesta = json.loads(self.pedir(usuario, action='ver_timeline', **criterio).content)
        self.assertTrue(respuesta['result'], respuesta)
        return self.plantilla.trazas

    def listado(self, usuario):
        self.pedir(usuario)
        data = self.render.call_args.args[2]
        return {t.pk for t in data['listado']}, {s.pk for s in data['sesiones']}

    def test_resumen_vivo_solo_sesiones_activas_como_dueno_o_supervisor(self):
        self.assertEqual(self.resumen(_usuario(USUARIO)), {1, 2})

    def test_resumen_vivo_superusuario_ve_todas(self):
        self.assertEqual(self.resumen(_usuario(ADMIN, superusuario=True)), {1, 2, 3, 5, 7})

    def test_timeline_de_otro_equipo_vacio_por_conversacion_y_por_mensaje(self):
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='300'), set())
        self.assertEqual(self.timeline(_usuario(USUARIO), mensaje_id='600'), set())

    def test_timeline_vacio_donde_es_asesor_o_tiene_el_perfil_inactivo(self):
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='500'), set())
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='700'), set())

    def test_timeline_como_dueno_o_supervisor_incluidas_pausadas(self):
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='200'), {2})
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='400'), {8})
        self.assertEqual(self.timeline(_usuario(USUARIO), conversacion_id='650'), {9})

    def test_timeline_por_numero_solo_trazas_visibles(self):
        self.assertEqual(self.timeline(_usuario(USUARIO), numero='59399'), {1, 2, 8})

    def test_timeline_del_webservice_solo_sus_api_keys(self):
        self.assertEqual(self.timeline(_usuario(USUARIO), numero='0999111'), {4})

    def test_timeline_superusuario_ve_cualquier_sesion(self):
        self.assertEqual(self.timeline(_usuario(ADMIN, superusuario=True), conversacion_id='300'), {3, 6})

    def test_timeline_con_error_no_expone_detalles(self):
        with mock.patch.object(TrazaMensajeIA, 'objects', mock.Mock(filter=mock.Mock(side_effect=RuntimeError('interno')))):
            with self.assertLogs(view_trazas.logger, 'ERROR'):
                respuesta = json.loads(self.pedir(_usuario(USUARIO), action='ver_timeline', conversacion_id='1').content)
        self.assertEqual(respuesta, {'result': False, 'message': 'No se pudo construir el timeline.'})

    def test_asesor_no_ve_trazas_de_la_sesion(self):
        asesor = _usuario(ASESOR)
        self.assertEqual(self.resumen(asesor), set())
        self.assertEqual(self.timeline(asesor, conversacion_id='300'), set())
        self.assertEqual(self.listado(asesor), (set(), set()))

    def test_listado_y_selector_como_dueno_o_supervisor_mas_sus_api_keys(self):
        trazas, sesiones = self.listado(_usuario(USUARIO))
        self.assertEqual(trazas, {1, 2, 4, 8, 9})
        self.assertEqual(sesiones, {1, 2, 4, 6})

    def test_listado_superusuario_completo(self):
        trazas, sesiones = self.listado(_usuario(ADMIN, superusuario=True))
        self.assertEqual(trazas, set(range(1, 11)))
        self.assertEqual(sesiones, set(range(1, 8)))

    def test_numero_escapado_para_js_en_el_onclick_del_listado(self):
        ruta = os.path.join(os.path.dirname(view_trazas.__file__), 'templates', 'whatsapp', 'trazas', 'listado.html')
        with open(ruta, encoding='utf-8') as archivo:
            fila = next(linea for linea in archivo if 'verTimeline({{' in linea)
        traza = SimpleNamespace(mensaje_id=None, conversacion_id=5, numero="');alert(1);//")
        html = Template(fila).render(Context({'t': traza}))
        self.assertIn('\\u0027', html)
        self.assertNotIn("');alert", html)
        self.assertNotIn('&#x27;', html)


if __name__ == '__main__':
    unittest.main()
