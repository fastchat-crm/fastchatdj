"""«Usar también para…» y «Probar» de video (Configurar IA › Claves y proveedores): una clave global de MiniMax crea
una hermana con otro modelo sin volver a pegar la clave, y la prueba de video es asíncrona, con confirmación de costo,
freno por clave y consumo registrado. Base SQLite en memoria, claves falsas y MiniMax simulado (ninguna prueba sale a la
red):

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py crm.test_clave_varios_usos
"""
import json
import logging
import os
import re
import time
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

import requests  # noqa: E402
from django.core import checks  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402

from agents_ai import generacion_video  # noqa: E402
from autenticacion.models import Usuario  # noqa: E402
from crm import claves_defecto, prueba_video, view_centro_ia, view_centro_ia_claves, view_centro_ia_hermanas  # noqa: E402
from crm import topes_ia, view_mientrenamiento  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA, huella_clave  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_entorno = {}
SECRETO = 'sk-PRUEBA-FALSA-MINIMAX-NO-REAL-0000-wxyz'
BASE_PROPIA = 'https://api.minimaxi.com/v1'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def respuesta(cuerpo, estado=200):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo)


ENLACE = 'https://cdn.minimax.io/clip-inventado.mp4'


def exito(**extra):
    return respuesta(extra)


def tarea(estado, enlace=None):
    return respuesta({'task': {'status': estado, 'content': {'url': enlace} if enlace is not None else {}}})


def error(http, codigo):
    return respuesta({'error': {'code': codigo, 'message': 'texto inventado'}}, http)


class RedisFalso:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None, nx=False):
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def delete(self, *claves):
        for clave in claves:
            self.datos.pop(clave, None)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create(username='jefe_cvu', email='jefe@ejemplo.com', is_superuser=True,
                                           is_staff=True)
        cls.cliente = Usuario.objects.create(username='cliente_cvu', email='cli@ejemplo.com', is_staff=True)
        cls.perfil_admin = PerfilNegocioIA.objects.create(usuario=cls.admin, nombre_empresa='Plataforma')
        cls.perfil_cliente = PerfilNegocioIA.objects.create(usuario=cls.cliente, nombre_empresa='Cliente Demo')

    def setUp(self):
        cache.clear()
        self.redis = RedisFalso()
        self.parchear_redis()
        self.imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, alias='Mi MiniMax',
                                              proveedor=9, modelo='image-01', base_url=BASE_PROPIA,
                                              usuario='usuario-falso', contrasena='contrasena-falsa')
        self.llamadas = []
        self.addCleanup(mock.patch.stopall)

    def parchear_redis(self):
        mock.patch.object(estado_compartido, '_conexion', return_value=self.redis).start()

    def peticion(self, usuario, datos, sesion=None):
        peticion = RequestFactory().post('/crm/centro-ia/claves/', datos)
        peticion.user, peticion.session, peticion._messages = usuario, sesion if sesion is not None else {}, mock.MagicMock()
        return peticion

    def accion(self, usuario, datos, sesion=None):
        peticion = self.peticion(usuario, datos, sesion)
        perfil = PerfilNegocioIA.objects.get(usuario=usuario)
        with mock.patch.object(view_centro_ia, 'log'), mock.patch.object(view_centro_ia_hermanas, 'log'):
            return json.loads(view_centro_ia._procesar_accion(peticion, perfil).content)

    def minimax(self, *respuestas):
        parche = mock.patch.object(requests, 'request', side_effect=list(respuestas))
        self.llamadas = parche.start()
        return self.llamadas

    def video(self, modelo='MiniMax-H3-Lite', **extra):
        return ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion=SECRETO, alias='Video',
                                       proveedor=9, modelo=modelo, base_url=BASE_PROPIA, **extra)


