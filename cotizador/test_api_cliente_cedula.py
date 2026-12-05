"""Pruebas de `/cotizador/api/cliente/<cedula>/` (docs/SEGURIDAD.md §2.21): solo edad y sexo,
clave del widget obligatoria, límites por IP y por cédula, y el mismo error si la cédula no
existe o si falla el proveedor.

Sin base de datos, sin Redis y sin salir a la red: los proveedores y el contador se simulan.
Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest cotizador.test_api_cliente_cedula -v
"""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

import requests
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import RequestFactory, override_settings

from cotizador import views
from cotizador.models import Plan
from crm.chat_widget import _resolver_embed_key, generar_embed_key
from crm.models import AgentesIA

CEDULA = '0912345678'
COMPLETA = {'data': {'edad': 34, 'sexo': 'F', 'nombres': 'Ana', 'apellidos': 'Pérez', 'email': 'ana@ejemplo.test',
                     'telefono': '0999999999', 'fecha_nacimiento': '1992-01-01'}}


def respuesta(cuerpo, status=200):
    return SimpleNamespace(status_code=status, headers={'content-type': 'application/json'}, json=lambda: cuerpo)


class _EscenarioCedula(unittest.TestCase):
    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.contador = {}

        def incr(clave, ttl=None, timeout=None):
            self.contador[clave] = self.contador.get(clave, 0) + 1
            return self.contador[clave]

        self.parchear(mock.patch('whatsapp.estado_compartido.incr', side_effect=incr))
        self.post = self.parchear(mock.patch.object(requests, 'post', return_value=respuesta(COMPLETA)))
        self.get = self.parchear(mock.patch.object(requests, 'get', return_value=respuesta(COMPLETA)))
        self.parchear(mock.patch.dict(os.environ, {'VIDANUEVA_PASS': 'clave-proveedor'}))
        self.clave = generar_embed_key(5)
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La vista intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def consultar(self, cedula=CEDULA, clave=None, ip='203.0.113.7', **cabeceras):
        if clave is None:
            clave = self.clave
        if clave:
            cabeceras['HTTP_X_EMBED_KEY'] = clave
        request = self.fabrica.get('/cotizador/api/cliente/{}/'.format(cedula), REMOTE_ADDR=ip, **cabeceras)
        return views.api_cliente_cedula(request, cedula)


class CedulaTest(_EscenarioCedula):
    def test_solo_devuelve_edad_y_sexo(self):
        r = self.consultar()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(r.content), {'ok': True, 'data': {'edad': 34, 'sexo': 'F'}})

    def test_sin_clave_o_con_clave_falsa_no_consulta_al_proveedor(self):
        for clave in ('', 'clave-falsa', self.clave + 'x'):
            with self.subTest(clave=clave[:12]):
                self.assertEqual(self.consultar(clave=clave).status_code, 403)
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_clave_atada_a_otro_origen_se_rechaza(self):
        clave = generar_embed_key(5, origins=['https://cliente.ejemplo.test'])
        self.assertEqual(self.consultar(clave=clave, HTTP_ORIGIN='https://otro.ejemplo.test').status_code, 403)
        self.assertEqual(self.consultar(clave=clave, HTTP_ORIGIN='https://cliente.ejemplo.test').status_code, 200)

    def test_no_existe_y_proveedor_caido_responden_igual(self):
        self.post.return_value = respuesta({'error': 'no encontrado'}, 404)
        self.get.return_value = respuesta({'mensaje': 'Cédula no registrada'})
        no_existe = self.consultar(cedula='0911111111')
        self.post.side_effect = requests.ConnectionError('caído')
        self.get.side_effect = requests.ConnectionError('caído')
        caido = self.consultar(cedula='0922222222')
        self.assertEqual((no_existe.status_code, no_existe.content), (caido.status_code, caido.content))
        self.assertNotIn('caído', caido.content.decode('utf-8'))

    def test_cedula_con_formato_invalido_no_consulta(self):
        for cedula in ('123', 'abcdefghij', '09123456789'):
            with self.subTest(cedula=cedula):
                self.assertEqual(self.consultar(cedula=cedula).status_code, 404)
        self.post.assert_not_called()
        self.get.assert_not_called()

    def test_limite_por_ip(self):
        for i in range(views._LIMITE_IP[0]):
            self.assertEqual(self.consultar(cedula='09000000{:02d}'.format(i)).status_code, 200)
        self.assertEqual(self.consultar(cedula='0900000099').status_code, 429)
        self.assertEqual(self.consultar(cedula='0900000099', ip='198.51.100.1').status_code, 200)

    def test_limite_por_cedula_aunque_cambie_la_ip(self):
        for i in range(views._LIMITE_CEDULA[0]):
            self.assertEqual(self.consultar(ip='198.51.100.{}'.format(i)).status_code, 200)
        self.assertEqual(self.consultar(ip='198.51.100.200').status_code, 429)
        self.assertFalse(any(CEDULA in clave for clave in self.contador))


