"""Pruebas de los enlaces a la consola de cada proveedor en /seguridad/conexiones/ (seguridad/conexiones_consola.py).

Sin base de datos ni red: usa la base de pruebas de seguridad/test_conexiones.py (filas en memoria, Meta App
simulada, `requests.get` bloqueado).
"""
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import ERROR, run_checks
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from core.crypto import encrypt_text
from seguridad import conexiones as cx
from seguridad import conexiones_consola as consola
from seguridad.test_conexiones import RUTA, SECRETO_META, SECRETO_NEGOCIO, SECRETO_TIKTOK, SinBase

APP_META = '1029384756102938'
PROYECTO = 'mensajeria-demo-482'
SECRETO_LINKEDIN = 'linkedinSecretoDePrueba00000Zp4'
SECRETO_GOOGLE = 'GOCSPX-googleSecretoDePrueba0Lm8'
ENLACE = re.compile(r'<a [^>]*data-cx-consola[^>]*>')
ESTATICOS = Path(settings.BASE_DIR) / 'static'


def luminancia(color):
    canales = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineales = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lineales[0] + 0.7152 * lineales[1] + 0.0722 * lineales[2]


def contraste(a, b):
    claro, oscuro = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


class EnlacesBase(SinBase):
    def cargar_todo(self):
        self.cargar_tiktok()
        self.filas.update({
            'conexion_tiktok_business_app_id': '7123456789',
            'conexion_tiktok_business_secret': encrypt_text(SECRETO_NEGOCIO),
            'conexion_linkedin_client_id': '86demo4linkedin',
            'conexion_linkedin_client_secret': encrypt_text(SECRETO_LINKEDIN),
            'conexion_youtube_client_id': '123456789012-demo.apps.googleusercontent.com',
            'conexion_youtube_client_secret': encrypt_text(SECRETO_GOOGLE),
            'conexion_youtube_project_id': PROYECTO,
        })

    def pintar(self, clave):
        return render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla(clave), 'ruta': RUTA, 'hoy': '2026-11-28'})


class CadaPasoTieneEnlaceTest(EnlacesBase):
    def test_cada_paso_de_cada_red_tiene_un_enlace_https_de_un_dominio_permitido(self):
        self.cargar_todo()
        for clave in cx.REDES:
            red = cx.red_para_pantalla(clave)
            self.assertTrue(red['comprobacion'], clave)
            for item in red['comprobacion']:
                enlace = item['consola']
                self.assertIsNotNone(enlace, (clave, item['texto']))
                self.assertTrue(enlace['url'].startswith('https://'), enlace['url'])
                self.assertTrue(consola.url_permitida(clave, enlace['url']), enlace['url'])
                self.assertTrue(enlace['proveedor'] and enlace['ruta'], (clave, item['texto']))
            self.assertTrue(consola.url_permitida(clave, red['consola']), red['consola'])

    def test_cada_tramite_tiene_su_propia_pagina_y_no_hay_pasos_huerfanos(self):
        automaticos = {'general', 'credenciales', 'prueba', 'webhook', 'embedded_signup', 'tech_provider'}
        for clave in cx.REDES:
            tramites = {t['clave'] for t in cx._DEFINICION[clave]['tramites']}
            definidos = set(consola._ENLACES[clave])
            self.assertLessEqual(tramites, definidos, clave)
            self.assertLessEqual(definidos - tramites, automaticos, clave)

    def test_los_botones_de_la_pantalla(self):
        self.cargar_todo()
        nombres = {'tiktok': 'TikTok', 'linkedin': 'LinkedIn', 'youtube': 'Google Cloud'}
        for clave in nombres:
            red = cx.red_para_pantalla(clave)
            html = self.pintar(clave)
            enlaces = ENLACE.findall(html)
            self.assertEqual(len(enlaces), len(red['comprobacion']), clave)
            for etiqueta in enlaces:
                self.assertIn('target="_blank"', etiqueta)
                self.assertIn('rel="noopener noreferrer"', etiqueta)
                self.assertRegex(etiqueta, r'href="https://')
                self.assertIn('(se abre en otra pestaña)', etiqueta)
            faltan = [i for i in red['comprobacion'] if i['estado'] != 'ok' and not i['consola']['en_plataforma']]
            listos = [i for i in red['comprobacion'] if i['estado'] == 'ok' or i['consola']['en_plataforma']]
            self.assertEqual(len(re.findall(r'class="btn btn-primary" href="https://[^"]+" target="_blank" '
                                            r'rel="noopener noreferrer" data-cx-consola', html)), len(faltan), clave)
            if faltan:
                self.assertIn(f'Abrir en {nombres[clave]}</a>', html)
            if listos:
                self.assertRegex(html, rf'class="btn btn-link btn-sm p-0" href="https://[^"]+" target="_blank"'
                                       rf'[^>]*>Ver en {nombres[clave]}<')
        html = self.pintar('meta')
        self.assertNotIn('data-cx-consola', html)
        for etiqueta in re.findall(r'<a [^>]*target="_blank"[^>]*>', html):
            self.assertIn('rel="noopener noreferrer"', etiqueta)
            self.assertRegex(etiqueta, r'href="https://')

    def test_el_paso_listo_queda_como_enlace_secundario(self):
        self.cargar_todo()
        self.filas['conexion_tiktok_comprobacion_pasos'] = json.dumps({'urls_registradas': {
            'resultado': 'comprobado', 'texto': 'Comprobado.', 'fecha': datetime.now().isoformat(timespec='seconds')}})
        red = cx.red_para_pantalla('tiktok')
        item = next(i for i in red['comprobacion'] if i['tramite'] == 'urls_registradas')
        self.assertEqual((item['estado'], item['estado_texto']), ('ok', 'Listo'))
        html = self.pintar('tiktok')
        texto = item['texto']
        self.assertIn(f'aria-label="{texto}: ver en TikTok (se abre en otra pestaña)"', html)
        self.assertNotIn(f'aria-label="{texto}: abrir en TikTok', html)


