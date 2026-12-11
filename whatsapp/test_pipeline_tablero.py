"""Tablero del pipeline por tramos (`whatsapp/funciones_pipeline.py` y las acciones GET `tablero` y `cards_etapa` de
`view_pipeline.pipelineView`) con 200 tarjetas en SQLite en memoria: primer tramo por columna, «Cargar más», filtros
en la base, consultas acotadas y mover una tarjeta que todavía no se había cargado:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_pipeline_tablero
"""
import re
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from whatsapp import funciones_pipeline as fp
from whatsapp.test_cuentas_oauth import base_en_memoria

RUTA = '/whatsapp/pipeline/'
EN_NUEVO = 150
EN_PROPUESTA = 50


def tarjetas(html):
    return re.findall(r'data-card="(\d+)"', html)


class TableroTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtapaPipeline,
                                     PipelineVenta, SesionWhatsApp)
        cls.dueno = Usuario.objects.create_superuser(username='dueno', password='x', email='d@d.invalid')
        wa = SesionWhatsApp.objects.create(nombre='WA', session_id='wa-t', proveedor='meta', usuario=cls.dueno,
                                           estado='conectado', numero='593990000001')
        ig = SesionWhatsApp.objects.create(nombre='IG', session_id='ig-t', proveedor='instagram', usuario=cls.dueno,
                                           estado='conectado')
        total = EN_NUEVO + EN_PROPUESTA
        Contacto.objects.bulk_create([
            Contacto(sesion=ig if n % 4 == 0 else wa, contacto_numero=f'5939800{n:05d}', from_number=f'5939800{n:05d}',
                     contacto_nombre=f'Cliente {n:03d}', canal='instagram' if n % 4 == 0 else 'whatsapp')
            for n in range(total)])
        contactos = list(Contacto.objects.order_by('contacto_numero'))
        ConversacionWhatsApp.objects.bulk_create([ConversacionWhatsApp(contacto=c) for c in contactos])
        conversaciones = list(ConversacionWhatsApp.objects.order_by('contacto__contacto_numero'))
        cls.pipeline = PipelineVenta.objects.create(nombre='Ventas', es_default=True, usuario_creacion=cls.dueno)
        cls.nuevo = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Nuevo', orden=1)
        cls.propuesta = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Propuesta', orden=2)
        cls.ganado = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Ganado', orden=3, es_ganado=True)
        ConversacionEnPipeline.objects.bulk_create([
            ConversacionEnPipeline(conversacion=conv, etapa=cls.nuevo if n < EN_NUEVO else cls.propuesta,
                                   valor_estimado=10, moneda='USD', usuario_creacion=cls.dueno,
                                   nota='urgente' if n == 7 else '')
            for n, conv in enumerate(conversaciones)])

    def setUp(self):
        mock.patch('whatsapp.view_pipeline.log').start()
        self.addCleanup(mock.patch.stopall)
        self.client.force_login(self.dueno)
        from seguridad.perfiles import ADMINISTRATIVO, CLAVE_SESION
        sesion = self.client.session
        sesion[CLAVE_SESION] = ADMINISTRATIVO
        sesion.save()

    def columna(self, html, etapa):
        inicio = html.index(f'data-etapa="{etapa.id}" data-total=')
        fin = html.find('<section class="kanban-col"', inicio + 1)
        return html[inicio:fin if fin > 0 else len(html)]

    def test_cada_columna_trae_su_primer_tramo_con_el_total_de_la_etapa(self):
        html = self.client.get(RUTA).content.decode()
        nuevo, propuesta, ganado = (self.columna(html, e) for e in (self.nuevo, self.propuesta, self.ganado))
        self.assertEqual(len(tarjetas(nuevo)), fp.POR_COLUMNA)
        self.assertEqual(len(tarjetas(propuesta)), fp.POR_COLUMNA)
        self.assertIn(f'data-total="{EN_NUEVO}"', nuevo)
        self.assertIn(f'<span class="kanban-col-count" title="Oportunidades en esta etapa">{EN_NUEVO}</span>', nuevo)
        self.assertIn(f'data-desde="{fp.POR_COLUMNA}"', nuevo)
        self.assertIn(f'Mostrando {fp.POR_COLUMNA} de {EN_NUEVO}', nuevo)
        self.assertIn('pipe-forecast-amount">1500,00', nuevo)
        self.assertIn('Sin oportunidades', ganado)
        self.assertNotIn('data-pipe-mas', ganado)
        self.assertIn(f'<strong class="pipe-mono">{EN_NUEVO + EN_PROPUESTA}</strong> abiertas', html)
        self.assertIn('USD 2000,00', html)

    def test_cargar_mas_devuelve_el_tramo_siguiente_sin_repetir(self):
        vistas = []
        desde = 0
        while desde is not None:
            r = self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': self.pipeline.id, 'etapa': self.nuevo.id,
                                       'desde': desde}).json()
            self.assertTrue(r['result'])
            self.assertEqual(r['n'], EN_NUEVO)
            vistas += tarjetas(r['html'])
            desde = r['siguiente']
        self.assertEqual(len(vistas), EN_NUEVO)
        self.assertEqual(len(set(vistas)), EN_NUEVO)
        segundo = self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': self.pipeline.id, 'etapa': self.nuevo.id,
                                         'desde': fp.POR_COLUMNA}).json()
        self.assertEqual(tarjetas(segundo['html']), vistas[fp.POR_COLUMNA:2 * fp.POR_COLUMNA])
        self.assertEqual(segundo['siguiente'], 2 * fp.POR_COLUMNA)
        fuera = self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': self.pipeline.id, 'etapa': self.nuevo.id,
                                       'desde': 9999}).json()
        self.assertEqual((tarjetas(fuera['html']), fuera['siguiente']), ([], None))
        ajena = self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': 0, 'etapa': self.nuevo.id}).json()
        self.assertFalse(ajena['result'])

    def test_filtros_de_red_y_texto_en_la_base_y_en_cargar_mas(self):
        r = self.client.get(RUTA, {'action': 'tablero', 'pipeline': self.pipeline.id, 'red': 'instagram'}).json()
        por_etapa = {c['etapa']: c for c in r['columnas']}
        self.assertEqual(por_etapa[self.nuevo.id]['n'], EN_NUEVO // 4 + 1)
        self.assertEqual(por_etapa[self.propuesta.id]['n'], EN_PROPUESTA // 4)
        self.assertNotIn('pipe-canal-whatsapp', por_etapa[self.nuevo.id]['html'])
        self.assertIn('<strong class="pipe-mono">50</strong> abiertas', r['cifras'])
        mas = self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': self.pipeline.id, 'etapa': self.nuevo.id,
                                     'desde': fp.POR_COLUMNA, 'red': 'instagram'}).json()
        self.assertEqual(mas['n'], EN_NUEVO // 4 + 1)
        self.assertEqual(len(tarjetas(mas['html'])), EN_NUEVO // 4 + 1 - fp.POR_COLUMNA)
        self.assertIsNone(mas['siguiente'])
        texto = self.client.get(RUTA, {'pipeline': self.pipeline.id, 'q': 'urgente'}).content.decode()
        self.assertEqual(len(tarjetas(texto)), 1)
        self.assertIn('value="urgente"', texto)
        whatsapp = self.client.get(RUTA, {'pipeline': self.pipeline.id, 'red': 'whatsapp'}).content.decode()
        self.assertIn(f'data-total="{EN_NUEVO - (EN_NUEVO // 4 + 1)}"', whatsapp)
        self.assertIn('class="pub-red active" data-pipe-red="whatsapp"', whatsapp)

    def test_consultas_acotadas_con_200_tarjetas(self):
        self.client.get(RUTA)
        with CaptureQueriesContext(connection) as tablero:
            self.assertEqual(self.client.get(RUTA).status_code, 200)
        with CaptureQueriesContext(connection) as mas:
            self.client.get(RUTA, {'action': 'cards_etapa', 'pipeline': self.pipeline.id, 'etapa': self.nuevo.id,
                                   'desde': fp.POR_COLUMNA})
        with CaptureQueriesContext(connection) as filtro:
            self.client.get(RUTA, {'action': 'tablero', 'pipeline': self.pipeline.id, 'q': 'Cliente'})
        def del_pipeline(consultas):
            return [q['sql'][:120] for q in consultas.captured_queries if 'whatsapp_conversacionenpipeline' in q['sql']]

        self.assertEqual(len(del_pipeline(tablero)), 3, del_pipeline(tablero))
        self.assertLess(len(tablero.captured_queries), 40, [q['sql'][:90] for q in tablero.captured_queries])
        self.assertEqual(len(del_pipeline(mas)), 2, del_pipeline(mas))
        self.assertEqual(len(del_pipeline(filtro)), 3, del_pipeline(filtro))
        self.assertLess(len(mas.captured_queries), 20)
        self.assertLess(len(filtro.captured_queries), 20)

    def test_mover_una_tarjeta_que_no_se_habia_cargado(self):
        from whatsapp.models import ConversacionEnPipeline, HistorialEtapaPipeline
        primeras = set(tarjetas(self.columna(self.client.get(RUTA).content.decode(), self.nuevo)))
        lejana = (ConversacionEnPipeline.objects.filter(etapa=self.nuevo).exclude(pk__in=primeras).order_by('id').first())
        r = self.client.post(RUTA, {'action': 'mover_card', 'card_id': lejana.pk, 'etapa_id': self.propuesta.pk}).json()
        self.assertFalse(r['error'])
        lejana.refresh_from_db()
        self.assertEqual(lejana.etapa_id, self.propuesta.pk)
        self.assertTrue(HistorialEtapaPipeline.objects.filter(card=lejana, etapa_nueva=self.propuesta).exists())
        html = self.client.get(RUTA).content.decode()
        self.assertIn(f'data-total="{EN_NUEVO - 1}"', self.columna(html, self.nuevo))
        propuesta = self.columna(html, self.propuesta)
        self.assertIn(f'data-total="{EN_PROPUESTA + 1}"', propuesta)
        self.assertEqual(tarjetas(propuesta)[0], str(lejana.pk))
        r = self.client.post(RUTA, {'action': 'mover_card', 'card_id': lejana.pk, 'etapa_id': 999999}).json()
        self.assertTrue(r['error'])
