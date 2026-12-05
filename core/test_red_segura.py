"""Protección contra SSRF en las llamadas HTTP a URLs del usuario (lote SSRF): resolución previa, bloqueo de
direcciones internas, IP fijada (sin DNS rebinding), sin redirecciones y sin proxies del entorno. Sin red: el DNS y la
conexión están simulados.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py core.test_red_segura
"""
import os
import socket
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import requests  # noqa: E402
from django.core import checks  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from core import red_segura  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def dns(*ips):
    def resolver(host, puerto, *args, **kwargs):
        return [(socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, puerto)) for ip in ips]
    return mock.patch.object(red_segura.socket, 'getaddrinfo', side_effect=resolver)


class Respuesta:
    status_code = 302
    headers = {'Location': 'http://169.254.169.254/latest/meta-data/'}


class Bloqueos(SimpleTestCase):
    def test_ips_internas_y_metadatos(self):
        for ip in ('127.0.0.1', '10.0.0.5', '172.16.3.4', '192.168.1.1', '169.254.169.254', '0.0.0.0', '::1',
                   'fe80::1', 'fd00:ec2::254', '::ffff:127.0.0.1', '224.0.0.1', '100.64.0.1'):
            with dns(ip), self.assertRaises(red_segura.DestinoBloqueado, msg=ip):
                red_segura.resolver_destino_seguro('https://api.ejemplo.test/x')

    def test_ip_literal_y_nombres_bloqueados(self):
        for url in ('http://127.0.0.1/', 'http://[::1]:8000/', 'http://localhost/', 'http://metadata.google.internal/',
                    'ftp://ejemplo.test/', 'file:///etc/passwd', 'http:///sin-host', 'http://ejemplo.test:99999/'):
            with self.assertRaises(red_segura.DestinoBloqueado, msg=url):
                red_segura.resolver_destino_seguro(url)

    def test_si_alguna_ip_es_interna_se_bloquea(self):
        with dns('93.184.216.34', '10.0.0.1'), self.assertRaises(red_segura.DestinoBloqueado):
            red_segura.resolver_destino_seguro('https://mixto.test/')

    def test_dns_que_no_resuelve(self):
        with mock.patch.object(red_segura.socket, 'getaddrinfo', side_effect=socket.gaierror('x')):
            with self.assertRaises(red_segura.DestinoBloqueado):
                red_segura.resolver_destino_seguro('https://no-existe.test/')

    def test_sin_resolver_solo_si_se_permite(self):
        with mock.patch.object(red_segura.socket, 'getaddrinfo', side_effect=socket.gaierror('x')):
            self.assertEqual(red_segura.resolver_destino_seguro('https://aun-no.test/', permitir_sin_resolver=True),
                             ('aun-no.test', None))
        with dns('10.1.2.3'), self.assertRaises(red_segura.DestinoBloqueado):
            red_segura.resolver_destino_seguro('https://interno.test/', permitir_sin_resolver=True)

    def test_publica_pasa(self):
        with dns('93.184.216.34'):
            self.assertEqual(red_segura.resolver_destino_seguro('https://API.Ejemplo.test./x'),
                             ('api.ejemplo.test', '93.184.216.34'))

    def test_es_request_exception(self):
        self.assertTrue(issubclass(red_segura.DestinoBloqueado, requests.RequestException))
        self.assertTrue(issubclass(red_segura.DestinoBloqueado, ValueError))


