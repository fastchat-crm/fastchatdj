"""Pruebas del lote de cumplimiento para la revisión de LinkedIn, Google (YouTube) y TikTok:
permisos nuevos de comentarios de LinkedIn, plazo de 30 días y borrado de los datos de YouTube, inglés solo para quien
graba los videos de revisión, título y moderación en los comentarios de YouTube y enlaces fijos de las páginas legales.

Sin red ni Redis (`requests.request` y `whatsapp.estado_compartido` sustituidos) y con la base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cumplimiento_redes
"""
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone, translation

from linkedin import oauth as li_oauth
from linkedin import servicio as li_servicio
from seguridad import idioma
from whatsapp import cuentas_oauth as co
from whatsapp.test_cuentas_oauth import Red, Respuesta, SesionFalsa, base_en_memoria, estado_en_memoria
from youtube import retencion

VIEJOS = 'rw_organization_admin,r_organization_social,w_organization_social'
NUEVOS = VIEJOS + ',r_organization_social_feed,w_organization_social_feed'
ORG = 'urn:li:organization:123'
POST = 'urn:li:share:7000'
API_LI = 'https://api.linkedin.com/rest/'
API_YT = 'https://www.googleapis.com/youtube/v3/'


def encendido():
    """El interruptor «Pedir a LinkedIn los permisos de comentarios (_feed)» encendido."""
    return mock.patch('seguridad.conexiones.permisos_comentarios_linkedin', return_value=True)


class PermisosDeLinkedIn(SimpleTestCase):
    def test_apagado_pide_los_de_siempre_y_encendido_suma_los_de_comentarios(self):
        base = ('rw_organization_admin', 'r_organization_social', 'w_organization_social')
        with mock.patch('seguridad.conexiones.permisos_comentarios_linkedin', return_value=False):
            self.assertEqual(li_oauth.permisos_pedidos(), base)
            url = li_oauth.url_autorizacion({'client_id': 'c'}, 'https://sitio/linkedin/oauth/callback/', 'st')
            self.assertNotIn('_feed', url)
            self.assertEqual(li_oauth.faltan_permisos_comentarios(VIEJOS), [])
        with encendido():
            self.assertEqual(li_oauth.permisos_pedidos(), base + li_oauth.PERMISOS_COMENTARIOS)
            url = li_oauth.url_autorizacion({'client_id': 'c'}, 'https://sitio/linkedin/oauth/callback/', 'st')
            self.assertIn('r_organization_social_feed+w_organization_social_feed', url)

    def test_detecta_tokens_con_los_permisos_viejos(self):
        with encendido():
            self.assertEqual(li_oauth.faltan_permisos_comentarios(VIEJOS),
                             ['r_organization_social_feed', 'w_organization_social_feed'])
            self.assertEqual(li_oauth.faltan_permisos_comentarios(NUEVOS.replace(',', ' ')), [])
            self.assertEqual(li_oauth.faltan_permisos_comentarios(''), [])

    def test_comentarios_reacciones_y_cifras_usan_los_permisos_feed(self):
        operaciones = li_servicio.PERMISO_DE_OPERACION
        self.assertEqual((operaciones['comments'], operaciones['socialMetadata'], operaciones['comments.create']),
                         ('r_organization_social_feed', 'r_organization_social_feed', 'w_organization_social_feed'))
        self.assertEqual(operaciones['posts.create'], 'w_organization_social')

    def test_con_permisos_viejos_y_el_interruptor_encendido_no_llama_a_linkedin(self):
        config = SimpleNamespace(access_token='AQVtoken', cuenta_id=ORG, cuenta_nombre='Mi Empresa', sesion_id=None,
                                 scopes=VIEJOS)
        servicio = li_servicio.ServicioLinkedIn(config)
        with encendido(), mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            with self.assertRaises(co.ErrorRed) as error:
                servicio.comentarios(POST)
            self.assertEqual(error.exception.mensaje, li_oauth.RECONECTAR_COMENTARIOS)
            self.assertEqual(servicio._metricas([POST]), {})
            with self.assertRaises(co.ErrorRed):
                servicio.responder('urn:li:comment:(urn:li:share:7000,1)', 'Gracias', POST)

    def test_apagado_sigue_como_en_produccion(self):
        config = SimpleNamespace(access_token='AQVtoken', cuenta_id=ORG, cuenta_nombre='Mi Empresa', sesion_id=None,
                                 scopes=VIEJOS)
        red = Red({('GET', API_LI + 'socialActions'): Respuesta(200, {'elements': [], 'paging': {'total': 0}})})
        with mock.patch('seguridad.conexiones.permisos_comentarios_linkedin', return_value=False), \
                mock.patch('requests.request', side_effect=red):
            self.assertEqual(li_servicio.ServicioLinkedIn(config).comentarios(POST), {'hilos': [], 'siguiente': ''})
        self.assertEqual(len(red.llamadas), 1)

    def test_propiedad_del_modelo_solo_en_linkedin_y_con_el_interruptor(self):
        from whatsapp.models import ConfigOAuthRed
        with encendido():
            self.assertEqual(len(ConfigOAuthRed(red='linkedin', access_token='x', scopes=VIEJOS)
                                 .faltan_permisos_comentarios), 2)
            for token, scopes in (('x', NUEVOS), ('', VIEJOS)):
                config = ConfigOAuthRed(red='linkedin', access_token=token, scopes=scopes)
                self.assertEqual(config.faltan_permisos_comentarios, [])
            self.assertEqual(ConfigOAuthRed(red='youtube', access_token='x', scopes='').faltan_permisos_comentarios, [])
        self.assertEqual(ConfigOAuthRed(red='linkedin', access_token='x', scopes=VIEJOS).faltan_permisos_comentarios, [])


