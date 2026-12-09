"""Tests de perfiles (seguridad/perfiles.py): resolución del perfil activo y bloqueo de escalada.

No tocan la base de datos (SimpleTestCase): usuarios y sesiones son objetos en memoria.
"""
import json
from unittest import mock

import django

django.setup()

from django.contrib.messages.storage.fallback import FallbackStorage  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.test import RequestFactory, SimpleTestCase, override_settings  # noqa: E402

from seguridad import perfiles  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLIENTE, COOKIE, COOKIE_SALT  # noqa: E402

RUTAS = ('/seguridad/configuracion/', '/area-geografica/', '/whatsapp/tarifas/')


class _Consulta:
    def __init__(self, existe):
        self._existe = existe

    def exists(self):
        return self._existe


class _Grupos:
    def __init__(self, nombres):
        self.nombres = set(nombres)

    def filter(self, name=None):
        return _Consulta(name in self.nombres)


class UsuarioFalso:
    def __init__(self, pk=7, superusuario=False, grupos=(), activo=True, autenticado=True, staff=True):
        self.pk = self.id = pk
        self.is_superuser = superusuario
        self.is_active = activo
        self.is_authenticated = autenticado
        self.is_staff = staff
        self.groups = _Grupos(grupos)


def _cookie_firmada(valor):
    respuesta = HttpResponse()
    respuesta.set_signed_cookie(COOKIE, valor, salt=COOKIE_SALT)
    return respuesta.cookies[COOKIE].value


def _peticion(usuario, ruta='/panel/', metodo='get', sesion=None, cookies=None, datos=None):
    fabrica = RequestFactory()
    request = getattr(fabrica, metodo)(ruta, data=datos or {})
    request.user = usuario
    request.session = dict(sesion or {})
    request.is_ajax = False
    for clave, valor in (cookies or {}).items():
        request.COOKIES[clave] = valor
    request._messages = FallbackStorage(request)
    return request


class PerfilesDeTest(SimpleTestCase):
    def test_anonimo_no_tiene_perfiles(self):
        self.assertEqual(perfiles.perfiles_de(UsuarioFalso(autenticado=False)), ())

    def test_cliente_solo_tiene_cliente(self):
        self.assertEqual(perfiles.perfiles_de(UsuarioFalso(grupos=('Asesores',))), (CLIENTE,))

    def test_superusuario_tiene_ambos(self):
        self.assertEqual(perfiles.perfiles_de(UsuarioFalso(superusuario=True)), (CLIENTE, ADMINISTRATIVO))

    def test_grupo_administrador_tiene_ambos(self):
        usuario = UsuarioFalso(grupos=(perfiles.GRUPO_ADMINISTRACION,))
        self.assertEqual(perfiles.perfiles_de(usuario), (CLIENTE, ADMINISTRATIVO))

    def test_nombre_parecido_al_grupo_no_da_administrativo(self):
        self.assertEqual(perfiles.perfiles_de(UsuarioFalso(grupos=('administrador',))), (CLIENTE,))

    def test_superusuario_inactivo_no_es_administrativo(self):
        self.assertEqual(perfiles.perfiles_de(UsuarioFalso(superusuario=True, activo=False)), (CLIENTE,))


