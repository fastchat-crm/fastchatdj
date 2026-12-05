"""Pruebas de /consultas/ (core/consultas.py) y de la búsqueda de usuarios (docs/SEGURIDAD.md, 2.23).

Sin base de datos: usuarios en memoria y cualquier intento de abrir la base hace fallar la prueba.

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest core.test_consultas -v
"""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.models import AnonymousUser
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models import Q
from django.test import RequestFactory

from autenticacion.models import Usuario
from core import consultas
from whatsapp import permisos_sesion

YO, COMPANERO, AJENO = 7, 9, 8


def _cumple(fila, condicion):
    if isinstance(condicion, Q):
        resultados = [_cumple(fila, hijo) for hijo in condicion.children]
        cumple = any(resultados) if condicion.connector == Q.OR else all(resultados)
        return cumple != condicion.negated
    clave, esperado = condicion
    campo, _, operador = clave.partition('__')
    actual = getattr(fila, 'pk' if campo in ('id', 'pk') else campo)
    if operador == 'in':
        return actual in set(esperado)
    if operador in ('icontains', 'contains'):
        return str(esperado).lower() in str(actual or '').lower()
    return actual == esperado


class Consulta(list):
    def filter(self, *condiciones, **campos):
        condicion = Q(*condiciones, **campos)
        return Consulta(f for f in self if _cumple(f, condicion))

    def exclude(self, *condiciones, **campos):
        condicion = Q(*condiciones, **campos)
        return Consulta(f for f in self if not _cumple(f, condicion))

    def order_by(self, *campos):
        return self

    def distinct(self):
        return self


class Persona(SimpleNamespace):
    def full_name(self):
        return f'{self.first_name} {self.last_name}'

    def get_foto(self):
        return '/static/foto.png'


def _usuario(pk, superusuario=False):
    return SimpleNamespace(pk=pk, id=pk, is_superuser=superusuario, is_authenticated=True)


class ConsultasTest(unittest.TestCase):
    """YO comparte sesiones con COMPANERO; AJENO es de otra organización. Los tres se llaman Ana."""

    def setUp(self):
        self.accesos = []

        def bloquear(conexion):
            self.accesos.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        personas = Consulta([
            Persona(pk=YO, first_name='Ana', last_name='Propia', documento='0911111111', status=True),
            Persona(pk=COMPANERO, first_name='Ana', last_name='Equipo', documento='0922222222', status=True),
            Persona(pk=AJENO, first_name='Ana', last_name='Ajena', documento='0933333333', status=True),
        ])
        for parche in (
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear),
            mock.patch.object(Usuario, 'objects', personas),
            mock.patch.object(permisos_sesion, 'companeros_de_equipo',
                              side_effect=lambda u: {YO, COMPANERO} if u.pk == YO else {u.pk}),
        ):
            parche.start()
            self.addCleanup(parche.stop)

    def tearDown(self):
        self.assertEqual(self.accesos, [], 'Se intentó usar la base de datos')

    def pedir(self, usuario, metodo='get', **datos):
        request = getattr(RequestFactory(SERVER_NAME='127.0.0.1'), metodo)('/consultas/', datos)
        request.user = usuario
        return consultas.consultas(request)

    def buscar(self, usuario, q='ana'):
        respuesta = self.pedir(usuario, action='buscarusuario', q=q, tipo='')
        return respuesta.status_code, json.loads(respuesta.content)

    def test_anonimo_401(self):
        self.assertEqual(self.buscar(AnonymousUser()), (401, {'status': False, 'results': []}))

    def test_usuario_solo_ve_su_equipo_con_documento_enmascarado(self):
        estado, datos = self.buscar(_usuario(YO))
        self.assertEqual(estado, 200)
        self.assertEqual({r['id'] for r in datos['results']}, {YO, COMPANERO})
        self.assertEqual({r['documento'] for r in datos['results']}, {'•••1111', '•••2222'})

    def test_usuario_no_busca_por_documento(self):
        self.assertEqual(self.buscar(_usuario(YO), q='0922')[1]['results'], [])

    def test_superusuario_ve_todos_con_documento(self):
        datos = self.buscar(_usuario(1, superusuario=True))[1]
        self.assertEqual({r['id'] for r in datos['results']}, {YO, COMPANERO, AJENO})
        self.assertIn('0933333333', {r['documento'] for r in datos['results']})
        self.assertEqual([r['id'] for r in self.buscar(_usuario(1, superusuario=True), q='0933')[1]['results']], [AJENO])

    def test_sin_accion_accion_desconocida_400_y_post_405(self):
        for parametros in ({}, {'action': 'desconocida'}):
            respuesta = self.pedir(_usuario(YO), **parametros)
            self.assertEqual(respuesta.status_code, 400)
            self.assertEqual(json.loads(respuesta.content), {'result': 'bad', 'mensaje': 'Acción no válida.'})
        respuesta = self.pedir(_usuario(YO), 'post', action='buscarusuario')
        self.assertEqual((respuesta.status_code, respuesta['Allow']), (405, 'GET'))

    def test_error_interno_sin_detalle(self):
        with mock.patch.object(consultas, 'filtro_persona_select', side_effect=RuntimeError('detalle interno')):
            with self.assertLogs(consultas.logger, 'ERROR'):
                respuesta = self.pedir(_usuario(YO), action='buscarusuario', q='ana')
        self.assertEqual(json.loads(respuesta.content), {'result': 'bad', 'mensaje': 'Error al obtener los datos.'})


if __name__ == '__main__':
    unittest.main()
