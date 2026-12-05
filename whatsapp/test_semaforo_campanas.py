"""Pruebas del semáforo de campañas: reglas puras (whatsapp/semaforo_campanas.py) y alcance de la vista
(/whatsapp/campanas/). Las reglas no tocan la base; la vista usa SQLite en memoria (fastchatdj.ajustes_prueba_memoria)."""
import os
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.http import HttpResponse  # noqa: E402
from django.test import RequestFactory, SimpleTestCase, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import semaforo_campanas as sem, view_campanas  # noqa: E402
from whatsapp.models import Campana, PlantillaWhatsApp, SesionWhatsApp  # noqa: E402

AHORA = datetime(2026, 12, 1, 12, 0, 0)


def sesion(**extra):
    base = dict(proveedor='baileys', estado='conectado', activo=True, nombre='Ventas', numero='')
    return SimpleNamespace(**{**base, **extra})


def plantilla(estado='APPROVED'):
    return SimpleNamespace(nombre='bienvenida', estado_meta=estado,
                           get_estado_meta_display=lambda: {'REJECTED': 'Rechazada', 'APPROVED': 'Aprobada',
                                                            'PENDING': 'Pendiente de aprobacion'}.get(estado, estado))


def campana(estado='enviando', objetivo=100, enviados=0, fallidos=0, **extra):
    base = dict(estado=estado, total_objetivo=objetivo, total_enviados=enviados, total_fallidos=fallidos,
                total_respondidos=0, error_detalle='', programada_para=None, sesion=sesion(), plantilla=None,
                plantilla_id=None, tipo='texto', segmento_id=None, ventana_inicio=None, ventana_fin=None,
                get_estado_display=lambda: estado)
    return SimpleNamespace(**{**base, **extra})


class ReglasTest(SimpleTestCase):
    def test_enviando_verde_con_progreso(self):
        r = sem.evaluar(campana(enviados=82), AHORA)
        self.assertEqual((r.color, r.frase, r.progreso, r.accion), ('verde', 'Enviando · 82 %', 82, 'Pausar'))

    def test_umbrales_de_fallidos_al_enviar(self):
        casos = ((90, 10, 'verde'), (89, 11, 'amarillo'), (75, 25, 'amarillo'), (74, 26, 'rojo'))
        for enviados, fallidos, color in casos:
            self.assertEqual(sem.evaluar(campana(objetivo=200, enviados=enviados, fallidos=fallidos), AHORA).color, color,
                             (enviados, fallidos))
        self.assertIn('26 % de envíos fallidos', sem.evaluar(campana(objetivo=200, enviados=74, fallidos=26), AHORA).frase)

    def test_pocos_envios_no_activan_el_semaforo(self):
        self.assertEqual(sem.evaluar(campana(enviados=0, fallidos=5), AHORA).color, 'verde')
        self.assertEqual(sem.pct_fallidos(campana(enviados=5, fallidos=4)), None)
        self.assertEqual(sem.pct_fallidos(campana(enviados=7, fallidos=3)), 30)

    def test_enviando_con_sesion_caida_o_pausada_es_roja(self):
        for datos, texto in (({'estado': 'desconectado'}, 'no está conectada'), ({'activo': False}, 'está pausada')):
            r = sem.evaluar(campana(sesion=sesion(**datos)), AHORA)
            self.assertEqual(r.color, 'rojo')
            self.assertIn(texto, r.frase)
            self.assertEqual((r.accion, r.url), ('Revisar cuenta', '/whatsapp/sesiones/'))

    def test_pausada_por_la_sesion_es_roja_y_a_mano_amarilla(self):
        r = sem.evaluar(campana('pausada', sesion=sesion(activo=False)), AHORA)
        self.assertEqual((r.color, r.frase), ('rojo', 'Pausada: la cuenta de WhatsApp está pausada'))
        r = sem.evaluar(campana('pausada', enviados=30), AHORA)
        self.assertEqual((r.color, r.accion, r.frase), ('amarillo', 'Reanudar', 'Pausada a mano · 30 %'))
        r = sem.evaluar(campana('pausada', plantilla=plantilla('REJECTED'), plantilla_id=1), AHORA)
        self.assertEqual((r.color, r.accion), ('rojo', 'Revisar plantilla'))

    def test_programada(self):
        fecha = datetime(2026, 12, 3, 9, 0)
        r = sem.evaluar(campana('programada', programada_para=fecha), AHORA)
        self.assertEqual((r.color, r.frase), ('verde', 'Programada para el 3 dic'))
        r = sem.evaluar(campana('programada', programada_para=fecha, plantilla=plantilla('REJECTED'), plantilla_id=1), AHORA)
        self.assertEqual((r.color, r.frase), ('rojo', 'Plantilla rechazada por Meta'))
        r = sem.evaluar(campana('programada', programada_para=fecha, sesion=sesion(estado='desconectado')), AHORA)
        self.assertEqual(r.color, 'amarillo')
        self.assertIn('Programada para el 3 dic, pero la cuenta de WhatsApp no está conectada', r.frase)
        r = sem.evaluar(campana('programada', programada_para=AHORA - timedelta(hours=2)), AHORA)
        self.assertEqual(r.color, 'amarillo')
        self.assertIn('no ha arrancado', r.frase)
        self.assertEqual(sem.evaluar(campana('programada', programada_para=AHORA - timedelta(minutes=5)), AHORA).color, 'verde')

    def test_completada_borrador_cancelada_y_error(self):
        self.assertEqual(sem.evaluar(campana('completada', 100, 98, 2), AHORA).color, 'gris')
        self.assertEqual(sem.evaluar(campana('completada', 200, 98, 2), AHORA).frase, 'Completada · 50 %')
        self.assertEqual(sem.evaluar(campana('completada', 100, 98, 2), AHORA).frase, 'Completada · 100 %')
        self.assertEqual(sem.evaluar(campana('completada', 100, 85, 15), AHORA).color, 'amarillo')
        r = sem.evaluar(campana('completada', 100, 60, 40), AHORA)
        self.assertEqual((r.color, r.accion), ('rojo', 'Ver informe'))
        self.assertEqual(sem.evaluar(campana('borrador'), AHORA).color, 'gris')
        self.assertEqual(sem.evaluar(campana('cancelada'), AHORA).color, 'gris')
        r = sem.evaluar(campana('error', error_detalle='Meta rechazó el token'), AHORA)
        self.assertEqual((r.color, r.frase, r.accion), ('rojo', 'Con errores: Meta rechazó el token', 'Revisar errores'))

    def test_resumen_cuenta_por_color(self):
        resumen = sem.resumen_por_color([sem.evaluar(campana(), AHORA), sem.evaluar(campana('borrador'), AHORA),
                                         sem.evaluar(campana('error'), AHORA), sem.evaluar(campana('cancelada'), AHORA)])
        self.assertEqual({r['color']: r['total'] for r in resumen}, {'verde': 1, 'amarillo': 0, 'rojo': 1, 'gris': 2})

    def test_instagram_nombra_su_canal(self):
        r = sem.evaluar(campana(sesion=sesion(proveedor='instagram', estado='desconectado')), AHORA)
        self.assertIn('Instagram', r.frase)


