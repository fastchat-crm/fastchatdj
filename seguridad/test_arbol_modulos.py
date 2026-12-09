"""Pruebas del árbol de módulos (/seguridad/arbol-de-grupos-url/, `seguridad/arbol_modulos.py`) sobre una SQLite en memoria.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_arbol_modulos
"""
import os
import re
from pathlib import Path

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from seguridad import arbol_modulos, etapas  # noqa: E402
from seguridad.perfiles import SECCION_ADMINISTRATIVA  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def crear_menu_aprobado():
    """Secciones y módulos de `seed_modulos.SECCIONES` (la estructura aprobada) y un rol con todo."""
    from django.contrib.auth.models import Group
    from seguridad.management.commands.seed_modulos import SECCIONES
    from seguridad.models import GroupModulo, Modulo, ModuloGrupo
    modulos, secciones = {}, {}
    for posicion, seccion in enumerate(SECCIONES, start=1):
        grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=seccion['icono'], prioridad=posicion * 10,
                                           perfil=seccion.get('perfil', 'cliente'))
        secciones[seccion['nombre']] = grupo
        for url, nombre, orden in seccion['modulos']:
            if url not in modulos:
                modulos[url] = Modulo.objects.create(url=url, nombre=arbol_modulos.nombres_de_regla().get(url, nombre),
                                                     orden=arbol_modulos.ordenes_de_regla().get(url, orden))
            grupo.modulos.add(modulos[url])
    rol = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
    rol.modulos.add(*modulos.values())
    return modulos, secciones, rol


class ArbolModulosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        self.modulos, self.secciones, self.rol = crear_menu_aprobado()

    def arboles(self):
        modulos, secciones = arbol_modulos.foto()
        return arbol_modulos.arbol_normal(modulos, secciones), arbol_modulos.arbol_administrador(modulos, secciones)

    def test_el_perfil_normal_sigue_las_secciones_del_menu_y_no_muestra_plataforma(self):
        normal, _admin = self.arboles()
        nombres = [bloque.nombre for bloque in normal]
        self.assertNotIn(SECCION_ADMINISTRATIVA, nombres)
        esperadas = [nombre for nombre, _icono, _fragmentos in etapas.SECCIONES_MENU]
        # El orden del menú es etapas.ORDEN; el de SECCIONES_MENU solo decide qué regla gana (Resultados va antes que Contenido).
        self.assertEqual([nombre for nombre in nombres if nombre in esperadas], [n for n in etapas.ORDEN if n in nombres])
        self.assertTrue(set(nombres) <= set(esperadas), nombres)
        for bloque in normal:
            for entrada in bloque.entradas:
                if not entrada.solo_admin:
                    self.assertEqual(etapas.seccion_de_url(entrada.url), bloque.nombre, entrada.url)

    def test_las_entradas_ocultas_salen_marcadas_y_despues_de_las_visibles(self):
        normal, admin = self.arboles()
        vistas = 0
        for bloque in (*normal, *admin):
            visibles = [entrada.visible for entrada in bloque.entradas]
            self.assertEqual(visibles, sorted(visibles, reverse=True), bloque.nombre)
            for entrada in bloque.entradas:
                if entrada.url.lower() in etapas.ENTRADAS_OCULTAS:
                    vistas += 1
                    self.assertFalse(entrada.visible, entrada.url)
                    self.assertEqual(entrada.motivo, 'Oculta del menú')
        self.assertGreater(vistas, 0)

    def test_usa_los_nombres_del_menu_y_guarda_el_de_la_base(self):
        modulo = self.modulos['/whatsapp/sesiones/']
        normal, _admin = self.arboles()
        entrada = next(e for b in normal for e in b.entradas if e.id == modulo.id)
        self.assertEqual(entrada.nombre_menu, etapas.NOMBRES_MENU['/whatsapp/sesiones/'])
        self.assertEqual(entrada.nombre, modulo.nombre)
        guias = [e for b in normal for e in b.entradas if e.url in etapas.GUIAS_DE_RED and e.visible]
        self.assertEqual([e.nombre_menu for e in guias], [etapas.NOMBRE_GUIAS_USO])

    def test_el_perfil_administrador_va_por_sus_secciones_de_la_base(self):
        from seguridad.management.commands.seed_modulos import SECCIONES
        from seguridad.perfiles import ADMINISTRATIVO
        normal, admin = self.arboles()
        nombres = [bloque.nombre for bloque in admin]
        self.assertEqual(nombres, [s['nombre'] for s in SECCIONES if s.get('perfil') == ADMINISTRATIVO])
        self.assertFalse(set(nombres) & {bloque.nombre for bloque in normal})

    def test_los_modulos_inactivos_no_salen_aunque_sigan_ligados(self):
        from seguridad.models import Modulo
        Modulo.objects.filter(pk=self.modulos['/whatsapp/analytics/'].pk).update(status=False)
        normal, admin = self.arboles()
        self.assertNotIn('/whatsapp/analytics/', [e.url for b in (*normal, *admin) for e in b.entradas])

    def test_una_seccion_sin_entradas_visibles_dice_que_no_sale(self):
        from seguridad.models import ModuloGrupo
        ModuloGrupo.objects.create(nombre='Planificación', icono='fa fa-lightbulb', prioridad=5).modulos.add(
            self.modulos['/agenda/configuracion/'])
        normal, _admin = self.arboles()
        bloque = next(b for b in normal if b.nombre == 'Planificación')
        self.assertFalse(bloque.en_menu)

    def test_el_plan_sin_desfase_no_cambia_nada(self):
        plan = arbol_modulos.calcular_plan(*arbol_modulos.foto(), existe=lambda url: True)
        self.assertTrue(plan['sin_cambios'], plan)

    def test_el_plan_detecta_seccion_nombre_y_orden_desfasados(self):
        self.secciones[etapas.MENSAJES_Y_PUBLICACIONES].modulos.remove(self.modulos['/comentarios/'])
        self.secciones[etapas.ANALITICAS].modulos.add(self.modulos['/comentarios/'])
        self.modulos['/crm/rag/'].nombre = 'Conocimiento RAG'
        self.modulos['/crm/rag/'].save()
        plan = arbol_modulos.calcular_plan(*arbol_modulos.foto(), existe=lambda url: url != '/crm/rag/')
        self.assertEqual([(t['url'], t['destino_nombre']) for t in plan['traslados']], [('/comentarios/', etapas.MENSAJES_Y_PUBLICACIONES)])
        self.assertEqual([(r['antes'], r['despues']) for r in plan['renombres']], [('Conocimiento RAG', 'Conocimiento')])
        self.assertTrue(any('/crm/rag/' in aviso and 'ya no abre' in aviso for aviso in plan['avisos']))
        texto = '\n'.join(arbol_modulos.describir(plan))
        self.assertIn('Comentarios (/comentarios/): Analíticas -> Mensajes y publicaciones', texto)
        self.assertIn('No se tocan los permisos por rol', texto)

    def test_la_vista_es_la_misma_y_conserva_su_permiso(self):
        from django.urls import resolve
        from seguridad import urls
        from seguridad.view_arbol_modulogrupo import arbol_modulo_grupo
        entrada = next(e for e in urls.seguridad_urls if e['url'] == 'arbol-de-grupos-url/')
        self.assertIs(entrada['vista'], arbol_modulo_grupo)
        self.assertIs(resolve('/seguridad/arbol-de-grupos-url/').func, arbol_modulo_grupo)
        fuente = (RAIZ / 'seguridad/view_arbol_modulogrupo.py').read_text(encoding='utf-8')
        self.assertIn('@login_required\n@secure_module\ndef arbol_modulo_grupo', fuente)
        self.assertIn("if request.POST.get('action') == 'cambiar_lugar_grupo':", fuente)
        self.assertIn('with transaction.atomic():', fuente)

    def test_las_piezas_del_arbol_se_pintan_sin_romperse(self):
        from django.template.loader import render_to_string
        from seguridad.models import GroupModulo
        antes = sorted(self.rol.modulos.values_list('id', flat=True))
        modulos, secciones = arbol_modulos.foto()
        html = render_to_string('seguridad/modulogrupo/_arbol_perfil.html',
                                {'bloques': arbol_modulos.arbol_normal(modulos, secciones)})
        self.assertIn('<details class="am-grupo am-grupo-perfil" open data-seccion="', html)
        self.assertIn('Oculta del menú', html)
        self.assertIn('/conversaciones/', html)
        plan = arbol_modulos.calcular_plan(modulos, secciones, existe=lambda url: True)
        html = render_to_string('seguridad/modulogrupo/_arbol_diferencias.html', {'plan': plan})
        self.assertIn('La base coincide con las reglas del menú', html)
        self.assertEqual(sorted(GroupModulo.objects.get(pk=self.rol.pk).modulos.values_list('id', flat=True)), antes)

    def test_plantillas_css_y_js_cumplen_las_reglas_del_repo(self):
        piezas = ('templates/seguridad/modulogrupo/listado_arbol.html', 'templates/seguridad/modulogrupo/_arbol_perfil.html',
                  'templates/seguridad/modulogrupo/_arbol_diferencias.html', 'static/css/seguridad/arbol_modulos.css',
                  'static/js/seguridad/arbol_modulos.js')
        for relativa in piezas:
            texto = (RAIZ / relativa).read_text(encoding='utf-8')
            self.assertNotIn('<style', texto, relativa)
            self.assertNotRegex(texto, r'<!--|\{#|/\*|^\s*//', relativa)
            self.assertNotRegex(texto.lower(), r'btn-outline|#00cdff|bg-info|btn-info|\bvos\b|sesión', relativa)
        base = (RAIZ / piezas[0]).read_text(encoding='utf-8')
        self.assertIn('/static/css/seguridad/arbol_modulos.css?v1.2', base)
        self.assertIn('/static/js/seguridad/arbol_modulos.js?v1.3', base)
        self.assertEqual(base.count('Asignar a mano en Administrar Sidebar'), 1)
        diferencias = (RAIZ / piezas[2]).read_text(encoding='utf-8')
        self.assertNotIn('Asignar a mano', diferencias)
        self.assertFalse((RAIZ / 'static/js/urlsymodulos/listado_arbol.js').exists())
        self.assertIn('<h5 class="card-title mb-0">Árbol de módulos</h5>', base)
        self.assertIn('href="/seguridad/modulogrupo/" class="btn btn-light', base)
        self.assertNotIn('etapas.py', base)
        css = (RAIZ / piezas[3]).read_text(encoding='utf-8')
        self.assertIn('.am-pestanas { flex-wrap: wrap;', css)
        self.assertIn('.am-largo { display: none; }', css)
        self.assertNotIn('overflow-x: auto', css)
        self.assertIn('/static/css/core/iconos_iconoir.css?v1.0', base)
        self.assertNotIn('jstree', base)
        self.assertFalse(re.search(r'\{% static', base))

    def test_una_url_que_no_abre_pantalla_no_sale_como_en_el_menu(self):
        from django.template.loader import render_to_string
        from seguridad.models import Modulo
        roto = Modulo.objects.create(url='/whatsapp/reporte-semanal/', nombre='Reporte semanal', orden=9)
        self.secciones[etapas.AJUSTES].modulos.add(roto)
        modulos, secciones = arbol_modulos.foto()
        existe = lambda url: url != '/whatsapp/reporte-semanal/'  # noqa: E731
        normal = arbol_modulos.arbol_normal(modulos, secciones, existe=existe)
        entrada = next(e for b in normal for e in b.entradas if e.id == roto.id)
        self.assertTrue(entrada.url_rota)
        html = render_to_string('seguridad/modulogrupo/_arbol_perfil.html', {'bloques': normal})
        fila = html.split(f'data-modulo="{roto.id}">', 1)[1].split('</li>', 1)[0]
        self.assertIn('La URL no abre ninguna pantalla', fila)
        self.assertNotIn('En el menú', fila)
        plan = arbol_modulos.calcular_plan(modulos, secciones, existe=existe)
        self.assertEqual(sum('/whatsapp/reporte-semanal/' in aviso for aviso in plan['avisos']), 1, plan['avisos'])

    def test_un_modulo_con_dos_problemas_sale_una_sola_vez_para_revisar(self):
        from seguridad.models import Modulo
        suelto = Modulo.objects.create(url='/whatsapp/reporte-semanal/', nombre='Reporte semanal', orden=9)
        plan = arbol_modulos.calcular_plan(*arbol_modulos.foto(), existe=lambda url: url != suelto.url)
        avisos = [aviso for aviso in plan['avisos'] if suelto.url in aviso]
        self.assertEqual(len(avisos), 1, avisos)
        self.assertIn('no está en ninguna sección activa', avisos[0])
        self.assertIn('ya no abre', avisos[0])

    def test_diferencias_usa_el_nombre_del_arbol(self):
        self.modulos['/whatsapp/centro/'].nombre = 'Centro WhatsApp'
        self.modulos['/whatsapp/centro/'].save()
        modulos, secciones = arbol_modulos.foto()
        normal = arbol_modulos.arbol_normal(modulos, secciones)
        admin = arbol_modulos.arbol_administrador(modulos, secciones)
        plan = arbol_modulos.calcular_plan(modulos, secciones, existe=lambda url: True)
        arbol_modulos.nombres_como_en_el_arbol(plan, normal, admin)
        en_arbol = {e.id: e.nombre_menu for b in normal + admin for e in b.entradas}
        fila = next(r for r in plan['renombres'] if r['url'] == '/whatsapp/centro/')
        self.assertEqual(fila['nombre_menu'], en_arbol[self.modulos['/whatsapp/centro/'].id])

    def test_run_checks_sin_errores(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.level >= 40], [])


