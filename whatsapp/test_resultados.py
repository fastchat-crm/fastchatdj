"""Pantallas "Resultados por red" y "Resultados de pauta" (`whatsapp/resultados.py`, `whatsapp/view_resultados.py`):
alcance (perfil Normal solo lo suyo, asesores fuera, Administrador por cliente, IDOR), cálculos, render, CSV y
run_checks. SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_resultados
"""
import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import resultados as res
from whatsapp import view_resultados as vista
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria

HOY = date(2026, 12, 2)


class AyudantesTest(SimpleTestCase):
    def test_celda_nunca_pinta_cero_por_falta_de_dato(self):
        self.assertEqual(res.celda(None, 'no_mide')['texto'], 'No se mide')
        self.assertEqual(res.celda(None, 'falta_permiso')['texto'], 'Falta permiso')
        self.assertEqual(res.celda(None)['texto'], 'Sin datos')
        self.assertEqual(res.celda(0)['texto'], '0')
        self.assertEqual(res.celda(Decimal('1234.5'), decimales=2)['texto'], '1.234,50')

    def test_estado_de_metrica(self):
        self.assertEqual(res.estado_de_metrica('tiktok', 'alcance', False), 'no_mide')
        self.assertEqual(res.estado_de_metrica('instagram', 'vistas', True), 'falta_permiso')
        self.assertEqual(res.estado_de_metrica('instagram', 'me_gusta', True), 'sin_datos')
        self.assertEqual(res.estado_de_metrica('instagram', 'vistas', False), 'sin_datos')

    def test_escapar_csv(self):
        for peligroso in ('=HYPERLINK("x")', '+1', '-2+3', '@SUMA', '\tx', '\rx'):
            self.assertEqual(res.escapar_csv(peligroso), "'" + peligroso)
        self.assertEqual(res.escapar_csv('Menú navideño'), 'Menú navideño')
        self.assertEqual(res.escapar_csv(-5), -5)
        self.assertEqual(res.escapar_csv(None), '')

    def test_dias(self):
        self.assertEqual([res.dias_de(v) for v in ('7', '90', '15', 'x', None)], [7, 90, 30, 30, 30])


class ResultadosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigMeta, PerfilSesionWhatsApp, SesionWhatsApp
        estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        mock.patch.object(vista, 'addData').start()
        mock.patch.object(res, 'hoy_local', return_value=HOY).start()
        self.addCleanup(mock.patch.stopall)
        self.fabrica = RequestFactory()
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True, is_superuser=True,
                                                 first_name='Ana')
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True, first_name='Beto')
        self.asesor = Usuario.objects.create_user(username='asesor', password='x', is_staff=True)
        self.supervisor = Usuario.objects.create_user(username='super', password='x', is_staff=True)
        crear = lambda nombre, proveedor, usuario: SesionWhatsApp.objects.create(
            nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=usuario, proveedor=proveedor, estado='conectado')
        self.ig = crear('@cafeaurora', 'instagram', self.dueno)
        self.tt = crear('@aurora.tt', 'tiktok', self.dueno)
        self.wa = crear('WA Aurora', 'meta', self.dueno)
        self.ig_ajena = crear('@ajena', 'instagram', self.otro)
        self.wa_ajena = crear('WA Ajena', 'meta', self.otro)
        self.wa_sin_token = crear('WA sin token', 'meta', self.dueno)
        ConfigMeta.objects.create(sesion=self.wa, waba_id='w1', phone_number_id='1', access_token='T1', ad_account_id='111')
        ConfigMeta.objects.create(sesion=self.wa_ajena, waba_id='w2', phone_number_id='2', access_token='T2', ad_account_id='222')
        ConfigMeta.objects.create(sesion=self.wa_sin_token, waba_id='w3', phone_number_id='3', access_token='', ad_account_id='333')
        PerfilSesionWhatsApp.objects.create(sesion=self.ig, usuario=self.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=self.ig, usuario=self.supervisor, rol='supervisor')
        self.cargar_organico()

    def cargar_organico(self):
        from whatsapp.models import MetricaCuentaDia, MetricaPublicacionDia
        for sesion, red, dias in ((self.ig, 'instagram', 3), (self.tt, 'tiktok', 3), (self.ig_ajena, 'instagram', 3)):
            for n in range(dias):
                fecha = HOY - timedelta(days=n)
                MetricaCuentaDia.objects.create(sesion=sesion, fuente='organico', red=red, fecha=fecha, me_gusta=10 + n,
                                                comentarios=2, vistas=None if red == 'instagram' else 500,
                                                estado='sin_permiso' if red == 'instagram' else 'completo',
                                                motivo='Falta el permiso de métricas de Instagram.', capturado_en=timezone.now())
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=HOY - timedelta(days=5),
                                             texto_corto='Primera foto', me_gusta=1)
        MetricaPublicacionDia.objects.create(sesion=self.ig, red='instagram', publicacion_id='1789', fecha=HOY,
                                             texto_corto='=HYPERLINK("http://mal")', me_gusta=31, comentarios=7,
                                             faltan=['vistas', 'alcance'], enlace='https://instagram.com/p/1')
        MetricaPublicacionDia.objects.create(sesion=self.tt, red='tiktok', publicacion_id='v1', fecha=HOY, texto_corto='Capuchino',
                                             me_gusta=120, vistas=1800, comentarios=9, compartidos=4)
        MetricaPublicacionDia.objects.create(sesion=self.ig_ajena, red='instagram', publicacion_id='SECRETO', fecha=HOY,
                                             texto_corto='SECRETO-DE-OTRO', me_gusta=999)

    def peticion(self, ruta, usuario, perfil='cliente', **datos):
        request = self.fabrica.get(ruta, data=datos)
        request.user = usuario
        request.session = {'perfil_activo': perfil}
        return request

    def html(self, respuesta):
        return respuesta.content.decode()

    def test_superusuario_en_perfil_normal_solo_ve_lo_suyo(self):
        respuesta = vista.resultados_red(self.peticion(vista.URL_RED, self.dueno))
        texto = self.html(respuesta)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('@cafeaurora', texto)
        self.assertNotIn('SECRETO-DE-OTRO', texto)
        self.assertNotIn('@ajena', texto)
        self.assertIn('Falta permiso', texto)
        self.assertIn('No se mide', texto)
        self.assertIn('Suma de alcances por red', texto)

    def test_cuenta_ajena_por_filtro_da_vacio(self):
        texto = self.html(vista.resultados_red(self.peticion(vista.URL_RED, self.dueno, cuenta=self.ig_ajena.pk)))
        self.assertNotIn('SECRETO-DE-OTRO', texto)
        self.assertIn('No hay publicaciones medidas en este periodo.', texto)
        respuesta = vista.resultados_red(self.peticion(vista.URL_RED, self.dueno, action='csv', cuenta=self.ig_ajena.pk))
        self.assertNotIn('SECRETO', respuesta.content.decode())
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno, cuenta_publicitaria='act_222')))
        self.assertNotIn('act_222', texto)

    def test_asesor_no_entra_y_supervisor_si(self):
        self.assertEqual(vista.resultados_red(self.peticion(vista.URL_RED, self.asesor)).status_code, 403)
        self.assertEqual(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.asesor)).status_code, 403)
        respuesta = vista.resultados_red(self.peticion(vista.URL_RED, self.supervisor))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('@cafeaurora', self.html(respuesta))
        self.assertNotIn('@aurora.tt', self.html(respuesta))

    def test_administrador_elige_cliente(self):
        texto = self.html(vista.resultados_red(self.peticion(vista.URL_RED_ADMIN, self.dueno, perfil='administrativo')))
        self.assertIn('Elige un cliente', texto)
        self.assertNotIn('SECRETO-DE-OTRO', texto)
        texto = self.html(vista.resultados_red(self.peticion(vista.URL_RED_ADMIN, self.dueno, perfil='administrativo',
                                                             cliente=self.otro.pk)))
        self.assertIn('SECRETO-DE-OTRO', texto)
        self.assertIn('Estado de la colecta', texto)
        self.assertNotIn('Capuchino', texto)
        texto = self.html(vista.resultados_red(self.peticion(vista.URL_RED_ADMIN, self.otro, perfil='administrativo',
                                                             cliente=self.dueno.pk)))
        self.assertNotIn('Capuchino', texto)
        self.assertNotIn('Estado de la colecta', texto)

    def test_resumen_por_red_e_historial_desde_la_primera_foto(self):
        from whatsapp.models import SesionWhatsApp
        resumen = res.resumen_red(list(SesionWhatsApp.objects.filter(pk__in=[self.ig.pk, self.tt.pk])), 7, hoy=HOY)
        por_red = {r['clave']: r for r in resumen['redes']}
        ig = dict(zip([c for c, _ in res.METRICAS[:5]], por_red['instagram']['celdas']))
        self.assertEqual((ig['me_gusta']['valor'], ig['comentarios']['valor']), (33, 6))
        self.assertEqual((ig['vistas']['estado'], ig['alcance']['estado']), ('falta_permiso', 'falta_permiso'))
        tt = dict(zip([c for c, _ in res.METRICAS[:5]], por_red['tiktok']['celdas']))
        self.assertEqual((tt['vistas']['valor'], tt['alcance']['estado']), (1500, 'no_mide'))
        self.assertEqual(por_red['instagram']['desde'], '27 de noviembre de 2026')
        kpis = {k['clave']: k for k in resumen['kpis']}
        self.assertEqual(kpis['vistas']['celda']['valor'], 1500)
        self.assertEqual((kpis['vistas']['redes'], kpis['vistas']['medibles']), (1, 2))
        self.assertEqual(kpis['alcance']['celda']['estado'], 'falta_permiso')
        self.assertEqual(resumen['grafico']['series'][0]['datos']['me_gusta'][-3:], [12, 11, 10])
        self.assertEqual(resumen['avisos'][0]['estado'], 'sin_permiso')

    def test_csv_escapa_formulas(self):
        respuesta = vista.resultados_red(self.peticion(vista.URL_RED, self.dueno, action='csv'))
        self.assertEqual(respuesta['Content-Type'], 'text/csv; charset=utf-8')
        filas = list(csv.reader(io.StringIO(respuesta.content.decode('utf-8-sig'))))
        textos = [fila[3] for fila in filas[1:]]
        self.assertIn('\'=HYPERLINK("http://mal")', textos)
        instagram = next(f for f in filas[1:] if f[0] == 'Instagram')
        self.assertEqual(instagram[6:9], ['Falta permiso', 'Falta permiso', '31'])
        redes = list(csv.reader(io.StringIO(vista.resultados_red(self.peticion(vista.URL_RED, self.dueno, action='csv', que='redes'))
                                            .content.decode('utf-8-sig'))))
        self.assertEqual(redes[0][0], 'Red')
        self.assertIn('Falta permiso', redes[1])

    def cargar_pauta(self):
        from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtapaPipeline,
                                     HistorialEtapaPipeline, MetricaAnuncioDia, MetricaCuentaDia, PipelineVenta, ToqueCampana)
        def anuncio(act, ad, fecha, gasto, campana='7001', sesion=None, chats_meta=None):
            MetricaAnuncioDia.objects.create(sesion=sesion or self.wa, cuenta_publicitaria=act, anuncio_id=ad, fecha=fecha,
                                             gasto=Decimal(gasto), moneda='USD', campana_id=campana,
                                             campana_nombre=f'Campaña {campana}', anuncio_nombre=f'Anuncio {ad}', chats_meta=chats_meta)
        anuncio('act_111', '9001', HOY - timedelta(days=1), '20.00', chats_meta=4)
        anuncio('act_111', '9001', HOY - timedelta(days=2), '10.00', chats_meta=3)
        anuncio('act_111', '9002', HOY - timedelta(days=1), '5.00', campana='7002')
        anuncio('act_111', '9001', HOY, '99.00')
        anuncio('act_222', '9900', HOY - timedelta(days=1), '777.00', sesion=self.wa_ajena)
        MetricaCuentaDia.objects.create(sesion=self.wa, fuente='pauta', red='meta', fecha=HOY - timedelta(days=3), gasto=None,
                                        estado='error', capturado_en=timezone.now() - timedelta(days=1))
        MetricaCuentaDia.objects.create(sesion=self.wa, fuente='pauta', red='meta', fecha=HOY - timedelta(days=1),
                                        gasto=Decimal('25.00'), estado='completo', capturado_en=timezone.now())
        contactos = [Contacto.objects.create(sesion=self.wa, contacto_numero=f'59398000000{n}', from_number=f'59398000000{n}', contacto_nombre=f'C{n}')
                     for n in range(3)]
        for n, contacto in enumerate(contactos):
            ToqueCampana.objects.create(contacto=contacto, sesion=self.wa, red='whatsapp', tipo='anuncio', anuncio_id='9001',
                                        fecha=datetime.combine(HOY - timedelta(days=2), datetime.min.time()) + timedelta(hours=n))
        ajeno = Contacto.objects.create(sesion=self.wa_ajena, contacto_numero='593981111111', from_number='593981111111', contacto_nombre='Ajeno')
        ToqueCampana.objects.create(contacto=ajeno, sesion=self.wa_ajena, red='whatsapp', tipo='anuncio', anuncio_id='9001',
                                    fecha=datetime.combine(HOY - timedelta(days=2), datetime.min.time()))
        pipeline = PipelineVenta.objects.create(nombre='Ventas')
        nuevo = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Nuevo', orden=1)
        ganado = EtapaPipeline.objects.create(pipeline=pipeline, nombre='Ganado', orden=2, es_ganado=True)
        conversacion, _ = ConversacionWhatsApp.obtener_o_crear_activa(contactos[0])
        tarjeta = ConversacionEnPipeline.objects.create(conversacion=conversacion, etapa=ganado, valor_estimado=Decimal('150'))
        historial = HistorialEtapaPipeline.objects.create(card=tarjeta, etapa_anterior=nuevo, etapa_nueva=ganado)
        HistorialEtapaPipeline.objects.filter(pk=historial.pk).update(fecha=datetime.combine(HOY - timedelta(days=1), datetime.min.time()))

    def test_pauta_por_cuenta_publicitaria_sin_hoy_y_con_atribucion(self):
        self.cargar_pauta()
        from whatsapp.models import SesionWhatsApp
        sesiones = list(SesionWhatsApp.objects.filter(usuario=self.dueno))
        resumen = res.resumen_pauta(sesiones, 'act_111', 7, hoy=HOY)
        self.assertEqual(resumen['kpis']['gasto']['valor'], Decimal('35.00'))
        self.assertEqual(resumen['kpis']['chats']['valor'], 3)
        self.assertEqual(resumen['kpis']['ventas']['valor'], 1)
        self.assertEqual(resumen['kpis']['costo_chat']['valor'], Decimal('10.00'))
        self.assertEqual(resumen['kpis']['costo_venta']['valor'], Decimal('30.00'))
        self.assertEqual(resumen['kpis']['valor'], '150,00')
        self.assertEqual(resumen['sin_chats'], '5,00')
        self.assertEqual(resumen['grafico']['dias'][-1], (HOY - timedelta(days=1)).strftime('%d/%m'))
        self.assertEqual(resumen['grafico']['gasto'][-3:], [None, 10.0, 25.0])
        self.assertEqual(resumen['grafico']['gasto'][-2:], [10.0, 25.0])
        self.assertIsNone(resumen['grafico']['gasto'][-3])
        self.assertIsNone(resumen['grafico']['chats'][-3])
        self.assertEqual(resumen['grafico']['chats'][-2], 3)
        campanas = {f['nombre']: f for f in resumen['campanas']}
        self.assertEqual(campanas['Campaña 7001']['chats_meta'], 7)
        self.assertIsNone(campanas['Campaña 7002']['chats_meta'])
        self.assertTrue(campanas['Campaña 7001']['pocos'])

    def test_pantalla_de_pauta_y_avisos(self):
        self.cargar_pauta()
        from whatsapp.models import MetricaCuentaDia
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno)))
        self.assertIn('act_111', texto)
        self.assertNotIn('act_222', texto)
        self.assertNotIn('777', texto)
        self.assertIn('act_333', texto)
        self.assertIn('Conecta tu cuenta publicitaria', texto)
        self.assertIn('35,00', texto)
        self.assertNotIn('Falta permiso:', texto)
        MetricaCuentaDia.objects.create(sesion=self.wa, fuente='pauta', red='meta', fecha=HOY, gasto=None, estado='sin_permiso',
                                        motivo='La cuenta publicitaria no dio permiso para leer sus anuncios (ads_read).',
                                        capturado_en=timezone.now() + timedelta(minutes=1))
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno)))
        self.assertIn('Falta permiso: La cuenta publicitaria no dio permiso', texto)
        respuesta = vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno, action='csv', que='anuncios'))
        filas = list(csv.reader(io.StringIO(respuesta.content.decode('utf-8-sig'))))
        self.assertEqual(filas[0][:3], ['Anuncio', 'Gasto USD', 'Chats'])
        self.assertEqual({f[0] for f in filas[1:]}, {'Anuncio 9001', 'Anuncio 9002'})

    def test_id_de_cuenta_publicitaria_invalido_se_explica_y_no_cuenta_como_ajena(self):
        from whatsapp.models import ConfigMeta, SesionWhatsApp
        self.cargar_pauta()
        mal = SesionWhatsApp.objects.create(nombre='WA mal escrita', numero='wa-mal', session_id='wa-mal-s', usuario=self.dueno,
                                            proveedor='meta', estado='conectado')
        ConfigMeta.objects.create(sesion=mal, waba_id='w8', phone_number_id='8', access_token='T8', ad_account_id='admin')
        sesiones = list(SesionWhatsApp.objects.filter(usuario=self.dueno))
        _visibles, ajenas, _sin_token = res.cuentas_publicitarias(sesiones)
        self.assertNotIn('act_admin', ajenas)
        self.assertEqual([(c.valor, c.cuenta) for c in res.cuentas_invalidas(sesiones)], [('admin', 'WA mal escrita')])
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno)))
        self.assertIn('«admin»', texto)
        self.assertIn('no es un ID válido', texto)

    def test_act_copiado_de_otro_cliente_no_muestra_cifras(self):
        from whatsapp.models import ConfigMeta, MetricaAnuncioDia, SesionWhatsApp
        self.cargar_pauta()
        copia = SesionWhatsApp.objects.create(nombre='WA copia', numero='wa-copia', session_id='wa-copia-s', usuario=self.dueno,
                                              proveedor='meta', estado='conectado')
        ConfigMeta.objects.create(sesion=copia, waba_id='w9', phone_number_id='9', access_token='T9', ad_account_id='act_222')
        MetricaAnuncioDia.objects.create(sesion=self.wa_ajena, cuenta_publicitaria='act_111', anuncio_id='9777', fecha=HOY - timedelta(days=1),
                                         gasto=Decimal('500.00'), moneda='USD', anuncio_nombre='ANUNCIO-AJENO')
        visibles, ajenas, _sin_token = res.cuentas_publicitarias(list(SesionWhatsApp.objects.filter(usuario=self.dueno)))
        self.assertEqual((visibles, ajenas), (['act_111'], ['act_222']))
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno, cuenta_publicitaria='act_222')))
        self.assertIn('no se lee desde tus cuentas', texto)
        for ajeno in ('777', '9900', 'ANUNCIO-AJENO', '500,00'):
            self.assertNotIn(ajeno, texto)
        self.assertIn('35,00', texto)
        for que in ('campanas', 'anuncios'):
            contenido = vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno, action='csv', que=que,
                                                             cuenta_publicitaria='act_222')).content.decode('utf-8-sig')
            for ajeno in ('777', '9900', 'ANUNCIO-AJENO', '500'):
                self.assertNotIn(ajeno, contenido)
        solo_copia = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.otro)))
        self.assertIn('777,00', solo_copia)

    def test_kpis_sin_chats_ni_ventas(self):
        from whatsapp.models import HistorialEtapaPipeline, ToqueCampana
        self.cargar_pauta()
        ToqueCampana.objects.all().delete()
        HistorialEtapaPipeline.objects.all().delete()
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno)))
        self.assertIn('<span class="rr-nomide">Sin chats</span>', texto)
        self.assertIn('<span class="rr-nomide">Sin ventas</span>', texto)
        self.assertNotIn('>Sin datos<', texto)

    def test_guardar_cuenta_publicitaria_exige_que_se_pueda_leer(self):
        import json
        from whatsapp import view_sesiones
        from whatsapp.models import ConfigMeta
        from whatsapp.services_ads import MetaAdsService

        def guardar(cuenta):
            request = self.fabrica.post('/whatsapp/sesiones/', {'action': 'ads_guardar_config', 'sesion_id': self.wa.pk,
                                                               'ad_account_id': cuenta})
            request.user = self.dueno
            return json.loads(view_sesiones._accion_ads_guardar_config(request).content)

        with mock.patch.object(view_sesiones, 'log'), \
                mock.patch.object(MetaAdsService, 'probar_conexion', return_value={'error': True, 'codigo': 10, 'message': 'x'}) as probar:
            respuesta = guardar('act_222')
        self.assertTrue(respuesta['error'])
        self.assertEqual(respuesta['message'], view_sesiones.CUENTA_PUBLICITARIA_NO_VALIDA)
        self.assertEqual(ConfigMeta.objects.get(sesion=self.wa).ad_account_id, '111')
        probar.assert_called_once()
        with mock.patch.object(view_sesiones, 'log'), mock.patch.object(
                MetaAdsService, 'probar_conexion', return_value={'error': True, 'message': 'Error de red al consultar (ConnectionError).'}):
            respuesta = guardar('act_222')
        self.assertEqual(respuesta['message'], view_sesiones.CUENTA_PUBLICITARIA_SIN_RESPUESTA)
        self.assertEqual(ConfigMeta.objects.get(sesion=self.wa).ad_account_id, '111')
        with mock.patch.object(view_sesiones, 'log'), mock.patch.object(
                MetaAdsService, 'probar_conexion', return_value={'error': True, 'codigo': 100, 'message': 'x'}):
            self.assertEqual(guardar('act_222')['message'], view_sesiones.CUENTA_PUBLICITARIA_NO_VALIDA)
        with mock.patch.object(view_sesiones, 'log'), \
                mock.patch.object(MetaAdsService, 'probar_conexion', return_value={'error': False}):
            self.assertFalse(guardar('act_999')['error'])
        self.assertEqual(ConfigMeta.objects.get(sesion=self.wa).ad_account_id, 'act_999')
        with mock.patch.object(view_sesiones, 'log'), mock.patch.object(MetaAdsService, 'probar_conexion') as probar:
            self.assertFalse(guardar('act_999')['error'])
            self.assertFalse(guardar('')['error'])
        probar.assert_not_called()

    def test_pauta_con_el_diseno_de_plantillas_meta_sin_titulo_repetido(self):
        self.cargar_pauta()
        with mock.patch.object(vista, 'render', wraps=vista.render) as pintar:
            texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno)))
        datos = pintar.call_args[0][2]
        self.assertEqual((datos['titulo'], datos['descripcion']), ('Resultados de pauta', vista.DESCRIPCION_PAUTA))
        self.assertNotIn('<h2 class="h4 fw-bold mb-1">Resultados de pauta</h2>', texto)
        self.assertNotIn('pp-page', texto)
        self.assertNotIn('<h3 class="pp-section-title">', texto)
        for pieza in ('alert alert-info', 'card-header-tabs', 'thead class="table-light"', 'table table-hover',
                      '/static/css/whatsapp/pauta.css?v'):
            self.assertIn(pieza, texto)
        self.assertNotIn('btn-outline', texto)
        for plantilla in ('pauta.html', '_tabla_pauta.html'):
            with open(vista.__file__.rsplit('/', 1)[0] + f'/templates/whatsapp/resultados/{plantilla}', encoding='utf-8') as archivo:
                self.assertNotIn('btn-light', archivo.read(), plantilla)
        vacio = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.supervisor)))
        self.assertIn('pauta-vacio', vacio)

    def test_pauta_sin_cuenta_publicitaria(self):
        texto = self.html(vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.supervisor)))
        self.assertIn('Conecta tu cuenta publicitaria de Meta', texto)

    def test_cliente_no_ve_claves_ni_costos_de_ia(self):
        self.cargar_pauta()
        for respuesta in (vista.resultados_red(self.peticion(vista.URL_RED, self.dueno)),
                          vista.resultados_pauta(self.peticion(vista.URL_PAUTA, self.dueno))):
            texto = self.html(respuesta)
            for prohibido in ('access_token', 'Costo de IA', 'tokens de IA', 'api_key', 'Uso y costos'):
                self.assertNotIn(prohibido, texto)

    def test_rutas_y_menu(self):
        from django.urls import resolve
        from seguridad import etapas
        from seguridad.perfiles import es_ruta_administrativa
        for ruta, funcion in ((vista.URL_RED, vista.resultadosRedView), (vista.URL_PAUTA, vista.resultadosPautaView),
                              (vista.URL_RED_ADMIN, vista.resultadosRedView), (vista.URL_PAUTA_ADMIN, vista.resultadosPautaView)):
            self.assertIs(resolve(ruta).func, funcion)
        self.assertEqual(etapas.seccion_de_url(vista.URL_RED), etapas.ANALITICAS)
        self.assertEqual(etapas.seccion_de_url(vista.URL_PAUTA), etapas.CAMPANAS)
        self.assertTrue(es_ruta_administrativa(vista.URL_RED_ADMIN, etapas.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.assertFalse(es_ruta_administrativa(vista.URL_RED, etapas.PANTALLAS_SOLO_ADMINISTRATIVAS))
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertEqual(seccion_de_semilla(vista.URL_PAUTA_ADMIN)['nombre'], 'Resultados de clientes')

    def test_run_checks_sin_errores(self):
        from django.core import checks
        self.assertEqual([m for m in checks.run_checks() if m.level >= checks.ERROR], [])
