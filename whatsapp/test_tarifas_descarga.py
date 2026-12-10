"""«Actualizar desde Meta» de Tarifas Meta (`whatsapp/tarifas_descarga.py`, action `actualizar_desde_meta` de
`whatsapp/view_tarifas.py` y `cron_jobs/actualizar_tarifas_meta.py`). La descarga va simulada: nunca sale a la red.
SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_tarifas_descarga
"""
import io
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from urllib.parse import quote

import requests
from django.core.cache import cache
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, SimpleTestCase
from openpyxl import Workbook

from whatsapp import tarifas_descarga as td
from whatsapp import tarifas_oficiales as oficiales
from whatsapp import view_tarifas as vista
from whatsapp.test_costos_clientes import BaseMemoria

ARCHIVO_VIGENTE = 'https://scontent-bos5-1.xx.fbcdn.net/v/t39.8562-6/1_n.csv?_nc_cat=1&oh=a'
ARCHIVO_FUTURO = 'https://scontent-bos5-1.xx.fbcdn.net/v/t39.8562-6/2_n.csv?_nc_cat=2&oh=b'
BASE = oficiales.leer(oficiales.archivo_mas_reciente())
MERCADOS = [m['mercado'] for m in BASE['tarjetas'][0]['mercados']]


def enlace(url, texto):
    return f'<a class="x" href="https://l.facebook.com/l.php?u={quote(url, safe="")}&amp;h=AT0" target="_blank">{texto}</a>'


def pagina(*enlaces):
    return ('<html><body><h2>Rate cards</h2><table><tr><td>USD</td><td>' + ''.join(enlaces) +
            '</td></tr></table><a href="#volume-tiers">volume tiers</a></body></html>').encode()


PAGINA = pagina(enlace(ARCHIVO_VIGENTE, 'USD list rates'), enlace('https://scontent.xx.fbcdn.net/v/3_n.csv', 'USD volume tiers'),
                enlace(ARCHIVO_FUTURO, 'USD rates effective Jan. 1, 2027'))


