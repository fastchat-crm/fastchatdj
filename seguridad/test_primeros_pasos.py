"""Tarjeta "Primeros pasos" del inicio y sistema de botones (`componentes.css`). Sin base de datos.

    correr_pruebas.py seguridad.test_primeros_pasos
"""
import os
import re
from pathlib import Path

import django

django.setup()

from django.conf import settings  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase  # noqa: E402

from seguridad.test_guia_inicio import PANTALLAS, SENALES_A_MEDIAS, SENALES_COMPLETAS, armar, por_clave, sesion  # noqa: E402

RAIZ = Path(settings.BASE_DIR)


def leer(relativa):
    return (RAIZ / relativa).read_text(encoding='utf-8')


class AvanceTest(SimpleTestCase):
    def test_cuenta_nueva_lleva_cero_de_seis(self):
        guia = armar()
        self.assertEqual((guia['hechos'], guia['total']), (0, 6))
        self.assertEqual(guia['porcentaje'], 0)
        self.assertEqual(guia['siguiente']['clave'], 'canal')

    def test_a_medias_cuenta_los_pasos_hechos(self):
        guia = armar([sesion()], SENALES_A_MEDIAS)
        self.assertEqual((guia['hechos'], guia['total']), (3, 6))
        self.assertEqual(guia['porcentaje'], 50)
        self.assertEqual(guia['siguiente']['clave'], 'marca')

    def test_completa_cuando_estan_todos(self):
        guia = armar([sesion()], SENALES_COMPLETAS)
        self.assertTrue(guia['completa'])
        self.assertEqual((guia['hechos'], guia['total']), (6, 6))

    def test_cada_paso_pendiente_trae_su_boton(self):
        for paso in armar()['pasos']:
            if not paso['hecho']:
                self.assertTrue(paso['accion']['url'].startswith('/'), paso['clave'])
                self.assertTrue(paso['accion']['texto'], paso['clave'])


class PasosSegunPerfilTest(SimpleTestCase):
    def test_sin_el_modulo_el_paso_no_aparece(self):
        sin_ia = PANTALLAS - {'/crm/centro-ia/', '/crm/entrenamiento/wizard/', '/crm/entrenamiento/',
                              '/crm/departamentos_chatbots/', '/automatizacion/'}
        claves = set(por_clave(armar(permitidas=sin_ia)))
        self.assertNotIn('asistente', claves)
        self.assertIn('canal', claves)

    def test_el_total_se_ajusta_al_perfil(self):
        guia = armar(permitidas={'/crm/perfil_empresa/', '/whatsapp/etiquetas/'})
        self.assertEqual(guia['total'], 2)
        self.assertEqual({p['accion']['url'] for p in guia['pasos']}, {'/crm/perfil_empresa/', '/whatsapp/etiquetas/'})

    def test_sin_ningun_modulo_no_hay_tarjeta(self):
        self.assertIsNone(armar(permitidas={'/conversaciones/'}))


