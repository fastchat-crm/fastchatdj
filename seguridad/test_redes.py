"""Pruebas de la lista única de redes (seguridad/redes.py), del paso "Conectar una red" de
/whatsapp/sesiones/ y de la pestaña "WhatsApp QR (Baileys)" de /seguridad/conexiones/.

Sin base ni red: se apoyan en `SinBase` de `seguridad.test_conexiones` (base cortada, `requests.get`
parcheado para fallar si alguien llama). Desde el árbol:

    python /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_redes
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import requests
from django.conf import settings
from django.core.cache import cache
from django.template.loader import render_to_string

from seguridad import conexiones as cx
from seguridad import redes
from seguridad import view_conexiones as vista
from seguridad.test_conexiones import RUTA, SinBase, UsuarioFalso, respuesta_http

ARBOL = Path(settings.BASE_DIR)
PLANTILLAS_SESIONES = ARBOL / 'whatsapp' / 'templates' / 'whatsapp' / 'sesiones'
TODAS_ACTIVAS = {'whatsapp_api': True, 'whatsapp_qr': True, 'messenger': True, 'instagram': True, 'tiktok': True,
                 'linkedin': True, 'youtube': True}
TODAS_LAS_URLS = {'/whatsapp/sesiones/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/tiktok/'}
NOMBRES = ['WhatsApp API oficial', 'WhatsApp QR (Baileys)', 'Facebook', 'Instagram', 'TikTok', 'LinkedIn', 'YouTube']


def por_clave(tarjetas):
    return {tarjeta['clave']: tarjeta for tarjeta in tarjetas}


class ListaUnicaTest(SinBase):
    def test_todas_las_redes_en_un_solo_orden_y_con_un_solo_nombre(self):
        self.assertEqual([red['clave'] for red in redes.REDES],
                         ['whatsapp_api', 'whatsapp_qr', 'facebook', 'instagram', 'tiktok', 'linkedin', 'youtube'])
        self.assertEqual([red['nombre'] for red in redes.REDES], NOMBRES)
        self.assertEqual({red['red'] for red in redes.REDES},
                         {'whatsapp', 'facebook', 'instagram', 'tiktok', 'linkedin', 'youtube'})
        self.assertEqual(redes.PROXIMAS, ())
        self.assertEqual({red['estado'] for red in redes.REDES}, {redes.DISPONIBLE})

    def test_capacidades_segun_el_pedido(self):
        validas = {clave for clave, _nombre in redes.CAPACIDADES}
        for red in redes.REDES:
            claves = [clave for clave, _estado in red['capacidades']]
            self.assertTrue(claves, red['clave'])
            self.assertLessEqual(set(claves), validas, red['clave'])
            self.assertEqual(claves, [c for c, _n in redes.CAPACIDADES if c in claves], red['clave'])
            self.assertTrue({estado for _c, estado in red['capacidades']} <= {redes.SI, redes.PRONTO})
        for clave in ('whatsapp_api', 'whatsapp_qr'):
            self.assertEqual(dict(redes.POR_CLAVE[clave]['capacidades']), {'conversaciones': redes.SI})
        self.assertEqual(dict(redes.POR_CLAVE['youtube']['capacidades']), {'videos': redes.SI})
        self.assertEqual(dict(redes.POR_CLAVE['tiktok']['capacidades']),
                         {'conversaciones': redes.PRONTO, 'publicaciones': redes.SI, 'videos': redes.SI})
        self.assertEqual(dict(redes.POR_CLAVE['instagram']['capacidades']),
                         {'conversaciones': redes.SI, 'publicaciones': redes.SI, 'reels': redes.SI, 'historias': redes.SI})
        self.assertEqual(dict(redes.POR_CLAVE['facebook']['capacidades']),
                         {'conversaciones': redes.SI, 'publicaciones': redes.SI, 'reels': redes.SI, 'historias': redes.SI,
                          'videos': redes.SI})
        self.assertEqual(dict(redes.POR_CLAVE['linkedin']['capacidades']), {'publicaciones': redes.SI, 'videos': redes.SI})
        for red in redes.PROXIMAS:
            self.assertTrue(red['falta'].startswith('Falta'))
            self.assertIsNone(red['flujo'])
            self.assertEqual(red['oauth'], f"/{red['clave']}/oauth/inicio/")
            self.assertEqual(red['url'], f"/{red['clave']}/sesiones/")
            self.assertFalse(any(c['disponible'] for c in redes.capacidades_de(red, integrada=False)))
            self.assertTrue(all(c['disponible'] for c in redes.capacidades_de(red)))

    def test_las_demas_listas_salen_de_esta_o_coinciden(self):
        from seguridad.etapas import REDES_MENU
        from seguridad.funciones_inicio import CANALES
        from seguridad.funciones_inicio_v2 import REDES_PROXIMAS
        self.assertEqual(list(REDES_PROXIMAS), [
            {'clave': red['clave'], 'nombre': red['nombre'], 'icono': red['icono'], 'uso': red['resumen']}
            for red in redes.PROXIMAS])
        proveedores = {}
        for red in redes.REDES:
            proveedores.setdefault(red['red'], set()).update(red['proveedores'])
        for clave, nombre, _icono, propios, _prefijos in REDES_MENU:
            self.assertEqual(set(propios), proveedores[clave], clave)
            self.assertTrue(any(red['nombre'].startswith(nombre) for red in redes.REDES if red['red'] == clave), clave)
        for canal in CANALES:
            self.assertEqual(set(canal['proveedores']), proveedores[canal['clave']], canal['clave'])
            self.assertIn(canal['sesiones'], {red['url'] for red in redes.REDES if red['red'] == canal['clave']})
        self.assertEqual(cx.pestana_baileys()['nombre'], redes.POR_CLAVE['whatsapp_qr']['nombre'])
        self.assertEqual(cx.pestana_baileys()['icono'], redes.POR_CLAVE['whatsapp_qr']['icono'])

    def test_las_pantallas_no_repiten_la_lista(self):
        elegir = (PLANTILLAS_SESIONES / '_elegir_red.html').read_text(encoding='utf-8')
        tablero = (PLANTILLAS_SESIONES / 'tablero.html').read_text(encoding='utf-8')
        tour = (ARBOL / 'static' / 'js' / 'whatsapp' / 'tour_guiado.js').read_text(encoding='utf-8')
        tour_redes = tour[tour.index('tablero_redes:'):tour.index('cuentas_instagram:')]
        for nombre in ('WhatsApp', 'Facebook', 'Instagram', 'TikTok', 'LinkedIn', 'YouTube', 'Messenger'):
            self.assertNotIn(nombre, elegir, nombre)
            self.assertNotIn(nombre, tour_redes, nombre)
        self.assertIn('{% for red in redes_conectar %}', elegir)
        self.assertNotIn('conex-sidebar', tablero)
        self.assertNotIn('class="conex-canal', tablero)
        self.assertIn("{% include 'whatsapp/sesiones/_elegir_red.html' %}", tablero)

    def test_reglas_de_plantillas_y_estaticos(self):
        archivos = [PLANTILLAS_SESIONES / '_elegir_red.html', ARBOL / 'static' / 'css' / 'whatsapp' / 'conectar_red.css',
                    ARBOL / 'templates' / 'seguridad' / 'conexiones' / '_baileys.html']
        for archivo in archivos:
            texto = archivo.read_text(encoding='utf-8')
            for prohibido in ('|safe', '{#', '<!--', '/*', '<style', 'style="', '{% static'):
                self.assertNotIn(prohibido, texto, archivo.name)
            self.assertIsNone(re.search(r'\b(vos|tenés|podés|querés|elegí|andá|cargá|pegá|activá|usá|mirá)\b', texto),
                              archivo.name)
        css = archivos[1].read_text(encoding='utf-8')
        sin_iconos = re.sub(r'\.conex-red-icono-[a-z]+ \{[^}]*\}', '', css)
        sin_iconos = re.sub(r'\.conex-red-icono \{[^}]*\}', '', sin_iconos)
        sin_respaldos = re.sub(r'var\(--[a-z-]+, #[0-9a-fA-F]{3,8}\)', '', sin_iconos)
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b|rgba?\((?!var)', sin_respaldos), 'colores fijos fuera de los iconos de red')
        self.assertNotIn('background: var(--bs-primary)', css)
        self.assertNotIn('btn-outline', (Path(settings.BASE_DIR) / 'whatsapp/templates/whatsapp/sesiones/_elegir_red.html').read_text(encoding='utf-8'))
        tablero = (PLANTILLAS_SESIONES / 'tablero.html').read_text(encoding='utf-8')
        self.assertIn('/static/css/whatsapp/conectar_red.css?v1.3', tablero)
        self.assertIn('/static/stylenew/sesiones.js?v=20', tablero)
        self.assertIn('/static/js/whatsapp/tour_guiado.js?v1.4', tablero)


class PermisosTest(SinBase):
    def test_con_todo_activo_y_permitido_todas_las_disponibles_son_boton(self):
        tarjetas = redes.opciones_conectar(TODAS_ACTIVAS, TODAS_LAS_URLS)
        self.assertEqual([t['nombre'] for t in tarjetas], NOMBRES)
        acciones = {t['clave']: t['accion'] for t in tarjetas}
        self.assertEqual(acciones, {'whatsapp_api': 'conectar', 'whatsapp_qr': 'conectar', 'facebook': 'conectar',
                                    'instagram': 'conectar', 'tiktok': 'conectar', 'linkedin': 'proximamente',
                                    'youtube': 'proximamente'})
        self.assertEqual(redes.flujos_permitidos(tarjetas), {'whatsapp', 'baileys', 'facebook', 'instagram', 'tiktok'})
        self.assertEqual(por_clave(tarjetas)['linkedin']['aviso'], redes.POR_CLAVE['linkedin']['falta'])

    def test_canal_apagado_en_la_plataforma_no_tiene_boton(self):
        tarjetas = por_clave(redes.opciones_conectar({**TODAS_ACTIVAS, 'tiktok': False, 'whatsapp_qr': False},
                                                     TODAS_LAS_URLS))
        for clave in ('tiktok', 'whatsapp_qr'):
            self.assertEqual((tarjetas[clave]['accion'], tarjetas[clave]['aviso']),
                             (redes.NO_DISPONIBLE, redes.AVISO_PLATAFORMA))
        self.assertEqual(tarjetas['instagram']['accion'], redes.CONECTAR)
        self.assertEqual(redes.opciones_conectar(None, TODAS_LAS_URLS)[0]['accion'], redes.NO_DISPONIBLE)

    def test_conexion_de_redes_da_todas_las_redes_y_sin_ella_ninguna(self):
        tarjetas = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, {'/whatsapp/sesiones/'}))
        for clave in ('facebook', 'instagram', 'tiktok'):
            self.assertEqual(tarjetas[clave]['accion'], redes.CONECTAR, clave)
        sin_permiso = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, {'/conversaciones/'}))
        for clave in ('facebook', 'instagram', 'tiktok'):
            self.assertEqual((sin_permiso[clave]['accion'], sin_permiso[clave]['aviso']),
                             (redes.NO_DISPONIBLE, redes.AVISO_PERMISO), clave)
        self.assertFalse(redes.puede_abrir({'/INSTAGRAM/'}, ''))
        self.assertTrue(redes.puede_abrir({'/WHATSAPP/SESIONES/'}, '/whatsapp/sesiones/instagram/'))
        self.assertFalse(redes.puede_abrir(None, '/whatsapp/sesiones/instagram/'))

    def test_la_vista_usa_los_modulos_permitidos_y_el_superusuario_abre_todo(self):
        from whatsapp import view_sesiones
        datos = {'canales_activos': TODAS_ACTIVAS, 'modulos_permitidos_id': [3, 4]}
        normal = SimpleNamespace(user=SimpleNamespace(is_superuser=False))
        self.parchear(mock.patch.object(view_sesiones, 'listas_para_conectar', return_value={
            'linkedin': {'vista': True, 'lista': True}, 'youtube': {'vista': True, 'lista': True}}))
        self.parchear(mock.patch.object(view_sesiones, 'redes_configuradas',
                                        return_value={'meta', 'tiktok', 'linkedin', 'youtube'}))
        with mock.patch.object(view_sesiones, 'urls_permitidas', return_value={'/whatsapp/sesiones/'}) as urls:
            tarjetas = por_clave(view_sesiones._redes_para_conectar(normal, datos))
        self.assertEqual([r['clave'] for r in view_sesiones.listas_para_conectar.call_args[0][0]], ['linkedin', 'youtube'])
        urls.assert_called_once_with([3, 4])
        self.assertEqual(tarjetas['instagram']['accion'], redes.CONECTAR)
        self.assertEqual(tarjetas['whatsapp_api']['accion'], redes.CONECTAR)
        self.assertEqual(tarjetas['facebook']['accion'], redes.CONECTAR)
        jefe = SimpleNamespace(user=SimpleNamespace(is_superuser=True))
        with mock.patch.object(view_sesiones, 'urls_permitidas') as urls:
            tarjetas = view_sesiones._redes_para_conectar(jefe, datos)
        urls.assert_not_called()
        self.assertEqual({t['accion'] for t in tarjetas if t['estado'] == redes.DISPONIBLE}, {redes.CONECTAR})

    def test_linkedin_y_youtube_segun_su_ruta_y_sus_credenciales(self):
        listas = {'linkedin': {'vista': True, 'lista': True}, 'youtube': {'vista': True, 'lista': False}}
        urls = TODAS_LAS_URLS | {'/whatsapp/sesiones/linkedin/', '/whatsapp/sesiones/youtube/'}
        cliente = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, urls, listas))
        self.assertEqual((cliente['linkedin']['accion'], cliente['linkedin']['enlace']), (redes.CONECTAR, '/linkedin/oauth/inicio/'))
        self.assertTrue(all(c['disponible'] for c in cliente['linkedin']['capacidades']))
        self.assertEqual((cliente['youtube']['accion'], cliente['youtube']['enlace'], cliente['youtube']['configurar']),
                         (redes.CONECTAR, '/youtube/oauth/inicio/', ''))
        jefe = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, urls, listas, administrador=True))
        self.assertEqual((jefe['youtube']['accion'], jefe['youtube']['configurar']),
                         (redes.FALTA_CONFIGURAR, '/seguridad/conexiones/?red=youtube&sub=credenciales'))
        sin_permiso = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, {'/conversaciones/'}, listas))
        self.assertEqual((sin_permiso['linkedin']['accion'], sin_permiso['linkedin']['enlace']), (redes.NO_DISPONIBLE, ''))
        sin_ruta = por_clave(redes.opciones_conectar(TODAS_ACTIVAS, urls, {'linkedin': {'vista': False, 'lista': True}},
                                                     administrador=True))
        self.assertEqual(sin_ruta['linkedin']['accion'], redes.PROXIMAMENTE)
        self.assertFalse(any(c['disponible'] for c in sin_ruta['linkedin']['capacidades']))
        self.assertEqual(redes.flujos_permitidos(cliente.values()), {'whatsapp', 'baileys', 'facebook', 'instagram', 'tiktok'})
        for apagada in ('linkedin', 'youtube'):
            for administrador in (False, True):
                tarjeta = por_clave(redes.opciones_conectar({**TODAS_ACTIVAS, apagada: False}, urls, listas,
                                                            administrador=administrador))[apagada]
                self.assertEqual((tarjeta['accion'], tarjeta['aviso'], tarjeta['enlace']),
                                 (redes.NO_DISPONIBLE, redes.AVISO_PLATAFORMA, ''))
                self.assertEqual(redes.habilitadas_por_el_administrador([tarjeta], {'linkedin', 'youtube'}), [])

    def test_la_plataforma_dice_que_redes_oauth_estan_listas(self):
        oauth = [redes.POR_CLAVE['linkedin'], redes.POR_CLAVE['youtube']]
        self.assertEqual(cx.listas_para_conectar(oauth), {'linkedin': {'vista': False, 'lista': False},
                                                          'youtube': {'vista': False, 'lista': False}})
        self.filas.update({'conexion_linkedin_client_id': '78abcdefgh12', 'conexion_linkedin_client_secret':
                           __import__('core.crypto', fromlist=['encrypt_text']).encrypt_text('secretoDeLinkedIn0000Z9')})
        with mock.patch.object(cx, '_ruta_activa', side_effect=lambda ruta: ruta.endswith('/oauth/inicio/')):
            self.assertEqual(cx.listas_para_conectar(oauth), {'linkedin': {'vista': True, 'lista': True},
                                                              'youtube': {'vista': True, 'lista': False}})
        with mock.patch.object(cx, '_ruta_activa', side_effect=RuntimeError), self.assertLogs('seguridad.conexiones'):
            self.assertEqual(cx.listas_para_conectar(oauth)['linkedin'], {'vista': False, 'lista': False})

    def test_las_tarjetas_de_oauth_enlazan_su_inicio_o_su_configuracion(self):
        listas = {'linkedin': {'vista': True, 'lista': True}, 'youtube': {'vista': True, 'lista': False}}
        tarjetas = redes.opciones_conectar(TODAS_ACTIVAS, TODAS_LAS_URLS | {'/whatsapp/sesiones/linkedin/'}, listas, administrador=True)
        html = render_to_string('whatsapp/sesiones/_elegir_red.html', {'redes_conectar': tarjetas})
        self.assertIn('href="/linkedin/oauth/inicio/"', html)
        self.assertIn('href="/seguridad/conexiones/?red=youtube&amp;sub=credenciales"', html)
        self.assertEqual(html.count('border">Falta configurar</span>'), 1)
        self.assertNotIn('data-elegir-red="None"', html)
        self.assertEqual(re.findall(r'data-elegir-red="([a-z]+)"', html), ['whatsapp', 'baileys', 'facebook', 'instagram', 'tiktok'])

    def test_la_tarjeta_pinta_boton_solo_si_se_puede_conectar(self):
        tarjetas = redes.opciones_conectar({**TODAS_ACTIVAS, 'tiktok': False, 'messenger': False}, TODAS_LAS_URLS)
        html = render_to_string('whatsapp/sesiones/_elegir_red.html', {'redes_conectar': tarjetas})
        self.assertEqual(re.findall(r'data-red="([a-z_]+)"', html), [t['clave'] for t in redes.REDES])
        self.assertEqual(re.findall(r'data-elegir-red="([a-z]+)"', html), ['whatsapp', 'baileys', 'instagram'])
        for nombre in NOMBRES:
            self.assertIn(f'<h5 class="conex-red-nombre">{nombre}</h5>', html)
        self.assertEqual(html.count('border">Próximamente</span>'), 2)
        self.assertEqual(html.count('border">No disponible</span>'), 2)
        self.assertIn(redes.AVISO_PLATAFORMA, html)
        sin_permiso = render_to_string('whatsapp/sesiones/_elegir_red.html', {
            'redes_conectar': redes.opciones_conectar(TODAS_ACTIVAS, {'/conversaciones/'})})
        self.assertIn(redes.AVISO_PERMISO, sin_permiso)
        self.assertIn(redes.POR_CLAVE['youtube']['falta'], html)
        self.assertIn('Conectar<span class="visually-hidden"> Instagram</span>', html)
        self.assertEqual(html.count('(próximamente)</span>'),
                         sum(1 for t in tarjetas for c in t['capacidades'] if not c['disponible']))

    def test_los_paneles_del_modal_siguen_a_las_tarjetas(self):
        tablero = (PLANTILLAS_SESIONES / 'tablero.html').read_text(encoding='utf-8')
        for flujo in ('instagram', 'facebook', 'tiktok'):
            self.assertIn("{%% if '%s' in flujos_conectar %%}\n                        <div class=\"pane pane-hidden\" data-pane=\"%s\">"
                          % (flujo, flujo), tablero)
        self.assertIn('data-volver-redes', tablero)


class BaileysTest(SinBase):
    def test_salud_correcta_con_una_sola_consulta_de_solo_lectura(self):
        self.get.side_effect = None
        self.get.return_value = respuesta_http(200, {'status': 'ok', 'timestamp': '2026-11-27T07:00:00Z'})
        with mock.patch('whatsapp.heartbeat_view.node_esta_vivo', return_value=True):
            estado = cx.estado_baileys(True)
        self.get.assert_called_once_with(cx.URL_SALUD_BAILEYS, timeout=cx.TIEMPO_SALUD_BAILEYS, allow_redirects=False)
        self.assertEqual(cx.URL_SALUD_BAILEYS, 'http://127.0.0.1:3000/health')
        self.assertTrue(estado['servicio']['ok'])
        self.assertTrue(estado['latido']['ok'])
        self.assertTrue(estado['canal_activo'])
        self.assertEqual(estado['ruta'], f'{RUTA}?red=baileys')
        self.assertNotRegex(json.dumps(estado, default=str).lower(), r'secret|api[_-]?key|token|clave_node')

    def test_fallos_del_servicio_en_espanol(self):
        casos = (
            (requests.Timeout('lento'), 'a tiempo'),
            (requests.ConnectionError('rechazada'), 'detenido'),
            (respuesta_http(500, {}), 'HTTP 500'),
            (respuesta_http(200, ['otra cosa']), 'estado "ok"'),
        )
        for resultado, texto in casos:
            self.get.reset_mock()
            if isinstance(resultado, Exception):
                self.get.side_effect = resultado
            else:
                self.get.side_effect = None
                self.get.return_value = resultado
            with mock.patch('whatsapp.heartbeat_view.node_esta_vivo', return_value=False):
                estado = cx.estado_baileys()
            self.assertFalse(estado['servicio']['ok'], texto)
            self.assertIn(texto, estado['servicio']['detalle'])
            self.assertEqual(estado['servicio']['insignia'], 'bg-danger')
            self.assertFalse(estado['latido']['ok'])
            self.assertIsNone(estado['canal_activo'])
        self.get.side_effect = None
        self.get.return_value = SimpleNamespace(status_code=200, json=mock.Mock(side_effect=ValueError))
        with mock.patch('whatsapp.heartbeat_view.node_esta_vivo', side_effect=RuntimeError), \
                self.assertLogs('seguridad.conexiones'):
            estado = cx.estado_baileys()
        self.assertFalse(estado['servicio']['ok'])
        self.assertIsNone(estado['latido'])

    def test_la_pestana_se_abre_por_url_y_las_acciones_no_consultan_el_servicio(self):
        self.assertEqual(cx.contexto_pantalla('baileys')['activa'], 'baileys')
        self.assertEqual(cx.contexto_pantalla('otra')['activa'], 'meta')
        self.get.side_effect = None
        self.get.return_value = respuesta_http(200, {'status': 'ok'})
        with mock.patch('whatsapp.heartbeat_view.node_esta_vivo', return_value=True):
            vista.conexiones_view(self.peticion(datos={'red': 'baileys'}))
        contexto = self.contexto()
        self.assertEqual(contexto['activa'], 'baileys')
        self.assertTrue(contexto['baileys']['servicio']['ok'])
        self.assertEqual(self.get.call_count, 1)
        self.get.reset_mock()
        self.get.side_effect = AssertionError('Llamada de red no esperada')
        self.addCleanup(cache.delete, cx.CACHE_COMENTARIOS_LINKEDIN)
        respuesta, cuerpo = self.responder({'action': 'permisos_comentarios_linkedin', 'red': 'linkedin',
                                            'valor': 'no'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('id="cx-pestana-baileys"', cuerpo['pestanas'])
        self.get.assert_not_called()
        respuesta, _cuerpo = self.responder({'action': 'probar', 'red': 'baileys'})
        self.assertEqual(respuesta.status_code, 400)

    def test_pagina_con_la_pestana_de_baileys(self):
        self.get.side_effect = None
        self.get.return_value = respuesta_http(503, {})
        with mock.patch('whatsapp.heartbeat_view.node_esta_vivo', return_value=False):
            contexto = {**cx.contexto_pantalla('baileys'), 'baileys': cx.estado_baileys(False)}
        request = SimpleNamespace(user=UsuarioFalso(), path=RUTA, get_full_path=RUTA, GET={}, session={})
        html = render_to_string('seguridad/conexiones/panel.html',
                                {'request': request, 'csrf_token': 'token-de-prueba', 'ruta_lista': [], 'grupos': [],
                                 'modulos_id': [], **contexto})
        cuerpo = html[html.index('id="cx"'):]
        ids = re.findall(r'\sid="([^"]+)"', cuerpo)
        self.assertEqual(sorted({i for i in ids if ids.count(i) > 1}), [])
        self.assertEqual(re.findall(r'data-cx-red="([a-z]+)"', cuerpo)[:3], ['meta', 'baileys', 'instagram'])
        self.assertRegex(cuerpo, r'class="nav-link[^"]*\bactive" id="cx-pestana-baileys"')
        self.assertIn('class="tab-pane fade show active" id="cx-panel-baileys"', cuerpo)
        self.assertEqual(re.findall(r'data-cx-subpestana="([a-z_]+)"', cuerpo[cuerpo.index('id="cx-panel-baileys"'):
                                                                                cuerpo.index('id="cx-panel-instagram"')]),
                         ['estado', 'que_hace', 'uso'])
        self.assertIn('Respondió con el código HTTP 503.', cuerpo)
        self.assertIn('fastchatnj', cuerpo)
        self.assertIn('data-cx-ir="baileys"', cuerpo)
        self.assertNotIn('<form', cuerpo[cuerpo.index('id="cx-panel-baileys"'):cuerpo.index('id="cx-panel-instagram"')])


class RedesOauthEnElModalTest(SinBase):
    def test_con_credenciales_enlaza_y_sin_ellas_dice_proximamente(self):
        with mock.patch.object(cx, 'red_disponible', side_effect=lambda clave: clave == 'youtube'):
            redes_modal = cx.redes_oauth_modal()
        self.assertEqual([(r['clave'], r['url']) for r in redes_modal],
                         [('youtube', '/whatsapp/sesiones/youtube/'), ('linkedin', '')])

    def test_ninguna_pantalla_por_red_lo_pinta(self):
        raiz = Path(settings.BASE_DIR)
        for app in ('instagram', 'facebook', 'tiktok'):
            plantilla = (raiz / app / 'templates' / app / 'cuentas' / 'listado.html').read_text(encoding='utf-8')
            self.assertNotIn('redes_oauth_modal', plantilla)
            self.assertNotIn('Próximamente', plantilla)
            self.assertNotIn('redes_oauth_modal', (raiz / app / 'view_cuentas.py').read_text(encoding='utf-8'))
