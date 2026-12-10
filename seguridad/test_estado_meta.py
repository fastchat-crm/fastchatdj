"""Pruebas de la pestaña Estado de Meta (seguridad/estado_meta.py) en Conexiones de la plataforma.

Sin base de datos ni llamadas reales a Meta: el cálculo se prueba con datos en memoria, la vista con la base cortada de
seguridad/test_conexiones.py y "Comprobar todo" con `requests.get` simulado por URL. Uso (dentro del árbol):

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python correr_pruebas.py seguridad.test_estado_meta
"""
import inspect
import json
import re
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from facebook import view_login_meta as vlm
from seguridad import conexiones as cx
from seguridad import estado_meta as em
from seguridad import permisos_meta as pmeta
from seguridad import puesta_en_marcha as pm
from seguridad import test_conexiones as base

BASE = Path(settings.BASE_DIR)
TODOS = tuple(pmeta.POR_NOMBRE)
TEXTO_CRUDO = 'TEXTO-CRUDO-DE-META-que-no-debe-guardarse'
TOKEN_SISTEMA = 'tokenDelSistemaDePrueba000000000x9Q'
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def credenciales(**cambios):
    datos = {'alguna': True, 'completas': True, 'config_id': True, 'tech_provider': True, 'config_paginas': True,
             'config_anuncios': False}
    datos.update(cambios)
    return datos


def prueba(ok=True, webhooks=('ok', 'ok', 'ok'), vencida=False, resultado=None, primero='ok', fecha=None):
    pasos = [{'texto': 'Identificador y secreto de la app', 'estado': primero, 'detalle': ''}]
    pasos += [{'texto': nombre, 'estado': estado, 'detalle': ''}
              for (_o, nombre, *_r), estado in zip(cx.SUSCRIPCIONES_META, webhooks)]
    return {'ok': ok, 'vencida': vencida, 'resultado': resultado or ('si' if ok else 'no'), 'pasos': pasos,
            'fecha': fecha or datetime.now() - timedelta(minutes=3)}


def permisos(sin_aprobar=(), sin_dato=()):
    return {'catalogo': [{'nombre': n, 'en_app': None if n in sin_dato else
                          ('sin_aprobar' if n in sin_aprobar else 'aprobado')} for n in TODOS]}


def filas(verificacion=pmeta.VERIFICADO, config='reconocido', live=True, **extra):
    datos = {em.LLAVE: json.dumps({'tech_provider': {'verificacion': verificacion}, 'config_whatsapp': config})}
    if live:
        datos['conexion_meta_comprobacion_pasos'] = json.dumps({'app_publicada': {
            'resultado': 'comprobado', 'texto': 'Deducción.', 'fecha': '2026-11-15T10:00:00'}})
    datos.update(extra)
    return datos


def local(activas=None, aviso=True, firma=None):
    ahora = timezone.now()
    return {'avisos': {'whatsapp': ahora - timedelta(minutes=3) if aviso else None,
                       'messenger': ahora - timedelta(minutes=12) if aviso else None, 'instagram': None},
            'firma_mala': firma, 'leido': True, 'activas': activas or {}, 'publicada': None}


CONSOLAS = {'acceso_avanzado': {'url': 'https://developers.facebook.com/apps/1029384756102938/'},
            'verificacion_negocio': {'url': 'https://developers.facebook.com/apps/1029384756102938/'}}


def capacidades(resultado):
    return {c['clave']: c for c in resultado['capacidades']}