class HermanaTest(Base):
    def pedir(self, sesion, funcion='video', modelo='MiniMax-H3-Lite', usar='0', usuario=None, pk=None):
        return self.accion(usuario or self.admin, {'action': 'simular_clave_hermana', 'pk': str(pk or self.imagen.pk),
                                                   'funcion': funcion, 'modelo': modelo, 'usar': usar}, sesion)

    def aceptar(self, sesion, huella, usuario=None):
        return self.accion(usuario or self.admin, {'action': 'confirmar_clave_hermana', 'huella': huella}, sesion)

    def test_simular_no_crea_nada_y_no_muestra_la_clave(self):
        sesion = {}
        r = self.pedir(sesion)
        self.assertFalse(r['error'], r)
        self.assertEqual(ApiKeyIA.objects.filter(status=True).count(), 1)
        for texto in (SECRETO, 'contrasena-falsa', 'usuario-falso', 'sk-PRUEBA'):
            self.assertNotIn(texto, r['html'])
            self.assertNotIn(texto, json.dumps(r))
        self.assertIn('MiniMax-H3-Lite', r['html'])
        self.assertIn('Video', r['html'])
        self.assertIn('…wxyz', r['html'])
        self.assertNotIn(SECRETO, json.dumps(sesion))

    def test_aceptar_crea_la_hermana_con_la_misma_clave_sin_asignarla(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        r = self.aceptar(sesion, huella)
        self.assertFalse(r['error'], r)
        hermana = ApiKeyIA.objects.get(modelo='MiniMax-H3-Lite')
        self.assertEqual((hermana.descripcion, hermana.proveedor, hermana.es_global, hermana.perfil_id, hermana.base_url,
                          hermana.estado, hermana.status), (SECRETO, 9, True, None, BASE_PROPIA, True, True))
        self.assertEqual((hermana.usuario, hermana.contrasena), ('usuario-falso', 'contrasena-falsa'))
        self.assertEqual(hermana.alias, 'Mi MiniMax · Video')
        self.assertNotEqual(hermana.webservice_token, self.imagen.webservice_token)
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))
        self.imagen.refresh_from_db()
        self.assertEqual(self.imagen.modelo, 'image-01')
        self.assertNotIn(SECRETO, json.dumps(r))

    def test_la_confirmacion_es_de_un_solo_uso(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        self.assertFalse(self.aceptar(sesion, huella)['error'])
        self.assertTrue(self.aceptar(sesion, huella)['error'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').count(), 1)

    def test_una_huella_equivocada_o_vencida_no_crea_nada(self):
        sesion = {}
        self.pedir(sesion)
        self.assertTrue(self.aceptar(dict(sesion), 'otra')['error'])
        sesion['clave_hermana_simulacion']['expira'] = time.time() - 1
        self.assertIn('venció', self.aceptar(sesion, sesion['clave_hermana_simulacion']['huella'])['message'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())

    def test_no_duplica_una_hermana_activa_con_ese_modelo_y_esa_clave(self):
        sesion = {}
        self.aceptar(sesion, self.pedir(sesion)['huella'])
        r = self.pedir({})
        self.assertTrue(r['error'])
        self.assertIn('Ya existe', r['message'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').count(), 1)

    def test_dos_confirmaciones_del_mismo_modelo_crean_una_sola_hermana(self):
        primera, segunda = {}, {}
        huella_1 = self.pedir(primera)['huella']
        huella_2 = self.pedir(segunda)['huella']
        self.assertFalse(self.aceptar(primera, huella_1)['error'])
        r = self.aceptar(segunda, huella_2)
        self.assertTrue(r['error'])
        self.assertIn('Ya existe', r['message'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').count(), 1)

    def test_la_confirmacion_bloquea_la_clave_de_origen_y_revisa_la_hermana_dentro_de_la_transaccion(self):
        fuente = leer('crm/view_centro_ia_hermanas.py')
        bloque = fuente.split('with transaction.atomic():', 1)[1]
        self.assertLess(bloque.index('select_for_update'), bloque.index('_hermana_existente'))
        self.assertLess(bloque.index('_hermana_existente'), bloque.index('form.save()'))

    def test_una_hermana_eliminada_se_puede_volver_a_crear(self):
        sesion = {}
        self.aceptar(sesion, self.pedir(sesion)['huella'])
        ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').update(status=False)
        sesion = {}
        self.assertFalse(self.aceptar(sesion, self.pedir(sesion)['huella'])['error'])

    def test_otro_modelo_con_la_misma_clave_si_se_crea(self):
        for modelo in ('MiniMax-H3-Lite', 'MiniMax-H3'):
            sesion = {}
            self.assertFalse(self.aceptar(sesion, self.pedir(sesion, modelo=modelo)['huella'])['error'], modelo)
        self.assertEqual(ApiKeyIA.objects.filter(descripcion_huella=huella_clave(SECRETO)).count(), 3)

    def test_la_hermana_de_texto_usa_un_modelo_de_chat(self):
        sesion = {}
        r = self.aceptar(sesion, self.pedir(sesion, funcion='texto', modelo='MiniMax-M3')['huella'])
        self.assertFalse(r['error'], r)
        hermana = ApiKeyIA.objects.get(modelo='MiniMax-M3')
        self.assertEqual(hermana.alias, 'Mi MiniMax · Texto (chat)')
        self.assertEqual(claves_defecto.problema(hermana, claves_defecto.GENERAL), '')

    def test_el_modelo_tiene_que_ser_de_la_funcion(self):
        for funcion, modelo in (('texto', 'MiniMax-H3-Lite'), ('video', 'MiniMax-M3'), ('texto', 'image-01'),
                                ('texto', 'gpt-4o-mini'), ('video', ''), ('radio', 'MiniMax-M3')):
            r = self.pedir({}, funcion=funcion, modelo=modelo)
            self.assertTrue(r['error'], (funcion, modelo))
        self.assertEqual(ApiKeyIA.objects.count(), 1)

    def test_solo_el_administrador_y_solo_claves_globales_de_minimax(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion=SECRETO, proveedor=9,
                                         modelo='MiniMax-M2', alias='De cliente')
        openai = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-openai-0000', proveedor=3,
                                         modelo='gpt-4o-mini')
        peticion = self.peticion(self.cliente, {'pk': str(self.imagen.pk), 'funcion': 'video',
                                                'modelo': 'MiniMax-H3-Lite'})
        self.assertEqual(view_centro_ia_hermanas.simular_clave_hermana(peticion).status_code, 403)
        self.assertEqual(view_centro_ia_hermanas.confirmar_clave_hermana(peticion).status_code, 403)
        for clave in (propia, openai):
            self.assertTrue(self.pedir({}, funcion='video', pk=clave.pk)['error'], clave.alias)
        r = self.accion(self.cliente, {'action': 'simular_clave_hermana', 'pk': str(self.imagen.pk), 'funcion': 'video',
                                       'modelo': 'MiniMax-H3-Lite'})
        self.assertTrue(r['error'])
        self.assertEqual(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').count(), 0)

    def test_una_clave_desactivada_no_tiene_hermanas(self):
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(estado=False)
        self.assertIn('desactivada', self.pedir({})['message'])

    def test_si_la_clave_cambia_mientras_revisas_no_se_crea(self):
        sesion = {}
        huella = self.pedir(sesion)['huella']
        ApiKeyIA.objects.filter(pk=self.imagen.pk).update(descripcion='sk-falsa-otra-clave-9999')
        r = self.aceptar(sesion, huella)
        self.assertTrue(r['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())

    def test_dejarla_como_predeterminada_muestra_la_simulacion_y_la_aplica_al_aceptar(self):
        sesion = {}
        r = self.pedir(sesion, usar='1')
        self.assertIn('Y como predeterminada', r['html'])
        self.assertIn('Sin elegir', r['html'])
        self.assertIn('MiniMax-H3-Lite', r['html'].split('Y como predeterminada', 1)[1])
        self.assertIsNone(claves_defecto.clave_elegida(claves_defecto.VIDEO))
        self.assertEqual(r['html'].count('Esto es lo que va a pasar'), 1)
        self.assertFalse(self.aceptar(sesion, r['huella'])['error'])
        hermana = ApiKeyIA.objects.get(modelo='MiniMax-H3-Lite')
        self.assertEqual(claves_defecto.clave_elegida(claves_defecto.VIDEO), hermana)

    def test_si_lo_elegido_cambia_mientras_revisas_no_se_asigna(self):
        sesion = {}
        huella = self.pedir(sesion, usar='1')['huella']
        otra = self.video(modelo='MiniMax-H3')
        claves_defecto.guardar(claves_defecto.VIDEO, str(otra.pk))
        self.assertTrue(self.aceptar(sesion, huella)['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-H3-Lite').exists())

    def test_el_formulario_valida_con_las_mismas_reglas(self):
        peticion = self.peticion(self.cliente, {})
        form = view_centro_ia_hermanas._formulario(peticion, self.imagen, 'video', 'MiniMax-H3-Lite')
        self.assertFalse(form.is_valid())
        self.assertIn('modelo', form.errors)
        peticion = self.peticion(self.admin, {})
        form = view_centro_ia_hermanas._formulario(peticion, self.imagen, 'video', 'MiniMax-H3-Lite')
        self.assertTrue(form.is_valid(), form.errors)

    def test_el_contexto_de_la_pantalla_ofrece_las_funciones_y_los_modelos(self):
        opciones = view_centro_ia_hermanas.opciones()
        self.assertEqual(set(opciones), {'texto', 'imagenes', 'video'})
        self.assertIn('MiniMax-M3', [m['valor'] for m in opciones['texto']['modelos']])
        self.assertEqual([m['valor'] for m in opciones['imagenes']['modelos']], ['image-01'])
        self.assertIn('MiniMax-H3-Lite', [m['valor'] for m in opciones['video']['modelos']])
        self.assertEqual([m['valor'] for m in opciones['video']['modelos']],
                         ['MiniMax-H3', 'MiniMax-H3-Lite', 'MiniMax-H3-Highspeed'])
        r = self.pedir({}, funcion='video', modelo='MiniMax-Hailuo')
        self.assertTrue(r['error'])
        self.assertFalse(ApiKeyIA.objects.filter(modelo='MiniMax-Hailuo').exists())
        self.assertFalse([m for f in opciones.values() for m in f['modelos'] if m['texto'].startswith('[')])
        datos = view_centro_ia_claves.datos_de_tarjetas([self.imagen])[self.imagen.pk]
        self.assertTrue(datos['puede_hermana'])
        self.assertEqual(datos['funcion_hermana'], 'imagenes')
        ajena = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion=SECRETO, proveedor=9, modelo='MiniMax-M3')
        self.assertFalse(view_centro_ia_claves.datos_de_tarjetas([ajena])[ajena.pk]['puede_hermana'])


class ConPermisoDeAdministrador(Base):
    """Revisión 2026-12-08: estas pruebas llaman directo al cliente de video y al «Probar» con una clave de la plataforma;
    con el control único eso exige un permiso, aquí el del Administrador de la plataforma (el que da la vista)."""

    def setUp(self):
        super().setUp()
        from django.test import RequestFactory
        from crm import ia_disponible
        peticion = RequestFactory().get('/')
        peticion.session = {}
        permiso = ia_disponible.autorizar_administrador(self.admin, peticion)
        permiso.__enter__()
        self.addCleanup(permiso.__exit__, None, None, None)


class VideoApiTest(ConPermisoDeAdministrador):
    def test_crear_tarea_pide_el_clip_mas_corto_a_la_api_v2_con_el_modelo_de_la_clave(self):
        clave = self.video()
        llamadas = self.minimax(exito(task_id='tarea-1'))
        self.assertEqual(generacion_video.crear_tarea(clave), 'tarea-1')
        args, kwargs = llamadas.call_args
        self.assertEqual(args, ('POST', 'https://api.minimaxi.com/v2/video_generation'))
        self.assertEqual(kwargs['json'], {
            'model': 'MiniMax-H3-Lite', 'content': [{'type': 'text', 'text': generacion_video.PROMPT_PRUEBA_VIDEO}],
            'resolution': '768P', 'duration': 4, 'generate_audio': False})
        self.assertEqual(kwargs['headers'], {'Authorization': f'Bearer {SECRETO}'})
        self.assertFalse(kwargs['allow_redirects'])
        self.assertLessEqual(max(kwargs['timeout']), 10)

    def test_sin_base_propia_usa_el_host_oficial_en_v2(self):
        clave = self.video(modelo='MiniMax-H3')
        ApiKeyIA.objects.filter(pk=clave.pk).update(base_url='')
        clave.refresh_from_db()
        llamadas = self.minimax(exito(task_id='tarea-1'))
        generacion_video.crear_tarea(clave)
        self.assertEqual(llamadas.call_args[0][1], 'https://api.minimax.io/v2/video_generation')

    def test_solo_acepta_claves_de_video_h3_de_minimax_y_hosts_oficiales(self):
        self.minimax()
        hailuo = self.video(modelo='MiniMax-Hailuo')
        for clave in (self.imagen, ApiKeyIA(proveedor=3, modelo='MiniMax-H3', descripcion='x'), hailuo):
            with self.assertRaises(generacion_video.ErrorVideo) as cm:
                generacion_video.crear_tarea(clave)
            self.assertEqual(cm.exception.categoria, 'configuracion')
        ajena = self.video(modelo='MiniMax-H3')
        ApiKeyIA.objects.filter(pk=ajena.pk).update(base_url='https://servidor-ajeno.example.com/v1')
        ajena.refresh_from_db()
        with self.assertRaises(generacion_video.ErrorVideo):
            generacion_video.crear_tarea(ajena)
        self.assertFalse(requests.request.called)

    def test_la_duracion_va_de_4_a_15_y_el_id_de_la_tarea_se_valida(self):
        clave = self.video()
        self.minimax(exito(task_id='../otra'), exito(task_id=''))
        for duracion in (3, 16, True):
            with self.assertRaises(generacion_video.ErrorVideo):
                generacion_video.crear_tarea(clave, duracion=duracion)
        for _ in range(2):
            with self.assertRaises(generacion_video.ErrorVideo) as cm:
                generacion_video.crear_tarea(clave)
            self.assertEqual(cm.exception.categoria, 'respuesta')
        with self.assertRaises(generacion_video.ErrorVideo):
            generacion_video.consultar_tarea(clave, '../otra')

    def test_consultar_distingue_en_curso_listo_y_fallido(self):
        clave = self.video()
        self.minimax(tarea('queued'), tarea('running'), tarea('succeeded', ENLACE), tarea('failed'),
                     tarea('cancelled'), tarea('rareza'))
        self.assertEqual(generacion_video.consultar_tarea(clave, 't-1'), ('en_curso', ''))
        self.assertEqual(generacion_video.consultar_tarea(clave, 't-1'), ('en_curso', ''))
        self.assertEqual(generacion_video.consultar_tarea(clave, 't-1'), ('listo', ENLACE))
        for categoria in ('tarea', 'tarea', 'respuesta'):
            with self.assertRaises(generacion_video.ErrorVideo) as cm:
                generacion_video.consultar_tarea(clave, 't-1')
            self.assertEqual(cm.exception.categoria, categoria)
        args = requests.request.call_args_list[0][0]
        self.assertEqual(args, ('GET', 'https://api.minimaxi.com/v2/query/video_generation/t-1'))

    def test_traduce_los_http_y_los_codigos_de_minimax(self):
        clave = self.video()
        casos = ((error(400, 2013), 'parametros'), (error(401, 1004), 'autenticacion'), (error(402, 1008), 'saldo'),
                 (error(422, 1026), 'contenido'), (error(429, 1002), 'cuota'), (error(500, 1000), 'error'),
                 (respuesta({}, 401), 'autenticacion'), (respuesta({}, 502), 'error'),
                 (respuesta({'error': {'code': 1008}}, 200), 'saldo'), (respuesta({'error': {'code': 1026}}, 200), 'contenido'))
        for respuesta_falsa, categoria in casos:
            self.minimax(respuesta_falsa)
            with self.assertRaises(generacion_video.ErrorVideo) as cm:
                generacion_video.crear_tarea(clave)
            self.assertEqual(cm.exception.categoria, categoria)
            mock.patch.stopall()

    def test_un_fallo_de_red_no_filtra_la_clave(self):
        clave = self.video()
        parche = mock.patch.object(requests, 'request', side_effect=requests.ConnectionError(f'fallo con {SECRETO}'))
        parche.start()
        with self.assertLogs(level=logging.DEBUG) as registros, self.assertRaises(generacion_video.ErrorVideo) as cm:
            logging.getLogger('agents_ai').warning('marca')
            generacion_video.crear_tarea(clave)
        self.assertEqual(cm.exception.categoria, 'conexion')
        self.assertNotIn(SECRETO, str(cm.exception))
        self.assertNotIn(SECRETO, '\n'.join(registros.output))

    def test_el_enlace_solo_se_muestra_por_https_de_un_dominio_de_minimax(self):
        clave = self.video()
        validos = ('https://cdn.minimax.io/v.mp4', 'https://file.cdn.minimaxi.com/a/v.mp4')
        invalidos = ('http://cdn.minimax.io/v.mp4', 'javascript:alert(1)', 'https://minimax.io.ajeno.com/v.mp4',
                     'https://ajeno.com/minimax.io/v.mp4', 'https://usuario@cdn.minimax.io/v.mp4', '',
                     'https://notminimax.io/v.mp4')
        for enlace in validos + invalidos:
            self.minimax(tarea('succeeded', enlace))
            self.assertEqual(generacion_video.consultar_tarea(clave, 't-1'),
                             ('listo', enlace if enlace in validos else ''), enlace)
            mock.patch.stopall()

    def test_un_host_ajeno_no_muestra_el_enlace_y_el_log_solo_lleva_el_host(self):
        clave = self.video()
        firmado = 'https://almacen.ajeno-ejemplo.com/clips/v.mp4?Signature=FIRMA-SECRETA-123&Expires=99'
        self.minimax(tarea('succeeded', firmado))
        with self.assertLogs('agents_ai.generacion_video', level='WARNING') as registros:
            r = generacion_video.consultar_tarea(clave, 't-1')
        self.assertEqual(r, ('listo', ''))
        texto = '\n'.join(registros.output)
        self.assertIn('almacen.ajeno-ejemplo.com', texto)
        for prohibido in ('FIRMA-SECRETA', 'Signature', 'clips/v.mp4', 'https://'):
            self.assertNotIn(prohibido, texto)

    def test_con_un_host_ajeno_la_prueba_igual_termina_bien_sin_enlace(self):
        clave = self.video()
        self.minimax(exito(task_id='t-1'), tarea('succeeded', 'https://almacen.ajeno-ejemplo.com/v.mp4?Signature=x'))
        prueba_video.iniciar(clave)
        r = prueba_video.estado(clave)
        self.assertEqual((r['ok'], r['respuesta'], r['enlace']), (True, 'Clip de 4 s generado', ''))
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)

    def test_el_costo_aproximado_sale_de_modelos_y_precios(self):
        self.assertEqual(prueba_video.texto_costo('MiniMax-H3-Lite'), '0,16')
        self.assertEqual(prueba_video.texto_costo('MiniMax-H3-Highspeed'), '0,24')
        self.assertEqual(prueba_video.texto_costo('MiniMax-H3'), '0,32')
        self.assertEqual(prueba_video.texto_costo('MiniMax-Hailuo'), '')
        self.assertEqual(generacion_video.tokens_de_video(4), 4000)
        from crm import costos_ia
        self.assertNotIn('minimax-hailuo', costos_ia.PRECIOS_USD_POR_MILLON)


class PruebaVideoTest(ConPermisoDeAdministrador):
    def setUp(self):
        super().setUp()
        self.clave = self.video()

    def clave_de(self, tipo):
        return f'prueba_video:{tipo}:{self.clave.pk}'

    def test_iniciar_crea_la_tarea_y_no_espera_al_video(self):
        llamadas = self.minimax(exito(task_id='tarea-1'))
        r = prueba_video.iniciar(self.clave)
        self.assertEqual((r['ok'], r['pendiente'], r['espera']), (True, True, 5))
        self.assertEqual(llamadas.call_count, 1)
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)

    def test_hailuo_no_tiene_prueba_y_no_llama_al_proveedor(self):
        llamadas = self.minimax()
        hailuo = self.video(modelo='MiniMax-Hailuo')
        r = prueba_video.iniciar(hailuo)
        self.assertEqual((r['ok'], r['titulo']), (False, 'Prueba no disponible'))
        self.assertFalse(llamadas.called)

    def test_freno_una_prueba_cada_10_minutos_por_clave(self):
        llamadas = self.minimax(exito(task_id='tarea-1'))
        prueba_video.iniciar(self.clave)
        estado_compartido.delete(self.clave_de('tarea'))
        r = prueba_video.iniciar(self.clave)
        self.assertEqual((r['ok'], r['titulo']), (False, 'Prueba reciente'))
        self.assertIn('10 minutos', r['message'])
        self.assertEqual(llamadas.call_count, 1)
        otra = self.video(modelo='MiniMax-H3')
        mock.patch.stopall()
        self.parchear_redis()
        self.minimax(exito(task_id='tarea-2'))
        self.assertTrue(prueba_video.iniciar(otra)['pendiente'])

    def test_con_una_tarea_en_curso_se_retoma_sin_pedir_otra(self):
        llamadas = self.minimax(exito(task_id='tarea-1'))
        prueba_video.iniciar(self.clave)
        self.assertTrue(prueba_video.iniciar(self.clave)['pendiente'])
        self.assertEqual(llamadas.call_count, 1)

    def test_el_tope_de_la_clave_y_los_topes_globales_cortan_antes_de_llamar(self):
        llamadas = self.minimax(exito(task_id='tarea-1'))
        ApiKeyIA.objects.filter(pk=self.clave.pk).update(tope_tokens=100, tope_periodo='mes')
        self.clave.refresh_from_db()
        ConsumoTokenIA.objects.create(apikey=self.clave, tokens_entrada=0, tokens_salida=500, tokens_total=500,
                                      modelo=self.clave.modelo, origen='otro')
        r = prueba_video.iniciar(self.clave)
        self.assertEqual((r['ok'], r['titulo']), (False, 'Tope alcanzado'))
        self.assertFalse(llamadas.called)
        self.assertIsNone(estado_compartido.get(self.clave_de('freno')))
        ApiKeyIA.objects.filter(pk=self.clave.pk).update(tope_tokens=None)
        self.clave.refresh_from_db()
        with mock.patch.object(topes_ia, 'evaluar_topes', return_value=mock.Mock(cortar=True)):
            self.assertEqual(prueba_video.iniciar(self.clave)['titulo'], 'Tope alcanzado')
        self.assertFalse(llamadas.called)

    def test_si_no_se_pudo_crear_la_tarea_se_libera_el_freno_y_la_clave_no_se_toca(self):
        self.minimax(error(401, 1004), exito(task_id='tarea-1'))
        r = prueba_video.iniciar(self.clave)
        self.assertEqual((r['ok'], r['clase'], r['status'], r['titulo']),
                         (False, 'credencial', 'auth', 'Clave rechazada por el proveedor'))
        self.clave.refresh_from_db()
        self.assertTrue(self.clave.estado)
        self.assertTrue(prueba_video.iniciar(self.clave)['pendiente'])

    def test_los_errores_se_clasifican_como_en_las_imagenes(self):
        casos = ((402, 1008, 'cupo', 'quota'), (429, 1002, 'ritmo', 'ritmo'), (422, 1026, 'contenido', 'contenido'))
        for http, codigo, clase, estado in casos:
            self.redis.datos.clear()
            mock.patch.stopall()
            self.parchear_redis()
            self.minimax(error(http, codigo))
            r = prueba_video.iniciar(self.clave)
            self.assertEqual((r['clase'], r['status']), (clase, estado), codigo)
            self.assertNotIn('MiniMax-H3-Lite', r['message'])

    def test_estado_pendiente_y_luego_listo_registra_el_consumo_una_sola_vez(self):
        llamadas = self.minimax(exito(task_id='tarea-1'), tarea('running'), tarea('succeeded', ENLACE))
        prueba_video.iniciar(self.clave)
        pendiente = prueba_video.estado(self.clave)
        self.assertEqual((pendiente['ok'], pendiente['pendiente']), (True, True))
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)
        listo = prueba_video.estado(self.clave)
        self.assertEqual((listo['ok'], listo['status'], listo['enlace']), (True, 'ok', ENLACE))
        self.assertTrue(listo['aviso_costo'])
        self.assertIn('0,16 USD', listo['message'])
        consumo = ConsumoTokenIA.objects.get()
        self.assertEqual((consumo.apikey_id, consumo.tokens_salida, consumo.tokens_total, consumo.modelo, consumo.origen),
                         (self.clave.pk, 4000, 4000, 'MiniMax-H3-Lite', 'otro'))
        sin_tarea = prueba_video.estado(self.clave)
        self.assertEqual(sin_tarea['titulo'], 'Sin prueba en curso')
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)
        self.assertEqual(llamadas.call_count, 3)

    def test_si_la_tarea_falla_no_se_cobra_ni_se_apaga_la_clave(self):
        self.minimax(exito(task_id='tarea-1'), tarea('failed'))
        prueba_video.iniciar(self.clave)
        r = prueba_video.estado(self.clave)
        self.assertEqual((r['ok'], r['clase']), (False, 'desconocido'))
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)
        self.clave.refresh_from_db()
        self.assertTrue(self.clave.estado)

    def test_una_credencial_rechazada_al_consultar_no_apaga_la_clave(self):
        self.minimax(exito(task_id='tarea-1'), error(401, 1004))
        prueba_video.iniciar(self.clave)
        r = prueba_video.estado(self.clave)
        self.assertEqual((r['clase'], r['status']), ('credencial', 'auth'))
        self.clave.refresh_from_db()
        self.assertTrue(self.clave.estado)

    def test_una_tarea_que_tarda_mas_del_maximo_se_da_por_perdida(self):
        self.minimax(exito(task_id='tarea-1'), tarea('running'))
        prueba_video.iniciar(self.clave)
        actual = estado_compartido.get(self.clave_de('tarea'))
        actual['inicio'] -= prueba_video.ESPERA_MAX_SEG + 1
        estado_compartido.set(self.clave_de('tarea'), actual, 600)
        r = prueba_video.estado(self.clave)
        self.assertEqual((r['ok'], r['titulo']), (False, 'La tarea tardó demasiado'))
        self.assertIsNone(estado_compartido.get(self.clave_de('tarea')))

    def test_una_clave_reactivada_por_la_prueba_exitosa_y_sin_enlace_valido(self):
        ApiKeyIA.objects.filter(pk=self.clave.pk).update(estado=False)
        self.clave.refresh_from_db()
        self.minimax(exito(task_id='t'), tarea('succeeded', 'http://inseguro.example.com/v.mp4'))
        prueba_video.iniciar(self.clave)
        r = prueba_video.estado(self.clave)
        self.assertTrue(r['ok'])
        self.assertEqual(r['enlace'], '')
        self.clave.refresh_from_db()
        self.assertTrue(self.clave.estado)


class VariosProcesosTest(ConPermisoDeAdministrador):
    def setUp(self):
        super().setUp()
        self.clave = self.video()

    def otro_proceso(self):
        cache.clear()

    def test_prueba_video_no_usa_la_cache_de_django_que_es_de_cada_proceso(self):
        for ruta in ('crm/prueba_video.py', 'agents_ai/generacion_video.py'):
            fuente = leer(ruta)
            self.assertNotIn('django.core.cache', fuente, ruta)
            self.assertNotIn('cache.add', fuente, ruta)
        self.assertIn('estado_compartido', leer('crm/prueba_video.py'))

    def test_el_freno_vale_aunque_cada_peticion_caiga_en_otro_proceso(self):
        llamadas = self.minimax(exito(task_id='tarea-1'), exito(task_id='tarea-2'))
        self.assertTrue(prueba_video.iniciar(self.clave)['pendiente'])
        self.otro_proceso()
        estado_compartido.delete(f'prueba_video:tarea:{self.clave.pk}')
        self.otro_proceso()
        self.assertEqual(prueba_video.iniciar(self.clave)['titulo'], 'Prueba reciente')
        self.assertEqual(llamadas.call_count, 1)

    def test_el_sondeo_encuentra_la_tarea_en_otro_proceso_y_el_consumo_se_registra_una_vez(self):
        self.minimax(exito(task_id='tarea-1'), tarea('running'), tarea('succeeded', ENLACE), tarea('succeeded', ENLACE))
        prueba_video.iniciar(self.clave)
        self.otro_proceso()
        self.assertTrue(prueba_video.estado(self.clave)['pendiente'])
        self.otro_proceso()
        self.assertTrue(prueba_video.estado(self.clave)['ok'])
        self.otro_proceso()
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)
        estado_compartido.set(f'prueba_video:tarea:{self.clave.pk}', {'id': 'tarea-1', 'inicio': time.time(),
                                                                      'modelo': self.clave.modelo}, 600)
        self.assertTrue(prueba_video.estado(self.clave)['ok'])
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)

    def test_dos_peticiones_simultaneas_crean_una_sola_tarea(self):
        llamadas = self.minimax(exito(task_id='tarea-1'), exito(task_id='tarea-2'))
        self.assertTrue(estado_compartido.add(f'prueba_video:freno:{self.clave.pk}', 1, 600))
        self.assertEqual(prueba_video.iniciar(self.clave)['titulo'], 'Prueba reciente')
        self.assertFalse(llamadas.called)


class VistaProbarTest(Base):
    def setUp(self):
        super().setUp()
        self.clave = self.video()

    def test_probar_una_clave_de_video_no_pasa_por_la_prueba_de_chat(self):
        self.minimax(exito(task_id='tarea-1'))
        with mock.patch.object(view_mientrenamiento, '_probar_apikey_simple') as chat:
            r = self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.clave.pk)})
        chat.assert_not_called()
        self.assertEqual((r['error'], r['pendiente'], r['espera']), (False, True, 5))

    def test_el_estado_lo_lee_el_servidor_y_el_cliente_no_manda_ninguna_tarea(self):
        llamadas = self.minimax(exito(task_id='tarea-1'), tarea('running'))
        self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.clave.pk)})
        r = self.accion(self.admin, {'action': 'probar_video_estado', 'pk': str(self.clave.pk), 'task_id': 'ajena'})
        self.assertTrue(r['pendiente'])
        self.assertTrue(llamadas.call_args[0][1].endswith('/query/video_generation/tarea-1'))

    def test_un_cliente_no_prueba_ni_consulta_una_clave_global(self):
        llamadas = self.minimax()
        for accion in ('probar_key', 'probar_video_estado'):
            r = self.accion(self.cliente, {'action': accion, 'pk': str(self.clave.pk)})
            self.assertEqual((r['error'], r['message']), (True, 'No se encontró la API key.'), accion)
        self.assertFalse(llamadas.called)

    def test_consultar_el_estado_de_una_clave_que_no_es_de_video_se_rechaza(self):
        llamadas = self.minimax()
        r = self.accion(self.admin, {'action': 'probar_video_estado', 'pk': str(self.imagen.pk)})
        self.assertEqual((r['error'], r['message']), (True, 'Esta clave no es de video.'))
        self.assertFalse(llamadas.called)

    def test_una_prueba_exitosa_responde_con_el_enlace_y_marca_video(self):
        self.minimax(exito(task_id='t'), tarea('succeeded', ENLACE))
        self.accion(self.admin, {'action': 'probar_key', 'pk': str(self.clave.pk)})
        r = self.accion(self.admin, {'action': 'probar_video_estado', 'pk': str(self.clave.pk)})
        self.assertEqual((r['error'], r['pendiente'], r['es_video'], r['aviso_costo'], r['enlace']),
                         (False, False, True, True, ENLACE))


