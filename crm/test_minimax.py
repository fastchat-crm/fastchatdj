"""Pruebas del lote MiniMax (`lote_minimax.patch`): migración de catálogo, provider de texto, cliente de imágenes,
costos y topes, filtro "solo chat", y `scripts/registrar_clave_ia.py` con `--proveedor 9`. SQLite en memoria, red
bloqueada (`socket` y `requests`) y claves falsas:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_minimax
"""
import base64
import contextlib
import importlib
import io
import json
import logging
import os
import shutil
import socket
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import httpx  # noqa: E402
import requests  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db.migrations.autodetector import MigrationAutodetector  # noqa: E402
from django.db.migrations.loader import MigrationLoader  # noqa: E402
from django.db.migrations.operations import AlterField  # noqa: E402
from django.db.migrations.state import ProjectState  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402
from PIL import Image  # noqa: E402

from agents_ai import generacion_imagen as gi  # noqa: E402
from agents_ai.providers import PROVEEDOR_ID_TO_NAME, get_provider  # noqa: E402
from agents_ai.providers import capacidades  # noqa: E402
from agents_ai.providers.minimax import base_permitida  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import api_ia, costos_ia, topes_ia, view_chat_agente  # noqa: E402
from crm.forms import AgentesIAForm  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, PROVEEDOR_CHOICES  # noqa: E402
from scripts import registrar_clave_ia as script  # noqa: E402

_entorno = {}
CLAVE = 'sk-prueba-falsa-minimax-0000'
PNG_ANCHO, PNG_ALTO = 64, 48


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def _sin_red(*args, **kwargs):
    raise AssertionError('Una prueba intentó salir a la red.')


def imagen_b64(formato='PNG', tamano=(PNG_ANCHO, PNG_ALTO)):
    salida = io.BytesIO()
    Image.new('RGB', tamano, (200, 30, 30)).save(salida, format=formato)
    return base64.b64encode(salida.getvalue()).decode()


class RespuestaFalsa:
    def __init__(self, estado=200, cuerpo=None, crudo=None):
        self.status_code = estado
        datos = crudo if crudo is not None else json.dumps(cuerpo if cuerpo is not None else {}).encode()
        self.raw = io.BytesIO(datos)
        self.raw.read = lambda n=-1, decode_content=True, _r=self.raw.read: _r(n)
        self.cerrada = False

    def close(self):
        self.cerrada = True


def ok(*imagenes, **extra):
    return RespuestaFalsa(200, {'data': {'image_base64': list(imagenes)}, 'base_resp': {'status_code': 0},
                                'metadata': {'failed_count': 0}, **extra})


class SinRed(TestCase):
    def setUp(self):
        cache.clear()
        for objetivo, nombre in ((socket.socket, 'connect'), (socket.socket, 'connect_ex'),
                                 (socket, 'create_connection'), (socket, 'getaddrinfo')):
            parche = mock.patch.object(objetivo, nombre, _sin_red)
            parche.start()
            self.addCleanup(parche.stop)
        self.otras = [mock.patch.object(requests, nombre, side_effect=AssertionError('red')).start()
                      for nombre in ('get', 'head', 'put', 'request')]
        self.addCleanup(mock.patch.stopall)


class Base(SinRed):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create(username='duenio', email='d@prueba.com', is_staff=True)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.usuario, nombre_empresa='Empresa')
        cls.imagen = cls.clave('image-01', alias='img')
        cls.texto = cls.clave('MiniMax-M3', alias='txt')

    @classmethod
    def clave(cls, modelo, **extra):
        extra.setdefault('perfil', cls.perfil)
        return ApiKeyIA.objects.create(descripcion=CLAVE, proveedor=9, modelo=modelo, **extra)


class MigracionTest(Base):
    def test_el_catalogo_tiene_minimax_y_el_registro_lo_conoce(self):
        self.assertIn((9, 'MINIMAX'), PROVEEDOR_CHOICES)
        self.assertEqual(PROVEEDOR_ID_TO_NAME[9], 'minimax')
        self.assertEqual(ApiKeyIA(proveedor=9).get_proveedor_display(), 'MINIMAX')

    def test_la_migracion_es_solo_de_estado(self):
        modulo = importlib.import_module('crm.migrations.0071_apikeyia_proveedor_minimax')
        operaciones = modulo.Migration.operations
        self.assertEqual([(type(o), o.model_name, o.name) for o in operaciones],
                         [(AlterField, 'apikeyia', 'proveedor'), (AlterField, 'apikeyia', 'modelo')])
        self.assertIn((9, 'MINIMAX'), operaciones[0].field.choices)
        self.assertFalse(hasattr(modulo.Migration, 'atomic') and False)

    def test_no_quedan_cambios_pendientes_en_crm(self):
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'crm'})
        self.assertEqual(cambios, {}, 'La migración 0071 no coincide con los modelos')

    def test_el_autodetector_pediria_exactamente_esta_migracion_sin_ella(self):
        cargador = MigrationLoader(None, ignore_no_migrations=True)
        estado = cargador.project_state(('crm', '0070_preciomodeloia_topeconsumoia'))
        cambios = MigrationAutodetector(estado, ProjectState.from_apps(django.apps.apps)).changes(
            graph=cargador.graph, trim_to_apps={'crm'})
        campos = [(op.model_name, op.name) for m in cambios.get('crm', []) for op in m.operations
                  if isinstance(op, AlterField)]
        self.assertIn(('apikeyia', 'proveedor'), campos)

    def test_run_checks_sin_errores(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])


