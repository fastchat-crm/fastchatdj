"""Cierre de hallazgos menores (lote cierre_menores_1): textos de las alertas de WhatsApp con "cuenta", modal
"Nueva campaña" sin celeste ni estilos en línea, bandeja sin abrir conversaciones de una cuenta eliminada y filas de
cuentas en pausa sin cuenta atrás de 24 h ni "Esperando respuesta", barra de instalar y aviso de notificaciones que
no tapan los modales, botón "Abrir módulo" de las guías y menú sin secciones vacías. Con la base en memoria:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cierre_menores
"""
import os
import re
from types import SimpleNamespace

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase

from whatsapp import alertas_sesion, permisos_sesion
from whatsapp import test_bandeja_pausadas as bandeja_pausadas

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASES_CON_BARRA = ('templates/base.html', 'templates/base_chat.html', 'templates/public/base.html',
                   'templates/public/seguridad/base_auth.html', 'templates/public/base_riz.html')


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class TextosDeAlertasTest(SimpleTestCase):
    def test_los_textos_que_ve_el_usuario_dicen_cuenta_y_no_sesion(self):
        visibles = [*alertas_sesion.TEXTOS_ALERTA.values(), *alertas_sesion.TITULOS_ALERTA.values(),
                    alertas_sesion.MOTIVO_SIN_CONEXION, alertas_sesion.MOTIVO_SIN_RESPUESTA,
                    *alertas_sesion.ACCION_RECOMENDADA.values(), alertas_sesion.ACCION_RECOMENDADA_DEFECTO]
        for texto in visibles:
            self.assertNotRegex(texto, r'(?i)\bsesi[oó]n(es)?\b', texto)
        self.assertEqual(alertas_sesion.MOTIVO_SIN_CONEXION,
                         'la cuenta de WhatsApp está sin conexión. Se reanuda sola cuando vuelva a conectarse.')
        self.assertEqual(alertas_sesion.TITULOS_ALERTA['transitorio'], 'Cuenta de WhatsApp sin conexión')

    def test_el_titulo_por_defecto_de_la_alerta_dice_cuenta(self):
        sesion = SimpleNamespace(nombre='Ventas inventada', numero='593990000101', session_id='x')
        titulo, _cuerpo = alertas_sesion._titulo_y_cuerpo(sesion, 'tipo_sin_titulo')
        self.assertEqual(titulo, 'Aviso de la cuenta de WhatsApp — "Ventas inventada"')

    def test_el_qr_vencido_nombra_el_boton_real_del_modal(self):
        texto = alertas_sesion.TEXTOS_ALERTA['qr_vencido']
        self.assertEqual(texto, 'El código QR venció. Pulsa «Generar código QR» para obtener otro.')
        self.assertIn('<i class="fa fa-qrcode me-1"></i> Generar código QR',
                      leer('whatsapp/templates/whatsapp/sesiones/tablero.html'))
        self.assertIn("ETIQUETA_GENERAR_QR = '<i class=\"fa fa-qrcode me-1\"></i> Generar código QR'",
                      leer('static/stylenew/sesiones.js'))


class ModalNuevaCampanaTest(SimpleTestCase):
    def modal(self):
        fuente = leer('whatsapp/templates/whatsapp/campanas/listado.html')
        inicio = fuente.index('<div class="modal fade" id="modalCampana"')
        return fuente[inicio:fuente.index('</form>', inicio)], fuente

    def test_sin_celeste_ni_estilos_en_linea(self):
        modal, _fuente = self.modal()
        for prohibido in ('alert-info', 'text-info', 'bg-info', 'btn-info', 'text-primary', 'border-primary',
                          'text-success', 'btn-success', 'btn-outline', ' style="'):
            self.assertNotIn(prohibido, modal, prohibido)
        self.assertIn('<div class="alert alert-light border text-body d-flex gap-2', modal)
        self.assertIn('<button type="submit" class="btn btn-primary">', modal)

    def test_ritmo_de_envio_en_espanol(self):
        modal, _fuente = self.modal()
        self.assertIsNone(re.search(r'(?<!inp)Throttle', modal))
        self.assertIn('<label class="form-label" for="inpThrottle">Ritmo de envío (mensajes por minuto)</label>', modal)
        self.assertIn('<li><strong>Ritmo de envío</strong>: cuántos mensajes por minuto', modal)
        self.assertIn('name="throttle_por_minuto"', modal)

    def test_el_asistente_de_ia_se_muestra_con_hidden(self):
        modal, fuente = self.modal()
        self.assertIn('<div class="card border mb-3" id="iaCampanaCard" hidden>', modal)
        self.assertIn('<div id="iaCampanaForm" class="mt-2" hidden>', modal)
        for linea in ('card.hidden = !sel.value;', 'form.hidden = !abrir;', 'toggleIaCampana(form.hidden);',
                      'card.hidden = false;'):
            self.assertIn(linea, fuente)
        self.assertNotIn("iaCampanaForm').style", fuente)
        self.assertNotIn('style.display', fuente[fuente.index('function actualizarEstadoIaCampana'):
                                                 fuente.index("document.getElementById('btnModoManual')")])