class PlazoDeYouTube(SimpleTestCase):
    def test_plazo_en_un_solo_lugar_y_aviso_traducido(self):
        self.assertEqual(retencion.DIAS_DATOS, 30)
        self.assertTrue(retencion.aviso().startswith('YouTube solo permite conservar 30 días de datos'))
        with translation.override('en'):
            self.assertTrue(retencion.aviso().startswith('YouTube only allows keeping 30 days of data'))

    def test_aviso_de_resultados_solo_con_la_opcion_estricta(self):
        canal = SimpleNamespace(proveedor='youtube')
        self.assertFalse(retencion.BORRAR_CIFRAS_ANTIGUAS)
        self.assertEqual(retencion.aviso_resultados([canal], 90), '')
        with mock.patch.object(retencion, 'BORRAR_CIFRAS_ANTIGUAS', True):
            self.assertEqual(retencion.aviso_resultados([canal], 90), retencion.aviso())
            self.assertEqual(retencion.aviso_resultados([canal], 7), '')
            self.assertEqual(retencion.aviso_resultados([SimpleNamespace(proveedor='instagram')], 90), '')


class MensajesSinSecretos(SimpleTestCase):
    def test_tapa_tokens_y_personas_y_deja_los_ids_que_necesita_el_administrador(self):
        from seguridad.fallos_permisos import _limpio
        casos = {
            'Invalid access_token: abc123XYZ in request': 'Invalid access_token: *** in request',
            "error refresh_token : 'zzz9' ok": "error refresh_token : '***' ok",
            'token tok_EAABsbCS1234567890abcdefghijklmnopqrstuv rechazado': 'token tok_*** rechazado',
            'refresh rft.ABCDEFGHIJKLMNOPQRSTUVWXYZ123 vencido': 'refresh *** vencido',
            'member urn:li:person:AbC123_x commented': 'member urn:li:person:*** commented',
            'user_id: 1234567890123 blocked, psid=9988776655': 'user_id: *** blocked, psid=***',
            'User 100012345678901 has not authorized the user app': 'User *** has not authorized the user app',
            '{"access_token": "secreto"}': '{"access_token": "***"}',
            "Object with ID '123456789012345' does not exist": "Object with ID '123456789012345' does not exist",
            'urn:li:organization:12345678901 denied': 'urn:li:organization:12345678901 denied',
            'error_subcode 1234567890123 app 9876543210': 'error_subcode 1234567890123 app 9876543210',
            'Code 190 subcode 2018278 at 9:30 (#200) Requires pages_manage_posts permission':
                'Code 190 subcode 2018278 at 9:30 (#200) Requires pages_manage_posts permission',
        }
        for crudo, esperado in casos.items():
            self.assertEqual(_limpio(crudo), esperado, crudo)


