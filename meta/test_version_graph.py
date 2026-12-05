"""Pruebas de la versión de Graph API: una sola fuente (`meta/urls.py`), con default v26.0 y sin versiones escritas a mano.

Sin base de datos ni llamadas a Meta:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py meta.test_version_graph
"""
import os
import re
import unittest

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from meta import urls as urls_meta

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALTAR = ('venv', 'node_modules', 'migrations', 'static', '.git', '__pycache__')
VERSION_ESCRITA = re.compile(r"graph\.facebook\.com/v\d+\.\d+|graph\.instagram\.com/v\d+\.\d+|facebook\.com/v\d+\.\d+/|"
                             r"(?:api_version|GRAPH_API_VERSION|META_API_VERSION)\s*=\s*['\"]v\d+\.\d+['\"]")
ARCHIVOS_DE_META = ('meta/whatsapp.py', 'meta/instagram.py', 'meta/capi.py', 'whatsapp/services_ads.py',
                    'whatsapp/view_plantillas.py', 'whatsapp/view_horarios.py', 'whatsapp/diagnostico_social.py')


def codigo_de_la_app():
    for carpeta, subcarpetas, archivos in os.walk(RAIZ):
        subcarpetas[:] = [s for s in subcarpetas if s not in SALTAR]
        for nombre in archivos:
            if nombre.endswith('.py') and not nombre.startswith('test_') and nombre not in ('tests.py', 'settings.py', 'staging_settings.py'):
                yield os.path.relpath(os.path.join(carpeta, nombre), RAIZ)


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class VersionTest(SimpleTestCase):
    def test_el_default_del_codigo_es_v26(self):
        self.assertEqual(urls_meta.VERSION_POR_DEFECTO, 'v26.0')
        with override_settings():
            del settings.META_API_VERSION
            self.assertEqual(urls_meta._version(), 'v26.0')
            self.assertEqual(urls_meta.build_graph_url('/me'), 'https://graph.facebook.com/v26.0/me')

    def test_manda_lo_configurado(self):
        with override_settings(META_API_VERSION='v25.0'):
            self.assertEqual(urls_meta.build_graph_url('123/messages'), 'https://graph.facebook.com/v25.0/123/messages')
            self.assertEqual(urls_meta.build_fb_url('/dialog/oauth'), 'https://www.facebook.com/v25.0/dialog/oauth')

    def test_un_valor_vacio_cae_al_default(self):
        with override_settings(META_API_VERSION=''):
            self.assertEqual(urls_meta._version(), 'v26.0')

    def test_los_cuatro_sitios_antes_fijos_siguen_a_la_version_configurada(self):
        from meta import whatsapp as meta_whatsapp
        from whatsapp import services_ads
        self.assertEqual(meta_whatsapp.GRAPH_API_VERSION, urls_meta.GRAPH_API_VERSION)
        self.assertEqual(services_ads.GRAPH_API_VERSION, urls_meta.GRAPH_API_VERSION)
        for modulo in (meta_whatsapp, services_ads):
            self.assertEqual(modulo.GRAPH_API_BASE, f'https://graph.facebook.com/{urls_meta.GRAPH_API_VERSION}')

    def test_plantillas_y_horarios_arman_la_url_con_build_graph_url(self):
        plantillas = leer('whatsapp/view_plantillas.py')
        horarios = leer('whatsapp/view_horarios.py')
        self.assertIn("build_graph_url(f'/{config.waba_id}/message_templates')", plantillas)
        self.assertEqual(horarios.count("build_graph_url(f'/{cfg.phone_number_id}/whatsapp_business_profile')"), 2)
        for texto in (plantillas, horarios):
            self.assertIn('from meta.urls import build_graph_url', texto)
            self.assertNotIn('graph.facebook.com', texto)
            self.assertNotIn('api_version', texto)

    def test_ningun_archivo_de_la_app_escribe_una_version_a_mano(self):
        for ruta in codigo_de_la_app():
            self.assertIsNone(VERSION_ESCRITA.search(leer(ruta)), ruta)
        for ruta in ARCHIVOS_DE_META:
            self.assertFalse(re.search(r"['\"]v\d+\.0['\"]", leer(ruta)), ruta)

    def test_las_unicas_versiones_escritas_son_el_default_y_la_tabla_de_retiros(self):
        coincidencias = [ruta for ruta in codigo_de_la_app() if re.search(r"['\"]v2\d\.0['\"]", leer(ruta))]
        self.assertEqual(sorted(coincidencias), ['meta/urls.py', 'meta/version.py'])


