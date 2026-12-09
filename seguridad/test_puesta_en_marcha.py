"""Pruebas de la Puesta en marcha (seguridad/puesta_en_marcha.py) en el inicio del perfil Administrador.

Usan la base SQLite en memoria de `fastchatdj.ajustes_prueba_memoria`; nunca tocan la base, el Redis ni las redes
reales. Desde una copia del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python correr_pruebas.py \\
        seguridad.test_puesta_en_marcha
"""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402
from django.db import connection  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core import crypto  # noqa: E402
from crm.models import ApiKeyIA  # noqa: E402
from seguridad import conexiones, estado_meta as em, perfiles, permisos_meta as pmeta, puesta_en_marcha as pm  # noqa: E402
from seguridad import view_resumen_plataforma as vista  # noqa: E402
from seguridad.models import ParametroSistema  # noqa: E402
from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


RUTA = '/seguridad/resumen-plataforma/'
PARCIAL = 'seguridad/resumen_plataforma/_puesta_en_marcha.html'
BASE = Path(settings.BASE_DIR)
CANALES_ENCENDIDOS = {'whatsapp_qr': True, 'whatsapp_api': True, 'instagram': True, 'messenger': True, 'tiktok': True}
VIVO = {'disponible': True, 'nodo_vivo': True}
CLAVE = {'id': 7, 'proveedor': 'Gemini', 'alias': '', 'modelo': 'gemini-2.5-flash', 'ultimos': '', 'etiqueta': 'x',
         'registro': 'x'}
DEFINICION = {d[0]: d for d in pm.REDES}
ELEGIR = '/crm/centro-ia/parametros/#ciaClavesDefecto'
REGISTRAR = '/crm/centro-ia/claves/#ciaClavesPlataforma'


class ConClaveFicticia:
    """Las credenciales se guardan cifradas con una clave derivada de SECRET_KEY, que en el entorno de pruebas (sin
    /etc/fastchatdj.env) viene vacía: estas clases usan una ficticia y no dejan la derivada en caché para las demás.
    No se usa override_settings: al restaurar lee settings.SECRET_KEY, que con el valor vacío lanza ImproperlyConfigured
    y deja un error en tearDownClass."""

    @classmethod
    def setUpClass(cls):
        crypto._FERNET = None
        original = getattr(settings._wrapped, 'SECRET_KEY', '')
        settings.SECRET_KEY = 'clave-ficticia-de-pruebas'
        cls.addClassCleanup(cls._restaurar_clave, original)
        super().setUpClass()

    @classmethod
    def _restaurar_clave(cls, original):
        settings.SECRET_KEY = original
        crypto._FERNET = None


def item(texto, estado='ok', obligatorio=True, origen='manual', destino='tramites'):
    return {'texto': texto, 'estado': estado, 'obligatorio': obligatorio, 'origen': origen, 'destino': destino}


def estado_meta_falso(ultima, completas=True, config_id=True, tech_provider=True, aprobados=True):
    """El veredicto de Meta calculado con `estado_meta.calcular`, como lo deja `conexiones._red` en `estado_meta`."""
    credenciales = {'alguna': completas, 'completas': completas, 'config_id': config_id,
                    'tech_provider': tech_provider, 'config_paginas': True, 'config_anuncios': False}
    filas = {em.LLAVE: json.dumps({'tech_provider': {'verificacion': pmeta.VERIFICADO}, 'config_whatsapp': 'reconocido'}),
             'conexion_meta_comprobacion_pasos': json.dumps({'app_publicada': {
                 'resultado': 'comprobado', 'texto': 'Deducción.', 'fecha': '2026-11-01T10:00:00'}})}
    catalogo = [{'nombre': n, 'en_app': 'aprobado' if aprobados else 'sin_aprobar'} for n in pmeta.POR_NOMBRE]
    return em.calcular(filas, credenciales, ultima, {'catalogo': catalogo}, {'avisos': {}, 'activas': {}})


