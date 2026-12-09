"""Tarifas oficiales de Meta (`whatsapp/tarifas_oficiales.py`, `scripts/cargar_tarifas_meta.py`), "Costos por cliente"
(`whatsapp/costos_clientes.py`, `whatsapp/view_costos_clientes.py`) y "Tu consumo" en Analítica de mensajes. SQLite
en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_costos_clientes
"""
import copy
import csv
import io
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from whatsapp import costos_clientes as costos
from whatsapp import tarifas_oficiales as oficiales
from whatsapp import view_costos_clientes as vista
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria

DATOS = oficiales.leer()


def _solo_primera_tarjeta():
    datos = copy.deepcopy(DATOS)
    datos['tarjetas'] = [t for t in datos['tarjetas'] if t['vigencia_desde'] == '2026-10-01']
    return datos


class BaseMemoria(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)


class TarifasOficialesTest(BaseMemoria):
    def tarifa(self, pais, categoria, dia):
        from whatsapp.models import TarifaPlantillaMeta
        return TarifaPlantillaMeta.vigente(pais, categoria, dia)

    def test_base_vacia_crea_una_fila_por_pais_y_categoria(self):
        self.assertEqual(oficiales.resumen(oficiales.planificar(_solo_primera_tarjeta()))['crear'], 141 * 3)
        plan = oficiales.planificar(DATOS)
        self.assertEqual(oficiales.resumen(plan), {'crear': 141 * 3 + 8, 'cerrar': 0, 'sin_cambios': 141 * 3 - 8,
                                                   'manuales': 0, 'actualizar': 0})
        oficiales.aplicar(plan)
        self.assertEqual(self.tarifa('CO', 'UTILITY', date(2026, 12, 6)).precio, Decimal('0.0008'))
        self.assertEqual(self.tarifa('CO', 'UTILITY', date(2026, 12, 6)).vigencia_hasta, date(2026, 12, 31))
        self.assertEqual(self.tarifa('CO', 'UTILITY', date(2027, 1, 1)).precio, Decimal('0.002'))

    def test_region_se_expande_a_paises(self):
        oficiales.aplicar(oficiales.planificar(_solo_primera_tarjeta()))
        ecuador = self.tarifa('EC', 'MARKETING', date(2026, 12, 6))
        self.assertEqual(ecuador.precio, Decimal('0.074'))
        self.assertIn('mercado: Rest of Latin America', ecuador.notas)
        self.assertIn(DATOS['url'], ecuador.notas)
        self.assertIn('descargada: 2026-12-06', ecuador.notas)
        self.assertEqual(self.tarifa('EC', 'UTILITY', date(2026, 12, 6)).precio, Decimal('0.0113'))

    def test_idempotente_y_cierre_de_vigencia(self):
        from whatsapp.models import TarifaPlantillaMeta
        oficiales.aplicar(oficiales.planificar(_solo_primera_tarjeta()))
        segunda = oficiales.planificar(DATOS)
        self.assertEqual(oficiales.resumen(segunda)['crear'], 8)
        self.assertEqual(oficiales.resumen(segunda)['cerrar'], 8)
        oficiales.aplicar(segunda)
        cerrada = TarifaPlantillaMeta.objects.get(pais='CO', categoria='AUTHENTICATION', vigencia_desde=date(2026, 10, 1))
        self.assertEqual(cerrada.vigencia_hasta, date(2026, 12, 31))
        total = TarifaPlantillaMeta.objects.count()
        otra_vez = oficiales.planificar(DATOS)
        self.assertEqual(oficiales.resumen(otra_vez), {'crear': 0, 'cerrar': 0, 'sin_cambios': 2 * 141 * 3,
                                                       'manuales': 0, 'actualizar': 0})
        oficiales.aplicar(otra_vez)
        self.assertEqual(TarifaPlantillaMeta.objects.count(), total)

    def test_manual_coincidente_se_actualiza_y_las_demas_no_se_tocan(self):
        from whatsapp.models import TarifaPlantillaMeta
        coincide = TarifaPlantillaMeta.objects.create(pais='CO', categoria='UTILITY', precio=Decimal('0.001'),
                                                      vigencia_desde=date(2026, 10, 1), notas='cargada a mano')
        antigua = TarifaPlantillaMeta.objects.create(pais='EC', categoria='MARKETING', precio=Decimal('0.0626'),
                                                     vigencia_desde=date(2025, 1, 1), notas='a mano')
        plan = oficiales.planificar(_solo_primera_tarjeta())
        self.assertEqual(oficiales.resumen(plan)['manuales'], 1)
        self.assertTrue(any('coincide con una manual: se actualizará' in linea
                            for linea in oficiales.lineas_vista_previa(plan)))
        oficiales.aplicar(plan)
        coincide.refresh_from_db()
        antigua.refresh_from_db()
        self.assertEqual(coincide.precio, Decimal('0.0008'))
        self.assertTrue(coincide.notas.startswith(oficiales.PREFIJO_NOTAS))
        self.assertEqual((antigua.precio, antigua.vigencia_hasta, antigua.notas), (Decimal('0.0626'), None, 'a mano'))
        self.assertEqual(self.tarifa('EC', 'MARKETING', date(2026, 12, 6)).precio, Decimal('0.074'))

    def test_script_vista_previa_no_escribe_y_aplicar_si(self):
        from scripts import cargar_tarifas_meta as script
        from whatsapp.models import TarifaPlantillaMeta
        salida = io.StringIO()
        with mock.patch.object(script.base, 'preparar_django'), mock.patch('sys.stdout', salida):
            self.assertEqual(script.main([]), 0)
        self.assertEqual(TarifaPlantillaMeta.objects.count(), 0)
        self.assertIn('Resumen: crear 431, cerrar 0', salida.getvalue())
        with mock.patch.object(script.base, 'preparar_django'), mock.patch('sys.stdout', io.StringIO()):
            self.assertEqual(script.main(['--aplicar']), 0)
        self.assertEqual(TarifaPlantillaMeta.objects.count(), 431)

    def test_info_tarjeta_avisa_si_es_vieja(self):
        info = oficiales.info_tarjeta(hoy=date(2026, 12, 6))
        self.assertEqual((info['vigente_desde'], info['proxima_desde'], info['antigua']),
                         (date(2026, 10, 1), date(2027, 1, 1), False))
        self.assertTrue(oficiales.info_tarjeta(hoy=date(2027, 7, 1))['antigua'])
        latam = next(m for m in info['mercados'] if m['mercado'] == 'Rest of Latin America')
        self.assertIn('EC', latam['paises'])
        self.assertEqual(latam['precios'], ['0.074', '0.0113', '0.0113', '0.0113'])
        self.assertEqual(len(info['mercados']), 47)


