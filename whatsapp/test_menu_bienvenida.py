"""Pruebas de IG-4a: menú de bienvenida de Instagram (preguntas de arranque y menú fijo), migración 0079 y SQL. Base en memoria y Meta simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_menu_bienvenida
"""
import json
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from meta.instagram import InstagramService
from whatsapp import menu_bienvenida as mb
from whatsapp import view_respuestas_automaticas as ra
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OK = {'success': True, 'message_id': 'm'}
P1 = {'pregunta': '¿Cuánto cuesta?', 'respuesta': 'Desde 20 dólares al mes.', 'boton_titulo': 'Ver precios', 'boton_url': 'https://empresa.com/precios'}
P2 = {'pregunta': '¿Dónde están?', 'respuesta': 'En Quito.', 'boton_titulo': '', 'boton_url': ''}
M1 = {'titulo': 'Precios', 'tipo': 'enlace', 'url': 'https://empresa.com/precios', 'respuesta': ''}
M2 = {'titulo': 'Horarios', 'tipo': 'texto', 'url': '', 'respuesta': 'De 9 a 18.'}


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class Servicio:
    def __init__(self, resultado=None):
        self.resultado, self.publicaciones, self.botones, self.textos = resultado or dict(OK), [], [], []

    def publicar_bienvenida(self, sid, ice, menu):
        self.publicaciones.append((sid, ice, menu))
        return dict(self.resultado)

    def enviar_botones(self, sid, to, texto, botones):
        self.botones.append((to, texto, botones))
        return dict(OK)

    def send_text_message(self, sid, to, texto, *a, **k):
        self.textos.append((to, texto))
        return dict(OK)


class NormalizarTest(SimpleTestCase):
    def ok(self, preguntas=(), menu=()):
        p, m, error = mb.normalizar(list(preguntas), list(menu))
        self.assertEqual(error, '', error)
        return p, m

    def mal(self, preguntas=(), menu=(), parte=''):
        _p, _m, error = mb.normalizar(list(preguntas), list(menu))
        self.assertTrue(error and parte in error, (error, parte))

    def test_lo_valido_pasa_y_las_filas_vacias_se_descartan(self):
        p, m = self.ok([P1, P2, {}, {'pregunta': ' '}], [M1, M2, {'titulo': ''}])
        self.assertEqual((len(p), len(m)), (2, 2))
        self.assertEqual(m[0]['respuesta'], '')
        self.assertEqual(m[1]['url'], '')

    def test_limites_de_cantidad_y_de_texto(self):
        self.mal([P2] * 5, parte='hasta 4')
        self.mal(menu=[M1] * 6, parte='hasta 5')
        self.mal([dict(P2, pregunta='x' * 81)], parte='80')
        self.mal([dict(P2, respuesta='x' * 641)], parte='640')
        self.mal(menu=[dict(M1, titulo='x' * 31)], parte='30')
        self.ok([P2] * 4, [M1] * 5)

    def test_filas_a_medias_y_enlaces_inseguros(self):
        self.mal([{'pregunta': 'Solo pregunta'}], parte='texto y su respuesta')
        self.mal([dict(P1, boton_url='')], parte='falta el texto o la dirección')
        self.mal([dict(P1, boton_url='http://empresa.com')], parte='https')
        self.mal([dict(P1, boton_titulo='x' * 21)], parte='20')
        self.mal(menu=[dict(M1, url='javascript:alert(1)')], parte='https')
        self.mal(menu=[dict(M2, respuesta='')], parte='respuesta')
        self.mal(menu=[dict(M1, tipo='otro')], parte='no es válido')

    def test_huella_estable_y_sensible(self):
        p, m = self.ok([P1], [M1])
        self.assertEqual(mb.huella(p, m), mb.huella(*self.ok([P1], [M1])))
        self.assertNotEqual(mb.huella(p, m), mb.huella(*self.ok([P2], [M1])))


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, SesionWhatsApp
        self.addCleanup(mock.patch.stopall)
        self.estado = EstadoEnMemoria()
        mock.patch.object(mb, 'estado_compartido', self.estado).start()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)

        def sesion(proveedor, nombre, dueno):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor, usuario=dueno, estado='conectado')
        self.ig, self.fb = sesion('instagram', '@marca', self.yo), sesion('messenger', 'Pagina', self.yo)
        self.ajena = sesion('instagram', '@ajena', self.otro)
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='1', access_token='TOKEN-SECRETO', username='marca')
        self.servicio = Servicio()

    def registro(self, preguntas=(P1, P2), menu=(M1, M2)):
        registro, error = mb.guardar(self.ig, self.yo, list(preguntas), list(menu))
        self.assertEqual(error, '')
        return registro