def red_falsa(app='meta', completas=True, tramites=None, prueba='ok', pasos=None, config_id=True, tech_provider=True,
              ilegible=False, aprobados=True):
    """Una red con la forma de `conexiones.contexto_pantalla()['redes']`."""
    ultima = None
    if prueba in ('ok', 'fallo', 'vencida'):
        ultima = {'ok': prueba != 'fallo', 'fecha': datetime(2026, 11, 20, 9, 30), 'vencida': prueba == 'vencida',
                  'pasos': pasos if pasos is not None else [
                      {'texto': nombre, 'estado': 'ok'} for _c, nombre, *_r in conexiones.SUSCRIPCIONES_META]}
    return {
        'clave': app,
        'credenciales': {'completas': completas, 'ilegible': ilegible, 'alguna': completas,
                         'config_id': config_id, 'tech_provider': tech_provider},
        'comprobacion': tramites if tramites is not None else [item('App en modo Live')],
        'prueba': {'automatica': app in ('meta', 'tiktok'), 'ultima': ultima},
        'estado_meta': estado_meta_falso(ultima, completas, config_id, tech_provider, aprobados)
        if app == 'meta' else None,
    }


def todo_listo_filas(**cambios):
    redes = cambios.pop('redes', {app: red_falsa(app) for app in ('meta', 'tiktok', 'linkedin', 'youtube')})
    canales = cambios.pop('canales', CANALES_ENCENDIDOS)
    filas = []
    for definicion in pm.REDES:
        clave, _n, _i, _p, app, canal, _w = definicion
        activo = canales.get(canal) if canal else None
        if clave == 'whatsapp_qr':
            filas.append(pm.capacidad_whatsapp_web(definicion, activo, cambios.get('servicios', VIVO)))
        else:
            filas.append(pm.capacidad_red(definicion, redes.get(app), activo, cambios.get('superusuario', True)))
    filas.append(pm.capacidad_ia_general(cambios.get('general', CLAVE), cambios.get('id_general'), None,
                                         cambios.get('encendidos', 3)))
    filas.append(pm.capacidad_ia_imagenes(cambios.get('imagenes', CLAVE), cambios.get('id_imagenes'), True))
    filas.append(pm.capacidad_precios(cambios.get('faltan', [])))
    return pm.resumen(filas)


def por_clave(resumen):
    return {fila['clave']: fila for fila in resumen['filas']}


