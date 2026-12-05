"""Tests de las tarjetas de red y "Mis cuentas" del inicio original: `seguridad/redes_inicio.py` y
`templates/seguridad/_cuentas_inicio.html`.

No tocan la base de datos (SimpleTestCase): las sesiones son objetos en memoria y las lecturas del
equipo y de los permisos se reemplazan con mocks; el alcance por equipo se comprueba en el SQL.
"""
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import RequestFactory, SimpleTestCase  # noqa: E402

from seguridad import funciones_inicio  # noqa: E402
from seguridad import redes_inicio  # noqa: E402

YO = 7
OTRO = 99
PERMITIDAS = {
    '/whatsapp/sesiones/', '/instagram/sesiones/', '/facebook/sesiones/', '/tiktok/sesiones/',
    '/whatsapp/conversaciones/', '/instagram/conversaciones/', '/facebook/conversaciones/',
    '/tiktok/conversaciones/',
}
CONFI = SimpleNamespace(canal_whatsapp_qr_activo=True, canal_whatsapp_api_activo=True, canal_instagram_activo=True,
                        canal_messenger_activo=True, canal_tiktok_activo=False)


def usuario(pk=YO):
    return SimpleNamespace(pk=pk, id=pk)


def sesion(pk, proveedor='baileys', estado='conectado', activo=True, dueno=YO, nombre='', numero='', telefono=''):
    config_meta = SimpleNamespace(display_phone_number=telefono, quality_rating='') if proveedor == 'meta' else None
    return SimpleNamespace(pk=pk, proveedor=proveedor, estado=estado, activo=activo, usuario_id=dueno, nombre=nombre,
                           numero=numero, ultima_conexion=None, config_meta=config_meta, modo_bot='', agente_ia=None,
                           agente_ia_id=None, auto_asignar_round_robin=False)


def preparado(sesiones=(), permitidas=PERMITIDAS, quien=YO, redes=None):
    return {'usuario': usuario(quien), 'sesiones': list(sesiones), 'permitidas': set(permitidas),
            'redes': set(redes) if redes is not None else None}


def ruta(url):
    return url.split('?')[0]


class ConCuentas(SimpleTestCase):
    def cuentas(self, sesiones=(), permitidas=PERMITIDAS, quien=YO, confi=CONFI):
        return redes_inicio.cuentas_del_inicio(preparado(sesiones, permitidas, quien), confi)

    def por_nombre(self, cuentas):
        return {cuenta['nombre']: cuenta for cuenta in cuentas['lista']}