class TarjetaTest(SimpleTestCase):
    def pintar(self, guia, **extra):
        return render_to_string('seguridad/_guia_inicio.html', {'guia': guia, **extra})

    def test_muestra_avance_y_botones_con_el_sistema_nuevo(self):
        html = self.pintar(armar([sesion()], SENALES_A_MEDIAS))
        self.assertIn('Primeros pasos', html)
        self.assertIn('<b>3 de 6</b> (50 %)', html)
        self.assertNotIn('pp-btn', html)
        self.assertEqual(html.count('class="btn btn-sm btn-light"'), 3)
        self.assertEqual(html.count('btn btn-primary btn-sm'), 1)
        self.assertIn('id="primeros-pasos-cerrar"', html)
        self.assertIn('id="primeros-pasos-mostrar"', html)
        self.assertIn('/static/js/seguridad/primeros_pasos.js', html)

    def test_por_defecto_es_una_franja_con_el_siguiente_paso_y_el_detalle_cerrado(self):
        html = self.pintar(armar([sesion()], SENALES_A_MEDIAS))
        self.assertIn('primeros-pasos-franja', html)
        self.assertIn('Siguiente:', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('class="collapse" id="primeros-pasos-detalle"', html)
        self.assertIn('id="primeros-pasos-ver"', html)
        self.assertIn('Ver pasos', html)

    def test_al_desplegar_hay_dos_pestanas_pendientes_y_hechos(self):
        html = self.pintar(armar([sesion()], SENALES_A_MEDIAS))
        self.assertIn('Pendientes (3)', html)
        self.assertIn('Hechos (3)', html)
        self.assertEqual(html.count('<li class="col-12 col-md-6 col-xl-4">'), 3)
        self.assertEqual(html.count('class="primeros-pasos-hechos"'), 1)
        self.assertEqual(html.count('<i class="fa fa-check" aria-hidden="true"></i>'), 3)

    def test_sin_pasos_hechos_la_pestana_lo_dice(self):
        html = self.pintar(armar())
        self.assertIn('Hechos (0)', html)
        self.assertIn('Aún no completaste ningún paso.', html)

    def test_el_detalle_conserva_la_frase_y_el_enlace_a_la_bienvenida(self):
        html = self.pintar(armar([sesion()], SENALES_A_MEDIAS), url_bienvenida='/bienvenida/')
        self.assertIn('Llevas 3 de 6.', html)
        self.assertIn('<a href="/bienvenida/" class="pp-section-link">Abrir la bienvenida</a>', html)
        self.assertNotIn('Abrir la bienvenida', self.pintar(armar([sesion()], SENALES_A_MEDIAS)))

    def test_el_estado_desplegado_se_recuerda_por_usuario(self):
        js = leer('static/js/seguridad/primeros_pasos.js')
        self.assertIn("'fc_primeros_pasos_abierto_' + usuario", js)
        self.assertIn('shown.bs.collapse', js)
        self.assertIn('hidden.bs.collapse', js)

    def test_se_oculta_sola_al_completar_y_sin_guia(self):
        self.assertEqual(self.pintar(armar([sesion()], SENALES_COMPLETAS)).strip(), '')
        self.assertEqual(self.pintar(None).strip(), '')

    def test_sin_celeste_en_la_hoja(self):
        hoja = leer('static/css/seguridad/primeros_pasos.css')
        self.assertNotIn('00cdff', hoja.lower())
        self.assertNotIn('--bs-primary', hoja)
        self.assertIn('var(--fc-btn-primario, #2563eb)', hoja)
        self.assertRegex(hoja.split('.guia-insignia-lista', 1)[1].split('}', 1)[0], r'#16a34a|#dcfce7|#166534')

    def test_la_preferencia_de_ocultar_se_guarda_en_el_navegador_con_su_clave(self):
        js = leer('static/js/seguridad/primeros_pasos.js')
        self.assertIn("'fc_primeros_pasos_oculto_' + usuario", js)
        self.assertIn("tarjeta.dataset.usuario || '0'", js)
        self.assertIn('localStorage', js)
        self.assertIn('try', js)
        self.assertNotIn('//', re.sub(r"https?://", '', js))
        self.assertNotIn('/*', js)


class SistemaDeBotonesTest(SimpleTestCase):
    def setUp(self):
        self.css = leer('static/css/core/componentes.css')

    def test_tres_tipos_y_dos_tamanos(self):
        for variable in ('--fc-btn-primario: #2e55e4', '--fc-btn-secundario: #eef0f3', '--fc-btn-peligro: #dc2626',
                         '--fc-btn-radio: 10px'):
            self.assertIn(variable, self.css)
        escritorio = self.css.split('@media (min-width: 992px)', 1)[1].split('}\n}', 1)[0]
        for variable in ('--fc-btn-alto: 38px', '--fc-btn-alto-pequeno: 32px', '--fc-control-alto: 38px', '--fc-control-fuente: .9375rem',
                         '--fc-pildora-alto: 36px', '--fc-tarjeta-relleno: 16px', '--fc-separacion: 16px'):
            self.assertIn(variable, escritorio)

    def test_los_estilos_de_bootstrap_caen_en_uno_de_los_tres_tipos(self):
        for clase in ('success', 'info', 'primary', 'dark'):
            self.assertRegex(self.css, rf'\.btn\.btn-{clase}\b[^{{]*{{\s*--fc-btn-fondo: var\(--fc-btn-primario\)')
        for clase in ('light', 'secondary', 'warning', 'outline-primary', 'outline-secondary'):
            self.assertRegex(self.css, rf'\.btn\.btn-{clase}\b[^{{]*{{\s*--fc-btn-fondo: var\(--fc-btn-secundario\)')
        self.assertRegex(self.css, r'\.btn\.btn-danger\b[^{]*{\s*--fc-btn-fondo: var\(--fc-btn-peligro\)')

    def test_siempre_rellenos_sin_borde_y_solo_el_primario_lleva_degradado(self):
        bloque = self.css.split('.fc-botones .btn.btn-primary,', 3)[-1]
        self.assertIn('border: 0;', self.css)
        self.assertIn('background-image: none;', self.css)
        self.assertEqual(self.css.count('linear-gradient'), 2)
        self.assertNotIn('00cdff', self.css.lower())
        self.assertTrue(bloque)
        degradados = [linea for linea in self.css.split('\n') if 'linear-gradient' in linea]
        self.assertTrue(all('primario' in linea for linea in degradados), degradados)

    def test_el_foco_es_un_contorno_solido_con_contraste(self):
        self.assertIn('outline: 2px solid var(--fc-elegido-borde);', self.css)
        self.assertIn('--fc-elegido-borde: #2e55e4;', self.css)
        self.assertIn('outline-offset: 2px;', self.css)
        self.assertNotIn('rgba(37, 99, 235, .45)', self.css)
        self.assertIn('outline-color: #991b1b;', self.css)

    def test_no_pisa_textos_ni_enlaces_con_important(self):
        self.assertNotIn('!important', self.css.replace('transform: none !important;', ''))
        for regla in ('.text-muted', '.form-text', 'a.text-success', 'a.text-info', 'a.text-primary'):
            self.assertNotIn(regla, self.css)

    def test_los_botones_de_un_grupo_se_separan(self):
        bloque = self.css.split('.fc-botones .btn-group > .btn:not(:first-child) {', 1)[1].split('}', 1)[0]
        self.assertIn('margin-left: 2px;', bloque)

    def test_tamanos_y_densidad_con_where_para_que_ganen_los_estilos_de_pantalla(self):
        for patron in (':where(.btn.btn-sm)', ':where(.form-control, .form-select)', ':where(.card-body)',
                       ':where(.nav-pills .nav-link, .nav-tabs .nav-link)'):
            self.assertIn(patron, self.css)
        self.assertNotIn('.fc-botones .btn.btn-sm {', self.css)
        self.assertNotIn('.fc-botones .form-control', self.css)

    def test_estados_hover_activo_foco_y_deshabilitado(self):
        for estado in (':hover', ':active', ':disabled', '.disabled', ':focus-visible'):
            self.assertIn(estado, self.css)
        self.assertIn('translateY(-1px)', self.css)
        self.assertIn('prefers-reduced-motion', self.css)

    def test_la_excepcion_del_degradado_esta_documentada(self):
        for relativa in ('CLAUDE.md', '.ai/docs/diseno_moai.md', '.claude/skills/frontend-design/SKILL.md'):
            texto = leer(relativa)
            self.assertIn('27-nov-2026', texto, relativa)
            self.assertIn('degradado sutil', texto, relativa)

    def test_en_celular_44_px_y_letra_de_16_px(self):
        movil = self.css.split('@media (max-width: 767.98px)', 1)[1]
        self.assertIn('min-height: 44px;', movil)
        self.assertIn('min-width: 44px;', movil)
        self.assertIn('font-size: 16px;', movil)

    def test_contraste_de_los_textos_de_los_botones(self):
        def luminancia(hex_):
            canales = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            lineal = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in canales]
            return .2126 * lineal[0] + .7152 * lineal[1] + .0722 * lineal[2]

        def razon(a, b):
            la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
            return (la + .05) / (lb + .05)

        self.assertGreaterEqual(razon('#ffffff', '#2563eb'), 4.5)
        self.assertGreaterEqual(razon('#ffffff', '#336eed'), 4.5)
        self.assertGreaterEqual(razon('#ffffff', '#1d4ed8'), 4.5)
        self.assertGreaterEqual(razon('#ffffff', '#dc2626'), 4.5)
        self.assertGreaterEqual(razon('#1f2937', '#eceff4'), 4.5)
        self.assertGreaterEqual(razon('#1f2937', '#e0e4eb'), 4.5)

    def test_la_base_activa_el_sistema_salvo_en_las_pantallas_de_otros_lotes(self):
        base = leer('templates/base.html')
        self.assertIn('<body{% if botones_fc %} class="fc-botones"{% endif %}>', base)
        self.assertIn('/static/css/core/componentes.css?v1.5', base)
        from core.funciones import RUTAS_SIN_BOTONES_FC
        self.assertIn('/publicaciones/planificador/', RUTAS_SIN_BOTONES_FC)
        for ruta in ('/crm/pipeline/', '/whatsapp/pipeline/'):
            self.assertNotIn(ruta, RUTAS_SIN_BOTONES_FC)

    def test_la_hoja_sigue_las_reglas_del_proyecto(self):
        self.assertNotIn('/*', self.css)


