"""Pruebas del lote Huawei (`lote_huawei_ruta.patch`). La base de los providers OpenAI-compatibles respeta la versión
que trae (`.../v2` llama a `.../v2/chat/completions`) y sigue agregando `/v1` a las bases sin versión. El WebService, el
widget de chat y el chat de prueba resuelven el provider con `get_provider`: ya no mandan las keys de DeepSeek ni de
Huawei a Gemini u OpenAI. Base SQLite en memoria y red bloqueada; la llamada HTTP se simula en `httpx.Client.send`:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_huawei_ruta
"""
import json
import os
import socket
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import httpx  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from agents_ai.providers import get_provider  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import api_ia, chat_widget, view_chat_agente  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA  # noqa: E402

_entorno = {}
CLAVE = 'sk-prueba-falsa-0000'
BASE_V2 = 'https://api-ap-southeast-1.modelarts-maas.com/v2'
SIN_VERSION = 'https://api-ap-southeast-1.modelarts-maas.com'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
COMPLETADO = {'id': 'x', 'object': 'chat.completion', 'created': 0, 'model': 'm',
              'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'OK'}, 'finish_reason': 'stop'}],
              'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _sin_red(*args, **kwargs):
    raise AssertionError('Una prueba intentó salir a la red.')


class ConsultorFalso:
    """Sustituto de `AgenteConsultor`: guarda con qué provider, key, modelo y base_url lo construyeron."""
    llamadas = []

    def __init__(self, **kwargs):
        ConsultorFalso.llamadas.append(kwargs)
        self.model_name = kwargs.get('model_name')

    def consultar(self, pregunta, descripcion):
        return SimpleNamespace(respuesta='respuesta simulada', tokens_entrada=1, tokens_salida=1, tokens_total=2,
                               prompt_enviado='')

    consultar_con_listas = consultar


class SinRed(TestCase):
    def setUp(self):
        cache.clear()
        ConsultorFalso.llamadas = []
        parches = [mock.patch.object(socket.socket, 'connect', _sin_red),
                   mock.patch.object(socket.socket, 'connect_ex', _sin_red),
                   mock.patch.object(socket, 'create_connection', _sin_red),
                   mock.patch.object(socket, 'getaddrinfo', _sin_red)]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)


class BaseUrlTest(SinRed):
    def test_respeta_la_version_que_trae_la_base(self):
        huawei = get_provider(7)
        self.assertEqual(huawei._resolver_base_url(BASE_V2), BASE_V2)
        self.assertEqual(huawei._resolver_base_url(BASE_V2 + '/'), BASE_V2)
        self.assertEqual(huawei._resolver_base_url(' https://gateway.ejemplo.com/v1 '), 'https://gateway.ejemplo.com/v1')
        self.assertEqual(huawei._resolver_base_url('https://gateway.ejemplo.com/openai/v3'),
                         'https://gateway.ejemplo.com/openai/v3')

    def test_a_las_bases_sin_version_les_sigue_agregando_v1(self):
        self.assertEqual(get_provider(7)._resolver_base_url(SIN_VERSION), SIN_VERSION + '/v1')
        self.assertEqual(get_provider(6)._resolver_base_url(None), 'https://api.deepseek.com/v1')
        self.assertEqual(get_provider(8)._resolver_base_url(''), 'http://localhost:11434/v1')
        self.assertEqual(get_provider(7)._resolver_base_url('https://gateway.ejemplo.com/v1beta'),
                         'https://gateway.ejemplo.com/v1beta/v1')
        with self.assertRaises(ValueError):
            get_provider(7)._resolver_base_url('')

    def test_la_llamada_real_del_cliente_sale_a_la_ruta_correcta(self):
        peticiones = []

        def enviar(cliente, request, **kwargs):
            peticiones.append(request)
            return httpx.Response(200, json=COMPLETADO, request=request)

        casos = ((7, BASE_V2, BASE_V2 + '/chat/completions'),
                 (7, SIN_VERSION, SIN_VERSION + '/v1/chat/completions'),
                 (6, None, 'https://api.deepseek.com/v1/chat/completions'))
        with mock.patch.object(httpx.Client, 'send', new=enviar):
            for proveedor, base, esperada in casos:
                with self.subTest(proveedor=proveedor, base=base):
                    llm = get_provider(proveedor).get_llm(apikey=CLAVE, model_name='deepseek-v4.1-flash',
                                                          max_output_tokens=5, temperature=0, base_url=base)
                    llm.invoke('Responde solo: OK')
                    self.assertEqual((peticiones[-1].method, str(peticiones[-1].url)), ('POST', esperada))
                    self.assertEqual(json.loads(peticiones[-1].content)['model'], 'deepseek-v4.1-flash')