class CuentasDelInicioTest(ConCuentas):
    def test_una_fila_por_cuenta_con_red_nombre_o_numero_y_estado(self):
        cuentas = self.cuentas([
            sesion(1, 'baileys', nombre='Ventas', numero='593990000001'),
            sesion(2, 'meta', telefono='+593 99 000 0002'),
            sesion(3, 'instagram', nombre='Marca demo', numero='marca.demo'),
            sesion(4, 'messenger', nombre='Página demo', numero='1234567890'),
            sesion(5, 'tiktok', numero='@marca.tt'),
        ])
        filas = self.por_nombre(cuentas)
        self.assertEqual(cuentas['total'], 5)
        self.assertEqual((filas['Ventas']['red_texto'], filas['Ventas']['detalle']), ('WhatsApp QR', '+593990000001'))
        self.assertEqual((filas['+593 99 000 0002']['red_texto'], filas['+593 99 000 0002']['detalle']),
                         ('WhatsApp oficial', ''))
        self.assertEqual((filas['Marca demo']['red_texto'], filas['Marca demo']['detalle']), ('Instagram', '@marca.demo'))
        self.assertEqual((filas['Página demo']['red'], filas['Página demo']['detalle']), ('facebook', ''))
        self.assertEqual(filas['@marca.tt']['red_texto'], 'TikTok')
        for fila in filas.values():
            self.assertEqual((fila['estado_texto'], fila['estado_clase']), ('Conectada', 'estado-conectado'))

    def test_ingresar_usa_la_entrada_de_la_bandeja_unica_con_la_cuenta_y_su_red(self):
        filas = self.por_nombre(self.cuentas([sesion(1, nombre='Ventas'), sesion(2, 'meta', nombre='Oficial'),
                                              sesion(3, 'instagram', nombre='Marca demo'),
                                              sesion(4, 'messenger', nombre='Página demo'),
                                              sesion(5, 'tiktok', nombre='Marca TT')]))
        self.assertEqual(filas['Ventas']['boton'], {'texto': 'Ingresar', 'url': '/conversaciones/?cuenta=1&red=whatsapp',
                                                    'clase': 'btn-primary'})
        self.assertEqual(filas['Oficial']['boton']['url'], '/conversaciones/?cuenta=2&red=whatsapp')
        self.assertEqual(filas['Marca demo']['boton']['url'], '/conversaciones/?cuenta=3&red=instagram')
        self.assertEqual(filas['Página demo']['boton']['url'], '/conversaciones/?cuenta=4&red=facebook')
        self.assertEqual(filas['Marca TT']['boton']['url'], '/conversaciones/?cuenta=5&red=tiktok')

    def test_ingresar_sigue_la_regla_de_prefijo_de_secure_module(self):
        filas = self.por_nombre(self.cuentas([sesion(1, nombre='Ventas'), sesion(2, 'instagram', nombre='Marca')],
                                             permitidas={'/whatsapp/'}))
        self.assertEqual(filas['Ventas']['boton']['texto'], 'Ingresar')
        self.assertIsNone(filas['Marca']['boton'])
        self.assertTrue(redes_inicio.puede_abrir({'/whatsapp/conversaciones/'}, '/WhatsApp/Conversaciones/'))
        self.assertFalse(redes_inicio.puede_abrir({'/whatsapp/conversaciones/'}, '/whatsapp/'))

    def test_cuenta_caida_del_responsable_lleva_a_reconectar(self):
        fila = self.cuentas([sesion(1, estado='desconectado', nombre='Ventas', numero='593990000001')])['lista'][0]
        self.assertEqual((fila['estado_texto'], fila['estado_clase']), ('Desconectada', 'estado-error'))
        self.assertEqual((fila['boton']['texto'], fila['boton']['clase']), ('Reconectar', 'btn-danger'))
        self.assertEqual(fila['boton']['url'], '/whatsapp/sesiones/?criterio=593990000001')
        self.assertEqual(fila['nota'], '')

    def test_cuenta_caida_de_otro_responsable_deja_ingresar_y_avisa(self):
        fila = self.cuentas([sesion(1, 'instagram', estado='error', dueno=OTRO, nombre='Marca demo')])['lista'][0]
        self.assertEqual(fila['estado_texto'], 'Con error')
        self.assertEqual(fila['boton']['texto'], 'Ingresar')
        self.assertEqual(fila['nota'], redes_inicio.NOTA_AVISAR)

    def test_pendiente_del_responsable_termina_de_conectar(self):
        fila = self.cuentas([sesion(1, 'instagram', estado='pendiente', nombre='Marca demo')])['lista'][0]
        self.assertEqual((fila['estado_texto'], fila['estado_clase']), ('Pendiente', 'estado-pendiente'))
        self.assertEqual(fila['boton'], {'texto': 'Terminar de conectar', 'url': '/instagram/sesiones/',
                                         'clase': 'btn-primary'})

    def test_pausada_del_responsable_lleva_a_reactivarla(self):
        fila = self.cuentas([sesion(1, estado='conectado', activo=False, nombre='Ventas')])['lista'][0]
        self.assertEqual((fila['estado'], fila['estado_texto'], fila['estado_punto']),
                         ('pausado', 'Pausada', 'desconectado'))
        self.assertEqual(fila['boton'], {'texto': 'Reactivar', 'url': '/whatsapp/sesiones/?criterio=Ventas',
                                         'clase': 'btn-light'})

    def test_pausada_de_otro_responsable_no_ofrece_ingresar(self):
        fila = self.cuentas([sesion(1, 'instagram', activo=False, dueno=OTRO, nombre='Marca')])['lista'][0]
        self.assertEqual(fila['estado_texto'], 'Pausada')
        self.assertIsNone(fila['boton'])
        self.assertEqual(fila['nota'], '')

    def test_usuario_normal_sin_permiso_del_modulo_no_recibe_ese_enlace(self):
        permitidas = {'/whatsapp/conversaciones/', '/whatsapp/sesiones/'}
        cuentas = self.cuentas([sesion(1, nombre='Ventas'), sesion(2, 'instagram', nombre='Marca demo'),
                                sesion(3, 'instagram', estado='desconectado', nombre='Marca caída')], permitidas)
        filas = self.por_nombre(cuentas)
        self.assertEqual(filas['Ventas']['boton']['url'], '/conversaciones/?cuenta=1&red=whatsapp')
        self.assertIsNone(filas['Marca demo']['boton'])
        self.assertIsNone(filas['Marca caída']['boton'])
        html = render_to_string('seguridad/_cuentas_inicio.html', {'cuentas': cuentas})
        self.assertNotIn('red=instagram', html)
        self.assertNotIn('/instagram/', html)

    def test_ningun_enlace_sale_de_los_permisos(self):
        sesiones = [sesion(1, nombre='a'), sesion(2, 'meta', estado='error', nombre='b'),
                    sesion(3, 'instagram', estado='pendiente', nombre='c'), sesion(4, 'messenger', nombre='d'),
                    sesion(5, 'tiktok', estado='desconectado', dueno=OTRO, nombre='e')]
        bandeja = {'whatsapp': '/whatsapp/conversaciones/', 'instagram': '/instagram/conversaciones/',
                   'facebook': '/facebook/conversaciones/', 'tiktok': '/tiktok/conversaciones/'}
        for quitar in sorted(PERMITIDAS):
            permitidas = PERMITIDAS - {quitar}
            for fila in self.cuentas(sesiones, permitidas)['lista']:
                if not fila['boton']:
                    continue
                if fila['boton']['texto'] == 'Ingresar':
                    self.assertIn(bandeja[fila['red']], permitidas, (quitar, fila['nombre']))
                else:
                    self.assertIn(ruta(fila['boton']['url']), permitidas, (quitar, fila['nombre']))

    def test_primero_las_que_piden_atencion_luego_por_red_y_nombre(self):
        cuentas = self.cuentas([
            sesion(1, 'instagram', nombre='Zeta'), sesion(2, nombre='Beta'), sesion(3, nombre='Alfa'),
            sesion(4, 'messenger', estado='desconectado', nombre='Caída'), sesion(5, activo=False, nombre='Pausa'),
            sesion(6, 'instagram', estado='pendiente', nombre='Pendiente'),
        ])
        self.assertEqual([fila['nombre'] for fila in cuentas['lista']],
                         ['Caída', 'Pendiente', 'Pausa', 'Alfa', 'Beta', 'Zeta'])
        self.assertEqual(cuentas['conectadas'], 3)

    def test_seis_a_la_vista_y_el_resto_se_despliega(self):
        cuentas = self.cuentas([sesion(pk, nombre=f'Cuenta {pk}') for pk in range(1, 9)])
        self.assertEqual((cuentas['total'], cuentas['limite'], cuentas['ocultas']), (8, 6, 2))

    def test_sin_cuentas_invita_a_conectar_las_redes_que_puede_abrir(self):
        cuentas = self.cuentas([])
        self.assertEqual(cuentas['total'], 0)
        self.assertEqual([(red['nombre'], red['url']) for red in cuentas['conectar']], [
            ('WhatsApp', '/whatsapp/sesiones/'), ('Instagram', '/instagram/sesiones/'), ('Facebook', '/facebook/sesiones/'),
        ])
        self.assertEqual(cuentas['url_conectar'], '/whatsapp/sesiones/')

    def test_sin_cuentas_ni_tableros_que_abrir_no_se_muestra(self):
        self.assertIsNone(self.cuentas([], permitidas={'/whatsapp/conversaciones/'}))

    def test_sin_datos_preparados_no_se_muestra(self):
        self.assertIsNone(redes_inicio.cuentas_del_inicio(None, CONFI))

    def test_si_algo_falla_no_se_muestra_y_queda_en_el_log(self):
        with mock.patch.object(funciones_inicio, '_fila_sesion', side_effect=RuntimeError('falla')), \
                self.assertLogs('seguridad.redes_inicio', level='ERROR'):
            self.assertIsNone(self.cuentas([sesion(1)]))