class EstadosPorCapacidadTest(SimpleTestCase):
    def test_todo_listo(self):
        resumen = todo_listo_filas()
        self.assertTrue(resumen['todo_listo'])
        self.assertEqual((resumen['listas'], resumen['total'], resumen['faltan'], resumen['por_revisar']),
                         (10, 10, 0, 0))
        self.assertTrue(all(f['estado'] == pm.LISTA and f['falta'] == '' for f in resumen['filas']))
        self.assertEqual(resumen['pendientes_texto'], '')
        self.assertEqual((resumen['pendientes'], len(resumen['filas_listas'])), ([], 10))

    def test_falta_la_clave_de_imagenes(self):
        fila = por_clave(todo_listo_filas(imagenes=None))['ia_imagenes']
        self.assertEqual((fila['estado'], fila['boton'], fila['url']),
                         (pm.FALTA, pm.CONFIGURAR, ELEGIR))
        self.assertIn('Falta elegir', fila['falta'])
        sin_opciones = pm.capacidad_ia_imagenes(None, None, False)
        self.assertEqual((sin_opciones['estado'], sin_opciones['boton'], sin_opciones['url']),
                         (pm.FALTA, pm.REGISTRAR_CLAVE, REGISTRAR))
        guardada = pm.capacidad_ia_imagenes(None, 12, True)
        self.assertIn('ya no sirve', guardada['falta'])
        self.assertEqual((guardada['boton'], guardada['url']), (pm.CONFIGURAR, ELEGIR))

    def test_red_sin_credenciales(self):
        filas = por_clave(todo_listo_filas(redes={'meta': red_falsa('meta', completas=False, prueba=None),
                                                  'tiktok': red_falsa('tiktok', completas=False, prueba=None),
                                                  'linkedin': red_falsa('linkedin'),
                                                  'youtube': red_falsa('youtube')}))
        tiktok = filas['tiktok']
        self.assertEqual((tiktok['estado'], tiktok['boton'], tiktok['url']),
                         (pm.FALTA, pm.REGISTRAR_CREDENCIALES, '/seguridad/conexiones/?red=tiktok&sub=credenciales'))
        self.assertEqual(pm.REGISTRAR_CREDENCIALES, 'Registrar credenciales')
        self.assertEqual(tiktok['falta'], 'Faltan las credenciales de la app de TikTok.')
        for clave in ('whatsapp_api', 'instagram', 'facebook'):
            self.assertEqual((filas[clave]['estado'], filas[clave]['url']), (pm.FALTA, '/seguridad/conexiones/?red=meta&sub=credenciales'))
        self.assertNotIn('probó', filas['whatsapp_api']['falta'])

    def test_secreto_ilegible(self):
        fila = pm.capacidad_red(DEFINICION['linkedin'], red_falsa('linkedin', completas=False, ilegible=True), None)
        self.assertIn('ya no se puede leer', fila['falta'])

    def test_tramites_pendientes(self):
        tramites = [item('URL de retorno y dominios registrados', 'falta', destino='datos'),
                    item('Verificación del negocio aprobada', 'falta'), item('Acceso avanzado aprobado', 'falta'),
                    item('Opcional', 'falta', obligatorio=False), item('App en modo Live')]
        fila = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok', tramites=tramites, prueba='fallo'), True)
        self.assertEqual((fila['estado'], fila['boton'], fila['url']),
                         (pm.FALTA, pm.VER_PASOS, '/seguridad/conexiones/?red=tiktok&sub=datos'))
        self.assertTrue(fila['falta'].startswith('Faltan 3 trámites: URL de retorno y dominios registrados, '
                                                 'Verificación del negocio aprobada y 1 más.'), fila['falta'])

    def test_tramite_en_revision_queda_por_revisar(self):
        fila = pm.capacidad_red(DEFINICION['youtube'], red_falsa('youtube', tramites=[
            item('Verificación de la app de Google aprobada', 'revision')]), None)
        self.assertEqual((fila['estado'], fila['estado_texto'], fila['url']),
                         (pm.REVISAR, 'Por revisar', '/seguridad/conexiones/?red=youtube&sub=tramites'))
        self.assertIn('En revisión por YouTube', fila['falta'])

    def test_tramite_rechazado(self):
        fila = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok', tramites=[
            item('Revisión de la app aprobada', 'rechazado')]), True)
        self.assertEqual(fila['estado'], pm.FALTA)
        self.assertIn('TikTok rechazó', fila['falta'])

    def test_ultima_prueba_fallida(self):
        fila = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok', prueba='fallo'), True)
        self.assertEqual((fila['estado'], fila['url']), (pm.FALTA, '/seguridad/conexiones/?red=tiktok&sub=prueba'))
        self.assertEqual(fila['falta'], 'La última prueba falló el 20/11/2026.')
        for clave in ('whatsapp_api', 'instagram', 'facebook'):
            meta = pm.capacidad_red(DEFINICION[clave], red_falsa(prueba='fallo'), True)
            self.assertEqual((meta['estado'], meta['boton'], meta['url']),
                             (pm.FALTA, 'Pegar el App Secret',
                              '/seguridad/conexiones/?red=meta&sub=credenciales&editar=app_secret'), clave)
            self.assertIn('Meta rechaza el App ID o el App Secret', meta['falta'])

    def test_sin_prueba_o_vencida_queda_por_revisar(self):
        for prueba, texto in ((None, 'Todavía no se comprobó'), ('vencida', 'Todavía no se comprobó')):
            fila = pm.capacidad_red(DEFINICION['facebook'], red_falsa(prueba=prueba), True)
            self.assertEqual(fila['estado'], pm.REVISAR)
            self.assertIn(texto, fila['falta'])

    def test_webhook_propio_no_registrado(self):
        pasos = [{'texto': 'Webhook de WhatsApp', 'estado': 'ok'}, {'texto': 'Webhook de Instagram', 'estado': 'falta'},
                 {'texto': 'Webhook de Messenger', 'estado': 'ok'}]
        red = red_falsa(pasos=pasos)
        instagram = pm.capacidad_red(DEFINICION['instagram'], red, True)
        self.assertEqual(instagram['estado'], pm.FALTA)
        self.assertIn('webhook de Instagram no apunta a este sitio', instagram['falta'])
        self.assertEqual(instagram['url'], '/seguridad/conexiones/?red=meta&sub=datos')
        self.assertEqual(pm.capacidad_red(DEFINICION['facebook'], red, True)['estado'], pm.LISTA)

    def test_conexion_guiada_de_whatsapp(self):
        sin_config = pm.capacidad_red(DEFINICION['whatsapp_api'], red_falsa(config_id=False), True)
        self.assertIn('Config ID', sin_config['falta'])
        self.assertEqual((sin_config['estado'], sin_config['url']),
                         (pm.MANUAL, '/seguridad/conexiones/?red=meta&sub=credenciales&editar=config_id'))
        sin_tech = pm.capacidad_red(DEFINICION['whatsapp_api'], red_falsa(tech_provider=False), True)
        self.assertIn('enciende la conexión de un clic', sin_tech['falta'])
        self.assertEqual(sin_tech['url'], '/seguridad/conexiones/?red=meta&sub=credenciales&editar=es_tech_provider')
        sin_aprobar = pm.capacidad_red(DEFINICION['facebook'], red_falsa(aprobados=False), True)
        self.assertEqual((sin_aprobar['estado'], sin_aprobar['estado_texto']), (pm.MANUAL, 'Casi lista'))
        self.assertEqual(pm.capacidad_red(DEFINICION['instagram'], red_falsa(config_id=False), True)['estado'],
                         pm.LISTA)

    def test_red_apagada_lleva_a_configuracion_del_sitio(self):
        fila = por_clave(todo_listo_filas(canales={**CANALES_ENCENDIDOS, 'tiktok': False}))['tiktok']
        self.assertEqual((fila['estado'], fila['boton'], fila['url']),
                         (pm.FALTA, pm.CONFIGURAR, '/seguridad/configuracion/#canales'))

    def test_red_apagada_sin_superusuario_no_lleva_a_una_pantalla_que_no_puede_cambiar(self):
        fila = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok'), False, puede_conexiones=False)
        self.assertEqual((fila['estado'], fila['url'], fila['nota']), (pm.FALTA, '', pm.SOLO_SUPERUSUARIO_SITIO))
        web = pm.capacidad_whatsapp_web(DEFINICION['whatsapp_qr'], False, VIVO, puede_conexiones=False)
        self.assertEqual((web['url'], web['nota']), ('', pm.SOLO_SUPERUSUARIO_SITIO))
        las_dos = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok', completas=False), False,
                                   puede_conexiones=False)
        self.assertEqual(las_dos['nota'], pm.SOLO_SUPERUSUARIO)

    def test_red_que_no_se_pudo_leer(self):
        fila = pm.capacidad_red(DEFINICION['linkedin'], None, None)
        self.assertEqual(fila['estado'], pm.REVISAR)

    def test_whatsapp_web(self):
        definicion = DEFINICION['whatsapp_qr']
        self.assertEqual(pm.capacidad_whatsapp_web(definicion, True, VIVO)['estado'], pm.LISTA)
        sin_aviso = pm.capacidad_whatsapp_web(definicion, True, {'disponible': True, 'nodo_vivo': False})
        self.assertEqual((sin_aviso['estado'], sin_aviso['url']), (pm.REVISAR, '/seguridad/conexiones/?red=baileys'))
        self.assertEqual(pm.capacidad_whatsapp_web(definicion, True, {'disponible': False})['estado'], pm.REVISAR)
        apagada = pm.capacidad_whatsapp_web(definicion, False, VIVO)
        self.assertEqual((apagada['estado'], apagada['url']), (pm.FALTA, '/seguridad/configuracion/#canales'))

    def test_clave_de_uso_general(self):
        lista = pm.capacidad_ia_general(CLAVE, None, None, 2)
        self.assertEqual((lista['estado'], lista['nota']), (pm.LISTA, '2 clientes con la IA de la plataforma encendida.'))
        respaldo = pm.capacidad_ia_general(None, None, CLAVE, 0)
        self.assertEqual((respaldo['estado'], respaldo['url']), (pm.REVISAR, ELEGIR))
        self.assertIn('Gemini · gemini-2.5-flash', respaldo['falta'])
        nada = pm.capacidad_ia_general(None, None, None, 4)
        self.assertEqual((nada['estado'], nada['boton'], nada['url']), (pm.FALTA, pm.REGISTRAR_CLAVE, REGISTRAR))
        self.assertIn('Afecta a 4 clientes', nada['falta'])
        no_sirve = pm.capacidad_ia_general(None, 9, CLAVE, 0)
        self.assertIn('ya no sirve', no_sirve['falta'])
        self.assertEqual((no_sirve['boton'], no_sirve['url']), (pm.CONFIGURAR, ELEGIR))
        sin_cupo = pm.capacidad_ia_general(CLAVE, None, None, 0, sin_cupo=True)
        self.assertEqual((sin_cupo['estado'], sin_cupo['url']), (pm.FALTA, ELEGIR))
        self.assertEqual(lista['url'], ELEGIR)

    def test_precios(self):
        fila = pm.capacidad_precios([{'modelo': 'modelo-a'}, {'modelo': 'modelo-b'}, {'modelo': 'modelo-c'}])
        self.assertEqual((fila['estado'], fila['url']), (pm.FALTA, '/crm/centro-ia/modelos/'))
        self.assertEqual(fila['falta'], 'Falta el precio de 3 modelos usados en los últimos 90 días: modelo-a, '
                                        'modelo-b y 1 más.')
        self.assertEqual(pm.capacidad_precios(None)['estado'], pm.REVISAR)

    def test_orden_primero_lo_que_falta_y_lo_que_frena_a_mas_clientes(self):
        resumen = todo_listo_filas(imagenes=None, general=None, faltan=[{'modelo': 'x'}],
                                   canales={**CANALES_ENCENDIDOS, 'tiktok': False},
                                   servicios={'disponible': True, 'nodo_vivo': False})
        self.assertEqual([f['clave'] for f in resumen['filas']][:5],
                         ['ia_general', 'ia_imagenes', 'tiktok', 'precios', 'whatsapp_qr'])
        self.assertEqual((resumen['listas'], resumen['faltan'], resumen['por_revisar']), (5, 4, 1))
        self.assertEqual(resumen['pendientes_texto'],
                         'Faltan 4 cosas y 1 está por revisar; primero va lo que frena a más clientes.')
        self.assertEqual([f['clave'] for f in resumen['pendientes']][:2], ['ia_general', 'ia_imagenes'])
        self.assertEqual(pm.resumen([pm.capacidad_precios(None)])['pendientes_texto'],
                         '1 está por revisar; primero va lo que frena a más clientes.'.capitalize())

    def test_administrador_sin_superusuario_no_recibe_enlaces_a_conexiones(self):
        fila = pm.capacidad_red(DEFINICION['tiktok'], red_falsa('tiktok', completas=False, prueba=None), True,
                                puede_conexiones=False)
        self.assertEqual((fila['url'], fila['nota']), ('', pm.SOLO_SUPERUSUARIO))


