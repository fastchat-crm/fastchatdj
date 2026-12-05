"""Pruebas de `scripts/reglas_de_prueba.py` con la base en memoria y Meta simulado. Nunca escribe en /home/fastchat/respaldos.
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_reglas_de_prueba
"""
import json
import os
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase

from whatsapp import funciones_comentarios as fc
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OK = {'success': True, 'message_id': 'm', 'recipient_id': 'r'}


class Respuesta:
    def __init__(self, datos, estado=200):
        self.datos, self.status_code = datos, estado

    def json(self):
        return self.datos


def meta_falsa(scopes, campos, vivo=True, falla=None):
    llamadas = []

    def obtener(url, params=None, headers=None, timeout=None):
        llamadas.append({'url': url, 'params': params, 'headers': headers})
        if falla:
            raise falla
        if url.endswith('/debug_token'):
            return Respuesta({'data': {'scopes': scopes}})
        if url.endswith('/subscriptions'):
            return Respuesta({'data': [{'object': 'instagram', 'fields': [{'name': c} for c in campos]},
                                       {'object': 'page', 'fields': [{'name': c} for c in campos]}]})
        return Respuesta({'id': '1'} if vivo else {'error': {'code': 190, 'message': 'token TOKEN-IG'}}, 200 if vivo else 400)
    obtener.llamadas = llamadas
    return obtener


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from scripts import reglas_de_prueba
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        self.addCleanup(mock.patch.stopall)
        self.script = reglas_de_prueba
        self.yo = Usuario.objects.create_user(username='codigobase', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)

        def sesion(proveedor, nombre, dueno):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor, usuario=dueno,
                                                 estado='conectado')
        self.ig, self.fb = sesion('instagram', '@codigobaseec', self.yo), sesion('messenger', 'Codigo_base', self.yo)
        self.ajena = sesion('instagram', '@ajena', self.otro)
        self.wa = sesion('meta', 'Ventas', self.yo)
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='111', page_id='p1', access_token='TOKEN-IG', username='codigobaseec')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='222', access_token='TOKEN-FB', page_name='Codigo_base')
        ConfigInstagram.objects.create(sesion=self.ajena, ig_user_id='333', access_token='TOKEN-AJENA', username='ajena')
        self.carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(self.carpeta.cleanup)


class PlanTest(ConBase):
    def test_una_regla_por_cuenta_propia_de_instagram_y_facebook(self):
        filas = self.script.plan(self.yo)
        self.assertEqual([(s.pk, canal) for s, canal, *_ in filas], [(self.ig.pk, 'instagram'), (self.fb.pk, 'facebook')])
        for _s, _c, regla, existe, error in filas:
            self.assertEqual((existe, error), (False, ''))
            self.assertEqual((regla.nombre, regla.activa, regla.media_id, regla.exigir_seguir, regla.disparar_por_dm), ('Prueba · interés en software', True, '', False, False))

    def test_los_textos_son_los_pedidos(self):
        regla = self.script.plan(self.yo)[0][2]
        self.assertEqual(regla.keywords, 'info, información, precio, precios, cotización, software, sistema, quiero')
        self.assertEqual(regla.respuesta_publica, '¡Gracias por tu interés, {usuario}! Te escribimos por mensaje privado.')
        self.assertEqual(len(regla.respuestas_publicas_extra.split('\n')), 3)
        self.assertEqual(len(regla.lista_respuestas_publicas()), 4)
        self.assertTrue(regla.mensaje_dm.startswith('Hola {usuario}, gracias por comentar. En Código Base desarrollamos software a medida'))
        self.assertLessEqual(len(regla.mensaje_dm), 640)
        self.assertFalse(regla.tiene_tarjeta())

    def test_se_pueden_elegir_cuentas(self):
        self.assertEqual([s.pk for s, *_ in self.script.plan(self.yo, {self.fb.pk})], [self.fb.pk])
        self.assertEqual(self.script.plan(self.otro)[0][0].pk, self.ajena.pk)


