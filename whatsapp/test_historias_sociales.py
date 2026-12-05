"""Pruebas de las historias de Instagram y Facebook (`whatsapp/historias_sociales.py`, `cron_jobs/capturar_historias.py`,
la pestaña Historias y la migración 0074) con la base en memoria y Graph simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_historias_sociales
"""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from meta.instagram import InstagramService, MessengerService
from whatsapp import historias_sociales as hs
from whatsapp import publicaciones_unificadas as pub
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def iso(horas_atras):
    return (timezone.now() - timedelta(hours=horas_atras)).strftime('%Y-%m-%dT%H:%M:%S+0000')


def historia(id_, horas=2, tipo='IMAGE', **extra):
    return {'id': id_, 'media_type': tipo, 'media_url': f'https://cdn.ejemplo.com/{id_}.jpg',
            'thumbnail_url': f'https://cdn.ejemplo.com/{id_}_t.jpg', 'permalink': f'https://www.instagram.com/stories/x/{id_}/',
            'timestamp': iso(horas), **extra}


class ServicioFalso:
    def __init__(self, historias=None, error=None, lanza=False):
        self.historias, self.error, self.lanza, self.llamadas = historias or [], error, lanza, 0

    def listar_historias(self, session_id, limite=50, limite_miniaturas=0, plazo=None):
        self.llamadas += 1
        self.plazo, self.miniaturas = plazo, limite_miniaturas
        if self.lanza:
            raise RuntimeError('SECRETO-TOKEN')
        if self.error:
            return {'success': False, 'error': self.error, 'historias': []}
        return {'success': True, 'historias': self.historias}