class PruebaTextoTest(ConPermisoDeAdministrador):
    def llm_falso(self, contenido='ok'):
        llm = mock.Mock()
        llm.invoke.return_value = SimpleNamespace(content=contenido, usage_metadata={'input_tokens': 5, 'output_tokens': 2},
                                                  response_metadata={})
        return llm

    def hermana(self, modelo):
        sesion = {}
        r = self.accion(self.admin, {'action': 'simular_clave_hermana', 'pk': str(self.imagen.pk), 'funcion': 'texto',
                                     'modelo': modelo, 'usar': '0'}, sesion)
        self.assertFalse(self.accion(self.admin, {'action': 'confirmar_clave_hermana', 'huella': r['huella']},
                                     sesion)['error'])
        return ApiKeyIA.objects.get(modelo=modelo, status=True)

    def test_probar_la_hermana_de_texto_llama_con_su_modelo_para_cada_modelo_de_chat(self):
        modelos = [m['valor'] for m in view_centro_ia_hermanas.opciones()['texto']['modelos']]
        self.assertGreaterEqual(len(modelos), 3)
        for modelo in modelos:
            hermana = self.hermana(modelo)
            llm = self.llm_falso('<think>pienso</think>ok')
            with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm) as construir:
                r = view_mientrenamiento._probar_apikey_simple(hermana)
            self.assertEqual((r['ok'], r['modelo'], r['respuesta']), (True, modelo, 'ok'), modelo)
            self.assertEqual(construir.call_args[0][1], modelo)

    def test_el_cliente_de_chat_de_minimax_se_arma_con_el_modelo_la_base_y_una_temperatura_valida(self):
        for modelo in [m['valor'] for m in view_centro_ia_hermanas.opciones()['texto']['modelos']]:
            hermana = self.hermana(modelo)
            llm = view_mientrenamiento._construir_llm_prueba(hermana, modelo, max_tokens=10)
            self.assertEqual(llm.model_name, modelo)
            self.assertEqual(llm.openai_api_base, BASE_PROPIA)
            self.assertGreater(llm.temperature, 0)
            self.assertGreaterEqual(llm.max_tokens, 64)

    def test_un_fallo_del_proveedor_en_el_chat_se_clasifica_y_no_trae_la_clave(self):
        hermana = self.hermana('MiniMax-M3')
        llm = mock.Mock()
        llm.invoke.side_effect = RuntimeError(f'Error code: 401 invalid api key {SECRETO}')
        with mock.patch.object(view_mientrenamiento, '_construir_llm_prueba', return_value=llm):
            r = view_mientrenamiento._probar_apikey_simple(hermana)
        self.assertEqual((r['ok'], r['clase']), (False, 'credencial'))
        self.assertNotIn(SECRETO, json.dumps(r))

    def test_las_claves_de_otros_proveedores_conservan_sus_parametros(self):
        gpt = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='sk-falsa-openai-0000', proveedor=3,
                                      modelo='gpt-4o-mini')
        llm = view_mientrenamiento._construir_llm_prueba(gpt, 'gpt-4o-mini', max_tokens=10)
        self.assertEqual((llm.temperature, llm.max_tokens), (0, 10))