class ListaListoTest(SimpleTestCase):
    def colores(self, c, audiencia=10):
        return {p.clave: p.color for p in sem.lista_listo_para_enviar(c, AHORA, audiencia)}

    def test_todo_en_orden(self):
        c = campana('borrador', tipo='plantilla', plantilla=plantilla(), plantilla_id=1)
        puntos = sem.lista_listo_para_enviar(c, AHORA, 40)
        self.assertEqual({p.clave: p.color for p in puntos}, {'sesion': 'verde', 'plantilla': 'verde', 'audiencia': 'verde',
                                                              'horario': 'verde'})
        self.assertEqual(sem.color_general(puntos), 'verde')

    def test_cada_punto_rojo_lleva_su_enlace(self):
        c = campana('borrador', tipo='plantilla', plantilla=plantilla('REJECTED'), plantilla_id=1,
                    sesion=sesion(estado='desconectado'), ventana_inicio=time(18), ventana_fin=time(9))
        puntos = {p.clave: p for p in sem.lista_listo_para_enviar(c, AHORA, 0)}
        self.assertEqual({k: p.color for k, p in puntos.items()},
                         {'sesion': 'rojo', 'plantilla': 'rojo', 'audiencia': 'rojo', 'horario': 'rojo'})
        self.assertEqual(puntos['sesion'].enlace, '/whatsapp/sesiones/')
        self.assertEqual(puntos['plantilla'].enlace, '/whatsapp/plantillas/')
        self.assertEqual(puntos['audiencia'].enlace, '/whatsapp/segmentos/')
        self.assertEqual(sem.color_general(list(puntos.values())), 'rojo')

    def test_plantilla_pendiente_audiencia_desconocida_y_fecha_pasada_son_amarillas(self):
        c = campana('programada', tipo='plantilla', plantilla=plantilla('PENDING'), plantilla_id=1,
                    programada_para=AHORA - timedelta(days=1))
        colores = self.colores(c, None)
        self.assertEqual((colores['plantilla'], colores['audiencia'], colores['horario']), ('amarillo',) * 3)

    def test_texto_sin_plantilla_no_la_exige(self):
        self.assertNotIn('plantilla', self.colores(campana('borrador')))
        self.assertEqual(self.colores(campana('borrador', tipo='plantilla'))['plantilla'], 'rojo')

    def test_el_punto_de_la_cuenta_dice_cuenta(self):
        puntos = {p.clave: p for p in sem.lista_listo_para_enviar(campana('borrador'), AHORA, 5)}
        self.assertEqual(puntos['sesion'].texto, 'La cuenta "Ventas" está conectada y activa.')
        c = campana('borrador', sesion=sesion(estado='desconectado', nombre='', numero=''))
        punto = {p.clave: p for p in sem.lista_listo_para_enviar(c, AHORA, 5)}['sesion']
        self.assertEqual(punto.texto, 'La cuenta "sin nombre" no puede enviar: la cuenta de WhatsApp no está conectada.')
        self.assertEqual((punto.enlace, punto.enlace_texto), ('/whatsapp/sesiones/', 'Revisar la cuenta'))


