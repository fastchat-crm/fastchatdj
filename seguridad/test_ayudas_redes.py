"""Ayudas emergentes (icono de información) de los estados y términos de las redes en la Puesta en marcha del Resumen
de la plataforma y en Conexiones de la plataforma: un solo diccionario en `seguridad/conexiones.py`.
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_ayudas_redes
"""
import json
import os
import re
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase, TestCase  # noqa: E402

from seguridad import conexiones as cx, puesta_en_marcha as pm  # noqa: E402
from seguridad.test_puesta_en_marcha import estado_meta_falso  # noqa: E402

BASE = Path(settings.BASE_DIR)
DEFINICION = {d[0]: d for d in pm.REDES}
WEBHOOKS = [nombre for _o, nombre, *_r in cx.SUSCRIPCIONES_META]
TERMINOS_PEDIDOS = ('Trámites', 'Config ID de Embedded Signup', 'Conexión de un clic', 'App en modo Live',
                    'Acceso avanzado', 'Verificación del negocio', 'URL de retorno')
VOSEO = re.compile(r'\b(vos|podés|tenés|hacé|elegí|pegá|revisá|querés|sabés|mirá|fijate|cargá|completá|marcá|abrí|'
                   r'copiá|registrá|pulsá|esperá|pedí|creá|activá|probá|escribí|poné|usá|tocá|andá|decí|seguí)\b', re.I)
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def item(texto, estado='falta'):
    return {'texto': texto, 'estado': estado, 'obligatorio': True, 'origen': 'manual', 'destino': 'tramites'}


def red(prueba='ok', completas=True, tramites=None):
    ultima = None
    if prueba:
        ultima = {'ok': True, 'fecha': datetime(2026, 11, 20, 9, 30), 'vencida': False,
                  'pasos': [{'texto': n, 'estado': 'ok'} for n in WEBHOOKS]}
    return {
        'clave': 'meta',
        'credenciales': {'completas': completas, 'ilegible': False, 'alguna': completas, 'config_id': False,
                         'tech_provider': False},
        'comprobacion': tramites if tramites is not None else [
            item('URL de retorno y dominios registrados'), item('Acceso avanzado aprobado', 'revision'),
            item('App en modo Live'), item('Verificación del negocio aprobada')],
        'prueba': {'automatica': True, 'ultima': ultima},
        'estado_meta': estado_meta_falso(ultima, completas, config_id=False, tech_provider=False),
    }


def filas_de_prueba():
    return [pm.capacidad_red(DEFINICION['whatsapp_api'], red(), True),
            pm.capacidad_red(DEFINICION['tiktok'], {**red(completas=False, prueba=None, tramites=[]),
                                                    'clave': 'tiktok'}, True),
            pm.capacidad_red(DEFINICION['youtube'], {**red(tramites=[item('Verificación de la app', 'revision')]),
                                                     'clave': 'youtube'}, True),
            pm.capacidad_red(DEFINICION['linkedin'], {**red(tramites=[]), 'clave': 'linkedin'}, True)]


def boton(termino, ayuda):
    return (f'<button type="button" class="fc-ayuda" data-fc-ayuda title="{escape(ayuda)}" '
            f'aria-label="Qué significa «{escape(termino)}»"><i class="fa fa-circle-info" aria-hidden="true"></i>'
            f'</button>')