class AlcanceDelEquipoTest(ConCuentas):
    def test_las_sesiones_del_equipo_salen_de_sesiones_del_usuario(self):
        quien = usuario()
        with mock.patch('whatsapp.permisos_sesion.sesiones_del_usuario', return_value='SUBCONSULTA') as alcance, \
                mock.patch('whatsapp.models.SesionWhatsApp.objects') as objetos:
            objetos.filter.return_value.select_related.return_value.order_by.return_value = []
            funciones_inicio.sesiones_del_equipo(quien)
        alcance.assert_called_once_with(quien)
        objetos.filter.assert_called_once_with(pk__in='SUBCONSULTA')

    def test_sesiones_del_usuario_solo_mira_al_dueno_y_a_los_miembros(self):
        from whatsapp.models import SesionWhatsApp
        from whatsapp.permisos_sesion import sesiones_del_usuario
        sql = str(SesionWhatsApp.objects.filter(pk__in=sesiones_del_usuario(get_user_model()(pk=YO))).query)
        self.assertEqual(len(re.findall(r'"usuario_id" = 7\b', sql)), 2)
        self.assertNotIn(f'= {OTRO}', sql)

    def test_un_usuario_no_ve_cuentas_de_otro_equipo(self):
        equipos = {YO: [sesion(1, nombre='Ventas de mi equipo')],
                   OTRO: [sesion(2, dueno=OTRO, nombre='Cuenta de otro equipo')]}
        with mock.patch.object(funciones_inicio, 'sesiones_del_equipo', side_effect=lambda u: equipos[u.pk]), \
                mock.patch.object(funciones_inicio, 'urls_permitidas', return_value=PERMITIDAS), \
                mock.patch('seguridad.etapas.redes_visibles', return_value={'whatsapp'}), \
                mock.patch.object(redes_inicio, 'transaction', SimpleNamespace(atomic=mock.MagicMock())):
            mias = redes_inicio.cuentas_del_inicio(redes_inicio.preparar_inicio(usuario(YO), {}), CONFI)
            ajenas = redes_inicio.cuentas_del_inicio(redes_inicio.preparar_inicio(usuario(OTRO), {}), CONFI)
        self.assertEqual([fila['nombre'] for fila in mias['lista']], ['Ventas de mi equipo'])
        self.assertEqual([fila['nombre'] for fila in ajenas['lista']], ['Cuenta de otro equipo'])
        html = render_to_string('seguridad/_cuentas_inicio.html', {'cuentas': mias})
        self.assertIn('Ventas de mi equipo', html)
        self.assertNotIn('otro equipo', html)
        self.assertNotIn('cuenta=2', html)


