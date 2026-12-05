"""Pruebas de `scripts/registrar_clave_ia.py` con la base en memoria y la red bloqueada: nunca tocan datos reales ni
llaman a un proveedor. La respuesta HTTP se simula en `httpx.Client.send`, debajo del cliente real de la plataforma
(`_construir_llm_prueba` -> `HuaweiProvider.get_llm` -> ChatOpenAI -> openai):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_registrar_clave_ia
"""
import contextlib
import io
import json
import logging
import os
import shutil
import socket
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import httpx  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import TestCase  # noqa: E402

from agents_ai.providers import get_provider  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, PerfilNegocioIA, PrecioModeloIA  # noqa: E402
from scripts import registrar_clave_ia as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

CLAVE_FALSA = 'sk-prueba-falsa-0000'
CLAVE_GUARDADA = 'sk-prueba-falsa-guardada-9999'
MODELO = 'deepseek-v4.1-flash'
BASE_URL = 'https://api-ap-southeast-1.modelarts-maas.com/v2'
ALIAS = 'Huawei MaaS plataforma'
RESPUESTA_CRUDA = 'texto-crudo-del-proveedor'
NOMBRE_ARCHIVO = 'clave_privada_huawei.txt'
BASICOS = ('--proveedor', '7', '--modelo', MODELO, '--base-url', BASE_URL, '--alias', ALIAS)


def _sin_red(*args, **kwargs):
    raise AssertionError('Una prueba intentó salir a la red.')


