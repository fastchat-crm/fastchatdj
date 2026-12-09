"""Menú corto, Fase A: entradas ocultas por código, nombres, reglas de sección, botón de Agentes de IA y primera tanda del
vocabulario. Sin base de datos.

    correr_pruebas.py seguridad.test_menu_corto
"""
import os
import re
from types import SimpleNamespace

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase  # noqa: E402

from seguridad import etapas, migas, perfiles  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(relativa):
    with open(os.path.join(RAIZ, relativa), encoding='utf-8') as archivo:
        return archivo.read()


def _semilla():
    from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
    return SECCIONES, FUERA_DEL_MENU


def _modulos(agrupar):
    secciones, _fuera = _semilla()
    modulos, pk = [], 0
    for seccion in secciones:
        for url, nombre, orden in sorted(seccion['modulos'], key=lambda m: m[2]):
            pk += 1
            modulos.append(SimpleNamespace(id=pk, url=url, nombre=nombre, orden=orden))
    return modulos


class EntradasOcultasTest(SimpleTestCase):
    def test_las_ocultas_no_salen_en_ningun_perfil_y_las_demas_si(self):
        modulos = _modulos(True)
        for agrupar in (True, False):
            pintadas = {m.url for m in etapas.presentar_entradas_menu(list(modulos), agrupar)}
            for url in etapas.ENTRADAS_OCULTAS:
                self.assertNotIn(url, pintadas, url)
            for modulo in modulos:
                if modulo.url in etapas.GUIAS_DE_RED[1:]:
                    self.assertNotIn(modulo.url, pintadas, modulo.url)
                elif (modulo.url not in etapas.ENTRADAS_OCULTAS and modulo.url not in etapas.SESIONES_POR_RED
                      and modulo.url not in etapas.PESTANAS_FUERA_DEL_MENU):
                    self.assertIn(modulo.url, pintadas, modulo.url)

    def test_lista_aprobada(self):
        self.assertEqual(set(etapas.ENTRADAS_OCULTAS), {
            '/publicaciones/todas/reels/', '/publicaciones/todas/videos/', '/publicaciones/todas/historias/',
            '/agenda/configuracion/', '/whatsapp/horarios/',
            '/crm/centro/', '/crm/entrenamiento/wizard/', '/seguridad/arbol-de-url/', '/seguridad/arbol-de-grupos-url/',
            '/crm/centro-ia/', '/objetos/', '/whatsapp/secuencias/', '/seguridad/credencial-meta/'})

    def test_ocultar_no_toca_permisos_ni_urls(self):
        secciones, fuera = _semilla()
        urls = {url for seccion in secciones for url, _n, _o in seccion['modulos']} | {m[0] for m in fuera}
        from whatsapp.rutas_viejas import RUTA_NUEVA
        for url in etapas.ENTRADAS_OCULTAS:
            if url in RUTA_NUEVA:
                continue
            self.assertIn(url, urls, f'{url} sigue como Modulo con permiso')
        for archivo in ('seguridad/perfiles.py', 'core/funciones.py'):
            self.assertNotIn('ENTRADAS_OCULTAS', leer(archivo), archivo)

    def test_la_miga_de_pan_se_mantiene_en_las_ocultas(self):
        for url, nombre in (('/agenda/configuracion/', 'Configuración de agenda'), ('/whatsapp/horarios/', 'Horarios de atención'),
                            ('/whatsapp/secuencias/', 'Secuencias')):
            seccion = etapas.seccion_de_url(url)
            self.assertIsNotNone(seccion, url)
            textos = [m['texto'] for m in migas.construir(url, [{'url': url, 'nombre': nombre}], seccion, nombre)]
            self.assertIn(seccion, textos, url)
            self.assertEqual(textos[-1], nombre)

    def test_reels_se_abre_desde_publicaciones_y_marca_su_entrada(self):
        entradas = etapas.presentar_entradas_menu(_modulos(True), True, None, '/publicaciones/todas/reels/')
        self.assertEqual([m.nombre for m in entradas if m.activo_menu], ['Publicaciones'])

    def test_en_agentes_de_ia_se_marca_tambien_el_asistente_guiado(self):
        entradas = etapas.presentar_entradas_menu(_modulos(True), True, None, '/crm/entrenamiento/wizard/')
        self.assertEqual([m.nombre_menu for m in entradas if m.activo_menu], ['Agentes de IA'])