class PrepararInicioTest(SimpleTestCase):
    def setUp(self):
        self.atomic = mock.MagicMock()
        parches = (
            mock.patch.object(redes_inicio, 'transaction', SimpleNamespace(atomic=self.atomic)),
            mock.patch.object(funciones_inicio, 'sesiones_del_equipo', return_value=['s']),
            mock.patch.object(funciones_inicio, 'urls_permitidas', return_value={'/x/'}),
            mock.patch('seguridad.etapas.redes_visibles', return_value={'whatsapp'}),
        )
        self.sesiones, self.urls, self.redes = [parche.start() for parche in parches][1:]
        for parche in parches:
            self.addCleanup(parche.stop)

    def test_usa_los_permisos_del_menu_por_redes_no_lo_que_el_menu_muestra(self):
        quien = usuario()
        listo = redes_inicio.preparar_inicio(quien, {'modulos_permitidos_id': [1, 2], 'modulos_id': [1]})
        self.urls.assert_called_once_with([1, 2])
        self.sesiones.assert_called_once_with(quien)
        self.assertEqual(listo, {'usuario': quien, 'sesiones': ['s'], 'permitidas': {'/x/'}, 'redes': {'whatsapp'}})

    def test_las_redes_salen_de_redes_visibles_del_usuario_en_cualquier_perfil(self):
        for quien in (usuario(), SimpleNamespace(pk=1, id=1, is_superuser=True)):
            self.redes.reset_mock()
            for perfil in ({'perfil_activo': 'cliente'}, {'perfil_activo': 'administrativo'}):
                self.assertEqual(redes_inicio.preparar_inicio(quien, perfil)['redes'], {'whatsapp'})
                self.redes.assert_called_with(quien)

    def test_sin_permisos_del_menu_por_redes_usa_los_del_menu(self):
        redes_inicio.preparar_inicio(usuario(), {'modulos_id': [3]})
        self.urls.assert_called_once_with([3])

    def test_corre_dentro_de_un_punto_de_guardado(self):
        redes_inicio.preparar_inicio(usuario(), {})
        self.atomic.assert_called_once_with()
        self.atomic.return_value.__enter__.assert_called_once()

    def test_si_la_lectura_falla_el_inicio_sale_sin_cuentas(self):
        self.sesiones.side_effect = RuntimeError('tabla inexistente')
        with self.assertLogs('seguridad.redes_inicio', level='ERROR'):
            self.assertIsNone(redes_inicio.preparar_inicio(usuario(), {}))


class RedesProximasTest(SimpleTestCase):
    def test_linkedin_y_youtube_ya_no_son_proximas_y_salen_como_conectables(self):
        self.assertEqual(redes_inicio.redes_proximas(), ())
        conectables, proximas = redes_inicio._redes_de_la_plataforma(CONFI_TODAS)
        self.assertEqual(proximas, [])
        self.assertEqual([(red['clave'], red['nombre']) for red in conectables[-2:]],
                         [('youtube', 'YouTube'), ('linkedin', 'LinkedIn')])
        self.assertTrue(all(red['icono'].startswith('fab fa-') for red in conectables))

    def test_una_red_proxima_de_ejemplo_sale_de_la_capa_de_datos(self):
        ejemplo = ({'clave': 'ejemplo', 'nombre': 'Ejemplo', 'icono': 'fab fa-ejemplo', 'uso': ''},)
        with mock.patch('seguridad.funciones_inicio_v2.REDES_PROXIMAS', ejemplo):
            self.assertEqual(redes_inicio.redes_proximas(), ejemplo)


class PlantillaCuentasTest(ConCuentas):
    def pintar(self, cuentas):
        return render_to_string('seguridad/_cuentas_inicio.html', {'cuentas': cuentas})

    def test_sin_cuentas_que_mostrar_no_pinta_nada(self):
        self.assertEqual(self.pintar(None).strip(), '')

    def test_cada_cuenta_con_red_estado_y_boton(self):
        html = self.pintar(self.cuentas([sesion(1, nombre='Ventas', numero='593990000001'),
                                         sesion(2, 'instagram', estado='desconectado', nombre='Marca demo')]))
        self.assertIn('Mis redes', html)
        self.assertIn('1 de 2 cuentas conectadas', html)
        self.assertEqual(html.count('<li class="col-12 col-md-6">'), 2)
        self.assertIn('canal-badge canal-baileys">WhatsApp QR</span>', html)
        self.assertIn('estado-badge estado-error"><span class="dot"></span> Desconectada', html)
        self.assertIn('href="/conversaciones/?cuenta=1&amp;red=whatsapp" class="btn btn-sm btn-primary"', html)
        self.assertIn('aria-label="Reconectar: Marca demo">Reconectar</a>', html)
        self.assertIn('href="/whatsapp/sesiones/" class="mi-red-conectar"', html)
        self.assertNotIn('style=', html)

    def test_se_ven_todas_las_cuentas_sin_plegar(self):
        html = self.pintar(self.cuentas([sesion(pk, nombre=f'Cuenta {pk}') for pk in range(1, 9)]))
        self.assertEqual(html.count('<li class="col-12 col-md-6">'), 8)
        self.assertNotIn('collapse', html)

    def test_sin_cuentas_invita_a_conectar(self):
        html = self.pintar(self.cuentas([]))
        self.assertIn('Todavía no tienes cuentas conectadas', html)
        self.assertIn('Conectar Instagram', html)
        self.assertNotIn('Conectar TikTok', html)
        self.assertNotIn('Conectar otra cuenta', html)

    def test_escapa_los_nombres(self):
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', self.pintar(self.cuentas([sesion(1, nombre='<b>x</b>')])))

    def test_plantilla_y_hoja_sin_comentarios(self):
        raiz = Path(settings.BASE_DIR)
        plantilla = (raiz / 'templates/seguridad/_cuentas_inicio.html').read_text(encoding='utf-8')
        hoja = (raiz / 'static/css/seguridad/redes_inicio.css').read_text(encoding='utf-8')
        for marca in ('{#', '<!--'):
            self.assertNotIn(marca, plantilla)
        self.assertNotIn('/*', hoja)
        for verde in ('#25d366', '37, 211, 102', '#1fb855'):
            self.assertNotIn(verde, hoja)