class PantallaTest(Base):
    def contexto(self, clave):
        datos = view_centro_ia_claves.datos_de_tarjetas([clave])[clave.pk]
        return {**claves_defecto.describir(clave), 'activa': True, 'sin_cupo': False, 'es_general': False,
                'es_imagenes': False, 'es_video': False, 'puede_general': False, 'puede_imagenes': False,
                'puede_video': False, 'clientes': 0, **datos}

    def tarjeta(self, clave):
        return render_to_string('crm/centro_ia/_tarjeta_clave.html',
                                {'c': self.contexto(clave), 'plataforma': True, 'es_admin_ia': True})

    def test_la_tarjeta_ofrece_usar_tambien_para_y_probar_con_el_costo(self):
        html = self.tarjeta(self.imagen)
        self.assertIn('cia-hermana', html)
        self.assertIn('Usar también para…', html)
        self.assertIn('data-funcion="imagenes"', html)
        self.assertNotIn(SECRETO, html)
        video = self.tarjeta(self.video())
        self.assertIn('cia-probar-video', video)
        self.assertIn('data-costo-video="0,16"', video)
        self.assertNotIn('llega con la integración', video)
        boton = video.split('cia-probar-video')[0].rsplit('<button', 1)[1]
        self.assertNotIn('btn-sm', boton)
        hailuo = self.tarjeta(self.video(modelo='MiniMax-Hailuo'))
        self.assertNotIn('cia-probar-video', hailuo)
        self.assertIn('no está integrada', hailuo)
        self.assertNotIn('disabled', video.split('cia-probar-video')[0].rsplit('<button', 1)[1])

    def test_la_tarjeta_de_un_cliente_no_ofrece_hermanas(self):
        propia = ApiKeyIA.objects.create(perfil=self.perfil_cliente, descripcion=SECRETO, proveedor=9, modelo='MiniMax-M3')
        html = render_to_string('crm/centro_ia/_tarjeta_clave.html',
                                {'c': self.contexto(propia), 'plataforma': False, 'es_admin_ia': False})
        self.assertNotIn('cia-hermana', html)

    def test_el_modal_no_lleva_comentarios_ni_style_y_usa_botones_rellenos_y_jswitch(self):
        for ruta in ('crm/templates/crm/centro_ia/_claves_plataforma.html',
                     'crm/templates/crm/centro_ia/_simulacion_hermana.html',
                     'crm/templates/crm/centro_ia/_tarjeta_clave.html'):
            texto = leer(ruta)
            self.assertNotIn('<style', texto, ruta)
            self.assertNotIn('<!--', texto, ruta)
            self.assertNotIn('{#', texto, ruta)
            self.assertNotIn('outline', texto, ruta)
            self.assertNotIn('bg-info', texto, ruta)
        modal = leer('crm/templates/crm/centro_ia/_claves_plataforma.html')
        self.assertIn('class="js-switch"', modal)
        self.assertNotIn('btn-sm', modal.split('ciaModalHermana', 1)[1])
        self.assertNotIn('00cdff', leer('static/js/crm/centro_ia_varios_usos.js').lower())

    def test_el_js_no_lleva_comentarios_y_las_rutas_llevan_version(self):
        js = leer('static/js/crm/centro_ia_varios_usos.js')
        self.assertIsNone(re.search(r'(^|\s)//|/\*', js))
        self.assertNotIn('console.', js)
        indice = leer('crm/templates/crm/centro_ia/index.html')
        self.assertIn('/static/js/crm/centro_ia_varios_usos.js?v1.1', indice)
        self.assertIn('/static/css/crm/centro_ia.css?v3.6', indice)
        self.assertIn('ciaPruebaEnlace', indice)

    def test_la_confirmacion_de_costo_va_antes_de_llamar(self):
        js = leer('static/js/crm/centro_ia_varios_usos.js')
        self.assertEqual(js.count("action: 'probar_key'"), 1)
        self.assertIn('if (res.value) { iniciar(boton); }', js)
        self.assertNotIn("action: 'probar_key'", js.split('jQuery(document).on(')[1])
        self.assertIn("boton.data('costo-video')", js)
        self.assertNotIn('se apaga', js)
        self.assertNotIn("data('global')", js)

    def test_las_tarjetas_de_la_pantalla_no_filtran_la_clave(self):
        with mock.patch.object(view_centro_ia_claves.claves_defecto, 'contexto_pantalla',
                               return_value={'claves_defecto': {'globales': [], 'clientes_encendidos': 0}}):
            datos = view_centro_ia_claves.contexto()
        self.assertEqual(set(datos['claves_defecto']['hermana_opciones']), {'texto', 'imagenes', 'video'})
        self.assertNotIn(SECRETO, json.dumps(datos, default=str))


class ChequeosTest(TestCase):
    def test_run_checks_sin_errores(self):
        errores = [e for e in checks.run_checks() if e.level >= checks.ERROR]
        self.assertEqual(errores, [])