class RegistroTest(ConBase):
    def test_guardar_crea_y_actualiza_una_sola_fila(self):
        from whatsapp.models import MenuBienvenidaSocial
        primero = self.registro()
        segundo = self.registro(preguntas=[P2])
        self.assertEqual((primero.pk, MenuBienvenidaSocial.objects.count(), len(segundo.preguntas)), (segundo.pk, 1, 1))

    def test_guardar_con_error_no_toca_nada(self):
        from whatsapp.models import MenuBienvenidaSocial
        self.assertEqual(mb.guardar(self.ig, self.yo, [{'pregunta': 'x'}], [])[1], 'Cada pregunta necesita su texto y su respuesta.')
        self.assertEqual(MenuBienvenidaSocial.objects.count(), 0)

    def test_para_meta(self):
        r = self.registro()
        ice, menu = mb.para_meta(r)
        h = mb.huella(r.preguntas, r.menu)[:8]
        self.assertEqual(ice, [{'call_to_actions': [{'question': '¿Cuánto cuesta?', 'payload': f'bienv:{r.pk}:{h}:p0'},
                                                    {'question': '¿Dónde están?', 'payload': f'bienv:{r.pk}:{h}:p1'}], 'locale': 'default'}])
        self.assertEqual(menu, [{'locale': 'default', 'call_to_actions': [
            {'type': 'web_url', 'title': 'Precios', 'url': 'https://empresa.com/precios'},
            {'type': 'postback', 'title': 'Horarios', 'payload': f'bienv:{r.pk}:{h}:m1'}]}])
        vacio = self.registro(preguntas=[], menu=[])
        self.assertEqual(mb.para_meta(vacio), ([], []))
        self.assertTrue(all(len(c['payload']) <= 1000 for c in ice[0]['call_to_actions']))

    def test_estados(self):
        self.assertEqual(mb.estado(None), 'sin_publicar')
        r = self.registro()
        self.assertEqual(mb.estado(r), 'borrador')
        mb.publicar(r, self.servicio)
        self.assertEqual(mb.estado(r), 'publicado')
        r.preguntas = [P2]
        self.assertEqual(mb.estado(r), 'borrador')
        r.error_publicacion = 'algo'
        self.assertEqual(mb.estado(r), 'error')