class PlantillaListaTest(SimpleTestCase):
    def pintar(self, puntos):
        from django.template.loader import render_to_string
        return render_to_string('whatsapp/campanas/_listo_para_enviar.html',
                                {'checklist': puntos, 'checklist_color': sem.color_general(puntos)})

    def test_cada_punto_lleva_la_clase_de_su_color_y_el_contenedor_no_tiene_ninguna(self):
        import re
        puntos = [sem.Punto('sesion', 'verde', 'La sesión está conectada.', '', ''),
                  sem.Punto('plantilla', 'rojo', 'La plantilla no sirve.', '/whatsapp/plantillas/', 'Arreglar la plantilla'),
                  sem.Punto('audiencia', 'amarillo', 'No se pudo calcular.', '/whatsapp/segmentos/', 'Ver segmentos'),
                  sem.Punto('horario', 'verde', 'Sale el 28 nov.', '', '')]
        html = self.pintar(puntos)
        self.assertEqual(re.findall(r'<li class="cs-punto-fila cs-(\w+)">', html), ['verde', 'rojo', 'amarillo', 'verde'])
        self.assertIn('<div class="cs-listo">', html)
        self.assertEqual(re.findall(r'<p class="cs-listo-titulo cs-(\w+)">', html), ['rojo'])
        self.assertIn('btn-danger', html)
        self.assertIn('btn-warning', html)

    def test_la_frase_de_arriba_sigue_al_peor_punto(self):
        verdes = [sem.Punto('a', 'verde', 'a', '', ''), sem.Punto('b', 'verde', 'b', '', '')]
        html = self.pintar(verdes)
        self.assertIn('Todo listo para enviar.', html)
        self.assertIn('cs-listo-titulo cs-verde', html)
        self.assertNotIn('puntos en rojo', html)
        html = self.pintar(verdes + [sem.Punto('c', 'amarillo', 'c', '', '')])
        self.assertIn('cs-listo-titulo cs-amarillo', html)
        self.assertIn('revisa los puntos en amarillo', html)
        html = self.pintar(verdes + [sem.Punto('d', 'rojo', 'd', '', '')])
        self.assertIn('Hay puntos en rojo', html)

    def test_aviso_del_limite_solo_cuando_hay_mas_de_500(self):
        from django.template.loader import render_to_string
        base = {'resumen_semaforo': sem.resumen_por_color([]), 'url_vars_sin_semaforo': ''}
        self.assertIn('Resumen de las 500 campañas más recientes', render_to_string(
            'whatsapp/campanas/_semaforo_resumen.html', {**base, 'hay_mas_semaforo': True}))
        self.assertNotIn('500 campañas', render_to_string('whatsapp/campanas/_semaforo_resumen.html', {**base}))

    def test_el_css_no_pinta_de_un_color_los_puntos_de_otro(self):
        from pathlib import Path
        from django.conf import settings
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'whatsapp' / 'campanas_semaforo.css').read_text()
        self.assertNotIn('.cs-listo.cs-', css)
        self.assertIn('.cs-rojo .cs-punto', css)