class SecundarioOscuroTest(SimpleTestCase):
    def test_el_secundario_tiene_tokens_oscuros_del_tema_y_el_claro_no_cambia(self):
        css = leer('static/css/core/componentes.css')
        raiz = css.split(':root {', 1)[1].split('}', 1)[0]
        for linea in ('--fc-btn-secundario: #eef0f3;', '--fc-btn-secundario-hover: #e3e6eb;',
                      '--fc-btn-secundario-activo: #d6dae1;', '--fc-btn-secundario-texto: #111827;'):
            self.assertIn(linea, raiz)
        oscuro = css.split('[data-bs-theme=dark] {', 1)[1].split('}', 1)[0]
        for token in ('--fc-btn-secundario:', '--fc-btn-secundario-hover:', '--fc-btn-secundario-activo:',
                      '--fc-btn-secundario-texto: var(--bs-body-color);'):
            self.assertIn(token, oscuro)
        self.assertNotRegex(oscuro, r'#[0-9a-fA-F]{3,6}')
        self.assertEqual(css.count('[data-bs-theme=dark]'), 1)

    def test_todas_las_plantillas_cargan_la_misma_version(self):
        versiones = {}
        for carpeta, subcarpetas, archivos in os.walk(RAIZ):
            subcarpetas[:] = [c for c in subcarpetas if c not in ('venv', 'media', 'static', 'node_modules', '.git')]
            for nombre in archivos:
                if nombre.endswith('.html'):
                    ruta = os.path.relpath(os.path.join(carpeta, nombre), RAIZ)
                    for version in re.findall(r'core/componentes\.css\?(v[\d.]+)', leer(ruta)):
                        versiones.setdefault(version, []).append(ruta)
        self.assertEqual(set(versiones), {'v1.5'}, versiones)
        self.assertIn('templates/base.html', versiones['v1.5'])