CONFI_TODAS = SimpleNamespace(canal_whatsapp_qr_activo=True, canal_whatsapp_api_activo=True, canal_instagram_activo=True,
                              canal_messenger_activo=True, canal_tiktok_activo=True)


class TarjetaSinRedesTest(SimpleTestCase):
    def test_las_seis_redes_en_el_orden_de_las_tarjetas_todas_conectables(self):
        tarjeta = redes_inicio.tarjeta_sin_redes(preparado([]), CONFI_TODAS)
        self.assertEqual([(red['clave'], red['pronto']) for red in tarjeta['redes']], [
            ('whatsapp', False), ('facebook', False), ('instagram', False), ('tiktok', False),
            ('youtube', False), ('linkedin', False),
        ])
        self.assertEqual(tarjeta['texto'], 'Conecta WhatsApp, Facebook, Instagram, TikTok, YouTube o LinkedIn para empezar a recibir '
                                           'conversaciones.')
        self.assertEqual(tarjeta['url_conectar'], '/whatsapp/sesiones/')

    def test_las_proximas_salen_de_redes_proximas(self):
        self.assertFalse(any(red['pronto'] for red in redes_inicio.tarjeta_sin_redes(preparado([]), CONFI_TODAS)['redes']))
        ejemplo = ({'clave': 'ejemplo', 'nombre': 'Ejemplo', 'icono': 'fab fa-ejemplo', 'uso': ''},)
        with mock.patch('seguridad.funciones_inicio_v2.REDES_PROXIMAS', ejemplo):
            tarjeta = redes_inicio.tarjeta_sin_redes(preparado([]), CONFI_TODAS)
        self.assertEqual([(red['clave'], red['icono']) for red in tarjeta['redes'] if red['pronto']],
                         [('ejemplo', 'fab fa-ejemplo')])
        self.assertTrue(tarjeta['texto'].endswith('conversaciones. Ejemplo, muy pronto.'))
        self.assertNotIn('LinkedIn y YouTube, muy pronto', tarjeta['texto'])

    def test_solo_se_ofrecen_las_redes_activas_en_la_plataforma(self):
        tarjeta = redes_inicio.tarjeta_sin_redes(preparado([]), CONFI)
        self.assertEqual([red['clave'] for red in tarjeta['redes']],
                         ['whatsapp', 'facebook', 'instagram', 'youtube', 'linkedin'])
        self.assertEqual(tarjeta['texto'], 'Conecta WhatsApp, Facebook, Instagram, YouTube o LinkedIn para empezar a recibir '
                                           'conversaciones.')

    def test_sin_redes_activas_ofrece_todas(self):
        tarjeta = redes_inicio.tarjeta_sin_redes(preparado([]), SimpleNamespace())
        self.assertEqual(sum(1 for red in tarjeta['redes'] if not red['pronto']), 6)

    def test_el_boton_va_a_conectar_redes_de_etapas_y_respeta_permisos(self):
        from seguridad.etapas import URL_CONECTAR_REDES
        self.assertEqual(redes_inicio.tarjeta_sin_redes(preparado([], permitidas={'/whatsapp/'}), CONFI)['url_conectar'],
                         URL_CONECTAR_REDES)
        sin_permiso = preparado([], permitidas={'/whatsapp/conversaciones/'})
        self.assertEqual(redes_inicio.tarjeta_sin_redes(sin_permiso, CONFI)['url_conectar'], '')
        self.assertEqual(redes_inicio.tarjeta_sin_redes(None, CONFI)['url_conectar'], '')

    def test_si_algo_falla_devuelve_none_y_queda_en_el_log(self):
        with mock.patch('seguridad.funciones_inicio_v2._canal_habilitado', side_effect=RuntimeError('falla')), \
                self.assertLogs('seguridad.redes_inicio', level='ERROR'):
            self.assertIsNone(redes_inicio.tarjeta_sin_redes(preparado([]), CONFI))