class AplicarTest(ConBase):
    def aplicar(self, usuario=None, solo=None):
        return self.script.aplicar(usuario or self.yo, solo, self.carpeta.name)

    def test_crea_dos_reglas_activas_y_escribe_el_respaldo(self):
        from whatsapp.models import ReglaComentario
        ruta, creadas, existentes = self.aplicar()
        self.assertEqual((creadas, existentes), (2, 0))
        reglas = ReglaComentario.objects.filter(status=True).order_by('pk')
        self.assertEqual([(r.sesion_id, r.canal, r.activa, r.orden) for r in reglas], [(self.ig.pk, 'instagram', True, 5), (self.fb.pk, 'facebook', True, 5)])
        with open(ruta, encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertEqual(sorted(r['id'] for r in respaldo['reglas']), sorted(r.pk for r in reglas))
        self.assertEqual(respaldo['usuario'], 'codigobase')
        self.assertTrue(ruta.startswith(self.carpeta.name))

    def test_es_idempotente(self):
        from whatsapp.models import ReglaComentario
        self.aplicar()
        self.assertEqual(self.aplicar(), ('', 0, 2))
        self.assertEqual(ReglaComentario.objects.filter(status=True).count(), 2)
        self.assertEqual(len(os.listdir(self.carpeta.name)), 1)

    def test_una_validacion_fallida_deshace_todo(self):
        from whatsapp.models import ReglaComentario
        errores = iter(['', 'falla la segunda'])
        with mock.patch.object(self.script, 'error_de_validacion', side_effect=lambda regla: next(errores)):
            with self.assertRaises(ValueError):
                self.aplicar()
        self.assertEqual(ReglaComentario.objects.count(), 0)
        self.assertEqual(os.listdir(self.carpeta.name), [])

    def test_no_toca_cuentas_ajenas_ni_otros_proveedores(self):
        from whatsapp.models import ReglaComentario
        self.aplicar()
        self.assertEqual(set(ReglaComentario.objects.values_list('sesion_id', flat=True)), {self.ig.pk, self.fb.pk})

    def test_la_regla_creada_dispara_con_un_comentario(self):
        from whatsapp.models import ComentarioSocial
        self.aplicar()

        class Servicio:
            def __init__(self):
                self.publicos, self.privados = [], []

            def responder_comentario(self, sid, cid, texto):
                self.publicos.append(texto)
                return dict(OK)

            def enviar_dm_desde_comentario(self, sid, cid, texto):
                self.privados.append(texto)
                return dict(OK)
        servicio = Servicio()
        mock.patch.object(fc, 'service_por_canal', lambda canal: servicio).start()
        mock.patch.object(fc, 'estado_compartido', EstadoEnMemoria()).start()
        mock.patch('whatsapp.funciones_comentarios.random.choice', lambda opciones: opciones[0]).start()

        def comentario(n, texto):
            return ComentarioSocial.objects.create(sesion=self.ig, canal='instagram', comment_id=f'c{n}', media_id='999',
                                                   autor_external_id='u1', autor_username='ana', texto=texto)
        self.assertIsNotNone(fc.procesar_reglas_comentario(comentario(1, 'Quiero información del software')))
        self.assertEqual(servicio.publicos, ['¡Gracias por tu interés, ana! Te escribimos por mensaje privado.'])
        self.assertTrue(servicio.privados[0].startswith('Hola ana, gracias por comentar.'))
        self.assertIsNone(fc.procesar_reglas_comentario(comentario(2, 'qué lindo día')))
        self.assertEqual((len(servicio.publicos), len(servicio.privados)), (1, 1))


class RevertirTest(ConBase):
    def test_da_de_baja_solo_lo_del_respaldo(self):
        from whatsapp.models import ReglaComentario
        ruta, *_ = self.script.aplicar(self.yo, None, self.carpeta.name)
        otra = ReglaComentario(sesion=self.ig, canal='instagram', nombre='Regla del cliente', keywords='x', mensaje_dm='y')
        otra.usuario_creacion = self.yo
        otra.save()
        self.assertEqual(self.script.revertir(ruta), (2, 2))
        self.assertEqual(list(ReglaComentario.objects.filter(status=True).values_list('pk', flat=True)), [otra.pk])
        self.assertFalse(ReglaComentario.objects.filter(activa=True, nombre=self.script.NOMBRE_REGLA).exists())
        self.assertEqual(self.script.revertir(ruta), (0, 2))

    def test_si_la_regla_cambio_de_nombre_no_se_toca(self):
        from whatsapp.models import ReglaComentario
        ruta, *_ = self.script.aplicar(self.yo, None, self.carpeta.name)
        ReglaComentario.objects.filter(sesion=self.ig).update(nombre='Editada por el dueño')
        self.assertEqual(self.script.revertir(ruta), (1, 2))
        self.assertTrue(ReglaComentario.objects.filter(nombre='Editada por el dueño', status=True, activa=True).exists())

    def test_se_puede_volver_a_aplicar_despues_de_revertir(self):
        ruta, *_ = self.script.aplicar(self.yo, None, self.carpeta.name)
        self.script.revertir(ruta)
        self.assertEqual(self.script.aplicar(self.yo, None, self.carpeta.name)[1:], (2, 0))


class ComprobacionTest(ConBase):
    TODOS = ['instagram_manage_comments', 'instagram_manage_messages', 'pages_messaging', 'pages_read_user_content', 'pages_manage_engagement']
    CAMPOS = ['comments', 'messages', 'messaging_postbacks', 'feed']

    def vista(self, **datos):
        self.lineas = []
        mock.patch('meta.credenciales.get_meta_app_credentials', return_value=('app1', 'secreto1')).start()
        meta = meta_falsa(datos.get('scopes', self.TODOS), datos.get('campos', self.CAMPOS), datos.get('vivo', True), datos.get('falla'))
        self.script.mostrar_vista_previa(self.yo, None, self.lineas.append, meta)
        return '\n'.join(self.lineas), meta

    def test_todo_en_orden(self):
        from django.utils import timezone

        from whatsapp.models import ConfigInstagram, ConfigMessenger
        ConfigInstagram.objects.filter(pk=self.ig.config_instagram.pk).update(webhook_verificado_en=timezone.now())
        ConfigMessenger.objects.filter(pk=self.fb.config_messenger.pk).update(webhook_verificado_en=timezone.now())
        salida, meta = self.vista()
        self.assertEqual(salida.count('[OK   ] Token vivo'), 2)
        self.assertIn('Enviar el mensaje privado desde un comentario: permiso concedido.', salida)
        self.assertIn('Webhook suscrito a: comments, messages, messaging_postbacks.', salida)
        self.assertIn('Crearía la regla «Prueba · interés en software»', salida)
        self.assertNotIn('FALTA', salida)

    def test_dice_que_permiso_o_suscripcion_falta(self):
        salida, _ = self.vista(scopes=['instagram_manage_comments'], campos=['messages'])
        self.assertIn('[FALTA] Enviar el mensaje privado desde un comentario: falta instagram_manage_messages, pages_messaging.', salida)
        self.assertIn('Webhook sin suscribir a: comments, messaging_postbacks.', salida)
        self.assertIn('Webhook sin suscribir a: feed, messaging_postbacks.', salida)
        self.assertIn('[FALTA] El webhook no figura como verificado.', salida)

    def test_token_muerto(self):
        salida, _ = self.vista(vivo=False)
        self.assertIn('[FALTA] Token: Meta respondió con el código 190. Hay que reconectar la cuenta.', salida)

    def test_nunca_imprime_tokens_ni_secretos_ni_errores_crudos(self):
        for datos in ({}, {'vivo': False}, {'falla': RuntimeError('fallo con TOKEN-IG y TOKEN-FB y secreto1')}):
            salida, meta = self.vista(**datos)
            for secreto in ('TOKEN-IG', 'TOKEN-FB', 'secreto1', 'app1|'):
                self.assertNotIn(secreto, salida)
            for llamada in meta.llamadas:
                self.assertNotIn('TOKEN-IG', llamada['url'])
                self.assertNotIn('access_token', llamada['params'] or {})
        self.assertIn('sin respuesta (RuntimeError)', salida)

    def test_la_vista_previa_no_escribe(self):
        from whatsapp.models import ReglaComentario
        self.vista()
        self.assertEqual(ReglaComentario.objects.count(), 0)


class FuenteTest(SimpleTestCase):
    def test_solo_lectura_en_meta_y_sin_human_agent(self):
        with open(os.path.join(RAIZ, 'scripts/reglas_de_prueba.py'), encoding='utf-8') as archivo:
            fuente = archivo.read()
        for escritura in ('requests.post', 'requests.put', 'requests.delete', 'enviar_', 'send_text'):
            self.assertNotIn(escritura, fuente, escritura)
        self.assertNotIn('human_agent', fuente.lower().replace('"human_agent"', ''))
        self.assertIn("headers={'Authorization': f'Bearer {token}'}", fuente)
        self.assertNotIn('manage.py', fuente.replace('Sin manage.py', ''))

    def test_el_respaldo_va_a_la_carpeta_pedida(self):
        from scripts import reglas_de_prueba
        self.assertEqual(reglas_de_prueba.DIRECTORIO_RESPALDO, '/home/fastchat/respaldos/reglas_prueba')
        with open(os.path.join(RAIZ, 'whatsapp/test_reglas_de_prueba.py'), encoding='utf-8') as archivo:
            propia = archivo.read()
        self.assertNotIn("'/home/fastchat/respaldos", propia.split('class FuenteTest')[0].replace("'/home/fastchat/respaldos/reglas_prueba'", ''))


if __name__ == '__main__':
    import unittest
    unittest.main()