class ProviderTextoTest(Base):
    def test_se_registra_con_base_y_modelo_oficiales(self):
        proveedor = get_provider(9)
        self.assertEqual((proveedor.name, proveedor.default_model()), ('minimax', 'MiniMax-M2'))
        self.assertEqual(proveedor._resolver_base_url(None), 'https://api.minimax.io/v1')
        self.assertEqual(proveedor._resolver_base_url('https://api.minimax.io/v1/'), 'https://api.minimax.io/v1')
        with self.assertRaises(NotImplementedError):
            proveedor.get_embeddings(CLAVE)

    def test_la_base_solo_puede_ser_https_de_un_host_oficial(self):
        for mala in ('http://api.minimax.io/v1', 'https://evil.example.com/v1', 'https://api.minimax.io@evil.com/v1',
                     'https://evil.com/api.minimax.io', 'https://api.minimax.io.evil.com/v1',
                     'https://api.minimax.io:8443/v1', 'ftp://api.minimax.io/v1'):
            with self.subTest(base=mala):
                self.assertFalse(base_permitida(mala))
                with self.assertRaises(ValueError):
                    get_provider(9)._resolver_base_url(mala)
        self.assertTrue(base_permitida('https://api.minimaxi.com/v1'))

    def test_la_llamada_real_del_cliente_sale_al_host_oficial_con_la_clave_de_la_key(self):
        peticiones = []

        def enviar(cliente, request, **kwargs):
            peticiones.append(request)
            return httpx.Response(200, request=request, json={
                'id': 'x', 'object': 'chat.completion', 'created': 0, 'model': 'MiniMax-M3', 'usage': {
                    'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2},
                'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'OK'}, 'finish_reason': 'stop'}]})
        with mock.patch.object(httpx.Client, 'send', new=enviar):
            get_provider(9).get_llm(apikey=CLAVE, model_name='MiniMax-M3', max_output_tokens=5, temperature=0,
                                    base_url=None).invoke('hola')
        self.assertEqual(str(peticiones[0].url), 'https://api.minimax.io/v1/chat/completions')
        self.assertEqual(peticiones[0].headers['authorization'], f'Bearer {CLAVE}')

    def test_el_9_pasa_por_get_provider_en_api_widget_y_chat_de_prueba(self):
        self.assertEqual(api_ia._proveedor_y_modelo(SimpleNamespace(proveedor=9, modelo='')),
                         ('minimax', 'MiniMax-M2'))
        self.assertEqual(api_ia._proveedor_y_modelo(SimpleNamespace(proveedor=9, modelo='MiniMax-M3')),
                         ('minimax', 'MiniMax-M3'))
        from crm import chat_widget
        self.assertIn('_proveedor_y_modelo', open(chat_widget.__file__).read())
        self.assertIn('get_provider(apikey_obj.proveedor)', open(view_chat_agente.__file__).read())

    def test_la_imagen_de_una_key_minimax_no_se_manda_a_otro_proveedor(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        agente.apikey.set([self.texto])
        foto = SimpleUploadedFile('f.png', base64.b64decode(imagen_b64()), content_type='image/png')
        peticion = RequestFactory().post('/crm/entrenamiento/chat/', {'tipo': 'imagen', 'archivo': foto})
        with mock.patch('langchain_community.chat_models.ChatOpenAI') as openai_cls, \
                mock.patch('langchain_google_genai.ChatGoogleGenerativeAI') as gemini_cls:
            datos = json.loads(view_chat_agente._handle_media(peticion, agente, 's1').content)
        self.assertEqual(datos['respuesta'], 'Este agente no procesa imágenes por ahora.')
        openai_cls.assert_not_called()
        gemini_cls.assert_not_called()


class ImagenTest(Base):
    def setUp(self):
        super().setUp()
        self.post = mock.patch.object(requests, 'post').start()

    def llamar(self, respuesta, **kw):
        self.post.return_value = respuesta
        return gi.solicitar_imagen(kw.pop('clave', self.imagen), kw.pop('prompt', 'un gato'), kw.pop('proporcion', '1:1'))

    def test_pide_base64_al_host_oficial_con_tiempos_y_sin_redirecciones(self):
        datos = self.llamar(ok(imagen_b64()), proporcion='16:9')
        self.assertEqual(Image.open(io.BytesIO(datos)).format, 'JPEG')
        self.assertEqual(Image.open(io.BytesIO(datos)).size, (PNG_ANCHO, PNG_ALTO))
        (url,), enviado = self.post.call_args
        self.assertEqual(url, 'https://api.minimax.io/v1/image_generation')
        self.assertEqual(enviado['json'], {'model': 'image-01', 'prompt': 'un gato', 'aspect_ratio': '16:9',
                                           'response_format': 'base64', 'n': 1})
        self.assertEqual(enviado['headers']['Authorization'], f'Bearer {CLAVE}')
        self.assertIs(enviado['allow_redirects'], False)
        self.assertEqual(enviado['timeout'], (10, 180))
        for descarga in self.otras:
            descarga.assert_not_called()

    def test_el_prompt_se_recorta_y_la_proporcion_se_valida(self):
        self.llamar(ok(imagen_b64()), prompt='x' * 5000)
        self.assertEqual(len(self.post.call_args[1]['json']['prompt']), gi.MAX_PROMPT)
        for prompt, proporcion in (('', '1:1'), ('  ', '1:1'), ('gato', '5:7'), ('gato', None)):
            with self.subTest(prompt=prompt, proporcion=proporcion):
                with self.assertRaises(gi.ErrorImagen) as ctx:
                    gi.solicitar_imagen(self.imagen, prompt, proporcion)
                self.assertEqual(ctx.exception.categoria, 'parametros')

    def test_nunca_descarga_urls(self):
        respuesta = RespuestaFalsa(200, {'data': {'image_urls': ['http://169.254.169.254/x.jpg']},
                                         'base_resp': {'status_code': 0}})
        with self.assertRaises(gi.ErrorImagen) as ctx:
            self.llamar(respuesta)
        self.assertEqual(ctx.exception.categoria, 'respuesta')
        for descarga in self.otras:
            descarga.assert_not_called()
        self.assertEqual(self.post.call_count, 1)

    def test_valida_que_lo_recibido_sea_una_imagen_de_tamano_razonable(self):
        malos = {'texto': base64.b64encode(b'no soy una imagen').decode(), 'no base64': '%%%%',
                 'vacio': '', 'gigante en pixeles': imagen_b64(tamano=(gi.MAX_LADO_PX + 1, 8)),
                 'gif': imagen_b64('GIF'), 'no es texto': 123}
        for nombre, dato in malos.items():
            with self.subTest(caso=nombre):
                with self.assertRaises(gi.ErrorImagen) as ctx:
                    self.llamar(ok(dato))
                self.assertEqual(ctx.exception.categoria, 'respuesta')
        with mock.patch.object(gi, 'MAX_BYTES_IMAGEN', 50), self.assertRaises(gi.ErrorImagen):
            self.llamar(ok(imagen_b64()))
        with mock.patch.object(gi, 'MAX_BYTES_RESPUESTA', 10), self.assertRaises(gi.ErrorImagen):
            self.llamar(ok(imagen_b64()))
        with self.assertRaises(gi.ErrorImagen):
            self.llamar(RespuestaFalsa(200, crudo=b'<html>no json</html>'))

    def test_traduce_los_codigos_de_minimax_y_de_http(self):
        casos = {1002: 'cuota', 1004: 'autenticacion', 1008: 'saldo', 1026: 'contenido', 2013: 'parametros',
                 2049: 'autenticacion', 9999: 'error'}
        for codigo, categoria in casos.items():
            with self.subTest(codigo=codigo):
                respuesta = RespuestaFalsa(200, {'base_resp': {'status_code': codigo, 'status_msg': CLAVE}})
                with self.assertRaises(gi.ErrorImagen) as ctx:
                    self.llamar(respuesta)
                self.assertEqual((ctx.exception.categoria, ctx.exception.codigo), (categoria, codigo))
                self.assertNotIn(CLAVE, str(ctx.exception))
        for estado, categoria in ((401, 'autenticacion'), (403, 'autenticacion'), (429, 'cuota'), (500, 'error')):
            with self.subTest(http=estado), self.assertRaises(gi.ErrorImagen) as ctx:
                self.llamar(RespuestaFalsa(estado, {'error': CLAVE}))
            self.assertEqual((ctx.exception.categoria, ctx.exception.codigo), (categoria, estado))
            self.assertNotIn(CLAVE, str(ctx.exception))
        with self.assertRaises(gi.ErrorImagen) as ctx:
            self.llamar(RespuestaFalsa(200, {'data': {'image_base64': []}, 'metadata': {'failed_count': 1},
                                             'base_resp': {'status_code': 0}}))
        self.assertEqual(ctx.exception.categoria, 'contenido')

    def test_un_fallo_de_red_no_filtra_la_clave(self):
        self.post.side_effect = requests.ConnectionError(f'fallo con Bearer {CLAVE}')
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.solicitar_imagen(self.imagen, 'gato', '1:1')
        self.assertEqual(ctx.exception.categoria, 'conexion')
        self.assertNotIn(CLAVE, str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)

    def test_solo_acepta_keys_minimax_de_imagen_y_hosts_oficiales(self):
        self.post.return_value = ok(imagen_b64())
        mala_base = self.clave('image-01', alias='mala', base_url='https://evil.example.com/v1')
        otro_proveedor = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2, modelo='image-01')
        for clave in (self.texto, mala_base, otro_proveedor):
            with self.subTest(clave=clave.alias or clave.proveedor), self.assertRaises(gi.ErrorImagen) as ctx:
                gi.solicitar_imagen(clave, 'gato', '1:1')
            self.assertEqual(ctx.exception.categoria, 'configuracion')
        self.post.assert_not_called()
        buena = self.clave('image-01', alias='buena', base_url='https://api.minimax.io')
        gi.solicitar_imagen(buena, 'gato', '1:1')
        self.assertEqual(self.post.call_args[0][0], 'https://api.minimax.io/v1/image_generation')

    def test_la_clave_no_llega_a_los_logs(self):
        self.post.return_value = RespuestaFalsa(500, {})
        with self.assertLogs(level='DEBUG') as registro:
            logging.getLogger('prueba').debug('arranque')
            with self.assertRaises(gi.ErrorImagen):
                gi.generar_imagen(self.imagen, 'gato')
        self.assertNotIn(CLAVE, '\n'.join(registro.output))


class CostosYTopesTest(Base):
    def setUp(self):
        super().setUp()
        self.post = mock.patch.object(requests, 'post', side_effect=lambda *a, **k: ok(imagen_b64())).start()

    def test_una_imagen_cuenta_mil_tokens_y_cuesta_lo_que_dice_el_diseno(self):
        datos = gi.generar_imagen(self.imagen, 'un gato', '1:1')
        self.assertEqual(Image.open(io.BytesIO(datos)).format, 'JPEG')
        consumo = ConsumoTokenIA.objects.get()
        self.assertEqual((consumo.apikey_id, consumo.tokens_entrada, consumo.tokens_salida, consumo.tokens_total,
                          consumo.modelo, consumo.origen), (self.imagen.id, 0, 1000, 1000, 'image-01',
                                                            'contenido_imagen'))
        self.assertAlmostEqual(costos_ia.costo_usd('image-01', 0, 1000), 0.0035, places=6)
        self.assertAlmostEqual(costos_ia.costo_usd('MiniMax-M3', 1_000_000, 1_000_000), 1.5, places=4)
        self.assertAlmostEqual(costos_ia.costo_usd('MiniMax-M3.1-Flash', 1_000_000, 1_000_000), 0.75, places=4)

    def test_si_falla_no_se_cobra(self):
        self.post.side_effect = None
        self.post.return_value = RespuestaFalsa(200, {'base_resp': {'status_code': 1026}})
        with self.assertRaises(gi.ErrorImagen):
            gi.generar_imagen(self.imagen, 'gato')
        self.assertFalse(ConsumoTokenIA.objects.exists())

    def test_el_tope_de_la_key_corta_antes_de_llamar(self):
        self.imagen.tope_tokens, self.imagen.tope_periodo = 1500, 'dia'
        self.imagen.save()
        gi.generar_imagen(self.imagen, 'uno')
        gi.generar_imagen(self.imagen, 'dos')  # 1.000 < 1.500: aún entra; ahora suma 2.000
        cache.clear()
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.generar_imagen(self.imagen, 'tres')
        self.assertEqual(ctx.exception.categoria, 'tope')
        self.assertEqual(self.post.call_count, 2)

    def test_pasa_al_respaldo_solo_si_tambien_es_de_imagenes(self):
        respaldo_texto = self.clave('MiniMax-M3', alias='rt')
        respaldo_img = self.clave('image-01', alias='ri')
        self.imagen.tope_tokens, self.imagen.tope_periodo = 1, 'dia'
        ConsumoTokenIA.objects.create(apikey=self.imagen, tokens_total=5, tokens_salida=5, modelo='image-01')
        for respaldo, esperado in ((respaldo_texto, None), (respaldo_img, respaldo_img.id)):
            with self.subTest(respaldo=respaldo.alias):
                cache.clear()
                self.imagen.clave_respaldo = respaldo
                self.imagen.save()
                self.post.reset_mock()
                if esperado is None:
                    with self.assertRaises(gi.ErrorImagen) as ctx:
                        gi.generar_imagen(self.imagen, 'gato')
                    self.assertEqual(ctx.exception.categoria, 'tope')
                    self.post.assert_not_called()
                else:
                    gi.generar_imagen(self.imagen, 'gato')
                    self.assertEqual(ConsumoTokenIA.objects.latest('id').apikey_id, esperado)

    def test_los_topes_globales_y_del_cliente_tambien_cortan(self):
        corte = topes_ia.ResultadoTopes(True, 'tope_diario', 'x', 'p')
        with mock.patch.object(topes_ia, 'evaluar_topes', return_value=corte) as evaluar:
            with self.assertRaises(gi.ErrorImagen) as ctx:
                gi.generar_imagen(self.imagen, 'gato', perfil_id=self.perfil.id)
        self.assertEqual(ctx.exception.categoria, 'tope')
        self.assertEqual(evaluar.call_args[1]['perfil_id'], self.perfil.id)
        self.post.assert_not_called()


class SoloChatTest(Base):
    def test_capacidades_por_modelo(self):
        self.assertTrue(capacidades.es_modelo_imagen('image-01'))
        self.assertFalse(capacidades.es_modelo_imagen('MiniMax-M3'))
        self.assertFalse(capacidades.es_modelo_imagen(''))
        self.assertEqual(capacidades.etiqueta_capacidad('image-01'), 'Solo imágenes')
        self.assertEqual(capacidades.etiqueta_capacidad('gemini-2.5-flash-image'), 'Solo imágenes · permite editar')
        self.assertEqual(capacidades.etiqueta_capacidad('MiniMax-M3'), '')

    def test_una_key_de_imagen_no_responde_chats(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        agente.apikey.set([self.imagen, self.texto])
        self.assertEqual([k.id for k in topes_ia.claves_para(agente)], [self.texto.id])
        self.assertEqual([k.id for k in topes_ia._claves_activas(agente)], [self.texto.id])

    def test_el_formulario_de_agentes_no_acepta_una_key_de_imagen(self):
        peticion = SimpleNamespace(user=self.usuario)
        form = AgentesIAForm({'nombre': 'A', 'apikey': [str(self.imagen.id)]}, request=peticion)
        form.is_valid()
        self.assertIn('apikey', form.errors)
        form = AgentesIAForm({'nombre': 'A', 'apikey': [str(self.texto.id)]}, request=peticion)
        form.is_valid()
        self.assertNotIn('apikey', form.errors)

    def test_el_webservice_rechaza_el_token_de_una_key_de_imagen(self):
        for clave, estado in ((self.imagen, 401), (self.texto, None)):
            peticion = RequestFactory().post('/api/ia/consultar/', {'mensaje': 'hola'},
                                             HTTP_AUTHORIZATION=f'Bearer {clave.webservice_token}')
            resultado = api_ia._autenticar(peticion) if hasattr(api_ia, '_autenticar') else None
            if estado:
                self.assertEqual(resultado.status_code, 401)
            else:
                self.assertEqual(resultado.id, clave.id)

    def test_la_key_por_defecto_del_perfil_no_es_una_de_imagen(self):
        from crm import ia_config
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(es_default=True)  # dato viejo: save() ya no lo permite
        self.assertEqual(ia_config.resolver_key_default(self.perfil.id).id, self.texto.id)


class ScriptTest(Base):
    def setUp(self):
        super().setUp()
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.carpeta, True)
        self.archivo = os.path.join(self.carpeta, 'clave_minimax.txt')
        with open(self.archivo, 'w') as f:
            f.write(CLAVE)
        os.chmod(self.archivo, 0o600)

    def correr(self, *args):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(['--archivo-clave', self.archivo, '--alias', 'MiniMax imagen', *args])
        return codigo, salida.getvalue()

    def test_acepta_el_proveedor_9_por_numero_y_por_nombre(self):
        self.assertEqual(script.resolver_proveedor('9'), 9)
        self.assertEqual(script.resolver_proveedor('minimax'), 9)
        self.assertEqual(script.resolver_proveedor('MINIMAX'), 9)

    def test_vista_previa_de_una_key_de_imagenes_no_escribe(self):
        codigo, texto = self.correr('--proveedor', '9', '--modelo', 'image-01')
        self.assertEqual(codigo, 0)
        self.assertIn('solo imágenes', texto)
        self.assertNotIn('URL final del chat', texto)
        self.assertNotIn(CLAVE, texto)
        self.assertFalse(ApiKeyIA.objects.filter(alias='MiniMax imagen').exists())

    def test_rechaza_una_base_url_que_no_es_oficial(self):
        codigo, texto = self.correr('--proveedor', '9', '--modelo', 'image-01', '--base-url', 'https://evil.com/v1')
        self.assertEqual(codigo, 2)
        self.assertIn('host oficial', texto)

    def test_probar_una_key_de_imagenes_hace_una_sola_generacion_y_muestra_solo_ok_y_dimensiones(self):
        with mock.patch.object(requests, 'post', return_value=ok(imagen_b64())) as post:
            codigo, texto = self.correr('--proveedor', '9', '--modelo', 'image-01', '--probar')
        self.assertEqual(codigo, 0)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args[1]['json']['n'], 1)
        self.assertIn(f'PRUEBA: OK (imagen {PNG_ANCHO}x{PNG_ALTO}', texto)
        self.assertNotIn(CLAVE, texto)
        self.assertNotIn(self.archivo, texto)
        self.assertFalse(ConsumoTokenIA.objects.exists())

    def test_probar_con_error_muestra_tipo_y_codigo_sin_la_clave(self):
        respuesta = RespuestaFalsa(200, {'base_resp': {'status_code': 1004, 'status_msg': f'mala {CLAVE}'}})
        with mock.patch.object(requests, 'post', return_value=respuesta):
            codigo, texto = self.correr('--proveedor', '9', '--modelo', 'image-01', '--probar', '--aplicar')
        self.assertEqual(codigo, 3)
        self.assertIn('PRUEBA: FALLÓ · imagen · autenticacion · código 1004', texto)
        self.assertNotIn(CLAVE, texto)
        self.assertFalse(ApiKeyIA.objects.filter(alias='MiniMax imagen').exists())

    def test_probar_una_key_de_texto_usa_el_chat_por_get_provider(self):
        def enviar(cliente, request, **kwargs):
            self.peticion = request
            return httpx.Response(200, request=request, json={
                'id': 'x', 'object': 'chat.completion', 'created': 0, 'model': 'MiniMax-M3',
                'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2},
                'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'OK'},
                             'finish_reason': 'stop'}]})
        with mock.patch.object(httpx.Client, 'send', new=enviar):
            codigo, texto = self.correr('--proveedor', '9', '--modelo', 'MiniMax-M3', '--probar')
        self.assertEqual(codigo, 0)
        self.assertEqual(str(self.peticion.url), 'https://api.minimax.io/v1/chat/completions')
        self.assertIn('PRUEBA: OK', texto)
        self.assertNotIn(CLAVE, texto)

    def test_el_boton_probar_de_una_key_de_imagenes_prueba_imagen_y_no_cambia_su_estado(self):
        from crm.view_mientrenamiento import _probar_apikey_simple
        with mock.patch.object(requests, 'post', return_value=RespuestaFalsa(200, {'base_resp': {'status_code': 1008}})):
            resultado = _probar_apikey_simple(self.imagen)
        self.assertEqual((resultado['ok'], resultado['status'], resultado['clase'], resultado['activo']),
                         (False, 'quota', 'cupo', True))
        self.assertEqual(resultado['titulo'], 'Sin saldo o sin cupo en el proveedor')
        self.imagen.refresh_from_db()
        self.assertTrue(self.imagen.estado)
        with mock.patch.object(requests, 'post', return_value=ok(imagen_b64())):
            self.assertTrue(_probar_apikey_simple(self.imagen)['ok'])