class PerfilActivoTest(SimpleTestCase):
    def test_primera_vez_entra_en_cliente(self):
        request = _peticion(UsuarioFalso(superusuario=True))
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)

    def test_respeta_la_eleccion_guardada_en_sesion(self):
        request = _peticion(UsuarioFalso(superusuario=True), sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO})
        self.assertEqual(perfiles.perfil_activo(request), ADMINISTRATIVO)

    def test_recuerda_la_ultima_eleccion_por_cookie(self):
        cookie = _cookie_firmada(f'7:{ADMINISTRATIVO}')
        request = _peticion(UsuarioFalso(pk=7, superusuario=True), cookies={COOKIE: cookie})
        self.assertEqual(perfiles.perfil_activo(request), ADMINISTRATIVO)

    def test_cliente_con_sesion_administrativa_vuelve_a_cliente(self):
        request = _peticion(UsuarioFalso(), sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO})
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)

    def test_cliente_con_cookie_administrativa_firmada_sigue_en_cliente(self):
        cookie = _cookie_firmada(f'7:{ADMINISTRATIVO}')
        request = _peticion(UsuarioFalso(pk=7), cookies={COOKIE: cookie})
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)

    def test_cookie_sin_firma_se_ignora(self):
        request = _peticion(UsuarioFalso(pk=7, superusuario=True), cookies={COOKIE: f'7:{ADMINISTRATIVO}'})
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)

    def test_cookie_de_otro_usuario_se_ignora(self):
        cookie = _cookie_firmada(f'8:{ADMINISTRATIVO}')
        request = _peticion(UsuarioFalso(pk=7, superusuario=True), cookies={COOKIE: cookie})
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)

    def test_quien_pierde_el_rol_cae_a_cliente(self):
        cookie = _cookie_firmada(f'7:{ADMINISTRATIVO}')
        request = _peticion(UsuarioFalso(pk=7), sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO},
                            cookies={COOKIE: cookie})
        self.assertEqual(perfiles.perfil_activo(request), CLIENTE)

    def test_anonimo_no_tiene_perfil_activo(self):
        self.assertIsNone(perfiles.perfil_activo(_peticion(UsuarioFalso(autenticado=False))))


class ActivarPerfilTest(SimpleTestCase):
    def test_cliente_no_puede_activar_administrativo(self):
        request = _peticion(UsuarioFalso(), sesion={perfiles.CLAVE_SESION: CLIENTE})
        respuesta = HttpResponse()
        self.assertFalse(perfiles.activar_perfil(request, respuesta, ADMINISTRATIVO))
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)
        self.assertNotIn(COOKIE, respuesta.cookies)

    def test_perfil_inventado_no_se_activa(self):
        request = _peticion(UsuarioFalso(superusuario=True))
        self.assertFalse(perfiles.activar_perfil(request, HttpResponse(), 'superadmin'))

    def test_administrador_cambia_y_queda_recordado(self):
        request = _peticion(UsuarioFalso(pk=7, superusuario=True), sesion={})
        respuesta = HttpResponse()
        self.assertTrue(perfiles.activar_perfil(request, respuesta, ADMINISTRATIVO))
        self.assertEqual(request.session[perfiles.CLAVE_SESION], ADMINISTRATIVO)
        nueva = _peticion(UsuarioFalso(pk=7, superusuario=True), cookies={COOKIE: respuesta.cookies[COOKIE].value})
        self.assertEqual(perfiles.perfil_activo(nueva), ADMINISTRATIVO)
        self.assertTrue(respuesta.cookies[COOKIE]['httponly'])


class RutasAdministrativasTest(SimpleTestCase):
    def test_reconoce_prefijos(self):
        self.assertTrue(perfiles.es_ruta_administrativa('/seguridad/configuracion/', RUTAS))
        self.assertTrue(perfiles.es_ruta_administrativa('/Area-Geografica/pais/', RUTAS))
        self.assertFalse(perfiles.es_ruta_administrativa('/whatsapp/conversaciones/', RUTAS))
        self.assertFalse(perfiles.es_ruta_administrativa('/panel/', RUTAS))

    def test_lista_fija_incluye_el_registro_crudo_de_webhooks(self):
        self.assertTrue(perfiles.es_ruta_administrativa('/whatsapp/meta/webhook-hits/15/',
                                                        perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS))

    def test_une_lista_fija_y_seccion_plataforma(self):
        consulta = mock.MagicMock()
        consulta.filter.return_value.values_list.return_value = ['/crm/industria/', '/Seguridad/Documentacion/', '', '/']
        with mock.patch('seguridad.perfiles.cache') as cache, mock.patch('seguridad.models.Modulo.objects', consulta):
            cache.get.return_value = None
            rutas = perfiles.rutas_administrativas()
        self.assertIn('/seguridad/documentacion/', rutas)
        self.assertIn('/seguridad/databasebackup/', rutas)
        self.assertNotIn('/', rutas)
        self.assertNotIn('', rutas)

    def test_menu_cliente_oculta_modulos_administrativos(self):
        consulta = mock.MagicMock()
        consulta.filter.return_value.values_list.return_value = [
            (1, '/whatsapp/conversaciones/'), (2, '/seguridad/configuracion/'), (3, '/crm/pipeline/'),
        ]
        with mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS), \
                mock.patch('seguridad.models.Modulo.objects', consulta):
            self.assertEqual(perfiles.modulos_visibles(CLIENTE, [1, 2, 3, None]), [1, 3])
        self.assertEqual(perfiles.modulos_visibles(ADMINISTRATIVO, [1, 2, 3, None]), [1, 2, 3, None])