class BarraDeInstalarYAvisoTest(SimpleTestCase):
    def test_no_tapan_ningun_modal_ni_menu_abierto(self):
        for hoja, clase in (('static/css/pwa/install_bar.css', '.pwa-bar'), ('static/css/pwa/push_optin.css', '.push-snack')):
            css = leer(hoja)
            self.assertIn(f'body.modal-open {clase},\nbody.swal2-shown:not(.swal2-toast-shown) {clase} {{\n    display: none;\n}}', css, hoja)
            self.assertIn('body:has(.dropdown-menu.show, .detail-backdrop.open, .man-val-backdrop.open, '
                          f'.acc-oc-backdrop.open) {clase} {{\n    display: none;\n}}', css, hoja)
            self.assertNotIn('/*', css)

    def test_las_bases_cargan_la_version_nueva(self):
        for base in BASES_CON_BARRA:
            fuente = leer(base)
            self.assertIn('/static/css/pwa/install_bar.css?v1.3', fuente, base)
            self.assertNotIn('install_bar.css?v1.2', fuente, base)
        for base in ('templates/base.html', 'templates/base_chat.html'):
            self.assertIn('/static/css/pwa/push_optin.css?v1.2', leer(base), base)


class MenuYGuiasTest(SimpleTestCase):
    def test_el_menu_no_pinta_una_seccion_sin_entradas_visibles(self):
        from seguridad.templatetags.templatefunctions import alguna_en_menu
        entradas = [SimpleNamespace(id=4), SimpleNamespace(id=9)]
        self.assertTrue(alguna_en_menu(entradas, [9, 12]))
        self.assertFalse(alguna_en_menu(entradas, [12]))
        self.assertFalse(alguna_en_menu([], [4]))
        self.assertFalse(alguna_en_menu(entradas, None))

    def test_el_menu_pinta_las_entradas_de_la_seccion_y_una_seccion_sin_entradas_no_se_arma(self):
        from core.funciones_menu import arbol_menu
        base = leer('templates/base.html')
        self.assertNotIn('entradas_menu', base)
        self.assertEqual(base.count('{% for modulo in grupo.modulos_activos %}'), 1)
        solo_administrativo = [{'id': 4, 'url': '/seguridad/clientes/', 'nombre': 'Clientes', 'orden': 0,
                                'perfil': 'administrativo'}]
        self.assertEqual(arbol_menu('cliente', solo_administrativo), ([], []))
        self.assertEqual(arbol_menu('cliente', []), ([], []))

    def test_una_seccion_con_solo_secuencias_no_sale_vacia(self):
        from django.template import Context, Template
        from seguridad import etapas
        oculta = SimpleNamespace(id=31, url='/whatsapp/secuencias/', nombre='Secuencias', status=True)
        visible = SimpleNamespace(id=32, url='/whatsapp/campanas/', nombre='Campañas masivas', status=True)
        self.assertIn(oculta.url, etapas.ENTRADAS_OCULTAS)
        plantilla = Template('{% load templatefunctions %}{% entradas_menu modulos as entradas %}'
                             '{% if entradas|alguna_en_menu:modulos_id %}SECCION{% endif %}')
        self.assertEqual(plantilla.render(Context({'modulos': [oculta], 'modulos_id': [31], 'agrupar_menu_por_red': True})), '')
        self.assertEqual(plantilla.render(Context({'modulos': [oculta, visible], 'modulos_id': [31, 32],
                                                   'agrupar_menu_por_red': True})), 'SECCION')

    def test_abrir_modulo_tiene_la_altura_de_los_demas_botones(self):
        plantilla = leer('whatsapp/templates/whatsapp/centro/centro.html')
        self.assertIn('<a href="{{ m.url }}" class="btn btn-primary">', plantilla)
        self.assertNotIn('btn-sm', plantilla)
        self.assertIn('--fc-btn-alto: 38px;', leer('static/css/core/componentes.css'))