class FormularioDeClavesTest(Base):
    def formulario(self, **datos):
        from crm.forms import ApiKeyIAForm
        base = {'alias': 'MiniMax', 'proveedor': '9', 'modelo': 'image-01', 'descripcion': CLAVE, 'estado': 'on',
                'tope_periodo': 'dia'}
        return ApiKeyIAForm({**base, **datos}, request=SimpleNamespace(user=self.usuario))

    def test_acepta_minimax_con_modelos_de_texto_e_imagen(self):
        for modelo in ('image-01', 'MiniMax-M3', 'MiniMax-M3.1-Flash', ''):
            with self.subTest(modelo=modelo):
                form = self.formulario(modelo=modelo)
                form.is_valid()
                self.assertFalse({'proveedor', 'modelo', 'base_url'} & set(form.errors), form.errors)

    def test_la_base_url_de_minimax_debe_ser_oficial(self):
        for base in ('https://evil.example.com/v1', 'http://api.minimax.io/v1'):
            form = self.formulario(base_url=base)
            form.is_valid()
            self.assertIn('base_url', form.errors)
        form = self.formulario(base_url='https://api.minimax.io/v1')
        form.is_valid()
        self.assertNotIn('base_url', form.errors)

    def test_image_01_solo_con_minimax(self):
        form = self.formulario(proveedor='2')
        form.is_valid()
        self.assertIn('modelo', form.errors)

    def test_la_etiqueta_de_capacidad_de_la_key(self):
        self.assertEqual(self.imagen.etiqueta_capacidad, 'Solo imágenes')
        self.assertEqual(self.texto.etiqueta_capacidad, '')
        self.assertEqual(dict(__import__('agents_ai.providers', fromlist=['x']).MODELOS_DISPONIBLES)['image-01'],
                         '[MiniMax] image-01 — solo imágenes')