@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
@mock.patch('seguridad.perfiles.nombre_de_pantalla', return_value='Configuración del sitio')
class BloqueoPorPerfilTest(SimpleTestCase):
    def test_cliente_va_a_su_inicio_con_aviso(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(), ruta='/seguridad/configuracion/')
        respuesta = perfiles.respuesta_por_perfil(request)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], perfiles.INICIO)
        self.assertEqual(request.session[perfiles.CLAVE_AVISO], 'Configuración del sitio')

    def test_cliente_con_cookie_manipulada_tambien_se_bloquea(self, _nombre, _rutas):
        cookie = _cookie_firmada(f'7:{ADMINISTRATIVO}')
        request = _peticion(UsuarioFalso(pk=7), ruta='/seguridad/configuracion/',
                            sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO}, cookies={COOKIE: cookie})
        self.assertEqual(perfiles.respuesta_por_perfil(request).status_code, 302)

    def test_administrador_en_perfil_cliente_ve_pantalla_para_cambiar(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(superusuario=True), ruta='/seguridad/configuracion/')
        with mock.patch('seguridad.perfiles._pantalla_cambio_de_perfil',
                        return_value=HttpResponse(status=403)) as pantalla:
            respuesta = perfiles.respuesta_por_perfil(request)
        self.assertEqual(respuesta.status_code, 403)
        pantalla.assert_called_once_with(request, 'Configuración del sitio')
        self.assertNotIn(perfiles.CLAVE_AVISO, request.session)

    def test_administrador_que_navega_pasa_solo_al_perfil_administrativo(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(superusuario=True), ruta='/seguridad/configuracion/')
        # Auditoría B1: el cambio automático exige venir de la misma plataforma (o de la barra de direcciones).
        request.META.update(HTTP_SEC_FETCH_DEST='document', HTTP_SEC_FETCH_MODE='navigate',
                            HTTP_SEC_FETCH_SITE='same-origin')
        with mock.patch('django.contrib.messages.info') as aviso, \
                mock.patch('seguridad.perfiles._pantalla_cambio_de_perfil') as pantalla:
            self.assertIsNone(perfiles.respuesta_por_perfil(request))
        pantalla.assert_not_called()
        self.assertEqual(request.session[perfiles.CLAVE_SESION], ADMINISTRATIVO)
        self.assertEqual(perfiles.perfil_activo(request), ADMINISTRATIVO)
        aviso.assert_called_once_with(request, 'Cambiaste al perfil Administrador para abrir Configuración del sitio.')

    def test_cliente_que_navega_no_cambia_de_perfil(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(), ruta='/seguridad/configuracion/')
        request.META.update(HTTP_SEC_FETCH_DEST='document', HTTP_SEC_FETCH_MODE='navigate')
        self.assertEqual(perfiles.respuesta_por_perfil(request).status_code, 302)
        self.assertNotEqual(request.session.get(perfiles.CLAVE_SESION), ADMINISTRATIVO)

    def test_administrador_en_perfil_administrativo_pasa(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(superusuario=True), ruta='/seguridad/configuracion/',
                            sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO})
        self.assertIsNone(perfiles.respuesta_por_perfil(request))

    def test_ruta_de_cliente_pasa(self, _nombre, _rutas):
        self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(UsuarioFalso(), ruta='/whatsapp/conversaciones/')))

    def test_inicio_nunca_se_bloquea(self, _nombre, _rutas):
        self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(UsuarioFalso(), ruta='/panel/')))
        self.assertIsNone(perfiles.respuesta_por_perfil(_peticion(UsuarioFalso(), ruta='/')))

    def test_post_recibe_403_json(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(), ruta='/seguridad/configuracion/', metodo='post', datos={'action': 'x'})
        respuesta = perfiles.respuesta_por_perfil(request)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(json.loads(respuesta.content)['error'])

    def test_ajax_recibe_403_json(self, _nombre, _rutas):
        request = _peticion(UsuarioFalso(), ruta='/seguridad/configuracion/')
        request.is_ajax = True
        self.assertEqual(perfiles.respuesta_por_perfil(request).status_code, 403)
        # Auditoría M1: quien tiene el perfil administrativo no recibe 403 desde el Normal (dos pestañas).
        request = _peticion(UsuarioFalso(superusuario=True), ruta='/seguridad/configuracion/')
        request.is_ajax = True
        self.assertIsNone(perfiles.respuesta_por_perfil(request))