class NombresYSeccionesTest(SimpleTestCase):
    def test_los_nombres_nuevos_se_pintan_y_coinciden_con_la_semilla(self):
        secciones, _fuera = _semilla()
        nombres = {url: nombre for seccion in secciones for url, nombre, _o in seccion['modulos']}
        from whatsapp.rutas_viejas import RUTA_NUEVA
        for url, nombre in etapas.RENOMBRES_BASE.items():
            if url in RUTA_NUEVA or url in ('/whatsapp/sesiones/', '/whatsapp/centro/'):
                continue
            self.assertEqual(nombres[url], nombre, url)
        self.assertEqual(nombres['/whatsapp/sesiones/'], 'Conexión de redes sociales')
        self.assertEqual(nombres['/whatsapp/centro/'], 'Guía de redes')
        pintadas = {m.url: m.nombre_menu for m in etapas.presentar_entradas_menu(_modulos(True), False)}
        for url, nombre in etapas.RENOMBRES_MENU.items():
            self.assertEqual(pintadas.get(url, nombre), nombre, url)

    def test_secciones_nuevas_de_las_entradas_movidas(self):
        for url in ('/instagram/reglas-comentarios/', '/facebook/reglas-comentarios/'):
            self.assertEqual(etapas.seccion_de_url(url), etapas.MENSAJES_Y_PUBLICACIONES, url)
        for url in ('/whatsapp/analytics/', '/whatsapp/supervision/'):
            self.assertEqual(etapas.seccion_de_url(url), etapas.ANALITICAS, url)
        self.assertEqual(etapas.seccion_de_url('/objetos/'), etapas.AJUSTES)
        self.assertEqual(etapas.seccion_de_url('/whatsapp/campanas/'), etapas.CAMPANAS)

    def test_los_nombres_no_usan_sesion_ni_canal_y_plataforma_se_distingue(self):
        secciones, _fuera = _semilla()
        for seccion in secciones:
            for url, nombre, _o in seccion['modulos']:
                if url in etapas.RENOMBRES_BASE:
                    self.assertNotRegex(nombre, r'(?i)sesi[oó]n|canal')
        self.assertEqual(etapas.RENOMBRES_MENU['/autenticacion/personas/'], 'Clientes de la plataforma')

    def test_el_resumen_de_cantidades_del_menu_corto(self):
        secciones, _fuera = _semilla()
        plataforma = {url for seccion in secciones if seccion.get('perfil') == perfiles.ADMINISTRATIVO
                      for url, _n, _o in seccion['modulos']}
        cliente = [m for m in _modulos(True) if m.url not in plataforma]
        # 26 desde el 2026-12-05 (la semilla trae Resultados › Resultados por red); 23 desde el 2026-12-06: Clientes,
        # Segmentos y Etiquetas se abren como pestañas de Contactos; 24 desde el 2026-12-07: «Conexiones con otros
        # sistemas (API)» pasa al menú del cliente, en Asistente IA; 23 desde el 2026-12-08: las dos reglas por red
        # son una sola entrada, Respuestas automáticas (lote integrar_permisos_red).
        self.assertEqual(len(etapas.presentar_entradas_menu(cliente, True)), 23)
        todas = etapas.presentar_entradas_menu(_modulos(True), False)
        self.assertEqual(len(todas) - 23, len(plataforma) - len(plataforma & set(etapas.ENTRADAS_OCULTAS)))


class BotonAgenteGuiadoTest(SimpleTestCase):
    def test_agentes_de_ia_tiene_el_boton_con_el_estilo_publicado(self):
        texto = leer('crm/templates/crm/entrenamiento/form.html')
        self.assertIn('<a href="/crm/entrenamiento/wizard/" class="btn btn-sm btn-primary">', texto)
        self.assertIn('Crear agente guiado', texto)