class ProporcionesErroresYDefectoTest(Base):
    def setUp(self):
        super().setUp()
        self.post = mock.patch.object(requests, 'post', side_effect=lambda *a, **k: ok(imagen_b64(tamano=(300, 400)))).start()

    def test_todas_las_proporciones_de_image_01_se_envian_tal_cual(self):
        for proporcion in ('1:1', '16:9', '4:3', '3:2', '2:3', '3:4', '9:16', '21:9'):
            with self.subTest(proporcion=proporcion):
                gi.solicitar_imagen(self.imagen, 'gato', proporcion)
                self.assertEqual(self.post.call_args[1]['json']['aspect_ratio'], proporcion)

    def test_4_5_pide_3_4_y_recorta_al_centro_a_4_5(self):
        datos = gi.solicitar_imagen(self.imagen, 'gato', '4:5')
        self.assertEqual(self.post.call_args[1]['json']['aspect_ratio'], '3:4')
        ancho, alto = Image.open(io.BytesIO(datos)).size
        self.assertEqual((ancho, alto), (300, 375))
        self.assertEqual(ancho * 5, alto * 4)

    def test_n_de_1_a_9(self):
        self.post.side_effect = lambda *a, **k: ok(*[imagen_b64()] * self.post.call_args[1]['json']['n'])
        for n in (1, 3, 9):
            self.assertEqual(len(gi.solicitar_imagenes(self.imagen, 'gato', '1:1', n)), n)
            self.assertEqual(self.post.call_args[1]['json']['n'], n)
        for malo in (0, 10, -1, '2', None, True):
            with self.subTest(n=malo), self.assertRaises(gi.ErrorImagen) as ctx:
                gi.solicitar_imagenes(self.imagen, 'gato', '1:1', malo)
            self.assertEqual(ctx.exception.categoria, 'parametros')

    def test_generar_imagenes_cuenta_mil_tokens_por_imagen(self):
        self.post.side_effect = lambda *a, **k: ok(imagen_b64(), imagen_b64(), imagen_b64())
        self.assertEqual(len(gi.generar_imagenes(self.imagen, 'gato', '1:1', 3)), 3)
        self.assertEqual(ConsumoTokenIA.objects.get().tokens_total, 3000)

    def test_el_codigo_de_minimax_se_conserva_con_http_distinto_de_200(self):
        self.post.side_effect = None
        self.post.return_value = RespuestaFalsa(400, {'base_resp': {'status_code': 2013, 'status_msg': CLAVE}})
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.solicitar_imagen(self.imagen, 'gato')
        self.assertEqual((ctx.exception.categoria, ctx.exception.codigo), ('parametros', 2013))
        self.post.return_value = RespuestaFalsa(500, {'base_resp': {'status_code': '1008'}})
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.solicitar_imagen(self.imagen, 'gato')
        self.assertEqual((ctx.exception.categoria, ctx.exception.codigo), ('saldo', 1008))
        self.post.return_value = RespuestaFalsa(502, crudo=b'<html>bad gateway</html>')
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.solicitar_imagen(self.imagen, 'gato')
        self.assertEqual((ctx.exception.categoria, ctx.exception.codigo), ('error', 502))

    def test_failed_count_como_texto(self):
        self.post.side_effect = None
        for valor, categoria in (('1', 'contenido'), ('0', 'respuesta'), ('', 'respuesta'), ('x', 'respuesta')):
            with self.subTest(valor=valor):
                self.post.return_value = RespuestaFalsa(200, {'data': {}, 'metadata': {'failed_count': valor},
                                                              'base_resp': {'status_code': '0'}})
                with self.assertRaises(gi.ErrorImagen) as ctx:
                    gi.solicitar_imagen(self.imagen, 'gato')
                self.assertEqual(ctx.exception.categoria, categoria)

    def test_una_clave_minimax_image_01_global_es_elegible_como_clave_de_imagenes(self):
        from crm import claves_defecto
        global_ = self.clave('image-01', alias='g', perfil=None, es_global=True)
        self.assertEqual(claves_defecto.problema(global_, claves_defecto.IMAGENES), '')
        self.assertTrue(claves_defecto.genera_imagenes(global_))
        self.assertNotEqual(claves_defecto.problema(global_, claves_defecto.GENERAL), '')

    def test_una_key_de_imagenes_no_responde_chats_ni_como_respaldo(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        agente.apikey.set([self.texto])
        self.texto.clave_respaldo = self.imagen
        self.texto.save()
        self.assertEqual([k.id for k in topes_ia.claves_para(agente)], [self.texto.id])


class ClasificadorTest(Base):
    """Las respuestas de MiniMax (`base_resp` dentro de un HTTP 200) y sus fallos pasan por `crm/errores_ia.py` y
    `topes_ia.registrar_error_de_clave`, el punto único que decide sobre una clave."""

    def setUp(self):
        super().setUp()
        self.post = mock.patch.object(requests, 'post').start()

    def fallo(self, clave, codigo, estado=200):
        self.post.return_value = RespuestaFalsa(estado, {'base_resp': {'status_code': codigo, 'status_msg': 'x'}})
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.generar_imagen(clave, 'gato')
        return ctx.exception

    def test_respuestas_de_ejemplo_de_minimax_en_el_clasificador(self):
        from crm import errores_ia
        casos = ((1002, 'rate limit exceeded', errores_ia.RITMO), (1008, 'insufficient balance', errores_ia.CUPO),
                 (2049, 'invalid api key', errores_ia.CREDENCIAL))
        for codigo, mensaje, clase in casos:
            with self.subTest(codigo=codigo):
                cuerpo = {'base_resp': {'status_code': codigo, 'status_msg': mensaje}}
                self.assertEqual(errores_ia.clasificar(cuerpo).clase, clase)
                self.assertEqual(errores_ia.clasificar(json.dumps(cuerpo)).clase, clase)

    def test_clave_invalida_desactiva_la_key_sin_filtrar_la_clave(self):
        self.fallo(self.imagen, 1004)
        self.imagen.refresh_from_db()
        self.assertFalse(self.imagen.estado)
        self.assertNotIn(CLAVE, self.imagen.msgerror or '')

    def test_saldo_en_una_key_global_la_deja_en_pausa_y_no_se_vuelve_a_llamar(self):
        """Revisión 2026-12-08: una clave de la plataforma solo llega al proveedor con un permiso de `ia_disponible`;
        aquí, el de la cuenta de la prueba (control único)."""
        from crm import ia_disponible
        global_ = self.clave('image-01', alias='g', perfil=None, es_global=True)
        with ia_disponible.autorizar(self.perfil.pk, 'imagenes', ia_disponible.CANAL_CONTENIDO):
            self.assertEqual(self.fallo(global_, 1008).categoria, 'saldo')
        self.assertTrue(topes_ia.sin_cupo(global_))
        self.post.reset_mock()
        with self.assertRaises(gi.ErrorImagen) as ctx:
            gi.generar_imagen(global_, 'otra')
        self.assertEqual(ctx.exception.categoria, 'tope')
        self.post.assert_not_called()

    def test_contenido_bloqueado_no_toca_la_key(self):
        self.assertEqual(self.fallo(self.imagen, 1026).categoria, 'contenido')
        self.imagen.refresh_from_db()
        self.assertTrue(self.imagen.estado)

    def test_los_errores_de_parametros_no_pasan_por_el_clasificador(self):
        with mock.patch.object(topes_ia, 'registrar_error_de_clave') as registrar:
            with self.assertRaises(gi.ErrorImagen):
                gi.generar_imagen(self.imagen, '')
        registrar.assert_not_called()


class RutasDeTextoSinKeysDeImagenTest(Base):
    """Una key de imágenes nunca responde chats: ni el asistente rápido, ni las rutas que toman la key del agente o
    la primera del perfil, ni la key de IA del sistema."""

    def test_el_asistente_rapido_no_asigna_una_key_de_imagenes(self):
        from crm import view_agente_wizard
        admin = Usuario.objects.create(username='raiz', email='r@prueba.com', is_staff=True, is_superuser=True)
        PerfilNegocioIA.objects.create(usuario=admin, nombre_empresa='Raiz')
        peticion = RequestFactory().post('/crm/agente_wizard/', {
            'nombre': 'Rápido', 'personalidad_preset': 'amable', 'apikey_id': str(self.imagen.id)})
        peticion.user = admin
        with mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None):
            respuesta = view_agente_wizard.agente_wizard_view(peticion)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('apikey', json.loads(respuesta.content)['errores'])
        self.assertFalse(AgentesIA.objects.filter(nombre='Rápido').exists())

    def test_la_clasificacion_de_comentarios_no_toma_la_key_de_imagenes_del_agente(self):
        from agents_ai.ai_actions import comentarios_social
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(es_default=True)  # dato viejo: save() ya no lo permite
        agente.apikey.set([self.imagen, self.texto])
        clave, _ = comentarios_social._apikey_de_sesion(SimpleNamespace(agente_ia=agente))
        self.assertEqual(clave.id, self.texto.id)
        agente.apikey.set([self.imagen])
        clave, _ = comentarios_social._apikey_de_sesion(SimpleNamespace(agente_ia=agente))
        self.assertTrue(clave is None or not capacidades.es_modelo_imagen(clave.modelo))

    def test_la_primera_key_del_perfil_no_es_una_de_imagenes(self):
        from whatsapp.view_plantillas import _get_apikey_para_ia
        peticion = SimpleNamespace(user=self.usuario)
        self.assertEqual(_get_apikey_para_ia(peticion, SimpleNamespace(agente_ia=None)).id, self.texto.id)
        self.texto.estado = False
        self.texto.save()
        self.assertIsNone(_get_apikey_para_ia(peticion, SimpleNamespace(agente_ia=None)))

    def test_la_key_de_ia_del_sistema_no_ofrece_keys_de_imagenes(self):
        from seguridad.forms import ConfiguracionForm
        from seguridad.models import Configuracion
        opciones = set(ConfiguracionForm(instance=Configuracion(nombre_empresa='X')).fields['token_ia'].queryset)
        self.assertIn(self.texto, opciones)
        self.assertNotIn(self.imagen, opciones)