class PlantillaTest(SimpleTestCase):
    def test_bloque_con_pendientes_abierto_y_botones_rellenos(self):
        html = render_to_string(PARCIAL, {'pm': todo_listo_filas(imagenes=None)})
        self.assertIn('id="puesta-en-marcha" open>', html)
        self.assertIn('9 de 10 listas', html)
        self.assertIn('<progress class="pm-barra" max="10" value="9"', html)
        self.assertIn(f'href="{ELEGIR}">Configurar', html)
        self.assertEqual(html.count('class="btn'), 1)
        self.assertEqual(html.count('btn btn-primary'), 1)
        self.assertNotRegex(html, r'btn-outline|btn-light|bg-info|#00cdff|<style|<!--|\{#')

    def test_las_listas_van_juntas_en_una_linea_desplegable_sin_botones(self):
        html = render_to_string(PARCIAL, {'pm': todo_listo_filas(imagenes=None, general=None, faltan=[{'modelo': 'x'}])})
        self.assertIn('<details class="pm-listas">', html)
        self.assertIn('<span>7 listas</span>', html)
        listas = html[html.index('pm-listas'):]
        self.assertNotIn('class="btn', listas)
        self.assertNotIn('pm-permite', listas)
        self.assertIn('<a class="pm-corta-nombre" href="/seguridad/conexiones/?red=tiktok">TikTok</a>', listas)
        self.assertEqual(html.count('class="pm-fila '), 3)

    def test_el_titulo_no_es_un_encabezado_dentro_del_resumen(self):
        html = render_to_string(PARCIAL, {'pm': todo_listo_filas(imagenes=None)})
        resumen = html[html.index('<summary class="pm-cabeza">'):html.index('</summary>')]
        self.assertNotRegex(resumen, r'<h[1-6]')

    def test_todo_listo_se_pliega_a_una_linea(self):
        html = render_to_string(PARCIAL, {'pm': todo_listo_filas()})
        self.assertIn('Todo listo: 10 de 10', html)
        self.assertIn('id="puesta-en-marcha">', html)
        self.assertIn('<details class="pm-listas" open>', html)
        self.assertNotIn('class="btn', html)
        self.assertNotIn('pm-intro', html)

    def test_vocabulario_y_estilos(self):
        css = (BASE / 'static/css/seguridad/puesta_en_marcha.css').read_text()
        self.assertNotRegex(css, r'/\*|00cdff|!important|outline-(primary|secondary)')
        panel = (BASE / 'templates/seguridad/resumen_plataforma/panel.html').read_text()
        self.assertIn('/static/css/seguridad/puesta_en_marcha.css?v1.3', panel)
        resumen = todo_listo_filas(imagenes=None, general=None, faltan=[{'modelo': 'x'}],
                                   canales={**CANALES_ENCENDIDOS, 'tiktok': False}, superusuario=False,
                                   servicios={'disponible': True, 'nodo_vivo': False},
                                   redes={'meta': red_falsa(prueba='fallo'), 'tiktok': red_falsa('tiktok', completas=False),
                                          'linkedin': red_falsa('linkedin', tramites=[item('Trámite', 'falta')]),
                                          'youtube': red_falsa('youtube', tramites=[item('Trámite', 'revision')])})
        html = render_to_string(PARCIAL, {'pm': resumen}).replace('#canales', '').lower()
        self.assertNotRegex(html, r'sesi[oó]n|\bcanal')
        self.assertNotRegex(html, r'\b(vos|tenés|podés|querés)\b')


