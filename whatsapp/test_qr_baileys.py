"""Enlazar por QR (Baileys) en Conectar redes.

El botón responde siempre, la caja del código dice qué está pasando, los avisos flotantes no tapan el modal y un
corte del servicio de WhatsApp Web se explica sin datos técnicos. Ninguna prueba usa la base ni llama a Node.
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import requests
from django.core.checks import run_checks
from django.test import RequestFactory, SimpleTestCase

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / 'whatsapp' / 'templates' / 'whatsapp' / 'sesiones' / 'tablero.html'
GUION = RAIZ / 'static' / 'stylenew' / 'sesiones.js'
HOJA = RAIZ / 'static' / 'css' / 'whatsapp' / 'sesiones_antiban.css'
BARRA_INSTALAR = RAIZ / 'pwa' / 'templates' / 'pwa' / 'install_bar.html'
AVISO_NOTIFICACIONES = RAIZ / 'pwa' / 'templates' / 'pwa' / 'push_optin.html'
CORTE = ("HTTPConnectionPool(host='127.0.0.1', port=1): Max retries exceeded with url: /session (Caused by "
         "NewConnectionError('<urllib3.connection.HTTPConnection object at 0x7f0000000000>: Failed to establish "
         "a new connection: [Errno 111] Connection refused'))")
DEMORA = "HTTPConnectionPool(host='127.0.0.1', port=1): Read timed out. (read timeout=30)"


def regla(hoja, selector):
    """Declaraciones de la regla CSS cuyo selector es exactamente `selector`."""
    encontrada = re.search(r'(?:^|\n)' + re.escape(selector) + r' \{\n(.*?)\n\}', hoja, re.S)
    return encontrada.group(1) if encontrada else ''


class EnlazarPorQrTests(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plantilla = PLANTILLA.read_text(encoding='utf-8')
        cls.guion = GUION.read_text(encoding='utf-8')
        cls.hoja = HOJA.read_text(encoding='utf-8')
        cls.panel = cls.plantilla.split('data-pane="baileys"', 1)[1].split('data-pane=', 1)[0]
        cls.bloque = cls.guion.split('// ---------- Baileys QR ----------', 1)[1].split('// ---------- Búsqueda live', 1)[0]
        cls.clic = cls.bloque.split("btnBaileysStart.addEventListener('click'", 1)[1].split('function mostrarQR', 1)[0]

    def _boton(self):
        etiqueta = re.search(r'<button[^>]*id="btn-baileys-start"[^>]*>', self.plantilla)
        self.assertIsNotNone(etiqueta, 'Falta el botón que genera el código QR.')
        return etiqueta.group(0)

    def _funcion(self, nombre):
        return self.guion.split('function ' + nombre + '(', 1)[1].split('\n    }\n', 1)[0]

    def test_el_proyecto_pasa_las_comprobaciones_de_django(self):
        self.assertEqual([aviso for aviso in run_checks() if aviso.is_serious()], [])

    def test_el_boton_no_nace_bloqueado(self):
        boton = self._boton()
        self.assertNotIn('disabled', boton,
                         'Un botón bloqueado se traga el clic: quien no marcó la casilla no recibe ningún aviso.')
        self.assertNotIn('btn.disabled = true', self._funcion('abrirModal'))
        self.assertNotIn('sincronizarConsentimientoQr', self.guion)
        self.assertIn('btnBaileysStart.disabled = false;', self.bloque)

    def test_sin_aceptar_el_aviso_se_explica_y_no_se_pide_el_codigo(self):
        self.assertIn('id="qr-falta-aceptar"', self.panel)
        self.assertIn('aria-describedby="qr-falta-aceptar"', self.panel)
        self.assertLess(self.clic.index('mostrarFaltaAceptar(true)'), self.clic.index("action: 'baileys_start'"))
        sin_casilla = self.clic.split("action: 'baileys_start'", 1)[0]
        self.assertIn('return;', sin_casilla.split('mostrarFaltaAceptar(true)', 1)[1])
        self.assertIn("btnBaileysStart.scrollIntoView({block: 'nearest'})", sin_casilla,
                      'En celular el aviso empuja el botón fuera de la pantalla si no se desplaza hasta él.')
        self.assertIn('scroll-margin-bottom: 16px;', regla(self.hoja, '.qr-falta-aceptar ~ .pane-actions .btn'))
        self.assertIn("acepta_riesgo_qr: '1'", self.clic)

    def test_el_aviso_de_riesgo_no_se_pinta_de_rojo(self):
        self.assertNotIn('is-invalid', self.bloque,
                         'is-invalid deja en rojo todo el texto legal: 3,45:1 sobre el fondo crema.')
        self.assertIn("classList.toggle('qr-consentimiento-falta'", self.bloque)
        self.assertIn("setAttribute('aria-invalid'", self.bloque)
        self.assertIn('.qr-consentimiento-falta,\n.qr-consentimiento-falta .form-check-input:not(:checked) {\n'
                      '    border-color: #b91c1c;', self.hoja)
        self.assertNotIn('form-check-label', self.hoja)
        self.assertIn('color: #b91c1c;', regla(self.hoja, '.qr-falta-aceptar'))

    def test_la_casilla_marcada_usa_el_azul_primario(self):
        marcada = regla(self.hoja, '.qr-consentimiento .form-check-input:checked')
        self.assertIn('background-color: var(--fc-btn-primario, #2563eb);', marcada)
        self.assertIn('border-color: var(--fc-btn-primario, #2563eb);', marcada)
        self.assertIn('border-color: #64748b;', regla(self.hoja, '.qr-consentimiento .form-check-input'))
        self.assertIn('rgba(37, 99, 235, .25)', regla(self.hoja, '.qr-consentimiento .form-check-input:focus'))
        for celeste in ('#00cdff', '--bs-primary', '--fc-marca', '--fc-accion'):
            self.assertNotIn(celeste, self.hoja.lower())

    def test_la_caja_muestra_generando_y_el_error(self):
        for marca in ('id="qr-generando"', 'id="qr-error"', 'id="qr-error-texto"'):
            self.assertIn(marca, self.panel)
        self.assertIn("estadoQr('qr-generando')", self.clic)
        self.assertIn("estadoQr('qr-error', texto)", self.bloque)
        self.assertIn('ESPERA_QR_MS', self.bloque)
        self.assertIn('setTimeout(consultarEstadoBaileys, 1000)', self.bloque)
        self.assertNotIn("mostrarQR('')", self.bloque,
                         'Con el código vacío la caja quedaba en blanco hasta el primer sondeo.')
        self.assertIn('overflow-wrap: anywhere;', regla(self.hoja, '.qr-estado'),
                      'Un mensaje largo sin espacios desbordaba la caja a 390 px.')
        self.assertIn('color: #475569;', regla(self.hoja, '.qr-placeholder span'))

    def test_el_reintento_reutiliza_la_cuenta_que_quedo_en_error(self):
        respuesta = self.clic.split('postAccion(data).then(function (res) {', 1)[1]
        guarda = 'if (res && res.sesion_id) baileysSesionId = res.sesion_id;'
        self.assertIn(guarda, respuesta)
        self.assertLess(respuesta.index(guarda), respuesta.index('if (!res || res.error)'),
                        'Si el identificador se guarda después del error, cada reintento crea otra cuenta pendiente.')
        self.assertIn('if (baileysSesionId) data.session_id = baileysSesionId;', self.clic)

    def test_los_avisos_flotantes_no_tapan_el_modal(self):
        self.assertIn('<div id="pwaInstallBar" class="pwa-bar"', BARRA_INSTALAR.read_text(encoding='utf-8'))
        self.assertIn('<div id="pushOptInSnack" class="push-snack"', AVISO_NOTIFICACIONES.read_text(encoding='utf-8'))
        self.assertIn("document.body.classList.add('conex-modal-abierta');", self._funcion('abrirModal'))
        self.assertIn("document.body.classList.remove('conex-modal-abierta');", self._funcion('cerrarModal'))
        self.assertEqual(regla(self.hoja, '.conex-modal-abierta .pwa-bar,\n.conex-modal-abierta .push-snack'),
                         '    display: none;',
                         'Los dos flotan abajo con z-index 1080, sobre el modal (1040), y se llevan el clic del botón.')

    def test_el_boton_usa_el_sistema_publicado(self):
        self.assertIn('class="btn btn-primary"', self._boton())
        self.assertIn('<button type="button" class="btn btn-light" data-cerrar>Volver</button>', self.panel)
        self.assertNotIn('conex-btn', self.panel)
        self.assertNotIn('outline', self.panel)
        self.assertIn('width: 44px;\n        height: 44px;', self.hoja.split('@media (max-width: 991.98px) {', 1)[1])

    def test_versiones_y_estilos_publicados(self):
        self.assertIn('/static/stylenew/sesiones.js?v=19', self.plantilla)
        self.assertIn('/static/css/whatsapp/sesiones_antiban.css?v1.2', self.plantilla)
        self.assertNotIn('/*', self.hoja)
        self.assertNotIn('<style', self.panel)


class FalloDelServicioQrTests(SimpleTestCase):

    def _generar(self, corte=None, respuesta_node=None):
        from whatsapp import view_sesiones
        peticion = RequestFactory().post('/whatsapp/sesiones/', {'action': 'baileys_start', 'acepta_riesgo_qr': '1'})
        peticion.user = SimpleNamespace(username='prueba', is_superuser=True)
        cuenta = mock.Mock(id=77, estado='pendiente', session_id='00000000-0000-4000-8000-000000000000')
        config = mock.Mock()
        with mock.patch.object(view_sesiones, 'aviso_red_no_habilitada', return_value=''), \
                mock.patch.object(view_sesiones, 'SesionWhatsApp') as modelo, \
                mock.patch.object(view_sesiones, '_get_or_create_config_baileys', return_value=config), \
                mock.patch.object(view_sesiones, 'log'), \
                mock.patch('whatsapp.services.requests.post', side_effect=corte, return_value=respuesta_node) as envio:
            modelo.objects.filter.return_value.first.return_value = None
            modelo.objects.create.return_value = cuenta
            respuesta = json.loads(view_sesiones._accion_baileys_start(peticion).content)
        self.assertEqual(envio.call_count, 1)
        self.assertTrue(envio.call_args.args[0].endswith('/session'))
        return respuesta, cuenta, config

    @staticmethod
    def _de_node(estado, cuerpo):
        return mock.Mock(status_code=estado, text=json.dumps(cuerpo), json=mock.Mock(return_value=cuerpo))

    def _es_el_mensaje_fijo(self, respuesta, cuenta, config):
        from whatsapp.view_sesiones import SERVICIO_QR_SIN_RESPUESTA
        self.assertEqual(respuesta, {'error': True, 'sesion_id': 77, 'message': SERVICIO_QR_SIN_RESPUESTA})
        self.assertEqual(config.error_mensaje, SERVICIO_QR_SIN_RESPUESTA)
        self.assertEqual(cuenta.estado, 'error')
        for tecnico in ('HTTPConnectionPool', '127.0.0.1', 'port=', 'Errno', 'Internal server error', 'Node'):
            self.assertNotIn(tecnico, respuesta['message'])

    def test_un_corte_o_una_demora_dan_el_mensaje_fijo_y_el_detalle_va_al_registro(self):
        casos = ((requests.exceptions.ConnectionError(CORTE), 'Connection refused'),
                 (requests.exceptions.ReadTimeout(DEMORA), 'Read timed out'))
        for corte, rastro in casos:
            with self.subTest(corte=type(corte).__name__):
                with self.assertLogs('whatsapp.view_sesiones', level='ERROR') as registro:
                    respuesta, cuenta, config = self._generar(corte=corte)
                self._es_el_mensaje_fijo(respuesta, cuenta, config)
                self.assertIn('Inténtalo otra vez', respuesta['message'])
                salida = '\n'.join(registro.output)
                self.assertIn(rastro, salida)
                self.assertIn('cuenta 77', salida)

    def test_un_500_de_node_tambien_da_el_mensaje_fijo(self):
        with self.assertLogs('whatsapp.view_sesiones', level='ERROR') as registro:
            respuesta, cuenta, config = self._generar(respuesta_node=self._de_node(500, {'error': 'Internal server error'}))
        self._es_el_mensaje_fijo(respuesta, cuenta, config)
        self.assertIn('Internal server error', '\n'.join(registro.output))

    def test_el_motivo_que_node_redacta_se_muestra_tal_cual(self):
        motivo = 'WhatsApp bloqueó este número. Vuelve a conectarlo desde el tablero.'
        with self.assertNoLogs('whatsapp.view_sesiones', level='ERROR'):
            respuesta, cuenta, config = self._generar(
                respuesta_node=self._de_node(400, {'error': motivo, 'codigo': 'baneado'}))
        self.assertEqual(respuesta, {'error': True, 'sesion_id': 77, 'message': motivo})
        self.assertEqual(config.error_mensaje, motivo)
        self.assertEqual(cuenta.estado, 'error')
