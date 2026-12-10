"""Pruebas de la trazabilidad del consumo de IA por usuario: `ConsumoTokenIA.save` (usuario, ventana, acción y costo
congelado), unidades de imágenes y video, y la pestaña «Consumo por usuario» del Centro de IA
(crm/consumo_usuarios.py, crm/view_centro_ia_uso.py). Base SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import json
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.db import connection  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core.custom_middleware import RequestMiddleware  # noqa: E402
from crm import consumo_usuarios, costos_ia, view_centro_ia_uso as vista  # noqa: E402
from crm.models import ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA  # noqa: E402

_entorno = {}
SECRETO = 'TEXTO-PRIVADO-DEL-PROMPT-7731'


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def crear(nombre, **extra):
    return Usuario.objects.create(username=nombre, first_name=nombre.title(), email=f'{nombre}@ejemplo.com', **extra)


def en_peticion(usuario, ruta, funcion):
    """Corre `funcion` dentro de `RequestMiddleware`, como si la pidiera `usuario` en `ruta`."""
    resultado = {}
    peticion = RequestFactory().post(ruta)
    peticion.user = usuario
    peticion.session = {}

    def vista_falsa(request):
        resultado['valor'] = funcion()
        return HttpResponse('ok')

    RequestMiddleware(vista_falsa)(peticion)
    return resultado['valor']


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        costos_ia.limpiar_cache_precios()
        cls.admin = crear('jefe', is_superuser=True, is_staff=True)
        cls.ana = crear('ana', is_staff=True)
        cls.beto = crear('beto', is_staff=True)
        cls.marca = PerfilNegocioIA.objects.create(usuario=cls.ana, nombre_empresa='Panadería Sol')
        cls.clave = ApiKeyIA.objects.create(perfil=cls.marca, descripcion='sk-x', alias='Clave OpenAI', proveedor=3)
        cls.clave_img = ApiKeyIA.objects.create(descripcion='mm', alias='Imágenes', proveedor=9, modelo='image-01')
        cls.clave_vid = ApiKeyIA.objects.create(descripcion='mm', alias='Video', proveedor=9, modelo='MiniMax-H3-Lite')

    def nuevo(self, **extra):
        datos = {'apikey': self.clave, 'modelo': 'gpt-4o-mini', 'tokens_entrada': 1000, 'tokens_salida': 500,
                 'tokens_total': 1500, 'origen': 'chat_crm', 'prompt_full': SECRETO, 'respuesta_full': SECRETO,
                 'mensaje_usuario': SECRETO, 'prompt_preview': SECRETO}
        datos.update(extra)
        return ConsumoTokenIA.objects.create(**datos)

    def post(self, usuario, datos):
        peticion = RequestFactory().post('/crm/centro-ia/uso/', datos)
        peticion._dont_enforce_csrf_checks = True
        peticion.user = usuario
        peticion.session = {}
        peticion._messages = mock.MagicMock()
        return peticion


class TrazabilidadTest(Base):
    def test_con_peticion_toma_usuario_y_ventana_sin_parametros(self):
        consumo = en_peticion(self.ana, '/crm/chat-agente/?agente=3&x=1', self.nuevo)
        consumo.refresh_from_db()
        self.assertEqual(consumo.usuario_id, self.ana.id)
        self.assertEqual(consumo.ventana, '/crm/chat-agente/')
        self.assertEqual(consumo.accion, 'chat_crm')

    def test_sin_peticion_queda_como_sistema(self):
        consumo = self.nuevo(origen='resumidor')
        consumo.refresh_from_db()
        self.assertIsNone(consumo.usuario_id)
        self.assertEqual(consumo.ventana, '')
        self.assertEqual(consumo.accion, 'resumidor')

    def test_usuario_anonimo_no_se_guarda_pero_la_ventana_si(self):
        consumo = en_peticion(AnonymousUser(), '/api/ia/consultar/', self.nuevo)
        self.assertIsNone(consumo.usuario_id)
        self.assertEqual(consumo.ventana, '/api/ia/consultar/')

    def test_los_valores_dados_no_se_pisan(self):
        consumo = en_peticion(self.ana, '/crm/x/', lambda: self.nuevo(usuario=self.beto, ventana='/otra/',
                                                                       accion='probar'))
        self.assertEqual((consumo.usuario_id, consumo.ventana, consumo.accion), (self.beto.id, '/otra/', 'probar'))

    def test_si_leer_la_peticion_falla_igual_se_guarda(self):
        with mock.patch('core.custom_middleware.get_current_request', side_effect=RuntimeError('x')):
            consumo = self.nuevo()
        self.assertTrue(ConsumoTokenIA.objects.filter(pk=consumo.pk).exists())
        self.assertIsNone(consumo.usuario_id)
        self.assertIsNotNone(consumo.costo_usd)

    def test_si_el_costo_falla_igual_se_guarda(self):
        with mock.patch.object(costos_ia, 'costo_desde_consumo', side_effect=RuntimeError('x')):
            consumo = self.nuevo()
        consumo.refresh_from_db()
        self.assertIsNone(consumo.costo_usd)

    def test_ruta_larga_se_recorta(self):
        consumo = en_peticion(self.ana, '/' + 'a' * 300, self.nuevo)
        self.assertEqual(len(consumo.ventana), 200)

    def test_no_agrega_consultas_al_guardar(self):
        costos_ia.precios_en_base()
        en_peticion(self.ana, '/crm/x/', self.nuevo)
        with CaptureQueriesContext(connection) as consultas:
            en_peticion(self.ana, '/crm/x/', self.nuevo)
        self.assertEqual(len([c for c in consultas if c['sql'].startswith('INSERT')]), 1)
        self.assertEqual(len([c for c in consultas if c['sql'].startswith('SELECT')]), 0)


class CostoCongeladoTest(Base):
    def test_el_costo_se_congela_al_guardar(self):
        consumo = self.nuevo(tokens_entrada=1_000_000, tokens_salida=1_000_000, tokens_total=2_000_000)
        consumo.refresh_from_db()
        self.assertEqual(consumo.costo_usd, Decimal('0.750000'))
        with mock.patch.dict(costos_ia.PRECIOS_USD_POR_MILLON, {'gpt-4o-mini': (10.0, 10.0)}):
            consumo.save()
        consumo.refresh_from_db()
        self.assertEqual(consumo.costo_usd, Decimal('0.750000'))

    def test_el_costo_dado_se_respeta(self):
        consumo = self.nuevo(costo_usd=Decimal('1.5'))
        consumo.refresh_from_db()
        self.assertEqual(consumo.costo_usd, Decimal('1.500000'))

    def test_imagenes_se_cobran_por_imagen(self):
        from agents_ai import generacion_imagen
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            en_peticion(self.ana, '/crm/mi-equipo/', lambda: generacion_imagen.registrar_consumo(
                self.clave_img, imagenes=2, perfil_id=self.marca.id))
        consumo = ConsumoTokenIA.objects.get(apikey=self.clave_img)
        self.assertEqual((consumo.unidad, consumo.unidades, consumo.accion), ('imagen', Decimal('2.000'), 'generar_imagen'))
        self.assertEqual(consumo.costo_usd, Decimal('0.007000'))
        self.assertEqual(consumo.usuario_id, self.ana.id)

    def test_video_se_cobra_por_segundo(self):
        from agents_ai import generacion_video
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            generacion_video.registrar_consumo(self.clave_vid, segundos=6)
        consumo = ConsumoTokenIA.objects.get(apikey=self.clave_vid)
        self.assertEqual((consumo.unidad, consumo.unidades, consumo.accion), ('segundo', Decimal('6.000'), 'generar_video'))
        self.assertEqual(consumo.costo_usd, Decimal('0.240000'))
        self.assertIsNone(consumo.usuario_id)

    def test_precio_por_unidad(self):
        self.assertEqual(costos_ia.precio_por_unidad('MiniMax-Hailuo-02', 'segundo'), 0.045)
        self.assertIsNone(costos_ia.precio_por_unidad('image-01', 'segundo'))
        self.assertIsNone(costos_ia.precio_por_unidad('gpt-4o', 'imagen'))
        self.assertAlmostEqual(costos_ia.costo_unidades('modelo-raro', 'imagen', 3, 0, 3000),
                               costos_ia.costo_usd('modelo-raro', 0, 3000))

    def test_una_fila_editable_manda_sobre_el_precio_por_unidad(self):
        with mock.patch.object(costos_ia, 'precios_en_base', return_value={'image-01': (0.0, 10.0)}):
            self.assertAlmostEqual(costos_ia.costo_unidades('image-01', 'imagen', 2, 0, 2000), 0.02)


class PestanaTest(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.hoy = date.today()
        ahora = datetime.now()

        def fila(usuario, ventana, dias=0, modelo='gpt-4o-mini', origen='chat_crm', viejo=False, **extra):
            c = ConsumoTokenIA.objects.create(
                apikey=cls.clave, modelo=modelo, tokens_entrada=1000, tokens_salida=500, tokens_total=1500,
                origen=origen, usuario=usuario, ventana=ventana, prompt_full=SECRETO, prompt_preview=SECRETO, **extra)
            cambios = {'fecha': ahora - timedelta(days=dias)}
            if viejo:
                cambios.update(accion='', costo_usd=None, ventana='')
            ConsumoTokenIA.objects.filter(pk=c.pk).update(**cambios)
            return c

        fila(cls.ana, '/crm/chat-agente/', perfil=cls.marca)
        fila(cls.ana, '/crm/chat-agente/', dias=1, perfil=cls.marca)
        fila(cls.ana, '/crm/mi-equipo/', modelo='gpt-4o', origen='contenido')
        fila(cls.beto, '/crm/centro-ia/claves/')
        fila(None, '', origen='resumidor')
        fila(None, '', viejo=True)
        fila(cls.beto, '/crm/chat-agente/', dias=60)

    def filtros(self, **datos):
        datos.setdefault('periodo', '30')
        return consumo_usuarios.leer_filtros(datos, hoy=self.hoy)

    def grupos(self, **datos):
        return {g['nombre']: g for g in consumo_usuarios.resumen(self.filtros(**datos))['grupos']}

    def test_agrupa_por_usuario_con_sistema_y_sin_dato(self):
        g = self.grupos()
        self.assertEqual(set(g), {'Ana', 'Beto', 'Sistema', 'Sin dato'})
        self.assertEqual((g['Ana']['llamadas'], g['Ana']['entrada'], g['Ana']['salida']), (3, 3000, 1500))
        self.assertEqual(g['Beto']['llamadas'], 1)
        esperado = 2 * costos_ia.costo_usd('gpt-4o-mini', 1000, 500) + costos_ia.costo_usd('gpt-4o', 1000, 500)
        self.assertAlmostEqual(g['Ana']['costo'], esperado, places=6)
        self.assertEqual(g['Ana']['estimadas'], 0)
        self.assertEqual(g['Sin dato']['estimadas'], 1)
        self.assertAlmostEqual(g['Sin dato']['costo'], costos_ia.costo_usd('gpt-4o-mini', 1000, 500), places=6)

    def test_filtros(self):
        self.assertEqual(set(self.grupos(marca=str(self.marca.id))), {'Ana'})
        self.assertEqual(self.grupos(marca=str(self.marca.id))['Ana']['llamadas'], 2)
        self.assertEqual(set(self.grupos(usuario=str(self.beto.id))), {'Beto'})
        self.assertEqual(set(self.grupos(usuario='sistema')), {'Sistema'})
        self.assertEqual(set(self.grupos(usuario='sin_dato')), {'Sin dato'})
        self.assertEqual(self.grupos(ventana='chat-agente')['Ana']['llamadas'], 2)
        self.assertEqual(set(self.grupos(accion='contenido')), {'Ana'})
        self.assertEqual(set(self.grupos(modelo='gpt-4o-mini')), {'Ana', 'Beto', 'Sistema', 'Sin dato'})
        self.assertEqual(self.grupos(modelo='gpt-4o-mini')['Ana']['llamadas'], 2)
        hace_60 = (self.hoy - timedelta(days=60)).isoformat()
        self.assertEqual(self.grupos(periodo='rango', desde=hace_60, hasta=hace_60)['Beto']['llamadas'], 1)

    def test_filtros_invalidos_vuelven_al_defecto(self):
        f = consumo_usuarios.leer_filtros({'periodo': 'siempre', 'desde': 'nada', 'marca': 'x', 'usuario': '1; drop',
                                           'pagina': '-3'}, hoy=self.hoy)
        self.assertEqual((f['periodo'], f['desde'], f['hasta'], f['incluye_hoy']), ('hoy', self.hoy, self.hoy, True))
        self.assertEqual((f['marca'], f['usuario'], f['pagina']), (None, '', 1))

    def test_periodos_rapidos(self):
        hoy = date(2026, 12, 5)

        def rango(**datos):
            f = consumo_usuarios.leer_filtros(datos, hoy=hoy)
            return f['desde'], f['hasta'], f['incluye_hoy']

        self.assertEqual(rango(), (hoy, hoy, True))
        self.assertEqual(rango(periodo='ayer'), (date(2026, 12, 4), date(2026, 12, 4), False))
        self.assertEqual(rango(periodo='7'), (date(2026, 11, 29), hoy, True))
        self.assertEqual(rango(periodo='30'), (date(2026, 11, 6), hoy, True))
        self.assertEqual(rango(periodo='mes'), (date(2026, 12, 1), hoy, True))
        self.assertEqual(rango(periodo='rango', desde='2026-11-20', hasta='2026-11-10'),
                         (date(2026, 11, 10), date(2026, 11, 20), False))
        self.assertEqual(rango(periodo='rango'), (hoy, hoy, True))

    def test_por_defecto_solo_hoy(self):
        r = consumo_usuarios.resumen(consumo_usuarios.leer_filtros({}, hoy=self.hoy))
        self.assertEqual(r['total']['llamadas'], 5)
        self.assertEqual(r['total']['llamadas'], r['hoy']['total']['llamadas'])

    def test_franja_de_hoy_por_hora_aunque_se_mire_otro_periodo(self):
        medianoche = datetime.combine(self.hoy, datetime.min.time())
        for minutos in (3 * 60 + 10, 3 * 60 + 50, 23 * 60 + 59):
            c = ConsumoTokenIA.objects.create(apikey=self.clave, modelo='gpt-4o-mini', tokens_entrada=100,
                                              tokens_salida=100, usuario=self.beto, origen='plantilla')
            ConsumoTokenIA.objects.filter(pk=c.pk).update(fecha=medianoche + timedelta(minutes=minutos))
        antes = ConsumoTokenIA.objects.create(apikey=self.clave, modelo='gpt-4o-mini', tokens_entrada=999,
                                              usuario=self.beto, origen='plantilla')
        ConsumoTokenIA.objects.filter(pk=antes.pk).update(fecha=medianoche - timedelta(seconds=1))
        hoy = consumo_usuarios.resultados(self.filtros(periodo='ayer', accion='plantilla'))['hoy']
        self.assertEqual(len(hoy['horas']), 24)
        self.assertEqual((hoy['horas'][3]['tokens'], hoy['horas'][3]['llamadas']), (400, 2))
        self.assertEqual(hoy['horas'][23]['tokens'], 200)
        self.assertEqual(hoy['horas'][3]['nivel'], consumo_usuarios.NIVELES_BARRA)
        self.assertEqual(hoy['horas'][1]['nivel'], 0)
        self.assertEqual((hoy['total']['tokens'], hoy['total']['llamadas']), (600, 3))
        self.assertAlmostEqual(hoy['total']['costo'], 3 * costos_ia.costo_usd('gpt-4o-mini', 100, 100), places=6)

    def test_detalle_y_sin_dato(self):
        r = consumo_usuarios.resumen(self.filtros())
        self.assertEqual(r['pagina'].paginator.count, 6)
        viejo = [d for d in r['detalle'] if d['usuario'] == 'Sin dato'][0]
        self.assertEqual((viejo['ventana'], viejo['estimado']), ('Sin dato', True))
        sistema = [d for d in r['detalle'] if d['usuario'] == 'Sistema'][0]
        self.assertEqual((sistema['accion'], sistema['estimado']), ('Resumen de conversacion', False))

    def test_paginacion(self):
        with mock.patch.object(consumo_usuarios, 'POR_PAGINA', 4):
            r = consumo_usuarios.resumen(self.filtros(pagina='2'))
        self.assertEqual((r['pagina'].number, len(r['detalle'])), (2, 2))

    def test_consultas_fijas_y_sin_textos(self):
        costos_ia.precios_en_base()
        with self.assertNumQueries(6), CaptureQueriesContext(connection) as consultas:
            consumo_usuarios.resumen(self.filtros())
        for c in consultas:
            for campo in ('prompt_full', 'respuesta_full', 'mensaje_usuario', 'prompt_preview'):
                self.assertNotIn(campo, c['sql'])
        for i in range(30):
            ConsumoTokenIA.objects.create(apikey=self.clave, modelo='gpt-4o-mini', tokens_entrada=1, tokens_salida=1,
                                          tokens_total=2, usuario=crear(f'extra{i}'))
        with self.assertNumQueries(6):
            consumo_usuarios.resumen(self.filtros())

    def test_en_vivo_pocas_consultas_y_solo_resultados(self):
        costos_ia.precios_en_base()
        peticion = self.post(self.admin, {'action': 'consumo_por_usuario_vivo', 'periodo': '30'})
        with self.assertNumQueries(4), CaptureQueriesContext(connection) as consultas:
            respuesta = vista.consumo_por_usuario_vivo(peticion)
        self.assertEqual(respuesta.status_code, 200)
        datos = json.loads(respuesta.content)
        self.assertEqual(datos['total']['llamadas'], 6)
        self.assertEqual(datos['hoy']['llamadas'], 5)
        self.assertTrue(datos['incluye_hoy'])
        self.assertNotIn('ciaPuForm', datos['html'])
        self.assertIn('cia-pu-horas', datos['html'])
        for c in consultas:
            self.assertNotIn('prompt_full', c['sql'])
        for i in range(20):
            ConsumoTokenIA.objects.create(apikey=self.clave, modelo='gpt-4o-mini', tokens_entrada=1,
                                          usuario=crear(f'vivo{i}'))
        with self.assertNumQueries(4):
            vista.consumo_por_usuario_vivo(self.post(self.admin, {'periodo': '30'}))
        self.assertEqual(vista.consumo_por_usuario_vivo(self.post(self.ana, {})).status_code, 403)

    def test_html_de_la_pestana(self):
        respuesta = vista.consumo_por_usuario(self.post(self.admin, {'action': 'consumo_por_usuario', 'periodo': '30'}))
        self.assertEqual(respuesta.status_code, 200)
        html = json.loads(respuesta.content)['html']
        for texto in ('Ana', 'Sistema', 'Sin dato', 'estimado', '/crm/chat-agente/', 'consumo_por_usuario_csv',
                      'csrfmiddlewaretoken', 'ciaPuVivo', 'ciaPuPeriodoayer', 'cia-pu-horas', 'cia-pu-num'):
            self.assertIn(texto, html, texto)
        self.assertNotIn(SECRETO, html)
        self.assertNotIn('btn-outline', html)

    def test_csv_del_detalle_filtrado(self):
        respuesta = vista.consumo_por_usuario_csv(self.post(self.admin, {
            'action': 'consumo_por_usuario_csv', 'periodo': '30', 'usuario': str(self.ana.id)}))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('attachment;', respuesta['Content-Disposition'])
        lineas = respuesta.content.decode('utf-8-sig').strip().splitlines()
        self.assertEqual(len(lineas), 4)
        self.assertTrue(lineas[0].startswith('Fecha,Usuario,Ventana'))
        self.assertTrue(all(',Ana,' in linea for linea in lineas[1:]))
        self.assertNotIn(SECRETO, respuesta.content.decode('utf-8-sig'))

    def test_csv_neutraliza_formulas(self):
        malo = crear('malo')
        malo.first_name = '=HYPERLINK("x")'
        malo.save()
        ConsumoTokenIA.objects.create(apikey=self.clave, modelo='gpt-4o-mini', usuario=malo, tokens_entrada=1)
        respuesta = vista.consumo_por_usuario_csv(self.post(self.admin, {'usuario': str(malo.id)}))
        self.assertIn("'=HYPERLINK", respuesta.content.decode('utf-8-sig').upper())

    def test_solo_administrador(self):
        for funcion in (vista.consumo_por_usuario, vista.consumo_por_usuario_csv):
            self.assertEqual(funcion(self.post(self.ana, {})).status_code, 403)
        from crm.view_centro_ia import contexto_pestanas
        self.assertIn('por_usuario', contexto_pestanas('/crm/centro-ia/uso/', True)['pestanas'])
        self.assertNotIn('por_usuario', contexto_pestanas('/crm/centro-ia/uso/', False)['pestanas'])
        self.assertNotIn('por_usuario', contexto_pestanas('/crm/centro-ia/', False)['pestanas'])

    def test_plantilla_principal_lleva_la_pestana_solo_para_admin(self):
        from types import SimpleNamespace
        from crm.view_centro_ia import contexto_pestanas
        ruta = '/crm/centro-ia/uso/'

        def pantalla(es_admin):
            contexto = {
                'request': SimpleNamespace(user=self.admin, path=ruta, get_full_path=lambda: ruta, session={}),
                'grupos': [], 'modulos_id': [], 'ruta_val': ruta, 'group': '', 'fecha_session_expira': 3600,
                'csrf_token': 'prueba', 'es_admin_ia': es_admin, 'keys': [], 'agentes': [],
                'agentes_vectorizables': [], 'parametros': [], 'plataforma_comportamiento': [],
                'plataforma_limites': [], 'alertas_claves': [], 'alertas_destinatarios': []}
            contexto.update(contexto_pestanas(ruta, es_admin))
            return render_to_string('crm/centro_ia/index.html', contexto)

        con, sin = pantalla(True), pantalla(False)
        for marca in ('id="ciaPorUsuario"', 'data-bs-target="#ciaPorUsuario"'):
            self.assertIn(marca, con)
            self.assertNotIn(marca, sin)
        self.assertIn('/static/js/crm/centro_ia_consumo_usuarios.js?v1.1', con)
