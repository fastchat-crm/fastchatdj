"""Tests de la guía del inicio original: `seguridad/guia_inicio.py` y `templates/seguridad/_guia_inicio.html`.

No tocan la base de datos (SimpleTestCase): la guía se arma con `funciones_inicio_v2` sobre objetos en
memoria, y las consultas del equipo y del menú se reemplazan con mocks.
"""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

django.setup()

from django.conf import settings  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from seguridad import funciones_inicio_v2 as v2  # noqa: E402
from seguridad import guia_inicio  # noqa: E402

YO = 7
PANTALLAS = {
    '/whatsapp/sesiones/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/tiktok/',
    '/crm/perfil_empresa/', '/crm/centro-ia/', '/crm/entrenamiento/wizard/', '/crm/entrenamiento/',
    '/crm/departamentos_chatbots/', '/automatizacion/', '/whatsapp/contacto/', '/whatsapp/etiquetas/',
    '/whatsapp/campanas/', '/whatsapp/secuencias/', '/whatsapp/conversaciones/',
}
CONFI = SimpleNamespace(canal_whatsapp_qr_activo=True, canal_whatsapp_api_activo=True, canal_instagram_activo=True,
                        canal_messenger_activo=True, canal_tiktok_activo=False)
SENALES_A_MEDIAS = {'marca_nombre': True, 'contactos': True, 'etiquetas': True, 'campanas': True}
SENALES_COMPLETAS = {
    'marca_nombre': True, 'marca_descripcion': True, 'marca_publico': True, 'etiquetas': True, 'secuencias': True,
    'agentes': True, 'contactos': True, 'campanas': True, 'miembros': True,
}


def usuario():
    return SimpleNamespace(pk=YO, id=YO)


def sesion(pk=1, proveedor='baileys', estado='conectado'):
    return SimpleNamespace(pk=pk, proveedor=proveedor, estado=estado, activo=True, usuario_id=YO, nombre='Canal demo',
                           numero='', ultima_conexion=None, modo_bot='tradicional', agente_ia=None, agente_ia_id=None,
                           auto_asignar_round_robin=False)


def armar(sesiones=(), senales=None, permitidas=PANTALLAS):
    crudo = v2.guia_puesta_en_marcha(usuario(), list(sesiones), permitidas, CONFI, senales or {})
    return guia_inicio.presentar_guia(crudo)


def por_clave(guia):
    return {paso['clave']: paso for paso in guia['pasos']}