class CalcularTest(SimpleTestCase):
    def test_todo_listo(self):
        resultado = em.calcular(filas(), credenciales(), prueba(), permisos(), local({'meta': 4}), CONSOLAS)
        self.assertEqual((resultado['veredicto'], resultado['clase']), (em.SI, 'listo'))
        self.assertEqual(resultado['titulo'], 'Sí, listo para funcionar con Meta')
        self.assertIsNone(resultado['paso'])
        self.assertTrue(all(c['estado'] == em.LISTO for c in resultado['capacidades']), capacidades(resultado))
        self.assertEqual(capacidades(resultado)['whatsapp']['motivo'], 'Recibe y envía. 4 números conectados.')
        self.assertFalse(resultado['vencida'])

    def test_caso_del_duenio_casi_listo(self):
        sin_aprobar = em.PERMISOS['un_clic'] + em.PERMISOS['paginas'] + em.PERMISOS['instagram']
        resultado = em.calcular(filas(live=False), credenciales(config_paginas=False, tech_provider=False), prueba(),
                                permisos(sin_aprobar=sin_aprobar), local({'meta': 2}), CONSOLAS)
        self.assertEqual((resultado['veredicto'], resultado['titulo']), (em.CASI, 'Casi listo para funcionar con Meta'))
        self.assertTrue(resultado['texto'].startswith('WhatsApp ya recibe y envía mensajes.'), resultado['texto'])
        caps = capacidades(resultado)
        self.assertEqual(caps['whatsapp']['estado'], em.LISTO)
        self.assertEqual(caps['whatsapp']['motivo'], 'Recibe y envía. 2 números conectados.')
        aviso = caps['whatsapp']['evidencias'][0]
        self.assertEqual((aviso['fuente'], aviso['texto']), ('sistema', 'el último aviso de Meta llegó'))
        self.assertEqual(caps['un_clic']['estado'], em.PENDIENTE)
        self.assertEqual(caps['un_clic']['accion']['tipo'], 'consola')
        self.assertIn({'fuente': 'meta', 'texto': 'sin aprobar', 'tono': 'mal', 'momento': None,
                       'codigo': 'whatsapp_business_management'}, caps['un_clic']['evidencias'])
        self.assertNotIn('casillas', caps['un_clic'])
        self.assertIn(('nada', 'App publicada: sin comprobar. Pulsa «Comprobar» en los trámites de Meta.'),
                      caps['un_clic']['detalle'])
        self.assertEqual((caps['paginas']['estado'], caps['paginas']['accion']['destino']),
                         (em.NO_FUNCIONA, 'config_paginas'))
        self.assertTrue(caps['paginas']['accion']['primaria'])
        self.assertFalse(caps['instagram']['accion']['primaria'])
        self.assertEqual(caps['publicar']['estado'], em.ESPERA)
        self.assertEqual(caps['anuncios']['estado'], em.OPCIONAL)
        self.assertEqual(resultado['paso']['accion'], {**caps['paginas']['accion'], 'primaria': True})
        self.assertIn('pedir la aprobación en Meta', resultado['luego'])
        self.assertIn('varios días', resultado['luego'])

    def test_meta_rechaza_la_app(self):
        rechazada = prueba(ok=False, primero='falta')
        resultado = em.calcular(filas(), credenciales(), rechazada, permisos(), local(), CONSOLAS)
        self.assertEqual((resultado['veredicto'], resultado['titulo']), (em.NO, 'No: Meta rechaza la app de MensajerIA'))
        caps = capacidades(resultado)
        self.assertEqual((caps['whatsapp']['estado'], caps['whatsapp']['accion']['destino']),
                         (em.NO_FUNCIONA, 'app_secret'))
        for clave in ('un_clic', 'paginas', 'instagram', 'publicar'):
            self.assertEqual((caps[clave]['estado'], caps[clave]['motivo']), (em.SIN_COMPROBAR, em.APP_RECHAZADA))
        self.assertEqual(resultado['paso']['accion']['destino'], 'app_secret')

    def test_firma_incorrecta_pide_el_app_secret(self):
        desde = timezone.now() - timedelta(hours=13)
        resultado = em.calcular(filas(), credenciales(), prueba(), permisos(),
                                local(firma={'total': 38, 'desde': desde}), CONSOLAS)
        whatsapp = capacidades(resultado)['whatsapp']
        self.assertEqual((resultado['veredicto'], whatsapp['estado']), (em.NO, em.NO_FUNCIONA))
        self.assertEqual(whatsapp['evidencias'][0]['texto'], '38 avisos con firma incorrecta')
        self.assertEqual(whatsapp['accion']['destino'], 'app_secret')

    def test_sin_credenciales_y_sin_comprobar(self):
        nada = em.calcular({}, credenciales(alguna=False, completas=False), None, permisos(), local(), CONSOLAS)
        self.assertEqual((nada['veredicto'], nada['capacidades'], nada['paso']['accion']['destino']),
                         (em.SIN_CONFIGURAR, [], 'app_id'))
        sin_probar = em.calcular({}, credenciales(), None, {'catalogo': []}, local(aviso=False), CONSOLAS)
        self.assertEqual((sin_probar['veredicto'], sin_probar['fecha']), (em.SIN_DATOS, None))
        self.assertIn('Comprobar todo ahora', sin_probar['texto'])

    def test_comprobacion_vieja_queda_marcada(self):
        vieja = prueba(fecha=datetime.now() - timedelta(days=3))
        resultado = em.calcular(filas(), credenciales(), vieja, permisos(), local(), CONSOLAS)
        self.assertTrue(resultado['vencida'])

    def test_verificacion_sin_token_pide_el_dato_y_comprobar(self):
        con_negocio = credenciales(grupos=[{'campos': [{'nombre': 'business_id', 'guardado': True}]}])
        resultado = em.calcular(filas(verificacion=pmeta.SIN_COMPROBAR), con_negocio, prueba(), permisos(), local(),
                                CONSOLAS)
        un_clic = capacidades(resultado)['un_clic']
        self.assertEqual(un_clic['accion']['destino'], 'system_user_token')
        sin_negocio = em.calcular(filas(verificacion=pmeta.SIN_COMPROBAR), credenciales(), prueba(), permisos(),
                                  local(), CONSOLAS)
        self.assertEqual(capacidades(sin_negocio)['un_clic']['accion']['destino'], 'business_id')
        self.assertIn('pulsa «Comprobar» en «Verificación del negocio aprobada»', un_clic['motivo'])
        self.assertNotIn('casillas', un_clic)
        marcada = filas(verificacion=pmeta.SIN_COMPROBAR, conexion_meta_tramite_verificacion_negocio=json.dumps(
            {'estado': 'aprobado', 'fecha': '2026-10-12'}))
        un_clic = capacidades(em.calcular(marcada, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual(un_clic['estado'], em.PENDIENTE)
        self.assertNotIn('tu', [e['fuente'] for e in un_clic['evidencias']])
        self.assertIn('Verificación del negocio: confirmada a mano antes, sin comprobar.',
                      ' '.join(t for _, t in un_clic['detalle']))
        viejas = filas(live=False, conexion_meta_tramite_app_publicada=json.dumps({'estado': 'aprobado',
                                                                                 'fecha': '2026-10-12'}))
        un_clic = capacidades(em.calcular(viejas, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual(un_clic['estado'], em.PENDIENTE)
        self.assertIn('App publicada: confirmada a mano antes', ' '.join(t for _, t in un_clic['detalle']))

    def test_la_conexion_de_un_cliente_confirma_la_app_publicada(self):
        datos = filas(live=False, conexion_meta_ultimo_un_clic='2026-11-28T10:00:00')
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual(un_clic['estado'], em.LISTO)
        self.assertIn('28/11/2026', un_clic['motivo'])

    def test_con_un_resultado_de_comprobar_la_marca_a_mano_no_se_menciona(self):
        from seguridad import comprobar_pasos as cp
        hoy = datetime.now().isoformat(timespec='seconds')
        pasos = {paso: {'resultado': cp.SIN_COMPROBAR, 'texto': 'Sin red.', 'fecha': hoy}
                 for paso in ('verificacion_negocio', 'app_publicada')}
        marca = json.dumps({'estado': 'aprobado', 'fecha': '2026-10-12'})
        datos = filas(verificacion=pmeta.SIN_COMPROBAR, live=False, conexion_meta_comprobacion_pasos=json.dumps(pasos),
                      conexion_meta_tramite_verificacion_negocio=marca, conexion_meta_tramite_app_publicada=marca)
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        detalle = ' '.join(t for _, t in un_clic['detalle'])
        self.assertEqual(un_clic['estado'], em.PENDIENTE)
        self.assertNotIn('a mano', detalle)
        self.assertIn('Verificación del negocio: Meta no la dejó leer en el último «Comprobar».', detalle)
        self.assertIn('App publicada: el último «Comprobar» no pudo deducirlo.', detalle)

    def test_comprobar_reemplaza_las_casillas_de_un_clic(self):
        from seguridad import comprobar_pasos as cp
        hoy = datetime.now().isoformat(timespec='seconds')
        pasos = {'verificacion_negocio': {'resultado': cp.COMPROBADO, 'texto': 'ok', 'fecha': hoy},
                 'app_publicada': {'resultado': cp.COMPROBADO, 'texto': 'ok', 'fecha': hoy}}
        datos = filas(verificacion=pmeta.SIN_COMPROBAR, live=False,
                      conexion_meta_comprobacion_pasos=json.dumps(pasos))
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual(un_clic['estado'], em.LISTO)
        self.assertIn('conectó una cuenta alguien sin rol en la app', [e['texto'] for e in un_clic['evidencias']])
        self.assertNotIn('tu', [e['fuente'] for e in un_clic['evidencias']])
        pasos['verificacion_negocio']['resultado'] = cp.NO_LISTO
        pasos['app_publicada']['resultado'] = cp.SIN_COMPROBAR
        datos = filas(verificacion=pmeta.SIN_COMPROBAR, live=False,
                      conexion_meta_comprobacion_pasos=json.dumps(pasos))
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual((un_clic['estado'], un_clic['motivo']),
                         (em.PENDIENTE, 'Meta todavía no verificó el negocio dueño de la app.'))
        pasos['verificacion_negocio']['resultado'] = cp.COMPROBADO
        datos = filas(live=False, conexion_meta_comprobacion_pasos=json.dumps(pasos))
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertEqual(un_clic['estado'], em.PENDIENTE)
        self.assertIn('pulsa «Comprobar» en «App en modo Live», abajo', un_clic['motivo'])
        mas_nueva = {em.LLAVE: json.dumps({'tech_provider': {'verificacion': pmeta.VERIFICADO}, 'config_whatsapp':
                                           'reconocido', 'fecha': (datetime.now() + timedelta(minutes=1)).isoformat()})}
        datos = {**datos, **mas_nueva}
        un_clic = capacidades(em.calcular(datos, credenciales(), prueba(), permisos(), local(), CONSOLAS))['un_clic']
        self.assertIn(('ok', 'Meta dice que el negocio está verificado.'), un_clic['detalle'])

    def test_un_clic_listo_salvo_el_interruptor(self):
        un_clic = capacidades(em.calcular(filas(), credenciales(tech_provider=False), prueba(), permisos(), local(),
                                          CONSOLAS))['un_clic']
        self.assertEqual((un_clic['estado'], un_clic['accion']['destino'], un_clic['accion']['texto']),
                         (em.PENDIENTE, 'es_tech_provider', 'Encender la conexión de un clic'))

    def test_el_silencio_de_meta_no_es_una_falla(self):
        resultado = em.calcular(filas(), credenciales(), prueba(), permisos(), local({'meta': 2}, aviso=False), CONSOLAS)
        whatsapp = capacidades(resultado)['whatsapp']
        self.assertEqual((whatsapp['estado'], whatsapp['accion'], resultado['veredicto']), (em.LISTO, None, em.SI))
        self.assertIn({'fuente': 'sistema', 'texto': 'sin avisos de Meta en 30 días', 'tono': 'espera', 'momento': None,
                       'codigo': ''}, whatsapp['evidencias'])
        viejo = local({'meta': 2})
        viejo['avisos']['whatsapp'] = timezone.now() - timedelta(hours=50)
        whatsapp = capacidades(em.calcular(filas(), credenciales(), prueba(), permisos(), viejo, CONSOLAS))['whatsapp']
        self.assertEqual(whatsapp['estado'], em.LISTO)
        self.assertIn('sin avisos de Meta en 50 h', [e['texto'] for e in whatsapp['evidencias']])

    def test_webhook_de_whatsapp_sin_registrar(self):
        resultado = em.calcular(filas(), credenciales(), prueba(webhooks=('falta', 'ok', 'ok')), permisos(), local(),
                                CONSOLAS)
        whatsapp = capacidades(resultado)['whatsapp']
        self.assertEqual((resultado['veredicto'], whatsapp['accion']['tipo'], whatsapp['accion']['destino']),
                         (em.NO, 'sub', 'datos'))
        self.assertEqual(whatsapp['causa'], em.CAUSA_WEBHOOK)
        self.assertEqual(capacidades(resultado)['paginas']['estado'], em.LISTO)
        self.assertEqual(capacidades(resultado)['instagram']['estado'], em.LISTO)

    def test_textos_sin_jerga_ni_voseo(self):
        resultado = em.calcular(filas(live=False), credenciales(config_paginas=False, tech_provider=False), prueba(),
                                permisos(sin_aprobar=TODOS), local({'meta': 2}), CONSOLAS)
        textos = [resultado['titulo'], resultado['texto'], resultado['luego'] or ''] + [
            t for c in resultado['capacidades'] for t in (c['nombre'], c['ayuda'], c['motivo'])]
        for texto in textos:
            self.assertNotRegex(texto.lower(), r'alta manual|tech provider|acceso avanzado|trámite')
            self.assertIsNone(re.search(r'\b(vos|pegá|tenés|podés|pulsá)\b', texto), texto)


def respuesta(estado, cuerpo):
    return SimpleNamespace(status_code=estado, json=lambda: cuerpo)


class ComprobarTodoTest(base.SinBase):
    def setUp(self):
        super().setUp()
        self.fila_meta.business_id = '998877665544332'
        self.fila_meta.system_user_token = TOKEN_SISTEMA
        self.parchear(mock.patch.object(pmeta, 'cuentas_a_probar', side_effect=lambda maximo: [
            {'tipo': tipo, 'nombre': f'Cuenta {tipo}', 'propia': True, 'token': f'token-{tipo}-de-prueba-000',
             'publicitaria': False} for tipo in ('whatsapp', 'facebook', 'instagram')][:3 * maximo]))
        self.get.side_effect = self.graph
        self.verificacion = 'verified'
        self.parchear(mock.patch.object(em, 'transaction', base.SIN_TRANSACCION))

    def graph(self, url, params=None, **opciones):
        self.assertIs(opciones.get('allow_redirects'), False)
        self.assertLessEqual(sum(opciones['timeout']), 10)
        if url.endswith('/subscriptions'):
            return respuesta(200, {'data': [{'object': o, 'callback_url': base.BASE + r, 'active': True}
                                            for o, _n, r, *_x in cx.SUSCRIPCIONES_META]})
        if url.endswith('/permissions') and '/me/' not in url:
            return respuesta(200, {'data': [{'permission': n, 'status': 'live'} for n in TODOS]})
        if url.endswith('/debug_token'):
            return respuesta(200, {'data': {'is_valid': True, 'scopes': list(TODOS)}})
        if url.endswith('/me/permissions'):
            return respuesta(200, {'data': []})
        if url.endswith('/998877665544332'):
            self.assertEqual(params['access_token'], TOKEN_SISTEMA)
            return respuesta(200, {'verification_status': self.verificacion, 'error': {'message': TEXTO_CRUDO}})
        if url.endswith('/whatsapp_business_solution_configurations'):
            return respuesta(200, {'data': [{'id': self.fila_meta.config_id}]})
        return respuesta(400, {'error': {'code': 100, 'message': TEXTO_CRUDO}})

    def test_lee_todo_con_pocas_llamadas_y_sin_guardar_secretos(self):
        resultado = em.comprobar_todo()
        self.assertEqual(resultado['resultado'], 'si')
        self.assertLessEqual(self.get.call_count, 13)
        urls = [c[0][0] for c in self.get.call_args_list]
        self.assertEqual(sum(u.endswith('/1029384756102938/permissions') for u in urls), 1, urls)
        self.assertTrue(all(c[0][0].startswith('https://graph.facebook.com/') for c in self.get.call_args_list))
        guardado = json.loads(self.filas[em.LLAVE])
        self.assertEqual(guardado['tech_provider'], {
            'estado': pmeta.LISTO_TECH, 'verificacion': pmeta.VERIFICADO,
            'permisos': {n: pmeta.APROBADO for n in pmeta.PERMISOS_TECH_PROVIDER}})
        self.assertEqual(guardado['config_whatsapp'], 'reconocido')
        todo = json.dumps(self.filas)
        for secreto in (base.SECRETO_META, TOKEN_SISTEMA, TEXTO_CRUDO, 'token-whatsapp-de-prueba-000'):
            self.assertNotIn(secreto, todo)
        self.assertEqual(len(json.loads(self.filas[pmeta.LLAVE])['cuentas']), 3)

    def test_ninguna_llamada_a_meta_dentro_de_la_transaccion(self):
        llamadas_dentro = []
        abierta = {'si': False}
        original = self.get.side_effect

        @contextmanager
        def atomic(*_a, **_k):
            abierta['si'] = True
            try:
                yield
            finally:
                abierta['si'] = False

        def graph(url, *a, **k):
            llamadas_dentro.append(abierta['si'])
            return original(url, *a, **k)

        self.get.side_effect = graph
        guardar = mock.Mock(side_effect=lambda *a: self.assertTrue(abierta['si']))
        with mock.patch.object(em, 'transaction', SimpleNamespace(atomic=atomic)), \
                mock.patch.object(cx, 'guardar_prueba', guardar):
            em.comprobar_todo()
        self.assertTrue(llamadas_dentro)
        self.assertFalse(any(llamadas_dentro))
        guardar.assert_called_once()

    def test_el_tiempo_total_queda_acotado(self):
        soltar = threading.Event()
        self.addCleanup(soltar.set)
        original = self.get.side_effect

        def lenta(url, *a, **k):
            if not url.endswith('/subscriptions'):
                soltar.wait(5)
            return original(url, *a, **k)

        self.get.side_effect = lenta
        with mock.patch.object(em, 'LIMITE_SEG', 0.5):
            inicio = time.monotonic()
            resultado = em.comprobar_todo()
            transcurrido = time.monotonic() - inicio
        self.assertLess(transcurrido, 1.5)
        self.assertEqual(resultado['resultado'], 'si')
        guardado = json.loads(self.filas[em.LLAVE])
        self.assertEqual(guardado['tech_provider']['verificacion'], pmeta.SIN_COMPROBAR)
        self.assertEqual(guardado['config_whatsapp'], 'sin_comprobar')
        cuentas = json.loads(self.filas[pmeta.LLAVE])['cuentas']
        self.assertTrue(cuentas and all(c['motivo'] == pmeta.SIN_RESPUESTA for c in cuentas))

    def test_si_meta_no_acepta_la_app_conserva_la_comprobacion_anterior(self):
        anterior = json.dumps({'fecha': '2026-12-01T10:00:00', 'config_whatsapp': 'reconocido', 'tech_provider': {
            'estado': pmeta.LISTO_TECH, 'verificacion': pmeta.VERIFICADO,
            'permisos': {n: pmeta.APROBADO for n in pmeta.PERMISOS_TECH_PROVIDER}}})
        for falla in (lambda url, **o: respuesta(400, {'error': {'code': 190, 'message': TEXTO_CRUDO}}),
                      mock.Mock(side_effect=base.requests.Timeout())):
            self.filas[em.LLAVE] = anterior
            self.get.side_effect = falla
            resultado = em.comprobar_todo()
            self.assertIn(resultado['resultado'], ('no', 'sin_comprobar'))
            self.assertEqual(self.filas[em.LLAVE], anterior)
            self.assertIn('conexion_meta_prueba', self.filas)

    def test_un_estado_desconocido_pide_comprobar(self):
        self.verificacion = 'algo_nuevo_de_meta'
        em.comprobar_todo()
        self.assertEqual(json.loads(self.filas[em.LLAVE])['tech_provider']['verificacion'], pmeta.SIN_COMPROBAR)
        red = cx.red_para_pantalla('meta')
        un_clic = capacidades(red['estado_meta'])['un_clic']
        self.assertIn('Verificación del negocio: sin leer. Pulsa «Comprobar»', ' '.join(t for _, t in un_clic['detalle']))
        self.assertEqual([t['paso'] for t in red['tramites_meta'] if t['comprobable']],
                         ['urls_registradas', 'verificacion_negocio', 'acceso_avanzado', 'app_publicada'])

    def test_sin_token_no_pregunta_la_verificacion(self):
        self.fila_meta.system_user_token = ''
        em.comprobar_todo()
        self.assertEqual(json.loads(self.filas[em.LLAVE])['tech_provider']['verificacion'], pmeta.SIN_COMPROBAR)
        self.assertFalse(any(c[0][0].endswith('/998877665544332') for c in self.get.call_args_list))

    def test_si_meta_rechaza_la_app_no_sigue_preguntando(self):
        self.get.side_effect = lambda url, **o: respuesta(400, {'error': {'code': 190, 'message': TEXTO_CRUDO}})
        resultado = em.comprobar_todo()
        self.assertEqual((resultado['resultado'], self.get.call_count), ('no', 1))
        self.assertNotIn(TEXTO_CRUDO, json.dumps(self.filas))
        red = cx.red_para_pantalla('meta')
        self.assertEqual((red['estado'], red['estado_texto']), (cx.NO_FUNCIONA, 'No funciona'))
        self.assertEqual(red['estado_meta']['titulo'], 'No: Meta rechaza la app de MensajerIA')


class VistaTest(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(cx, 'estado_baileys', return_value={}))
        self.comprobar = self.parchear(mock.patch.object(em, 'comprobar_todo', return_value={'resultado': 'si'}))
        self.freno = self.parchear(mock.patch.object(em, 'freno', return_value=True))

    def test_abrir_la_pestana_no_llama_a_meta(self):
        respuesta = base.vista.conexiones_view(self.peticion(datos={'red': 'meta'}))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse([c for c in self.get.call_args_list if 'facebook.com' in str(c)])
        red = next(r for r in self.contexto()['redes'] if r['clave'] == 'meta')
        self.assertTrue(red['estado_meta']['capacidades'])

    def test_las_pestanas_retiradas_llevan_a_estado(self):
        for sub in ('tramites', 'prueba'):
            respuesta = base.vista.conexiones_view(self.peticion(datos={'red': 'meta', 'sub': sub}))
            self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/seguridad/conexiones/?red=meta'))
        otra = base.vista.conexiones_view(self.peticion(datos={'red': 'tiktok', 'sub': 'tramites'}))
        self.assertEqual(otra.status_code, 200)

    def test_comprobar_todo_repinta_y_respeta_el_cupo_y_el_freno(self):
        respuesta, cuerpo = self.responder({'action': 'comprobar_meta', 'red': 'meta'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertIn('data-cx-capacidad="whatsapp"', cuerpo['panel'])
        self.assertIn('comprobó todo con Meta', self.log.call_args[0][0])
        self.cupo.assert_called_with(f'conexiones:prueba:1:{em.CUPO}', ttl=base.vista.VENTANA_PRUEBAS_SEG)
        self.cupo.return_value = base.vista.PRUEBAS_POR_VENTANA + 1
        respuesta, cuerpo = self.responder({'action': 'comprobar_meta', 'red': 'meta'})
        self.assertEqual(respuesta.status_code, 429)
        self.cupo.return_value = 1
        self.freno.return_value = False
        gastado = self.cupo.call_count
        respuesta, cuerpo = self.responder({'action': 'comprobar_meta', 'red': 'meta'})
        self.assertEqual((respuesta.status_code, self.comprobar.call_count), (429, 1))
        self.assertIn('Acabas de comprobar', cuerpo['message'])
        self.assertEqual(self.cupo.call_count, gastado)

    def test_comprobar_solo_en_meta(self):
        respuesta, _cuerpo = self.responder({'action': 'comprobar_meta', 'red': 'tiktok'})
        self.assertEqual(respuesta.status_code, 400)
        self.comprobar.assert_not_called()

    def test_las_casillas_ya_no_guardan(self):
        ayer = (date.today() - timedelta(days=1)).isoformat()
        self.filas['conexion_meta_tramite_verificacion_negocio'] = base.tramite(cx.PENDIENTE, nota='Caso 1845')
        antes = dict(self.filas)
        for tramite in ('app_publicada', 'verificacion_negocio'):
            respuesta = base.vista.conexiones_view(self.peticion('post', {
                'action': 'guardar_tramite', 'red': 'meta', 'tramite': tramite, 'estado': ['pendiente', 'aprobado'],
                'fecha': ayer}, ajax=True))
            cuerpo = json.loads(respuesta.content)
            self.assertEqual(respuesta.status_code, 400, cuerpo)
            self.assertIn('Comprobar', cuerpo['campos']['tramite'])
        self.assertEqual(self.filas, antes)

    def test_comprobar_todo_no_corre_dentro_de_la_transaccion_de_la_vista(self):
        dentro = []
        abierta = {'si': False}

        @contextmanager
        def atomic(*_a, **_k):
            abierta['si'] = True
            try:
                yield
            finally:
                abierta['si'] = False

        self.comprobar.side_effect = lambda: dentro.append(abierta['si']) or {'resultado': 'si'}
        with mock.patch.object(base.vista, 'transaction', SimpleNamespace(atomic=atomic)):
            respuesta, _cuerpo = self.responder({'action': 'comprobar_meta', 'red': 'meta'})
        self.assertEqual((respuesta.status_code, dentro), (200, [False]))
        self.assertTrue(getattr(base.vista.conexiones_view, '_non_atomic_requests', None))


class PlantillaTest(SimpleTestCase):
    def pintar(self, resultado, completas=True):
        red = {'clave': 'meta', 'nombre': 'Meta', 'icono': 'fab fa-meta', 'estado_meta': resultado,
               'credenciales': {'completas': completas}}
        return render_to_string('seguridad/conexiones/_estado_meta.html',
                                {'em': resultado, 'red': red, 'ruta': cx.URL_PANTALLA, 'hoy': '2026-12-02'})

    def test_caso_casi_con_un_boton_por_fila_y_evidencia(self):
        resultado = em.calcular(filas(live=False), credenciales(config_paginas=False, tech_provider=False), prueba(),
                                permisos(sin_aprobar=em.PERMISOS['un_clic']), local({'meta': 2}), CONSOLAS)
        html = self.pintar(resultado)
        self.assertIn('Casi listo para funcionar con Meta', html)
        self.assertIn('<b>Siguiente paso:</b>', html)
        self.assertIn('<button type="button" class="btn btn-primary" data-cx-editar="config_paginas">', html)
        self.assertIn('<button type="button" class="btn btn-light" data-cx-editar="config_paginas">', html)
        self.assertIn('<span class="cx-ev-fuente">Meta dice:</span><span><code>whatsapp_business_management</code> '
                      'sin aprobar</span>', html)
        self.assertIn('MensajerIA vio:', html)
        self.assertRegex(html, r'<span class="cx-ev-cuando">· hace \d')
        self.assertNotIn('name="tramite"', html)
        self.assertNotIn('guardar_tramite', html)
        self.assertIn('name="action" value="comprobar_meta"', html)
        self.assertIn('Comprobar todo ahora', html)
        for etiqueta in re.findall(r'<a [^>]*target="_blank"[^>]*>', html):
            self.assertIn('rel="noopener noreferrer"', etiqueta)
            self.assertIn('href="https://developers.facebook.com/', etiqueta)
        for fila in html.split('<li class="cx-cap"')[1:]:
            self.assertLessEqual(len(re.findall(r'class="btn btn-(primary|light)"', fila.split('</li>\n')[0])), 3)
        self.assertNotRegex(html, r'btn-outline|style=|alta manual|Tech Provider|acceso avanzado')

    def test_sin_credenciales_el_boton_de_comprobar_queda_deshabilitado(self):
        resultado = em.calcular({}, credenciales(alguna=False, completas=False), None, permisos(), local(), CONSOLAS)
        html = self.pintar(resultado, completas=False)
        self.assertIn('Meta todavía no está configurada', html)
        self.assertRegex(html, r'<button type="submit" class="btn btn-primary" disabled>')
        self.assertNotIn('data-cx-capacidad', html)

    def test_sin_calculo_avisa(self):
        self.assertIn('No se pudo calcular el estado de Meta', self.pintar(None))

    def test_reglas_de_estaticos_y_plantillas(self):
        for nombre in ('_estado_meta.html', '_accion_meta.html'):
            texto = (BASE / 'templates/seguridad/conexiones' / nombre).read_text(encoding='utf-8')
            self.assertNotRegex(texto, r'\{#|<!--|<style|style=|\|safe|btn-outline')
        css = (BASE / 'static/css/seguridad/estado_meta.css').read_text(encoding='utf-8')
        self.assertNotIn('/*', css)
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,8}\b|rgba?\(')
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertIn('[data-cx-editar]', js)
        self.assertIn("parametros.get('editar')", js)
        panel = (BASE / 'templates/seguridad/conexiones/panel.html').read_text(encoding='utf-8')
        self.assertIn('/static/css/seguridad/estado_meta.css?v1.1"', panel)

    def test_los_campos_que_se_editan_existen_en_el_formulario(self):
        from seguridad.forms import CredencialMetaAppForm
        campos = set(CredencialMetaAppForm.base_fields) | {'config_paginas', 'config_anuncios'}
        codigo = (BASE / 'seguridad/estado_meta.py').read_text(encoding='utf-8')
        destinos = set(re.findall(r"'editar',\s+'([a-z_]+)'(?:\)|, primaria)", codigo))
        self.assertIn('es_tech_provider', destinos)
        self.assertTrue(destinos)
        self.assertLessEqual(destinos, campos)


class ConsolasTest(SimpleTestCase):
    def test_usa_los_enlaces_de_credenciales(self):
        consolas = em.consolas_meta('1029384756102938', '998877665544332')
        self.assertEqual(consolas['acceso_avanzado']['url'], cx.URL_PERMISOS_APP.format(app_id='1029384756102938'))
        self.assertEqual(consolas['verificacion_negocio']['url'],
                         cx.URL_VERIFICACION_NEGOCIO.format(business_id='998877665544332'))
        sin_negocio = em.consolas_meta('1029384756102938', '')
        self.assertTrue(sin_negocio['verificacion_negocio']['url'].startswith('https://developers.facebook.com/'))
        self.assertEqual(em.consolas_meta('', '')['acceso_avanzado']['url'][:30], 'https://developers.facebook.co')


class PuestaEnMarchaMetaTest(SimpleTestCase):
    def fila(self, clave, resultado):
        definicion = next(d for d in pm.REDES if d[0] == clave)
        return pm.capacidad_red(definicion, {'estado_meta': resultado}, None)

    def test_el_webhook_de_whatsapp_no_tumba_facebook_ni_instagram(self):
        resultado = em.calcular(filas(), credenciales(), prueba(webhooks=('falta', 'ok', 'ok')), permisos(), local(),
                                CONSOLAS)
        self.assertEqual(self.fila('whatsapp_api', resultado)['estado'], pm.FALTA)
        self.assertEqual(self.fila('facebook', resultado)['estado'], pm.LISTA)
        self.assertEqual(self.fila('instagram', resultado)['estado'], pm.LISTA)

    def test_las_fallas_de_toda_la_app_si(self):
        casos = {
            'firma': em.calcular(filas(), credenciales(), prueba(), permisos(),
                                 local(firma={'total': 3, 'desde': timezone.now()}), CONSOLAS),
            'rechazada': em.calcular(filas(), credenciales(), prueba(ok=False, primero='falta'), permisos(), local(),
                                     CONSOLAS),
            'credenciales': em.calcular(filas(), credenciales(completas=False), prueba(), permisos(), local(), CONSOLAS),
        }
        for causa, resultado in casos.items():
            for clave in ('facebook', 'instagram'):
                fila = self.fila(clave, resultado)
                self.assertEqual(fila['estado'], pm.FALTA, (causa, clave))
                self.assertEqual(fila['falta'], capacidades(resultado)['whatsapp']['motivo'], (causa, clave))


class LoginMetaTest(SimpleTestCase):
    def aceptar(self, filas_guardadas, usuario):
        datos = {'desde': 'facebook', 'paginas': [{'id': '1234567', 'nombre': 'Café', 'instagram': None, 'token': 't'}]}
        request = RequestFactory().post('/facebook/oauth/elegir/', {'pagina': ['1234567']})
        request.user, request.session = usuario, {}
        with mock.patch.object(vlm.lm, 'pendiente', return_value=datos), \
                mock.patch.object(vlm.lm, 'aplicar_paginas', return_value=filas_guardadas), \
                mock.patch.object(vlm, 'marcar_conexion') as marcar:
            respuesta = vlm._aceptar(request, datos, None)
        self.assertEqual(respuesta.status_code, 302)
        return marcar

    def test_marca_la_app_publicada_solo_si_se_guardo_algo(self):
        cliente = SimpleNamespace(is_authenticated=True)
        self.aceptar([{'nombre': 'Café', 'estado': 'rechazada'}], cliente).assert_not_called()
        self.aceptar([{'nombre': 'Café', 'estado': 'conectada'}], cliente).assert_called_once_with('login', cliente)
        self.assertNotIn('marcar_conexion', inspect.getsource(vlm._callback))


class MarcarConexionTest(SimpleTestCase):
    def test_solo_marca_conexiones_de_clientes(self):
        cliente = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=False, _fc_admin_plataforma=False)
        administrador = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        with mock.patch.object(cx, '_guardar_fila') as guardar, \
                mock.patch.object(em, 'transaction', base.SIN_TRANSACCION):
            em.marcar_conexion('un_clic', administrador)
            em.marcar_conexion('login', SimpleNamespace(is_authenticated=False))
            guardar.assert_not_called()
            em.marcar_conexion('un_clic', cliente)
            em.marcar_conexion('otra', cliente)
        self.assertEqual(guardar.call_count, 1)
        self.assertEqual(guardar.call_args[0][0], em.LLAVE_UN_CLIC)
        with mock.patch.object(cx, '_guardar_fila', side_effect=RuntimeError('base caída')), \
                mock.patch.object(em, 'transaction', base.SIN_TRANSACCION):
            em.marcar_conexion('login', cliente)


class EvidenciaLocalTest(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.delete(em.CACHE_EVIDENCIA)
        self.addCleanup(cache.delete, em.CACHE_EVIDENCIA)

    def evento(self, tipo, firma=True, hace=timedelta(minutes=3)):
        from whatsapp.models import EventoMetaRecibido
        evento = EventoMetaRecibido.objects.create(tipo_evento=tipo, payload_json={}, firma_valida=firma)
        EventoMetaRecibido.objects.filter(pk=evento.pk).update(recibido_en=timezone.now() - hace)

    def test_ultimos_avisos_por_canal_y_firma_incorrecta(self):
        self.evento('messages', hace=timedelta(hours=2))
        self.evento('messenger:page', hace=timedelta(hours=3))
        self.evento('instagram:instagram', hace=timedelta(days=40))
        self.evento('tiktok:message', firma=False, hace=timedelta(minutes=1))
        with mock.patch.object(cx, 'cuentas_activas_meta', return_value={'meta': 2}):
            datos = em.evidencia_local()
        ahora = timezone.now()
        self.assertAlmostEqual((ahora - datos['avisos']['whatsapp']).total_seconds(), 7200, delta=60)
        self.assertAlmostEqual((ahora - datos['avisos']['messenger']).total_seconds(), 10800, delta=60)
        self.assertIsNone(datos['avisos']['instagram'])
        self.assertIsNone(datos['firma_mala'])
        self.assertEqual((datos['activas'], datos['leido']), ({'meta': 2}, True))
        for minutos in (30, 20, 10):
            self.evento('messages', firma=False, hace=timedelta(minutes=minutos))
        from django.core.cache import cache
        cache.delete(em.CACHE_EVIDENCIA)
        with mock.patch.object(cx, 'cuentas_activas_meta', return_value={}):
            datos = em.evidencia_local()
        self.assertEqual(datos['firma_mala']['total'], 3)
        self.assertAlmostEqual((ahora - datos['firma_mala']['desde']).total_seconds(), 1800, delta=60)

    def test_pocas_consultas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with mock.patch.object(cx, 'cuentas_activas_meta', return_value={}), \
                CaptureQueriesContext(connection) as consultas:
            em.evidencia_local()
        reales = [q for q in consultas.captured_queries if not q['sql'].startswith(('SAVEPOINT', 'RELEASE'))]
        self.assertEqual(len(reales), 2)

    def test_queda_en_la_cache_un_minuto(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with mock.patch.object(cx, 'cuentas_activas_meta', return_value={'meta': 1}) as contar:
            primera = em.evidencia_local()
            with CaptureQueriesContext(connection) as consultas:
                segunda = em.evidencia_local()
        self.assertEqual(consultas.captured_queries, [])
        self.assertEqual((primera['activas'], segunda['activas'], contar.call_count), ({'meta': 1}, {'meta': 1}, 1))
        self.assertEqual(em.CACHE_SEG, 60)