class PublicarTest(ConBase):
    def test_publica_y_no_repite_lo_ya_publicado(self):
        r = self.registro()
        ok, mensaje = mb.publicar(r, self.servicio)
        self.assertTrue(ok)
        self.assertIn('Publicado en Instagram', mensaje)
        self.assertEqual(len(self.servicio.publicaciones), 1)
        self.assertEqual(self.servicio.publicaciones[0][0], 'instagram-@marca')
        ok, mensaje = mb.publicar(r, self.servicio)
        self.assertEqual((ok, mensaje), (True, 'Ya está publicado: no hay cambios.'))
        self.assertEqual(len(self.servicio.publicaciones), 1)

    def test_freno_de_dos_minutos_entre_publicaciones(self):
        r = self.registro()
        ahora = timezone.now()
        mb.publicar(r, self.servicio, ahora)
        r.preguntas = [P2]
        ok, mensaje = mb.publicar(r, self.servicio, ahora + timedelta(seconds=30))
        self.assertFalse(ok)
        self.assertIn('Espera un par de minutos', mensaje)
        self.assertEqual(len(self.servicio.publicaciones), 1)
        self.assertTrue(mb.publicar(r, self.servicio, ahora + timedelta(minutes=3))[0])
        self.assertEqual(len(self.servicio.publicaciones), 2)

    def test_sin_nada_que_publicar(self):
        r = self.registro(preguntas=[], menu=[])
        self.assertEqual(mb.publicar(r, self.servicio), (False, 'Agrega al menos una pregunta o una opción del menú.'))
        self.assertEqual(self.servicio.publicaciones, [])

    def test_un_error_de_meta_queda_legible_y_sin_secretos(self):
        self.servicio = Servicio({'success': False, 'error': {'code': 190, 'message': 'token TOKEN-SECRETO inválido'}})
        r = self.registro()
        ok, mensaje = mb.publicar(r, self.servicio)
        self.assertFalse(ok)
        r.refresh_from_db()
        self.assertEqual(r.error_publicacion, 'Token inválido o expirado')
        self.assertNotIn('TOKEN', r.error_publicacion + mensaje)
        self.assertEqual((mb.estado(r), r.huella_publicada, r.publicado), ('error', '', {}))

    def test_un_intento_rechazado_por_meta_tambien_cuenta_para_el_freno(self):
        self.servicio = Servicio({'success': False, 'error': {'code': 10, 'message': 'x'}})
        r = self.registro()
        ahora = timezone.now()
        with mock.patch('logging.Logger.warning'):
            self.assertFalse(mb.publicar(r, self.servicio, ahora)[0])
        r.refresh_from_db()
        self.assertEqual((r.publicado_en, mb.estado(r)), (ahora, 'error'))
        self.servicio.resultado = {'success': True}
        self.assertIn('Espera', mb.publicar(r, self.servicio, ahora + timedelta(seconds=30))[1])
        self.assertEqual(len(self.servicio.publicaciones), 1)
        self.assertTrue(mb.publicar(r, self.servicio, ahora + timedelta(minutes=3))[0])
        self.assertEqual((len(self.servicio.publicaciones), mb.estado(r)), (2, 'publicado'))

    def test_vaciar_quita_de_instagram_y_limpia(self):
        r = self.registro()
        mb.publicar(r, self.servicio)
        ok, _ = mb.vaciar(r, self.servicio, timezone.now())
        self.assertTrue(ok)
        self.assertEqual(self.servicio.publicaciones[-1][1:], ([], []))
        self.assertEqual((r.preguntas, r.menu, r.huella_publicada, r.publicado), ([], [], '', {}))

    def test_vaciar_algo_nunca_publicado_no_llama_a_meta(self):
        r = self.registro()
        self.assertTrue(mb.vaciar(r, self.servicio)[0])
        self.assertEqual(self.servicio.publicaciones, [])

    def test_si_meta_rechaza_vaciar_se_conserva_el_borrador(self):
        r = self.registro()
        mb.publicar(r, self.servicio)
        self.servicio.resultado = {'success': False, 'error': {'code': 10, 'message': 'x'}}
        self.assertFalse(mb.vaciar(r, self.servicio)[0])
        self.assertTrue(r.preguntas)