class IpFijada(SimpleTestCase):
    def test_conecta_a_la_ip_validada_con_host_y_sni(self):
        vistos = {}

        def enviar(adaptador, request, **kwargs):
            vistos['url'] = request.url
            vistos['host'] = request.headers['Host']
            vistos['pool'] = dict(adaptador.poolmanager.connection_pool_kw)
            vistos['redirecciones'] = kwargs.get('allow_redirects')
            r = requests.Response()
            r.status_code = 200
            r._content = b'{}'
            r.request = request
            return r

        with dns('93.184.216.34'), mock.patch.object(red_segura._AdaptadorIpFija.__mro__[1], 'send', autospec=True,
                                                     side_effect=enviar):
            resp = red_segura.peticion_segura('GET', 'https://api.ejemplo.test:8443/v1?a=1', timeout=5,
                                              allow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(vistos['url'], 'https://93.184.216.34:8443/v1?a=1')
        self.assertEqual(vistos['host'], 'api.ejemplo.test:8443')
        self.assertEqual(vistos['pool']['server_hostname'], 'api.ejemplo.test')
        self.assertEqual(vistos['pool']['assert_hostname'], 'api.ejemplo.test')

    def test_un_cambio_de_dns_despues_de_validar_no_cambia_la_ip(self):
        respuestas = iter([['93.184.216.34'], ['127.0.0.1']])
        vistos = []

        def resolver(host, puerto, *a, **k):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, puerto)) for ip in next(respuestas)]

        def enviar(adaptador, request, **kwargs):
            vistos.append(request.url)
            r = requests.Response()
            r.status_code = 200
            r.request = request
            return r

        with mock.patch.object(red_segura.socket, 'getaddrinfo', side_effect=resolver), \
                mock.patch.object(red_segura._AdaptadorIpFija.__mro__[1], 'send', autospec=True, side_effect=enviar):
            red_segura.peticion_segura('GET', 'http://cambia.test/')
        self.assertEqual(vistos, ['http://93.184.216.34/'])

    def test_sin_redirecciones_ni_proxies(self):
        with dns('93.184.216.34'), mock.patch.object(requests.Session, 'request', autospec=True, return_value=Respuesta()) as pedir:
            resp = red_segura.peticion_segura('POST', 'https://hook.test/', json={}, allow_redirects=True)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(pedir.call_args.kwargs['allow_redirects'])
        self.assertFalse(pedir.call_args.args[0].trust_env)


class Usos(SimpleTestCase):
    def test_todos_los_llamados_con_url_del_usuario_usan_peticion_segura(self):
        for ruta, viejo in (('crm/motor_flujo_chatbot.py', 'requests.request('),
                            ('automatizacion/motor.py', 'requests.post(url'),
                            ('crm/acciones_fin.py', 'requests.post(url'),
                            ('whatsapp/webhooks_salientes.py', 'requests.post(wh.url'),
                            ('crm/herramientas_http.py', 'requests.request(metodo_actual'),
                            ('crm/models.py', 'requests.get(d.enlace'),
                            ('crm/models.py', 'requests.get(detalle.enlace'),
                            ('agents_ai/rag/indexador.py', 'requests.get(detalle.enlace'),
                            ('agents_ai/rag/colecciones.py', 'requests.get(fuente.enlace'),
                            ('crm/funciones_chatbot.py', 'requests.post(base_url'),
                            ('crm/funciones_chatbot.py', "requests.get(url, params={'cedula'")):
            fuente = leer(ruta)
            self.assertIn('peticion_segura(', fuente, ruta)
            self.assertNotIn(viejo, fuente, ruta)

    def test_paso_http_del_flujo_bloquea_metadatos(self):
        from crm.motor_flujo_chatbot import ejecutar_http
        nodo = SimpleNamespace(id=1, config={'metodo': 'GET', 'path': '/latest/meta-data/'},
                               endpoint=SimpleNamespace(base_url='http://169.254.169.254', headers_default={},
                                                        credencial=None, timeout_seg=5))
        with mock.patch.object(requests.Session, 'request', side_effect=AssertionError('salió a la red')):
            etiqueta, _cuerpo, status, error = ejecutar_http(nodo, {})
        self.assertEqual((etiqueta, status), ('error', 0))
        self.assertIn('DestinoBloqueado', error)

    def test_webhook_de_automatizacion_bloquea_red_interna(self):
        from automatizacion import motor
        accion = SimpleNamespace(parametros={'url': 'http://10.0.0.7/hook'})
        funcion = next(getattr(motor, n) for n in dir(motor) if n.startswith('_accion_webhook'))
        with mock.patch.object(requests.Session, 'request', side_effect=AssertionError('salió a la red')):
            ok, mensaje = funcion(accion, {})
        self.assertFalse(ok)
        self.assertIn('bloqueado', mensaje)

    def test_checks(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])

    def test_timeout_por_defecto(self):
        with dns('93.184.216.34'), mock.patch.object(requests.Session, 'request', autospec=True, return_value=Respuesta()) as pedir:
            red_segura.peticion_segura('GET', 'https://a.test/')
            self.assertEqual(pedir.call_args.kwargs['timeout'], (5, 15))
            red_segura.peticion_segura('GET', 'https://a.test/', timeout=3)
            self.assertEqual(pedir.call_args.kwargs['timeout'], 3)

    def test_adaptador_fija_sni_al_crear_el_pool(self):
        adaptador = red_segura._AdaptadorIpFija('api.ejemplo.test', '93.184.216.34')
        self.assertEqual(adaptador.poolmanager.connection_pool_kw['server_hostname'], 'api.ejemplo.test')
        self.assertEqual(adaptador.poolmanager.connection_pool_kw['assert_hostname'], 'api.ejemplo.test')

    def test_base_url_de_proveedores_validada_al_guardar(self):
        fuente = leer('crm/forms.py')
        self.assertIn("elif base_url and not (proveedor == 8 and self._es_administrador()):", fuente)
        self.assertIn('resolver_destino_seguro(base_url, permitir_sin_resolver=True)', fuente)
        self.assertIn("La Base URL debe empezar con https://.", fuente)

    def test_fuente_rag_a_red_interna_no_sale(self):
        detalle = SimpleNamespace(enlace='http://169.254.169.254/latest/', requiere_token=False, token_autorizacion='',
                                  tipo_dato_enlace=1)
        with mock.patch.object(requests.Session, 'request', side_effect=AssertionError('salió a la red')):
            with self.assertRaises(red_segura.DestinoBloqueado):
                red_segura.peticion_segura('GET', detalle.enlace, timeout=30)