@override_settings(ALLOWED_HOSTS=['testserver'])
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class DestinoSeguroTest(SimpleTestCase):
    def test_rechaza_destinos_externos(self, _rutas):
        request = _peticion(UsuarioFalso())
        for destino in ('https://otro.com/', '//otro.com/', '/\\otro.com', 'javascript:alert(1)', ''):
            self.assertEqual(perfiles.destino_seguro(request, destino), perfiles.INICIO, destino)

    def test_acepta_rutas_locales(self, _rutas):
        request = _peticion(UsuarioFalso())
        self.assertEqual(perfiles.destino_seguro(request, '/whatsapp/conversaciones/?x=1'), '/whatsapp/conversaciones/?x=1')

    def test_en_cliente_no_lleva_a_rutas_administrativas(self, _rutas):
        request = _peticion(UsuarioFalso())
        self.assertEqual(perfiles.destino_seguro(request, '/seguridad/configuracion/', CLIENTE), perfiles.INICIO)
        self.assertEqual(perfiles.destino_seguro(request, '/seguridad/configuracion/', ADMINISTRATIVO),
                         '/seguridad/configuracion/')

    def test_por_defecto_configurable(self, _rutas):
        self.assertIsNone(perfiles.destino_seguro(_peticion(UsuarioFalso()), 'https://otro.com/', por_defecto=None))


@override_settings(ALLOWED_HOSTS=['testserver'], ROOT_URLCONF='fastchatdj.urls')  # URL reales, no staging_urls
@mock.patch('seguridad.view_perfil_activo.log')
@mock.patch('seguridad.perfiles.rutas_administrativas', return_value=RUTAS)
class CambiarPerfilVistaTest(SimpleTestCase):
    def _post(self, usuario, perfil, siguiente='/seguridad/configuracion/', sesion=None):
        from seguridad.view_perfil_activo import cambiarPerfilActivoView
        request = _peticion(usuario, ruta='/seguridad/perfil-activo/', metodo='post',
                            datos={'perfil': perfil, 'next': siguiente}, sesion=sesion)
        return request, cambiarPerfilActivoView(request)

    def test_cliente_no_escala_por_post(self, _rutas, log):
        request, respuesta = self._post(UsuarioFalso(), ADMINISTRATIVO, sesion={perfiles.CLAVE_SESION: CLIENTE})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], perfiles.INICIO)
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)
        self.assertNotIn(COOKIE, respuesta.cookies)
        log.assert_not_called()

    def test_administrador_cambia_y_vuelve_a_la_pantalla(self, _rutas, log):
        request, respuesta = self._post(UsuarioFalso(superusuario=True), ADMINISTRATIVO)
        self.assertEqual(respuesta['Location'], '/seguridad/configuracion/')
        self.assertEqual(request.session[perfiles.CLAVE_SESION], ADMINISTRATIVO)
        self.assertIn(COOKIE, respuesta.cookies)
        log.assert_called_once()

    def test_al_pasar_a_cliente_no_queda_en_pantalla_administrativa(self, _rutas, log):
        request, respuesta = self._post(UsuarioFalso(superusuario=True), CLIENTE,
                                        sesion={perfiles.CLAVE_SESION: ADMINISTRATIVO})
        self.assertEqual(respuesta['Location'], perfiles.INICIO)
        self.assertEqual(request.session[perfiles.CLAVE_SESION], CLIENTE)

    def test_get_no_cambia_el_perfil(self, _rutas, log):
        from seguridad.view_perfil_activo import cambiarPerfilActivoView
        request = _peticion(UsuarioFalso(superusuario=True), ruta='/seguridad/perfil-activo/',
                            datos={'perfil': ADMINISTRATIVO})
        self.assertEqual(cambiarPerfilActivoView(request).status_code, 405)
        self.assertNotIn(perfiles.CLAVE_SESION, request.session)