def completado(contenido=RESPUESTA_CRUDA):
    return {'id': 'prueba', 'object': 'chat.completion', 'created': 0, 'model': MODELO,
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': contenido}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 5, 'completion_tokens': 1, 'total_tokens': 6}}


class RespuestaSimulada:
    """Sustituto de `httpx.Client.send`: guarda cada petición y devuelve la respuesta indicada, sin salir a la red."""

    def __init__(self, estado=200, cuerpo=None, error=None):
        self.estado, self.cuerpo, self.error, self.peticiones = estado, cuerpo, error, []

    def __call__(self, request, **kwargs):
        self.peticiones.append(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.estado, json=self.cuerpo if self.cuerpo is not None else completado(),
                              headers={'x-should-retry': 'false'}, request=request)


class _Registros(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lineas = []

    def emit(self, record):
        self.lineas.append(self.format(record))


class RegistrarClaveIATest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        cache.clear()
        parches = [mock.patch.object(socket.socket, 'connect', _sin_red),
                   mock.patch.object(socket.socket, 'connect_ex', _sin_red),
                   mock.patch.object(socket, 'create_connection', _sin_red),
                   mock.patch.object(socket, 'getaddrinfo', _sin_red)]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        self.secretos = [CLAVE_FALSA, RESPUESTA_CRUDA, self.directorio]
        self.archivo = self.archivo_clave(CLAVE_FALSA)

    def archivo_clave(self, contenido, permisos=0o600, nombre=NOMBRE_ARCHIVO):
        ruta = os.path.join(self.directorio, nombre)
        with open(ruta, 'w', encoding='utf-8') as archivo:
            archivo.write(contenido + '\n')
        os.chmod(ruta, permisos)
        self.secretos.append(nombre)
        return ruta

    def correr(self, *argumentos, archivo=None, simulada=None, depurar_sql=False):
        """Corre el script y comprueba que ni stdout, ni stderr, ni los logs (nivel DEBUG) muestren un secreto."""
        salida, errores, registros = io.StringIO(), io.StringIO(), _Registros()
        raiz = logging.getLogger()
        nivel = raiz.level
        raiz.addHandler(registros)
        raiz.setLevel(logging.DEBUG)
        connection.force_debug_cursor = depurar_sql
        try:
            with contextlib.ExitStack() as pila:
                if simulada is not None:
                    pila.enter_context(mock.patch.object(httpx.Client, 'send', new=simulada))
                pila.enter_context(contextlib.redirect_stdout(salida))
                pila.enter_context(contextlib.redirect_stderr(errores))
                codigo = script.main(['--archivo-clave', archivo or self.archivo, *argumentos])
        finally:
            connection.force_debug_cursor = False
            raiz.removeHandler(registros)
            raiz.setLevel(nivel)
        todo = '\n'.join([salida.getvalue(), errores.getvalue(), *registros.lineas])
        for secreto in self.secretos:
            self.assertNotIn(secreto, todo)
        return codigo, salida.getvalue()

    def global_existente(self, clave=CLAVE_GUARDADA, alias=ALIAS, proveedor=7, **extra):
        self.secretos.append(clave)
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=clave, alias=alias, proveedor=proveedor,
                                       modelo=MODELO, base_url=BASE_URL, **extra)

    def test_rechaza_archivos_que_el_grupo_u_otros_pueden_usar(self):
        for permisos in (0o640, 0o604, 0o644, 0o660, 0o606, 0o620, 0o602):
            with self.subTest(permisos=oct(permisos)):
                archivo = self.archivo_clave(CLAVE_FALSA, permisos)
                codigo, texto = self.correr(*BASICOS, '--aplicar', archivo=archivo)
                self.assertEqual(codigo, 2)
                self.assertIn(f'permisos {permisos:o}', texto)
                self.assertIn('chmod 600', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)

    def test_acepta_600_y_400(self):
        for permisos in (0o600, 0o400):
            with self.subTest(permisos=oct(permisos)):
                archivo = self.archivo_clave(CLAVE_FALSA, permisos, nombre=f'clave_{permisos:o}.txt')
                codigo, texto = self.correr(*BASICOS, archivo=archivo)
                self.assertEqual(codigo, 0)
                self.assertIn(f'archivo con permisos {permisos:o}', texto)

    def test_rechaza_lo_que_no_es_un_archivo_regular(self):
        enlace = os.path.join(self.directorio, 'enlace_a_la_clave.txt')
        os.symlink(self.archivo, enlace)
        fifo = os.path.join(self.directorio, 'tuberia_clave')
        os.mkfifo(fifo, 0o600)
        self.secretos += ['enlace_a_la_clave.txt', 'tuberia_clave']
        casos = ((enlace, 'enlace simbólico'), (self.directorio, 'no es un archivo regular'),
                 (fifo, 'no es un archivo regular'), (os.path.join(self.directorio, 'no_esta.txt'), 'no existe'))
        for ruta, mensaje in casos:
            with self.subTest(mensaje=mensaje):
                codigo, texto = self.correr(*BASICOS, '--aplicar', archivo=ruta)
                self.assertEqual(codigo, 2)
                self.assertIn(mensaje, texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)

    def test_rechaza_un_archivo_vacio_o_con_mas_de_una_clave(self):
        for contenido, mensaje in (('', 'vacío'), (f'{CLAVE_FALSA}\notra-linea', 'una sola línea'),
                                   ('sk-prueba falsa', 'una sola línea')):
            with self.subTest(mensaje=mensaje):
                codigo, texto = self.correr(*BASICOS, archivo=self.archivo_clave(contenido))
                self.assertEqual(codigo, 2)
                self.assertIn(mensaje, texto)

    def test_la_vista_previa_no_escribe_nada_y_enmascara_la_clave(self):
        simulada = RespuestaSimulada()
        codigo, texto = self.correr(*BASICOS, simulada=simulada)
        self.assertEqual(codigo, 0)
        self.assertIn('Modo vista previa: no se escribió nada', texto)
        for esperado in ('Proveedor: 7 · HUAWEI MAAS (huawei)', f'Modelo: {MODELO}', f'Base URL: {BASE_URL}',
                         f'Alias: {ALIAS}', 'Clave: ****0000 (archivo con permisos 600)',
                         'Acción: se crea una key global nueva.'):
            self.assertIn(esperado, texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)
        self.assertEqual(simulada.peticiones, [])

    def test_aplicar_crea_la_global_activa_no_predeterminada_sin_red(self):
        simulada = RespuestaSimulada()
        codigo, texto = self.correr(*BASICOS, '--aplicar', simulada=simulada, depurar_sql=True)
        self.assertEqual(codigo, 0)
        key = ApiKeyIA.objects.get()
        self.assertIn(f'APLICADO: key global id {key.id} creada', texto)
        self.assertEqual((key.perfil_id, key.es_global, key.estado, key.es_default, key.usar_para_embeddings),
                         (None, True, True, False, False))
        self.assertEqual((key.proveedor, key.modelo, key.base_url, key.alias), (7, MODELO, BASE_URL, ALIAS))
        self.assertEqual(key.descripcion, CLAVE_FALSA)
        self.assertIsNone(key.clave_respaldo_id)
        self.assertIsNone(key.tope_tokens)
        self.assertTrue(key.status)
        self.assertFalse(AgentesIA.objects.filter(apikey=key).exists())
        self.assertTrue(key.webservice_token)
        self.assertNotIn(key.webservice_token, texto)
        self.assertEqual(simulada.peticiones, [])

    def test_es_idempotente(self):
        self.correr(*BASICOS, '--aplicar')
        for alias in (ALIAS, ALIAS.upper()):
            with self.subTest(alias=alias):
                codigo, texto = self.correr('--proveedor', 'huawei', '--modelo', MODELO, '--base-url', BASE_URL,
                                            '--alias', alias, '--aplicar')
                self.assertEqual(codigo, 0)
                self.assertIn('ya tiene ese alias y proveedor y es igual a esta', texto)
                self.assertIn('Nada que aplicar', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 1)

    def test_si_existe_distinta_avisa_y_solo_la_actualiza_con_reemplazar_clave(self):
        existente = self.global_existente(estado=False, es_default=True, msgerror='fallo anterior', tope_tokens=500)
        codigo, texto = self.correr(*BASICOS)
        self.assertEqual(codigo, 0)
        self.assertIn(f'la key global id {existente.id} ya tiene ese alias y proveedor y cambiaría: clave, estado', texto)
        codigo, texto = self.correr(*BASICOS, '--aplicar')
        self.assertEqual(codigo, 2)
        self.assertIn('No se aplicó: usa --reemplazar-clave', texto)
        existente.refresh_from_db()
        self.assertEqual((existente.descripcion, existente.estado), (CLAVE_GUARDADA, False))
        codigo, texto = self.correr(*BASICOS, '--aplicar', '--reemplazar-clave', depurar_sql=True)
        self.assertEqual(codigo, 0)
        self.assertIn(f'APLICADO: key global id {existente.id} actualizada', texto)
        existente.refresh_from_db()
        self.assertEqual((existente.descripcion, existente.estado, existente.msgerror), (CLAVE_FALSA, True, None))
        self.assertEqual((existente.es_default, existente.tope_tokens, existente.es_global), (True, 500, True))
        self.assertEqual(ApiKeyIA.objects.count(), 1)

    def test_solo_cuenta_una_global_activa_del_mismo_proveedor(self):
        usuario = Usuario.objects.create(username='duenio', email='duenio@prueba.com')
        perfil = PerfilNegocioIA.objects.create(usuario=usuario, nombre_empresa='Empresa de prueba')
        self.global_existente(proveedor=6)
        self.global_existente(clave='sk-prueba-falsa-borrada-1111', status=False)
        self.secretos.append('sk-prueba-falsa-perfil-2222')
        ApiKeyIA.objects.create(perfil=perfil, descripcion='sk-prueba-falsa-perfil-2222', alias=ALIAS, proveedor=7)
        codigo, texto = self.correr(*BASICOS, '--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('creada', texto)
        self.assertEqual(ApiKeyIA.objects.filter(es_global=True, proveedor=7, status=True).count(), 1)

    def test_con_varias_globales_iguales_no_aplica(self):
        primera, segunda = self.global_existente(), self.global_existente(clave='sk-prueba-falsa-otra-3333')
        codigo, texto = self.correr(*BASICOS, '--aplicar', '--reemplazar-clave')
        self.assertEqual(codigo, 2)
        self.assertIn(f'ids {primera.id}, {segunda.id}', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 2)

    def test_acepta_el_proveedor_por_numero_o_nombre(self):
        for valor in ('7', 'huawei', 'HUAWEI MAAS', 'huawei-maas', ' Huawei_MaaS '):
            with self.subTest(valor=valor):
                codigo, texto = self.correr('--proveedor', valor, *BASICOS[2:])
                self.assertEqual(codigo, 0)
                self.assertIn('Proveedor: 7 · HUAWEI MAAS', texto)
        codigo, texto = self.correr('--proveedor', 'noexiste', *BASICOS[2:])
        self.assertEqual(codigo, 2)
        self.assertIn('Proveedor desconocido', texto)
        self.assertIn('7 (HUAWEI MAAS)', texto)
        self.assertNotIn('noexiste', texto)

    def test_valida_modelo_y_base_url_como_el_formulario(self):
        casos = (
            (('--proveedor', '6', '--modelo', 'gpt-4o', '--alias', ALIAS), 'debe empezar con "deepseek-"'),
            (('--proveedor', '7', '--modelo', MODELO, '--alias', ALIAS), 'requiere la base_url'),
            (('--proveedor', '7', '--modelo', MODELO, '--base-url', 'http://api.ejemplo.com/v2', '--alias', ALIAS),
             'URL válida con https'),
            (('--proveedor', '7', '--modelo', 'deepseek v4', '--base-url', BASE_URL, '--alias', ALIAS), 'sin espacios'),
            (('--proveedor', '7', '--modelo', MODELO, '--base-url', BASE_URL, '--alias', 'a' * 101),
             'La key no pasa la validación de ApiKeyIA'),
        )
        for argumentos, mensaje in casos:
            with self.subTest(mensaje=mensaje):
                codigo, texto = self.correr(*argumentos, '--aplicar')
                self.assertEqual(codigo, 2)
                self.assertIn(mensaje, texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)
        codigo, texto = self.correr('--proveedor', '3', '--modelo', 'gpt-4o-mini', '--base-url', BASE_URL,
                                    '--alias', 'OpenAI plataforma', '--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('no usa base_url', texto)
        self.assertEqual(ApiKeyIA.objects.get().base_url, '')

    def test_faltan_opciones_o_sobran_argumentos_sin_mostrarlos(self):
        codigo, texto = self.correr('--proveedor', '7', '--modelo', MODELO, '--base-url', BASE_URL)
        self.assertEqual((codigo, 'Faltan opciones obligatorias: --alias.' in texto), (2, True))
        codigo, texto = self.correr(*BASICOS, CLAVE_FALSA)
        self.assertEqual((codigo, 'no se reconocen' in texto), (2, True))
        codigo, texto = self.correr(*BASICOS, '--alias')
        self.assertEqual((codigo, 'Falta el valor de una opción' in texto), (2, True))
        self.assertEqual(ApiKeyIA.objects.count(), 0)

    def test_muestra_la_url_final_que_arma_la_plataforma_y_avisa_si_no_respeta_la_version(self):
        url_final = get_provider(7)._resolver_base_url(BASE_URL) + '/chat/completions'
        codigo, texto = self.correr(*BASICOS)
        self.assertEqual(codigo, 0)
        self.assertIn(f'URL final del chat: {url_final}', texto)
        self.assertEqual('la plataforma agrega /v1' in texto, url_final != BASE_URL + '/chat/completions')
        sin_version = 'https://api-ap-southeast-1.modelarts-maas.com'
        codigo, texto = self.correr('--proveedor', '7', '--modelo', MODELO, '--base-url', sin_version, '--alias', ALIAS)
        self.assertEqual(codigo, 0)
        self.assertIn(f'URL final del chat: {sin_version}/v1/chat/completions', texto)
        self.assertNotIn('la plataforma agrega /v1', texto)

    def test_probar_usa_el_cliente_real_de_la_plataforma_y_solo_muestra_ok(self):
        simulada = RespuestaSimulada()
        codigo, texto = self.correr(*BASICOS, '--probar', simulada=simulada)
        self.assertEqual(codigo, 0)
        self.assertIn('PRUEBA: OK (', texto)
        self.assertIn('Modo vista previa: no se escribió nada', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)
        self.assertEqual(len(simulada.peticiones), 1)
        peticion = simulada.peticiones[0]
        url_final = get_provider(7)._resolver_base_url(BASE_URL) + '/chat/completions'
        self.assertEqual((peticion.method, str(peticion.url)), ('POST', url_final))
        self.assertIn(f'URL final del chat: {url_final}', texto)
        self.assertEqual(peticion.headers['authorization'], f'Bearer {CLAVE_FALSA}')
        cuerpo = json.loads(peticion.content)
        self.assertEqual((cuerpo['model'], cuerpo['max_tokens']), (MODELO, 10))
        self.assertEqual(cuerpo['messages'], [{'role': 'user', 'content': 'Responde solo: OK'}])

    def test_aplicar_con_probar_guarda_solo_si_responde(self):
        codigo, texto = self.correr(*BASICOS, '--aplicar', '--probar', simulada=RespuestaSimulada())
        self.assertEqual(codigo, 0)
        self.assertIn('PRUEBA: OK', texto)
        self.assertEqual(ApiKeyIA.objects.filter(es_global=True, estado=True).count(), 1)

    def test_probar_con_error_muestra_solo_el_tipo_el_codigo_y_la_categoria(self):
        casos = ((401, 'AuthenticationError', 'clave inválida o sin permisos'),
                 (403, 'PermissionDeniedError', 'clave inválida o sin permisos'),
                 (404, 'NotFoundError', 'el modelo o la ruta no existen'),
                 (429, 'RateLimitError', 'sin cupo o con límite de uso'),
                 (500, 'InternalServerError', 'otro error del proveedor'))
        for estado, tipo, categoria in casos:
            with self.subTest(estado=estado):
                cuerpo = {'error': {'message': f'Incorrect API key provided: {CLAVE_FALSA}. {RESPUESTA_CRUDA}',
                                    'type': 'invalid_request_error', 'code': 'x'}}
                simulada = RespuestaSimulada(estado, cuerpo)
                codigo, texto = self.correr(*BASICOS, '--aplicar', '--probar', simulada=simulada)
                self.assertEqual(codigo, 3)
                self.assertIn(f'PRUEBA: FALLÓ · {tipo} · HTTP {estado} · {categoria}', texto)
                self.assertIn('No se escribió nada.', texto)
                self.assertNotIn('Incorrect API key', texto)
                self.assertEqual(len(simulada.peticiones), 1)
        self.assertEqual(ApiKeyIA.objects.count(), 0)

    def test_probar_sin_conexion(self):
        simulada = RespuestaSimulada(error=httpx.ConnectError('sin red'))
        with mock.patch('openai._base_client.time.sleep'):
            codigo, texto = self.correr(*BASICOS, '--probar', simulada=simulada)
        self.assertEqual(codigo, 3)
        self.assertIn('PRUEBA: FALLÓ · APIConnectionError · sin código HTTP · no hubo respuesta', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)

    def test_avisa_el_costo_en_cero_y_la_falta_de_global_predeterminada(self):
        codigo, texto = self.correr(*BASICOS)
        self.assertEqual(codigo, 0)
        self.assertIn(f'crm/costos_ia cuenta "{MODELO}" a 0 USD', texto)
        self.assertIn('ninguna key global activa está marcada por defecto', texto)
        PrecioModeloIA.objects.create(modelo=MODELO, precio_entrada=0.1, precio_salida=0.4)
        self.global_existente(proveedor=2, alias='Gemini plataforma', es_default=True)
        cache.clear()
        codigo, texto = self.correr(*BASICOS)
        self.assertEqual(codigo, 0)
        self.assertNotIn('a 0 USD', texto)
        self.assertNotIn('ninguna key global activa está marcada por defecto', texto)

    def test_un_error_inesperado_tapa_la_clave_y_la_ruta(self):
        falla = RuntimeError(f'falla con {CLAVE_FALSA} leída de {self.archivo}')
        with mock.patch.object(script, 'buscar_existentes', side_effect=falla):
            codigo, texto = self.correr(*BASICOS, '--aplicar')
        self.assertEqual(codigo, 1)
        self.assertIn('ERROR inesperado (RuntimeError): falla con **** leída de ****', texto)
        self.assertEqual(ApiKeyIA.objects.count(), 0)