class PostbackTest(ConBase):
    def evento(self, payload, remitente='u9'):
        return {'sender': {'id': remitente}, 'postback': {'payload': payload}}

    def registro(self, preguntas=(P1, P2), menu=(M1, M2)):
        registro = super().registro(preguntas, menu)
        self.assertTrue(mb.publicar(registro, self.servicio, timezone.now() - timedelta(minutes=10))[0])
        return registro

    def p(self, r, clave):
        return f'bienv:{r.pk}:{r.huella_publicada[:8]}:{clave}'

    def tocar(self, r, clave, remitente='u9', payload=None):
        return mb.procesar_postback_bienvenida(self.ig, self.evento(payload or self.p(r, clave), remitente), self.servicio)

    def test_guardar_un_borrador_no_cambia_lo_que_se_responde(self):
        r = self.registro()
        toque = self.p(r, 'p0')
        r = mb.guardar(self.ig, self.yo, [dict(P1, pregunta='Otra', respuesta='RESPUESTA DE BORRADOR NO ACEPTADA')], [])[0]
        self.assertEqual(mb.estado(r), 'borrador')
        self.tocar(r, '', payload=toque)
        self.assertEqual(self.servicio.botones, [('u9', 'Desde 20 dólares al mes.', [{'tipo': 'url', 'titulo': 'Ver precios', 'url': 'https://empresa.com/precios'}])])

    def test_publicar_rechazado_por_el_freno_o_por_meta_no_cambia_lo_que_se_responde(self):
        r = self.registro(preguntas=[P2], menu=[])
        toque = self.p(r, 'p0')
        r.publicado_en = timezone.now()
        r.save()
        r = mb.guardar(self.ig, self.yo, [dict(P2, respuesta='CAMBIO')], [])[0]
        self.assertIn('Espera', mb.publicar(r, self.servicio)[1])
        self.tocar(r, '', payload=toque)
        r.publicado_en = timezone.now() - timedelta(minutes=10)
        self.servicio.resultado = {'success': False, 'error': {'code': 10, 'message': 'x'}}
        with mock.patch('logging.Logger.warning'):
            self.assertFalse(mb.publicar(r, self.servicio)[0])
        self.tocar(r, '', 'u7', payload=toque)
        self.assertEqual(self.servicio.textos, [('u9', 'En Quito.'), ('u7', 'En Quito.')])

    def test_un_chat_con_el_menu_anterior_recibe_la_respuesta_anterior_y_no_la_de_otra_posicion(self):
        r = self.registro(preguntas=[P2, dict(P2, pregunta='¿Abren domingos?', respuesta='No.')], menu=[])
        viejo = self.p(r, 'p0')
        r = mb.guardar(self.ig, self.yo, [dict(P2, pregunta='¿Abren domingos?', respuesta='No.'), P2], [])[0]
        r.publicado_en = timezone.now() - timedelta(minutes=10)
        self.assertTrue(mb.publicar(r, self.servicio)[0])
        self.tocar(r, '', payload=viejo)
        self.tocar(r, 'p0', 'u8')
        self.assertEqual(self.servicio.textos, [('u9', 'En Quito.'), ('u8', 'No.')])

    def test_una_huella_que_ya_no_esta_publicada_no_responde(self):
        r = self.registro()
        viejo = self.p(r, 'p1')
        self.tocar(r, '', payload=f'bienv:{r.pk}:00000000:p1')
        mb.vaciar(r, self.servicio)
        self.tocar(r, '', payload=viejo)
        self.assertEqual((self.servicio.botones, self.servicio.textos), ([], []))

    def test_pregunta_con_boton_responde_con_el_boton(self):
        r = self.registro()
        self.assertTrue(self.tocar(r, 'p0'))
        self.assertEqual(self.servicio.botones, [('u9', 'Desde 20 dólares al mes.', [{'tipo': 'url', 'titulo': 'Ver precios', 'url': 'https://empresa.com/precios'}])])

    def test_pregunta_sin_boton_y_opcion_de_menu_de_texto_responden_texto(self):
        r = self.registro()
        self.tocar(r, 'p1')
        self.tocar(r, 'm1', 'u8')
        self.assertEqual(self.servicio.textos, [('u9', 'En Quito.'), ('u8', 'De 9 a 18.')])

    def test_si_el_boton_falla_la_respuesta_lleva_el_enlace_en_el_texto(self):
        r = self.registro()
        self.servicio.enviar_botones = lambda *a: {'success': False, 'error': 'x'}
        with mock.patch('logging.Logger.warning'):
            self.tocar(r, 'p0')
        self.assertEqual(self.servicio.textos, [('u9', 'Desde 20 dólares al mes.\n\nVer precios: https://empresa.com/precios')])

    def test_un_toque_repetido_no_responde_dos_veces(self):
        r = self.registro()
        for _ in range(3):
            self.assertTrue(self.tocar(r, 'p1'))
        self.assertEqual(len(self.servicio.textos), 1)

    def test_otras_cuentas_indices_malos_y_payloads_ajenos(self):
        r = self.registro()
        self.assertTrue(mb.procesar_postback_bienvenida(self.ajena, self.evento(self.p(r, 'p0')), self.servicio))
        for malo in (self.p(r, 'p9'), self.p(r, 'x0'), self.p(r, 'p-1'), self.p(r, 'p'), f'bienv:{r.pk}:p0', 'bienv:abc:p0', 'bienv:', f'bienv:{r.pk}'):
            self.assertTrue(mb.procesar_postback_bienvenida(self.ig, self.evento(malo), self.servicio), malo)
        self.assertEqual((self.servicio.botones, self.servicio.textos), ([], []))
        self.assertFalse(mb.procesar_postback_bienvenida(self.ig, self.evento('regla:1:2'), self.servicio))
        from whatsapp.funciones_comentarios import procesar_postback_regla
        self.assertFalse(procesar_postback_regla(self.ig, self.evento(self.p(r, 'p0'))))

    def test_cuenta_pausada_no_responde(self):
        r = self.registro()
        self.ig.activo = False
        self.ig.save(update_fields=['activo'])
        self.assertTrue(self.tocar(r, 'p1'))
        self.assertEqual((self.servicio.botones, self.servicio.textos), ([], []))

    def webhook(self, payload):
        from whatsapp import meta_social_webhook_view as webhook
        from whatsapp.models import ConfigInstagram
        cuerpo = json.dumps({'object': 'instagram', 'entry': [{'id': '1', 'messaging': [self.evento(payload)]}]})
        request = RequestFactory().post('/webhook/instagram/', cuerpo, content_type='application/json')
        with mock.patch.object(webhook, '_validar_hmac', return_value=True), mock.patch('meta.credenciales.get_meta_app_secrets', return_value=[]), \
                mock.patch.object(webhook, 'service_por_canal', return_value=self.servicio), mock.patch.object(webhook, 'get_channel_layer', return_value=None):
            self.assertEqual(webhook._procesar_post_social(request, ConfigInstagram, 'instagram').status_code, 200)

    def test_el_webhook_responde_el_toque_si_la_cuenta_esta_activa(self):
        r = self.registro()
        self.webhook(self.p(r, 'p1'))
        self.assertEqual(self.servicio.textos, [('u9', 'En Quito.')])

    def test_el_webhook_no_atiende_toques_de_reglas_ni_del_menu_con_la_cuenta_pausada(self):
        from whatsapp import meta_social_webhook_view as webhook
        r = self.registro()
        self.ig.activo = False
        self.ig.save(update_fields=['activo'])
        with mock.patch.object(webhook, 'procesar_postback_regla') as regla, mock.patch.object(webhook, 'process_incoming_message') as entrante:
            for payload in (self.p(r, 'p1'), 'regla:1:2'):
                self.webhook(payload)
        self.assertEqual((regla.call_count, entrante.call_count), (0, 0))
        self.assertEqual((self.servicio.botones, self.servicio.textos), ([], []))

    def test_el_webhook_prueba_primero_las_reglas_y_luego_el_menu(self):
        fuente = leer('whatsapp/meta_social_webhook_view.py')
        self.assertIn("not getattr(sesion, 'activo', True) or procesar_postback_regla(sesion, m) or (", fuente)
        self.assertIn("canal == 'instagram' and procesar_postback_bienvenida(sesion, m, service_por_canal('instagram'))", fuente)