class PasoEnLaPlataformaTest(EnlacesBase):
    def test_la_prueba_en_falta_lleva_primero_a_probar_conexion(self):
        self.cargar_todo()
        for clave, proveedor in (('tiktok', 'TikTok'),):
            red = cx.red_para_pantalla(clave)
            item = next(i for i in red['comprobacion'] if i['texto'] == 'Última comprobación correcta')
            self.assertEqual((item['estado'], item['destino'], item['paso']), ('falta', 'prueba', 'prueba'))
            self.assertTrue(item['consola']['en_plataforma'])
            html = self.pintar(clave)
            self.assertRegex(html, r'<button type="button" class="btn btn-primary" data-cx-sub="prueba"\s+'
                                   r'aria-label="Última comprobación correcta: ir a Probar conexión">')
            self.assertIn(f'aria-label="Última comprobación correcta: ver en {proveedor} (se abre en otra pestaña)"',
                          html)
            self.assertNotIn('aria-label="Última comprobación correcta: abrir en', html)
            self.assertNotIn(f'<span class="text-muted">En {proveedor}:</span> {item["consola"]["ruta"]}', html)

    def test_meta_no_pinta_la_lista_de_comprobacion(self):
        self.fila_meta.es_tech_provider = False
        html = self.pintar('meta')
        self.assertNotIn('Lista de comprobación', html)
        self.assertNotIn('aria-label="Conexión guiada de WhatsApp activada', html)
        self.assertIn('data-cx-capacidad="un_clic"', html)

    def test_solo_la_prueba_y_tech_provider_se_cierran_dentro_de_la_plataforma(self):
        self.assertEqual(consola.PASOS_EN_PLATAFORMA, frozenset({'prueba', 'tech_provider'}))
        self.assertFalse(consola.enlace_consola('meta', 'webhook')['en_plataforma'])
        self.assertFalse(consola.enlace_consola('meta', 'acceso_avanzado')['en_plataforma'])
        self.assertTrue(consola.enlace_consola('tiktok', 'prueba')['en_plataforma'])