class ConversacionDeCuentaEliminadaTest(bandeja_pausadas.ConDatos):
    def test_no_se_abre_ni_por_su_id_aunque_sea_del_dueno(self):
        from autenticacion.models import Usuario
        self.assertFalse(permisos_sesion.puede_ver_conversacion(self.duena, self.de_eliminada))
        jefe = Usuario.objects.create_superuser(username='jefe_inventado', password='x', email='jefe@ejemplo.test')
        self.assertFalse(permisos_sesion.puede_ver_conversacion(jefe, self.de_eliminada))
        self.assertTrue(permisos_sesion.puede_ver_conversacion(self.duena, self.abierta))
        self.assertTrue(permisos_sesion.puede_ver_conversacion(self.asesor, self.abierta))
        self.assertFalse(permisos_sesion.puede_ver_conversacion(self.ajeno, self.abierta))
        for estado in ('abiertas', 'cerradas'):
            datos = self.mensajes(estado, self.de_eliminada)
            self.assertIs(datos['error'], True, estado)
            self.assertNotIn('html', datos, estado)
        pagina = self.client.get('/conversaciones/whatsapp/abiertas/', {'conv': self.de_eliminada.pk})
        self.assertNotIn('Contacto Eliminada', pagina.content.decode())
        self.assertNotIn('Historial de Contacto Eliminada', pagina.content.decode())
        self.sin_envios()

    def test_la_cuenta_en_pausa_sigue_abriendose(self):
        datos = self.mensajes('abiertas', self.abierta)
        self.assertNotIn('error', datos)
        self.assertIn('Historial de Mariana Abierta', datos['html'])


class FilasDeCuentaEnPausaTest(bandeja_pausadas.ConDatos):
    def fila(self, html, nombre):
        inicio = html.rindex('<div class="conversacion-item"', 0, html.index(nombre))
        fin = html.find('<div class="conversacion-item"', inicio + 1)
        return html[inicio:fin if fin >= 0 else len(html)]

    def test_sin_cuenta_atras_ni_esperando_respuesta_en_pausa(self):
        fila = self.fila(self.lista('abiertas', self.ventas), 'Mariana Abierta')
        self.assertNotIn('meta-countdown', fila)
        self.assertNotIn('Esperando respuesta', fila)
        self.assertNotIn('Awaiting reply', fila)

    def test_con_la_cuenta_activa_vuelven_a_mostrarse(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)
        fila = self.fila(self.lista('abiertas', self.ventas), 'Mariana Abierta')
        self.assertIn('meta-countdown', fila)
        self.assertIn('Esperando respuesta', fila)

    def test_awaiting_reply_ya_no_aparece_en_ingles(self):
        item = leer('whatsapp/templates/whatsapp/conversaciones/conversacion_item.html')
        self.assertNotIn('Awaiting reply', item)
        for ingles in ('Unassigned', 'Responded', 'No reply', 'Ended at'):
            self.assertNotIn(ingles, item)
        self.assertIn('Sin asignar', item)
        self.assertIn('{% elif conversacion.sesion.activo %}', item)
        self.assertIn('and conversacion.vence_meta_en and conversacion.sesion.activo %}', item)


class ChequeosDelSistemaTest(SimpleTestCase):
    def test_django_no_reporta_errores(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([m.id for m in run_checks() if m.level >= ERROR], [])