class DestinosTest(SimpleTestCase):
    """Cada botón lleva a una pantalla que existe y su ancla está en la pestaña que esa pantalla abre primero."""

    def pestana_de(self, ancla):
        indice = (BASE / 'crm/templates/crm/centro_ia/index.html').read_text()
        parcial = next(p for p in (BASE / 'crm/templates/crm/centro_ia').glob('_*.html')
                       if f'id="{ancla}"' in p.read_text())
        include = f"'crm/centro_ia/{parcial.name}'"
        self.assertIn(include, indice)
        antes = indice[:indice.index(include)]
        return re.findall(r"\{% if '(\w+)' in pestanas %\}", antes)[-1]

    def test_anclas_de_configurar_ia(self):
        from crm.view_centro_ia import SECCIONES
        for url in (pm.URL_ELEGIR_CLAVE, pm.URL_REGISTRAR_CLAVE):
            ruta, ancla = url.split('#')
            self.assertEqual(SECCIONES[ruta][3][0], self.pestana_de(ancla), url)
        self.assertEqual((pm.URL_ELEGIR_CLAVE, pm.URL_REGISTRAR_CLAVE), (ELEGIR, REGISTRAR))

    def test_ancla_de_configuracion_del_sitio(self):
        from seguridad.forms import PESTANAS_CONFIGURACION
        self.assertIn(pm.URL_CANALES.split('#')[1], [p['id'] for p in PESTANAS_CONFIGURACION])

    def test_las_rutas_existen(self):
        from django.urls import resolve
        for url in (pm.URL_ELEGIR_CLAVE, pm.URL_REGISTRAR_CLAVE, pm.URL_PRECIOS, pm.URL_CANALES,
                    pm.URL_CONEXIONES, pm.URL_CREDENCIAL_META):
            resolve(url.split('#')[0].split('?')[0])