class BaseUrlDeIaEnCadaUso(SimpleTestCase):
    def test_get_llm_y_embeddings_validan_en_cada_uso(self):
        from agents_ai.providers import get_provider
        proveedor = get_provider('openai')
        with dns('10.9.8.7'), mock.patch('langchain_openai.ChatOpenAI', side_effect=AssertionError('construyó')):
            with self.assertRaises(red_segura.DestinoBloqueado):
                proveedor.get_llm('sk-falsa', 'gpt-4o-mini', 10, 0.1, 'https://rebind.test/v1')
            with self.assertRaises(red_segura.DestinoBloqueado):
                proveedor.get_embeddings('sk-falsa', base_url='https://rebind.test/v1')

    def test_ollama_local_solo_si_es_del_administrador(self):
        from agents_ai.providers import base
        ollama = SimpleNamespace(name='ollama_local')
        with dns('127.0.0.1'):
            with mock.patch.object(base, '_ollama_local_del_administrador', return_value=True):
                base.validar_base_url_en_uso(ollama, 'http://localhost:11434')
            with mock.patch.object(base, '_ollama_local_del_administrador', return_value=False):
                with self.assertRaises(red_segura.DestinoBloqueado):
                    base.validar_base_url_en_uso(ollama, 'http://ollama.test:11434')
            with self.assertRaises(red_segura.DestinoBloqueado):
                base.validar_base_url_en_uso(SimpleNamespace(name='openai'), 'https://x.test/')
        base.validar_base_url_en_uso(SimpleNamespace(name='openai'), None)

    def test_imagenes_por_url(self):
        from core import funciones_adicionales as fa
        fuente = leer('core/funciones_adicionales.py')
        self.assertEqual(fuente.count("peticion_segura('GET', image_url, timeout=(5, 15))"), 2)
        with dns('169.254.169.254'), self.assertRaises(red_segura.DestinoBloqueado):
            fa.get_image_as_base64('http://imagen.test/a.png')

    def test_script_de_solo_lectura(self):
        fuente = leer('scripts/listar_base_url_inseguras.py')
        self.assertNotIn('.save(', fuente)
        self.assertNotIn('.update(', fuente)
        self.assertNotIn('base_url}', fuente)