class IdiomaParaGrabar(SimpleTestCase):
    def peticion(self, usuario):
        request = RequestFactory().get('/')
        request.COOKIES[idioma.COOKIE] = 'en'
        request.user = usuario
        return request

    def test_ingles_solo_para_superusuario_o_grupo_de_revision_con_multidioma_apagado(self):
        self.assertFalse(idioma.MULTIDIOMA)
        anonimo = SimpleNamespace(is_authenticated=False)
        superusuario = SimpleNamespace(is_authenticated=True, is_superuser=True)
        cliente = SimpleNamespace(is_authenticated=True, is_superuser=False,
                                  groups=SimpleNamespace(filter=lambda **k: SimpleNamespace(exists=lambda: False)))
        revisor = SimpleNamespace(is_authenticated=True, is_superuser=False,
                                  groups=SimpleNamespace(filter=lambda **k: SimpleNamespace(
                                      exists=lambda: k == {'name': idioma.GRUPO_REVISION})))
        self.assertEqual(idioma.idioma_pedido(self.peticion(anonimo)), 'es')
        self.assertEqual(idioma.idioma_pedido(self.peticion(cliente)), 'es')
        self.assertEqual(idioma.idioma_pedido(self.peticion(superusuario)), 'en')
        self.assertEqual(idioma.idioma_pedido(self.peticion(revisor)), 'en')
        vista = idioma.con_idioma(lambda r: (r.selector_idioma, r.idioma))
        self.assertEqual(vista(self.peticion(cliente)), (False, 'es'))
        self.assertEqual(vista(self.peticion(revisor)), (True, 'en'))
        sin_cookie = RequestFactory().get('/')
        sin_cookie.user = SimpleNamespace(is_authenticated=True, is_superuser=False, groups=None)
        self.assertEqual(vista(sin_cookie), (False, 'es'))


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        from autenticacion.models import Usuario
        cache.clear()
        self.estado = estado_en_memoria(self)
        self.log = mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        mock.patch('seguridad.conexiones.credenciales_de',
                   side_effect=lambda red, filas=None: {'client_id': 'cliente-123', 'client_secret': 'secreto'}).start()
        mock.patch('seguridad.conexiones.base_publica', return_value='https://mensajeria.ejemplo.com').start()
        mock.patch('seguridad.conexiones.red_disponible', return_value=True).start()
        self.dueno = Usuario.objects.create_user(username='dueno_c', password='x', is_staff=True, is_superuser=True)
        self.ahora = timezone.now()

    def cuenta(self, red, cuenta_id, scopes='', status=True, **tokens):
        from whatsapp.models import ConfigOAuthRed, SesionWhatsApp
        sesion = SesionWhatsApp.objects.create(nombre=f'Cuenta {cuenta_id}', numero='@cuenta',
                                               session_id=f'{red}-{cuenta_id}', proveedor=red, usuario=self.dueno,
                                               estado='conectado', status=status)
        if red == 'instagram':
            return sesion
        datos = {'access_token': 'ya29.acceso', 'token_expira_en': self.ahora + timedelta(hours=1),
                 'ultima_sincronizacion': self.ahora, **tokens}
        ConfigOAuthRed.objects.create(sesion=sesion, red=red, cuenta_id=cuenta_id, cuenta_nombre=f'Cuenta {cuenta_id}',
                                      cuenta_usuario='@cuenta', scopes=scopes, datos={'subidas': 'UUcanal'}, **datos)
        sesion.refresh_from_db()
        return sesion

    def datos_de_youtube(self, sesion, leidas_hace=1):
        from whatsapp.models import (ImportacionHistorial, MetricaCuentaDia, MetricaPublicacionDia,
                                     PublicacionImportada)
        leida = self.ahora - timedelta(days=leidas_hace)
        for numero in range(2):
            PublicacionImportada.objects.create(sesion=sesion, red='youtube', publicacion_id=f'vid{numero}abcdefg'[:11],
                                                texto='Título', cifras_leidas_en=leida)
        for numero in range(3):
            MetricaPublicacionDia.objects.create(sesion=sesion, red='youtube', publicacion_id='vid0abcdefg',
                                                 fecha=date.today() - timedelta(days=numero))
        MetricaCuentaDia.objects.create(sesion=sesion, fuente='organico', red='youtube', fecha=date.today())
        ImportacionHistorial.objects.create(sesion=sesion, red='youtube', estado='terminado', datos={'subidas': 'UU'})

    def contar(self, sesion):
        from whatsapp.models import (ImportacionHistorial, MetricaCuentaDia, MetricaPublicacionDia,
                                     PublicacionImportada)
        return tuple(modelo.objects.filter(sesion=sesion).count() for modelo in (
            PublicacionImportada, MetricaPublicacionDia, MetricaCuentaDia, ImportacionHistorial))

    def peticion(self):
        request = RequestFactory().post('/whatsapp/sesiones/youtube/')
        request.user = self.dueno
        request.session = SesionFalsa()
        return request

    def test_tarjeta_y_comentarios_de_linkedin_piden_reconectar_sin_romper_publicaciones(self):
        encendido().start()
        vieja = self.cuenta('linkedin', ORG, scopes=VIEJOS)
        self.cuenta('linkedin', 'urn:li:organization:456', scopes=NUEVOS)
        self.client.force_login(self.dueno)
        tablero = self.client.get('/whatsapp/sesiones/', {'red': 'linkedin'}).content.decode()
        self.assertEqual(tablero.count('data-permisos-comentarios'), 1)
        self.assertIn('Reconecta para aceptar los permisos nuevos de comentarios.', tablero)
        red = Red({('GET', API_LI + 'posts'): Respuesta(200, {'elements': [
            {'id': POST, 'commentary': 'Hola página', 'lifecycleState': 'PUBLISHED'}]})})
        with mock.patch('requests.request', side_effect=red):
            lista = self.client.get('/comentarios/linkedin/', {'cuenta': vieja.pk}).content.decode()
            elegida = self.client.get('/comentarios/linkedin/', {'cuenta': vieja.pk, 'publicacion': POST}).content.decode()
        self.assertIn('Hola página', lista)
        for html in (lista, elegida):
            self.assertIn('data-permisos-comentarios', html)
            self.assertIn('href="/linkedin/oauth/inicio/"', html)
        self.assertEqual([llamada['url'].split('?')[0] for llamada in red.llamadas], [API_LI + 'posts'])

    def test_desconectar_youtube_revoca_y_borra_todo_lo_guardado_con_conteos_en_la_auditoria(self):
        canal = self.cuenta('youtube', 'UCcanal1', refresh_token='1//renovar')
        otra = self.cuenta('instagram', 'otra')
        self.datos_de_youtube(canal)
        from whatsapp.models import PublicacionImportada
        PublicacionImportada.objects.create(sesion=otra, red='instagram', publicacion_id='ig1', texto='queda')
        self.estado.set(f'cuentas_oauth:publicaciones:youtube:{canal.pk}', [{'id': 'x'}])
        red = Red({('POST', 'https://oauth2.googleapis.com/revoke'): Respuesta(200)})
        with mock.patch('requests.request', side_effect=red):
            self.assertTrue(co.desconectar(self.peticion(), canal))
        self.assertEqual(red.llamadas[0]['data'], {'token': '1//renovar'})
        self.assertEqual(self.contar(canal), (0, 0, 0, 0))
        self.assertEqual(PublicacionImportada.objects.filter(sesion=otra).count(), 1)
        self.assertIsNone(self.estado.get(f'cuentas_oauth:publicaciones:youtube:{canal.pk}'))
        canal.refresh_from_db()
        self.assertEqual((canal.status, canal.nombre, canal.config_oauth.cuenta_nombre), (False, 'YouTube', ''))
        textos = [llamada.args[0] for llamada in self.log.call_args_list]
        self.assertTrue(any('2 publicaciones, 3 fotos diarias, 1 días de la cuenta, 0 cifras diarias, 1 importaciones'
                            in texto for texto in textos), textos)
        self.assertFalse(any('Título' in texto for texto in textos))

    def test_acceso_revocado_en_google_solo_pide_reconectar_y_la_retencion_borra_a_los_30_dias(self):
        from whatsapp import colector_metricas as colector
        canal = self.cuenta('youtube', 'UCcanal2', refresh_token='1//renovar',
                            token_expira_en=self.ahora - timedelta(minutes=5))
        self.datos_de_youtube(canal)
        red = Red({('POST', 'https://oauth2.googleapis.com/token'): Respuesta(400, {'error': 'invalid_grant'})})
        with mock.patch('requests.request', side_effect=red):
            with self.assertRaises(co.ErrorRed):
                co.token_vigente(canal.config_oauth)
            colector.retencion(hoy=date.today())
            colector.retencion(hoy=date.today())
        canal.refresh_from_db()
        self.assertEqual((canal.estado, canal.config_oauth.ultimo_error), ('desconectado', co.RECONECTAR))
        self.assertEqual(self.contar(canal), (2, 3, 1, 1))
        self.envejecer(canal, 31)
        with mock.patch('requests.request', side_effect=red):
            borradas = colector.retencion(hoy=date.today())
        self.assertEqual(borradas['YouTube sin_autorizacion'], 1)
        self.assertEqual(self.contar(canal), (0, 0, 0, 0))

    def envejecer(self, sesion, dias):
        """La conexión, su última comprobación y la marca de la retención, todas de hace `dias` días."""
        from whatsapp.models import ConfigOAuthRed
        antes = self.ahora - timedelta(days=dias)
        config = ConfigOAuthRed.objects.get(sesion=sesion)
        ConfigOAuthRed.objects.filter(pk=config.pk).update(
            fecha_registro=antes, ultima_sincronizacion=antes,
            datos={**(config.datos or {}), retencion.MARCA_RETENCION: antes.isoformat(timespec='seconds')})

    def test_retencion_quita_lo_no_estadistico_vencido_y_conserva_las_cifras_del_canal_autorizado(self):
        from whatsapp import colector_metricas as colector
        from whatsapp.models import MetricaCuentaDia, MetricaPublicacionDia, PublicacionImportada
        canal = self.cuenta('youtube', 'UCcanal3')
        baja = self.cuenta('youtube', 'UCbaja', status=False)
        ig = self.cuenta('instagram', 'ig')
        hoy = date.today()
        crear = PublicacionImportada.objects.create
        crear(sesion=canal, red='youtube', publicacion_id='vencidaaaaa', cifras_leidas_en=self.ahora - timedelta(days=31))
        crear(sesion=canal, red='youtube', publicacion_id='recienteeee', cifras_leidas_en=self.ahora - timedelta(days=5))
        crear(sesion=baja, red='youtube', publicacion_id='de_la_baja1', cifras_leidas_en=self.ahora)
        crear(sesion=ig, red='instagram', publicacion_id='ig_vieja', cifras_leidas_en=self.ahora - timedelta(days=400))
        foto = MetricaPublicacionDia.objects.create
        foto(sesion=canal, red='youtube', publicacion_id='vencidaaaaa', fecha=hoy - timedelta(days=60),
             texto_corto='Título viejo', miniatura='https://i.ytimg.com/a.jpg', vistas=10)
        foto(sesion=canal, red='youtube', publicacion_id='recienteeee', fecha=hoy - timedelta(days=60),
             texto_corto='Título vigente', vistas=20)
        foto(sesion=ig, red='instagram', publicacion_id='p', fecha=hoy - timedelta(days=100), texto_corto='IG')
        for sesion, red in ((canal, 'youtube'), (ig, 'instagram')):
            MetricaCuentaDia.objects.create(sesion=sesion, fuente='organico', red=red, fecha=hoy - timedelta(days=200))
        with mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            primera = colector.retencion(hoy=hoy)
        self.assertEqual((primera['YouTube primera_vez'], primera['YouTube cuentas_de_baja'],
                          primera['YouTube publicaciones']), (1, 1, 1))
        self.assertEqual(PublicacionImportada.objects.filter(sesion=canal).count(), 2)
        self.assertEqual(MetricaPublicacionDia.objects.get(publicacion_id='vencidaaaaa').texto_corto, 'Título viejo')
        self.log.reset_mock()
        with mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            segunda = colector.retencion(hoy=hoy)
        self.assertEqual((segunda['YouTube publicaciones'], segunda['YouTube textos_de_fotos'],
                          segunda['YouTube sin_autorizacion']), (1, 1, 0))
        self.assertEqual(sorted(PublicacionImportada.objects.values_list('publicacion_id', flat=True)),
                         ['ig_vieja', 'recienteeee'])
        fotos = {f.publicacion_id: f for f in MetricaPublicacionDia.objects.filter(sesion=canal)}
        self.assertEqual((fotos['vencidaaaaa'].texto_corto, fotos['vencidaaaaa'].miniatura, fotos['vencidaaaaa'].vistas),
                         ('', '', 10))
        self.assertEqual(fotos['recienteeee'].texto_corto, 'Título vigente')
        self.assertEqual(MetricaCuentaDia.objects.filter(sesion=canal).count(), 1)
        self.assertEqual(MetricaPublicacionDia.objects.filter(red='instagram').count(), 1)
        llamadas = [(llamada.args[0], llamada.args[2]) for llamada in self.log.call_args_list]
        self.assertIn(('YouTube: retención de 30 días: 1 publicaciones sin refrescar, 1 fotos sin texto ni miniatura',
                       'del'), llamadas)
        self.assertTrue(any(texto.startswith('YouTube: retención nocturna: publicaciones 1, textos_de_fotos 1')
                            and accion == 'del' for texto, accion in llamadas), llamadas)
        with mock.patch.object(retencion, 'BORRAR_CIFRAS_ANTIGUAS', True), \
                mock.patch('requests.request', side_effect=AssertionError('no debe llamar')):
            estricta = colector.retencion(hoy=hoy)
        self.assertEqual(estricta['YouTube cifras_antiguas'], 3)
        self.assertEqual(MetricaPublicacionDia.objects.filter(sesion=canal).count(), 0)
        self.assertEqual(MetricaCuentaDia.objects.filter(red='instagram').count(), 1)

    def test_canal_sin_comprobacion_en_30_dias_se_comprueba_esa_noche_antes_de_borrarlo(self):
        from whatsapp import colector_metricas as colector
        from whatsapp.models import PublicacionImportada
        bien, mal, sin_cuota, vigilado = (self.cuenta('youtube', cid) for cid in
                                          ('UCbien', 'UCmal', 'UCsincuota', 'UCvigilado'))
        for sesion in (bien, mal, sin_cuota, vigilado):
            PublicacionImportada.objects.create(sesion=sesion, red='youtube', publicacion_id='videoaaaaaa',
                                                cifras_leidas_en=self.ahora)
            self.envejecer(sesion, 31)
        from whatsapp.models import ConfigOAuthRed
        config = ConfigOAuthRed.objects.get(sesion=vigilado)
        ConfigOAuthRed.objects.filter(pk=config.pk).update(datos={retencion.MARCA_RETENCION: (
            self.ahora - timedelta(days=10)).isoformat(timespec='seconds')})

        def canales(_url, _opciones):
            return Respuesta(200, {'items': [{'id': 'UCbien', 'snippet': {'title': 'Bien', 'thumbnails': {}},
                                              'contentDetails': {'relatedPlaylists': {'uploads': 'UUbien'}}}]})
        red = Red({('GET', API_YT + 'channels'): canales})
        previa = colector.retencion(hoy=date.today(), vista_previa=True)
        self.assertEqual(previa['YouTube sin_autorizacion'], 3)

        def comprobar(sesion, momento):
            if sesion.pk == sin_cuota.pk:
                return 'sin_intentar'
            from whatsapp.historial_publicaciones import refrescar_canal_youtube
            return refrescar_canal_youtube(sesion, momento, momento)
        with mock.patch('requests.request', side_effect=red), \
                mock.patch.object(retencion, 'comprobar_autorizacion', side_effect=comprobar):
            borradas = colector.retencion(hoy=date.today())
        self.assertEqual((borradas['YouTube sin_autorizacion'], borradas['YouTube aplazados']), (1, 1))
        self.assertEqual(self.contar(mal)[0], 0)
        self.assertEqual([self.contar(s)[0] for s in (bien, sin_cuota, vigilado)], [1, 1, 1])
        bien.config_oauth.refresh_from_db()
        self.assertGreater(bien.config_oauth.ultima_sincronizacion, self.ahora - timedelta(minutes=1))
        self.assertEqual(len([l for l in red.llamadas if '/channels?' in l['url']]), 2)

    def test_linkedin_sin_los_permisos_aprobados_da_un_mensaje_claro_y_le_toca_a_la_plataforma(self):
        from seguridad.models import FalloPermisoRed
        self.client.force_login(self.dueno)
        from django.contrib.messages import get_messages
        respuesta = self.client.get('/linkedin/oauth/callback/', {'error': 'unauthorized_scope_error', 'state': 'x'})
        self.assertEqual([str(m) for m in get_messages(respuesta.wsgi_request)], [li_oauth.NO_APROBADO])
        fallo = FalloPermisoRed.objects.get(red='linkedin')
        self.assertEqual((fallo.quien, fallo.origen, fallo.permiso),
                         ('plataforma', 'conectar', 'rw_organization_admin r_organization_social w_organization_social'))

    def test_interruptor_de_comentarios_de_linkedin_en_conexiones(self):
        from django.template.loader import render_to_string
        from seguridad import conexiones as cx
        from seguridad import view_conexiones as vc
        self.cuenta('linkedin', ORG, scopes=VIEJOS)
        self.assertFalse(cx.permisos_comentarios_linkedin())
        contexto = cx.contexto_comentarios_linkedin()
        self.assertEqual((contexto['activo'], contexto['otro'], contexto['boton']), (False, 'si', 'Encender'))
        self.assertTrue(any('tendrán que reconectar' in linea for linea in contexto['pasara']))
        html = render_to_string('seguridad/conexiones/_comentarios_linkedin.html',
                                {'red': {'linkedin_comentarios': contexto}, 'ruta': '/seguridad/conexiones/'})
        self.assertIn('esto es lo que pasará', html)
        self.assertIn('name="valor" value="si"', html)
        request = RequestFactory().post('/seguridad/conexiones/', {'valor': 'si'})
        request.user = self.dueno
        mensaje, tono = vc._permisos_comentarios_linkedin(request, 'linkedin')
        self.assertEqual((mensaje, tono), ('Permisos de comentarios de LinkedIn: encendido.', 'exito'))
        self.assertTrue(cx.permisos_comentarios_linkedin())
        self.assertIn('_feed', ' '.join(li_oauth.permisos_pedidos()))
        with self.assertRaises(cx.ErrorDeValidacion):
            cx.guardar_permisos_comentarios_linkedin('quizas')
        cx.guardar_permisos_comentarios_linkedin('no')
        self.assertFalse(cx.permisos_comentarios_linkedin())

    def test_desconectar_borra_en_su_propio_punto_de_guardado(self):
        canal = self.cuenta('youtube', 'UCsavepoint', refresh_token='1//renovar')
        red = Red({('POST', 'https://oauth2.googleapis.com/revoke'): Respuesta(200)})
        with mock.patch('requests.request', side_effect=red), \
                mock.patch.object(retencion, '_borrar_caches', side_effect=RuntimeError('fallo de prueba')):
            co.desconectar(self.peticion(), canal)
        canal.refresh_from_db()
        self.assertFalse(canal.status)

    def test_la_marca_de_la_retencion_y_los_datos_del_canal_no_se_pisan(self):
        from whatsapp.historial_publicaciones import refrescar_canal_youtube
        from whatsapp.models import ConfigOAuthRed, SesionWhatsApp
        canal = self.cuenta('youtube', 'UCmarca')
        vieja = SesionWhatsApp.objects.select_related('config_oauth').get(pk=canal.pk)
        ConfigOAuthRed.objects.filter(sesion=canal).update(datos={'subidas': 'UUcanal', 'imagen': 'https://otra'})
        retencion._marcar_primera_vez(vieja, self.ahora)
        datos = ConfigOAuthRed.objects.get(sesion=canal).datos
        self.assertEqual((datos['imagen'], datos['subidas']), ('https://otra', 'UUcanal'))
        self.assertIn(retencion.MARCA_RETENCION, datos)
        red = Red({('GET', API_YT + 'channels'): Respuesta(200, {'items': [{
            'id': 'UCmarca', 'snippet': {'title': 'Canal', 'thumbnails': {}},
            'contentDetails': {'relatedPlaylists': {'uploads': 'UUnuevas'}}}]})})
        with mock.patch('requests.request', side_effect=red):
            self.assertEqual(refrescar_canal_youtube(vieja, self.ahora + timedelta(minutes=1), self.ahora), 'ok')
        datos = ConfigOAuthRed.objects.get(sesion=canal).datos
        self.assertEqual(datos['subidas'], 'UUnuevas')
        self.assertIn(retencion.MARCA_RETENCION, datos)

    def test_el_colector_cuenta_como_comprobacion_de_la_autorizacion(self):
        from whatsapp import colector_metricas as colector
        canal = self.cuenta('youtube', 'UCcolector', ultima_sincronizacion=self.ahora - timedelta(days=20))
        colector.guardar_organico(canal, 'youtube', {'filas': [], 'estado': 'completo', 'motivo': '', 'llamadas': 1},
                                  date.today())
        canal.config_oauth.refresh_from_db()
        self.assertGreater(canal.config_oauth.ultima_sincronizacion, self.ahora - timedelta(minutes=1))

    def test_refresco_nocturno_lee_todo_youtube_con_titulo_y_descripcion(self):
        from whatsapp import historial_publicaciones as historial
        from whatsapp.models import PublicacionImportada
        from whatsapp.models import MetricaPublicacionDia
        from whatsapp.models import SesionWhatsApp
        canal = self.cuenta('youtube', 'UCcanal4')
        SesionWhatsApp.objects.filter(pk=canal.pk).update(activo=False)
        config = canal.config_oauth
        config.ultima_sincronizacion = self.ahora - timedelta(days=8)
        config.save()
        MetricaPublicacionDia.objects.create(sesion=canal, red='youtube', publicacion_id='viejoaaaaaa',
                                             fecha=date.today() - timedelta(days=200), texto_corto='Viejo', vistas=1)
        hace = lambda dias: self.ahora - timedelta(days=dias)
        crear = PublicacionImportada.objects.create
        crear(sesion=canal, red='youtube', publicacion_id='viejoaaaaaa', texto='Viejo', publicada_en=hace(300),
              cifras_leidas_en=hace(10), vistas=1)
        crear(sesion=canal, red='youtube', publicacion_id='recienteeee', texto='Reciente', publicada_en=hace(20),
              cifras_leidas_en=hace(10))
        crear(sesion=canal, red='youtube', publicacion_id='al_diaaaaaa', texto='Al día', publicada_en=hace(20),
              cifras_leidas_en=hace(2))
        crear(sesion=canal, red='youtube', publicacion_id='borradoaaaa', texto='Borrado en YouTube',
              publicada_en=hace(50), cifras_leidas_en=hace(10))

        def video(vid, titulo):
            return {'id': vid, 'snippet': {'title': titulo, 'description': 'Descripción nueva',
                                           'publishedAt': '2026-01-01T00:00:00Z', 'thumbnails': {}},
                    'statistics': {'viewCount': '77'}, 'contentDetails': {'duration': 'PT5M'}}
        red = Red({
            ('GET', API_YT + 'channels'): Respuesta(200, {'items': [{'id': 'UCcanal4', 'snippet': {
                'title': 'Canal renombrado', 'customUrl': '@renombrado', 'thumbnails': {}},
                'contentDetails': {'relatedPlaylists': {'uploads': 'UUcanal4'}}}]}),
            ('GET', API_YT + 'videos'): Respuesta(200, {'items': [video('viejoaaaaaa', 'Viejo nuevo'),
                                                                  video('recienteeee', 'Reciente nuevo')]}),
        })
        with mock.patch('requests.request', side_effect=red):
            self.assertEqual(historial.refrescar_importadas(), [])
            SesionWhatsApp.objects.filter(pk=canal.pk).update(activo=True)
            resumen = historial.refrescar_importadas()
        self.assertEqual(resumen, [{'cuenta': canal.pk, 'red': 'youtube', 'leidas': 2, 'estado': 'completo'}])
        self.assertEqual(MetricaPublicacionDia.objects.get(sesion=canal).texto_corto, 'Viejo nuevo Descripción nueva')
        filas = {p.publicacion_id: p for p in PublicacionImportada.objects.filter(sesion=canal)}
        self.assertEqual(filas['viejoaaaaaa'].texto, 'Viejo nuevo\n\nDescripción nueva')
        self.assertEqual(filas['viejoaaaaaa'].vistas, 77)
        self.assertGreater(filas['recienteeee'].cifras_leidas_en, hace(1))
        self.assertLess(filas['borradoaaaa'].cifras_leidas_en, hace(9))
        self.assertLess(filas['al_diaaaaaa'].cifras_leidas_en, hace(1))
        videos = [llamada['url'] for llamada in red.llamadas if '/videos?' in llamada['url']]
        self.assertEqual(len(videos), 1)
        self.assertNotIn('al_diaaaaaa', videos[0])
        canal.refresh_from_db()
        self.assertEqual((canal.nombre, canal.config_oauth.cuenta_nombre), ('Canal renombrado', 'Canal renombrado'))
        self.assertGreater(canal.config_oauth.ultima_sincronizacion, hace(1))
        self.assertEqual(len([llamada for llamada in red.llamadas if '/channels?' in llamada['url']]), 1)

    def test_colector_refresca_el_texto_de_youtube_y_no_el_de_otras_redes(self):
        from whatsapp import historial_publicaciones as historial
        from whatsapp.models import PublicacionImportada
        canal = self.cuenta('youtube', 'UCcanal5')
        ig = self.cuenta('instagram', 'ig5')
        PublicacionImportada.objects.create(sesion=canal, red='youtube', publicacion_id='abcdefghijk', texto='Viejo')
        PublicacionImportada.objects.create(sesion=ig, red='instagram', publicacion_id='ig1', texto='Texto largo')
        fila = {'publicacion_id': 'abcdefghijk', 'texto': 'Nuevo\n\nDescripción', 'tipo': 'video'}
        historial.guardar_desde_colector(canal, 'youtube', [fila])
        historial.guardar_desde_colector(ig, 'instagram', [{**fila, 'publicacion_id': 'ig1', 'texto': 'Corto'}])
        self.assertEqual(PublicacionImportada.objects.get(sesion=canal).texto, 'Nuevo\n\nDescripción')
        self.assertEqual(PublicacionImportada.objects.get(sesion=ig).texto, 'Texto largo')

    def test_pantallas_de_youtube_y_linkedin_en_ingles_solo_con_la_cookie_del_revisor(self):
        self.client.force_login(self.dueno)
        self.assertIn('Para subir un video primero conecta tu canal de YouTube.',
                      self.client.get('/publicaciones/youtube/nueva/').content.decode())
        self.assertEqual(self.client.get('/youtube/publicaciones/')['Location'], '/publicaciones/youtube/nueva/')
        self.client.cookies[idioma.COOKIE] = 'en'
        subir = self.client.get('/publicaciones/youtube/nueva/').content.decode()
        self.assertIn('To upload a video, first connect your YouTube channel.', subir)
        self.assertIn('To post, first connect a LinkedIn Page.', self.client.get('/publicaciones/linkedin/nueva/').content.decode())
        comentarios = self.client.get('/comentarios/youtube/').content.decode()
        self.assertIn("You haven&#x27;t connected a YouTube channel yet.", comentarios)

    def test_comentarios_de_youtube_muestran_el_titulo_del_video_y_filtran_por_moderacion(self):
        canal = self.cuenta('youtube', 'UCcanal6', scopes='https://www.googleapis.com/auth/youtube.force-ssl')
        red = Red({
            ('GET', API_YT + 'commentThreads'): Respuesta(200, {'items': [{'snippet': {
                'videoId': 'abcdefghijk', 'canReply': True, 'topLevelComment': {'id': 'UgxRetenido', 'snippet': {
                    'authorDisplayName': 'Ana', 'textDisplay': 'Me encantó', 'moderationStatus': 'heldForReview'}}}}]}),
            ('GET', API_YT + 'videos'): Respuesta(200, {'items': [
                {'id': 'abcdefghijk', 'snippet': {'title': 'Lanzamiento de diciembre'}}]}),
        })
        self.client.force_login(self.dueno)
        with mock.patch('requests.request', side_effect=red):
            html = self.client.get('/comentarios/youtube/', {'cuenta': canal.pk, 'estado': 'heldForReview'}
                                   ).content.decode()
        self.assertIn('moderationStatus=heldForReview', red.llamadas[0]['url'])
        self.assertIn('Lanzamiento de diciembre', html)
        self.assertIn('Canal: <span class="text-break">Cuenta UCcanal6</span>', html)
        self.assertIn('Retenido para revisión', html)
        self.assertIn('<option value="heldForReview" selected>', html)