def planilla(titulo='Cost per message in USD on the WhatsApp Business Platform, effective October 1, 2026',
             cambios=None, extra=(), moneda='USD'):
    """XLSX como el de Meta: título con la vigencia, notas, encabezado y una fila por mercado de la tarjeta base."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'List rates'
    hoja.append([titulo])
    hoja.append(['We charge on a per-message basis on the WhatsApp Business Platform. Learn more here:', None, None,
                 None, 'https://developers.facebook.com/docs/whatsapp/pricing'])
    hoja.append(['Market', 'Currency', 'Marketing', 'Utility', 'Authentication', 'Authentication-\nInternational',
                 'Service', 'Meta Business Agent'])
    for mercado in BASE['tarjetas'][0]['mercados']:
        precios = {**mercado['precios'], **(cambios or {}).get(mercado['mercado'], {})}
        fila = [mercado['mercado'], moneda]
        for clave in ('MARKETING', 'UTILITY', 'AUTHENTICATION', 'AUTENTICACION_INTERNACIONAL', 'SERVICIO'):
            fila.append(float(precios[clave]) if precios.get(clave) is not None else 'n/a')
        hoja.append(fila + ['$2.00 USD / 1 M (million) tokens'])
    for fila in extra:
        hoja.append(list(fila))
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


class Respuesta:
    def __init__(self, url, contenido, estado=200):
        self.url, self.status_code, self._contenido = url, estado, contenido

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, tamano):
        for i in range(0, len(self._contenido), tamano):
            yield self._contenido[i:i + tamano]


class MetaFalsa:
    """Sustituto de `requests.get`: responde la página y los archivos de `respuestas`, y anota cada URL pedida."""

    def __init__(self, respuestas):
        self.respuestas, self.pedidas = respuestas, []

    def __call__(self, url, **opciones):
        self.pedidas.append(url)
        assert opciones['timeout'] == td.TIEMPO and opciones['stream'] is True
        respuesta = self.respuestas[url.split('#')[0]]
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta if isinstance(respuesta, Respuesta) else Respuesta(url, respuesta)


def meta(vigente=None, futura=None, pagina_html=PAGINA):
    return MetaFalsa({td.URL_PRECIOS: Respuesta('https://developers.facebook.com/documentation/business-messaging/'
                                                'whatsapp/pricing', pagina_html) if isinstance(pagina_html, bytes)
                      else pagina_html,
                      ARCHIVO_VIGENTE: planilla() if vigente is None else vigente,
                      ARCHIVO_FUTURO: (planilla('Cost per message in USD on the WhatsApp Business Platform, effective '
                                                'January 1, 2027', {'Colombia': {'UTILITY': '0.002'}})
                                       if futura is None else futura)})


class LecturaTest(SimpleTestCase):
    def test_enlaces_de_la_pagina(self):
        hallados = td.enlaces(PAGINA.decode())
        self.assertEqual(hallados, [('USD list rates', ARCHIVO_VIGENTE),
                                    ('USD rates effective Jan. 1, 2027', ARCHIVO_FUTURO)])
        ajeno = pagina(enlace('https://malo.example.com/1.csv', 'USD list rates'))
        with self.assertRaisesMessage(td.ErrorTarifas, 'ya no tiene el enlace «USD list rates»'):
            td.enlaces(ajeno.decode())

    def test_planilla_vigencia_y_precios(self):
        leida = td.leer_planilla(planilla())
        self.assertEqual(leida['vigencia_desde'], date(2026, 10, 1))
        precios = dict(leida['mercados'])
        self.assertEqual(precios['Rest of Latin America']['MARKETING'], '0.074')
        self.assertIsNone(precios['Argentina']['AUTENTICACION_INTERNACIONAL'])
        self.assertEqual([m for m, _p in leida['mercados']], MERCADOS)
        self.assertEqual(td.leer_planilla(planilla('… effective Jan. 1, 2027'))['vigencia_desde'], date(2027, 1, 1))

    def test_planilla_rota_o_sin_vigencia(self):
        with self.assertRaisesMessage(td.ErrorTarifas, 'no es la planilla esperada'):
            td.leer_planilla(b'Market,Currency\nArgentina,USD\n')
        with self.assertRaisesMessage(td.ErrorTarifas, 'no dice desde cuándo rige'):
            td.leer_planilla(planilla('Cost per message in USD'))
        with self.assertRaisesMessage(td.ErrorTarifas, 'no viene en USD'):
            td.leer_planilla(planilla(moneda='EUR'))

    def test_textos_del_resultado(self):
        texto = td.texto_resultado({'ok': True, 'nuevas': 24, 'cerradas': 24, 'corregidas': 0,
                                    'vigencias': ['2026-10-01', '2027-01-01'], 'sin_paises': ['Narnia']})
        self.assertEqual(texto, '24 tarifas nuevas, 24 cerradas el día previo · tarjetas vigentes desde el 01/10/2026 '
                                'y el 01/01/2027 · sin cargar (mercado nuevo, cárgalo a mano): Narnia.')
        self.assertEqual(td.texto_resultado({'ok': False, 'mensaje': 'Meta no respondió.'}), 'Meta no respondió.')


class ActualizarTest(BaseMemoria):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)

    def tarifas(self):
        from whatsapp.models import TarifaPlantillaMeta
        return TarifaPlantillaMeta.objects.filter(status=True)

    def actualizar(self, falsa, origen='boton'):
        with mock.patch('requests.get', falsa):
            return td.actualizar(origen, hoy=date(2026, 12, 10))

    def test_carga_cierra_el_dia_previo_y_es_idempotente(self):
        from whatsapp.models import TarifaPlantillaMeta
        falsa = meta()
        resultado = self.actualizar(falsa)
        self.assertEqual(falsa.pedidas, [td.URL_PRECIOS, ARCHIVO_VIGENTE, ARCHIVO_FUTURO])
        self.assertEqual((resultado['nuevas'], resultado['cerradas'], resultado['vigencias']),
                         (141 * 3 + 1, 0, ['2026-10-01', '2027-01-01']))
        colombia = TarifaPlantillaMeta.vigente('CO', 'UTILITY', date(2026, 12, 31))
        self.assertEqual((colombia.precio, colombia.vigencia_hasta), (Decimal('0.0008'), date(2026, 12, 31)))
        self.assertEqual(TarifaPlantillaMeta.vigente('CO', 'UTILITY', date(2027, 1, 1)).precio, Decimal('0.002'))
        self.assertEqual(TarifaPlantillaMeta.vigente('EC', 'MARKETING', date(2026, 12, 10)).precio, Decimal('0.074'))
        self.assertIn('descargada: 2026-12-10', TarifaPlantillaMeta.vigente('EC', 'MARKETING').notas)
        total = TarifaPlantillaMeta.objects.count()
        otra = self.actualizar(meta(), origen='cron')
        self.assertEqual((otra['nuevas'], otra['cerradas'], otra['corregidas']), (0, 0, 0))
        self.assertEqual(TarifaPlantillaMeta.objects.count(), total)
        self.assertFalse(TarifaPlantillaMeta.objects.filter(status=False).exists())
        estado = td.estado_para_pantalla(ahora=datetime.now())
        self.assertEqual((estado['ok'], estado['origen'], estado['cron_atrasado']), (True, 'automática', False))
        self.assertEqual(oficiales.leer()['fecha_descarga'], '2026-12-10')
        self.assertEqual(oficiales.info_tarjeta(hoy=date(2026, 12, 10))['fecha_descarga'], date(2026, 12, 10))

    def test_una_tarjeta_nueva_cierra_la_anterior_sin_borrar(self):
        from whatsapp.models import TarifaPlantillaMeta
        self.actualizar(meta())
        cambio = {'Rest of Latin America': {'MARKETING': '0.08'}}
        nueva = planilla('Cost per message in USD on the WhatsApp Business Platform, effective April 1, 2027', cambio)
        pagina_nueva = pagina(enlace(ARCHIVO_VIGENTE, 'USD list rates'),
                              enlace(ARCHIVO_FUTURO, 'USD rates effective April 1, 2027'))
        resultado = self.actualizar(meta(futura=nueva, pagina_html=pagina_nueva))
        paises = len(next(m for m in BASE['tarjetas'][0]['mercados'] if m['mercado'] == 'Rest of Latin America')['paises'])
        self.assertEqual((resultado['nuevas'], resultado['cerradas']), (paises + 1, paises + 1))
        colombia = TarifaPlantillaMeta.objects.get(pais='CO', categoria='UTILITY', vigencia_desde=date(2027, 1, 1))
        self.assertEqual(colombia.vigencia_hasta, date(2027, 3, 31))
        vieja = TarifaPlantillaMeta.objects.get(pais='EC', categoria='MARKETING', vigencia_desde=date(2026, 10, 1))
        self.assertEqual(vieja.vigencia_hasta, date(2027, 3, 31))
        self.assertEqual(TarifaPlantillaMeta.vigente('EC', 'MARKETING', date(2027, 4, 1)).precio, Decimal('0.08'))
        self.assertFalse(TarifaPlantillaMeta.objects.filter(status=False).exists())

    def test_mercado_desconocido_se_avisa_y_no_se_carga(self):
        resultado = self.actualizar(meta(vigente=planilla(extra=[('Narnia', 'USD', 0.5, 0.1, 0.1, 'n/a', 0.1)])))
        self.assertEqual(resultado['sin_paises'], ['Narnia'])
        self.assertIn('Narnia', td.texto_resultado(resultado))

    def test_si_meta_falla_no_escribe_nada(self):
        casos = (
            (meta(pagina_html=requests.Timeout('x')), 'Meta no respondió a tiempo'),
            (meta(pagina_html=requests.ConnectionError('x')), 'No se pudo conectar con Meta'),
            (meta(pagina_html=Respuesta(td.URL_PRECIOS, b'', 500)), 'Meta respondió 500'),
            (meta(pagina_html=Respuesta('https://malo.example.com/', PAGINA)), 'a un sitio que no es suyo'),
            (meta(futura=b'no es un xlsx'), 'no es la planilla esperada'),
            (meta(vigente=planilla(moneda='ARS')), 'no viene en USD'),
        )
        for falsa, motivo in casos:
            with self.assertRaisesMessage(td.ErrorTarifas, motivo):
                self.actualizar(falsa)
            self.assertFalse(self.tarifas().exists(), motivo)
            self.assertIsNone(oficiales.tarjeta_descargada(), motivo)
        self.assertTrue(cache.add(td.CANDADO, 1, 5))

    def test_tamano_y_plazo(self):
        with mock.patch.object(td, 'MAX_PAGINA', 10), self.assertRaisesMessage(td.ErrorTarifas, 'más grande'):
            self.actualizar(meta())
        with mock.patch.object(td, 'PLAZO_TOTAL_SEG', -1), self.assertRaisesMessage(td.ErrorTarifas, 'a tiempo'):
            self.actualizar(meta())
        self.assertFalse(self.tarifas().exists())

    def test_una_a_la_vez(self):
        cache.add(td.CANDADO, 1, 60)
        falsa = meta()
        with self.assertRaisesMessage(td.ErrorTarifas, 'Ya hay una actualización'):
            self.actualizar(falsa)
        self.assertEqual(falsa.pedidas, [])

    def test_estado_avisa_si_el_cron_no_corre(self):
        self.actualizar(meta())
        estado = td.estado_para_pantalla()
        self.assertEqual((estado['origen'], estado['cron_atrasado']), ('con el botón', True))
        self.actualizar(meta(), origen='cron')
        self.assertFalse(td.estado_para_pantalla()['cron_atrasado'])
        self.assertTrue(td.estado_para_pantalla(ahora=datetime.now() + timedelta(hours=td.HORAS_SIN_CRON + 1))
                        ['cron_atrasado'])
        td.registrar_fallo('cron', 'Meta no respondió.')
        estado = td.estado_para_pantalla()
        self.assertEqual((estado['ok'], estado['texto'], estado['cron_atrasado']), (False, 'Meta no respondió.', False))


class VistaTest(BaseMemoria):
    def setUp(self):
        super().setUp()
        from autenticacion.models import Usuario
        cache.clear()
        self.addCleanup(cache.clear)
        self.log = mock.patch.object(vista, 'log').start()
        mock.patch.object(vista, 'addData').start()
        self.fabrica = RequestFactory()
        self.raiz = Usuario.objects.create_user(username='raiz', password='x', is_staff=True, is_superuser=True)
        self.staff = Usuario.objects.create_user(username='staff', password='x', is_staff=True)

    def post(self, usuario):
        request = self.fabrica.post('/whatsapp/tarifas/', data={'action': 'actualizar_desde_meta'})
        request.user, request.session = usuario, SessionStore()
        respuesta = vista.tarifasView(request)
        return respuesta, json.loads(respuesta.content)

    def test_solo_superusuario_y_por_post(self):
        from whatsapp.models import TarifaPlantillaMeta
        falsa = meta()
        with mock.patch('core.funciones_menu.tiene_acceso', return_value=True), \
                mock.patch('core.funciones_menu.modulos_del_rol', return_value=[]), mock.patch('requests.get', falsa):
            respuesta, cuerpo = self.post(self.staff)
            self.assertEqual((respuesta.status_code, cuerpo['error']), (403, True))
            request = self.fabrica.get('/whatsapp/tarifas/', data={'action': 'actualizar_desde_meta'})
            request.user, request.session = self.raiz, SessionStore()
            html = vista.tarifasView(request).content.decode()
        self.assertEqual(falsa.pedidas, [])
        self.assertFalse(TarifaPlantillaMeta.objects.exists())
        self.assertIn('Esto es lo que pasará', html)
        self.assertIn('data-tarifas-actualizar', html)
        self.assertFalse(getattr(vista.tarifasView, 'csrf_exempt', False))

    def test_actualiza_y_responde_el_resultado(self):
        with mock.patch('requests.get', meta()):
            respuesta, cuerpo = self.post(self.raiz)
        self.assertEqual((respuesta.status_code, cuerpo['error'], cuerpo['nuevas']), (200, False, 141 * 3 + 1))
        self.assertEqual(cuerpo['vigencias'], ['2026-10-01', '2027-01-01'])
        self.assertTrue(cuerpo['message'].startswith('424 tarifas nuevas'))
        self.assertIn('Tarifas Meta: actualizadas desde Meta', self.log.call_args[0][0])

    def test_error_claro_sin_escribir(self):
        from whatsapp.models import TarifaPlantillaMeta
        with mock.patch('requests.get', meta(pagina_html=requests.Timeout('x'))):
            respuesta, cuerpo = self.post(self.raiz)
        self.assertEqual(respuesta.status_code, 502)
        self.assertEqual(cuerpo, {'error': True, 'message': td.SIN_META})
        self.assertFalse(TarifaPlantillaMeta.objects.exists())
        self.assertEqual(td.estado_para_pantalla()['texto'], td.SIN_META)


class ConsumoSinTarifaTest(BaseMemoria):
    def test_un_envio_sin_tarifa_no_se_muestra_como_cero(self):
        from autenticacion.models import Usuario
        from whatsapp.models import EnvioPlantillaMeta, SesionWhatsApp
        mock.patch.object(vista, 'addData').start()
        raiz = Usuario.objects.create_user(username='raiz', password='x', is_staff=True, is_superuser=True)
        sesion = SesionWhatsApp.objects.create(nombre='WA', numero='593999', session_id='wa-s', usuario=raiz,
                                               proveedor='meta', estado='conectado')
        EnvioPlantillaMeta.objects.create(sesion=sesion, categoria='MARKETING', origen='reconexion', pais='EC',
                                          costo_estimado=None, plantilla_nombre='hola')
        request = RequestFactory().get('/whatsapp/tarifas/')
        request.user, request.session = raiz, SessionStore()
        html = vista.tarifasView(request).content.decode()
        self.assertIn('1 envío; 1 sin tarifa al enviarlo', html)
        self.assertIn('Sin costo calculado', html)
        self.assertIn('No quiere decir que fuera gratis', html)
        self.assertNotIn('$0.0000', html)
        self.assertNotIn('$0,0000', html)