class FilaDelListadoTest(SimpleTestCase):
    def fila(self, estado='enviando', nombre='Enviando', **extra):
        c = campana(estado, id=7, get_estado_display=lambda: nombre, **extra)
        return sem.fila(c, sem.evaluar(c, AHORA))

    def test_la_accion_principal_es_la_del_semaforo_y_solo_destaca_si_pide_atencion(self):
        f = self.fila(enviados=50)
        self.assertEqual(f['principal'], sem.Accion('pausar', 'Pausar', '', False))
        self.assertEqual([a.clave for a in f['menu']], ['enlace'])
        f = self.fila(objetivo=200, enviados=70, fallidos=30)
        self.assertEqual(f['principal'], sem.Accion('enlace', 'Revisar errores', '?action=detalle&pk=7', True))
        self.assertEqual([a.texto for a in f['menu']], ['Pausar'])
        f = self.fila('borrador', 'Borrador', objetivo=0)
        self.assertEqual(f['principal'], sem.Accion('enlace', 'Revisar y enviar', '?action=detalle&pk=7', False))
        self.assertEqual([a.clave for a in f['menu']], ['enviar', 'eliminar'])

    def test_el_menu_trae_el_resto_de_acciones_de_cada_estado(self):
        f = self.fila('pausada', 'Pausada', enviados=60)
        self.assertEqual((f['principal'].clave, f['principal'].destacada), ('reanudar', True))
        self.assertEqual([a.clave for a in f['menu']], ['enlace', 'enviar', 'eliminar'])
        f = self.fila('pausada', 'Pausada', sesion=sesion(activo=False))
        self.assertEqual(f['principal'], sem.Accion('enlace', 'Revisar cuenta', '/whatsapp/sesiones/', True))
        f = self.fila('cancelada', 'Cancelada')
        self.assertEqual((f['principal'].texto, [a.clave for a in f['menu']]), ('Ver detalle', ['eliminar']))
        self.assertEqual(self.fila('completada', 'Completada', enviados=99)['menu'], [])
        self.assertEqual(self.fila('error', 'Con errores')['menu'], [])

    def test_el_motivo_no_repite_el_estado_ni_el_avance(self):
        self.assertEqual(self.fila(enviados=82)['motivo'], '')
        self.assertEqual(self.fila('completada', 'Completada', enviados=99)['motivo'], '')
        self.assertEqual(self.fila('cancelada', 'Cancelada')['motivo'], '')
        self.assertEqual(self.fila('borrador', 'Borrador')['motivo'], 'Aún no se ha enviado')
        self.assertEqual(self.fila('pausada', 'Pausada', sesion=sesion(activo=False))['motivo'],
                         'La cuenta de WhatsApp está pausada')
        self.assertEqual(self.fila(sesion=sesion(estado='desconectado'))['motivo'], 'La cuenta de WhatsApp no está conectada')
        self.assertEqual(self.fila('programada', 'Programada', plantilla=plantilla('REJECTED'), plantilla_id=1)['motivo'],
                         'Plantilla rechazada por Meta')
        self.assertEqual(self.fila('error', 'Con errores', error_detalle='sin saldo')['motivo'], 'Sin saldo')
        self.assertEqual(self.fila('pausada', 'Pausada', enviados=60)['estado'], 'Pausada')

    def test_la_fila_dice_cuenta_y_no_sesion_ni_canal(self):
        import re
        casos = [self.fila(estado, nombre, sesion=sesion(**datos), programada_para=AHORA + timedelta(days=2))
                 for estado, nombre in (('enviando', 'Enviando'), ('pausada', 'Pausada'), ('programada', 'Programada'))
                 for datos in ({'activo': False}, {'estado': 'desconectado'}, {'estado': 'desconectado', 'proveedor': 'instagram'})]
        self.assertEqual(len(casos), 9)
        for f in casos:
            visible = ' '.join([f['estado'], f['motivo'], f['principal'].texto] + [a.texto for a in f['menu']])
            self.assertIsNone(re.search(r'sesi[oó]n|canal', visible, re.I), visible)
            self.assertIn('la cuenta de', visible.lower())
            self.assertEqual((f['principal'].texto, f['principal'].url), ('Revisar cuenta', '/whatsapp/sesiones/'))