class GraphTest(SimpleTestCase):
    def config(self, **datos):
        return SimpleNamespace(access_token='token', ig_user_id='ig9', page_id='pg9', **datos)

    def test_instagram_pide_stories_con_timeout_corto(self):
        servicio = InstagramService()
        servicio._config = lambda _s: self.config()
        llamadas = []

        def graph(self_, metodo, path, config, **kwargs):
            llamadas.append((path, kwargs['timeout'], kwargs['params']['fields']))
            return {'success': True, 'status': 200, 'data': {'data': [historia('h1')]}, 'error': None}

        with mock.patch.object(InstagramService, '_graph_request', autospec=True, side_effect=graph):
            respuesta = servicio.listar_historias('s')
        self.assertEqual(llamadas[0][0], 'ig9/stories')
        self.assertLessEqual(llamadas[0][1], 10)
        self.assertIn('permalink', llamadas[0][2])
        self.assertEqual([h['id'] for h in respuesta['historias']], ['h1'])

    def test_facebook_normaliza_las_stories_de_la_pagina_y_salta_las_archivadas(self):
        servicio = MessengerService()
        servicio._config = lambda _s: self.config()

        def graph(self_, metodo, path, config, **kwargs):
            if path == 'pg9/stories':
                filas = [{'post_id': 'p1', 'status': 'PUBLISHED', 'creation_time': iso(1), 'media_type': 'video', 'media_id': 'm1',
                          'url': 'https://www.facebook.com/stories/1'},
                         {'post_id': 'p2', 'status': 'ARCHIVED', 'creation_time': iso(30), 'media_type': 'photo', 'media_id': 'm2', 'url': ''}]
                return {'success': True, 'status': 200, 'data': {'data': filas}, 'error': None}
            return {'success': True, 'status': 200, 'data': {'picture': 'https://cdn.ejemplo.com/m1.jpg'}, 'error': None}

        with mock.patch.object(MessengerService, '_graph_request', autospec=True, side_effect=graph):
            respuesta = servicio.listar_historias('s')
        self.assertEqual([(h['id'], h['media_type'], h['thumbnail_url']) for h in respuesta['historias']],
                         [('p1', 'VIDEO', 'https://cdn.ejemplo.com/m1.jpg')])

    def test_un_error_de_graph_no_lanza(self):
        servicio = InstagramService()
        servicio._config = lambda _s: self.config()
        with mock.patch.object(InstagramService, '_graph_request', autospec=True,
                               return_value={'success': False, 'data': {}, 'error': {'code': 10}}):
            self.assertEqual(servicio.listar_historias('s'), {'success': False, 'error': {'code': 10}, 'historias': []})


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)

        def sesion(proveedor, dueno, nombre, **extra):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor,
                                                 usuario=dueno, estado='conectado', **extra)

        self.ig, self.fb = sesion('instagram', self.yo, 'Marca'), sesion('messenger', self.yo, 'Pagina')
        self.ig_ajena = sesion('instagram', self.otro, 'Ajena')
        self.pausada = sesion('instagram', self.yo, 'Pausada', activo=False)
        self.sin_config = sesion('instagram', self.yo, 'SinConfig')
        for s, ig_id in ((self.ig, 'ig1'), (self.ig_ajena, 'ig2'), (self.pausada, 'ig3')):
            ConfigInstagram.objects.create(sesion=s, ig_user_id=ig_id, access_token='t', username=f'u{ig_id}')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='pg1', access_token='t', page_name='Pagina')
        mock.patch.object(pub, 'publicaciones_en_vivo',
                          side_effect=lambda cuentas, actualizar=False: {c.pk: {'publicaciones': []} for c in cuentas}).start()

    def test_capturar_guarda_es_idempotente_y_actualiza(self):
        from whatsapp.models import HistoriaSocial
        servicio = ServicioFalso([historia('h1'), historia('h2', tipo='VIDEO')])
        resumen = hs.capturar_todas([self.ig], {'instagram': servicio})
        self.assertEqual((resumen['creadas'], resumen['actualizadas'], resumen['errores']), (2, 0, []))
        resumen = hs.capturar_todas([self.ig], {'instagram': servicio})
        self.assertEqual((resumen['creadas'], resumen['actualizadas']), (0, 2))
        self.assertEqual(HistoriaSocial.objects.count(), 2)
        h2 = HistoriaSocial.objects.get(id_externo='h2')
        self.assertEqual((h2.tipo, h2.red, h2.imagen_url), ('VIDEO', 'instagram', 'https://cdn.ejemplo.com/h2_t.jpg'))
        self.assertEqual(h2.fecha_vencimiento - h2.fecha_publicacion, timedelta(hours=24))
        servicio.historias = [historia('h1', permalink='https://www.instagram.com/stories/nuevo/h1/')]
        hs.capturar_todas([self.ig], {'instagram': servicio})
        self.assertEqual(HistoriaSocial.objects.get(id_externo='h1').permalink, 'https://www.instagram.com/stories/nuevo/h1/')
        self.assertEqual(HistoriaSocial.objects.count(), 2)

    def test_un_fallo_no_corta_a_las_demas_y_el_log_no_lleva_secretos(self):
        from whatsapp.models import HistoriaSocial
        malo = ServicioFalso(lanza=True)
        bueno = ServicioFalso([historia('f1')])
        with self.assertLogs('whatsapp.historias_sociales', level='WARNING') as registro:
            resumen = hs.capturar_todas([self.ig, self.fb], {'instagram': malo, 'facebook': bueno})
        self.assertEqual((resumen['creadas'], [pk for pk, _c in resumen['errores']]), (1, [self.ig.pk]))
        self.assertNotIn('SECRETO', ' '.join(registro.output))
        self.assertEqual(HistoriaSocial.objects.get().red, 'facebook')
        with self.assertLogs('whatsapp.historias_sociales', level='WARNING'):
            resumen = hs.capturar_todas([self.ig], {'instagram': ServicioFalso(error={'code': 10, 'message': 'SECRETO'})})
        self.assertEqual(resumen['errores'], [(self.ig.pk, 'Graph código 10')])

    def test_solo_cuentas_activas_con_configuracion(self):
        pks = {c.pk for c in hs.cuentas_a_capturar()}
        self.assertEqual(pks, {self.ig.pk, self.fb.pk, self.ig_ajena.pk, self.sin_config.pk})
        resumen = hs.capturar_todas(hs.cuentas_a_capturar(), {'instagram': ServicioFalso(), 'facebook': ServicioFalso()})
        self.assertEqual(resumen['cuentas'], 3)

    def test_historias_sin_id_ni_fecha_valida_se_saltan(self):
        self.assertIsNone(hs.guardar_historia(self.ig, 'instagram', {'id': '', 'timestamp': iso(1)}))
        self.assertIsNone(hs.guardar_historia(self.ig, 'instagram', {'id': 'x', 'timestamp': 'basura'}))
        self.assertEqual(hs.guardar_historia(self.ig, 'instagram', {'id': 'y', 'timestamp': iso(1), 'media_url': 'http://inseguro'}), 'creada')

    def test_la_pestana_lee_de_la_tabla_marca_vigentes_y_vencidas_y_respeta_el_alcance(self):
        hs.capturar_todas([self.ig], {'instagram': ServicioFalso([historia('nueva', horas=2), historia('vieja', horas=30)])})
        hs.capturar_todas([self.ig_ajena], {'instagram': ServicioFalso([historia('a1'), historia('a2')])})
        mias = pub.listado(self.yo, None, [self.ig], 'historias')
        self.assertEqual({p['id']: p['vigente'] for p in mias['publicaciones']}, {'nueva': True, 'vieja': False})
        self.assertEqual(mias['totales']['historias'], 2)
        self.assertTrue(all(p['segmento'] == 'historias' for p in mias['publicaciones']))
        self.assertEqual([c for c in (mias['errores'])], [])
        ajena = pub.listado(self.otro, None, [self.ig_ajena], 'historias')
        self.assertEqual(len(ajena['publicaciones']), 2)
        self.assertEqual(pub.listado(self.otro, None, [], 'historias')['publicaciones'], [])
        solo_fb = pub.listado(self.yo, None, [self.fb], 'historias')
        self.assertEqual(solo_fb['publicaciones'], [])

    def test_pintar_la_pestana_no_llama_a_graph(self):
        hs.capturar_todas([self.ig], {'instagram': ServicioFalso([historia('h1')])})
        with mock.patch.object(InstagramService, '_graph_request') as graph:
            resultado = pub.listado(self.yo, None, [self.ig], 'historias')
        self.assertEqual(len(resultado['publicaciones']), 1)
        graph.assert_not_called()

    def _crear(self, sesion, id_, publicada, vence=None):
        from whatsapp.models import HistoriaSocial
        return HistoriaSocial.objects.create(sesion=sesion, red='instagram', id_externo=id_, fecha_publicacion=publicada,
                                             fecha_vencimiento=vence or publicada + timedelta(hours=24))

    def test_limpieza_borra_solo_lo_vencido_hace_mas_de_90_dias_en_lotes(self):
        from whatsapp.models import HistoriaSocial
        ahora = timezone.now()
        for n in range(5):
            self._crear(self.ig, f'viejo{n}', ahora - timedelta(days=120))
        self._crear(self.ig, 'reciente', ahora - timedelta(days=10))
        self._crear(self.ig, 'borde', ahora - timedelta(days=88))
        borradas = hs.limpiar_vencidas(lote=2)
        self.assertEqual(borradas, 5)
        self.assertEqual(sorted(HistoriaSocial.objects.values_list('id_externo', flat=True)), ['borde', 'reciente'])
        self.assertEqual(hs.limpiar_vencidas(lote=2), 0)

    def test_la_vista_limita_por_cuenta_y_por_fecha_sin_desplazar_a_las_demas(self):
        ahora = timezone.now()
        with mock.patch.object(hs, 'POR_CUENTA_EN_VISTA', 3):
            for n in range(6):
                self._crear(self.ig, f'ig{n}', ahora - timedelta(hours=n + 1))
            self._crear(self.fb, 'fb0', ahora - timedelta(days=5))
            self._crear(self.ig, 'antigua', ahora - timedelta(days=45))
            self._crear(self.fb, 'fb_antigua', ahora - timedelta(days=31))
            filas = hs.historias_de([self.ig, self.fb], ahora)
        self.assertEqual([h.id_externo for h in filas], ['ig0', 'ig1', 'ig2', 'fb0'])

    def test_el_tiempo_por_cuenta_corta_y_sigue_con_la_siguiente(self):
        from whatsapp.models import HistoriaSocial
        servicio = ServicioFalso([historia('a'), historia('b'), historia('c')])
        reloj = iter([0, 500, 500, 500])
        with mock.patch.object(hs.time, 'monotonic', side_effect=lambda: next(reloj, 500)):
            with self.assertLogs('whatsapp.historias_sociales', level='WARNING') as registro:
                resultado = hs.capturar_cuenta(self.ig, servicio, 120)
        self.assertIn('se acabó el tiempo de la cuenta', ' '.join(registro.output))
        self.assertEqual((resultado, HistoriaSocial.objects.count()), ((0, 0, None), 0))
        self.assertEqual(servicio.miniaturas, hs.MINIATURAS_POR_CUENTA)
        servicios = {'instagram': ServicioFalso([historia('a')]), 'facebook': ServicioFalso([historia('f1')])}
        with self.assertLogs('whatsapp.historias_sociales', level='WARNING'):
            resumen = hs.capturar_todas([self.ig, self.fb], servicios, segundos_cuenta=-1)
        self.assertEqual((resumen['cuentas'], resumen['pendientes']), (2, 0))

    def test_el_tope_de_la_corrida_deja_cuentas_pendientes_y_lo_registra(self):
        servicios = {'instagram': ServicioFalso([historia('a')]), 'facebook': ServicioFalso([historia('f1')])}
        reloj = iter([0, 0, 0, 5000, 5000, 5000])
        with mock.patch.object(hs.time, 'monotonic', side_effect=lambda: next(reloj, 5000)):
            with self.assertLogs('whatsapp.historias_sociales', level='WARNING') as registro:
                resumen = hs.capturar_todas([self.ig, self.fb], servicios, segundos_corrida=2700)
        self.assertEqual((resumen['cuentas'], resumen['pendientes']), (1, 1))
        self.assertIn('quedan 1 cuenta(s) sin revisar', ' '.join(registro.output))
        self.assertNotIn('token', ' '.join(registro.output).lower())

    def test_facebook_pide_pocas_miniaturas_y_ninguna_pasado_el_plazo(self):
        servicio = MessengerService()
        servicio._config = lambda _s: SimpleNamespace(access_token='t', page_id='pg9')
        filas = [{'post_id': f'p{n}', 'status': 'PUBLISHED', 'creation_time': iso(1), 'media_type': 'photo', 'media_id': f'm{n}'}
                 for n in range(5)]
        pedidos = []

        def graph(self_, metodo, path, config, **kwargs):
            pedidos.append(path)
            if path == 'pg9/stories':
                return {'success': True, 'status': 200, 'data': {'data': filas}, 'error': None}
            return {'success': True, 'status': 200, 'data': {'picture': 'https://cdn.ejemplo.com/x.jpg'}, 'error': None}

        with mock.patch.object(MessengerService, '_graph_request', autospec=True, side_effect=graph):
            respuesta = servicio.listar_historias('s', limite_miniaturas=2)
            self.assertEqual(len(respuesta['historias']), 5)
            self.assertEqual(len([p for p in pedidos if p != 'pg9/stories']), 2)
            pedidos.clear()
            servicio.listar_historias('s', limite_miniaturas=20, plazo=0)
        self.assertEqual(pedidos, ['pg9/stories'])

    def test_la_migracion_0074_se_aplica_y_el_modelo_la_respeta(self):
        from django.db import connection
        from whatsapp.models import HistoriaSocial
        self.assertIn('whatsapp_historiasocial', connection.introspection.table_names())
        hs.guardar_historia(self.ig, 'instagram', historia('u1'))
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            HistoriaSocial.objects.create(sesion=self.fb, red='instagram', id_externo='u1', fecha_publicacion=timezone.now(),
                                          fecha_vencimiento=timezone.now())
        from importlib import import_module
        migracion = import_module('whatsapp.migrations.0074_historiasocial').Migration
        self.assertEqual(migracion.dependencies[-1], ('whatsapp', '0073_toquecampana'))
        self.assertEqual(len(migracion.operations), 2)


class ArchivosTest(SimpleTestCase):
    def test_cron_con_candado_y_sin_comentarios_en_plantillas(self):
        with open(os.path.join(RAIZ, 'cron_jobs/capturar_historias.py'), encoding='utf-8') as a:
            cron = a.read()
        self.assertIn('/usr/bin/flock -n /run/lock/fastchat-historias.lock', cron)
        with open(os.path.join(RAIZ, 'whatsapp/templates/whatsapp/publicaciones/_tarjeta.html'), encoding='utf-8') as a:
            tarjeta = a.read()
        for prohibido in ('{#', '<!--', 'style="'):
            self.assertNotIn(prohibido, tarjeta)
        self.assertIn('Vigente', tarjeta)
        self.assertIn('Vencida', tarjeta)