class PresentarGuiaTest(SimpleTestCase):
    def test_sin_pasos_que_abrir_no_hay_guia(self):
        self.assertIsNone(armar(permitidas={'/conversaciones/', '/crm/cliente/'}))
        self.assertIsNone(guia_inicio.presentar_guia(None))

    def test_cuenta_nueva_cada_paso_con_su_color_e_icono(self):
        guia = armar()
        self.assertEqual([(paso['clave'], paso['color']) for paso in guia['pasos']], [
            ('canal', 'ic-blue'), ('marca', 'ic-rose'), ('asistente', 'ic-purple'), ('contactos', 'ic-amber'),
            ('difusion', 'ic-blue'), ('equipo', 'ic-rose'),
        ])
        for paso in guia['pasos']:
            self.assertEqual(paso['icono_visible'], paso['icono'], paso['clave'])
            self.assertIsNone(paso['insignia'], paso['clave'])
        self.assertEqual(guia['frase'], 'Sigue estos 6 pasos y deja tu espacio listo para recibir, responder y '
                                        'difundir tus mensajes.')

    def test_pendiente_con_aviso_muestra_el_aviso_en_lugar_de_para_que(self):
        pasos = por_clave(armar())
        self.assertEqual(pasos['canal']['explicacion'], pasos['canal']['para_que'])
        self.assertEqual(pasos['equipo']['explicacion'], '')
        self.assertIn('Primero conecta una red', pasos['equipo']['detalle'])

    def test_a_medio_camino_marca_lo_hecho_y_lo_que_sigue(self):
        guia = armar([sesion()], SENALES_A_MEDIAS)
        pasos = por_clave(guia)
        self.assertEqual((guia['hechos'], guia['total']), (3, 6))
        for clave in ('canal', 'contactos', 'difusion'):
            self.assertEqual((pasos[clave]['color'], pasos[clave]['icono_visible']), ('guia-icono-hecho', 'fa fa-check'))
            self.assertEqual(pasos[clave]['insignia'], {'texto': 'Listo', 'clase': 'guia-insignia-lista'})
            self.assertEqual(pasos[clave]['explicacion'], '')
        self.assertEqual(pasos['marca']['insignia'], {'texto': 'En curso', 'clase': 'estado-pendiente'})
        self.assertEqual(pasos['marca']['explicacion'], pasos['marca']['para_que'])
        self.assertEqual(pasos['marca']['detalle'], 'Falta la descripción y el público objetivo.')
        self.assertEqual(guia['frase'], 'Llevas 3 de 6. Lo siguiente es completar el perfil de tu marca.')

    def test_completa(self):
        guia = armar([sesion()], SENALES_COMPLETAS)
        self.assertTrue(guia['completa'])
        self.assertEqual(guia['frase'], 'Completaste los 6 pasos: tu espacio está en marcha.')
        self.assertTrue(all(paso['insignia']['texto'] == 'Listo' for paso in guia['pasos']))

    def test_un_solo_paso_va_en_singular(self):
        solo_marca = {'/crm/perfil_empresa/'}
        self.assertEqual(armar(permitidas=solo_marca)['frase'],
                         'Sigue este paso y deja tu espacio listo para recibir, responder y difundir tus mensajes.')
        self.assertEqual(armar(senales=SENALES_COMPLETAS, permitidas=solo_marca)['frase'],
                         'Completaste el paso: tu espacio está en marcha.')


class GuiaDelInicioTest(SimpleTestCase):
    def setUp(self):
        self.atomic = mock.MagicMock()
        parches = (
            mock.patch.object(guia_inicio, 'transaction', SimpleNamespace(atomic=self.atomic)),
            mock.patch.object(v2, '_senales_del_equipo', return_value={}),
        )
        self.senales = [parche.start() for parche in parches][1]
        for parche in parches:
            self.addCleanup(parche.stop)

    def preparado(self, permitidas=PANTALLAS, sesiones=()):
        return {'usuario': usuario(), 'sesiones': list(sesiones), 'permitidas': permitidas}

    def test_arma_la_guia_con_lo_que_leyo_preparar_inicio(self):
        guia = guia_inicio.guia_del_inicio(self.preparado(sesiones=[sesion()]), CONFI)
        self.assertEqual((guia['hechos'], guia['total']), (1, 6))
        self.assertIn('frase', guia)
        self.senales.assert_called_once()

    def test_sin_datos_preparados_no_hay_guia_ni_consultas(self):
        self.assertIsNone(guia_inicio.guia_del_inicio(None, CONFI))
        self.senales.assert_not_called()
        self.atomic.assert_not_called()

    def test_corre_dentro_de_un_punto_de_guardado(self):
        guia_inicio.guia_del_inicio(self.preparado(), CONFI)
        self.atomic.assert_called_once_with()
        self.atomic.return_value.__enter__.assert_called_once()

    def test_si_algo_falla_el_inicio_sigue_sin_guia(self):
        self.senales.side_effect = RuntimeError('tabla inexistente')
        with self.assertLogs('seguridad.guia_inicio', level='ERROR') as registro:
            self.assertIsNone(guia_inicio.guia_del_inicio(self.preparado(), CONFI))
        self.assertIn('guía de puesta en marcha', registro.output[0])

    def test_sin_pantallas_de_la_guia_entre_sus_permisos_no_hay_guia(self):
        permitidas = {'/conversaciones/', '/whatsapp/conversaciones/'}
        self.assertIsNone(guia_inicio.guia_del_inicio(self.preparado(permitidas=permitidas), CONFI))


