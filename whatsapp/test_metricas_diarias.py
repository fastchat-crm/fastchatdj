"""Métricas diarias: funciones puras (`whatsapp/metricas_diarias.py`) y las tres tablas de la migración 0082.

Las pruebas de tablas usan SQLite en memoria (aplican todas las migraciones); las puras no tocan la base:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_metricas_diarias
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from whatsapp import metricas_diarias as md
from whatsapp.test_cuentas_oauth import base_en_memoria


def foto(dia, **valores):
    return (date(2026, 11, dia), valores)


class DiferenciasTest(SimpleTestCase):
    def test_dia_por_dia_con_piso_cero_y_metricas_que_faltan(self):
        filas = md.diferencias([foto(3, me_gusta=50, vistas=900, alcance=None), foto(1, me_gusta=10, vistas=300),
                                foto(2, me_gusta=42, vistas=700, comentarios=4)], metricas=('me_gusta', 'vistas', 'comentarios', 'alcance'))
        self.assertEqual([f['fecha'].day for f in filas], [1, 2, 3])
        self.assertEqual(filas[0]['valores'], {'me_gusta': None, 'vistas': None, 'comentarios': None, 'alcance': None})
        self.assertEqual(filas[1]['valores'], {'me_gusta': 32, 'vistas': 400, 'comentarios': None, 'alcance': None})
        self.assertEqual(filas[2]['valores'], {'me_gusta': 8, 'vistas': 200, 'comentarios': None, 'alcance': None})
        bajada = md.diferencias([foto(1, me_gusta=10), foto(2, me_gusta=7)], metricas=('me_gusta',))
        self.assertEqual(bajada[1]['valores'], {'me_gusta': 0})

    def test_el_primer_dia_cuenta_si_la_publicacion_salio_ese_dia(self):
        filas = md.diferencias([foto(5, me_gusta=12)], publicada_en=datetime(2026, 11, 5, 18, 30), metricas=('me_gusta',))
        self.assertEqual(filas[0]['valores'], {'me_gusta': 12})
        filas = md.diferencias([foto(5, me_gusta=12)], publicada_en=datetime(2026, 11, 1, 9, 0), metricas=('me_gusta',))
        self.assertEqual(filas[0]['valores'], {'me_gusta': None})

    def test_publicacion_de_noche_cuenta_en_su_dia_local(self):
        from datetime import timezone as zona
        from django.utils import timezone
        de_noche = datetime(2026, 11, 6, 2, 0, tzinfo=zona.utc)
        with timezone.override('America/Guayaquil'):
            self.assertEqual(timezone.localtime(de_noche).hour, 21)
            filas = md.diferencias([foto(5, me_gusta=12)], publicada_en=de_noche, metricas=('me_gusta',))
            self.assertEqual(filas[0]['valores'], {'me_gusta': 12})
            filas = md.diferencias([foto(6, me_gusta=12)], publicada_en=de_noche, metricas=('me_gusta',))
            self.assertEqual(filas[0]['valores'], {'me_gusta': None})
            filas = md.diferencias([(datetime(2026, 11, 6, 2, 0, tzinfo=zona.utc), {'me_gusta': 12})],
                                   publicada_en=de_noche, metricas=('me_gusta',))
            self.assertEqual(filas[0]['fecha'], date(2026, 11, 5))

    def test_hueco_entre_fotos(self):
        filas = md.diferencias([foto(1, vistas=10), foto(4, vistas=40), foto(5, vistas=41)], metricas=('vistas',))
        self.assertEqual([(f['hueco'], f['valores']['vistas']) for f in filas], [(False, None), (True, 30), (False, 1)])

    def test_dos_fotos_del_mismo_dia_manda_la_ultima(self):
        filas = md.diferencias([foto(1, vistas=10), foto(2, vistas=20), foto(2, vistas=25)], metricas=('vistas',))
        self.assertEqual(filas[1]['valores']['vistas'], 15)


class SumasYCostosTest(SimpleTestCase):
    def test_sumar_no_inventa(self):
        self.assertEqual(md.sumar([{'vistas': 3, 'alcance': None}, {'vistas': 4}, None], metricas=('vistas', 'alcance')),
                         {'vistas': 7, 'alcance': None})

    def test_costo_por(self):
        self.assertEqual(md.costo_por(Decimal('412.60'), 118), Decimal('3.50'))
        self.assertEqual(md.costo_por('10', 3), Decimal('3.33'))
        self.assertIsNone(md.costo_por(Decimal('10'), 0))
        self.assertIsNone(md.costo_por(None, 5))
        self.assertIsNone(md.costo_por('no es número', 5))

    def test_contar_chats(self):
        self.assertEqual(md.contar_chats(['9001', '9001', '', None, 9002]), {'9001': 2, '9002': 1})

    def test_retencion(self):
        self.assertEqual(md.limites_de_retencion(date(2026, 12, 1)), {'fotos': date(2025, 11, 1), 'resto': date(2023, 11, 1)})
        self.assertEqual(md.limites_de_retencion(datetime(2027, 3, 31, 4, 30))['fotos'], date(2026, 2, 28))


class AtribucionTest(SimpleTestCase):
    def setUp(self):
        self.base = datetime(2026, 11, 1, 10, 0)

    def dia(self, n, hora=10):
        return self.base + timedelta(days=n - 1, hours=hora - 10)

    def venta(self, tarjeta, contacto, n, valor='100', moneda='USD'):
        return {'tarjeta': tarjeta, 'contacto': contacto, 'fecha': self.dia(n, 15), 'valor': valor, 'moneda': moneda}

    def test_ultimo_anuncio_dentro_de_28_dias(self):
        toques = [(1, self.dia(1), '9001'), (1, self.dia(5), '9002'), (1, self.dia(20), '9003'),
                  (2, self.dia(1), '9001'), (3, self.dia(10), '9001')]
        ventas = [self.venta('a', 1, 10), self.venta('b', 2, 30), self.venta('c', 3, 10), self.venta('d', 4, 10)]
        resultado = md.atribuir_ventas(toques, ventas)
        self.assertEqual({k: [v['tarjeta'] for v in vs] for k, vs in resultado['por_anuncio'].items()},
                         {'9002': ['a'], '9001': ['c']})
        self.assertEqual([v['tarjeta'] for v in resultado['sin_anuncio']], ['d', 'b'])

    def test_sin_contacto_se_descarta(self):
        toques = [(None, self.dia(1), '9001'), (1, self.dia(1), '9002')]
        ventas = [self.venta('a', None, 5), self.venta('b', 1, 5)]
        resultado = md.atribuir_ventas(toques, ventas)
        self.assertEqual({k: [v['tarjeta'] for v in vs] for k, vs in resultado['por_anuncio'].items()}, {'9002': ['b']})
        self.assertEqual(resultado['sin_anuncio'], [])

    def test_un_toque_despues_de_la_venta_no_cuenta(self):
        resultado = md.atribuir_ventas([(1, self.dia(11), '9009')], [self.venta('a', 1, 10)])
        self.assertEqual(resultado['por_anuncio'], {})

    def test_justo_en_el_borde_de_la_ventana(self):
        venta = self.venta('a', 1, 30)
        resultado = md.atribuir_ventas([(1, venta['fecha'] - md.VENTANA_VENTA, '9001')], [venta])
        self.assertIn('9001', resultado['por_anuncio'])

    def test_una_tarjeta_cuenta_una_vez(self):
        resultado = md.atribuir_ventas([(1, self.dia(1), '9001')], [self.venta('a', 1, 8), self.venta('a', 1, 3)])
        self.assertEqual(len(resultado['por_anuncio']['9001']), 1)
        self.assertEqual(resultado['por_anuncio']['9001'][0]['fecha'], self.dia(3, 15))

    def test_resumen_por_anuncio_y_por_campana(self):
        ventas = {'9001': [self.venta('a', 1, 2, '2310.00'), self.venta('b', 2, 3, '80', 'EUR')],
                  '9002': [self.venta('c', 3, 4, '486')]}
        gastos = {'9001': Decimal('228.40'), '9002': '184.20', '9003': None}
        chats = {'9001': 74, '9002': 44, '9003': 7, '9004': 2}
        por_anuncio = md.resumen_por(gastos, chats, ventas, 'USD')
        self.assertEqual(por_anuncio['9001']['costo_chat'], Decimal('3.09'))
        self.assertEqual(por_anuncio['9001']['costo_venta'], Decimal('114.20'))
        self.assertEqual(por_anuncio['9001']['valor'], Decimal('2310.00'))
        self.assertEqual(por_anuncio['9001']['valor_otras'], {'EUR': Decimal('80')})
        self.assertIsNone(por_anuncio['9003']['gasto'])
        self.assertIsNone(por_anuncio['9003']['costo_chat'])
        self.assertTrue(por_anuncio['9003']['pocos_chats'])
        self.assertIsNone(por_anuncio['9004']['costo_venta'])
        campana = {'9001': 'navidad', '9002': 'navidad', '9003': 'brunch', '9004': 'brunch'}
        por_campana = md.resumen_por(gastos, chats, ventas, 'USD', grupo=campana.get)
        self.assertEqual(por_campana['navidad']['gasto'], Decimal('412.60'))
        self.assertEqual((por_campana['navidad']['chats'], por_campana['navidad']['ventas']), (118, 3))
        self.assertEqual(por_campana['navidad']['costo_chat'], Decimal('3.50'))
        self.assertEqual(por_campana['navidad']['costo_venta'], Decimal('137.53'))
        self.assertFalse(por_campana['navidad']['pocas_ventas'])
        self.assertEqual((por_campana['brunch']['gasto'], por_campana['brunch']['chats']), (None, 9))
        self.assertTrue(por_campana['brunch']['gasto_incompleto'])
        self.assertFalse(por_campana['navidad']['gasto_incompleto'])
        mezcla = md.resumen_por({'9001': '10', '9003': None, '9005': None}, {'9001': 5, '9003': 2}, {}, 'USD',
                                grupo=lambda anuncio: 'una')
        self.assertTrue(mezcla['una']['gasto_incompleto'])
        self.assertEqual((mezcla['una']['gasto'], mezcla['una']['costo_chat']), (Decimal('10'), Decimal('1.43')))
        sin_resultados = md.resumen_por({'9001': '10', '9005': None}, {'9001': 5}, {}, 'USD', grupo=lambda anuncio: 'una')
        self.assertFalse(sin_resultados['una']['gasto_incompleto'])


class TablasTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True)
        self.ig = SesionWhatsApp.objects.create(nombre='IG', numero='cafeaurora', session_id='ig-1', usuario=self.dueno,
                                                proveedor='instagram', estado='conectado')
        self.wa = SesionWhatsApp.objects.create(nombre='WA', numero='593991112222', session_id='wa-1', usuario=self.dueno,
                                                proveedor='meta', estado='conectado')

    def test_foto_de_publicacion_unica_por_dia_y_sin_inventar_ceros(self):
        from whatsapp.models import MetricaPublicacionDia
        fila = MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=date(2026, 11, 30),
                                                    me_gusta=31, comentarios=7, faltan=['vistas', 'alcance'])
        fila.refresh_from_db()
        self.assertEqual((fila.vistas, fila.alcance, fila.faltan), (None, None, ['vistas', 'alcance']))
        with self.assertRaises(IntegrityError), transaction.atomic():
            MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=date(2026, 11, 30))
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=date(2026, 12, 1))
        self.assertEqual(MetricaPublicacionDia.objects.count(), 2)

    def test_cuenta_y_anuncio_unicos(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia
        MetricaCuentaDia.objects.create(sesion=self.ig, fuente='organico', red='instagram', fecha=date(2026, 11, 30),
                                        estado='sin_permiso', motivo='Falta el permiso de métricas de Instagram.')
        MetricaCuentaDia.objects.create(sesion=self.ig, fuente='pauta', red='meta', fecha=date(2026, 11, 30))
        with self.assertRaises(IntegrityError), transaction.atomic():
            MetricaCuentaDia.objects.create(sesion=self.ig, fuente='organico', red='instagram', fecha=date(2026, 11, 30))
        MetricaAnuncioDia.objects.create(sesion=self.wa, cuenta_publicitaria='act_1234', fecha=date(2026, 11, 30),
                                         anuncio_id='9001', gasto=Decimal('12.40'), moneda='USD', chats_meta=5)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MetricaAnuncioDia.objects.create(sesion=self.wa, cuenta_publicitaria='act_1234', fecha=date(2026, 11, 30), anuncio_id='9001')
        fila = MetricaAnuncioDia.objects.get()
        self.assertEqual((fila.gasto, fila.impresiones, fila.acciones), (Decimal('12.40'), None, {}))

    def test_se_borran_con_la_cuenta(self):
        from whatsapp.models import MetricaAnuncioDia, MetricaCuentaDia, MetricaPublicacionDia, SesionWhatsApp
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1', fecha=date(2026, 11, 30))
        MetricaCuentaDia.objects.create(sesion=self.ig, fuente='organico', red='instagram', fecha=date(2026, 11, 30))
        MetricaAnuncioDia.objects.create(sesion=self.wa, cuenta_publicitaria='act_1', fecha=date(2026, 11, 30), anuncio_id='1')
        SesionWhatsApp.objects.filter(pk__in=[self.ig.pk, self.wa.pk]).delete()
        self.assertEqual((MetricaPublicacionDia.objects.count(), MetricaCuentaDia.objects.count(), MetricaAnuncioDia.objects.count()), (0, 0, 0))

    def test_indices_y_restricciones_en_la_base(self):
        from django.db import connection
        esperados = {
            'whatsapp_metricapublicaciondia': {'whatsapp_metpub_sesion_fecha', 'whatsapp_metpub_red_fecha', 'whatsapp_metpub_unica'},
            'whatsapp_metricacuentadia': {'whatsapp_metcta_fuente_fecha', 'whatsapp_metcta_red_fecha', 'whatsapp_metcuenta_unica'},
            'whatsapp_metricaanunciodia': {'whatsapp_metanu_sesion_fecha', 'whatsapp_metanu_campana_fecha', 'whatsapp_metanu_anuncio',
                                           'whatsapp_metanuncio_unica'},
        }
        with connection.cursor() as cursor:
            for tabla, nombres in esperados.items():
                restricciones = connection.introspection.get_constraints(cursor, tabla)
                self.assertTrue(nombres <= set(restricciones), tabla)
                unica = next(n for n in nombres if n.endswith('unica'))
                self.assertTrue(restricciones[unica]['unique'])

    def test_la_migracion_solo_crea_tablas_y_cubre_los_modelos(self):
        from django.apps import apps
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        import importlib
        migracion = importlib.import_module('whatsapp.migrations.0082_metricas_diarias').Migration
        self.assertEqual({type(op).__name__ for op in migracion.operations}, {'CreateModel'})
        self.assertEqual(migracion.dependencies[-1], ('whatsapp', '0081_reel_video'))
        loader = MigrationLoader(connection, ignore_no_migrations=True)
        cambios = MigrationAutodetector(loader.project_state(), ProjectState.from_apps(apps)).changes(graph=loader.graph)
        nuevos = [operacion for migracion_nueva in cambios.get('whatsapp', []) for operacion in migracion_nueva.operations
                  if str(getattr(operacion, 'model_name', None) or getattr(operacion, 'name', '')).lower().startswith('metrica')]
        self.assertEqual(nuevos, [])

    def test_run_checks_sin_errores(self):
        from django.core import checks
        self.assertEqual([m for m in checks.run_checks() if m.level >= checks.ERROR], [])