class LecturaTest(ConClaveFicticia, TestCase):
    @classmethod
    def setUpTestData(cls):
        conexiones.guardar_credenciales('tiktok', {'client_key': 'clave-tiktok-1', 'client_secret': 'secretoTikTok0001'})
        ParametroSistema.objects.create(clave='conexion_tiktok_prueba', etiqueta='x', valor=json.dumps(
            {'ok': False, 'fecha': (datetime.now() + timedelta(minutes=5)).isoformat(timespec='seconds'), 'pasos': []}))
        cls.general = ApiKeyIA.objects.create(descripcion='clave-general-0000000001', proveedor=1, es_global=True,
                                              estado=True, modelo='')
        ParametroSistema.objects.create(clave='ia_clave_uso_general', etiqueta='x', valor=str(cls.general.pk),
                                        tipo='entero', editable=False)
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.create(usuario=Usuario.objects.create(username='cliente_pm'), nombre_empresa='Cliente')

    def calcular(self):
        with mock.patch('requests.get', side_effect=AssertionError('sin llamadas externas')), \
                mock.patch('requests.post', side_effect=AssertionError('sin llamadas externas')), \
                mock.patch('requests.Session.request', side_effect=AssertionError('sin llamadas externas')):
            return pm.calcular(SimpleNamespace(**{f'canal_{c}_activo': True for c in (
                'whatsapp_qr', 'whatsapp_api', 'instagram', 'messenger', 'tiktok')}), VIVO)

    def test_lee_lo_guardado_sin_llamar_afuera(self):
        filas = por_clave(self.calcular())
        self.assertEqual((filas['tiktok']['estado'], filas['tiktok']['url']),
                         (pm.FALTA, '/seguridad/conexiones/?red=tiktok&sub=datos'))
        self.assertIn('Faltan 3 trámites', filas['tiktok']['falta'])
        self.assertIn('La última prueba falló', filas['tiktok']['falta'])
        self.assertEqual(filas['whatsapp_api']['falta'].split('.')[0], 'Faltan las credenciales de la app de Meta')
        self.assertEqual(filas['linkedin']['url'], '/seguridad/conexiones/?red=linkedin&sub=credenciales')
        self.assertEqual(filas['whatsapp_qr']['estado'], pm.LISTA)
        self.assertEqual(filas['ia_general']['estado'], pm.LISTA)
        self.assertEqual(filas['ia_general']['nota'], '1 cliente con la IA de la plataforma encendida.')
        self.assertEqual((filas['ia_imagenes']['estado'], filas['ia_imagenes']['boton'], filas['ia_imagenes']['url']),
                         (pm.FALTA, pm.REGISTRAR_CLAVE, REGISTRAR))
        self.assertEqual(filas['precios']['estado'], pm.LISTA)
        self.assertEqual(len(filas), 10)

    def test_la_prueba_fallida_de_tiktok_se_lee(self):
        tiktok = conexiones.red_para_pantalla('tiktok')
        fila = pm.capacidad_red(DEFINICION['tiktok'], tiktok, True)
        self.assertIn('La última prueba falló', fila['falta'])

    def test_consultas_acotadas_y_sin_crecer_con_los_clientes(self):
        """Desde 2026-12-07 contar los clientes con la IA de la plataforma encendida (`perfiles_encendidos`) son cinco
        consultas fijas (perfiles, filas, invitados y dueños): el límite sube de 16 a 20, sin crecer con los clientes."""
        self.calcular()
        with CaptureQueriesContext(connection) as antes:
            self.calcular()
        from crm.models import PerfilNegocioIA
        for n in range(30):
            PerfilNegocioIA.objects.create(usuario=Usuario.objects.create(username=f'cliente_pm_{n}'))
            ApiKeyIA.objects.create(descripcion=f'clave-cliente-{n:012d}', proveedor=1, estado=True, modelo='')
        with CaptureQueriesContext(connection) as despues:
            filas = por_clave(self.calcular())
        consultas = [q['sql'] for q in antes.captured_queries if not q['sql'].upper().startswith(('SAVEPOINT', 'RELEASE'))]
        self.assertLessEqual(len(consultas), 20, consultas)
        self.assertEqual(len(antes.captured_queries), len(despues.captured_queries))
        self.assertEqual(filas['ia_general']['nota'], '31 clientes con la IA de la plataforma encendida.')

    def test_un_fallo_de_lectura_no_tumba_el_bloque(self):
        with mock.patch.object(pm, '_redes_conexiones', side_effect=RuntimeError('caída')), \
                mock.patch.object(pm, '_claves', side_effect=RuntimeError('caída')):
            filas = por_clave(self.calcular())
        self.assertEqual(filas['tiktok']['estado'], pm.REVISAR)
        self.assertEqual(filas['ia_general']['estado'], pm.REVISAR)