class IdentificadorTest(EnlacesBase):
    def test_meta_con_app_id_va_directo_a_la_app_y_sin_el_a_la_lista(self):
        red = cx.red_para_pantalla('meta')
        paso = next(i for i in red['comprobacion'] if i['tramite'] == 'acceso_avanzado')
        self.assertEqual(paso['consola']['url'], f'https://developers.facebook.com/apps/{APP_META}/')
        self.assertTrue(paso['consola']['directo'])
        self.assertEqual(red['consola'], f'https://developers.facebook.com/apps/{APP_META}/')
        self.meta = (None, '', '', 'servidor')
        red = cx.red_para_pantalla('meta')
        paso = next(i for i in red['comprobacion'] if i['tramite'] == 'acceso_avanzado')
        self.assertEqual(paso['consola']['url'], 'https://developers.facebook.com/apps/')
        self.assertFalse(paso['consola']['directo'])

    def test_la_verificacion_del_negocio_abre_los_datos_basicos_de_la_app(self):
        red = cx.red_para_pantalla('meta')
        paso = next(i for i in red['comprobacion'] if i['tramite'] == 'verificacion_negocio')
        self.assertEqual(paso['consola']['url'], f'https://developers.facebook.com/apps/{APP_META}/')
        self.assertEqual(paso['consola']['ruta'], 'App settings > Basic > Verification')
        self.assertNotIn('Centro de seguridad', Path(consola.__file__).read_text(encoding='utf-8'))
        self.assertFalse(consola.url_permitida('meta', 'https://business.facebook.com/latest/settings'))

    def test_youtube_con_proyecto_abre_ese_proyecto_y_sin_el_la_pagina_general(self):
        self.filas['conexion_youtube_project_id'] = PROYECTO
        red = cx.red_para_pantalla('youtube')
        paso = next(i for i in red['comprobacion'] if i['tramite'] == 'permiso_youtube')
        self.assertEqual(paso['consola']['url'], f'https://console.cloud.google.com/auth/scopes?project={PROYECTO}')
        cuota = next(i for i in red['comprobacion'] if i['tramite'] == 'auditoria_cuota')
        self.assertEqual(cuota['consola']['url'], 'https://support.google.com/youtube/contact/yt_api_form')
        self.assertEqual(cuota['consola']['proveedor'], 'Google')
        del self.filas['conexion_youtube_project_id']
        red = cx.red_para_pantalla('youtube')
        paso = next(i for i in red['comprobacion'] if i['tramite'] == 'permiso_youtube')
        self.assertEqual(paso['consola']['url'], 'https://console.developers.google.com/auth/scopes')

    def test_tiktok_y_linkedin_van_a_la_lista_de_apps(self):
        self.cargar_todo()
        for clave, general in (('tiktok', 'https://developers.tiktok.com/apps/'),
                               ('linkedin', 'https://www.linkedin.com/developers/apps')):
            red = cx.red_para_pantalla(clave)
            self.assertEqual(red['consola'], general)
            self.assertFalse(any(i['consola']['directo'] for i in red['comprobacion']), clave)
        red = cx.red_para_pantalla('tiktok')
        auditoria = next(i for i in red['comprobacion'] if i['tramite'] == 'auditoria_publicacion')
        self.assertEqual(auditoria['consola']['url'], 'https://developers.tiktok.com/application/content-posting-api')

    def test_un_identificador_con_otro_formato_cae_a_la_pagina_general(self):
        for malo in ('12ab34', '../../evil', '1029384756102938/../x', ' ', 'https://evil.example/'):
            self.assertEqual(consola.enlace_consola('meta', 'acceso_avanzado', malo)['url'],
                             'https://developers.facebook.com/apps/', malo)
        for malo in ('Mayusculas-NO', 'a', 'proyecto&x=1', 'x' * 40, '1empieza-con-numero'):
            self.assertEqual(consola.enlace_consola('youtube', 'marca', malo)['url'],
                             'https://console.developers.google.com/auth/branding', malo)
        self.assertIsNone(consola.enlace_consola('otra', 'general', APP_META))
        self.assertEqual(consola.enlace_consola('linkedin', 'paso_desconocido')['url'],
                         'https://www.linkedin.com/developers/apps')

    def test_url_permitida_cierra_dominio_esquema_usuario_y_puerto(self):
        self.assertTrue(consola.url_permitida('meta', 'https://developers.facebook.com/apps/'))
        for mala in ('http://developers.facebook.com/apps/', 'https://developers.facebook.com.evil.com/',
                     'https://evil.com/developers.facebook.com', 'https://usuario:clave@developers.facebook.com/',
                     'https://developers.facebook.com:8443/', 'javascript:alert(1)', '//developers.facebook.com/',
                     'https://www.linkedin.com/developers/apps', 'https://developers.facebook.com/#x', '',
                     'https://[::1/'):
            self.assertFalse(consola.url_permitida('meta', mala), mala)
        self.assertFalse(consola.url_permitida('linkedin', 'https://linkedin.com/developers/apps'))
        self.assertFalse(consola.url_permitida('otra', 'https://developers.facebook.com/apps/'))

    def test_si_una_url_definida_no_pasa_la_validacion_no_se_pinta(self):
        malas = {'meta': {'general': consola._destino('http://developers.facebook.com/apps/', 'x', True),
                          'credenciales': consola._destino('https://evil.example/', 'x')}}
        with self.patch_enlaces(malas):
            self.assertIsNone(consola.enlace_consola('meta', 'credenciales', APP_META))
            red = cx.red_para_pantalla('meta')
        self.assertTrue(all(i['consola'] is None for i in red['comprobacion']))
        self.assertEqual(red['consola'], cx._DEFINICION['meta']['consola'])
        html = render_to_string('seguridad/conexiones/_red.html', {'red': red, 'ruta': RUTA, 'hoy': '2026-11-28'})
        self.assertNotIn('evil.example', html)
        self.assertNotIn('data-cx-consola', html)
        self.assertIn('data-cx-capacidad="whatsapp"', html)

    def patch_enlaces(self, valor):
        from unittest import mock
        return mock.patch.dict(consola._ENLACES, valor)


