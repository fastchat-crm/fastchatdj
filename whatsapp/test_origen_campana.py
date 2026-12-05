"""Pruebas del origen de campaña (`whatsapp/origen_campana.py`, `ToqueCampana`, ficha del contacto y carga inicial).

Usan la base: corren de verdad con
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_origen_campana
(con otra base se omiten para no tocar datos reales). Sin red ni Redis.
"""
import json
import os
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from whatsapp import origen_campana as oc
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria

RAIZ = Path(__file__).resolve().parent.parent


class OrigenCampana(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, SesionWhatsApp
        estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)
        self.wa = SesionWhatsApp.objects.create(nombre='WA', numero='593991112222', session_id='wa-1', usuario=self.dueno,
                                                proveedor='meta', estado='conectado')
        self.ig = SesionWhatsApp.objects.create(nombre='IG', numero='marca', session_id='ig-1', usuario=self.dueno,
                                                proveedor='instagram', estado='conectado')
        self.ajena = SesionWhatsApp.objects.create(nombre='WA B', numero='593993334444', session_id='wa-2',
                                                   usuario=self.otro, proveedor='meta', estado='conectado')
        self.contacto = Contacto.objects.create(sesion=self.wa, contacto_numero='593980000001', contacto_nombre='Ana')
        self.contacto_ajeno = Contacto.objects.create(sesion=self.ajena, contacto_numero='593980000002',
                                                      contacto_nombre='Beto')

    def _referral_whatsapp(self):
        return {'source_type': 'ad', 'source_id': '120210000001', 'source_url': 'https://fb.me/abc',
                'headline': 'Taller de pauta', 'body': 'Cupos limitados', 'ctwa_clid': 'ARAkLmn-secreto'}

    def test_referral_de_whatsapp_con_nombres_de_la_cache_y_sin_repetir(self):
        from whatsapp.models import AnuncioMetaCache, ToqueCampana
        AnuncioMetaCache.objects.create(ad_id='120210000001', ad_name='Video taller', adset_id='9001',
                                        adset_name='Quito 25-45', campaign_id='7001', campaign_name='Taller diciembre')
        toque = oc.desde_referral(self.contacto, None, self._referral_whatsapp(), self.wa)
        self.assertEqual((toque.red, toque.tipo, toque.anuncio_id, toque.tipo_clic), ('whatsapp', 'anuncio', '120210000001', 'ctwa_clid'))
        self.assertEqual((toque.campana_nombre, toque.conjunto_nombre, toque.anuncio_nombre),
                         ('Taller diciembre', 'Quito 25-45', 'Video taller'))
        self.assertEqual(toque.titular, 'Taller de pauta')
        self.assertEqual(oc.desde_referral(self.contacto, None, self._referral_whatsapp(), self.wa).pk, toque.pk)
        otra = dict(self._referral_whatsapp(), source_id='120210000002', ctwa_clid='otro')
        self.assertNotEqual(oc.desde_referral(self.contacto, None, otra, self.wa).pk, toque.pk)
        mas_tarde = timezone.now() + timedelta(days=2)
        self.assertNotEqual(oc.desde_referral(self.contacto, None, self._referral_whatsapp(), self.wa, fecha=mas_tarde).pk,
                            toque.pk)
        self.assertEqual(ToqueCampana.objects.filter(contacto=self.contacto).count(), 3)

    def test_referral_de_instagram_y_sin_anuncio_es_organico(self):
        toque = oc.desde_referral(self.contacto, None, {'ad_id': '555', 'source': 'ADS', 'ref': 'promo'}, self.ig)
        self.assertEqual((toque.red, toque.tipo, toque.anuncio_id, toque.datos.get('ref')), ('instagram', 'anuncio', '555', 'promo'))
        organico = oc.desde_referral(self.contacto, None, {'ref': 'bio'}, self.ig)
        self.assertEqual(organico.tipo, 'organico')

    def test_enlace_de_captacion_al_primer_uso(self):
        from whatsapp.funciones_growth import procesar_growth_link
        from whatsapp.models import EnlaceCrecimiento, ToqueCampana
        enlace = EnlaceCrecimiento.objects.create(nombre='Taller', sesion=self.wa, codigo='taller', texto_prellenado='Hola')
        procesar_growth_link(self.contacto, 'Hola (ref: taller)')
        procesar_growth_link(self.contacto, 'Otra vez (ref: taller)')
        toques = list(ToqueCampana.objects.filter(contacto=self.contacto, tipo='enlace_captacion'))
        self.assertEqual(len(toques), 1)
        self.assertEqual((toques[0].enlace_captacion_id, toques[0].campana_nombre), (enlace.pk, 'Taller'))

    def test_comentario_que_pasa_a_mensaje_y_campana_propia(self):
        from whatsapp.models import ComentarioSocial, ConversacionWhatsApp
        conversacion, _creada = ConversacionWhatsApp.obtener_o_crear_activa(self.contacto)
        conversacion.save()
        comentario = ComentarioSocial.objects.create(sesion=self.ig, canal='instagram', comment_id='c1', media_id='m-77',
                                                     texto='Precio?', fecha_comentario=timezone.now())
        toque = oc.desde_comentario(comentario, self.contacto, conversacion)
        self.assertEqual((toque.red, toque.tipo, toque.publicacion_id, toque.conversacion_id),
                         ('instagram', 'publicacion', 'm-77', conversacion.pk))
        fuente = (RAIZ / 'whatsapp/funciones_comentarios.py').read_text(encoding='utf-8')
        self.assertIn('desde_comentario(comentario, contacto, conversacion)', fuente)
        self.assertIn('desde_referral(contacto, conversation, referral, session)',
                      (RAIZ / 'whatsapp/procesar_mensaje.py').read_text(encoding='utf-8'))

    def test_nunca_lanza(self):
        self.assertIsNone(oc.registrar_toque(None, 'whatsapp', 'anuncio', anuncio_id='1'))

    def test_alcance_por_equipo_borrado_con_el_contacto_y_resumen(self):
        from whatsapp.models import ToqueCampana
        primero = oc.desde_referral(self.contacto, None, self._referral_whatsapp(), self.wa,
                                    fecha=timezone.now() - timedelta(days=10))
        ultimo = oc.registrar_toque(self.contacto, 'instagram', 'publicacion', publicacion_id='m-1')
        oc.registrar_toque(self.contacto_ajeno, 'whatsapp', 'anuncio', anuncio_id='9')
        visibles = set(oc.toques_visibles(self.otro).values_list('contacto_id', flat=True))
        self.assertEqual(visibles, {self.contacto_ajeno.pk})
        resumen = oc.resumen(self.contacto)
        self.assertEqual([r for r, _t in resumen['destacados']], ['Primer toque', 'Último toque'])
        self.assertEqual(resumen['destacados'][0][1]['titulo'], 'Anuncio · WhatsApp')
        self.assertNotIn('ARAkLmn', json.dumps(resumen, default=str))
        self.assertTrue(resumen['destacados'][0][1]['con_clic'])
        self.assertEqual(resumen['total'], 2)
        ids = [primero.pk, ultimo.pk]
        self.contacto.delete()
        self.assertFalse(ToqueCampana.objects.filter(pk__in=ids).exists())

    def test_ficha_del_contacto_muestra_el_origen(self):
        oc.desde_referral(self.contacto, None, self._referral_whatsapp(), self.wa)
        self.client.force_login(self.dueno)
        html = self.client.get('/whatsapp/contacto/', {'action': 'ver', 'id': self.contacto.pk}).content.decode()
        self.assertIn('Origen de campaña', html)
        self.assertIn('Anuncio · WhatsApp', html)
        self.assertIn('Taller de pauta', html)
        self.assertNotIn('ARAkLmn', html)

    def test_carga_inicial_vista_previa_aplicar_idempotente_y_revertir(self):
        from scripts import cargar_origen_campana as carga
        from whatsapp.models import Contacto, EnlaceCrecimiento, ToqueCampana, UsoEnlaceCrecimiento
        Contacto.objects.filter(pk=self.contacto.pk).update(referral_meta=self._referral_whatsapp())
        enlace = EnlaceCrecimiento.objects.create(nombre='Promo', sesion=self.wa, codigo='promo', texto_prellenado='Hola')
        UsoEnlaceCrecimiento.objects.create(enlace=enlace, contacto=self.contacto)
        self.assertEqual(dict(carga.plan())['referral del contacto'], 1)
        self.assertFalse(ToqueCampana.objects.exists())
        with tempfile.TemporaryDirectory() as directorio:
            ruta, creados = carga.aplicar(directorio)
            self.assertEqual(creados, 2)
            self.assertTrue(json.loads(Path(ruta).read_text(encoding='utf-8'))['aplicado'])
            self.assertEqual(carga.aplicar(directorio)[1], 0)
            self.assertEqual(carga.revertir(ruta), 2)
            self.assertFalse(ToqueCampana.objects.filter(status=True).exists())
            self.assertTrue(os.path.isfile(ruta))

    def test_reglas_de_la_plantilla(self):
        plantilla = (RAIZ / 'whatsapp/templates/whatsapp/contacto/_origen_campana.html').read_text(encoding='utf-8')
        for prohibido in ('<style', 'style="', '{#', '<!--', '|safe', 'tenés', 'podés', '#'):
            self.assertNotIn(prohibido, plantilla.replace('{% ', '').replace(' %}', ''), prohibido)