def usuario(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


class VistaTest(ConClaveFicticia, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.super = usuario('jefe', is_superuser=True, is_staff=True)
        cls.gerente = usuario('gerente', is_staff=True)
        cls.gerente.groups.add(Group.objects.create(name=perfiles.GRUPO_ADMINISTRACION))
        cls.ana = usuario('ana', is_staff=True)
        cls.cliente = usuario('cliente')
        cls.asesor = usuario('pedro', is_staff=True)
        cuenta = SesionWhatsApp.objects.create(nombre='Cuenta ficticia')
        PerfilSesionWhatsApp.objects.create(sesion=cuenta, usuario=cls.asesor, rol='asesor')

    def abrir(self, usuario_, perfil):
        peticion = RequestFactory().get(RUTA)
        peticion.user, peticion.session, peticion._messages = usuario_, {perfiles.CLAVE_SESION: perfil}, mock.MagicMock()
        with mock.patch.object(vista, 'addData'), \
                mock.patch.object(vista, 'render', return_value=HttpResponse('ok')) as pintar, \
                mock.patch.object(perfiles, '_pantalla_cambio_de_perfil', return_value=HttpResponse('cambio')), \
                mock.patch.object(perfiles, '_pantalla_sin_acceso', return_value=HttpResponse('sin acceso')), \
                mock.patch.object(pm, 'calcular', wraps=pm.calcular) as calcular:
            respuesta = vista.resumen_plataforma_view(peticion)
        return respuesta, pintar, calcular

    def test_administrador_ve_el_bloque(self):
        _respuesta, pintar, calcular = self.abrir(self.super, perfiles.ADMINISTRATIVO)
        contexto = pintar.call_args[0][2]
        self.assertEqual(contexto['puesta_en_marcha']['total'], 10)
        self.assertTrue(calcular.call_args[0][2])

    def test_administrador_sin_superusuario_lo_ve_sin_enlaces_a_conexiones(self):
        peticion = RequestFactory().get(RUTA)
        peticion.user, peticion.session = self.gerente, {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
        filas = por_clave(vista._puesta_en_marcha(peticion, {}))
        self.assertEqual((filas['linkedin']['url'], filas['linkedin']['nota']), ('', pm.SOLO_SUPERUSUARIO))
        self.assertIn(filas['ia_general']['url'], (ELEGIR, REGISTRAR))

    def test_perfil_normal_recibe_la_respuesta_de_siempre(self):
        respuesta, pintar, calcular = self.abrir(self.ana, perfiles.CLIENTE)
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO))
        respuesta_admin, pintar_admin, calcular_admin = self.abrir(self.super, perfiles.CLIENTE)
        self.assertEqual(respuesta_admin.content, b'cambio')
        for llamada in (pintar, calcular, pintar_admin, calcular_admin):
            llamada.assert_not_called()

    def test_cliente_y_asesor_reciben_la_respuesta_de_siempre(self):
        for perfil in (perfiles.CLIENTE, perfiles.ADMINISTRATIVO):
            respuesta, pintar, calcular = self.abrir(self.asesor, perfil)
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, perfiles.INICIO), perfil)
            sin_staff, pintar_cliente, calcular_cliente = self.abrir(self.cliente, perfil)
            self.assertEqual(sin_staff.content, b'sin acceso', perfil)
            for llamada in (pintar, calcular, pintar_cliente, calcular_cliente):
                llamada.assert_not_called()

    def test_fuera_del_perfil_administrador_no_se_calcula(self):
        peticion = RequestFactory().get(RUTA)
        peticion.user, peticion.session = self.super, {perfiles.CLAVE_SESION: perfiles.CLIENTE}
        self.assertIsNone(vista._puesta_en_marcha(peticion, {}))

    def test_si_falla_la_pantalla_sigue(self):
        peticion = RequestFactory().get(RUTA)
        peticion.user, peticion.session = self.super, {perfiles.CLAVE_SESION: perfiles.ADMINISTRATIVO}
        with mock.patch.object(pm, 'calcular', side_effect=RuntimeError('x')):
            self.assertIsNone(vista._puesta_en_marcha(peticion, {}))

    def test_el_panel_pinta_el_bloque_encima_de_las_pestanas(self):
        panel = (BASE / 'templates/seguridad/resumen_plataforma/panel.html').read_text()
        self.assertIn("{% if puesta_en_marcha %}", panel)
        self.assertLess(panel.index('_puesta_en_marcha.html'), panel.index('rp-pestanas'))


class ChequeosTest(SimpleTestCase):
    def test_run_checks_sin_errores(self):
        from django.core.checks import Error, run_checks
        errores = [m for m in run_checks() if m.level >= Error.level]
        self.assertEqual(errores, [])

    def test_sin_migraciones_nuevas(self):
        self.assertFalse(re.search(r'puesta', ' '.join(p.name for p in (BASE / 'seguridad/migrations').iterdir())))