class TarjetaSinRedesPlantillaTest(SimpleTestCase):
    """La tarjeta "Aún no has enlazado ninguna red" es de cualquier red, sin verde, y no se repite si se ve
    "Mis cuentas"."""

    def pintar(self, cuentas, tiene_sesiones=False, sin_redes=None):
        peticion = RequestFactory().get('/panel/')
        peticion.user = SimpleNamespace(first_name='Ana', username='ana', is_authenticated=True, is_superuser=False)
        return render_to_string('seguridad/index.html', {
            'request': peticion, 'PERFIL_EXISTE': True, 'tiene_sesiones': tiene_sesiones, 'cuentas': cuentas,
            'sin_redes': sin_redes, 'canales_resumen': [], 'redes_proximas': (),
        })

    def test_cuenta_nueva_con_mis_cuentas_no_repite_la_tarjeta(self):
        html = self.pintar(redes_inicio.cuentas_del_inicio(preparado([]), CONFI),
                           sin_redes=redes_inicio.tarjeta_sin_redes(preparado([]), CONFI))
        self.assertIn('Todavía no tienes cuentas conectadas', html)
        self.assertNotIn('Aún no has enlazado', html)

    def test_sin_mis_cuentas_sale_la_tarjeta_de_cualquier_red(self):
        html = self.pintar(None, sin_redes=redes_inicio.tarjeta_sin_redes(preparado([]), CONFI_TODAS))
        self.assertIn('Aún no has enlazado ninguna red', html)
        self.assertIn('Conecta WhatsApp, Facebook, Instagram, TikTok, YouTube o LinkedIn para empezar a recibir conversaciones.', html)
        self.assertNotIn('muy pronto', html)
        tarjeta = html.split('class="pp-cta-empty"', 1)[1].split('Aún no has enlazado', 1)[0]
        self.assertEqual(re.findall(r'pp-cta-red pp-cta-red-(\w+)', tarjeta),
                         ['whatsapp', 'facebook', 'instagram', 'tiktok', 'youtube', 'linkedin'])
        self.assertNotIn('pp-cta-red-pronto', tarjeta)
        self.assertNotIn('Próximamente', tarjeta)
        self.assertIn('<a href="/whatsapp/sesiones/" class="pp-btn">', html)
        self.assertIn('Conectar redes', html)
        for viejo in ('ningún canal', 'WhatsApp Business o Baileys', 'Enlazar primera sesión'):
            self.assertNotIn(viejo, html)

    def test_sin_permiso_de_conectar_redes_sale_sin_boton(self):
        html = self.pintar(None, sin_redes=redes_inicio.tarjeta_sin_redes(
            preparado([], permitidas={'/whatsapp/conversaciones/'}), CONFI))
        self.assertIn('Aún no has enlazado ninguna red', html)
        self.assertNotIn('Conectar redes', html)

    def test_sin_datos_de_la_tarjeta_usa_el_texto_general_sin_boton(self):
        html = self.pintar(None)
        self.assertIn('Conecta tus redes para empezar a recibir conversaciones.', html)
        self.assertNotIn('Conectar redes', html)

    def test_con_cuentas_salen_los_indicadores_sin_la_tarjeta(self):
        html = self.pintar(redes_inicio.cuentas_del_inicio(preparado([sesion(1, nombre='Ventas')]), CONFI), True)
        self.assertIn('class="pp-kpis"', html)
        self.assertNotIn('Aún no has enlazado', html)

    def test_la_tarjeta_usa_el_primario_y_el_verde_solo_en_el_icono_de_whatsapp(self):
        hoja = (Path(settings.BASE_DIR) / 'static/stylenew/panel_principal.css').read_text(encoding='utf-8')
        inicio = hoja.index('.pp-cta-empty {')
        tarjeta = hoja[inicio:hoja.index('}', hoja.index('.pp-cta-empty .pp-btn:hover'))]
        self.assertIn('var(--bs-primary)', tarjeta.split('}', 1)[0])
        for verde in ('#128c7e', '#0b6b5f', 'linear-gradient'):
            self.assertNotIn(verde, tarjeta)
        self.assertEqual(re.findall(r'([^{}]+)\{[^}]*#25d366', tarjeta), ['\n.pp-cta-red-whatsapp '])

    def test_el_texto_sobre_el_primario_sigue_el_contraste_del_tema(self):
        hoja = (Path(settings.BASE_DIR) / 'static/stylenew/panel_principal.css').read_text(encoding='utf-8')

        def bloque(selector):
            return hoja.split(f'\n{selector} {{', 1)[1].split('}', 1)[0]

        for selector in ('.pp-cta-empty', '.pp-btn-primary', '.pp-btn-primary:hover', '.pp-cta-red-etiqueta'):
            self.assertIn('color: var(--fc-marca-contraste, #1f2937);', bloque(selector), selector)
        for cuerpo in re.findall(r'\{([^}]*)\}', hoja):
            if re.search(r'background(?:-color)?: var\(--bs-primary\)', cuerpo):
                self.assertIn('color: var(--fc-marca-contraste', cuerpo)
        for selector in ('.pp-section-link', '.pp-cta-empty .pp-btn i'):
            self.assertIn('color: var(--fc-accion-texto, ', bloque(selector), selector)


CANALES_DEF = (
    ('whatsapp', 'WhatsApp', ('baileys', 'meta'), '/whatsapp/conversaciones/', '/whatsapp/sesiones/'),
    ('facebook', 'Facebook', ('messenger',), '/facebook/conversaciones/', '/facebook/sesiones/'),
    ('instagram', 'Instagram', ('instagram',), '/instagram/conversaciones/', '/instagram/sesiones/'),
    ('tiktok', 'TikTok', ('tiktok',), '/tiktok/conversaciones/', '/tiktok/sesiones/'),
)
TODAS = {'whatsapp', 'facebook', 'instagram', 'tiktok'}