class PlantillasDelListadoTest(SimpleTestCase):
    def pintar(self, plantilla_html, **contexto):
        from django.template.loader import render_to_string
        return render_to_string(f'whatsapp/campanas/{plantilla_html}', contexto)

    def fuente(self, nombre='listado.html'):
        from pathlib import Path
        from django.conf import settings
        return (Path(settings.BASE_DIR) / 'whatsapp' / 'templates' / 'whatsapp' / 'campanas' / nombre).read_text()

    def test_las_tarjetas_del_semaforo_son_el_filtro_y_marcan_la_activa(self):
        resumen = sem.resumen_por_color([])
        html = self.pintar('_semaforo_resumen.html', resumen_semaforo=resumen, url_vars_sin_semaforo='&criterio=promo&tipo=texto')
        for color in sem.COLORES:
            self.assertIn(f'href="?semaforo={color}&amp;criterio=promo&amp;tipo=texto"', html)
        self.assertNotIn('aria-current', html)
        html = self.pintar('_semaforo_resumen.html', resumen_semaforo=resumen, url_vars_sin_semaforo='&tipo=texto', semaforo_sel='rojo')
        self.assertEqual(html.count('cl-activa'), 1)
        self.assertEqual(html.count('aria-current="true"'), 1)
        self.assertIn('class="cl-tarjeta cs-rojo cl-activa"', html)
        self.assertIn('href="?&amp;tipo=texto"', html)
        self.assertIn('href="?semaforo=verde&amp;tipo=texto"', html)

    def test_cada_fila_tiene_un_boton_y_el_resto_en_el_menu(self):
        c = campana('pausada', id=7, nombre='Promo <b>', enviados=60, get_estado_display=lambda: 'Pausada')
        c.sem = sem.evaluar(c, AHORA)
        c.fila = sem.fila(c, c.sem)
        html = self.pintar('_semaforo_accion.html', c=c)
        self.assertEqual(html.count('class="btn btn-sm'), 2)
        self.assertIn('btn-primary btn-reanudar" data-id="7"', html)
        self.assertIn('aria-label="Más acciones de Promo &lt;b&gt;"', html)
        self.assertIn('class="dropdown-item btn-send" data-id="7"', html)
        self.assertIn('btn-del" data-id="7" data-nombre="Promo &lt;b&gt;"', html)
        self.assertNotIn('btn-outline', html)
        c = campana('completada', id=8, nombre='Lista', enviados=99, get_estado_display=lambda: 'Completada')
        c.sem = sem.evaluar(c, AHORA)
        c.fila = sem.fila(c, c.sem)
        html = self.pintar('_semaforo_accion.html', c=c)
        self.assertIn('<a class="btn btn-sm btn-light" href="?action=detalle&amp;pk=8">Ver informe</a>', html)
        self.assertNotIn('dropdown', html)
        celda = self.pintar('_semaforo_celda.html', c=c)
        self.assertIn('Completada', celda)
        self.assertNotIn('cs-frase', celda)

    def test_la_ayuda_solo_nace_abierta_si_se_le_pide(self):
        self.assertIn('class="collapse"', self.pintar('_ayuda_pasos.html'))
        abierta = self.pintar('_ayuda_pasos.html', abierta=True)
        self.assertIn('class="collapse show"', abierta)
        self.assertEqual(abierta.count('<li>'), 5)
        self.assertNotIn('sesión', abierta.lower())

    def test_una_sola_accion_principal_y_sin_filtro_de_estado_ni_boton_filtrar(self):
        fuente = self.fuente()
        lista = fuente.split('{% else %}', 1)[1].split('id="modalEtiqueta"', 1)[0]
        vacio = fuente.split('{% elif sin_campanas %}', 1)[1].split('{% else %}', 1)[0]
        self.assertEqual(lista.count('data-bs-target="#modalCampana"'), 1)
        self.assertEqual(lista.count('btn btn-primary'), 1)
        self.assertIn('Nueva campaña', lista)
        self.assertIn('class="btn btn-light">\n                    <i class="fa fa-chart-column"', lista)
        self.assertNotIn('<select class="form-select" name="estado"', fuente)
        self.assertNotIn('Filtrar\n', fuente)
        self.assertNotIn('type="submit" class="btn btn-primary">\n                                    <i class="fas fa-search', fuente)
        self.assertEqual(lista.count('<th scope="col"'), 4)
        self.assertIn('name="criterio"', lista)
        self.assertIn('<a class="cl-campana-enlace" href="?action=detalle&pk={{ c.id }}">', lista)
        self.assertIn('<select class="form-select cl-tipo" name="tipo"', lista)
        self.assertIn("{% include 'whatsapp/campanas/_ayuda_pasos.html' %}", lista)
        self.assertNotIn('table-responsive', lista)
        self.assertEqual(vacio.count('data-bs-target="#modalCampana"'), 1)
        self.assertIn('Crear mi primera campaña', vacio)
        self.assertIn("{% include 'whatsapp/campanas/_ayuda_pasos.html' with abierta=True %}", vacio)
        for paso in ('<li>Cuenta</li>', '<li>Segmento</li>', '<li>Mensaje o plantilla</li>', '<li>Enviar</li>'):
            self.assertIn(paso, vacio)
        self.assertNotIn('_semaforo_resumen', vacio)
        self.assertNotIn('<table', vacio)
        for prohibido in ('<style', '{#', '{% static', 'btn-outline', 'btn-success" data-bs-toggle="modal"'):
            self.assertNotIn(prohibido, fuente.split('id="modalEtiqueta"', 1)[0])

    def test_la_pantalla_y_el_modal_dicen_cuenta_y_red(self):
        import re
        fuente = self.fuente()
        self.assertNotIn('sesión', fuente.lower())
        visible = re.sub(r'<script>.*?</script>|\{%.*?%\}|\{\{.*?\}\}|<[^>]*>', ' ', fuente, flags=re.S)
        self.assertIsNone(re.search(r'\bcanal(es)?\b', visible, re.I))
        for texto in ('<label class="form-label">Cuenta *</label>', '<option value="">Selecciona una cuenta...</option>',
                      'Cuenta preseleccionada: <strong>', '<label class="form-label">Redes permitidas</label>',
                      'Primero selecciona la cuenta:', 'Selecciona una cuenta primero.'):
            self.assertIn(texto, fuente)
        for intacto in ('<select name="sesion" id="selSesionCampana"', '<select name="canales[]"',
                        '<input type="hidden" name="canales[]"'):
            self.assertIn(intacto, fuente)
        for parcial in ('_ayuda_pasos.html', '_semaforo_accion.html', '_semaforo_celda.html', '_semaforo_resumen.html'):
            self.assertIsNone(re.search(r'sesi[oó]n|\bcanal', self.fuente(parcial), re.I), parcial)

    def test_reanudar_pide_confirmacion_y_pausar_avisa_el_error(self):
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'whatsapp' / 'campanas_semaforo.js').read_text()
        clic = js.split("querySelectorAll('.btn-reanudar')", 1)[1]
        self.assertLess(clic.index("window.confirm('¿Reanudar el envío?"), clic.index("datos.append('action', 'reanudar')"))
        fuente = self.fuente()
        pausar = fuente.split("querySelectorAll('.btn-pause')", 1)[1].split('\n});', 1)[0]
        self.assertIn("else alert(j.message || 'No se pudo pausar la campaña.');", pausar)
        import re
        for recurso in (r'js/whatsapp/campanas_semaforo\.js', r'css/whatsapp/campanas_semaforo\.css'):
            versiones = {re.search(r'/static/' + recurso + r'\?(v[\d.]+)"', self.fuente(nombre)).group(1)
                         for nombre in ('listado.html', 'detalle.html')}
            self.assertEqual(len(versiones), 1, recurso)
            self.assertNotIn('v1.0', versiones, recurso)

    def test_los_avisos_del_servidor_se_escriben_como_texto(self):
        fuente = self.fuente()
        self.assertNotIn("+ (j.message", fuente)
        self.assertIn("aviso.textContent = texto;", fuente)
        self.assertIn("avisoDeError(msgEl, j.message || 'Error');", fuente)
        self.assertIn("avisoDeError(msgEl, j.message || 'No se pudo crear.');", fuente)

    def test_en_celular_cada_campana_es_una_tarjeta(self):
        from pathlib import Path
        from django.conf import settings
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'whatsapp' / 'campanas_listado.css').read_text()
        celular = css.split('@media (max-width: 767.98px) {', 1)[1]
        self.assertIn('.cl-tabla > tbody > tr { display: block;', celular)
        self.assertIn('.cl-tabla > tbody > tr > td { display: block;', celular)
        self.assertNotIn('/*', css)
        self.assertNotIn('00cdff', css.lower())
        self.assertNotIn('margin-top: -', css)
        self.assertIn('.cl-campana-enlace { display: flex; flex-direction: column; justify-content: center; '
                      'min-height: var(--fc-control-alto, 38px);', css)
        for selector in ('.cl-ayuda-enlace', '.cl-quitar'):
            regla = css.split(f'\n{selector} {{', 1)[1].split('}', 1)[0]
            self.assertIn('min-height: var(--fc-control-alto, 38px);', regla)

    def test_el_listado_se_lee_en_modo_oscuro_y_la_busqueda_tiene_contraste(self):
        from pathlib import Path
        from django.conf import settings
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'whatsapp' / 'campanas_listado.css').read_text()
        oscuro = css.split('[data-bs-theme=dark] .cl-pagina {', 1)[1].split('}', 1)[0]
        for token in ('--fc-texto:', '--fc-texto-suave:', '--fc-texto-tenue:', '--fc-superficie:', '--fc-superficie-alterna:',
                      '--fc-borde:'):
            self.assertIn(token, oscuro)
        for color in sem.COLORES:
            self.assertIn(f'[data-bs-theme=dark] .cl-pagina .cs-{color}.cs-estado {{ color: #', css)
        self.assertIn('.cl-busqueda .form-control::placeholder { color: var(--fc-texto-tenue, #646c87); opacity: 1; }', css)
        self.assertIn('.cl-pasos strong, .cl-pasos code { color: var(--fc-texto, #2b2d3b); }', css)