class ProveedorYModeloTest(SinRed):
    def test_nombre_y_modelo_por_defecto_salen_del_registro(self):
        esperado = {2: ('gemini', 'gemini-2.5-flash'), 3: ('openai', 'gpt-4o-mini'),
                    4: ('claude', 'claude-haiku-4-5-20251001'), 5: ('ollama', 'gpt-oss:20b'),
                    6: ('deepseek', 'deepseek-chat'), 7: ('huawei', 'DeepSeek-V3'), 8: ('ollama_local', 'llama3.1')}
        for proveedor, par in esperado.items():
            with self.subTest(proveedor=proveedor):
                self.assertEqual(api_ia._proveedor_y_modelo(SimpleNamespace(proveedor=proveedor, modelo='')), par)
        self.assertEqual(api_ia._proveedor_y_modelo(SimpleNamespace(proveedor=7, modelo='deepseek-v4.1-flash')),
                         ('huawei', 'deepseek-v4.1-flash'))
        with self.assertRaises(ValueError):
            api_ia._proveedor_y_modelo(SimpleNamespace(proveedor=1, modelo=''))


class RutasTest(SinRed):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create(username='duenio', first_name='Duenio', email='duenio@prueba.com',
                                             is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.usuario, nombre_empresa='Empresa de prueba')
        cls.huawei = cls.clave(7, base_url=BASE_V2, modelo='deepseek-v4.1-flash')
        cls.deepseek = cls.clave(6)
        cls.gemini = cls.clave(2, modelo='gemini-2.5-flash')
        cls.desconocida = cls.clave(1)

    @classmethod
    def clave(cls, proveedor, **extra):
        return ApiKeyIA.objects.create(perfil=cls.perfil, descripcion=CLAVE, alias=f'k{proveedor}', proveedor=proveedor,
                                       **extra)

    def agente_con(self, clave):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre=f'Agente {clave.proveedor}')
        agente.apikey.set([clave])
        return agente

    def setUp(self):
        super().setUp()
        parche = mock.patch('agents_ai.agente_consultor.AgenteConsultor', ConsultorFalso)
        parche.start()
        self.addCleanup(parche.stop)

    def webservice(self, clave, **datos):
        peticion = RequestFactory().post('/api/ia/consultar/', {'mensaje': 'hola', **datos},
                                         HTTP_AUTHORIZATION=f'Bearer {clave.webservice_token}')
        respuesta = api_ia.consultar_ia_view(peticion)
        return respuesta.status_code, json.loads(respuesta.content)

    def test_webservice_usa_el_provider_de_la_key(self):
        casos = ((self.huawei, 'huawei', 'deepseek-v4.1-flash', BASE_V2), (self.deepseek, 'deepseek', 'deepseek-chat', None),
                 (self.gemini, 'gemini', 'gemini-2.5-flash', None))
        for clave, nombre, modelo, base in casos:
            with self.subTest(proveedor=nombre):
                self.agente_con(clave)
                estado, cuerpo = self.webservice(clave)
                self.assertEqual(estado, 200, cuerpo)
                self.assertEqual((cuerpo['respuesta'], cuerpo['modelo']), ('respuesta simulada', modelo))
                llamada = ConsultorFalso.llamadas[-1]
                self.assertEqual((llamada['provider'], llamada['model_name'], llamada['base_url']), (nombre, modelo, base))

    def test_webservice_rechaza_un_proveedor_que_no_existe(self):
        self.agente_con(self.desconocida)
        estado, cuerpo = self.webservice(self.desconocida)
        self.assertEqual((estado, cuerpo['code']), (400, 'PROVEEDOR_NO_SOPORTADO'))
        self.assertEqual(ConsultorFalso.llamadas, [])

    def test_webservice_no_manda_la_imagen_de_huawei_ni_deepseek_a_otro_proveedor(self):
        for clave in (self.huawei, self.deepseek):
            with self.subTest(proveedor=clave.proveedor), \
                    mock.patch('langchain_community.chat_models.ChatOpenAI') as openai_cls, \
                    mock.patch('langchain_google_genai.ChatGoogleGenerativeAI') as gemini_cls:
                self.agente_con(clave)
                foto = SimpleUploadedFile('foto.png', PNG, content_type='image/png')
                estado, cuerpo = self.webservice(clave, archivo=foto)
                self.assertEqual(estado, 200, cuerpo)
                self.assertEqual((cuerpo['tipo_procesado'], cuerpo['respuesta']),
                                 ('imagen', 'Este agente no procesa imágenes por ahora.'))
                openai_cls.assert_not_called()
                gemini_cls.assert_not_called()

    def test_widget_de_chat_usa_el_provider_de_la_key(self):
        agente = self.agente_con(self.huawei)
        cuerpo = {'embed_key': chat_widget.generar_embed_key(agente.id), 'mensaje': 'hola', 'session_id': 'visita-1'}
        peticion = RequestFactory().post('/chat-widget/api/mensaje/', json.dumps(cuerpo), content_type='application/json')
        respuesta = chat_widget.widget_mensaje_view(peticion)
        datos = json.loads(respuesta.content)
        self.assertEqual(respuesta.status_code, 200, datos)
        self.assertEqual((datos['respuesta'], datos['modelo']), ('respuesta simulada', 'deepseek-v4.1-flash'))
        llamada = ConsultorFalso.llamadas[-1]
        self.assertEqual((llamada['provider'], llamada['base_url']), ('huawei', BASE_V2))

    def test_widget_de_chat_con_proveedor_desconocido_no_responde(self):
        agente = self.agente_con(self.desconocida)
        cuerpo = {'embed_key': chat_widget.generar_embed_key(agente.id), 'mensaje': 'hola'}
        peticion = RequestFactory().post('/chat-widget/api/mensaje/', json.dumps(cuerpo), content_type='application/json')
        respuesta = chat_widget.widget_mensaje_view(peticion)
        self.assertEqual(respuesta.status_code, 503)
        self.assertEqual(ConsultorFalso.llamadas, [])

    def test_chat_de_prueba_no_manda_la_imagen_de_huawei_ni_deepseek_a_otro_proveedor(self):
        for clave in (self.huawei, self.deepseek):
            with self.subTest(proveedor=clave.proveedor), \
                    mock.patch('langchain_community.chat_models.ChatOpenAI') as openai_cls, \
                    mock.patch('langchain_google_genai.ChatGoogleGenerativeAI') as gemini_cls:
                agente = self.agente_con(clave)
                foto = SimpleUploadedFile('foto.png', PNG, content_type='image/png')
                peticion = RequestFactory().post('/crm/entrenamiento/chat/', {'tipo': 'imagen', 'archivo': foto})
                datos = json.loads(view_chat_agente._handle_media(peticion, agente, 'sesion-1').content)
                self.assertEqual((datos['error'], datos['respuesta']), (False, 'Este agente no procesa imágenes por ahora.'))
                openai_cls.assert_not_called()
                gemini_cls.assert_not_called()

    def test_chat_de_prueba_con_proveedor_desconocido_avisa(self):
        agente = self.agente_con(self.desconocida)
        foto = SimpleUploadedFile('foto.png', PNG, content_type='image/png')
        peticion = RequestFactory().post('/crm/entrenamiento/chat/', {'tipo': 'imagen', 'archivo': foto})
        datos = json.loads(view_chat_agente._handle_media(peticion, agente, 'sesion-1').content)
        self.assertTrue(datos['error'])
        self.assertIn('no está soportado', datos['message'])