class MetaTest(ConBase):
    def llamadas(self, ice, menu):
        servicio = InstagramService()
        servicio._config = lambda _s: mock.Mock(page_id='pg1')
        registro = []

        def graph(metodo, path, config, json=None, **k):
            registro.append((metodo, path, json))
            return {'success': True, 'data': {}}
        servicio._graph_request = graph
        res = servicio.publicar_bienvenida('s', ice, menu)
        return res, registro

    def test_con_las_dos_cosas_un_solo_post(self):
        res, llamadas = self.llamadas([{'a': 1}], [{'b': 2}])
        self.assertTrue(res['success'])
        self.assertEqual(llamadas, [('post', 'pg1/messenger_profile', {'platform': 'instagram', 'ice_breakers': [{'a': 1}], 'persistent_menu': [{'b': 2}]})])

    def test_con_una_sola_se_borra_la_otra(self):
        _, llamadas = self.llamadas([{'a': 1}], [])
        self.assertEqual(llamadas, [('post', 'pg1/messenger_profile', {'platform': 'instagram', 'ice_breakers': [{'a': 1}]}),
                                    ('delete', 'pg1/messenger_profile', {'platform': 'instagram', 'fields': ['persistent_menu']})])

    def test_vacio_borra_ambas_en_una_llamada(self):
        _, llamadas = self.llamadas([], [])
        self.assertEqual(llamadas, [('delete', 'pg1/messenger_profile', {'platform': 'instagram', 'fields': ['ice_breakers', 'persistent_menu']})])

    def test_sin_composer_input_disabled_ni_etiqueta_de_agente_humano(self):
        fuente = leer('meta/instagram.py').split('def publicar_bienvenida')[1].split('def enviar_botones_desde_comentario')[0]
        self.assertNotIn("'composer_input_disabled'", fuente)
        self.assertNotIn('human_agent', fuente.lower())