class TextosTest(SimpleTestCase):
    def test_cada_estado_de_las_dos_pantallas_tiene_su_ayuda(self):
        for texto in list(pm.TEXTO_ESTADO.values()) + list(cx.TEXTO_ESTADO.values()):
            self.assertGreater(len(cx.AYUDA_ESTADO.get(texto, '')), 40, texto)
        self.assertNotIn('Funciona con alta manual', cx.AYUDA_ESTADO)
        self.assertIn('Comprobar todo ahora', cx.AYUDA_ESTADO['Sin comprobar'])

    def test_cada_termino_pedido_tiene_su_ayuda(self):
        terminos = {t: a for t, _c, a in cx.AYUDA_TERMINO}
        for termino in TERMINOS_PEDIDOS:
            self.assertGreater(len(terminos.get(termino, '')), 40, termino)
        for termino, clave, _a in cx.AYUDA_TERMINO:
            self.assertEqual(clave, clave.lower(), termino)

    def test_espanol_sin_voseo_con_red_y_cuenta(self):
        textos = list(cx.AYUDA_ESTADO.values()) + [a for _t, _c, a in cx.AYUDA_TERMINO]
        for texto in textos:
            self.assertIsNone(VOSEO.search(texto), texto)
            self.assertNotRegex(texto.lower(), r'canal|sesi[oó]n|<', texto)
        self.assertTrue(any(' red' in t for t in textos))
        self.assertTrue(any('cuenta' in t for t in textos))

    def test_terminos_con_ayuda_en_el_orden_del_glosario(self):
        encontrados = [t['termino'] for t in cx.terminos_con_ayuda(
            'En Credenciales: el Config ID de Embedded Signup.', None, 'Falta la conexión de un clic')]
        self.assertEqual(encontrados, ['Conexión de un clic', 'Config ID de Embedded Signup', 'Credenciales'])
        self.assertEqual(cx.terminos_con_ayuda('', None), [])


class PuestaEnMarchaTest(SimpleTestCase):
    def test_cada_fila_lleva_la_ayuda_de_su_estado_y_de_sus_terminos(self):
        resumen = pm.resumen(filas_de_prueba())
        self.assertEqual({f['estado'] for f in resumen['filas']}, {pm.MANUAL, pm.FALTA, pm.REVISAR, pm.LISTA})
        html = render_to_string('seguridad/resumen_plataforma/_puesta_en_marcha.html', {'pm': resumen})
        for fila in resumen['filas']:
            self.assertEqual(fila['estado_ayuda'], cx.AYUDA_ESTADO[fila['estado_texto']])
            self.assertIn(boton(fila['estado_texto'], fila['estado_ayuda']), html, fila['clave'])
            for termino in fila['terminos']:
                self.assertIn(boton(termino['termino'], termino['ayuda']), html)
        manual = next(f for f in resumen['filas'] if f['estado'] == pm.MANUAL)
        self.assertEqual(manual['estado_texto'], 'Casi lista')
        self.assertIn('Config ID', manual['falta'])
        tiktok = next(f for f in resumen['filas'] if f['clave'] == 'tiktok')
        self.assertIn('Credenciales', [t['termino'] for t in tiktok['terminos']])
        self.assertEqual(html.count('class="fc-terminos"'), sum(1 for f in resumen['pendientes'] if f['terminos']))
        self.assertIn('Qué significa «Lista»', html)
        self.assertEqual(html.count('aria-label="Qué significa'), html.count('data-fc-ayuda'))
    def test_el_texto_de_la_ayuda_sale_escapado(self):
        malicioso = '<img src=x onerror="alert(1)">'
        with mock.patch.dict(cx.AYUDA_ESTADO, {'Falta': malicioso}):
            resumen = pm.resumen(filas_de_prueba())
        html = render_to_string('seguridad/resumen_plataforma/_puesta_en_marcha.html', {'pm': resumen})
        self.assertNotIn('<img', html)
        self.assertIn('title="&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"', html)

    def test_panel_carga_la_hoja_y_el_script_de_ayudas(self):
        panel = (BASE / 'templates/seguridad/resumen_plataforma/panel.html').read_text()
        self.assertIn('<link rel="stylesheet" href="/static/css/seguridad/ayudas.css?v1.1">', panel)
        self.assertIn('<script src="/static/js/seguridad/ayudas.js?v1.1"></script>', panel)

    def test_que_significa_va_plegable(self):
        html = render_to_string('seguridad/resumen_plataforma/_puesta_en_marcha.html',
                                {'pm': pm.resumen(filas_de_prueba())})
        self.assertIn('<details class="fc-terminos-plegable" data-fc-terminos open><summary class="fc-terminos-rotulo">'
                      'Qué significa<i class="fa fa-chevron-down fc-terminos-flecha" aria-hidden="true"></i>'
                      '</summary><p class="fc-terminos">', html)


class ConexionesTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        fila = SimpleNamespace(app_id='123456789012345', app_secret='secreto-de-prueba-de-app', config_id='',
                               business_id='', system_user_id='', system_user_token='', es_tech_provider=False,
                               fecha_modificacion=datetime.now() - timedelta(days=5), fecha_registro=datetime.now())
        self.meta = (fila, fila.app_id, fila.app_secret, 'pantalla')
        hace = (datetime.now() - timedelta(days=1)).isoformat(timespec='seconds')
        self.filas = {
            'conexion_meta_prueba': json.dumps({'ok': True, 'fecha': hace, 'pasos': [
                {'texto': 'Identificador y secreto de la app', 'estado': 'ok'}] + [
                {'texto': n, 'estado': 'ok'} for n in WEBHOOKS]}),
            'conexion_meta_tramite_acceso_avanzado': json.dumps({'estado': 'en_revision'}),
        }

    def test_insignia_de_la_red_con_su_ayuda(self):
        with mock.patch('seguridad.estado_meta.evidencia_local', return_value={'activas': {'meta': 1}}):
            red = cx._red('meta', self.filas, self.meta, 'https://ejemplo.invalid', completa=True)
        self.assertEqual(red['estado'], cx.FUNCIONA_MANUAL)
        self.assertEqual(red['estado_ayuda'], cx.AYUDA_ESTADO['Casi lista'])
        html = render_to_string('seguridad/conexiones/_red.html', {'red': red, 'redes': [red], 'activa': 'meta'})
        self.assertIn(boton('Casi lista', red['estado_ayuda']), html)
        self.assertNotIn('alta manual', html.lower())
        self.assertNotIn('Qué significa<i', html)
        incompleta = cx._red('tiktok', {}, self.meta)
        self.assertEqual(incompleta['estado_ayuda'], cx.AYUDA_ESTADO[incompleta['estado_texto']])
        panel = (BASE / 'templates/seguridad/conexiones/panel.html').read_text()
        self.assertIn('<script src="/static/js/seguridad/ayudas.js?v1.1"></script>', panel)
    def test_los_tooltips_sobreviven_al_repintado_por_delegacion(self):
        js = (BASE / 'static/js/seguridad/ayudas.js').read_text()
        for evento in ('mouseover', 'focusin', 'focusout', 'click', 'pointerdown', 'keydown'):
            self.assertIn(f"document.addEventListener('{evento}'", js)
        self.assertIn('Tooltip.getOrCreateInstance(boton', js)
        self.assertIn('new MutationObserver(', js)
        self.assertIn('.dispose()', js)
        self.assertIn("evento.key === 'Escape'", js)
        self.assertNotRegex(js, r"\b(?!document\b)\w+\.addEventListener\('(?!hidden\.bs\.tooltip')")
        self.assertIn("addEventListener('hidden.bs.tooltip'", js)
        self.assertNotIn('forEach(function (boton) {\n        new ', js)

    def test_estaticos_sin_comentarios_celeste_ni_inner_html(self):
        css = (BASE / 'static/css/seguridad/ayudas.css').read_text()
        js = (BASE / 'static/js/seguridad/ayudas.js').read_text()
        self.assertNotRegex(css, r'/\*|00cdff|!important|outline-(primary|secondary)|--fc-foco|--fc-accion|bg-info')
        self.assertNotRegex(js, r'//|/\*|innerHTML|insertAdjacentHTML|html:\s*true')
        self.assertIn('width: 44px; height: 44px', css)
        for plantilla in ('templates/seguridad/_ayuda.html', 'templates/seguridad/_terminos.html'):
            texto = (BASE / plantilla).read_text()
            self.assertNotRegex(texto, r'<!--|{#|<style|\|safe|autoescape off')

    def test_chequeos_de_django(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