class EstadoVersionTest(SimpleTestCase):
    def estado(self, efectiva, hoy=None):
        from datetime import date

        from meta.version import estado_version
        return estado_version(efectiva=efectiva, recomendada='v26.0', hoy=hoy or date(2026, 11, 28))

    def test_v22_es_antigua_y_no_inventa_fecha(self):
        estado = self.estado('v22.0')
        self.assertTrue(estado['antigua'])
        self.assertEqual(estado['clase'], 'alert-warning')
        self.assertIn('La versión configurada (v22.0) es antigua. Meta la va a retirar.', estado['mensaje'])
        self.assertIn('v26.0', estado['mensaje'])
        self.assertIn('META_API_VERSION', estado['mensaje'])
        self.assertNotRegex(estado['mensaje'], r'\d{4}')

    def test_v21_muestra_la_fecha_publicada_por_meta(self):
        self.assertIn('Meta la retira el 21 de enero de 2027.', self.estado('v21.0')['mensaje'])

    def test_una_version_ya_retirada_lo_dice(self):
        self.assertIn('Meta ya la retiró el 24 de septiembre de 2026.', self.estado('v20.0')['mensaje'])

    def test_la_recomendada_y_las_nuevas(self):
        al_dia = self.estado('v26.0')
        self.assertFalse(al_dia['antigua'])
        self.assertEqual(al_dia['clase'], 'alert-secondary')
        self.assertIn('es la recomendada', al_dia['mensaje'])
        nueva = self.estado('v27.0')
        self.assertFalse(nueva['antigua'])
        self.assertIn('más nueva que la recomendada', nueva['mensaje'])

    def test_un_valor_raro_se_avisa_sin_romper(self):
        for raro in ('26', 'latest', 'v26', 'v.0', '<b>v26.0</b>'):
            estado = self.estado(raro)
            self.assertTrue(estado['antigua'], raro)
            self.assertIn('No se pudo leer', estado['mensaje'])

    def test_sin_argumentos_usa_la_version_efectiva(self):
        from meta.version import estado_version
        self.assertEqual(estado_version()['efectiva'], urls_meta.GRAPH_API_VERSION)

    def test_la_pantalla_de_conexiones_incluye_el_aviso(self):
        panel = leer('templates/seguridad/conexiones/panel.html')
        self.assertIn("{% include 'seguridad/conexiones/_version_meta.html' %}", panel)
        vista = leer('seguridad/view_conexiones.py')
        self.assertIn("data['version_meta'] = estado_version()", vista)

    def test_el_parcial_pinta_el_aviso_escapado(self):
        from django.template.loader import render_to_string
        html = render_to_string('seguridad/conexiones/_version_meta.html', {'version_meta': self.estado('v22.0')})
        self.assertIn('Versión de la API de Meta: v22.0.', html)
        self.assertIn('alert-warning', html)
        self.assertIn('role="alert"', html)
        peligroso = {'efectiva': '<script>x</script>', 'mensaje': '<img src=x>', 'clase': 'alert-secondary', 'icono': 'fa-circle-info', 'antigua': False}
        html = render_to_string('seguridad/conexiones/_version_meta.html', {'version_meta': peligroso})
        self.assertNotIn('<script>', html)
        self.assertNotIn('<img', html)
        self.assertEqual(render_to_string('seguridad/conexiones/_version_meta.html', {}).strip(), '')

    def test_el_parcial_no_lleva_comentarios(self):
        parcial = leer('templates/seguridad/conexiones/_version_meta.html')
        self.assertNotIn('<!--', parcial)
        self.assertNotIn('{#', parcial)


if __name__ == '__main__':
    unittest.main()