class VistaTest(ConBase):
    def post(self, usuario=None, **datos):
        request = RequestFactory().post('/respuestas-automaticas/', datos)
        request.user = usuario or self.yo
        with mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=set()), mock.patch.object(ra, 'redes_permitidas', return_value={'instagram', 'facebook'}), \
                mock.patch('meta.instagram.InstagramService.publicar_bienvenida', side_effect=lambda *a: self.servicio.publicar_bienvenida(*a)):
            respuesta = ra.responder(request)
        return json.loads(respuesta.content), respuesta.status_code

    def datos(self, accion, **extra):
        datos = {'action': f'bienvenida_{accion}', 'sesion_id': str(self.ig.pk), 'preguntas': json.dumps([P1]), 'menu': json.dumps([M1])}
        datos.update(extra)
        return datos

    def test_guardar_no_publica(self):
        j, _ = self.post(**self.datos('guardar'))
        self.assertEqual((j['error'], j['estado']), (False, 'borrador'))
        self.assertEqual(self.servicio.publicaciones, [])

    def test_publicar_exige_aceptacion_en_el_servidor(self):
        from whatsapp.view_reglas_comentarios import TEXTO_ACEPTACION
        j, _ = self.post(**self.datos('publicar'))
        self.assertEqual(j, {'error': True, 'message': TEXTO_ACEPTACION})
        self.assertEqual(self.servicio.publicaciones, [])
        j, _ = self.post(**self.datos('publicar', acepto='1'))
        self.assertEqual((j['error'], j['estado']), (False, 'publicado'))
        self.assertEqual(len(self.servicio.publicaciones), 1)

    def test_vaciar_exige_aceptacion_en_el_servidor(self):
        from whatsapp.view_reglas_comentarios import TEXTO_ACEPTACION
        self.post(**self.datos('publicar', acepto='1'))
        j, _ = self.post(**self.datos('vaciar'))
        self.assertEqual(j, {'error': True, 'message': TEXTO_ACEPTACION})
        self.assertEqual(len(self.servicio.publicaciones), 1)
        j, _ = self.post(**self.datos('vaciar', acepto='1'))
        self.assertEqual((j['error'], j['estado']), (False, 'sin_publicar'))
        self.assertEqual(len(self.servicio.publicaciones), 2)

    def test_cuenta_ajena_de_facebook_o_inexistente(self):
        for sesion in (self.ajena.pk, self.fb.pk, 99999, 'abc'):
            j, _ = self.post(**self.datos('guardar', sesion_id=str(sesion)))
            self.assertEqual(j, {'error': True, 'message': 'Cuenta no encontrada.'}, sesion)
        j, _ = self.post(usuario=self.otro, **self.datos('guardar'))
        self.assertEqual(j['message'], 'Cuenta no encontrada.')

    def test_red_fuera_del_perfil_responde_403(self):
        request = RequestFactory().post('/respuestas-automaticas/', self.datos('guardar'))
        request.user = self.yo
        with mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=set()), mock.patch.object(ra, 'redes_permitidas', return_value={'facebook'}):
            self.assertEqual(ra.responder(request).status_code, 403)

    def test_datos_raros(self):
        for extra in ({'preguntas': 'no es json'}, {'preguntas': json.dumps({'a': 1})}, {'menu': json.dumps(['texto'])}, {'preguntas': json.dumps([P1] * 5)}):
            j, _ = self.post(**self.datos('guardar', **extra))
            self.assertTrue(j['error'], extra)
        j, _ = self.post(**self.datos('inventada'))
        self.assertEqual(j['message'], 'Acción no válida.')

    def test_el_error_de_meta_no_trae_tokens(self):
        self.servicio = Servicio({'success': False, 'error': {'code': 190, 'message': 'TOKEN-SECRETO'}})
        j, _ = self.post(**self.datos('publicar', acepto='1'))
        self.assertTrue(j['error'])
        self.assertNotIn('TOKEN', json.dumps(j))

    def test_el_contexto_trae_una_tarjeta_por_cuenta_de_instagram_propia(self):
        self.registro()
        request = RequestFactory().get('/respuestas-automaticas/')
        request.user = self.yo
        with mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=set()), mock.patch.object(ra, 'redes_permitidas', return_value={'instagram', 'facebook'}):
            contexto = ra.contexto_pantalla(request)
        cuentas = contexto['tipos'][3]['cuentas_instagram']
        self.assertEqual([(c['id'], c['estado']) for c in cuentas], [(self.ig.pk, 'borrador')])
        self.assertEqual(contexto['datos_bienvenida']['limites'], {'preguntas': 4, 'menu': 5, 'pregunta': 80, 'titulo': 30, 'boton': 20, 'respuesta': 640})
        self.assertEqual(contexto['datos_bienvenida']['cuentas'][0]['preguntas'][0]['pregunta'], '¿Cuánto cuesta?')


class MigracionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def test_desde_0078_solo_aparecen_la_tabla_y_la_columna(self):
        from django.apps import apps
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        cargador = MigrationLoader(connection)
        desde = cargador.project_state([('whatsapp', '0078_tarjeta_menciones_regla')])
        hasta = cargador.project_state([('whatsapp', '0079_menu_bienvenida_en_vivo')])
        cambios = MigrationAutodetector(desde, hasta).changes(graph=cargador.graph)
        operaciones = [op for m in cambios.get('whatsapp', []) for op in m.operations]
        self.assertEqual(sorted((type(op).__name__, getattr(op, 'model_name', None) or op.name, op.name) for op in operaciones),
                         [('AddField', 'reglacomentario', 'tambien_en_vivo'),
                          ('CreateModel', 'MenuBienvenidaSocial', 'MenuBienvenidaSocial')])
        nombres = {n for (app, n) in desde.models if app == 'whatsapp'}
        self.assertLessEqual({'notainterna', 'actividadpipeline', 'reglacomentario'}, nombres)
        self.assertLessEqual({'notainterna', 'actividadpipeline', 'menubienvenidasocial'}, {m._meta.model_name for m in apps.get_app_config('whatsapp').get_models()})

    def test_run_checks_y_sin_pendientes_y_la_0079_cuelga_de_la_0078(self):
        from django.apps import apps
        from django.core.checks import run_checks
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        self.assertEqual([e for e in run_checks() if e.level >= 40], [])
        cargador = MigrationLoader(connection)
        self.assertIsNone(MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(apps)).changes(graph=cargador.graph).get('whatsapp'))
        nodo = cargador.graph.nodes[('whatsapp', '0079_menu_bienvenida_en_vivo')]
        self.assertIn(('whatsapp', '0078_tarjeta_menciones_regla'), nodo.dependencies)
        self.assertEqual(len(cargador.graph.leaf_nodes('whatsapp')), 1)
        self.assertIn(('whatsapp', '0079_menu_bienvenida_en_vivo'), cargador.graph.forwards_plan(cargador.graph.leaf_nodes('whatsapp')[0]))

    def test_las_columnas_existen(self):
        from django.db import connection
        with connection.cursor() as cursor:
            tabla = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_menubienvenidasocial')}
            regla = {c.name for c in connection.introspection.get_table_description(cursor, 'whatsapp_reglacomentario')}
        self.assertLessEqual({'sesion_id', 'preguntas', 'menu', 'huella_publicada', 'publicado', 'publicado_en', 'error_publicacion', 'status'}, tabla)
        self.assertIn('tambien_en_vivo', regla)

    def test_el_sql_a_mano_coincide(self):
        ruta = os.path.join(RAIZ, '../lote_ig4a_migracion.sql')
        if not os.path.exists(ruta):
            self.skipTest('El SQL vive junto a los parches, fuera del árbol.')
        sql = open(ruta, encoding='utf-8').read()
        for nombre in re.findall(r'(?:CONSTRAINT|INDEX) "(\w+)"', sql):
            self.assertLessEqual(len(nombre), 30, nombre)
        self.assertIn('CREATE TABLE "whatsapp_menubienvenidasocial"', sql)
        for columna in ('preguntas" jsonb', 'menu" jsonb', 'huella_publicada" varchar(64)', 'publicado" jsonb NOT NULL', 'publicado_en" timestamp with time zone NULL', 'error_publicacion" varchar(200)', 'sesion_id" bigint NOT NULL'):
            self.assertIn(columna, sql)
        self.assertIn('ADD COLUMN "tambien_en_vivo" boolean DEFAULT false NOT NULL', sql)
        self.assertIn('DROP DEFAULT', sql)