class ClasesCompartidasTest(SimpleTestCase):
    """campanas_semaforo.css también lo carga el planificador de publicaciones: las clases cs-* que usa no se borran."""
    PATRON = r'(?<![\w-])cs-[a-z]+(?:-[a-z]+)*(?![\w-])'

    def test_el_planificador_encuentra_en_sus_hojas_las_clases_cs_que_usa(self):
        import re
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        carpeta = base / 'templates' / 'whatsapp' / 'planificador'
        self.assertEqual(set(re.findall(self.PATRON, '<a class="cs-tarjeta cs-activa cs-{{ color }}" data-cs-ancho="1">')),
                         {'cs-tarjeta', 'cs-activa'})
        hojas = re.findall(r'<link rel="stylesheet" href="/(static/[^"?]+\.css)', (carpeta / 'planificador.html').read_text())
        css = '\n'.join((base / hoja).read_text() for hoja in hojas)
        usadas = set()
        for parcial in carpeta.glob('*.html'):
            usadas.update(re.findall(self.PATRON, parcial.read_text()))
        for clase in sorted(usadas):
            self.assertRegex(css, r'\.' + re.escape(clase) + r'(?![\w-])', clase)

    def test_lo_que_se_quito_del_css_compartido_no_lo_usa_nadie(self):
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        css = (base / 'static' / 'css' / 'whatsapp' / 'campanas_semaforo.css').read_text()
        archivos = [*(base / 'templates').rglob('*.html'), *(base / 'whatsapp' / 'templates').rglob('*.html'),
                    *(base / 'static' / 'js' / 'whatsapp').glob('*.js')]
        self.assertGreater(len(archivos), 50)
        for clase in ('cs-quitar', 'cs-progreso-celda'):
            self.assertNotIn(clase, css)
            self.assertEqual([str(a.relative_to(base)) for a in archivos if clase in a.read_text(errors='ignore')], [], clase)


class AlcanceTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Usuario.objects.create(username='a', email='a@x.com', is_superuser=True, is_staff=True)
        cls.b = Usuario.objects.create(username='b', email='b@x.com', is_superuser=True, is_staff=True)
        cls.sin_staff = Usuario.objects.create(username='c', email='c@x.com')
        cls.sa = SesionWhatsApp.objects.create(usuario=cls.a, session_id='sa', nombre='A', estado='conectado')
        cls.sb = SesionWhatsApp.objects.create(usuario=cls.b, session_id='sb', nombre='B', estado='desconectado')
        cls.ca = Campana.objects.create(nombre='Campaña de A', sesion=cls.sa, estado='enviando', total_objetivo=100,
                                        total_enviados=50)
        cls.ca2 = Campana.objects.create(nombre='Borrador de A', sesion=cls.sa, estado='borrador')
        cls.cb = Campana.objects.create(nombre='Campaña de B', sesion=cls.sb, estado='enviando', total_objetivo=10)

    def abrir(self, usuario, **consulta):
        peticion = RequestFactory().get('/whatsapp/campanas/', consulta)
        peticion.user, peticion.session, peticion._messages = usuario, {'perfil_activo': 'cliente'}, mock.MagicMock()
        with mock.patch.object(view_campanas, 'addData'), \
                mock.patch.object(view_campanas, 'render', return_value=HttpResponse('ok')) as pintar:
            respuesta = view_campanas.campanasView(peticion)
        return respuesta, (pintar.call_args[0][2] if pintar.called else None)

    def test_cada_usuario_ve_solo_sus_campanas_con_su_semaforo(self):
        _, contexto = self.abrir(self.a)
        self.assertEqual({c.nombre for c in contexto['listado']}, {'Campaña de A', 'Borrador de A'})
        self.assertEqual({c.nombre: c.sem.color for c in contexto['listado']}, {'Campaña de A': 'verde', 'Borrador de A': 'gris'})
        self.assertEqual({r['color']: r['total'] for r in contexto['resumen_semaforo']},
                         {'verde': 1, 'amarillo': 0, 'rojo': 0, 'gris': 1})
        _, contexto = self.abrir(self.b)
        self.assertEqual([(c.nombre, c.sem.color) for c in contexto['listado']], [('Campaña de B', 'rojo')])

    def test_el_filtro_por_semaforo_no_filtra_campanas_ajenas(self):
        _, contexto = self.abrir(self.a, semaforo='rojo')
        self.assertEqual(contexto['listado'], [])
        _, contexto = self.abrir(self.a, semaforo='verde')
        self.assertEqual([c.nombre for c in contexto['listado']], ['Campaña de A'])
        self.assertEqual(contexto['semaforo_sel'], 'verde')
        _, contexto = self.abrir(self.a, semaforo='inventado')
        self.assertEqual(len(contexto['listado']), 2)
        self.assertNotIn('semaforo_sel', contexto)

    def test_detalle_de_otro_usuario_no_se_abre_y_el_propio_trae_la_lista(self):
        respuesta, contexto = self.abrir(self.a, action='detalle', pk=self.cb.pk)
        self.assertNotIn('campana', contexto)
        _, contexto = self.abrir(self.a, action='detalle', pk=self.ca2.pk)
        self.assertEqual(contexto['campana'], self.ca2)
        self.assertEqual({p.clave for p in contexto['checklist']}, {'sesion', 'audiencia', 'horario'})
        self.assertEqual(contexto['semaforo'].color, 'gris')
        _, contexto = self.abrir(self.a, action='detalle', pk=self.ca.pk)
        self.assertNotIn('checklist', contexto)

    def test_el_conteo_del_listado_se_hace_una_vez_y_el_aviso_no_sale_con_pocas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as consultas:
            _, contexto = self.abrir(self.a)
        conteos = [q for q in consultas if 'COUNT(' in q['sql'].upper() and 'whatsapp_campana' in q['sql']]
        self.assertLessEqual(len(conteos), 2)
        self.assertEqual(contexto['list_count'], 2)
        self.assertFalse(contexto['hay_mas_semaforo'])
        with mock.patch.object(view_campanas, 'LIMITE_SEMAFORO', 1):
            _, contexto = self.abrir(self.a)
        self.assertTrue(contexto['hay_mas_semaforo'])
        _, contexto = self.abrir(self.a, semaforo='verde')
        self.assertEqual(contexto['list_count'], 1)

    def test_la_audiencia_sin_contactos_deja_el_punto_en_rojo(self):
        _, contexto = self.abrir(self.a, action='detalle', pk=self.ca2.pk)
        audiencia = [p for p in contexto['checklist'] if p.clave == 'audiencia'][0]
        self.assertEqual(audiencia.color, 'rojo')

    def test_estado_vacio_solo_cuando_el_usuario_no_tiene_ninguna_campana(self):
        _, contexto = self.abrir(self.a)
        self.assertFalse(contexto['sin_campanas'])
        self.assertFalse(contexto['filtros_activos'])
        _, contexto = self.abrir(self.a, criterio='no existe')
        self.assertEqual(contexto['listado'], [])
        self.assertFalse(contexto['sin_campanas'])
        self.assertTrue(contexto['filtros_activos'])
        nuevo = Usuario.objects.create(username='nuevo', email='n@x.com', is_superuser=True, is_staff=True)
        SesionWhatsApp.objects.create(usuario=nuevo, session_id='sn', nombre='N', estado='conectado')
        _, contexto = self.abrir(nuevo)
        self.assertTrue(contexto['sin_campanas'])
        self.assertEqual(contexto['listado'], [])
        _, contexto = self.abrir(nuevo, criterio='Campaña', semaforo='verde')
        self.assertTrue(contexto['sin_campanas'])

    def test_busqueda_tipo_y_semaforo_se_combinan_por_get(self):
        Campana.objects.create(nombre='Promo & ofertas', sesion=self.sa, estado='borrador', tipo='plantilla')
        _, contexto = self.abrir(self.a, criterio='promo & ofertas')
        self.assertEqual([c.nombre for c in contexto['listado']], ['Promo & ofertas'])
        self.assertEqual(contexto['url_vars'], '&criterio=promo%20%26%20ofertas')
        self.assertEqual({r['color']: r['total'] for r in contexto['resumen_semaforo']},
                         {'verde': 0, 'amarillo': 0, 'rojo': 0, 'gris': 1})
        _, contexto = self.abrir(self.a, tipo='plantilla')
        self.assertEqual([c.nombre for c in contexto['listado']], ['Promo & ofertas'])
        self.assertEqual(contexto['tipo_sel'], 'plantilla')
        _, contexto = self.abrir(self.a, tipo='texto', semaforo='gris')
        self.assertEqual([c.nombre for c in contexto['listado']], ['Borrador de A'])
        self.assertEqual(contexto['url_vars_sin_semaforo'], '&tipo=texto')
        self.assertEqual(contexto['url_vars'], '&tipo=texto&semaforo=gris')
        self.assertTrue(contexto['filtros_activos'])
        _, contexto = self.abrir(self.a, criterio='Campaña de B')
        self.assertEqual(contexto['listado'], [])

    def test_estado_y_tipo_viajan_codificados_en_los_enlaces(self):
        _, contexto = self.abrir(self.a, tipo='texto&x=1', estado='borrador#y')
        self.assertEqual(contexto['listado'], [])
        self.assertEqual(contexto['url_vars'], '&estado=borrador%23y&tipo=texto%26x%3D1')
        self.assertEqual(contexto['url_vars_sin_semaforo'], contexto['url_vars'])
        _, contexto = self.abrir(self.a, tipo='texto', estado='borrador')
        self.assertEqual(contexto['url_vars'], '&estado=borrador&tipo=texto')
        self.assertEqual([c.nombre for c in contexto['listado']], ['Borrador de A'])

    def test_crear_con_una_cuenta_ajena_responde_cuenta_no_encontrada(self):
        import json
        peticion = RequestFactory().post('/whatsapp/campanas/', {'action': 'add', 'sesion': self.sb.pk, 'nombre': 'Ajena'})
        peticion.user, peticion.session, peticion._messages = self.a, {'perfil_activo': 'cliente'}, mock.MagicMock()
        with mock.patch.object(view_campanas, 'addData'):
            respuesta = view_campanas.campanasView(peticion)
        self.assertEqual(json.loads(respuesta.content), {'error': True, 'message': 'Cuenta no encontrada.'})
        self.assertFalse(Campana.objects.filter(nombre='Ajena').exists())

    def test_cada_campana_del_listado_trae_su_fila(self):
        _, contexto = self.abrir(self.a)
        filas = {c.nombre: c.fila for c in contexto['listado']}
        self.assertEqual(filas['Campaña de A']['principal'].clave, 'pausar')
        self.assertEqual(filas['Borrador de A']['principal'].url, f'?action=detalle&pk={self.ca2.pk}')
        self.assertEqual([a.clave for a in filas['Borrador de A']['menu']], ['enviar', 'eliminar'])

    def test_cuenta_sin_staff_no_llega_a_la_vista(self):
        peticion = RequestFactory().get('/whatsapp/campanas/')
        peticion.user, peticion.session, peticion._messages = self.sin_staff, {}, mock.MagicMock()
        with mock.patch('seguridad.perfiles.respuesta_sin_acceso', return_value=HttpResponse('sin acceso', status=403)):
            respuesta = view_campanas.campanasView(peticion)
        self.assertEqual(respuesta.status_code, 403)


_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
