"""Pruebas de `scripts/pieza_de_prueba.py` con la base SQLite en memoria, Graph y el modelo de IA simulados y claves
falsas: nunca red real ni datos reales.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_pieza_de_prueba
"""
import contextlib
import io
import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from crm.models import AgentesIA, ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402
from scripts import pieza_de_prueba as script  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
MEDIOS = tempfile.mkdtemp(prefix='pieza_de_prueba_')
TOKEN_IG = 'EAATOKENIGFALSO111'
TOKEN_FB = 'EAATOKENFBFALSO222'
CLAVE_IA = 'sk-clave-global-falsa-333'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


def imagen(ruta, ancho, alto, formato='PNG', relleno=b''):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (90, 60, 30)).save(salida, formato)
    with open(ruta, 'wb') as archivo:
        archivo.write(salida.getvalue() + relleno)
    return ruta


class Graph:
    def __init__(self, respuesta):
        self.respuesta, self.llamadas = respuesta, []

    def obtener_perfil(self, session_id):
        self.llamadas.append(session_id)
        return self.respuesta


class Mensaje:
    content = 'Empieza tu mañana con nuestro café de altura. Ven a probarlo hoy. #Café #Aurora #Quito'


class Proveedor:
    name = 'huawei'

    def __init__(self):
        self.prompts, self.llm_args = [], None

    def default_model(self):
        return 'deepseek-v4.1-flash'

    def get_llm(self, clave, modelo, max_tokens, temperature, base_url=None):
        self.llm_args = (clave, modelo, max_tokens)
        proveedor = self
        return SimpleNamespace(invoke=lambda prompt: proveedor.prompts.append(prompt) or Mensaje())

    def extract_tokens(self, mensaje):
        return 120, 45


