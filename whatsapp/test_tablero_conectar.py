"""Pruebas del tablero "Conectar redes" (`/whatsapp/sesiones/`) con todas las redes, con la base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_tablero_conectar
"""
import json
import os
import re
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase, TestCase

from whatsapp import view_sesiones as vs
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROVEEDORES = ('baileys', 'meta', 'messenger', 'instagram', 'tiktok', 'youtube', 'linkedin')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class CatalogoTest(SimpleTestCase):
    def test_el_tablero_cubre_las_siete_redes_y_las_pestañas_solo_las_que_hay(self):
        self.assertEqual(set(vs.PROVEEDORES_TABLERO), set(PROVEEDORES))
        redes = vs.redes_del_tablero(['baileys', 'meta', 'messenger', 'messenger', 'instagram'])
        self.assertEqual([(r['clave'], r['total']) for r in redes], [('whatsapp', 2), ('facebook', 2), ('instagram', 1)])
        self.assertEqual(redes[0]['proveedores'], 'baileys,meta')
        self.assertEqual(vs.redes_del_tablero([]), [])
        todas = vs.redes_del_tablero(list(PROVEEDORES))
        self.assertEqual([r['clave'] for r in todas], ['whatsapp', 'facebook', 'instagram', 'tiktok', 'youtube', 'linkedin'])


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True, is_superuser=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True, is_superuser=True)
        self.propias = {}
        for proveedor in PROVEEDORES:
            self.propias[proveedor] = SesionWhatsApp.objects.create(
                nombre=f'Mi {proveedor}', session_id=f'{proveedor}-mia', proveedor=proveedor, usuario=self.yo,
                estado='conectado', numero='@cuenta' if proveedor in ('youtube', 'linkedin') else '')
        self.ajena = SesionWhatsApp.objects.create(
            nombre='Ajena', session_id='instagram-ajena', proveedor='instagram', usuario=self.otro, estado='conectado')
        self.borrada = SesionWhatsApp.objects.create(
            nombre='Borrada', session_id='messenger-borrada', proveedor='messenger', usuario=self.yo, status=False)
        self.client.force_login(self.yo)
        patcher = mock.patch('core.funciones.log')
        patcher.start()
        self.addCleanup(patcher.stop)

    def pedir(self, **consulta):
        return self.client.get('/whatsapp/sesiones/', consulta)

    def test_lista_las_siete_redes_del_usuario_y_nada_de_otros(self):
        respuesta = self.pedir()
        self.assertEqual(respuesta.status_code, 200)
        nombres = {s.nombre for s in respuesta.context['sesiones']}
        self.assertEqual(nombres, {f'Mi {p}' for p in PROVEEDORES})
        self.assertNotIn('Ajena', nombres)
        self.assertNotIn('Borrada', nombres)
        html = respuesta.content.decode()
        self.assertEqual(len(re.findall(r'class="conex-card', html)), 7)
        self.assertNotIn('Ajena', html)

    def test_contadores_y_pestañas_cuentan_todas_las_redes(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.propias['messenger'].pk).update(estado='error')
        SesionWhatsApp.objects.filter(pk=self.propias['youtube'].pk).update(estado='pendiente', activo=False)
        respuesta = self.pedir()
        self.assertEqual(respuesta.context['total'], 7)
        stats = respuesta.context['stats']
        self.assertEqual((stats['conectadas'], stats['errores'], stats['pendientes'], stats['pausadas']), (5, 1, 1, 1))
        self.assertEqual([(r['clave'], r['total']) for r in respuesta.context['redes_tablero']],
                         [('whatsapp', 2), ('facebook', 1), ('instagram', 1), ('tiktok', 1), ('youtube', 1), ('linkedin', 1)])
        html = respuesta.content.decode()
        self.assertEqual(html.count('class="conex-red-tab'), 7)
        self.assertIn('data-proveedores="baileys,meta"', html)

    def test_con_una_sola_red_no_hay_fila_de_pestañas(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(usuario=self.yo).exclude(proveedor='instagram').update(status=False)
        respuesta = self.pedir()
        self.assertEqual(len(respuesta.context['redes_tablero']), 1)
        self.assertNotIn('conex-red-tab', respuesta.content.decode())

    def test_la_busqueda_restringe_y_no_amplia(self):
        respuesta = self.pedir(criterio='tiktok')
        self.assertEqual([s.nombre for s in respuesta.context['sesiones']], ['Mi tiktok'])
        respuesta = self.pedir(criterio='Ajena')
        self.assertEqual(list(respuesta.context['sesiones']), [])

    def test_cada_tarjeta_actua_sobre_su_red_y_no_ofrece_lo_que_no_aplica(self):
        for proveedor, ruta in (('messenger', '/whatsapp/sesiones/facebook/'), ('instagram', '/whatsapp/sesiones/instagram/'),
                                ('tiktok', '/whatsapp/sesiones/tiktok/'), ('youtube', '/whatsapp/sesiones/youtube/'),
                                ('linkedin', '/whatsapp/sesiones/linkedin/')):
            respuesta = self.pedir(partial='card', id=self.propias[proveedor].pk)
            html = json.loads(respuesta.content)['html']
            self.assertIn(f'data-red-url="{ruta}"', html, proveedor)
            self.assertNotIn(f'href="{ruta}"', html, proveedor)
            for ausente in ('data-action="eliminar"', 'data-action="disconnect"', 'data-action="editar"',
                            'data-action="baileys-reconnect"'):
                self.assertNotIn(ausente, html, (proveedor, ausente))
        for proveedor in ('youtube', 'linkedin'):
            html = json.loads(self.pedir(partial='card', id=self.propias[proveedor].pk).content)['html']
            for ausente in ('Avisos al asesor', 'Carga de asesores', 'Asesores asignados', 'Solo humanos', 'data-action="usuarios"'):
                self.assertNotIn(ausente, html, (proveedor, ausente))
            self.assertIn('@cuenta', html)
            self.assertIn('data-action="toggle-activo"', html)
        html = json.loads(self.pedir(partial='card', id=self.propias['baileys'].pk).content)['html']
        self.assertIn('data-action="eliminar"', html)

    def test_los_asesores_asignados_siempre_se_ven_donde_se_asignan_asesores(self):
        for proveedor in ('baileys', 'meta', 'messenger', 'instagram', 'tiktok'):
            html = json.loads(self.pedir(partial='card', id=self.propias[proveedor].pk).content)['html']
            self.assertIn('card-asesores card-asesores-vacio', html, proveedor)
            self.assertIn('class="btn-asignar" data-action="usuarios">Asignar</button>', html, proveedor)
            self.assertNotIn('card-asesores-nombres', html, proveedor)
        for proveedor in ('youtube', 'linkedin'):
            html = json.loads(self.pedir(partial='card', id=self.propias[proveedor].pk).content)['html']
            self.assertNotIn('card-asesores', html, proveedor)
            self.assertNotIn('btn-asignar', html, proveedor)

    def test_con_asesores_se_muestra_la_lista_y_no_el_vacio(self):
        from whatsapp.models import PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=self.propias['instagram'], usuario=self.otro, rol='asesor')
        html = json.loads(self.pedir(partial='card', id=self.propias['instagram'].pk).content)['html']
        self.assertIn('card-asesores-nombres', html)
        self.assertNotIn('card-asesores-vacio', html)
        self.assertIn('class="btn-asignar" data-action="usuarios">Cambiar</button>', html)

    def test_el_estado_vacio_no_agrega_consultas_por_tarjeta(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from whatsapp.models import SesionWhatsApp
        with CaptureQueriesContext(connection) as antes:
            self.pedir()
        for n in range(6):
            SesionWhatsApp.objects.create(nombre=f'Extra {n}', session_id=f'instagram-extra{n}', proveedor='instagram',
                                          usuario=self.yo, estado='conectado')
        with CaptureQueriesContext(connection) as despues:
            self.pedir()
        perfiles = lambda c: len([q for q in c.captured_queries if 'perfilsesionwhatsapp' in q['sql'].lower()])
        self.assertEqual(perfiles(despues), perfiles(antes))
        self.assertLess(len(despues) - len(antes), 6)

    def test_la_tarjeta_de_otro_usuario_no_se_pide_por_id(self):
        respuesta = self.pedir(partial='card', id=self.ajena.pk)
        self.assertTrue(json.loads(respuesta.content)['error'])

    def test_borrar_solo_vale_para_whatsapp_en_el_servidor(self):
        from whatsapp.models import SesionWhatsApp
        fb, wa = self.propias['messenger'], self.propias['meta']
        self.client.post('/whatsapp/sesiones/', {'action': 'delete', 'id': fb.pk})
        self.client.post('/whatsapp/sesiones/', {'action': 'disconnect', 'id': fb.pk})
        fb.refresh_from_db()
        self.assertEqual((fb.status, fb.estado), (True, 'conectado'))
        SesionWhatsApp.objects.filter(pk__in=[fb.pk, wa.pk]).update(activo=False)
        self.client.post('/whatsapp/sesiones/', {'action': 'delete_bulk', 'ids': f'{fb.pk},{wa.pk}'})
        fb.refresh_from_db()
        wa.refresh_from_db()
        self.assertTrue(fb.status)
        self.assertFalse(wa.status)
        self.client.post('/whatsapp/sesiones/', {'action': 'delete_pausadas_huerfanas'})
        fb.refresh_from_db()
        self.assertTrue(fb.status)

    def test_pausar_y_reactivar_vale_para_cualquier_red_propia(self):
        yt = self.propias['youtube']
        self.client.post('/whatsapp/sesiones/', {'action': 'toggle_activo', 'id': yt.pk})
        yt.refresh_from_db()
        self.assertFalse(yt.activo)


class ArchivosTest(SimpleTestCase):
    def test_sin_comentarios_nuevos_ni_estilos_en_linea_y_versiones_subidas(self):
        tablero = leer('whatsapp/templates/whatsapp/sesiones/tablero.html')
        self.assertIn('sesiones.css?v2.8', tablero)
        self.assertIn('sesiones.js?v=20', tablero)
        self.assertNotIn('conex-red-tab" style', tablero)
        self.assertEqual(leer('whatsapp/templates/whatsapp/sesiones/_card.html').count('style="'), 0)
        self.assertNotIn('{#', leer('whatsapp/templates/whatsapp/sesiones/_card.html').split('card-asesores', 1)[1].split('{% endwith %}', 1)[0])
        hoja = leer('static/stylenew/sesiones.css')
        bloque = hoja.split('.conex-redes {', 1)[1]
        self.assertNotIn('/*', bloque)
        self.assertNotIn('border: 1px', bloque.split('.avatar-fallback.avatar-ig', 1)[0])
        for celeste in ('#00cdff', '#00CDFF', 'var(--fc-accion'):
            self.assertNotIn(celeste, bloque)
        for ruta in ('facebook/templates/facebook/cuentas/listado.html', 'instagram/templates/instagram/cuentas/listado.html',
                     'tiktok/templates/tiktok/cuentas/listado.html', 'templates/seguridad/index.html'):
            self.assertIn('sesiones.css?v2.8', leer(ruta), ruta)

    def test_todas_las_plantillas_cargan_la_misma_version_de_sesiones_css(self):
        versiones = {}
        for carpeta, subcarpetas, archivos in os.walk(RAIZ):
            subcarpetas[:] = [c for c in subcarpetas if c not in ('venv', 'media', 'static', 'node_modules', '.git')]
            for nombre in archivos:
                if nombre.endswith('.html') and 'templates' in carpeta:
                    ruta = os.path.relpath(os.path.join(carpeta, nombre), RAIZ)
                    for version in re.findall(r"sesiones\.css(?:' %\})?\?(v[\d.]+)", leer(ruta)):
                        versiones.setdefault(version, []).append(ruta)
        self.assertEqual(set(versiones), {'v2.8'}, versiones)