class PlantillaGuiaTest(SimpleTestCase):
    def pintar(self, guia):
        return render_to_string('seguridad/_guia_inicio.html', {'guia': guia})

    def test_sin_guia_no_pinta_nada(self):
        self.assertEqual(self.pintar(None).strip(), '')

    def test_cuenta_nueva_abierta_con_el_primer_paso_resaltado(self):
        html = self.pintar(armar())
        self.assertIn('Primeros pasos', html)
        self.assertNotIn('Pon en marcha tu espacio', html)
        self.assertEqual(html.count('<li class="col-12 col-md-6 col-xl-4">'), 6)
        self.assertIn('aria-valuenow="0"', html)
        self.assertIn('aria-valuemax="6"', html)
        self.assertIn('<b>0 de 6</b> (0 %)', html)
        self.assertEqual(html.count('aria-current="step"'), 1)
        self.assertEqual(html.count('btn btn-primary btn-sm'), 1)
        self.assertEqual(html.count('btn btn-sm btn-light'), 6)
        self.assertIn('<a href="/whatsapp/sesiones/" class="btn btn-primary btn-sm">Conectar WhatsApp</a>', html)
        self.assertIn('href="#redes"', html)

    def test_barra_de_avance_por_tramos_sin_estilos_en_linea(self):
        html = self.pintar(armar([sesion()], SENALES_A_MEDIAS))
        self.assertEqual(html.count('guia-inicio-lleno'), 3)
        self.assertEqual(html.count('class="progress-bar flex-fill"'), 3)
        self.assertNotIn('bg-transparent', html)
        self.assertIn('aria-selected="true" aria-controls="pp-pendientes"', html)
        self.assertIn('aria-selected="false" aria-controls="pp-hechos"', html)
        self.assertIn('aria-valuetext="3 de 6 pasos listos"', html)
        self.assertNotIn('style=', html)
        self.assertEqual(html.count('estado-badge guia-insignia-lista'), 0)
        self.assertEqual(html.count('estado-badge estado-pendiente'), 1)
        self.assertEqual(html.count('<i class="fa fa-check" aria-hidden="true"></i>'), 3)

    def test_completa_no_pinta_la_tarjeta(self):
        self.assertEqual(self.pintar(armar([sesion()], SENALES_COMPLETAS)).strip(), '')

    def test_solo_enlaza_pantallas_del_menu(self):
        permitidas = {'/crm/perfil_empresa/', '/whatsapp/etiquetas/'}
        html = self.pintar(armar(permitidas=permitidas))
        self.assertEqual(html.count('<li class="col-12 col-md-6 col-xl-4">'), 2)
        self.assertIn('href="/crm/perfil_empresa/"', html)
        self.assertIn('href="/whatsapp/etiquetas/"', html)
        self.assertNotIn('/sesiones/', html)

    def test_escapa_los_textos(self):
        guia = armar()
        guia['pasos'][0]['detalle'] = '<b>x</b>'
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', self.pintar(guia))

    def test_plantilla_y_hoja_sin_comentarios(self):
        raiz = Path(settings.BASE_DIR)
        plantilla = (raiz / 'templates/seguridad/_guia_inicio.html').read_text(encoding='utf-8')
        for hoja in ('guia_inicio.css', 'primeros_pasos.css'):
            texto = (raiz / 'static/css/seguridad' / hoja).read_text(encoding='utf-8')
            self.assertNotIn('/*', texto, hoja)
        for marca in ('{#', '<!--'):
            self.assertNotIn(marca, plantilla)

    def test_acentos_del_color_primario_sin_verde_fijo(self):
        hoja = (Path(settings.BASE_DIR) / 'static/css/seguridad/guia_inicio.css').read_text(encoding='utf-8')
        for verde in ('#25d366', '37, 211, 102', '#1fb855'):
            self.assertNotIn(verde, hoja)