class SinSecretosTest(EnlacesBase):
    def test_los_secretos_solo_aparecen_en_sus_campos_de_credenciales(self):
        self.cargar_todo()
        self.fila_meta.system_user_token = 'EAAGtokenDeSistemaDePrueba0000Xy7'
        html = render_to_string('seguridad/conexiones/panel.html',
                                {**PlantillasTestContexto.contexto_base(), **cx.contexto_pantalla('meta')})
        for secreto in (SECRETO_META, SECRETO_TIKTOK, SECRETO_NEGOCIO, SECRETO_LINKEDIN, SECRETO_GOOGLE,
                        'EAAGtokenDeSistemaDePrueba0000Xy7'):
            fuera = re.sub(r'value="[^"]*"|<code class="cx-valor">[^<]*</code>|data-cx-copiar="[^"]*"', '', html)
            self.assertIn(secreto, html)
            self.assertNotIn(secreto, fuera)
        for href in re.findall(r'href="(https://[^"]+)"', html):
            self.assertNotRegex(urlsplit(href).query, r'(?i)secret|token', href)
        self.assertIn(f'https://developers.facebook.com/apps/{APP_META}/', html)
        self.assertIn(f'?project={PROYECTO}', html)


class PlantillasTestContexto:
    @staticmethod
    def contexto_base():
        from types import SimpleNamespace

        from seguridad import perfiles
        from seguridad import view_conexiones as vista
        usuario = SimpleNamespace(is_authenticated=True, is_superuser=True, is_staff=True, pk=1, id=1,
                                  first_name='Admin', username='admin', get_full_name='Admin',
                                  groups_str='Administrador', get_foto_gris='')
        request = SimpleNamespace(user=usuario, path=RUTA, get_full_path=RUTA, GET={}, session={})
        return {'request': request, 'titulo': vista.TITULO, 'descripcion': vista.DESCRIPCION, 'nombreempresa': 'X',
                'perfil_activo': perfiles.ADMINISTRATIVO, 'csrf_token': 'token-de-prueba',
                'ruta_lista': [['/panel/', 'Inicio']], 'grupos': [], 'modulos_id': []}