class FormularioDeClavesMiniMaxTest(Base):
    def formulario(self, instancia=None, **datos):
        from crm.forms import ApiKeyIAForm
        base = {'alias': 'MiniMax', 'proveedor': '9', 'modelo': 'image-01', 'descripcion': CLAVE, 'estado': 'on',
                'tope_periodo': 'dia'}
        form = ApiKeyIAForm({**base, **datos}, instance=instancia, request=SimpleNamespace(user=self.usuario))
        form.is_valid()
        return form

    def test_minimax_no_acepta_modelos_de_otro_proveedor(self):
        for modelo in ('gpt-4o-mini', 'gemini-2.5-flash', 'claude-sonnet-4-6', 'llama3.1'):
            with self.subTest(modelo=modelo):
                self.assertIn('no es compatible con MiniMax', ' '.join(self.formulario(modelo=modelo).errors.get('modelo', [])))
        for modelo in ('MiniMax-M2', 'MiniMax-Text-01', 'image-01', ''):
            with self.subTest(modelo=modelo):
                self.assertNotIn('modelo', self.formulario(modelo=modelo).errors)

    def test_no_se_cambia_a_imagenes_una_key_asignada_a_un_agente(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        agente.apikey.set([self.texto])
        self.assertIn('asignada', ' '.join(self.formulario(instancia=self.texto, modelo='image-01').errors['modelo']))
        self.assertNotIn('modelo', self.formulario(instancia=self.texto, modelo='MiniMax-M2').errors)
        agente.apikey.clear()
        self.assertNotIn('modelo', self.formulario(instancia=self.texto, modelo='image-01').errors)

    def test_el_script_rechaza_un_modelo_ajeno_con_minimax(self):
        with self.assertRaises(script.ErrorEntrada):
            script.construir_key(9, 'gpt-4o-mini', '', 'x', CLAVE)
        with self.assertRaises(script.ErrorEntrada):
            script.construir_key(2, 'image-01', '', 'x', CLAVE)
        key, _ = script.construir_key(9, 'MiniMax-M2', '', 'x', CLAVE)
        self.assertEqual(key.modelo, 'MiniMax-M2')


class PruebaYCostosTest(Base):
    def test_probar_una_key_de_imagenes_de_otro_proveedor_usa_la_prueba_de_chat(self):
        from crm import view_mientrenamiento
        gemini = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2,
                                         modelo='gemini-2.5-flash-image')
        llm = mock.Mock()
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm), \
                mock.patch.object(gi, 'solicitar_imagenes') as imagen:
            resultado = view_mientrenamiento._probar_apikey_simple(gemini)
        imagen.assert_not_called()
        llm.invoke.assert_called_once()
        self.assertTrue(resultado['ok'])
        self.assertNotEqual(resultado['status'], 'configuracion')

    def test_probar_una_key_de_imagenes_de_minimax_avisa_el_costo_y_lo_registra(self):
        from crm.view_mientrenamiento import _probar_apikey_simple
        with mock.patch.object(requests, 'post', return_value=ok(imagen_b64())):
            resultado = _probar_apikey_simple(self.imagen)
        self.assertTrue(resultado['ok'])
        self.assertIn('de pago', resultado['message'])
        consumo = ConsumoTokenIA.objects.get(apikey=self.imagen)
        self.assertEqual(consumo.tokens_salida, gi.TOKENS_POR_IMAGEN)

    def test_precios_de_minimax_de_la_pagina_oficial_y_sin_precio_los_que_no_salen(self):
        self.assertEqual(costos_ia._tarifa('MiniMax-M3'), (0.30, 1.20))
        self.assertEqual(costos_ia._tarifa('MiniMax-M3.1-Flash'), (0.15, 0.60))
        self.assertAlmostEqual(costos_ia.costo_usd('image-01', 0, gi.TOKENS_POR_IMAGEN), 0.0035)
        self.assertAlmostEqual(costos_ia.costo_usd('image-01-live', 0, gi.TOKENS_POR_IMAGEN), 0.0035)
        for modelo in ('MiniMax-M2', 'MiniMax-Text-01'):
            with self.subTest(modelo=modelo):
                self.assertEqual(costos_ia.costo_usd(modelo, 1_000_000, 1_000_000), 0)
                self.assertFalse(costos_ia.es_local(modelo))
        with open(costos_ia.__file__, encoding='utf-8') as archivo:
            self.assertIn('https://platform.minimax.io/docs/guides/pricing', archivo.read())

    def test_m2_sin_precio_sale_en_el_aviso_de_modelos_sin_precio(self):
        from crm import view_centro_ia_claves
        for modelo in ('MiniMax-M2', 'MiniMax-M3'):
            ConsumoTokenIA.objects.create(apikey=self.texto, tokens_entrada=10, tokens_salida=10, tokens_total=20,
                                          modelo=modelo, origen='otro')
        faltan = {f['modelo'] for f in view_centro_ia_claves.modelos_sin_precio()}
        self.assertIn('MiniMax-M2', faltan)
        self.assertNotIn('MiniMax-M3', faltan)

    def test_el_script_no_avisa_resolver_key_default_en_una_key_de_imagenes_y_dice_donde_elegirla(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        archivo = os.path.join(carpeta, 'clave.txt')
        with open(archivo, 'w') as f:
            f.write(CLAVE)
        os.chmod(archivo, 0o600)
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(['--archivo-clave', archivo, '--alias', 'MiniMax img', '--proveedor', '9',
                                  '--modelo', 'image-01', '--aplicar'])
        texto = salida.getvalue()
        self.assertEqual(codigo, 0, texto)
        self.assertNotIn('resolver_key_default', texto)
        self.assertIn('Configurar IA > Claves por defecto > Clave de imágenes', texto)
        self.assertNotIn(CLAVE, texto)


class ClavesDeImagenSinUsoDeTextoTest(Base):
    """Tercera tanda: Probar en Entrenamiento, la página del agente, «Por defecto», el respaldo, «Probar todas» y la
    voz nunca tratan una key de imágenes como de texto."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.raiz = Usuario.objects.create(username='raiz2', email='r2@prueba.com', is_staff=True, is_superuser=True)
        cls.perfil_raiz = PerfilNegocioIA.objects.create(usuario=cls.raiz, nombre_empresa='Raiz')
        cls.img_raiz = cls.clave('image-01', alias='img raiz', perfil=cls.perfil_raiz)
        cls.txt_raiz = cls.clave('MiniMax-M3', alias='txt raiz', perfil=cls.perfil_raiz)

    def vista(self, metodo, datos):
        from crm.view_mientrenamiento import entrenamiento_ia_view
        fabrica = RequestFactory()
        peticion = (fabrica.post if metodo == 'post' else fabrica.get)('/crm/entrenamiento/', datos)
        peticion.user = self.raiz
        with mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None), \
                mock.patch('crm.view_mientrenamiento.addData'):
            return entrenamiento_ia_view(peticion)

    def test_probar_en_entrenamiento_una_key_de_imagenes_genera_imagen_y_no_hace_chat(self):
        envio = mock.Mock(side_effect=AssertionError('se intentó un chat'))
        with mock.patch.object(httpx.Client, 'send', envio), \
                mock.patch.object(requests, 'post', return_value=ok(imagen_b64())) as post:
            dato = json.loads(self.vista('post', {'action': 'testapikey', 'id': self.img_raiz.id}).content)
        envio.assert_not_called()
        post.assert_called_once()
        self.assertTrue(post.call_args.args[0].endswith('/image_generation'))
        self.assertFalse(dato['error'])
        self.assertNotIn('fallo', dato)
        self.assertNotIn('prueba', dato)
        self.assertTrue(dato['activo'])
        self.assertIn('de pago', dato['message'])
        self.assertEqual(ConsumoTokenIA.objects.filter(apikey=self.img_raiz).count(), 1)

    def test_probar_en_entrenamiento_con_fallo_manda_clase_titulo_y_activo(self):
        with mock.patch.object(httpx.Client, 'send', side_effect=AssertionError('chat')), \
                mock.patch.object(requests, 'post', return_value=RespuestaFalsa(200, {'base_resp': {'status_code': 1004}})):
            dato = json.loads(self.vista('post', {'action': 'testapikey', 'id': self.img_raiz.id}).content)
        self.assertEqual((dato['fallo'], dato['clase'], dato['titulo'], dato['activo']),
                         (True, 'credencial', 'Clave rechazada por el proveedor', True))
        self.assertNotIn(CLAVE, json.dumps(dato))
        self.assertNotIn('quota_exceeded', dato)

    def test_la_pagina_del_agente_no_ofrece_keys_de_imagenes(self):
        capturado = {}

        def render_falso(request, plantilla, datos=None, *a, **k):
            capturado.update(datos or {})
            from django.http import HttpResponse
            return HttpResponse('')

        with mock.patch('crm.view_mientrenamiento.render', side_effect=render_falso):
            self.vista('get', {'action': 'procedimiento'})
        opciones = set(capturado['form'].fields['apikey'].queryset)
        self.assertIn(self.txt_raiz, opciones)
        self.assertNotIn(self.img_raiz, opciones)

    def test_por_defecto_rechaza_una_key_de_imagenes_y_no_mueve_la_de_texto(self):
        from crm import ia_config, view_centro_ia
        self.texto.es_default = True
        self.texto.save()
        peticion = RequestFactory().post('/crm/centro-ia/claves/', {'action': 'marcar_default', 'pk': self.imagen.pk})
        peticion.user = self.usuario
        dato = json.loads(view_centro_ia._marcar_flag(peticion, self.perfil, 'es_default').content)
        self.assertTrue(dato['error'])
        self.assertIn('no puede ser la predeterminada', dato['message'])
        self.imagen.refresh_from_db()
        self.texto.refresh_from_db()
        self.assertEqual((self.imagen.es_default, self.texto.es_default), (False, True))
        self.assertEqual(ia_config.resolver_key_default(self.perfil.id).id, self.texto.id)

    def test_la_lista_de_claves_no_muestra_por_defecto_en_una_key_de_imagenes(self):
        carpeta = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(carpeta, 'view_centro_ia.py'), encoding='utf-8') as archivo:
            self.assertIn('k.puede_default = not k.es_default and not k.etiqueta_capacidad', archivo.read())
        with open(os.path.join(carpeta, 'templates', 'crm', 'centro_ia', '_tarjeta_clave.html'), encoding='utf-8') as archivo:
            self.assertIn('{% if c.puede_default %}', archivo.read())

    def test_una_key_de_imagenes_nunca_queda_como_predeterminada(self):
        self.texto.es_default = True
        self.texto.save()
        self.imagen.es_default = True
        self.imagen.save()
        self.imagen.refresh_from_db()
        self.texto.refresh_from_db()
        self.assertEqual((self.imagen.es_default, self.texto.es_default), (False, True))
        self.texto.modelo = 'image-01'
        self.texto.save()
        self.texto.refresh_from_db()
        self.assertFalse(self.texto.es_default)

    def test_el_respaldo_debe_servir_para_lo_mismo(self):
        otra_img = self.clave('image-01', alias='img2')
        otro_txt = self.clave('MiniMax-M3', alias='txt2')
        self.texto.clave_respaldo = self.imagen
        self.assertIn('servir para lo mismo', self.texto.problema_respaldo())
        self.imagen.clave_respaldo = otro_txt
        self.assertIn('servir para lo mismo', self.imagen.problema_respaldo())
        self.texto.clave_respaldo = otro_txt
        self.assertEqual(self.texto.problema_respaldo(), '')
        self.imagen.clave_respaldo = otra_img
        self.assertEqual(self.imagen.problema_respaldo(), '')

    def test_probar_todas_no_genera_imagenes_de_pago(self):
        from crm import view_centro_ia, view_mientrenamiento
        llm = mock.Mock()
        peticion = RequestFactory().post('/crm/centro-ia/claves/', {'action': 'probar_todas'})
        peticion.user = self.usuario
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm), \
                mock.patch.object(requests, 'post', side_effect=AssertionError('imagen de pago')) as post:
            dato = json.loads(view_centro_ia._probar_todas(peticion, self.perfil).content)
            masivo = json.loads(self.vista('post', {'action': 'testapikey_masivo'}).content)
        post.assert_not_called()
        self.assertEqual((dato['ok_count'], dato['fail_count']), (1, 0))
        self.assertIn('1 clave de imágenes no se probó', dato['message'])
        self.assertTrue(dato['message'].startswith('1 de 1 responden correctamente.'))
        omitida = next(r for r in dato['resultados'] if r['id'] == self.imagen.id)
        self.assertEqual((omitida['ok'], omitida['status'], omitida['activo']), (False, 'incompleta', True))
        self.assertEqual((masivo['ok_count'], masivo['fail_count'], masivo['total']), (1, 0, 2))
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)

    def test_probar_una_key_de_imagenes_en_claves_pide_confirmar_el_aviso_de_costo(self):
        from crm import view_centro_ia
        peticion = RequestFactory().post('/crm/centro-ia/claves/', {'action': 'probar_key', 'pk': self.imagen.pk})
        peticion.user = self.usuario
        with mock.patch.object(view_centro_ia, '_key_del_perfil', return_value=self.imagen), \
                mock.patch.object(requests, 'post', return_value=ok(imagen_b64())):
            dato = json.loads(view_centro_ia._probar_key(peticion, self.perfil).content)
        self.assertEqual((dato['error'], dato['aviso_costo']), (False, True))
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'crm', 'centro_ia', 'index.html')
        with open(ruta, encoding='utf-8') as archivo:
            self.assertIn("function (r) { $btn.prop('disabled', false).html(original); ciaMostrarPrueba(r, true); },", archivo.read())

    def test_la_voz_no_toma_una_key_de_gemini_de_imagenes(self):
        """Revisión 2026-12-08 (ronda 5): la voz elige la clave de la cuenta del agente (`_cargar_llm(perfil_id)`); sin
        cuenta solo toma una de la plataforma, así que la prueba pasa la cuenta de sus claves."""
        import sys
        from voz import services
        texto = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2, modelo='gemini-2.5-flash')
        ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2, modelo='gemini-2.5-flash-image')
        genai = mock.Mock()
        modulo_google = mock.Mock(generativeai=genai)
        with mock.patch.dict(sys.modules, {'google': modulo_google, 'google.generativeai': genai}), \
                mock.patch.object(services, '_llm', None), mock.patch.object(services, '_llm_modelo', None), \
                mock.patch.dict(os.environ, {'VOZ_APIKEY_ALIAS': ''}):
            _llm, modelo = services._cargar_llm(self.perfil.pk)
        self.assertEqual(modelo, texto.modelo)
        genai.GenerativeModel.assert_called_once_with('gemini-2.5-flash')


class KeyDeIADelSistemaTest(Base):
    """Cuarta tanda: la API key de IA del sistema (`Configuracion.token_ia`) nunca hace un chat con un modelo de
    imágenes, ni en «Crear con IA» de Departamentos chatbot ni en el pipeline; y no se cambia a imágenes mientras lo es."""

    RESULTADO = {'nombre': 'D', 'departamento_id': 1, 'opciones_count': 1, 'respuesta': 'r', 'flujo': {}, 'listo': False}

    def configurar(self, key):
        from seguridad.models import Configuracion
        Configuracion.objects.all().delete()
        Configuracion.objects.create(nombre_empresa='X', token_ia=key, ia_features_activas=True)

    def llamar(self, accion, funcion):
        from crm import funciones_departamento_chatbot as fdc
        from agents_ai.ai_actions import dpchatbots_crm
        peticion = RequestFactory().post('/crm/departamentos_chatbot/', {'descripcion': 'Tienda', 'mensaje': 'hola'})
        peticion.user = self.usuario
        simulada = mock.Mock(return_value=dict(self.RESULTADO))
        with mock.patch.object(dpchatbots_crm, funcion, simulada), mock.patch.object(fdc, 'log'):
            dato = json.loads(getattr(fdc, accion)(peticion).content)
        return dato, simulada

    def test_crear_con_ia_no_usa_una_key_de_imagenes_del_sistema(self):
        acciones = (('_generar_departamento_con_ia', 'generar'), ('_generar_departamento_wizard', 'generar_wizard'),
                    ('_wizard_chat', 'conversar'))
        for accion, funcion in acciones:
            with self.subTest(accion=accion):
                self.configurar(self.imagen)
                dato, simulada = self.llamar(accion, funcion)
                simulada.assert_not_called()
                self.assertTrue(dato['error'])
                self.assertIn('deshabilitadas', dato['message'])
                self.configurar(self.texto)
                dato, simulada = self.llamar(accion, funcion)
                self.assertFalse(dato['error'])
                self.assertEqual(simulada.call_args.kwargs['apikey_obj'].id, self.texto.id)

    def test_el_boton_crear_con_ia_no_aparece_con_una_key_de_imagenes(self):
        from agents_ai.providers.capacidades import token_sistema_chat
        from seguridad.models import Configuracion
        self.configurar(self.imagen)
        self.assertIsNone(token_sistema_chat(Configuracion.get_instancia()))
        self.assertIsNone(token_sistema_chat(None))
        self.configurar(self.texto)
        self.assertEqual(token_sistema_chat(Configuracion.get_instancia()).id, self.texto.id)
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'view_departamento_chatbot.py')
        with open(ruta, encoding='utf-8') as archivo:
            self.assertIn("and token_sistema_chat(_confi)\n", archivo.read())

    def test_el_pipeline_no_usa_una_key_de_imagenes_del_sistema(self):
        from agents_ai.ai_actions import pipeline_wa
        from whatsapp import view_pipeline
        self.configurar(self.imagen)
        ApiKeyIA.objects.filter(pk=self.texto.pk).update(estado=False)
        peticion = RequestFactory().post('/whatsapp/pipeline/', {'descripcion': 'Tienda'})
        peticion.user = self.usuario
        with mock.patch.object(pipeline_wa, 'generar', side_effect=AssertionError('chat con imágenes')) as generar:
            dato = json.loads(view_pipeline._generar_pipeline_con_ia(peticion).content)
        generar.assert_not_called()
        self.assertTrue(dato['error'])

    def formulario(self, instancia, **datos):
        from crm.forms import ApiKeyIAForm
        base = {'alias': instancia.alias, 'proveedor': '9', 'modelo': instancia.modelo, 'descripcion': CLAVE,
                'estado': 'on', 'tope_periodo': 'mes'}
        form = ApiKeyIAForm({**base, **datos}, instance=instancia, request=SimpleNamespace(user=self.usuario))
        form.is_valid()
        return form

    def test_no_se_cambia_a_imagenes_la_key_de_ia_del_sistema(self):
        self.configurar(self.texto)
        form = self.formulario(self.texto, modelo='image-01')
        self.assertIn('API key de IA del sistema', ' '.join(form.errors.get('modelo', [])))
        self.texto.refresh_from_db()
        self.assertEqual(self.texto.modelo, 'MiniMax-M3')
        self.assertNotIn('modelo', self.formulario(self.texto, modelo='MiniMax-M2').errors)
        from seguridad.models import Configuracion
        Configuracion.objects.update(token_ia=None)
        self.assertNotIn('modelo', self.formulario(self.texto, modelo='image-01').errors)

    def test_el_respaldo_se_compara_con_el_modelo_nuevo(self):
        otra_img = self.clave('image-01', alias='img2')
        form = self.formulario(self.texto, modelo='image-01', clave_respaldo=str(otra_img.id))
        self.assertNotIn('clave_respaldo', form.errors)
        form = self.formulario(self.texto, modelo='MiniMax-M2', clave_respaldo=str(otra_img.id))
        self.assertIn('servir para lo mismo', ' '.join(form.errors.get('clave_respaldo', [])))

    def test_el_script_no_cambia_a_imagenes_una_key_global_que_responde_chats(self):
        global_txt = ApiKeyIA.objects.create(descripcion='otra-clave', proveedor=9, modelo='MiniMax-M3', alias='Global',
                                             es_global=True)
        self.configurar(global_txt)
        nueva, _ = script.construir_key(9, 'image-01', '', 'Global', CLAVE)
        with self.assertRaises(script.ErrorEntrada):
            script.aplicar(nueva, True)
        global_txt.refresh_from_db()
        self.assertEqual(global_txt.modelo, 'MiniMax-M3')

    def test_una_key_de_imagenes_no_abre_la_puerta_de_la_ia_del_agente(self):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='A')
        agente.apikey.add(self.imagen)  # dato viejo: el formulario ya no lo permite
        with mock.patch.object(topes_ia, '_clave_general', return_value=[]):
            self.assertFalse(topes_ia.tiene_claves(agente))
            agente.apikey.add(self.texto)
            self.assertTrue(topes_ia.tiene_claves(agente))


class RespaldoDeImagenesYGuardiaDeChatTest(Base):
    """Quinta tanda: una key de imágenes no responde un chat por ser respaldo de una de texto, y la guardia central de
    `BaseProvider.get_llm` corta cualquier chat con un modelo de imágenes antes de llamar al proveedor."""

    def setUp(self):
        super().setUp()
        self.principal = self.clave('MiniMax-M3', alias='A')
        self.respaldo = self.clave('MiniMax-M3', alias='B')
        self.principal.clave_respaldo = self.respaldo
        self.principal.save()

    def formulario(self, instancia, **datos):
        from crm.forms import ApiKeyIAForm
        base = {'alias': instancia.alias, 'proveedor': '9', 'modelo': instancia.modelo, 'descripcion': CLAVE,
                'estado': 'on', 'tope_periodo': 'mes'}
        form = ApiKeyIAForm({**base, **datos}, instance=instancia, request=SimpleNamespace(user=self.usuario))
        form.is_valid()
        return form

    def pausar(self, clave):
        from whatsapp import estado_compartido
        estado_compartido.set(topes_ia._marca_ritmo(clave), 1, ttl=60)
        self.assertTrue(topes_ia.en_pausa_de_ritmo(clave))

    def a_imagenes_sin_validar(self, clave):
        ApiKeyIA.objects.filter(pk=clave.pk).update(modelo='image-01')  # dato viejo o camino que se escapó
        clave.refresh_from_db()

    def test_el_formulario_no_cambia_a_imagenes_la_key_que_es_respaldo_de_una_de_texto(self):
        form = self.formulario(self.respaldo, modelo='image-01')
        self.assertIn('respaldo de otra de texto', ' '.join(form.errors.get('modelo', [])))
        self.respaldo.refresh_from_db()
        self.assertEqual(self.respaldo.modelo, 'MiniMax-M3')
        ApiKeyIA.objects.filter(pk=self.principal.pk).update(clave_respaldo=None)
        self.assertNotIn('modelo', self.formulario(self.respaldo, modelo='image-01').errors)

    def test_el_formulario_no_cambia_a_texto_la_key_que_es_respaldo_de_una_de_imagenes(self):
        otra_img = self.clave('image-01', alias='img2')
        self.imagen.clave_respaldo = otra_img
        self.imagen.save()
        form = self.formulario(otra_img, modelo='MiniMax-M2')
        self.assertIn('respaldo de otra de imágenes', ' '.join(form.errors.get('modelo', [])))
        self.assertNotIn('modelo', self.formulario(otra_img, modelo='image-01').errors)

    def test_el_script_con_reemplazar_no_cambia_a_imagenes_una_key_que_es_respaldo_de_texto(self):
        global_a = ApiKeyIA.objects.create(descripcion='clave-a', proveedor=9, modelo='MiniMax-M3', alias='GA',
                                           es_global=True)
        global_b = ApiKeyIA.objects.create(descripcion='clave-b', proveedor=9, modelo='MiniMax-M3', alias='GB',
                                           es_global=True)
        global_a.clave_respaldo = global_b
        global_a.save()
        nueva, _ = script.construir_key(9, 'image-01', '', 'GB', CLAVE)
        with self.assertRaises(script.ErrorEntrada) as error:
            script.aplicar(nueva, True)
        self.assertIn('respaldo de otra de texto', str(error.exception))
        global_b.refresh_from_db()
        self.assertEqual((global_b.modelo, global_b.descripcion), ('MiniMax-M3', 'clave-b'))

    def test_clave_disponible_solo_pasa_a_respaldos_que_sirven_para_lo_mismo(self):
        self.a_imagenes_sin_validar(self.respaldo)
        self.pausar(self.principal)
        self.assertEqual(topes_ia.clave_disponible(self.principal), self.principal)
        self.assertIsNone(topes_ia.clave_disponible(self.principal, excluir={self.principal.id}))
        img2 = self.clave('image-01', alias='img2')
        self.imagen.clave_respaldo = img2
        self.imagen.save()
        self.pausar(self.imagen)
        self.assertEqual(topes_ia.clave_disponible(self.imagen), img2)

    def webservice(self, token):
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='WS')
        agente.apikey.add(self.principal)
        peticion = RequestFactory().post('/api/ia/consultar/', {'mensaje': 'hola'},
                                         HTTP_AUTHORIZATION=f'Bearer {token}')
        return agente, peticion

    def test_el_webservice_con_la_principal_en_pausa_no_hace_chat_con_el_respaldo_de_imagenes(self):
        self.a_imagenes_sin_validar(self.respaldo)
        self.pausar(self.principal)
        _agente, peticion = self.webservice(self.principal.webservice_token)
        vistos = []

        def procesar(mensaje, agente, apikey_obj, provider, model_name, session_id=None):
            vistos.append((apikey_obj.id, model_name))
            return 'hola', {'entrada': 1, 'salida': 1, 'total': 2}
        with mock.patch.object(api_ia, '_procesar_texto', procesar), mock.patch.object(api_ia, 'registrar_traza'), \
                mock.patch.object(api_ia, '_registrar_consumo', create=True):
            respuesta = api_ia.consultar_ia_view(peticion)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(vistos, [(self.principal.id, 'MiniMax-M3')])

    def test_la_guardia_corta_get_llm_de_todos_los_providers_con_un_modelo_de_imagenes(self):
        from agents_ai.providers import _PROVIDERS
        from agents_ai.providers.capacidades import ModeloDeImagenEnChat
        for nombre, proveedor in _PROVIDERS.items():
            for modelo in ('image-01', 'gemini-2.5-flash-image'):
                with self.subTest(proveedor=nombre, modelo=modelo):
                    with self.assertRaises(ModeloDeImagenEnChat):
                        proveedor.get_llm(apikey=CLAVE, model_name=modelo, max_output_tokens=10)
                    with self.assertRaises(ModeloDeImagenEnChat):
                        proveedor.get_llm(CLAVE, modelo, 10, 0.1)
        self.assertIsNotNone(get_provider(9).get_llm(apikey=CLAVE, model_name='MiniMax-M3', max_output_tokens=10))

    def test_probar_una_key_de_gemini_de_imagenes_es_la_unica_excepcion_y_minimax_no_la_tiene(self):
        from agents_ai.providers.capacidades import ModeloDeImagenEnChat
        from crm import view_mientrenamiento
        gemini = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2,
                                         modelo='gemini-2.5-flash-image')
        construido = mock.Mock()
        with mock.patch('agents_ai.providers.gemini.ChatGoogleGenerativeAI', return_value=construido):
            self.assertIs(view_mientrenamiento._construir_llm_prueba(gemini, gemini.modelo), construido)
        with self.assertRaises(ModeloDeImagenEnChat):
            view_mientrenamiento._construir_llm_prueba(self.imagen, 'image-01')
        with self.assertRaises(ModeloDeImagenEnChat):
            get_provider(2).get_llm(apikey=CLAVE, model_name='gemini-2.5-flash-image', max_output_tokens=10)

    def sin_cliente_llm(self):
        """Si la guardia no cortara, se construiría el cliente del proveedor: aquí eso hace fallar la prueba."""
        import langchain_community.chat_models as modelos
        return mock.patch.object(modelos, 'ChatOpenAI', side_effect=AssertionError('se construyó el cliente'))

    def assert_clave_intacta(self, clave, msgerror_antes):
        clave.refresh_from_db()
        self.assertTrue(clave.estado)
        self.assertEqual(clave.msgerror, msgerror_antes)
        self.assertFalse(topes_ia.en_pausa_de_ritmo(clave))
        self.assertFalse(topes_ia.sin_cupo(clave))
        self.assertEqual(ConsumoTokenIA.objects.filter(apikey=clave).count(), 0)

    def test_la_guardia_salta_en_whatsapp_y_la_clave_no_se_toca(self):
        from agents_ai.agente_consultor import AgenteConsultor
        from agents_ai.providers.capacidades import ModeloDeImagenEnChat
        from whatsapp import procesar_mensaje
        antes = self.imagen.msgerror
        with self.sin_cliente_llm(), mock.patch.object(AgenteConsultor, '_get_embeddings', return_value=None):
            with self.assertRaises(ModeloDeImagenEnChat) as error:
                AgenteConsultor(vectorstore_path='', vectorstore_enlaces_path='', provider=self.imagen.proveedor,
                                apikey=self.imagen.descripcion, model_name=(self.imagen.modelo or None),
                                conversacion=None, prompt_template_text='', base_url=None)
        sesion, conversacion = mock.MagicMock(), mock.MagicMock(id=77)
        with mock.patch.object(procesar_mensaje, '_traza') as traza, \
                mock.patch.object(procesar_mensaje, 'notificar_superusers_error'), \
                mock.patch.object(procesar_mensaje, 'notificacion', create=True), \
                self.assertLogs('crm.topes_ia', 'WARNING') as registro:
            decision = procesar_mensaje._atender_error_de_ia(
                error.exception, self.imagen, SimpleNamespace(id=9, nombre='Asistente'), sesion, conversacion,
                mock.MagicMock(), '593900000001', en_proveedor=True)
        self.assertEqual(decision, 'seguir')
        self.assertIn('guardia de chat', ' '.join(registro.output))
        self.assertNotIn('error del proveedor', ' '.join(registro.output))
        self.assertEqual(traza.call_args.kwargs['detalle']['efecto'], topes_ia.EFECTO_SIN_CAMBIO)
        self.assert_clave_intacta(self.imagen, antes)

    def test_la_guardia_salta_en_el_webservice_y_responde_error_sin_tocar_la_clave(self):
        from agents_ai.agente_consultor import AgenteConsultor
        self.a_imagenes_sin_validar(self.respaldo)
        antes = self.respaldo.msgerror
        _agente, peticion = self.webservice(self.principal.webservice_token)
        with self.sin_cliente_llm(), mock.patch.object(AgenteConsultor, '_get_embeddings', return_value=None), \
                mock.patch.object(topes_ia, 'clave_disponible', return_value=self.respaldo), \
                mock.patch.object(api_ia, 'registrar_traza') as traza:
            respuesta = api_ia.consultar_ia_view(peticion)
        self.assertEqual(respuesta.status_code, 500)
        error = next(c.kwargs['detalle'] for c in traza.call_args_list if c.kwargs.get('etapa') == 'ws_error')
        self.assertEqual((error['apikey_id'], error['efecto']), (self.respaldo.id, topes_ia.EFECTO_SIN_CAMBIO))
        self.assertIn('es de imágenes y no responde chats', error['exc'])
        self.assert_clave_intacta(self.respaldo, antes)

    def test_la_guardia_salta_en_el_chat_de_prueba_y_lo_dice_sin_tocar_la_clave(self):
        from agents_ai.agente_consultor import AgenteConsultor
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Prueba')
        antes = self.imagen.msgerror
        from seguridad import perfiles
        peticion = RequestFactory().post('/crm/chat/x/', {'action': 'send', 'mensaje': 'hola'})
        peticion.user = self.usuario
        # El chat de prueba lleva `secure_module` (lote aislamiento_clientes): se aísla el control de módulos y de perfil.
        with self.sin_cliente_llm(), mock.patch.object(AgenteConsultor, '_get_embeddings', return_value=None), \
                mock.patch.object(perfiles, 'respuesta_por_perfil', return_value=None), \
                mock.patch.object(perfiles, 'RUTAS_LIBRES', (peticion.path,)), \
                mock.patch.object(view_chat_agente, 'get_decrypt', return_value=(None, str(agente.id))), \
                mock.patch.object(view_chat_agente, 'addData'), \
                mock.patch.object(AgentesIA, 'apikey_activa', return_value=self.imagen), \
                mock.patch.object(AgentesIA, 'build_enlaces_vectorstore', create=True):
            dato = json.loads(view_chat_agente.chat_agente_view(peticion, 'x').content)
        self.assertTrue(dato['error'])
        self.assertEqual(dato['message'], topes_ia.TEXTO_MODELO_DE_IMAGEN)
        self.assertNotIn('apikey_desactivada', dato)
        self.assert_clave_intacta(self.imagen, antes)

    def sin_clientes_a_mano(self):
        """Los sitios que construyen el cliente de Gemini u OpenAI a mano: si la guardia no cortara, la prueba falla."""
        import langchain_community.chat_models as modelos
        import langchain_google_genai
        pila = contextlib.ExitStack()
        pila.enter_context(mock.patch.object(langchain_google_genai, 'ChatGoogleGenerativeAI',
                                             side_effect=AssertionError('se construyó el cliente de Gemini')))
        pila.enter_context(mock.patch.object(modelos, 'ChatOpenAI',
                                             side_effect=AssertionError('se construyó el cliente de OpenAI')))
        return pila

    def test_la_guardia_salta_en_los_clientes_construidos_a_mano_con_una_key_de_gemini_de_imagenes(self):
        from agents_ai.agentes import auditor
        from agents_ai.ai_actions.base import build_llm, invocar_json
        from agents_ai.providers.capacidades import ModeloDeImagenEnChat
        gemini = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2,
                                         modelo='gemini-2.5-flash-image')
        openai = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=3,
                                         modelo='gemini-2.5-flash-image')
        agente = AgentesIA.objects.create(perfil=self.perfil, nombre='Visión')
        imagen = SimpleUploadedFile('a.png', b'\x89PNG', content_type='image/png')
        ruta = os.path.join(tempfile.mkdtemp(), 'a.png')
        with open(ruta, 'wb') as archivo:
            archivo.write(b'\x89PNG')
        self.addCleanup(shutil.rmtree, os.path.dirname(ruta))
        caminos = {
            'build_llm': lambda clave: build_llm(clave, force_json=True),
            'invocar_json': lambda clave: invocar_json('hola', apikey_obj=clave, origen='prueba'),
            'auditor': lambda clave: auditor._invocar_llm(clave, 'hola'),
            'api_ia_imagen': lambda clave: api_ia._procesar_imagen('hola', imagen, agente, clave,
                                                                   'gemini' if clave.proveedor == 2 else 'openai',
                                                                   clave.modelo),
            'chat_prueba_imagen': lambda clave: view_chat_agente._analizar_imagen(
                ruta, 'a.png', 'hola', clave, 'gemini' if clave.proveedor == 2 else 'openai', agente),
        }
        for clave in (gemini, openai):
            antes = clave.msgerror
            for nombre, camino in caminos.items():
                with self.subTest(proveedor=clave.proveedor, camino=nombre), self.sin_clientes_a_mano():
                    with self.assertRaises(ModeloDeImagenEnChat):
                        camino(clave)
            self.assert_clave_intacta(clave, antes)

    def test_los_clientes_construidos_a_mano_siguen_funcionando_con_una_key_de_texto(self):
        from agents_ai.agentes import auditor
        from agents_ai.ai_actions.base import invocar_json
        gemini = ApiKeyIA.objects.create(perfil=self.perfil, descripcion=CLAVE, proveedor=2, modelo='gemini-2.5-flash')
        cliente = mock.Mock()
        cliente.invoke.return_value = SimpleNamespace(content='{"a": 1}', usage_metadata={'total_tokens': 0},
                                                      response_metadata={})
        with mock.patch('langchain_google_genai.ChatGoogleGenerativeAI', return_value=cliente) as construir:
            self.assertEqual(invocar_json('hola', apikey_obj=gemini, origen='prueba')[0], {'a': 1})
            self.assertEqual(auditor._invocar_llm(gemini, 'hola')[1], 'gemini-2.5-flash')
        self.assertEqual(construir.call_count, 2)