class FilaDeRedesTest(SimpleTestCase):
    def claves(self, redes):
        return [canal[0] for canal in redes_inicio.canales_de_la_fila(CANALES_DEF, preparado(redes=redes))]

    def test_sin_redes_la_fila_queda_vacia(self):
        self.assertEqual(self.claves(set()), [])

    def test_una_red(self):
        self.assertEqual(self.claves({'whatsapp'}), ['whatsapp'])

    def test_varias_redes_en_el_orden_de_las_tarjetas(self):
        self.assertEqual(self.claves({'instagram', 'whatsapp'}), ['whatsapp', 'instagram'])

    def test_sin_datos_preparados_salen_las_cuatro_de_siempre(self):
        self.assertEqual([c[0] for c in redes_inicio.canales_de_la_fila(CANALES_DEF, None)],
                         ['whatsapp', 'facebook', 'instagram', 'tiktok'])


class TarjetaConectarRedTest(SimpleTestCase):
    def tarjeta(self, redes, permitidas=PERMITIDAS, confi=None):
        return redes_inicio.tarjeta_conectar_red(preparado(permitidas=permitidas, redes=redes), confi or CONFI_TODAS)

    def test_con_whatsapp_e_instagram_faltan_las_demas_incluidas_youtube_y_linkedin(self):
        tarjeta = self.tarjeta({'whatsapp', 'instagram'})
        self.assertEqual(tarjeta['url'], '/whatsapp/sesiones/')
        self.assertEqual([red['clave'] for red in tarjeta['faltan']], ['facebook', 'tiktok', 'youtube', 'linkedin'])
        self.assertEqual(tarjeta['proximas'], [])
        self.assertEqual(tarjeta['etiqueta'], 'Conectar otra red. Faltan Facebook, TikTok, YouTube y LinkedIn.')

    def test_con_las_cuatro_quedan_youtube_y_linkedin_por_conectar(self):
        tarjeta = self.tarjeta(TODAS)
        self.assertEqual([red['clave'] for red in tarjeta['faltan']], ['youtube', 'linkedin'])
        self.assertEqual(tarjeta['proximas'], [])
        self.assertEqual(tarjeta['etiqueta'], 'Conectar otra red. Faltan YouTube y LinkedIn.')

    def test_una_red_proxima_de_ejemplo_sigue_saliendo_en_texto(self):
        ejemplo = ({'clave': 'ejemplo', 'nombre': 'Ejemplo', 'icono': 'fab fa-ejemplo', 'uso': ''},)
        with mock.patch('seguridad.funciones_inicio_v2.REDES_PROXIMAS', ejemplo):
            tarjeta = self.tarjeta(TODAS)
        self.assertEqual([red['clave'] for red in tarjeta['proximas']], ['ejemplo'])
        self.assertTrue(tarjeta['etiqueta'].endswith('Ejemplo, muy pronto.'))

    def test_las_redes_apagadas_en_la_plataforma_no_se_ofrecen(self):
        self.assertEqual([red['clave'] for red in self.tarjeta({'whatsapp'}, confi=CONFI)['faltan']],
                         ['facebook', 'instagram', 'youtube', 'linkedin'])

    def test_sin_permiso_de_conectar_redes_no_hay_tarjeta(self):
        self.assertIsNone(self.tarjeta({'whatsapp'}, permitidas={'/whatsapp/conversaciones/'}))

    def test_sin_redes_o_sin_datos_no_hay_tarjeta(self):
        self.assertIsNone(self.tarjeta(set()))
        self.assertIsNone(redes_inicio.tarjeta_conectar_red(None, CONFI_TODAS))
        self.assertIsNone(redes_inicio.tarjeta_conectar_red(preparado(), CONFI_TODAS))

    def test_si_algo_falla_no_hay_tarjeta_y_queda_en_el_log(self):
        with mock.patch('seguridad.funciones_inicio_v2._canal_habilitado', side_effect=RuntimeError('falla')), \
                self.assertLogs('seguridad.redes_inicio', level='ERROR'):
            self.assertIsNone(self.tarjeta({'whatsapp'}))


class MisRedesTest(ConCuentas):
    """Las cuentas del inicio agrupadas por red, una sola vez, con los accesos que cada red permite."""

    def redes(self, sesiones, permitidas=PERMITIDAS):
        listo = preparado(sesiones, permitidas)
        return redes_inicio.mis_redes_del_inicio(redes_inicio.cuentas_del_inicio(listo, CONFI), listo)

    def test_sin_cuentas_no_hay_redes(self):
        self.assertEqual(redes_inicio.mis_redes_del_inicio(None, preparado()), [])
        self.assertEqual(self.redes([]), [])

    def test_una_red_por_grupo_en_el_orden_de_siempre(self):
        redes = self.redes([sesion(1, 'instagram', nombre='Marca'), sesion(2, nombre='Ventas'),
                            sesion(3, 'meta', nombre='Oficial')])
        self.assertEqual([red['clave'] for red in redes], ['whatsapp', 'instagram'])
        self.assertEqual(sorted(cuenta['nombre'] for cuenta in redes[0]['cuentas']), ['Oficial', 'Ventas'])

    def test_una_pausada_no_cuenta_como_conectada(self):
        red = self.redes([sesion(1, nombre='Uno'), sesion(2, activo=False, nombre='Dos'),
                          sesion(3, estado='error', nombre='Tres')])[0]
        self.assertEqual((red['total'], red['conectadas'], red['pausadas'], red['caidas']), (3, 1, 1, 1))

    def test_accesos_de_cada_red_solo_hacia_lo_permitido(self):
        permitidas = PERMITIDAS | {'/conversaciones/', '/publicaciones/', '/comentarios/'}
        instagram = self.redes([sesion(1, 'instagram', nombre='Marca')], permitidas)[0]
        self.assertEqual([acceso['nombre'] for acceso in instagram['accesos']],
                         ['Mensajes', 'Publicaciones', 'Reels', 'Videos', 'Historias', 'Comentarios', 'Conexión'])
        self.assertEqual(instagram['accesos'][2]['url'], '/publicaciones/instagram/reels/')
        self.assertEqual(instagram['previstos'], [])
        whatsapp = self.redes([sesion(1, nombre='Ventas')], permitidas)[0]
        self.assertEqual([acceso['nombre'] for acceso in whatsapp['accesos']], ['Mensajes', 'Conexión'])
        sin_bandeja = self.redes([sesion(1, 'instagram', nombre='Marca')])[0]
        self.assertEqual([acceso['nombre'] for acceso in sin_bandeja['accesos']], ['Conexión'])