class ArchivosTest(SimpleTestCase):
    def test_sin_comentarios_ni_outline_ni_agente_humano(self):
        for ruta in ('whatsapp/templates/whatsapp/respuestas_automaticas/_bienvenida_instagram.html',):
            texto = leer(ruta)
            for prohibido in ('<!--', '{#', '<style', 'btn-outline', '{% static'):
                self.assertNotIn(prohibido, texto, ruta)
        js = leer('static/js/whatsapp/bienvenida_instagram.js')
        self.assertIsNone(re.search(r'(^|[^:"\'])//\s', js, re.M))
        for prohibido in ('/*', 'innerHTML', 'insertAdjacentHTML'):
            self.assertNotIn(prohibido, js)
        self.assertNotIn('/*', leer('static/css/whatsapp/respuestas_automaticas.css'))
        for ruta in ('whatsapp/menu_bienvenida.py', 'static/js/whatsapp/bienvenida_instagram.js'):
            self.assertNotIn('human_agent', leer(ruta).lower())

    def test_el_publicar_pide_aceptacion_en_pantalla_y_vocabulario(self):
        js = leer('static/js/whatsapp/bienvenida_instagram.js')
        self.assertIn('window.pedirAceptacionRA(lineasPublicar(tarjeta, cuenta.cuenta), false, {', js)
        self.assertIn("titulo: 'Antes de publicar', boton: 'Publicar'", js)
        self.assertNotIn('confirm(', js)
        self.assertEqual(js.count("fd.append('acepto', '1')"), 2)
        html = leer('whatsapp/templates/whatsapp/respuestas_automaticas/_bienvenida_instagram.html')
        self.assertNotIn('sesión', html.lower())
        self.assertNotIn('ice breaker', (html + js).lower())
        self.assertIn('Publicar en Instagram', html)

    def test_las_versiones_subieron(self):
        pantalla = leer('whatsapp/templates/whatsapp/respuestas_automaticas/listado.html')
        for version in ('respuestas_automaticas.css?v1.3', 'reglas_comentarios.js?v1.9', 'bienvenida_instagram.js?v1.2'):
            self.assertIn(version, pantalla)


if __name__ == '__main__':
    import unittest
    unittest.main()