def _cumple(agente, campos):
    """filter() en memoria: los campos `herramientas__*` deben cumplirse en la misma herramienta."""
    if any(getattr(agente, k) != v for k, v in campos.items() if not k.startswith('herramientas__')):
        return False
    de_herramienta = {k[len('herramientas__'):]: v for k, v in campos.items() if k.startswith('herramientas__')}
    if not de_herramienta:
        return True
    return any(all(h.nombre.lower().startswith(v.lower()) if k == 'nombre__istartswith' else getattr(h, k) == v
                   for k, v in de_herramienta.items()) for h in agente.herramientas)


class Agentes:
    def __init__(self, filas):
        self.filas = filas

    def filter(self, **campos):
        return Agentes([a for a in self.filas if _cumple(a, campos)])

    def distinct(self):
        return self

    def order_by(self, *campos):
        return Agentes(sorted(self.filas, key=lambda a: a.id))

    def first(self):
        return self.filas[0] if self.filas else None


SITIO = 'https://mensajeria.ejemplo.test'
COTIZAR = SimpleNamespace(nombre='cotizar_planes', status=True)


def agente(pk, empresa, herramientas=()):
    return SimpleNamespace(id=pk, pk=pk, status=True, perfil_id=empresa, herramientas=list(herramientas))


class AgenteCotizadorTest(_EscenarioCedula):
    """`/cotizador/?agente_id=`: solo agentes de la empresa del cotizador con herramienta de cotizar;
    en cualquier otro caso el agente por defecto, y la clave queda atada a `URL_GENERAL`."""

    def setUp(self):
        super().setUp()
        ajustes = override_settings(URL_GENERAL=SITIO)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.agentes = [agente(10, 1, [COTIZAR]), agente(11, 1, [COTIZAR]), agente(12, 1),
                        agente(20, 2, [COTIZAR]), agente(13, 1, [SimpleNamespace(nombre='cotizar_x', status=False)])]
        self.parchear(mock.patch.object(AgentesIA, 'objects', SimpleNamespace(filter=lambda **c: Agentes(self.agentes).filter(**c))))
        planes = mock.Mock()
        planes.filter.side_effect = lambda **c: mock.Mock(exists=mock.Mock(return_value=c.get('empresa_id') == 1))
        self.parchear(mock.patch.object(Plan, 'objects', planes))
        self.contexto = {}
        self.parchear(mock.patch.object(views, 'render', side_effect=lambda r, t, c: self.contexto.update(c) or mock.Mock(status_code=200)))

    def pagina(self, **params):
        views.cotizador_view(self.fabrica.get('/cotizador/', data=dict(empresa_id=1, **params)))
        return self.contexto['chat_embed_key']

    def agente_de(self, clave):
        return _resolver_embed_key(clave)['a']

    def test_agente_propio_valido_se_usa(self):
        self.assertEqual(self.agente_de(self.pagina(agente_id=11)), 11)

    def test_ajeno_inexistente_o_sin_cotizar_usan_el_por_defecto_igual(self):
        por_defecto = self.pagina()
        for agente_id in (20, 99999, 12, 13, 'abc'):
            with self.subTest(agente_id=agente_id):
                self.assertEqual(self.agente_de(self.pagina(agente_id=agente_id)), self.agente_de(por_defecto))
        self.assertEqual(self.agente_de(por_defecto), 10)

    def test_empresa_sin_planes_no_tiene_agente(self):
        views.cotizador_view(self.fabrica.get('/cotizador/', data={'empresa_id': 2, 'agente_id': 20}))
        self.assertEqual(self.contexto['chat_embed_key'], '')

    def test_clave_atada_al_sitio_y_rechazada_desde_otro_origen(self):
        clave = self.pagina()
        self.assertEqual(_resolver_embed_key(clave)['o'], [SITIO])
        self.assertEqual(self.consultar(clave=clave, HTTP_ORIGIN='https://otro.ejemplo.test').status_code, 403)
        self.assertEqual(self.consultar(clave=clave, HTTP_REFERER='https://otro.ejemplo.test/cotizador/').status_code, 403)
        self.assertEqual(self.consultar(clave=clave, HTTP_REFERER=SITIO + '/cotizador/').status_code, 200)


class SeguimientoWidgetTest(_EscenarioCedula):
    """Referer comparado por esquema y host, y nombre del lead recortado en el servidor."""

    def test_referer_que_solo_empieza_igual_se_rechaza(self):
        clave = generar_embed_key(5, origins=[SITIO])
        for referer in (SITIO + '.otro-dominio.test/cotizador/', 'https://mensajeria.ejemplo.test@otro.test/',
                        'http://mensajeria.ejemplo.test/cotizador/', 'no es una url'):
            with self.subTest(referer=referer):
                self.assertEqual(self.consultar(clave=clave, HTTP_REFERER=referer).status_code, 403)
        self.assertEqual(self.consultar(clave=clave, HTTP_REFERER='https://MENSAJERIA.ejemplo.test/x').status_code, 200)

    def test_nombre_del_lead_recortado_a_120(self):
        from crm.chat_widget import _datos_lead
        self.assertEqual(len(_datos_lead({'nombre': 'x' * 300}, '', '', 'hola')['nombre']), 120)
        self.assertEqual(_datos_lead({'nombre': '  Ana  '}, 'a@b.test', '', 'hola')['nombre'], 'Ana')
        self.assertEqual(_datos_lead({}, '', '', 'hola')['nombre'], '')


if __name__ == '__main__':
    unittest.main()