class SecureModuleTest(SimpleTestCase):
    def _envolver(self, error=None):
        from core.funciones import secure_module
        llamadas = []

        def vista(request):
            llamadas.append(request.path)
            if error:
                raise error
            return HttpResponse('ok')

        return secure_module(vista), llamadas

    @mock.patch('seguridad.perfiles._pantalla_sin_acceso', return_value=HttpResponse('sin acceso', status=403))
    def test_cuenta_sin_staff_ve_la_pagina_sin_acceso_y_nunca_un_bucle(self, pantalla):
        vista, llamadas = self._envolver()
        for ruta in ('/', '/panel/', '/whatsapp/conversaciones/', '/seguridad/configuracion/'):
            respuesta = vista(_peticion(UsuarioFalso(staff=False), ruta=ruta))
            self.assertEqual(respuesta.status_code, 403, ruta)
            self.assertFalse(respuesta.has_header('Location'), ruta)
        self.assertEqual(llamadas, [])
        self.assertEqual(pantalla.call_count, 4)

    def test_cuenta_sin_staff_por_post_recibe_403_json(self):
        vista, llamadas = self._envolver()
        respuesta = vista(_peticion(UsuarioFalso(staff=False), ruta='/panel/', metodo='post'))
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(json.loads(respuesta.content)['to'], '/logout/')
        self.assertEqual(llamadas, [])

    def test_staff_abre_el_inicio(self):
        vista, llamadas = self._envolver()
        self.assertEqual(vista(_peticion(UsuarioFalso(), ruta='/panel/')).status_code, 200)
        self.assertEqual(llamadas, ['/panel/'])

    def test_un_error_en_el_inicio_no_se_vuelve_un_redirect(self):
        vista, _ = self._envolver(error=RuntimeError('falla'))
        with self.assertRaises(RuntimeError):
            vista(_peticion(UsuarioFalso(), ruta='/'))