class VocabularioPrimeraTandaTest(SimpleTestCase):
    VISIBLES = ('templates/seguridad/index.html', 'whatsapp/templates/whatsapp/sesiones/tablero.html',
                'whatsapp/templates/whatsapp/sesiones/_card.html', 'whatsapp/templates/whatsapp/sesiones/_modal_editar.html',
                'whatsapp/templates/whatsapp/bandeja/sin_canales.html', 'tiktok/templates/tiktok/cuentas/listado.html')

    def texto_visible(self, relativa):
        contenido = leer(relativa)
        contenido = re.sub(r'<script\b.*?</script>|<style\b.*?</style>', '', contenido, flags=re.S)
        contenido = re.sub(r'\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}', '', contenido, flags=re.S)
        return ' '.join(re.findall(r'>([^<>]+)<', contenido))

    def test_las_pantallas_de_la_primera_tanda_no_dicen_sesion_ni_canal(self):
        permitidas = re.compile(r'(?i)(cerrar|iniciar|cierra|inicia) (la )?sesi[oó]n|sesiones activas')
        for relativa in self.VISIBLES:
            texto = permitidas.sub('', self.texto_visible(relativa))
            self.assertNotRegex(texto, r'(?i)\bsesi[oó]n(es)?\b|\bcanal(es)?\b', relativa)

    def test_el_panel_dice_cuentas_conectadas_y_redes(self):
        panel = leer('templates/seguridad/index.html')
        redes = leer('templates/seguridad/panel/_redes.html')
        self.assertIn('Tus redes', redes)
        self.assertIn('conectadas', redes)
        self.assertNotIn('Sesiones conectadas', panel + redes)
        self.assertIn('No pudimos leer tus redes', panel)
        self.assertIn('Tu usuario está listo.', panel)

    def test_el_aviso_de_cuentas_pausadas_no_dice_sesiones(self):
        for ruta in ('templates/seguridad/index.html', 'templates/seguridad/panel/_redes.html',
                     'templates/seguridad/panel/_ahora.html'):
            self.assertNotIn('sesi{%', leer(ruta), ruta)
        self.assertIn("'pausada': 'En pausa'", leer('seguridad/panel_social.py'))

    def test_conectar_cuenta_es_el_verbo(self):
        self.assertIn('Conectar cuenta', leer('whatsapp/templates/whatsapp/sesiones/tablero.html'))
        self.assertIn('Conectar una red', leer('whatsapp/templates/whatsapp/bandeja/sin_canales.html'))

    def test_los_textos_de_acceso_dicen_tu_usuario(self):
        for relativa in ('templates/seguridad/sin_acceso.html', 'templates/seguridad/sin_seccion.html'):
            texto = leer(relativa)
            self.assertIn('Tu usuario', texto, relativa)
            self.assertNotIn('Tu cuenta', texto, relativa)
        self.assertIn('Tu usuario todavía no tiene acceso al panel.', leer('seguridad/perfiles.py'))

    def test_no_se_toca_iniciar_ni_cerrar_sesion(self):
        base = leer('templates/base.html')
        self.assertIn('Cerrar Sesión', base)
        self.assertNotIn('Cerrar cuenta', base)


class GuiasDeUsoTest(SimpleTestCase):
    """Las guías se abren como pestañas de una sola pantalla (whatsapp/test_guias_unificadas.py prueba la pantalla)."""

    def _usuario(self, superusuario):
        return SimpleNamespace(is_superuser=superusuario)

    def test_el_superusuario_tiene_las_siete_pestanas_en_orden(self):
        from unittest import mock
        from whatsapp import view_centro
        with mock.patch('seguridad.redes.urls_permitidas', return_value=None):
            guias = view_centro.guias_disponibles(self._usuario(True), 'whatsapp')
        self.assertEqual([g['url'] for g in guias], [p[2] for p in view_centro.PESTANAS])
        self.assertEqual([g['nombre'] for g in guias],
                         ['WhatsApp', 'Instagram', 'Facebook', 'TikTok', 'YouTube', 'LinkedIn', 'CRM e IA'])
        self.assertEqual([g['clave'] for g in guias if g['activa']], ['whatsapp'])

    def test_guia_de_redes_da_todas_las_pestanas(self):
        from unittest import mock
        from whatsapp import view_centro
        with mock.patch('seguridad.redes.urls_permitidas', return_value=['/whatsapp/centro/']):
            guias = view_centro.guias_disponibles(self._usuario(False), 'crm')
        self.assertEqual([g['url'] for g in guias], [p[2] for p in view_centro.PESTANAS])
        self.assertEqual([g['clave'] for g in guias if g['activa']], ['crm'])
        with mock.patch('seguridad.redes.urls_permitidas', return_value=['/conversaciones/']):
            self.assertEqual(view_centro.guias_disponibles(self._usuario(False)), [])

    def test_la_plantilla_pinta_pestanas_y_ya_no_la_fila_otras_guias(self):
        texto = leer('whatsapp/templates/whatsapp/centro/centro.html')
        self.assertIn('{% for p in pestanas %}', texto)
        self.assertIn('data-bs-toggle="tab"', texto)
        self.assertNotIn('Otras guías', texto)
        self.assertNotIn('otras_guias', texto)

    def test_los_nombres_de_la_guia_usan_las_mismas_palabras(self):
        texto = leer('whatsapp/view_centro.py')
        for viejo in ('Entrenamiento IA', 'Conocimiento RAG', 'Crear Agente Rápido', 'Mensajería Instantánea (flujos)',
                      'Centro WhatsApp', 'Centro Instagram', 'Centro Facebook', 'Centro TikTok', 'Centro CRM e IA'):
            self.assertNotIn(viejo, texto, viejo)
        for nuevo in ("TITULO = 'Guías de uso'", "'titulo': 'Guía de WhatsApp'", "'titulo': 'Guía del CRM e IA'",
                      "'nombre': 'Agentes de IA'", "'nombre': 'Conocimiento'"):
            self.assertIn(nuevo, texto)