def _costo_falso(modelo, entrada, salida):
    return (entrada + salida) / 1000


class CostosTest(BaseMemoria):
    DESDE, HASTA = date(2026, 11, 1), date(2026, 11, 30)

    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        from crm.models import ApiKeyIA, PerfilNegocioIA
        from whatsapp.models import PerfilSesionWhatsApp
        mock.patch('crm.costos_ia.costo_usd', _costo_falso).start()
        mock.patch.object(vista, 'addData').start()
        self.fabrica = RequestFactory()
        crear = lambda nombre, **extra: Usuario.objects.create_user(username=nombre, password='x', is_staff=True, **extra)
        self.raiz = crear('raiz', is_superuser=True)
        self.dueno_a = crear('dueno_a', first_name='Café Aurora')
        self.miembro_a = crear('miembro_a')
        self.dueno_b = crear('dueno_b', first_name='Ferretería Beta')
        self.sesion_a1 = self.sesion('WA Aurora', self.dueno_a)
        self.sesion_a2 = self.sesion('WA Aurora 2', self.dueno_a)
        self.sesion_b = self.sesion('WA Beta', self.dueno_b)
        PerfilSesionWhatsApp.objects.create(sesion=self.sesion_a1, usuario=self.miembro_a, rol='asesor')
        self.envio(self.sesion_a1, 'MARKETING', 'campana', '0.074', 'promo_navidad', datetime(2026, 11, 10, 9))
        self.envio(self.sesion_a1, 'MARKETING', 'campana', '0.074', 'promo_navidad', datetime(2026, 11, 11, 9))
        self.envio(self.sesion_a2, 'UTILITY', 'chat', '0.0113', 'recordatorio', datetime(2026, 11, 12, 9))
        self.envio(self.sesion_a1, 'MARKETING', 'chat', '0.05', 'vieja', datetime(2026, 10, 15, 9))
        self.envio(self.sesion_b, 'MARKETING', 'reconexion', '0.0625', 'secreto_beta', datetime(2026, 11, 20, 9))
        perfil_a = PerfilNegocioIA.objects.create(usuario=self.miembro_a)
        perfil_b = PerfilNegocioIA.objects.create(usuario=self.dueno_b)
        global_ = ApiKeyIA.objects.create(descripcion='sk-prueba-global-0000', proveedor=7, modelo='m', es_global=True)
        propia_b = ApiKeyIA.objects.create(descripcion='sk-prueba-beta-0000', proveedor=7, modelo='m', perfil=perfil_b)
        self.ia(global_, perfil_a, 1000, 'contenido_imagen')
        self.ia(propia_b, None, 500, 'whatsapp')

    def sesion(self, nombre, usuario):
        from whatsapp.models import SesionWhatsApp
        return SesionWhatsApp.objects.create(nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=usuario,
                                             proveedor='meta', estado='conectado')

    def envio(self, sesion, categoria, origen, costo, plantilla, cuando):
        from whatsapp.models import EnvioPlantillaMeta
        fila = EnvioPlantillaMeta.objects.create(sesion=sesion, categoria=categoria, origen=origen, pais='EC',
                                                 costo_estimado=Decimal(costo), plantilla_nombre=plantilla)
        EnvioPlantillaMeta.objects.filter(pk=fila.pk).update(fecha_registro=cuando)

    def ia(self, clave, perfil, tokens, origen, cuando=datetime(2026, 11, 15, 9)):
        from crm.models import ConsumoTokenIA
        fila = ConsumoTokenIA.objects.create(apikey=clave, perfil=perfil, tokens_entrada=tokens, tokens_salida=0,
                                             tokens_total=tokens, modelo='m', origen=origen)
        ConsumoTokenIA.objects.filter(pk=fila.pk).update(fecha=cuando)

    def peticion(self, usuario, perfil='administrativo', **datos):
        request = self.fabrica.get(vista.URL, data={'rango': 'personalizado', 'desde': '2026-11-01',
                                                    'hasta': '2026-11-30', **datos})
        request.user = usuario
        request.session = {'perfil_activo': perfil}
        return request

    def test_sumas_por_organizacion(self):
        datos = costos.informe(self.DESDE, self.HASTA)
        filas = {f['id']: f for f in datos['filas']}
        a, b = filas[self.dueno_a.pk], filas[self.dueno_b.pk]
        self.assertEqual(a['wa'], Decimal('0.1593'))
        self.assertEqual(a['envios'], 3)
        self.assertEqual(a['categorias']['MARKETING']['total'], Decimal('0.148'))
        self.assertEqual(a['origenes']['campana']['n'], 2)
        self.assertEqual(a['ia'], Decimal('1'))
        self.assertEqual(a['ia_imagenes'], Decimal('1'))
        self.assertEqual(a['total'], Decimal('1.1593'))
        self.assertEqual(b['wa'], Decimal('0.0625'))
        self.assertEqual(b['ia'], Decimal('0.5'))
        self.assertEqual([f['id'] for f in datos['filas']], [self.dueno_a.pk, self.dueno_b.pk])
        self.assertEqual(datos['totales']['total'], Decimal('1.7218'))
        self.assertEqual(a['participacion'], Decimal('67.3'))
        self.assertEqual(datos['previo_desde'], date(2026, 10, 2))
        self.assertEqual(a['anterior'], Decimal('0.05'))
        self.assertEqual(a['tendencia'], Decimal('2218.6'))
        self.assertIsNone(b['tendencia'])

    def test_ia_usa_costo_congelado_y_valora_las_filas_antiguas(self):
        from crm.models import ApiKeyIA, ConsumoTokenIA
        global_ = ApiKeyIA.objects.filter(es_global=True).first()
        video = ConsumoTokenIA.objects.create(apikey=global_, usuario=self.miembro_a, modelo='m', origen='otro',
                                              unidad='segundo', unidades=Decimal('5'), costo_usd=Decimal('0.75'))
        antigua = ConsumoTokenIA.objects.create(apikey=global_, usuario=self.dueno_b, tokens_entrada=2000,
                                                tokens_salida=0, tokens_total=2000, modelo='m', origen='whatsapp')
        ConsumoTokenIA.objects.filter(pk__in=[video.pk, antigua.pk]).update(fecha=datetime(2026, 11, 16, 9))
        ConsumoTokenIA.objects.filter(pk=antigua.pk).update(costo_usd=None)
        ia = costos.costo_ia_por_cliente(self.DESDE, self.HASTA)
        self.assertEqual(ia[self.dueno_a.pk]['total'], Decimal('1.75'))
        self.assertEqual(ia[self.dueno_a.pk]['video'], Decimal('0.75'))
        self.assertEqual(ia[self.dueno_a.pk]['imagenes'], Decimal('1'))
        self.assertEqual(ia[self.dueno_b.pk]['total'], Decimal('2.5'))

    def test_rangos(self):
        hoy = date(2026, 12, 6)
        self.assertEqual(costos.rango('hoy', hoy=hoy)[1:], (hoy, hoy))
        self.assertEqual(costos.rango('7d', hoy=hoy)[1:], (date(2026, 11, 30), hoy))
        self.assertEqual(costos.rango('mes', hoy=hoy)[1:], (date(2026, 12, 1), hoy))
        self.assertEqual(costos.rango('mes_anterior', hoy=hoy)[1:], (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(costos.rango('personalizado', '2026-12-05', '2026-11-01', hoy=hoy)[0], 'mes')
        self.assertEqual(costos.periodo_anterior(date(2026, 12, 1), date(2026, 12, 6)),
                         (date(2026, 11, 25), date(2026, 11, 30)))

    def test_consultas_no_dependen_del_numero_de_clientes(self):
        with CaptureQueriesContext(connection) as antes:
            costos.informe(self.DESDE, self.HASTA)
        for n in range(3):
            from autenticacion.models import Usuario
            usuario = Usuario.objects.create_user(username=f'extra{n}', password='x', is_staff=True)
            self.envio(self.sesion(f'WA extra {n}', usuario), 'UTILITY', 'chat', '0.01', 'x', datetime(2026, 11, 5, 9))
        with CaptureQueriesContext(connection) as despues:
            datos = costos.informe(self.DESDE, self.HASTA)
        self.assertEqual(len(datos['filas']), 5)
        self.assertEqual(len(antes.captured_queries), len(despues.captured_queries))
        self.assertLessEqual(len(despues.captured_queries), 10)

    def test_solo_superusuario_en_perfil_administrador(self):
        respuesta = vista.costos_clientes(self.peticion(self.raiz))
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn('Café Aurora', html)
        self.assertIn('Ferretería Beta', html)
        self.assertIn('modal-lg', html)
        self.assertIn('YouTube', html)
        for usuario, perfil in ((self.raiz, 'cliente'), (self.dueno_a, 'administrativo'), (self.dueno_a, 'cliente')):
            respuesta = vista.costos_clientes(self.peticion(usuario, perfil))
            self.assertEqual(respuesta.status_code, 403)
            self.assertNotIn('Ferretería Beta', respuesta.content.decode())
        respuesta = vista.costos_clientes(self.peticion(self.dueno_a, action='csv'))
        self.assertEqual(respuesta.status_code, 403)

    def test_csv(self):
        respuesta = vista.costos_clientes(self.peticion(self.raiz, action='csv'))
        self.assertEqual(respuesta['Content-Type'], 'text/csv; charset=utf-8')
        filas = list(csv.reader(io.StringIO(respuesta.content.decode().lstrip('﻿'))))
        self.assertEqual(filas[0][0], 'Cliente')
        self.assertEqual([f[0] for f in filas[1:]], ['Café Aurora', 'Ferretería Beta'])
        self.assertEqual(Decimal(filas[1][12]), Decimal('1.1593'))

    def test_detalle_por_cuenta_sin_mezclar_clientes(self):
        html = vista.costos_clientes(self.peticion(self.raiz, action='detalle', cliente=self.dueno_b.pk)).content.decode()
        self.assertIn('WA Beta', html)
        self.assertNotIn('WA Aurora', html)
        self.assertNotIn('promo_navidad', html)
        html = vista.costos_clientes(self.peticion(self.raiz, action='detalle', cliente=self.dueno_a.pk)).content.decode()
        self.assertIn('WA Aurora 2', html)
        self.assertIn('promo_navidad', html)
        self.assertNotIn('secreto_beta', html)

    def test_tu_consumo_solo_de_la_organizacion(self):
        desde, hasta = datetime(2026, 11, 1), datetime(2026, 11, 30, 23, 59)
        del_miembro = costos.consumo_organizacion(self.miembro_a, desde, hasta)
        self.assertEqual((del_miembro['total'], del_miembro['envios']), (Decimal('0.1593'), 3))
        self.assertEqual([c['nombre'] for c in del_miembro['campanas']], ['promo_navidad'])
        de_b = costos.consumo_organizacion(self.dueno_b, desde, hasta)
        self.assertEqual((de_b['total'], de_b['envios']), (Decimal('0.0625'), 1))
        ajeno = costos.consumo_organizacion(self.dueno_b, desde, hasta, sesion_id=self.sesion_a1.pk)
        self.assertEqual((ajeno['total'], ajeno['envios'], ajeno['campanas']), (Decimal('0'), 0, []))
        html = render_to_string('whatsapp/analytics/_tu_consumo.html', {'tu_consumo': de_b})
        self.assertIn('Tu consumo', html)
        self.assertNotIn('promo_navidad', html)
        self.assertNotIn(' IA', html)

    def test_analitica_no_muestra_lo_ajeno_aunque_se_pase_la_sesion(self):
        from whatsapp import view_analytics
        self.dueno_b.is_superuser = True
        self.dueno_b.save()
        mock.patch.object(view_analytics, 'addData').start()
        mock.patch.object(view_analytics, '_rango_fechas', return_value=(
            datetime(2026, 11, 1), datetime(2026, 11, 30, 23, 59, 59), 30, 'custom')).start()
        request = self.fabrica.get('/whatsapp/analytics/', data={'desde': '2026-11-01', 'hasta': '2026-11-30',
                                                                 'sesion': str(self.sesion_a1.pk)})
        request.user = self.dueno_b
        request.session = {'perfil_activo': 'cliente'}
        html = view_analytics.analyticsView(request).content.decode()
        self.assertIn('id="tu-consumo"', html)
        self.assertNotIn('promo_navidad', html)
        request = self.fabrica.get('/whatsapp/analytics/', data={'desde': '2026-11-01', 'hasta': '2026-11-30'})
        request.user = self.dueno_b
        request.session = {'perfil_activo': 'cliente'}
        html = view_analytics.analyticsView(request).content.decode()
        self.assertIn('$0,06', html)
        self.assertNotIn('promo_navidad', html)

    def test_menu_en_resultados_de_clientes(self):
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertEqual(seccion_de_semilla(vista.URL)['nombre'], 'Resultados de clientes')