class EtapasMenuTest(SimpleTestCase):
    def test_seed_modulos_coincide_con_las_reglas_del_menu(self):
        from seguridad.etapas import CONTACTOS_Y_VENTAS, MENSAJES_Y_PUBLICACIONES, seccion_de_url
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        # Las secciones de Administrador (lote secciones_admin_2): `seccion_de_url` da el marcador administrativo.
        administrativas = [s for s in SECCIONES if s.get('perfil') == perfiles.ADMINISTRATIVO]
        rutas = tuple({u.lower() for u in (*perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS,
                                           *(m[0] for s in administrativas for m in s['modulos']))})
        for seccion in SECCIONES:
            esperada = perfiles.SECCION_ADMINISTRATIVA if seccion in administrativas else seccion['nombre']
            for url, _nombre, _orden in seccion['modulos']:
                self.assertEqual(seccion_de_url(url, rutas), esperada, url)
        for url, _nombre, _orden in FUERA_DEL_MENU:
            self.assertIn(seccion_de_url(url, rutas), (MENSAJES_Y_PUBLICACIONES, CONTACTOS_Y_VENTAS,
                                                       perfiles.SECCION_ADMINISTRATIVA), url)
        urls = [m[0] for s in SECCIONES for m in s['modulos']] + [m[0] for m in FUERA_DEL_MENU]
        self.assertEqual(len(urls), len(set(urls)))

    def test_conversaciones_en_mensajes_comentarios_con_publicaciones_y_bandejas_por_red_fuera_del_menu(self):
        from scripts.unificar_menu_bandeja import ANTERIORES, COMENTARIOS, CONVERSACIONES, ENTRADAS
        from seguridad.etapas import MENSAJES_Y_PUBLICACIONES
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        menu = {s['nombre']: [m[0] for m in sorted(s['modulos'], key=lambda m: m[2])] for s in SECCIONES}
        # Desde el 2026-12-05 conversaciones, publicaciones y comentarios están en la misma sección; Comentarios, al final.
        self.assertEqual(menu[MENSAJES_Y_PUBLICACIONES][0], ENTRADAS[CONVERSACIONES][0])
        self.assertEqual(menu[MENSAJES_Y_PUBLICACIONES][-1], ENTRADAS[COMENTARIOS][0])
        from whatsapp.bandeja import ruta_unificada
        anteriores = {url for urls in ANTERIORES.values() for url in urls}
        sembradas = {m[0] for m in FUERA_DEL_MENU} | {m[0] for s in SECCIONES for m in s['modulos']}
        # Desde el lote integrar_permisos_red (2026-12-08) se siembran las llaves integradas, no las URLs por red de antes.
        self.assertTrue({ruta_unificada(url) for url in anteriores} <= {m[0] for m in FUERA_DEL_MENU})
        self.assertFalse(anteriores & sembradas)

    def test_publicaciones_y_contactos_unificados_y_los_por_red_fuera_del_menu(self):
        from scripts.unificar_menu_bandeja import ANTERIORES as BANDEJA
        from scripts.unificar_menu_contactos import ANTERIORES as CONTACTOS, ENTRADA as ENTRADA_CONTACTOS
        from scripts.unificar_menu_publicaciones import ANTERIORES, ENTRADA
        from seguridad.etapas import CONTACTOS_Y_VENTAS, MENSAJES_Y_PUBLICACIONES
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        contenido = [m[0] for s in SECCIONES if s['nombre'] == MENSAJES_Y_PUBLICACIONES for m in s['modulos']]
        self.assertIn(ENTRADA[0], contenido)
        contactos = [m[0] for s in SECCIONES if s['nombre'] == CONTACTOS_Y_VENTAS for m in s['modulos']]
        self.assertIn(ENTRADA_CONTACTOS[0], contactos)
        from scripts.agregar_menu_linkedin_youtube import ENTRADAS as OAUTH
        from whatsapp.bandeja import llaves_de_red, ruta_unificada
        bandeja = {url for urls in BANDEJA.values() for url in urls}
        por_red_oauth = {url for url, _nombre, _orden, en_menu, _hermanas in OAUTH if not en_menu}
        # Credenciales Meta App sale del menú (lote secciones_admin_2): solo redirige a Conexiones de la plataforma.
        # Desde el lote integrar_permisos_red (2026-12-08) se siembran las llaves integradas, no las URLs por red.
        self.assertEqual({m[0] for m in FUERA_DEL_MENU},
                         set(llaves_de_red()) | set(CONTACTOS) | {'/seguridad/credencial-meta/'})
        self.assertTrue({ruta_unificada(url) for url in bandeja | set(ANTERIORES) | por_red_oauth} <= set(llaves_de_red()))
        self.assertFalse((set(ANTERIORES) | set(CONTACTOS)) & {m[0] for s in SECCIONES for m in s['modulos']})

    def test_trazas_y_diagnostico_son_administrativos(self):
        from seguridad.etapas import seccion_de_url
        for url in ('/whatsapp/trazas/', '/cotizador/traza/', '/cotizador/api/traza/3/', '/whatsapp/monitoreo/',
                    '/instagram/monitoreo/', '/facebook/monitoreo/', '/tiktok/monitoreo/', '/seguridad/auditoria/',
                    '/whatsapp/meta/webhook-hits/'):
            self.assertEqual(seccion_de_url(url), perfiles.SECCION_ADMINISTRATIVA, url)

    def test_entradas_del_cliente_por_tipo(self):
        from seguridad import etapas
        casos = {
            '/crm/perfil_empresa/': etapas.AJUSTES, '/whatsapp/segmentos/': etapas.CONTACTOS_Y_VENTAS,
            '/whatsapp/plantillas/': etapas.CAMPANAS, '/instagram/publicaciones/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/instagram/reglas-comentarios/': etapas.MENSAJES_Y_PUBLICACIONES, '/whatsapp/campanas/': etapas.CAMPANAS,
            '/conversaciones/': etapas.MENSAJES_Y_PUBLICACIONES, '/comentarios/': etapas.MENSAJES_Y_PUBLICACIONES,
            '/instagram/comentarios/': etapas.MENSAJES_Y_PUBLICACIONES, '/crm/pipeline/': etapas.CONTACTOS_Y_VENTAS,
            '/whatsapp/analytics/': etapas.ANALITICAS, '/whatsapp/supervision/': etapas.ANALITICAS,
            '/publicaciones/resultados/': etapas.ANALITICAS,
            '/objetos/': etapas.AJUSTES,
            '/whatsapp/sesiones/': etapas.PLANIFICADOR, '/whatsapp/horarios/': etapas.PLANIFICADOR,
            '/crm/centro-ia/': perfiles.SECCION_ADMINISTRATIVA, '/automatizacion/': etapas.ASISTENTE_IA,
        }
        for url, seccion in casos.items():
            self.assertEqual(etapas.seccion_de_url(url), seccion, url)
        self.assertIsNone(etapas.seccion_de_url('/algo/nuevo/'))