class PaginasLegales(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.core.cache import cache
        from seguridad.models import Configuracion
        cache.clear()
        estado_en_memoria(self)
        Configuracion.objects.create(nombre_empresa='Empresa Inventada', terminosycondiciones='<p>Texto editable</p>')

    def test_terminos_enlazan_los_de_youtube_fuera_del_texto_editable(self):
        html = self.client.get('/terminosycondiciones/').content.decode()
        bloque = html.split('data-legal-youtube', 1)[1]
        self.assertIn('href="https://www.youtube.com/t/terms"', bloque)
        self.assertIn('Texto editable', html.split('data-legal-youtube', 1)[0])

    def test_privacidad_propia_conserva_google_y_la_pagina_para_revocar(self):
        from seguridad import landing_config as lc
        sin_propia = self.client.get('/privacidad/').content.decode()
        self.assertNotIn('data-legal-youtube', sin_propia)
        self.assertIn('https://policies.google.com/privacy', sin_propia)
        lc.guardar_politica_privacidad('<p>Política propia inventada</p>', None)
        html = self.client.get('/privacidad/').content.decode()
        self.assertIn('Política propia inventada', html)
        bloque = html.split('data-legal-youtube', 1)[1]
        self.assertIn('https://policies.google.com/privacy', bloque)
        self.assertIn('https://security.google.com/settings/security/permissions', bloque)