class ProyectoGoogleTest(EnlacesBase):
    def credenciales(self, **extra):
        return {'client_id': '123456789012-demo.apps.googleusercontent.com', 'client_secret': SECRETO_GOOGLE,
                **extra}

    def test_el_proyecto_es_opcional_y_se_valida(self):
        self.assertEqual(cx.guardar_credenciales('youtube', self.credenciales()), ['client_id', 'client_secret'])
        self.assertNotIn('conexion_youtube_project_id', self.filas)
        with self.assertRaises(cx.ErrorDeValidacion) as error:
            cx.guardar_credenciales('youtube', self.credenciales(project_id='Proyecto Con Espacios'))
        self.assertEqual(set(error.exception.errores), {'project_id'})
        self.assertNotIn('Proyecto Con Espacios', str(error.exception.errores))
        cx.guardar_credenciales('youtube', self.credenciales(project_id=PROYECTO))
        self.assertEqual(self.filas['conexion_youtube_project_id'], PROYECTO)
        self.assertTrue(cx.red_disponible('youtube'))

    def test_el_proyecto_no_cuenta_para_las_credenciales_completas(self):
        self.filas.update({'conexion_youtube_client_id': '123456789012-demo.apps.googleusercontent.com',
                           'conexion_youtube_client_secret': encrypt_text(SECRETO_GOOGLE)})
        red = cx.red_para_pantalla('youtube')
        self.assertTrue(red['credenciales']['completas'])
        grupos = {g['clave']: g for g in red['credenciales']['grupos']}
        self.assertFalse(grupos['proyecto']['obligatorio'])
        html = self.pintar('youtube')
        self.assertIn('name="project_id"', html)
        self.assertIn('Proyecto de Google Cloud', html)


class EstiloTest(SimpleTestCase):
    def test_sin_celeste_y_con_contraste(self):
        css = (ESTATICOS / 'css' / 'seguridad' / 'conexiones.css').read_text(encoding='utf-8')
        for regla in ('--bs-success-rgb: var(--fc-exito-rgb);', '--bs-link-color: var(--fc-info);',
                      '--bs-link-color-rgb: var(--fc-info-rgb);', '--bs-primary: var(--fc-info);',
                      '--bs-info-rgb: var(--fc-info-rgb);', 'min-height: var(--fc-tactil);'):
            self.assertIn(regla, css)
        self.assertNotIn('00cdff', css.lower())
        tokens = (ESTATICOS / 'css' / 'core' / 'tokens_compat.css').read_text(encoding='utf-8')
        claros = tokens.split('[data-bs-theme=dark]')[0]
        valor = dict(re.findall(r'(--fc-[a-z-]+): (#[0-9a-f]{6});', claros))
        self.assertIn('#cx .text-muted {\n    color: var(--fc-texto-suave) !important;', css)
        self.assertIn('[data-bs-theme=dark] #cx .badge.bg-warning.text-dark {\n'
                      '    color: var(--fc-sobre-estado) !important;', css)
        self.assertGreaterEqual(contraste('#1f2937', '#ff9f43'), 4.5)
        for token in ('--fc-exito', '--fc-info', '--fc-secundario', '--fc-texto-suave'):
            self.assertGreaterEqual(contraste(valor[token], '#ffffff'), 4.5, token)
        self.assertGreaterEqual(contraste('#2b2d3b', '#ff9f43'), 4.5)
        self.assertEqual(cx.INSIGNIA_PASO['ok'], 'bg-success')
        self.assertEqual(cx.INSIGNIA_PASO['falta'], 'bg-warning text-dark')
        plantilla = (Path(settings.BASE_DIR) / 'templates' / 'seguridad' / 'conexiones' / 'panel.html').read_text(
            encoding='utf-8')
        self.assertIn('/static/css/seguridad/conexiones.css?v2.5', plantilla)
        red = (Path(settings.BASE_DIR) / 'templates' / 'seguridad' / 'conexiones' / '_red.html').read_text(
            encoding='utf-8')
        self.assertNotIn('class="btn btn-primary btn-sm" href="{{ item.consola.url }}"', red)

    def test_django_no_reporta_errores(self):
        self.assertEqual([mensaje.id for mensaje in run_checks() if mensaje.level >= ERROR], [])


class ResumenTest(EnlacesBase):
    def test_el_resumen_respeta_siglas_y_nombres_propios(self):
        casos = {
            'URL de retorno y dominios registrados': 'URL de retorno y dominios registrados',
            'Community Management API: nivel Standard aprobado': 'Community Management API: nivel Standard aprobado',
            'YouTube Data API v3 habilitada': 'YouTube Data API v3 habilitada',
            'Verificación del negocio aprobada': 'verificación del negocio aprobada',
            'App en modo Live': 'app en modo Live',
            'Última comprobación correcta': 'última comprobación correcta',
        }
        for texto, esperado in casos.items():
            self.assertEqual(cx._en_frase(texto), esperado)
        self.cargar_todo()
        red = cx.red_para_pantalla('youtube')
        self.assertNotIn('uRI', red['detalle'])
        self.assertTrue(red['detalle'].startswith('Falta: '), red['detalle'])