class MoverModuloTest(TestCase):
    """POST action=cambiar_lugar_grupo: mover a mano un módulo a otra sección y cambiar su orden."""
    URL = '/seguridad/arbol-de-grupos-url/'

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from unittest import mock
        from django.test import Client
        from autenticacion.models import Usuario
        self.modulos, self.secciones, self.rol = crear_menu_aprobado()
        from django.conf import settings
        parche = mock.patch('core.funciones.log')
        parche.start()
        self.addCleanup(parche.stop)
        clave = mock.patch.object(settings._wrapped, 'SECRET_KEY', 'clave-ficticia-de-pruebas')
        clave.start()
        settings.__dict__.pop('SECRET_KEY', None)
        self.addCleanup(settings.__dict__.pop, 'SECRET_KEY', None)
        self.addCleanup(clave.stop)
        self.admin = Usuario.objects.create_user(username='admin_arbol', password='x', is_staff=True, is_superuser=True)
        self.cliente = Client(enforce_csrf_checks=True)
        self.cliente.force_login(self.admin)
        sesion = self.cliente.session
        sesion['perfil_activo'] = 'administrativo'
        sesion.save()

    def csrf(self):
        respuesta = self.cliente.get(self.URL)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta.cookies['csrftoken'].value if 'csrftoken' in respuesta.cookies else self.cliente.cookies['csrftoken'].value

    def mover(self, *cambios, token=True):
        import json
        datos = {'action': 'cambiar_lugar_grupo', 'c_modulos': [json.dumps(c) for c in cambios]}
        if token:
            datos['csrfmiddlewaretoken'] = self.csrf()
        return self.cliente.post(self.URL, datos)

    def secciones_de(self, modulo):
        from seguridad.models import ModuloGrupo
        return set(ModuloGrupo.objects.filter(modulos=modulo, status=True).values_list('nombre', flat=True))

    def test_la_pantalla_ofrece_mover_con_sus_secciones(self):
        html = self.cliente.get(self.URL).content.decode()
        self.assertIn('id="am-form-mover"', html)
        self.assertIn('name="action" value="cambiar_lugar_grupo"', html)
        self.assertIn('csrfmiddlewaretoken', html)
        self.assertIn('id="am-secciones"', html)
        self.assertIn('Esto es lo que pasará', html)
        self.assertIn('class="btn btn-light am-mover"', html)
        self.assertIn(f'data-seccion="{self.secciones[etapas.ANALITICAS].id}"', html)

    def test_mueve_entre_secciones_con_su_orden_sin_tocar_permisos(self):
        from seguridad.models import GroupModulo, Modulo
        antes = sorted(GroupModulo.objects.get(pk=self.rol.pk).modulos.values_list('id', flat=True))
        modulo = self.modulos['/comentarios/']
        destino = self.secciones[etapas.ANALITICAS]
        respuesta = self.mover({'pk_destino': destino.id, 'pk_modulo': modulo.id, 'orden': 2})
        self.assertRedirects(respuesta, self.URL, fetch_redirect_response=False)
        self.assertEqual(self.secciones_de(modulo), {etapas.ANALITICAS})
        self.assertEqual(Modulo.objects.get(pk=modulo.pk).orden, 2)
        self.assertEqual(sorted(GroupModulo.objects.get(pk=self.rol.pk).modulos.values_list('id', flat=True)), antes)

    def test_cambia_solo_el_orden_dentro_de_su_seccion(self):
        from seguridad.models import Modulo
        modulo = self.modulos['/comentarios/']
        seccion = self.secciones[etapas.MENSAJES_Y_PUBLICACIONES]
        self.mover({'pk_destino': seccion.id, 'pk_modulo': modulo.id, 'orden': 40})
        self.assertEqual(self.secciones_de(modulo), {etapas.MENSAJES_Y_PUBLICACIONES})
        self.assertEqual(Modulo.objects.get(pk=modulo.pk).orden, 40)

    def test_sin_csrf_no_cambia_nada(self):
        modulo = self.modulos['/comentarios/']
        respuesta = self.mover({'pk_destino': self.secciones[etapas.ANALITICAS].id, 'pk_modulo': modulo.id, 'orden': 1},
                               token=False)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.secciones_de(modulo), {etapas.MENSAJES_Y_PUBLICACIONES})

    def test_sin_permiso_de_la_pantalla_no_cambia_nada(self):
        from django.test import Client
        from autenticacion.models import Usuario
        import json
        sin_permiso = Usuario.objects.create_user(username='sin_permiso', password='x', is_staff=True)
        otro = Client()
        otro.force_login(sin_permiso)
        modulo = self.modulos['/comentarios/']
        respuesta = otro.post(self.URL, {'action': 'cambiar_lugar_grupo', 'c_modulos': [json.dumps(
            {'pk_destino': self.secciones[etapas.ANALITICAS].id, 'pk_modulo': modulo.id, 'orden': 1})]})
        self.assertNotEqual(respuesta.status_code, 200)
        self.assertEqual(self.secciones_de(modulo), {etapas.MENSAJES_Y_PUBLICACIONES})

    def test_modulo_inexistente_o_inactivo_no_cambia_nada(self):
        from seguridad.models import ModuloGrupo
        modulo = self.modulos['/comentarios/']
        modulo.status = False
        modulo.save()
        rag = self.modulos['/crm/rag/']
        antes_rag = self.secciones_de(rag)
        destino = self.secciones[etapas.ANALITICAS]
        self.mover({'pk_destino': destino.id, 'pk_modulo': modulo.id, 'orden': 1},
                   {'pk_destino': destino.id, 'pk_modulo': 999999, 'orden': 1},
                   {'pk_destino': 999999, 'pk_modulo': rag.id, 'orden': 1})
        self.assertFalse(ModuloGrupo.objects.filter(pk=destino.pk, modulos=modulo).exists())
        self.assertTrue(ModuloGrupo.objects.filter(pk=self.secciones[etapas.MENSAJES_Y_PUBLICACIONES].pk, modulos=modulo).exists())
        self.assertEqual(self.secciones_de(rag), antes_rag)

    def test_datos_mal_formados_no_rompen_la_pantalla(self):
        respuesta = self.mover('no es json')
        self.assertEqual(respuesta.status_code, 302)

    def test_json_roto_deshace_todo_el_lote(self):
        import json
        from seguridad.models import Modulo
        modulo = self.modulos['/comentarios/']
        valido = json.dumps({'pk_destino': self.secciones[etapas.ANALITICAS].id, 'pk_modulo': modulo.id, 'orden': 7})
        respuesta = self.cliente.post(self.URL, {'action': 'cambiar_lugar_grupo', 'c_modulos': [valido, '{roto'],
                                                 'csrfmiddlewaretoken': self.csrf()})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.secciones_de(modulo), {etapas.MENSAJES_Y_PUBLICACIONES})
        self.assertNotEqual(Modulo.objects.get(pk=modulo.pk).orden, 7)

    def test_mover_a_usa_los_nombres_y_el_orden_del_arbol(self):
        import json
        import html as html_lib
        html = self.cliente.get(self.URL).content.decode()
        bruto = re.search(r'<script id="am-secciones" type="application/json">(.*?)</script>', html, re.S).group(1)
        secciones = {s['id']: s for s in json.loads(html_lib.unescape(bruto))}
        modulos, fotos = arbol_modulos.foto()
        arbol = arbol_modulos.arbol_normal(modulos, fotos)
        distintos = 0
        for bloque in arbol:
            enviados = secciones[bloque.id]['modulos']
            self.assertEqual([m['id'] for m in enviados][:len(bloque.entradas)], [e.id for e in bloque.entradas], bloque.nombre)
            for m, entrada in zip(enviados, bloque.entradas):
                self.assertEqual(m['nombre'], entrada.nombre_menu)
                self.assertEqual(m['nombre_base'], '' if entrada.nombre_menu == entrada.nombre else entrada.nombre)
                distintos += bool(m['nombre_base'])
        self.assertGreater(distintos, 0)

    def test_el_modal_no_aplica_si_no_cambia_nada(self):
        js = (RAIZ / 'static/js/seguridad/arbol_modulos.js').read_text(encoding='utf-8')
        self.assertIn("if (mismaSeccion && lugarActual(seccionId) === posicion) {", js)
        self.assertIn("aplicar.disabled = true;", js)
        self.assertIn("m.nombreBase ? m.nombre + ' (en la base: ' + m.nombreBase + ')'", js)