@override_settings(MEDIA_ROOT=MEDIOS)
class PiezaDePruebaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='cafe', email='cafe@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('@cafeaurora.ec', 'instagram', TOKEN_IG)
        cls.fb = cls.sesion('Café Aurora', 'messenger', TOKEN_FB)
        cls.perfil = PerfilNegocioIA.objects.create(usuario=cls.dueno, nombre_empresa='Café Aurora',
                                                    descripcion_empresa='Cafetería de especialidad en Quito.',
                                                    publico_objetivo='Profesionales que trabajan cerca.')
        AgentesIA.objects.create(perfil=cls.perfil, nombre='Agente', tono='amigable')
        cls.clave = ApiKeyIA.objects.create(descripcion=CLAVE_IA, proveedor=7, modelo='deepseek-v4.1-flash', es_global=True)

    @classmethod
    def sesion(cls, nombre, proveedor, token):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=cls.dueno,
                                               session_id=f'{proveedor}-1')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id='1784', page_id='p', access_token=token,
                                           webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id='10', access_token=token, webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()
        self.directorio = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directorio, True)
        parche = mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio)
        parche.start()
        self.addCleanup(parche.stop)

    def correr(self, *argumentos, servicios=None):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos), servicios=servicios)
        texto = salida.getvalue()
        for secreto in (TOKEN_IG, TOKEN_FB, CLAVE_IA):
            self.assertNotIn(secreto, texto)
        return codigo, texto

    def test_sin_errores_del_sistema(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_vista_previa_lista_cuentas_y_motivos_sin_tokens(self):
        servicios = {'instagram': Graph({'success': True, 'status': 200, 'perfil': {}}),
                     'facebook': Graph({'success': False, 'status': 400,
                                        'error': {'code': 190, 'message': f'Error validating access token {TOKEN_FB}'}})}
        with mock.patch('whatsapp.diagnostico_social.scopes_del_token',
                        return_value=(['instagram_basic', 'instagram_content_publish'], '')):
            codigo, texto = self.correr('--usuario', 'cafe', servicios=servicios)
        self.assertEqual(codigo, 0)
        self.assertIn(f'{self.ig.pk}\tInstagram\t@cafeaurora.ec\tconectado\tlista', texto)
        self.assertIn(f'{self.fb.pk}\tFacebook\tCafé Aurora\tconectado\tno lista: Token inválido o expirado (código 190)', texto)
        self.assertIn('Modo vista previa', texto)
        self.assertFalse(PublicacionProgramada.objects.exists())
        self.assertFalse(ConsumoTokenIA.objects.exists())
        servicios['facebook'] = Graph({'success': True, 'status': 200, 'perfil': {}})
        error_red = f'No se pudo consultar los permisos del token: url?input_token={TOKEN_FB}&access_token=1|secreto'
        with mock.patch('whatsapp.diagnostico_social.scopes_del_token', side_effect=[(['instagram_basic'], ''), ([], error_red)]):
            _codigo, texto = self.correr('--usuario', 'cafe', servicios=servicios)
        self.assertIn('no lista: token vivo, pero falta el permiso instagram_content_publish', texto)
        self.assertIn('no se pudieron leer sus permisos', texto)
        self.assertNotIn('secreto', texto)

    def test_generar_texto_con_la_key_global_y_registra_el_consumo(self):
        proveedor = Proveedor()
        archivo = os.path.join(self.directorio, 'texto.txt')
        with mock.patch('agents_ai.ai_actions.base.get_provider', return_value=proveedor), \
                mock.patch.object(script, 'vista_previa', return_value=[]):
            codigo, texto = self.correr('--usuario', 'cafe', '--generar-texto', '--guardar-texto', archivo)
        self.assertEqual(codigo, 0)
        self.assertIn(Mensaje.content, texto)
        self.assertEqual(proveedor.llm_args[:2], (CLAVE_IA, 'deepseek-v4.1-flash'))
        prompt = proveedor.prompts[0]
        for esperado in ('Cafetería de especialidad en Quito.', 'Profesionales que trabajan cerca.', 'sin voseo',
                         'exactamente 3 hashtags', 'Sin precios', 'Tono amigable'):
            self.assertIn(esperado, prompt)
        consumo = ConsumoTokenIA.objects.get()
        self.assertEqual((consumo.apikey_id, consumo.origen, consumo.tokens_total, consumo.modelo),
                         (self.clave.pk, 'otro', 165, 'deepseek-v4.1-flash'))
        with open(archivo, encoding='utf-8') as guardado:
            self.assertEqual(guardado.read().strip(), Mensaje.content)

    def test_validar_imagen_con_las_reglas_del_planificador(self):
        casos = ((imagen(os.path.join(self.directorio, 'ok.png'), 1080, 1350), True, 'válida para Facebook y el feed'),
                 (imagen(os.path.join(self.directorio, 'alta.jpg'), 1080, 1920, 'JPEG'), False, 'acepta de 4:5 a 1.91:1'),
                 (imagen(os.path.join(self.directorio, 'gif.gif'), 1080, 1350, 'GIF'), False, 'gif'),
                 (imagen(os.path.join(self.directorio, 'grande.png'), 64, 80, relleno=b'\0' * (20000 * 1024 + 1)), False, '20MB'))
        for ruta, valida, texto in casos:
            ok, mensajes, _medidas = script.validar_imagen(self.dueno, ruta)
            self.assertEqual(ok, valida, ruta)
            self.assertIn(texto, ' '.join(str(m) for m in mensajes), ruta)

    def test_aplicar_crea_un_borrador_idempotente_y_revertir_lo_descarta(self):
        texto = os.path.join(self.directorio, 'texto.txt')
        with open(texto, 'w', encoding='utf-8') as archivo:
            archivo.write('Café de altura para empezar el día.\r\n#Café #Aurora #Quito')
        foto = imagen(os.path.join(self.directorio, 'foto.png'), 1080, 1350)
        argumentos = ('--usuario', 'cafe', '--cuentas', f'{self.fb.pk},{self.ig.pk}', '--texto-archivo', texto,
                      '--imagen', foto, '--minutos', '20', '--aplicar')
        antes = datetime.now()
        codigo, salida = self.correr(*argumentos)
        self.assertEqual(codigo, 0, salida)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual((pieza.titulo, pieza.estado, pieza.aprobada_por_id, pieza.huella_aprobada, pieza.texto),
                         ('Prueba del Planificador', 'borrador', None, '', 'Café de altura para empezar el día.\n#Café #Aurora #Quito'))
        self.assertTrue(antes + timedelta(minutes=19) <= pieza.programada_para <= datetime.now() + timedelta(minutes=20))
        self.assertEqual({d.sesion_id for d in DestinoPublicacion.objects.filter(publicacion=pieza, status=True)},
                         {self.ig.pk, self.fb.pk})
        ruta_imagen = pieza.imagen.path
        self.assertTrue(os.path.exists(ruta_imagen))
        respaldos = os.listdir(self.directorio)
        json_respaldo = os.path.join(self.directorio, next(r for r in respaldos if r.endswith('.json')))
        with open(json_respaldo, encoding='utf-8') as archivo:
            self.assertEqual(json.load(archivo)['pieza_id'], pieza.pk)
        codigo, salida = self.correr(*argumentos)
        self.assertIn('no se creó otra', salida)
        self.assertEqual(PublicacionProgramada.objects.count(), 1)
        self.assertEqual(sorted(os.listdir(self.directorio)), sorted(respaldos))
        with self.captureOnCommitCallbacks(execute=True):
            codigo, salida = self.correr('--revertir', json_respaldo)
        pieza.refresh_from_db()
        self.assertEqual((pieza.status, pieza.imagen.name), (False, ''))
        self.assertFalse(os.path.exists(ruta_imagen))
        _codigo, salida = self.correr('--revertir', json_respaldo)
        self.assertIn('descartada y sin imagen', salida)

    def test_revertir_solo_la_pieza_de_prueba_del_respaldo(self):
        texto = os.path.join(self.directorio, 'texto.txt')
        with open(texto, 'w', encoding='utf-8') as archivo:
            archivo.write('Texto de prueba para Facebook.')
        self.correr('--usuario', 'cafe', '--cuentas', str(self.fb.pk), '--texto-archivo', texto, '--aplicar')
        pieza = PublicacionProgramada.objects.get()
        json_respaldo = os.path.join(self.directorio, next(r for r in os.listdir(self.directorio) if r.endswith('.json')))
        with open(json_respaldo, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        ajeno = os.path.join(self.directorio, 'ajeno.json')
        with open(ajeno, 'w', encoding='utf-8') as archivo:
            json.dump({**respaldo, 'usuario_id': respaldo['usuario_id'] + 99}, archivo)
        _codigo, salida = self.correr('--revertir', ajeno)
        self.assertIn('no es la pieza de prueba de este respaldo', salida)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(titulo='Promo real de diciembre')
        _codigo, salida = self.correr('--revertir', json_respaldo)
        self.assertIn('no es la pieza de prueba de este respaldo', salida)
        pieza.refresh_from_db()
        self.assertTrue(pieza.status)

    def test_guardar_texto_no_pisa_un_archivo_existente(self):
        proveedor = Proveedor()
        archivo = os.path.join(self.directorio, 'texto.txt')
        with open(archivo, 'w', encoding='utf-8') as existente:
            existente.write('texto revisado a mano')
        with mock.patch('agents_ai.ai_actions.base.get_provider', return_value=proveedor), \
                mock.patch.object(script, 'vista_previa', return_value=[]):
            with self.assertRaisesMessage(SystemExit, '--sobrescribir'):
                self.correr('--usuario', 'cafe', '--generar-texto', '--guardar-texto', archivo)
            self.assertEqual((proveedor.prompts, ConsumoTokenIA.objects.count()), ([], 0))
            with open(archivo, encoding='utf-8') as existente:
                self.assertEqual(existente.read(), 'texto revisado a mano')
            codigo, _salida = self.correr('--usuario', 'cafe', '--generar-texto', '--guardar-texto', archivo, '--sobrescribir')
        self.assertEqual(codigo, 0)
        with open(archivo, encoding='utf-8') as guardado:
            self.assertEqual(guardado.read().strip(), Mensaje.content)
        enlace = os.path.join(self.directorio, 'enlace.txt')
        os.symlink(archivo, enlace)
        with self.assertRaisesMessage(SystemExit, 'No se pudo escribir'):
            script.escribir_texto(enlace, 'otro', sobrescribir=True)
        with self.assertRaisesMessage(SystemExit, 'Ya existe'):
            script.escribir_texto(archivo, 'otro')

    def test_revertir_no_toca_lo_que_ya_salio(self):
        texto = os.path.join(self.directorio, 'texto.txt')
        with open(texto, 'w', encoding='utf-8') as archivo:
            archivo.write('Texto de prueba para Facebook.')
        self.correr('--usuario', 'cafe', '--cuentas', str(self.fb.pk), '--texto-archivo', texto, '--aplicar')
        pieza = PublicacionProgramada.objects.get()
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='publicada')
        DestinoPublicacion.objects.filter(publicacion=pieza).update(estado='publicada', id_externo='10_1')
        json_respaldo = os.path.join(self.directorio, next(r for r in os.listdir(self.directorio) if r.endswith('.json')))
        _codigo, salida = self.correr('--revertir', json_respaldo)
        self.assertIn('ya salió', salida)
        pieza.refresh_from_db()
        self.assertTrue(pieza.status)

    def test_aplicar_valida_como_el_planificador(self):
        texto = os.path.join(self.directorio, 'texto.txt')
        with open(texto, 'w', encoding='utf-8') as archivo:
            archivo.write('Sin imagen no sale en Instagram.')
        with self.assertRaisesMessage(SystemExit, 'Instagram necesita una imagen'):
            self.correr('--usuario', 'cafe', '--cuentas', str(self.ig.pk), '--texto-archivo', texto, '--aplicar')
        otro = Usuario.objects.create(username='otro', email='otro@ejemplo.com', is_staff=True)
        ajena = SesionWhatsApp.objects.create(nombre='Ajena', proveedor='messenger', estado='conectado', usuario=otro,
                                              session_id='messenger-ajena')
        with self.assertRaisesMessage(SystemExit, 'cuentas'):
            self.correr('--usuario', 'cafe', '--cuentas', str(ajena.pk), '--texto-archivo', texto, '--aplicar')
        self.assertFalse(PublicacionProgramada.objects.exists())