class BotonGuiadoPorRolTest(SimpleTestCase):
    def test_el_boton_solo_sale_si_el_rol_tiene_el_asistente(self):
        texto = leer('crm/templates/crm/entrenamiento/form.html')
        bloque = texto[texto.index('{% if puede_asistente_guiado %}'):]
        self.assertIn('Crear agente guiado', bloque[:bloque.index('{% endif %}')])
        self.assertIn("puede_abrir_ruta(request.user, '/crm/entrenamiento/wizard/')", leer('crm/view_mientrenamiento.py'))

    def test_regla_de_acceso(self):
        from unittest import mock
        from seguridad import redes
        with mock.patch.object(redes, 'urls_permitidas', return_value=None):
            self.assertTrue(redes.puede_abrir_ruta(SimpleNamespace(), '/crm/entrenamiento/wizard/'))
        with mock.patch.object(redes, 'urls_permitidas', return_value=['/crm/entrenamiento/']):
            self.assertTrue(redes.puede_abrir_ruta(SimpleNamespace(), '/crm/entrenamiento/wizard/'))
        with mock.patch.object(redes, 'urls_permitidas', return_value=['/conversaciones/']):
            self.assertFalse(redes.puede_abrir_ruta(SimpleNamespace(), '/crm/entrenamiento/wizard/'))


class GeneroDelVocabularioTest(SimpleTestCase):
    def test_los_tres_listados_sin_la_ventana_enlazar_una_cuenta_nueva(self):
        for relativa in ('instagram/templates/instagram/cuentas/listado.html', 'facebook/templates/facebook/cuentas/listado.html',
                         'tiktok/templates/tiktok/cuentas/listado.html'):
            texto = leer(relativa)
            self.assertEqual(texto.count('Enlazar una cuenta nueva'), 0, relativa)
            self.assertNotIn('nuevo red', texto, relativa)

    def test_ninguna_plantilla_de_la_primera_tanda_mezcla_el_genero(self):
        patron = re.compile(r'\b(?:[Uu]n|[Ee]l|[Ee]ste|[Oo]tro|[Nn]ingún|[Aa]lgún|[Ll]os|[Tt]odos)\s+(?:\w+\s+)?[Rr]edes?\b')
        for relativa in ('whatsapp/templates/whatsapp/sesiones/tablero.html', 'tiktok/templates/tiktok/cuentas/listado.html',
                         'instagram/templates/instagram/cuentas/listado.html', 'facebook/templates/facebook/cuentas/listado.html',
                         'templates/seguridad/index.html', 'whatsapp/templates/whatsapp/bandeja/sin_canales.html'):
            texto = re.sub(r'\{%.*?%\}|\{\{.*?\}\}', '', leer(relativa), flags=re.S)
            self.assertIsNone(patron.search(texto), relativa)

    def test_mensajes_de_cuenta_en_vistas(self):
        for relativa in ('whatsapp/view_reglas_comentarios.py', 'whatsapp/meta_manual_view.py'):
            self.assertNotIn('Sesión no encontrada', leer(relativa), relativa)