class EtapasInicioTest(SimpleTestCase):
    def test_solo_aparecen_las_etapas_con_pantallas_del_usuario(self):
        from seguridad.funciones_inicio import etapas_del_cliente
        etapas = etapas_del_cliente(UsuarioFalso(), [], {'/conversaciones/whatsapp/abiertas/', '/crm/cliente/'})
        self.assertEqual([e['clave'] for e in etapas], ['seguimiento'])
        self.assertEqual(etapas[0]['accion'], {'texto': 'Responder conversaciones', 'url': '/conversaciones/whatsapp/abiertas/'})
        self.assertEqual([e['url'] for e in etapas[0]['enlaces']], ['/crm/cliente/'])

    def test_la_bandeja_unificada_gana_a_la_de_whatsapp(self):
        from seguridad.funciones_inicio import etapas_del_cliente
        etapas = etapas_del_cliente(UsuarioFalso(), [], {'/conversaciones/', '/conversaciones/whatsapp/abiertas/'})
        self.assertEqual(etapas[0]['accion']['url'], '/conversaciones/')

    def test_accion_principal_por_defecto_de_cada_etapa(self):
        from seguridad.funciones_inicio import etapas_del_cliente
        etapas = etapas_del_cliente(UsuarioFalso(), [], {'/whatsapp/segmentos/', '/publicaciones/instagram/'})
        acciones = {e['clave']: e['accion']['texto'] for e in etapas}
        self.assertEqual(acciones, {'planificacion': 'Definir tu público', 'publicacion': 'Publicar en Instagram'})

    def test_sin_pantallas_no_hay_etapas(self):
        from seguridad.funciones_inicio import etapas_del_cliente
        self.assertEqual(etapas_del_cliente(UsuarioFalso(), [], set()), [])

