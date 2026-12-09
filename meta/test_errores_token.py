"""Pruebas del traductor de errores de token de Meta (`meta/errores_token.py`) y de su uso en las publicaciones de
Facebook e Instagram (`/publicaciones/<red>/`, `publicaciones_unificadas.al_fallar_meta`; hasta el lote
integrar_permisos_red lo hacía la grilla por red), la sincronización de comentarios, las tarjetas de Conexiones, el
colector de métricas y el Planificador. Base SQLite en memoria y Meta simulada: ninguna llamada sale a la red.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py meta.test_errores_token
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import Group  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402
from django.utils import translation  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from meta import errores_token as et  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import colector_metricas, comentarios_publicacion, estado_compartido, funciones_comentarios  # noqa: E402
from whatsapp import publicaciones_unificadas as pub  # noqa: E402
from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp  # noqa: E402

_entorno = {}
TRAZA = 'AbCdEfTraza123'
CRUDOS = ('OAuthException', 'fbtrace', TRAZA, 'Error validating', 'Sessions for the user', "{'", '{"', 'message')
ESPERADOS = {
    458: 'quitó el acceso de la aplicación',
    459: 'control de seguridad',
    460: 'cambió su contraseña',
    463: 'venció',
    464: 'su perfil de Facebook no está confirmado o está en revisión',
    467: 'se cerró la sesión o se quitó el permiso',
}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()
    from seguridad import idioma
    _entorno['multidioma'], idioma.MULTIDIOMA = idioma.MULTIDIOMA, True


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    from seguridad import idioma
    idioma.MULTIDIOMA = _entorno['multidioma']


class RedisFalso:
    """Redis en memoria para `whatsapp.estado_compartido`: ninguna prueba toca un Redis real."""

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


def error_meta(subcodigo=464, codigo=190):
    error = {'message': 'Error validating access token: Sessions for the user are not allowed because the user is '
                        'not a confirmed user.', 'type': 'OAuthException', 'code': codigo, 'fbtrace_id': TRAZA}
    if subcodigo is not None:
        error['error_subcode'] = subcodigo
    return error


class TraductorTest(SimpleTestCase):
    def test_cada_subcodigo_da_su_texto_con_el_codigo_para_soporte(self):
        for subcodigo, esperado in ESPERADOS.items():
            texto = et.texto_error_token(error_meta(subcodigo))
            self.assertIn(esperado, texto, subcodigo)
            self.assertTrue(texto.endswith(f'(código 190/{subcodigo})'), texto)
            for crudo in CRUDOS:
                self.assertNotIn(crudo, texto, (subcodigo, crudo))

    def test_464_dice_exactamente_que_hacer(self):
        self.assertEqual(et.texto_error_token(error_meta(464)),
                         'Facebook no acepta la sesión de quien conectó esta cuenta: su perfil de Facebook no está '
                         'confirmado o está en revisión. Confírmalo en facebook.com y vuelve a conectar la cuenta. '
                         '(código 190/464)')

    def test_190_sin_subcodigo_o_desconocido_y_102(self):
        self.assertEqual(et.texto_error_token(error_meta(None)),
                         'Facebook rechazó el acceso guardado de esta cuenta. Vuelve a conectar la cuenta. (código 190)')
        self.assertIn('(código 190/999)', et.texto_error_token(error_meta(999)))
        self.assertIn('ya no es válida', et.texto_error_token({'code': 102, 'message': 'Session key invalid'}))
        self.assertTrue(et.es_error_token({'code': 102}))
        self.assertFalse(et.pide_reconexion({'code': 102}))

    def test_acepta_el_error_envuelto_o_como_texto_json(self):
        envuelto = {'error': error_meta(460)}
        texto = '{"error": {"message": "Error validating access token", "type": "OAuthException", "code": 190, ' \
                '"error_subcode": 460, "fbtrace_id": "AbCdEfTraza123"}}'
        for error in (envuelto, texto):
            self.assertIn('cambió su contraseña', et.texto_error_token(error))
            self.assertTrue(et.pide_reconexion(error))

    def test_otros_errores_no_son_de_token(self):
        for error in ({'code': 4}, {'code': 200, 'message': '(#200) Permissions error'}, 'Read timed out', None, '',
                      {'code': '190x'}, {'code': True}, ['190']):
            self.assertEqual(et.texto_error_token(error), '', error)
            self.assertFalse(et.pide_reconexion(error), error)

    def test_generico_con_codigo_y_nunca_crudo(self):
        self.assertEqual(et.texto_error_graph({'code': 4, 'message': 'Application request limit reached'}, 'Prueba luego.'),
                         'Prueba luego. (código 4)')
        self.assertEqual(et.texto_error_graph('HTTPSConnectionPool: Read timed out', 'Prueba luego.'), 'Prueba luego.')
        self.assertIn('no está confirmado', et.texto_error_graph(error_meta(464), 'Prueba luego.'))

    def test_en_ingles_con_el_idioma_de_la_vista(self):
        with translation.override('en'):
            texto = et.texto_error_token(error_meta(464))
        self.assertTrue(texto.startswith('Facebook does not accept the session'), texto)
        self.assertTrue(texto.endswith('(code 190/464)'), texto)
        for subcodigo in ESPERADOS:
            with translation.override('en'):
                self.assertNotIn('cuenta', et.texto_error_token(error_meta(subcodigo)), subcodigo)

    def test_url_reconectar_por_red(self):
        self.assertEqual(et.url_reconectar(mock.Mock(proveedor='messenger')), '/facebook/oauth/inicio/?desde=facebook')
        self.assertEqual(et.url_reconectar(mock.Mock(proveedor='instagram')), '/facebook/oauth/inicio/?desde=instagram')
        self.assertEqual(et.url_reconectar(mock.Mock(proveedor='meta')), '')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.fb = SesionWhatsApp.objects.create(nombre='daddy_fischer90', proveedor='messenger', estado='conectado',
                                               usuario=cls.dueno, session_id='messenger-1')
        ConfigMessenger.objects.create(sesion=cls.fb, page_id='1000001', page_name='daddy_fischer90', access_token='T',
                                       webhook_verify_token='v')
        cls.ig = SesionWhatsApp.objects.create(nombre='cafe.aurora', proveedor='instagram', estado='conectado',
                                               usuario=cls.dueno, session_id='instagram-1')
        ConfigInstagram.objects.create(sesion=cls.ig, ig_user_id='17840001', page_id='1000001', username='cafe.aurora',
                                       access_token='T', webhook_verify_token='v')
        cls.wa = SesionWhatsApp.objects.create(nombre='Ventas', proveedor='meta', estado='conectado', usuario=cls.dueno,
                                               session_id='meta-1')
        grupo = Group.objects.create(name='Clientes')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        cls.modulos = {}
        for orden, url in enumerate(('/publicaciones/', '/publicaciones/facebook/', '/publicaciones/instagram/',
                                     '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/')):
            cls.modulos[url] = Modulo.objects.create(url=url, nombre=url, orden=orden)
            rol.modulos.add(cls.modulos[url])
        cls.rol = rol
        cls.dueno.groups.add(grupo)

    def setUp(self):
        cache.clear()
        self.redis = RedisFalso()
        parche_redis = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche_redis.start()
        self.addCleanup(parche_redis.stop)
        self.servicio = mock.Mock()
        self.servicio.listar_publicaciones.return_value = {'success': False, 'status': 400, 'data': {},
                                                           'error': error_meta(464)}
        for metodo in ('listar_reels', 'listar_videos'):
            getattr(self.servicio, metodo).return_value = {'success': True, 'publicaciones': []}
        parche = mock.patch('whatsapp.funciones_comentarios.service_por_canal', return_value=self.servicio)
        parche.start()
        self.addCleanup(parche.stop)
        self.cliente = Client()
        self.cliente.force_login(self.dueno)

    def estado(self, sesion):
        return SesionWhatsApp.objects.get(pk=sesion.pk).estado

    def abrir(self, ruta, cuenta):
        """La vista unificada de la red con esa cuenta, sin lo guardado en la caché de la red (la grilla de antes pedía
        a Meta en cada carga)."""
        red = pub.RED_DE_PROVEEDOR[cuenta.proveedor]
        estado_compartido.delete(pub.clave_cache(red, SesionWhatsApp.objects.get(pk=cuenta.pk)))
        respuesta = self.cliente.get(ruta, {'cuenta': cuenta.pk})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.content.decode()


class PublicacionesTest(Base):
    def test_facebook_464_texto_claro_boton_y_estado(self):
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertIn('su perfil de Facebook no está confirmado o está en revisión', html)
        self.assertIn('(código 190/464)', html)
        for crudo in ('OAuthException', 'fbtrace', TRAZA, 'Error validating', 'Sessions for the user', "{&#x27;"):
            self.assertNotIn(crudo, html, crudo)
        self.assertIn('href="/facebook/oauth/inicio/?desde=facebook" class="btn btn-sm btn-primary pub-aviso-boton"', html)
        self.assertIn('Volver a conectar', html)
        self.assertEqual(self.estado(self.fb), 'desconectado')

    def test_instagram_cada_subcodigo_con_su_texto_y_su_flujo(self):
        for subcodigo, esperado in ESPERADOS.items():
            SesionWhatsApp.objects.filter(pk=self.ig.pk).update(estado='conectado')
            self.servicio.listar_publicaciones.return_value = {'success': False, 'error': error_meta(subcodigo)}
            html = self.abrir('/publicaciones/instagram/', self.ig)
            self.assertIn(esperado, html, subcodigo)
            self.assertIn(f'(código 190/{subcodigo})', html)
            self.assertNotIn('OAuthException', html)
            self.assertNotIn(TRAZA, html)
            self.assertIn('href="/facebook/oauth/inicio/?desde=instagram"', html)
            self.assertEqual(self.estado(self.ig), 'desconectado', subcodigo)

    def test_otro_error_texto_generico_sin_boton_y_sin_cambiar_estado(self):
        self.servicio.listar_publicaciones.return_value = {
            'success': False, 'error': {'code': 4, 'message': 'Application request limit reached', 'fbtrace_id': TRAZA}}
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertIn('Límite de solicitudes alcanzado', html)
        self.assertNotIn('Application request limit', html)
        self.assertNotIn('/facebook/oauth/inicio/', html)
        self.assertEqual(self.estado(self.fb), 'conectado')

    def test_102_texto_claro_sin_cambiar_estado(self):
        self.servicio.listar_publicaciones.return_value = {'success': False, 'error': {'code': 102, 'message': 'x'}}
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertIn('ya no es válida', html)
        self.assertEqual(self.estado(self.fb), 'conectado')

    def test_sin_permiso_de_conexiones_no_hay_boton_pero_si_el_aviso(self):
        self.rol.modulos.remove(*(self.modulos[url] for url in ('/whatsapp/sesiones/', '/whatsapp/sesiones/facebook/')
                                  if url in self.modulos))
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertIn('(código 190/464)', html)
        self.assertNotIn('/facebook/oauth/inicio/', html)

    def test_un_estado_que_no_es_conectado_no_se_pisa(self):
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='error')
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'error')

    def test_en_ingles(self):
        self.cliente.cookies['idioma'] = 'en'
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertIn('Facebook does not accept the session', html)
        self.assertIn('(code 190/464)', html)
        self.assertIn('Reconnect', html)

    def test_una_carga_desde_la_cache_no_vuelve_a_registrar_el_fallo(self):
        from seguridad.models import FalloPermisoRed
        self.servicio.listar_publicaciones.return_value = {'success': False, 'error': {
            'code': 200, 'message': '(#200) Requires pages_read_engagement permission', 'fbtrace_id': TRAZA}}
        self.abrir('/publicaciones/facebook/', self.fb)
        registrados = FalloPermisoRed.objects.count()
        self.assertEqual(self.cliente.get('/publicaciones/facebook/', {'cuenta': self.fb.pk}).status_code, 200)
        self.assertEqual(FalloPermisoRed.objects.count(), registrados)
        self.assertEqual(self.servicio.listar_publicaciones.call_count, 1)


class MarcarReconexionTest(Base):
    def test_solo_190_y_solo_facebook_o_instagram(self):
        self.assertFalse(et.marcar_reconexion(self.wa, error_meta(463)))
        self.assertEqual(self.estado(self.wa), 'conectado')
        self.assertFalse(et.marcar_reconexion(self.fb, {'code': 4}))
        self.assertFalse(et.marcar_reconexion(self.fb, {'code': 102}))
        self.assertEqual(self.estado(self.fb), 'conectado')
        self.assertTrue(et.marcar_reconexion(self.fb, error_meta(467)))
        self.assertEqual(self.estado(self.fb), 'desconectado')
        self.assertFalse(et.marcar_reconexion(self.fb, error_meta(467)))

    def test_conectar_de_nuevo_vuelve_a_conectado(self):
        et.marcar_reconexion(self.fb, error_meta(464))
        sesion = SesionWhatsApp.objects.get(pk=self.fb.pk)
        sesion.estado = 'conectado'
        sesion.save()
        self.assertEqual(self.estado(self.fb), 'conectado')


class VueltaAConectadoTest(Base):
    def marca(self, sesion):
        return self.redis.datos.get(estado_compartido.PREFIJO + et.CLAVE_MARCA.format(sesion.pk))

    def test_marcar_guarda_la_huella_del_token_y_nunca_el_token(self):
        et.marcar_reconexion(self.fb, error_meta(464))
        marca = self.marca(self.fb)
        self.assertIsNotNone(marca)
        self.assertIn('"subcodigo": 464', marca)
        self.assertNotIn('"T"', marca)
        self.assertEqual(len(__import__('json').loads(marca)['huella']), 16)

    def test_464_resuelto_en_facebook_la_vista_unificada_la_devuelve_a_conectado(self):
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'desconectado')
        self.servicio.listar_publicaciones.return_value = {'success': True, 'publicaciones': []}
        html = self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'conectado')
        self.assertIsNone(self.marca(self.fb))
        self.assertNotIn('Volver a conectar', html)
        self.assertIsNotNone(SesionWhatsApp.objects.get(pk=self.fb.pk).ultima_conexion)

    def test_459_resuelto_el_modal_de_comentarios_la_devuelve_a_conectado(self):
        et.marcar_reconexion(self.ig, error_meta(459))
        servicio = mock.Mock()
        servicio.listar_comentarios_publicacion.return_value = {'success': True, 'comentarios': []}
        sesion = SesionWhatsApp.objects.get(pk=self.ig.pk)
        with mock.patch.object(funciones_comentarios, 'service_por_canal', return_value=servicio):
            self.assertEqual(funciones_comentarios.sincronizar_comentarios_publicacion(sesion, 'instagram', 'm1'), (0, ''))
        self.assertEqual(self.estado(self.ig), 'conectado')

    def test_una_respuesta_de_la_cache_no_la_devuelve_a_conectado(self):
        import time
        et.marcar_reconexion(self.fb, error_meta(464))
        fb = SesionWhatsApp.objects.get(pk=self.fb.pk)
        estado_compartido.set(pub.clave_cache('facebook', fb), {'publicaciones': [], 'en': time.time()}, 300)
        self.assertEqual(self.cliente.get('/publicaciones/facebook/', {'cuenta': self.fb.pk}).status_code, 200)
        self.assertEqual(self.estado(self.fb), 'desconectado')
        self.servicio.listar_publicaciones.assert_not_called()
        self.servicio.listar_publicaciones.return_value = {'success': True, 'publicaciones': []}
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'conectado')

    def test_sin_la_marca_de_esta_regla_no_vuelve(self):
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='desconectado')
        self.servicio.listar_publicaciones.return_value = {'success': True, 'publicaciones': []}
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'desconectado')

    def test_con_otro_token_no_vuelve_por_esta_regla(self):
        et.marcar_reconexion(self.fb, error_meta(464))
        ConfigMessenger.objects.filter(sesion=self.fb).update(access_token='OTRO')
        self.servicio.listar_publicaciones.return_value = {'success': True, 'publicaciones': []}
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'desconectado')

    def test_si_meta_sigue_rechazando_no_vuelve(self):
        self.abrir('/publicaciones/facebook/', self.fb)
        self.abrir('/publicaciones/facebook/', self.fb)
        self.assertEqual(self.estado(self.fb), 'desconectado')
        self.assertIsNotNone(self.marca(self.fb))

    def test_otro_estado_u_otra_red_no_vuelve(self):
        et.marcar_reconexion(self.fb, error_meta(464))
        SesionWhatsApp.objects.filter(pk=self.fb.pk).update(estado='error')
        self.assertFalse(et.reactivar_si_responde(SesionWhatsApp.objects.get(pk=self.fb.pk)))
        self.assertEqual(self.estado(self.fb), 'error')
        SesionWhatsApp.objects.filter(pk=self.wa.pk).update(estado='desconectado')
        self.assertFalse(et.reactivar_si_responde(SesionWhatsApp.objects.get(pk=self.wa.pk)))
        self.assertEqual(self.estado(self.wa), 'desconectado')

    def test_sin_redis_real_la_cuenta_espera_volver_a_conectar(self):
        et.marcar_reconexion(self.fb, error_meta(464))
        self.redis.datos.clear()
        self.assertFalse(et.reactivar_si_responde(SesionWhatsApp.objects.get(pk=self.fb.pk)))
        self.assertEqual(self.estado(self.fb), 'desconectado')


class TarjetasTest(Base):
    def test_tarjeta_de_facebook_e_instagram_dicen_volver_a_conectar(self):
        SesionWhatsApp.objects.filter(pk__in=(self.fb.pk, self.ig.pk)).update(estado='desconectado')
        for ruta, flujo in (('/whatsapp/sesiones/facebook/', 'facebook'), ('/whatsapp/sesiones/instagram/', 'instagram')):
            html = self.cliente.get(ruta, follow=True).content.decode()
            self.assertIn(f'href="/facebook/oauth/inicio/?desde={flujo}" class="btn btn-primary"', html, ruta)
            self.assertNotIn('> Desconectado', html, ruta)
            self.assertIn('aria-label="Activa, sin conexión"', html, ruta)

    def test_tarjeta_conectada_sin_boton(self):
        html = self.cliente.get('/whatsapp/sesiones/facebook/', follow=True).content.decode()
        self.assertNotIn('class="btn btn-primary"><i class="fa fa-plug me-2" aria-hidden="true"></i>Volver a conectar', html)
        self.assertIn('aria-label="Activa"', html)

    def test_tarjeta_de_conectar_redes(self):
        from django.template.loader import get_template
        plantilla = get_template('whatsapp/sesiones/_card.html')
        for sesion, flujo in ((self.fb, 'facebook'), (self.ig, 'instagram')):
            sesion = SesionWhatsApp.objects.get(pk=sesion.pk)
            sesion.estado = 'desconectado'
            html = plantilla.render({'sesion': sesion, 'request': None, 'user': self.dueno})
            self.assertIn(f'href="/facebook/oauth/inicio/?desde={flujo}" class="btn btn-primary"', html)
            self.assertIn('Volver a conectar', html)
            self.assertIn('Activa, sin conexión', html)
        wa = SesionWhatsApp.objects.get(pk=self.wa.pk)
        wa.estado = 'desconectado'
        html = plantilla.render({'sesion': wa, 'request': None, 'user': self.dueno})
        self.assertNotIn('/facebook/oauth/inicio/', html)
        self.assertNotIn('Activa, sin conexión', html)


class OtrosUsosTest(Base):
    def test_sincronizar_comentarios_marca_y_traduce(self):
        servicio = mock.Mock()
        servicio.listar_comentarios_publicacion.return_value = {'success': False, 'error': error_meta(460)}
        with mock.patch.object(funciones_comentarios, 'service_por_canal', return_value=servicio):
            creados, error = funciones_comentarios.sincronizar_comentarios_publicacion(self.fb, 'facebook', 'p1')
        self.assertEqual(creados, 0)
        self.assertIn('cambió su contraseña', error)
        self.assertNotIn('OAuthException', error)
        self.assertEqual(self.estado(self.fb), 'desconectado')

    def test_codigo_desconocido_la_sincronizacion_no_devuelve_el_message_de_meta(self):
        crudo = 'Frase cruda de Meta (#1) An unknown error occurred'
        servicio = mock.Mock()
        servicio.listar_comentarios_publicacion.return_value = {
            'success': False, 'error': {'code': 1, 'message': crudo, 'type': 'OAuthException', 'fbtrace_id': TRAZA}}
        with mock.patch.object(funciones_comentarios, 'service_por_canal', return_value=servicio):
            _creados, error = funciones_comentarios.sincronizar_comentarios_publicacion(self.fb, 'facebook', 'p1')
        self.assertNotIn('Frase cruda', error)
        self.assertNotIn('unknown error', error)
        self.assertNotIn(TRAZA, error)
        self.assertNotIn('OAuthException', error)
        self.assertIn('Meta rechazó la consulta (código 1)', error)
        self.assertEqual(self.estado(self.fb), 'conectado')

    def test_causa_graph_nunca_devuelve_el_message(self):
        from whatsapp.diagnostico_social import _causa_graph
        causa, solucion = _causa_graph({'code': 2108006, 'error_subcode': 7, 'message': 'Frase cruda de Meta'})
        self.assertEqual(causa, 'Meta rechazó la consulta (código 2108006/7)')
        self.assertNotIn('Frase cruda', causa + solucion)
        self.assertEqual(_causa_graph({'message': 'Frase cruda de Meta'})[0], 'Meta rechazó la consulta')
        self.assertEqual(pub.causa_error({'code': 2108006, 'message': 'Frase cruda de Meta'}, 'facebook'),
                         pub.ERROR_DESCONOCIDO)

    def test_acciones_de_comentarios_vista_unificada_y_colector(self):
        self.assertIn('no está confirmado', comentarios_publicacion.motivo_claro('responder', error_meta(464)))
        self.assertIn('no está confirmado', pub.causa_error(error_meta(464), 'facebook'))
        fallo = colector_metricas._fallo_graph('facebook', error_meta(459), 1)
        self.assertEqual(fallo['estado'], 'sin_conexion')
        self.assertIn('control de seguridad', fallo['motivo'])
        self.assertEqual(self.estado(self.fb), 'conectado')

    def test_planificador_clasifica_el_190_como_acceso_vencido(self):
        from whatsapp import planificador_publicar as pp
        self.assertEqual(pp.clasificar({'status': 400, 'error': error_meta(464)})[0], 'token_vencido')