class CampanasTest(SimpleTestCase):
    def test_enviados_con_texto_oscuro_y_megafono_sin_celeste(self):
        plantilla = leer('whatsapp/templates/whatsapp/campanas/listado.html')
        self.assertIn('<span class="cl-avance-texto">{{ c.total_enviados }} de {{ c.total_objetivo }} enviados</span>', plantilla)
        self.assertNotIn('text-info', plantilla)
        self.assertNotIn('text-center text-success fw-bold">{{ c.total_enviados', plantilla)


class PaginadorYEtiquetasDeSesionTest(SimpleTestCase):
    def test_la_pagina_activa_del_paginador_es_azul_primario(self):
        texto = leer('templates/paginacion.html')
        regla = texto.split('.pagination .page-item.active .page-link {', 1)[1].split('}', 1)[0]
        self.assertIn('var(--fc-btn-primario, #2563eb)', regla)
        self.assertNotIn('22c45e', texto.lower())

    def test_las_etiquetas_de_tipo_de_sesion_no_usan_celeste(self):
        campanas = leer('whatsapp/templates/whatsapp/campanas/listado.html')
        horarios = leer('whatsapp/templates/whatsapp/horarios/listado.html')
        self.assertNotIn('{% else %}info{% endif %}', campanas)
        self.assertNotIn('bg-info', campanas)
        self.assertNotIn('badge bg-', campanas)
        self.assertIn('badge-sesion-qr', horarios)
        self.assertNotIn('{% else %}info{% endif %}', horarios)

    def test_contraste_de_las_etiquetas(self):
        css = leer('static/css/core/componentes.css')
        for clase, fondo in (('.badge-sesion-qr', '#15803d'), ('.badge-sesion-messenger', '#0866ff')):
            bloque = css.split(clase + ' {', 1)[1].split('}', 1)[0]
            self.assertIn(fondo, bloque)
            self.assertIn('#ffffff', bloque)

            def luminancia(hex_):
                canales = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                lineal = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in canales]
                return .2126 * lineal[0] + .7152 * lineal[1] + .0722 * lineal[2]

            claro, oscuro = luminancia('#ffffff'), luminancia(fondo)
            self.assertGreaterEqual((claro + .05) / (oscuro + .05), 4.5, fondo)


class DetallesDelPanelTest(SimpleTestCase):
    def test_las_barras_de_actividad_son_azul_primario_y_no_celeste(self):
        css = leer('static/stylenew/panel_principal.css')
        regla = css.split('.pp-spark-fill {', 1)[1].split('}', 1)[0]
        self.assertIn('var(--fc-btn-primario, #2563eb)', regla)
        self.assertNotIn('--bs-primary', regla)
        self.assertIn('panel_principal.css?v1.4', leer('templates/seguridad/index.html'))

    def test_el_selector_de_cabecera_dice_cuentas(self):
        base = leer('templates/base.html')
        self.assertNotIn('Todas las sesiones', base)
        self.assertEqual(base.count('Todas las cuentas'), 2)
        self.assertIn('title="{% trans "Cuenta de WhatsApp activa" %}"', base)