class MisRedesPlantillaTest(SimpleTestCase):
    """"Mis redes" del inicio: un bloque por red con sus cuentas y "Conectar otra red" punteada, sin el primario de fondo."""

    def pintar(self, sesiones, redes, permitidas=PERMITIDAS):
        listo = preparado(sesiones, permitidas=permitidas, redes=redes)
        cuentas = redes_inicio.cuentas_del_inicio(listo, CONFI_TODAS)
        return render_to_string('seguridad/_cuentas_inicio.html', {
            'cuentas': cuentas, 'mis_redes': redes_inicio.mis_redes_del_inicio(cuentas, listo),
            'conectar_red': redes_inicio.tarjeta_conectar_red(listo, CONFI_TODAS),
        })

    def bloques(self, html):
        return re.findall(r'mi-red-icono mi-red-(\w+)', html)

    def test_sin_cuentas_el_ancla_queda_en_el_inicio(self):
        peticion = RequestFactory().get('/panel/')
        peticion.user = SimpleNamespace(first_name='Ana', username='ana', is_authenticated=True, is_superuser=False)
        html = render_to_string('seguridad/index.html', {'request': peticion, 'PERFIL_EXISTE': False, 'cuentas': None})
        self.assertIn('<div id="redes">', html)
        self.assertNotIn('mi-red', html)
        self.assertNotIn('panel-canales-row', html)

    def test_un_bloque_por_red_y_sin_repetir_la_red_en_cada_cuenta(self):
        html = self.pintar([sesion(1, nombre='Ventas'), sesion(2, 'instagram', nombre='Marca')], {'whatsapp', 'instagram'},
                           permitidas=PERMITIDAS | {'/conversaciones/', '/publicaciones/', '/comentarios/'})
        self.assertEqual(self.bloques(html), ['whatsapp', 'instagram'])
        self.assertIn('canal-badge canal-baileys">WhatsApp QR</span>', html)
        self.assertNotIn('canal-badge canal-instagram', html)
        self.assertIn('href="/conversaciones/instagram/" class="mi-red-acceso" title="Mensajes" aria-label="Mensajes de Instagram"', html)
        self.assertNotIn('mi-red-acceso-pronto', html)
        self.assertIn('href="/publicaciones/instagram/historias/" class="mi-red-acceso"', html)

    def test_conectar_otra_red_ofrece_youtube_y_linkedin_sin_proximamente(self):
        html = self.pintar([sesion(1, nombre='Ventas')], {'whatsapp'})
        self.assertIn('class="mi-red-conectar"', html)
        self.assertNotIn('Próximamente', html)
        self.assertIn('fa-youtube', html)
        self.assertIn('fa-linkedin', html)

    def test_sin_permiso_de_conectar_no_hay_tarjeta_conectar(self):
        html = self.pintar([sesion(1, nombre='Ventas')], {'whatsapp'}, permitidas={'/whatsapp/conversaciones/'})
        self.assertNotIn('Conectar otra red', html)

    def test_con_conectar_otra_red_mis_cuentas_no_repite_su_boton(self):
        listo = preparado([sesion(1, nombre='Ventas')], redes={'whatsapp'})
        contexto = {'cuentas': redes_inicio.cuentas_del_inicio(listo, CONFI_TODAS),
                    'conectar_red': redes_inicio.tarjeta_conectar_red(listo, CONFI_TODAS)}
        html = render_to_string('seguridad/_cuentas_inicio.html', contexto)
        self.assertNotIn('Conectar otra cuenta', html)
        contexto['conectar_red'] = None
        self.assertIn('Conectar otra cuenta', render_to_string('seguridad/_cuentas_inicio.html', contexto))

    def test_la_tarjeta_conectar_es_punteada_y_sin_el_primario_de_fondo(self):
        hoja = (Path(settings.BASE_DIR) / 'static/css/seguridad/redes_inicio.css').read_text(encoding='utf-8')
        bloque = hoja.split('.mi-red-conectar {', 1)[1].split('}', 1)[0]
        self.assertIn('dashed', bloque)
        self.assertNotIn('--bs-primary', bloque)
        self.assertNotIn('canal-conectar', hoja)