class CargaInicial(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, SesionWhatsApp
        estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        self.addCleanup(mock.patch.stopall)
        self.dueno = Usuario.objects.create_user(username='dueno_c', password='x', is_staff=True, is_superuser=True)
        self.wa = SesionWhatsApp.objects.create(nombre='WA', numero='593991112222', session_id='wa-c', usuario=self.dueno,
                                                proveedor='meta', estado='conectado')
        self.referral = {'source_type': 'ad', 'source_id': '120210000001', 'headline': 'Taller de pauta'}
        self.contactos = [Contacto.objects.create(sesion=self.wa, contacto_numero=f'59398000000{n}', from_number=f'59398000000{n}', contacto_nombre=f'C{n}',
                                                  referral_meta=dict(self.referral, source_id=f'12021000000{n}'))
                          for n in range(1, 4)]
        self.directorio = tempfile.mkdtemp()

    def _respaldo(self, ruta):
        return json.loads(Path(ruta).read_text(encoding='utf-8'))

    def test_el_respaldo_solo_lleva_lo_que_creo_la_carga_y_no_lo_de_los_ganchos_en_vivo(self):
        from scripts import cargar_origen_campana as carga
        from whatsapp.models import ToqueCampana
        en_vivo = oc.registrar_toque(self.contactos[0], 'instagram', 'publicacion', publicacion_id='m-1')
        ruta, creados = carga.aplicar(self.directorio)
        self.assertEqual(creados, 3)
        respaldo = self._respaldo(ruta)
        self.assertNotIn(en_vivo.pk, respaldo['creados'])
        self.assertEqual(len(respaldo['creados']), 3)
        self.assertEqual(carga.revertir(ruta), 3)
        en_vivo.refresh_from_db()
        self.assertTrue(en_vivo.status)
        self.assertEqual(ToqueCampana.objects.filter(status=True).count(), 1)

    def test_con_un_fallo_a_mitad_lo_confirmado_queda_en_el_respaldo_y_se_revierte(self):
        from scripts import cargar_origen_campana as carga
        from whatsapp.models import ToqueCampana
        real = oc.desde_referral
        with mock.patch.object(oc, 'desde_referral', side_effect=[real(self.contactos[0], None, self.contactos[0].referral_meta,
                                                                       self.wa), RuntimeError('muere')]):
            with self.assertRaises(RuntimeError):
                carga.aplicar(self.directorio, lote=1)
        archivo = os.path.join(self.directorio, os.listdir(self.directorio)[0])
        respaldo = self._respaldo(archivo)
        self.assertFalse(respaldo['aplicado'])
        self.assertEqual(len(respaldo['creados']), 1)
        self.assertEqual(ToqueCampana.objects.filter(status=True).count(), 1)
        self.assertEqual(carga.revertir(archivo), 1)
        self.assertFalse(ToqueCampana.objects.filter(status=True).exists())

    def test_se_procesa_por_lotes(self):
        from scripts import cargar_origen_campana as carga
        lotes = []
        original = carga._escribir

        def espia(ruta, datos):
            lotes.append(len(datos['creados']))
            original(ruta, datos)

        with mock.patch.object(carga, '_escribir', side_effect=espia):
            carga.aplicar(self.directorio, lote=1)
        self.assertEqual(lotes[:5], [0, 1, 2, 3, 3][:5])

    def test_la_fuente_2_salta_el_anuncio_que_la_fuente_1_ya_cargo(self):
        from scripts import cargar_origen_campana as carga
        from whatsapp.models import ConversacionWhatsApp, ToqueCampana
        contacto = self.contactos[0]
        conversacion, _creada = ConversacionWhatsApp.obtener_o_crear_activa(contacto)
        ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(
            referral_payload_json=dict(self.referral, source_id='120210000001'),
            fecha_registro=timezone.now() + timedelta(days=5))
        otra = ConversacionWhatsApp.objects.filter(pk=conversacion.pk).first()
        self.assertEqual(oc.anuncio_de_referral(otra.referral_payload_json), '120210000001')
        carga.aplicar(self.directorio)
        self.assertEqual(ToqueCampana.objects.filter(contacto=contacto, anuncio_id='120210000001').count(), 1)

    def test_un_anuncio_distinto_en_la_conversacion_si_se_carga(self):
        from scripts import cargar_origen_campana as carga
        from whatsapp.models import ConversacionWhatsApp, ToqueCampana
        contacto = self.contactos[0]
        conversacion, _creada = ConversacionWhatsApp.obtener_o_crear_activa(contacto)
        ConversacionWhatsApp.objects.filter(pk=conversacion.pk).update(
            referral_payload_json=dict(self.referral, source_id='999000999'))
        carga.aplicar(self.directorio)
        self.assertEqual(sorted(ToqueCampana.objects.filter(contacto=contacto).values_list('anuncio_id', flat=True)),
                         ['120210000001', '999000999'])

    def test_texto_sin_nul(self):
        self.assertEqual(oc._texto('hol\x00a\x00 mundo', 50), 'hola mundo')
        toque = oc.registrar_toque(self.contactos[0], 'whatsapp', 'anuncio', anuncio_id='12\x003', titular='ti\x00tular')
        self.assertEqual((toque.anuncio_id, toque.titular), ('123', 'titular'))

    def test_revertir_sin_argumento_muestra_el_uso(self):
        import contextlib
        import io
        from scripts import cargar_origen_campana as carga
        for argumentos in (['--revertir'], ['--revertir', '--aplicar']):
            salida = io.StringIO()
            with contextlib.redirect_stdout(salida):
                codigo = carga.main(argumentos)
            self.assertEqual(codigo, 2)
            self.assertIn('Uso: python scripts/cargar_origen_campana.py', salida.getvalue())
