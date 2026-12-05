"""Conexiones de la plataforma, pestaña Credenciales de Meta: estado de cada dato (Cargado, Falta, Opcional · sin
cargar), para qué sirve, el resumen "Qué se puede conectar", la edición en la misma pestaña (una sola pantalla) y la
ruta vieja /seguridad/credencial-meta/ como redirección. Sin llamar a Meta y con datos de ejemplo:
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_conexiones_credenciales_meta
"""
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.conf import settings  # noqa: E402
from django.template.loader import render_to_string  # noqa: E402
from django.test import SimpleTestCase, TestCase, override_settings  # noqa: E402

from seguridad import conexiones as cx  # noqa: E402

BASE = Path(settings.BASE_DIR)
SECRETO = 'secreto-de-ejemplo-de-la-app-20a4'
TOKEN = 'token-de-ejemplo-del-usuario-del-sistema-9f1c'
_entorno = {}


def fila(**cambios):
    datos = dict(app_id='100000000000001', app_secret=SECRETO, config_id='200000000000002',
                 business_id='300000000000003', system_user_id='400000000000004', system_user_token=TOKEN,
                 es_tech_provider=False, fecha_modificacion=datetime.now() - timedelta(days=2),
                 fecha_registro=datetime.now())
    datos.update(cambios)
    return SimpleNamespace(**datos)


def meta(f):
    return f, f.app_id, f.app_secret, 'pantalla'


def credenciales(f=None, filas=None):
    return cx._credenciales_meta(meta(f or fila()), filas or {})


def por_nombre(datos):
    return {campo['nombre']: campo for campo in datos['grupos'][0]['campos']}


def flujos(datos):
    return {flujo['clave']: flujo for flujo in datos['flujos']}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class PasoAPasoTest(SimpleTestCase):
    def test_ningun_paso_a_paso_tiene_pasos_vacios(self):
        from seguridad.test_conexiones_documentacion import todos
        for red, tipo, nombre, doc in todos():
            donde = f'{red} {tipo} {nombre}'
            self.assertTrue(doc['pasos'], donde)
            for paso in doc['pasos']:
                self.assertIsInstance(paso, str, donde)
                self.assertTrue(paso.strip(), donde)
            html = render_to_string('seguridad/conexiones/_documentacion.html', {'doc': doc, 'discreto': True})
            pasos = re.findall(r'<li>(.*?)</li>', html, re.S)
            self.assertEqual(len(pasos), len(doc['pasos']), donde)
            self.assertTrue(all(p.strip() for p in pasos), donde)

    def test_el_token_del_usuario_del_sistema_tiene_sus_pasos(self):
        pasos = cx.documentacion('meta', 'system_user_token')['pasos']
        texto = ' '.join(pasos)
        self.assertLessEqual(len(pasos), 6)
        self.assertTrue(all(len(paso) <= 160 for paso in pasos))
        for fragmento in ('Usuarios del sistema', 'Asignar activos', 'la app', 'cuentas de WhatsApp', 'páginas e Instagram',
                          'control total'):
            self.assertIn(fragmento, pasos[0])
        self.assertIn('Generar token', pasos[1])
        for fragmento in ('Usuarios del sistema', 'Generar token', 'whatsapp_business_management',
                          'whatsapp_business_messaging', 'business_management', 'no caduque', 'pages_messaging',
                          'instagram_manage_messages', 'Credenciales > Editar credenciales'):
            self.assertIn(fragmento, texto)
        for permiso in cx.PERMISOS_LOGIN_PAGINAS:
            self.assertIn(permiso, texto)

    def test_el_texto_de_los_pasos_sigue_el_color_del_tema(self):
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text(encoding='utf-8')
        for regla in ('#cx .cx-pasos-lista {', '#cx .cx-pasos > summary {'):
            bloque = css.split(regla)[1].split('}')[0]
            self.assertIn('color: var(--bs-body-color);', bloque, regla)


class EstadoPorDatoTest(SimpleTestCase):
    def test_estado_de_cada_fila_con_los_datos_de_ejemplo(self):
        campos = por_nombre(credenciales())
        esperado = {'app_id': 'Cargado', 'app_secret': 'Cargado', 'config_id': 'Cargado',
                    'config_paginas': 'Falta', 'config_anuncios': 'Opcional · sin cargar',
                    'business_id': 'Cargado', 'system_user_id': 'Cargado', 'system_user_token': 'Cargado'}
        self.assertEqual({n: c['estado_texto'] for n, c in campos.items()}, esperado)
        self.assertEqual(campos['app_id']['insignia'], 'bg-success')
        self.assertEqual(campos['config_paginas']['insignia'], 'bg-warning text-dark')
        self.assertEqual(campos['config_anuncios']['insignia'], 'bg-light text-dark border')
        self.assertEqual(campos['config_paginas']['para_que'],
                         'Necesario para conectar Páginas e Instagram. Anuncios también lo usa si no tiene uno propio.')

    def test_sin_app_la_falta_es_roja_y_lo_opcional_queda_gris(self):
        vacia = fila(app_id='', app_secret='', config_id='', business_id='', system_user_id='', system_user_token='')
        campos = por_nombre(credenciales(vacia))
        self.assertEqual((campos['app_id']['estado'], campos['app_id']['insignia']), ('falta_base', 'bg-danger'))
        self.assertEqual((campos['app_secret']['estado_texto'], campos['config_id']['insignia']),
                         ('Falta', 'bg-warning text-dark'))
        for nombre in ('config_anuncios', 'business_id', 'system_user_id', 'system_user_token'):
            self.assertEqual(campos[nombre]['estado_texto'], 'Opcional · sin cargar', nombre)
            self.assertTrue(campos[nombre]['opcional'], nombre)
        self.assertEqual({f['estado'] for f in credenciales(vacia)['flujos']}, {'falta', 'opcional'})

    def test_obligatorios_salen_de_los_flujos(self):
        campos = por_nombre(credenciales())
        necesarios = {n for n, c in campos.items() if not c['opcional']}
        self.assertEqual(necesarios, {'app_id', 'app_secret', 'config_id', 'config_paginas'})
        self.assertEqual(set(cx.PARA_QUE_META), set(campos))
        for flujo in cx.FLUJOS_META:
            for dato in flujo['datos']:
                for opcion in ((dato,) if isinstance(dato, str) else dato):
                    self.assertIn(opcion, campos, flujo['clave'])

    def test_cuenta_de_datos_cargados(self):
        datos = credenciales()
        self.assertEqual((datos['cargados'], datos['total_datos']), (6, 8))


class ResumenTest(SimpleTestCase):
    def test_resumen_con_los_datos_de_ejemplo(self):
        resumen = flujos(credenciales())
        self.assertEqual([f['clave'] for f in credenciales()['flujos']], ['whatsapp', 'guiada', 'paginas', 'anuncios'])
        self.assertEqual((resumen['whatsapp']['estado'], resumen['guiada']['estado']), ('listo', 'listo'))
        self.assertEqual(resumen['paginas']['estado_texto'], 'No disponible')
        self.assertEqual(resumen['paginas']['detalle'], 'Falta Config ID de páginas e Instagram.')
        self.assertEqual(resumen['anuncios']['estado_texto'], 'Opcional, sin configurar')
        self.assertEqual(resumen['anuncios']['detalle'],
                         'Necesita Config ID de anuncios o Config ID de páginas e Instagram.')

    def test_anuncios_usa_la_de_paginas_como_en_config_login_meta(self):
        filas = {cx._clave('meta', 'config_paginas'): '500000000000005'}
        resumen = flujos(credenciales(filas=filas))
        self.assertEqual(resumen['paginas']['estado'], 'listo')
        self.assertEqual((resumen['anuncios']['estado'], resumen['anuncios']['detalle']),
                         ('listo', 'Usa el Config ID de páginas e Instagram.'))
        self.assertEqual(cx.config_login_meta('anuncios', filas), '500000000000005')

    def test_sin_embedded_signup_la_conexion_guiada_no_esta(self):
        resumen = flujos(credenciales(fila(config_id='')))
        self.assertEqual((resumen['whatsapp']['estado'], resumen['guiada']['estado']), ('listo', 'falta'))
        self.assertEqual(resumen['guiada']['detalle'], 'Falta Embedded Signup Config ID.')

    def test_sin_app_dice_las_dos_que_faltan(self):
        resumen = flujos(credenciales(fila(app_id='', app_secret='')))
        self.assertEqual(resumen['whatsapp']['detalle'], 'Falta App ID y App Secret.')


class PlantillaTest(SimpleTestCase):
    def pintar(self, filas=None):
        datos = cx._red('meta', filas or {}, meta(fila()), 'https://ejemplo.invalid', completa=True)
        return render_to_string('seguridad/conexiones/_red.html', {'red': datos, 'ruta': cx.URL_PANTALLA})

    def pestana(self):
        html = self.pintar()
        inicio = html.index('id="cx-meta-sub-credenciales"')
        return html[inicio:html.index('id="cx-meta-sub-permisos"')]

    def test_cada_fila_lleva_su_insignia_y_para_que_sirve(self):
        html = self.pestana()
        for nombre, texto in (('app_id', 'Cargado'), ('config_paginas', 'Falta'),
                              ('config_anuncios', 'Opcional · sin cargar')):
            fila_html = html.split(f'data-cx-dato="{nombre}"')[1].split('</li>')[0]
            self.assertRegex(fila_html, r'<span class="badge [^"]+ cx-dato-estado"><i class="fa fa-circle-[a-z]+ me-1" '
                                        r'aria-hidden="true"></i>' + re.escape(texto) + '</span>')
            self.assertIn(cx.PARA_QUE_META[nombre], fila_html)
        self.assertNotIn('Sin cargar', html)
        self.assertNotIn('✓', html)

    def test_resumen_arriba_de_las_filas(self):
        html = self.pestana()
        self.assertLess(html.index('Qué se puede conectar'), html.index('data-cx-dato="app_id"'))
        self.assertIn('6 de 8 datos cargados', html)
        self.assertIn('data-cx-flujo="paginas"', html)
        self.assertIn('Falta Config ID de páginas e Instagram.', html)
        self.assertIn('cx-flujo cx-flujo-listo', html)

    def test_secretos_enmascarados_y_ids_neutros(self):
        html = self.pintar()
        for secreto in (SECRETO, TOKEN, SECRETO[:-4], TOKEN[:-4]):
            self.assertNotIn(secreto, html)
        self.assertIn('Guardado ···20a4', html)
        self.assertIn('Guardado ···9f1c', html)
        self.assertIn('<code class="cx-valor">100000000000001</code>', html)
        self.assertNotRegex(self.pestana(), r'<code>')

    def test_documentacion_discreta_y_boton_relleno(self):
        html = self.pestana()
        self.assertEqual(html.count('class="cx-doc cx-doc-discreto"'), 8)
        self.assertIn('Cómo obtenerlo (documentación oficial)', html)
        self.assertIn('<summary>Paso a paso</summary>', html)
        self.assertNotIn('Editar en Credenciales Meta App', html)
        self.assertNotIn('/seguridad/credencial-meta/', html)
        self.assertNotRegex(html, r'btn-outline|style="')

    def test_css_sin_colores_fijos_y_version_nueva(self):
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text()
        for clase in ('.cx-listo', '.cx-flujo-listo', '.cx-flujo-falta', '.cx-dato-estado', '.cx-valor',
                      '.cx-doc-discreto'):
            self.assertIn(f'#cx {clase}', css)
        self.assertIsNone(re.search(r'#[0-9a-fA-F]{3,8}\b|rgba?\(|/\*', css))
        self.assertIn('conexiones.css?v2.1', (BASE / 'templates/seguridad/conexiones/panel.html').read_text())


SECRETO_NUEVO = 'secreto-nuevo-de-ejemplo-para-guardar-7d2e'
TOKEN_NUEVO = 'token-nuevo-de-ejemplo-del-sistema-5c8a'
EXTRA = 'secreto-adicional-de-ejemplo-0000-3b1f'
URL_PESTANA = '/seguridad/conexiones/?red=meta&sub=credenciales'


class UnaSolaPantallaTest(TestCase):
    """Editar en la pestaña Meta › Credenciales y la ruta vieja como redirección, con la base en memoria."""

    def setUp(self):
        from autenticacion.models import Usuario
        from seguridad import perfiles
        from seguridad.models import Configuracion, CredencialMetaApp
        self.perfiles = perfiles
        self.confi = Configuracion.objects.first() or Configuracion.objects.create()
        self.credencial = CredencialMetaApp.objects.create(
            configuracion=self.confi, app_id='100000000000001', app_secret=SECRETO, config_id='200000000000002',
            business_id='300000000000003', system_user_id='400000000000004', system_user_token=TOKEN,
            app_secrets_extra=EXTRA)
        self.admin = Usuario.objects.create_user(username='admin_prueba', password='x', is_staff=True,
                                                 is_superuser=True)
        self.cliente = Usuario.objects.create_user(username='cliente_prueba', password='x', is_staff=True)
        self.cupo = mock.patch('whatsapp.estado_compartido.incr', return_value=1)
        self.cupo.start()
        self.addCleanup(self.cupo.stop)
        self.web = mock.patch('requests.get', side_effect=AssertionError('Llamada de red no esperada'))
        self.web.start()
        self.addCleanup(self.web.stop)

    def entrar(self, usuario, perfil=None, csrf=False):
        from django.test import Client
        cliente = Client(SERVER_NAME='127.0.0.1', enforce_csrf_checks=csrf)
        cliente.force_login(usuario)
        sesion = cliente.session
        sesion[self.perfiles.CLAVE_SESION] = perfil or self.perfiles.ADMINISTRATIVO
        sesion.save()
        return cliente

    def guardar(self, cliente, **datos):
        base = {'action': 'guardar_meta', 'red': 'meta', 'app_id': '100000000000001', 'app_secret': '',
                'config_id': '200000000000002', 'config_paginas': '', 'config_anuncios': '',
                'business_id': '300000000000003', 'system_user_id': '400000000000004', 'system_user_token': '',
                'app_secrets_extra': ''}
        base.update(datos)
        return cliente.post('/seguridad/conexiones/', base, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def releer(self):
        from seguridad.models import CredencialMetaApp
        return CredencialMetaApp.objects.get(pk=self.credencial.pk)

    def test_la_ruta_vieja_redirige_a_la_pestana_meta(self):
        respuesta = self.entrar(self.admin).get('/seguridad/credencial-meta/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, URL_PESTANA))
        self.assertEqual(cx.URL_CREDENCIAL_META, URL_PESTANA)

    def test_un_post_a_la_ruta_vieja_no_guarda(self):
        respuesta = self.entrar(self.admin).post('/seguridad/credencial-meta/',
                                                 {'action': 'change', 'app_id': '999999999999999',
                                                  'app_secret': SECRETO_NUEVO})
        self.assertEqual(respuesta.status_code, 410)
        self.assertEqual(respuesta.json()[0]['to'], URL_PESTANA)
        self.assertEqual((self.releer().app_id, self.releer().app_secret), ('100000000000001', SECRETO))

    def test_guardar_desde_la_pestana_conserva_los_secretos_vacios(self):
        respuesta = self.guardar(self.entrar(self.admin), config_paginas='500000000000005', es_tech_provider='on')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo['message'], 'Credenciales de Meta guardadas.')
        guardada = self.releer()
        self.assertEqual((guardada.app_secret, guardada.system_user_token, guardada.app_secrets_extra),
                         (SECRETO, TOKEN, EXTRA))
        self.assertTrue(guardada.es_tech_provider)
        self.assertEqual(cx.config_login_meta('paginas'), '500000000000005')
        self.assertIn('data-cx-dato="config_paginas"', cuerpo['panel'])
        self.assertIn('Páginas e Instagram', cuerpo['panel'])

    def test_guardar_un_secreto_nuevo_lo_cifra_y_no_lo_devuelve(self):
        from django.db import connection
        respuesta = self.guardar(self.entrar(self.admin), app_secret=SECRETO_NUEVO, system_user_token=TOKEN_NUEVO)
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        texto = respuesta.content.decode()
        for secreto in (SECRETO_NUEVO, TOKEN_NUEVO, SECRETO_NUEVO[:-4], EXTRA):
            self.assertNotIn(secreto, texto)
        self.assertIn('Guardado ···7d2e', respuesta.json()['panel'])
        self.assertEqual(self.releer().app_secret, SECRETO_NUEVO)
        with connection.cursor() as cursor:
            cursor.execute('SELECT app_secret FROM seguridad_credencialmetaapp WHERE id = %s', [self.credencial.pk])
            crudo = cursor.fetchone()[0]
        self.assertNotIn(SECRETO_NUEVO, crudo)

    def test_quitar_el_token_y_los_secretos_adicionales(self):
        respuesta = self.guardar(self.entrar(self.admin), quitar_system_user_token='on', quitar_app_secrets_extra='on')
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        guardada = self.releer()
        self.assertEqual((guardada.system_user_token or '', guardada.app_secrets_extra or '', guardada.app_secret),
                         ('', '', SECRETO))

    def test_errores_por_campo_sin_eco_del_valor(self):
        respuesta = self.guardar(self.entrar(self.admin), app_id='', config_paginas='no-es-numero')
        self.assertEqual(respuesta.status_code, 400)
        campos = respuesta.json()['campos']
        self.assertIn('app_id', campos)
        self.assertEqual(campos['config_paginas'], cx.FORMATO_CONFIG_ID)
        self.assertNotIn('no-es-numero', respuesta.content.decode())
        self.assertEqual(self.releer().app_id, '100000000000001')

    def test_sin_secreto_guardado_el_app_secret_es_obligatorio(self):
        self.credencial.app_secret = ''
        self.credencial.save()
        respuesta = self.guardar(self.entrar(self.admin))
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()['campos']['app_secret'], 'Pega el App Secret de la app.')

    def test_un_cliente_recibe_403_y_no_guarda(self):
        for usuario, perfil in ((self.cliente, self.perfiles.CLIENTE), (self.admin, self.perfiles.CLIENTE)):
            respuesta = self.guardar(self.entrar(usuario, perfil), app_id='999999999999999', app_secret=SECRETO_NUEVO)
            self.assertEqual(respuesta.status_code, 403, (usuario.username, respuesta.content))
            self.assertNotIn(SECRETO_NUEVO, respuesta.content.decode())
        self.assertEqual((self.releer().app_id, self.releer().app_secret), ('100000000000001', SECRETO))

    def test_la_pagina_nunca_muestra_un_secreto_completo(self):
        with override_settings(URL_GENERAL='https://ejemplo.invalid', BASE_URL_PRODUCCION='https://ejemplo.invalid'):
            respuesta = self.entrar(self.admin).get('/seguridad/conexiones/?red=meta&sub=credenciales')
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        for secreto in (SECRETO, TOKEN, EXTRA, SECRETO[:-4], TOKEN[:-4]):
            self.assertNotIn(secreto, html)
        self.assertIn('id="cx-meta-datos"', html)
        self.assertIn('name="action" value="guardar_meta"', html)
        self.assertRegex(html, r'<input type="password" name="app_secret"[^>]*placeholder="Vacío conserva el guardado"')
        self.assertNotRegex(html, r'name="app_secret"[^>]*value=')
        self.assertIn('Guardado ···20a4', html)
        self.assertIn('Editar credenciales', html)
        self.assertNotIn('Editar en Credenciales Meta App', html)

    def pagina(self):
        with override_settings(URL_GENERAL='https://ejemplo.invalid', BASE_URL_PRODUCCION='https://ejemplo.invalid'):
            return self.entrar(self.admin).get('/seguridad/conexiones/?red=meta&sub=credenciales').content.decode()

    def test_modo_edicion_dentro_de_la_misma_tabla(self):
        html = self.pagina()
        self.assertNotIn('id="cx-meta-editar"', html)
        self.assertNotIn('#cx-meta-editar', html)
        self.assertNotIn('collapse mb-3', html)
        self.assertIn('<button type="button" class="btn btn-primary" data-cx-meta-editar aria-expanded="false" '
                      'aria-controls="cx-meta-datos">', html)
        inicio = html.index('<form method="post" action="/seguridad/conexiones/" class="cx-editar" id="cx-meta-datos"')
        fin = html.index('</form>', inicio)
        form = html[inicio:fin]
        self.assertIn('data-cx-modo="lectura"', form[:400])
        self.assertIn('<ul class="list-group list-group-flush cx-datos mb-3">', form)
        filas = {}
        for nombre in ('app_id', 'app_secret', 'config_id', 'config_paginas', 'config_anuncios', 'business_id',
                       'system_user_id', 'system_user_token', 'app_secrets_extra', 'es_tech_provider'):
            fila = form.split(f'data-cx-dato="{nombre}"')[1].split('</li>')[0]
            filas[nombre] = fila
            self.assertRegex(fila, rf'<label class="fw-semibold mb-0" for="cx-meta-{nombre}">', nombre)
            self.assertRegex(fila, rf'name="{nombre}"[^>]*id="cx-meta-{nombre}"', nombre)
            self.assertIn(f'aria-describedby="cx-meta-{nombre}-ayuda"', fila, nombre)
            self.assertIn(f'id="cx-meta-{nombre}-ayuda"', fila, nombre)
        for nombre in ('app_id', 'config_paginas', 'config_anuncios', 'app_secret', 'system_user_token'):
            self.assertIn('cx-dato-estado', filas[nombre], nombre)
            self.assertIn('<div class="cx-solo-lectura">' if nombre in ('app_id', 'app_secret') else 'cx-solo-edicion',
                          filas[nombre], nombre)
        self.assertRegex(filas['app_id'], r'<input type="text" name="app_id" value="100000000000001"')
        self.assertIn(cx.PARA_QUE_META['config_paginas'], filas['config_paginas'])
        self.assertRegex(filas['app_secret'], r'<input type="password" name="app_secret"[^>]*placeholder="Vacío conserva el guardado"')
        self.assertIn('<span class="badge bg-success cx-guardado"><i class="fa fa-lock me-1" aria-hidden="true"></i>Guardado ···20a4</span>',
                      filas['app_secret'])
        self.assertIn('name="quitar_system_user_token"', filas['system_user_token'])
        self.assertIn('name="quitar_app_secrets_extra"', filas['app_secrets_extra'])
        self.assertIn('cx-solo-edicion', form.split('data-cx-dato="app_secrets_extra"')[0][-120:])
        self.assertNotIn('cx-solo-edicion', form.split('data-cx-dato="es_tech_provider"')[0][-120:])
        self.assertIn('<div class="cx-solo-edicion" data-cx-campo="es_tech_provider">', filas['es_tech_provider'])
        self.assertLess(form.index('data-cx-dato="system_user_token"'), form.index('Guardar credenciales'))
        self.assertLess(form.index('</ul>'), form.index('data-cx-meta-cancelar'))
        css = (BASE / 'static/css/seguridad/conexiones.css').read_text(encoding='utf-8')
        self.assertIn('#cx [data-cx-modo="lectura"] .cx-solo-edicion,\n#cx [data-cx-modo="edicion"] .cx-solo-lectura {\n    display: none;', css)
        self.assertNotIn('!important', css.split('#cx [data-cx-modo="lectura"]')[1].split('}')[0])
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        for fragmento in ("form.setAttribute('data-cx-modo', editar ? 'edicion' : 'lectura')",
                          "abrir.setAttribute('aria-expanded', editar ? 'true' : 'false')", 'primero.focus()', 'form.reset()'):
            self.assertIn(fragmento, js)

    def test_un_error_deja_la_tabla_en_edicion_con_el_error_junto_al_campo(self):
        respuesta = self.guardar(self.entrar(self.admin), config_paginas='no-es-numero')
        self.assertEqual(respuesta.status_code, 400)
        cuerpo = respuesta.json()
        self.assertNotIn('panel', cuerpo)
        self.assertEqual(cuerpo['campos'], {'config_paginas': cx.FORMATO_CONFIG_ID})
        fila = self.pagina().split('data-cx-dato="config_paginas"')[1].split('</li>')[0]
        self.assertRegex(fila, r'<div class="cx-solo-edicion" data-cx-campo="config_paginas">[\s\S]*data-cx-error hidden')

    def mostrar(self, cliente, campo='app_secret'):
        return cliente.post('/seguridad/conexiones/', {'action': 'mostrar_meta', 'red': 'meta', 'campo': campo},
                            HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_mostrar_devuelve_el_secreto_solo_al_administrador_y_queda_en_la_auditoria(self):
        cliente = self.entrar(self.admin)
        with mock.patch('seguridad.view_conexiones.log') as log:
            for campo, valor in (('app_secret', SECRETO), ('system_user_token', TOKEN), ('app_secrets_extra', EXTRA)):
                respuesta = self.mostrar(cliente, campo)
                self.assertEqual(respuesta.status_code, 200, respuesta.content)
                self.assertEqual((respuesta.json()['campo'], respuesta.json()['valor']), (campo, valor))
                self.assertIn('no-store', respuesta['Cache-Control'])
                self.assertEqual(respuesta['Pragma'], 'no-cache')
        self.assertEqual(log.call_count, 3)
        mensajes = [llamada[0][0] for llamada in log.call_args_list]
        self.assertEqual(mensajes[0], 'Conexiones: vio el secreto «App Secret» de Meta')
        for mensaje in mensajes:
            for secreto in (SECRETO, TOKEN, EXTRA):
                self.assertNotIn(secreto, mensaje)
        self.assertEqual([llamada[0][2] for llamada in log.call_args_list], ['view'] * 3)

    def test_mostrar_deja_un_registro_real_de_auditoria_sin_el_valor(self):
        from django.contrib.admin.models import LogEntry
        antes = LogEntry.objects.count()
        self.assertEqual(self.mostrar(self.entrar(self.admin), 'system_user_token').status_code, 200)
        entrada = LogEntry.objects.order_by('-id').first()
        self.assertEqual(LogEntry.objects.count(), antes + 1)
        self.assertEqual(entrada.user_id, self.admin.pk)
        self.assertIn('System User Token', entrada.change_message)
        self.assertNotIn(TOKEN, entrada.change_message + entrada.object_repr)

    def test_mostrar_a_un_cliente_un_asesor_o_en_perfil_cliente_es_403(self):
        from autenticacion.models import Usuario
        asesor = Usuario.objects.create_user(username='asesor_prueba', password='x', is_staff=True)
        for usuario, perfil in ((self.cliente, self.perfiles.CLIENTE), (asesor, self.perfiles.ADMINISTRATIVO),
                                (self.admin, self.perfiles.CLIENTE)):
            with mock.patch('seguridad.view_conexiones.log') as log:
                respuesta = self.mostrar(self.entrar(usuario, perfil))
            self.assertEqual(respuesta.status_code, 403, (usuario.username, perfil, respuesta.content))
            for secreto in (SECRETO, SECRETO[-8:]):
                self.assertNotIn(secreto, respuesta.content.decode())
            log.assert_not_called()

    def test_mostrar_no_expone_el_secreto_del_archivo_del_servidor(self):
        from seguridad.view_conexiones import SECRETO_DEL_SERVIDOR
        del_servidor = 'secreto-del-archivo-del-servidor-0000-5e1d'
        self.credencial.app_id = ''
        self.credencial.app_secret = ''
        self.credencial.save()
        with override_settings(META_APP_ID='700000000000007', META_APP_SECRET=del_servidor):
            self.assertEqual(cx._meta_actual()[2:], (del_servidor, 'servidor'))
            respuesta = self.mostrar(self.entrar(self.admin), 'app_secret')
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()['message'], SECRETO_DEL_SERVIDOR)
        self.assertEqual(SECRETO_DEL_SERVIDOR,
                         'Este secreto viene del archivo del servidor; cárgalo en Credenciales para verlo aquí.')
        self.assertNotIn(del_servidor, respuesta.content.decode())
        self.assertNotIn(del_servidor[-8:], respuesta.content.decode())

    def test_mostrar_devuelve_solo_lo_guardado_en_la_base(self):
        del_servidor = 'secreto-del-archivo-del-servidor-0000-5e1d'
        self.credencial.app_id = ''
        self.credencial.save()
        with override_settings(META_APP_ID='700000000000007', META_APP_SECRET=del_servidor):
            respuesta = self.mostrar(self.entrar(self.admin), 'app_secret')
        self.assertEqual(respuesta.json()['valor'], SECRETO)
        self.assertNotIn(del_servidor, respuesta.content.decode())

    def test_el_valor_mostrado_no_esta_en_una_region_aria_live(self):
        plantilla = (BASE / 'templates/seguridad/conexiones/_mostrar_secreto.html').read_text(encoding='utf-8')
        valor = plantilla.split('<div class="cx-secreto-valor"')[1].split('>')[0]
        self.assertNotIn('aria-live', valor)
        self.assertNotIn('role="status"', valor)
        self.assertIn('<span class="visually-hidden" role="status" aria-live="polite" data-cx-secreto-anuncio></span>',
                      plantilla)
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertIn("caja.querySelector('[data-cx-secreto-anuncio]').textContent = 'Secreto visible';", js)

    def test_mostrar_sin_csrf_es_403(self):
        respuesta = self.mostrar(self.entrar(self.admin, csrf=True))
        self.assertEqual(respuesta.status_code, 403)
        self.assertNotIn(SECRETO, respuesta.content.decode())

    def test_mostrar_un_campo_que_no_es_secreto_o_vacio_y_el_limite(self):
        cliente = self.entrar(self.admin)
        for campo in ('app_id', 'config_id', 'otro', ''):
            self.assertEqual(self.mostrar(cliente, campo).status_code, 400, campo)
        self.credencial.app_secrets_extra = ''
        self.credencial.save()
        self.assertEqual(self.mostrar(cliente, 'app_secrets_extra').json()['message'], 'No hay un valor guardado para mostrar.')
        with mock.patch('whatsapp.estado_compartido.incr', return_value=11):
            respuesta = self.mostrar(cliente)
        self.assertEqual(respuesta.status_code, 429)
        self.assertNotIn(SECRETO, respuesta.content.decode())

    def test_el_html_inicial_trae_el_boton_mostrar_pero_ningun_secreto(self):
        html = self.pagina()
        for secreto in (SECRETO, TOKEN, EXTRA, SECRETO[:-4], TOKEN[:-4]):
            self.assertNotIn(secreto, html)
        for campo, lugar in (('app_secret', 'lectura'), ('app_secret', 'edicion'), ('system_user_token', 'lectura'),
                             ('system_user_token', 'edicion'), ('app_secrets_extra', 'edicion')):
            self.assertIn(f'aria-controls="cx-secreto-{campo}-{lugar}"', html)
            caja = html.split(f'id="cx-secreto-{campo}-{lugar}"')[1].split('</div>')[0]
            self.assertIn('<code class="cx-valor" data-cx-secreto-texto></code>', caja)
            self.assertIn('hidden>', html.split(f'id="cx-secreto-{campo}-{lugar}"')[1][:80])
        self.assertIn('<button type="button" class="btn btn-secondary" data-cx-mostrar="app_secret" aria-expanded="false"', html)
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        for fragmento in ("action: 'mostrar_meta'", "textContent = respuesta.valor", 'segundos * 1000', 'ocultarSecreto(caja)',
                          'copiarSecreto(boton)'):
            self.assertIn(fragmento, js)
        self.assertNotIn('innerHTML = respuesta.valor', js)

    def meta_simulada(self, permisos, verificacion):
        llamadas = []

        class Respuesta:
            def __init__(self, cuerpo):
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        def get(url, **kwargs):
            llamadas.append((url, kwargs.get('params', {})))
            if url.endswith('/100000000000001/permissions'):
                return Respuesta({'data': [{'permission': p, 'status': s} for p, s in permisos.items()]})
            if url.endswith('/300000000000003'):
                return Respuesta(verificacion)
            raise AssertionError(f'Llamada no esperada: {url}')
        return mock.patch('requests.get', side_effect=get), llamadas

    def test_tech_provider_listo_para_encender(self):
        from seguridad.permisos_meta import estado_tech_provider
        parche, llamadas = self.meta_simulada({'whatsapp_business_management': 'live',
                                               'whatsapp_business_messaging': 'live'},
                                              {'id': '300000000000003', 'verification_status': 'verified'})
        with parche:
            resultado = estado_tech_provider()
        self.assertEqual((resultado['estado'], resultado['texto']), ('listo', 'Listo para encender.'))
        self.assertEqual([p['estado_texto'] for p in resultado['permisos']], ['Aprobado por Meta', 'Aprobado por Meta'])
        self.assertEqual(resultado['verificacion']['estado_texto'], 'Verificado')
        self.assertEqual(resultado['aviso'], '')
        self.assertEqual(sum(url.endswith('/permissions') for url, _p in llamadas), 1)
        self.assertEqual(llamadas[-1][1], {'fields': 'verification_status', 'access_token': TOKEN})

    def test_tech_provider_falta_y_aviso_si_esta_encendida(self):
        from seguridad.permisos_meta import ENCENDIDA_ANTES, estado_tech_provider
        self.credencial.es_tech_provider = True
        self.credencial.save()
        parche, _llamadas = self.meta_simulada({'whatsapp_business_management': 'unapproved',
                                                'whatsapp_business_messaging': 'live'},
                                               {'id': '300000000000003', 'verification_status': 'not_verified'})
        with parche:
            resultado = estado_tech_provider()
        self.assertEqual(resultado['estado'], 'falta')
        self.assertEqual(resultado['texto'],
                         'Todavía no: falta whatsapp_business_management aprobado y la verificación del negocio.')
        self.assertEqual(resultado['aviso'], ENCENDIDA_ANTES)
        self.assertEqual(ENCENDIDA_ANTES, 'Encendida antes de tiempo: tus clientes verán la ventana de Meta y les fallará.')

    def test_aviso_ambar_tambien_si_falta_la_verificacion_del_negocio(self):
        from seguridad.permisos_meta import ENCENDIDA_ANTES, estado_tech_provider
        self.credencial.es_tech_provider = True
        self.credencial.save()
        aprobados = {'whatsapp_business_management': 'live', 'whatsapp_business_messaging': 'live'}
        for verificacion, aviso in (('not_verified', ENCENDIDA_ANTES), ('pending', ENCENDIDA_ANTES), ('verified', '')):
            parche, _llamadas = self.meta_simulada(aprobados, {'id': '300000000000003', 'verification_status': verificacion})
            with parche:
                resultado = estado_tech_provider()
            self.assertEqual(resultado['aviso'], aviso, verificacion)
        self.credencial.es_tech_provider = False
        self.credencial.save()
        parche, _llamadas = self.meta_simulada(aprobados, {'id': '300000000000003', 'verification_status': 'not_verified'})
        with parche:
            self.assertEqual(estado_tech_provider()['aviso'], '')

    def test_tech_provider_no_se_pudo_comprobar_sin_el_texto_de_meta(self):
        from seguridad.permisos_meta import estado_tech_provider
        crudo = {'error': {'message': 'Unsupported get request. Object with ID 300000000000003 does not exist'}}
        parche, _llamadas = self.meta_simulada({'whatsapp_business_management': 'live',
                                                'whatsapp_business_messaging': 'live'}, crudo)
        with parche:
            resultado = estado_tech_provider()
            respuesta = self.entrar(self.admin).post('/seguridad/conexiones/', {'action': 'tech_provider_meta', 'red': 'meta'},
                                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual((resultado['estado'], resultado['texto']), ('sin_comprobar', 'No se pudo comprobar, revísalo en Meta.'))
        self.assertEqual(resultado['verificacion']['estado_texto'], 'No se pudo comprobar, revísalo en Meta')
        self.assertEqual(respuesta.status_code, 200)
        cuerpo = respuesta.content.decode()
        for prohibido in ('Unsupported', 'does not exist', TOKEN, SECRETO):
            self.assertNotIn(prohibido, cuerpo)
        self.assertEqual(respuesta.json()['message'], 'No se pudo comprobar, revísalo en Meta.')

    def test_tech_provider_sin_token_no_consulta_la_verificacion(self):
        from seguridad.permisos_meta import estado_tech_provider
        self.credencial.system_user_token = ''
        self.credencial.save()
        parche, llamadas = self.meta_simulada({'whatsapp_business_management': 'live',
                                               'whatsapp_business_messaging': 'live'}, {})
        with parche:
            resultado = estado_tech_provider()
        self.assertEqual(resultado['estado'], 'sin_comprobar')
        self.assertEqual(len(llamadas), 1)

    def test_tech_provider_solo_administrador_y_con_limite(self):
        parche, _llamadas = self.meta_simulada({}, {})
        with parche:
            respuesta = self.entrar(self.cliente, self.perfiles.CLIENTE).post(
                '/seguridad/conexiones/', {'action': 'tech_provider_meta', 'red': 'meta'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.status_code, 403)
        with mock.patch('whatsapp.estado_compartido.incr', return_value=6):
            respuesta = self.entrar(self.admin).post('/seguridad/conexiones/', {'action': 'tech_provider_meta', 'red': 'meta'},
                                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.status_code, 429)

    def test_enlaces_de_tech_provider_solo_con_ids_numericos(self):
        from seguridad.conexiones import enlaces_tech_provider
        self.assertEqual(enlaces_tech_provider('100000000000001', '300000000000003'), [
            {'texto': 'Ver permisos en Meta', 'url': 'https://developers.facebook.com/apps/100000000000001/app-review/permissions/'},
            {'texto': 'Ver verificación del negocio',
             'url': 'https://business.facebook.com/settings/security?business_id=300000000000003'},
            {'texto': 'Ver la app en Meta', 'url': 'https://developers.facebook.com/apps/100000000000001/dashboard/'}])
        self.assertEqual([e['texto'] for e in enlaces_tech_provider('abc123', '300000000000003')], ['Ver verificación del negocio'])
        self.assertEqual([e['texto'] for e in enlaces_tech_provider('100000000000001', '30000/../x')],
                         ['Ver permisos en Meta', 'Ver la app en Meta'])
        self.assertEqual(enlaces_tech_provider('', '"><script>'), [])

    def test_fila_tech_provider_en_lectura_con_boton_y_enlaces(self):
        fila = self.pagina().split('data-cx-dato="es_tech_provider"')[1].split('data-cx-dato=')[0]
        self.assertIn('<button type="button" class="btn btn-secondary" data-cx-tech-provider', fila)
        self.assertIn('Comprobar con Meta', fila)
        self.assertIn('href="https://developers.facebook.com/apps/100000000000001/app-review/permissions/" target="_blank" '
                      'rel="noopener noreferrer"', fila)
        self.assertIn('business_id=300000000000003', fila)
        self.assertIn('Apagada', fila)
        self.assertIn('data-cx-tech-resultado role="status"', fila)
        self.credencial.app_id = 'app-no-numerica'
        self.credencial.business_id = 'bm-no-numerico'
        self.credencial.save()
        fila = self.pagina().split('data-cx-dato="es_tech_provider"')[1].split('data-cx-dato=')[0]
        self.assertNotIn('target="_blank"', fila)
        self.assertIn('Comprobar con Meta', fila)
        js = (BASE / 'static/js/seguridad/conexiones.js').read_text(encoding='utf-8')
        self.assertIn("action: 'tech_provider_meta'", js)
        pintado = js.split('function pintarTech')[1].split('function modoMeta')[0]
        self.assertNotIn('innerHTML', pintado)
        self.assertIn('textContent', pintado)

    def guardar_con_paginas(self, cliente, **datos):
        base = {'config_paginas': '500000000000005', 'config_anuncios': '600000000000006'}
        base.update(datos)
        return self.guardar(cliente, **base)

    def test_vaciar_solo_el_config_de_paginas_o_de_anuncios_se_guarda(self):
        cliente = self.entrar(self.admin)
        self.assertEqual(self.guardar_con_paginas(cliente).json()['message'], 'Credenciales de Meta guardadas.')
        self.assertEqual(cx.configs_login_meta(), {'config_paginas': '500000000000005', 'config_anuncios': '600000000000006'})
        with mock.patch('seguridad.view_conexiones.log') as log:
            respuesta = self.guardar_con_paginas(cliente, config_paginas='')
        self.assertEqual(respuesta.json()['message'], 'Credenciales de Meta guardadas.')
        self.assertEqual(cx.configs_login_meta()['config_paginas'], '')
        self.assertIn('campos: config_paginas)', log.call_args[0][0])
        respuesta = self.guardar_con_paginas(cliente, config_paginas='', config_anuncios='')
        self.assertEqual(respuesta.json()['message'], 'Credenciales de Meta guardadas.')
        self.assertEqual(cx.configs_login_meta(), {'config_paginas': '', 'config_anuncios': ''})

    def test_el_mismo_valor_no_cuenta_como_cambio_ni_se_audita(self):
        cliente = self.entrar(self.admin)
        self.guardar_con_paginas(cliente)
        with mock.patch('seguridad.view_conexiones.log') as log:
            respuesta = self.guardar_con_paginas(cliente, app_secret=SECRETO)
        self.assertEqual(respuesta.json()['message'], 'No había cambios que guardar.')
        log.assert_not_called()

    def test_quitar_y_pegar_un_token_nuevo_a_la_vez_es_un_error(self):
        respuesta = self.guardar(self.entrar(self.admin), quitar_system_user_token='on', system_user_token=TOKEN_NUEVO)
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()['campos']['system_user_token'], 'Pega uno nuevo o marca "Quitar", no las dos cosas.')
        self.assertNotIn(TOKEN_NUEVO, respuesta.content.decode())
        self.assertEqual(self.releer().system_user_token, TOKEN)

    def test_botones_de_38_px_y_secretos_sin_parsley(self):
        from seguridad.forms import CredencialMetaAppForm
        form = CredencialMetaAppForm(instance=self.credencial, auto_id='cx-meta-%s')
        for campo in CredencialMetaAppForm.SECRETOS:
            html = str(form[campo])
            self.assertNotIn('data-parsley-required', html, campo)
            self.assertNotIn('obligatorio', html, campo)
            self.assertNotIn('*', str(form[campo].label), campo)
        red = (BASE / 'templates/seguridad/conexiones/_red.html').read_text(encoding='utf-8')
        for boton in ('<button type="button" class="btn btn-primary" data-cx-meta-editar',
                      '<button type="submit" class="btn btn-primary"><i class="fa fa-save me-1" aria-hidden="true"></i><span data-cx-rotulo>Guardar credenciales',
                      '<button type="button" class="btn btn-secondary" data-cx-meta-consulta="validar_meta"',
                      '<button type="button" class="btn btn-secondary" data-cx-meta-consulta="detectar_meta"',
                      '<button type="button" class="btn btn-secondary" data-cx-meta-cancelar'):
            self.assertIn(boton, red)
        self.assertFalse((BASE / 'static/stylenew/credencial_meta.css').exists())

    def test_las_pistas_de_detectar_son_texto_plano_sin_voseo(self):
        from meta import autodetect

        class Respuesta:
            def __init__(self, codigo, cuerpo):
                self.status_code, self._cuerpo = codigo, cuerpo

            def json(self):
                return self._cuerpo

        def graph(url, **_kwargs):
            return Respuesta(200, {'id': '100000000000001', 'name': 'Ejemplo'}) if url.endswith('/100000000000001') \
                else Respuesta(400, {})
        with mock.patch('meta.autodetect.requests.get', side_effect=graph):
            resultado = autodetect.auto_detectar_meta('100000000000001', SECRETO)
        pistas = resultado['detectado']['pistas']
        self.assertGreaterEqual(len(pistas), 6)
        texto = ' '.join(pistas)
        self.assertNotRegex(texto, r'</?[a-z]|&lt;|&gt;')
        self.assertNotRegex(texto.lower(), r'\b(generalo|pegalo|sacalo|cargalo|copialo)\b')
        self.assertNotIn('hint', resultado['detectado'])
        fuente = (BASE / 'meta/autodetect.py').read_text(encoding='utf-8')
        self.assertNotRegex(fuente, r'Generalo|pegalo|Sacalo|<b>|<br>')
        with mock.patch('meta.autodetect.auto_detectar_meta', return_value=resultado):
            respuesta = self.entrar(self.admin).post('/seguridad/conexiones/', {'action': 'detectar_meta', 'red': 'meta'},
                                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.json()['pistas'], pistas)
        self.assertNotIn(SECRETO, respuesta.content.decode())

    def test_validar_y_detectar_sin_guardar_y_sin_devolver_secretos(self):
        cliente = self.entrar(self.admin)
        checks = [{'label': 'App ID + Secret', 'ok': True, 'detalle': 'App: Ejemplo', 'severidad': 'ok'},
                  {'label': 'Business Manager ID', 'ok': False, 'detalle': 'No verificable', 'severidad': 'warning'}]
        with mock.patch('meta.validacion.validar_credenciales', return_value=checks) as validar:
            respuesta = cliente.post('/seguridad/conexiones/', {'action': 'validar_meta', 'red': 'meta', 'app_secret': ''},
                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(validar.call_args[0][:2], ('100000000000001', SECRETO))
        self.assertEqual(respuesta.json()['message'], '1 de 2 verificaciones correctas.')
        detectado = {'error': False, 'detectado': {'business_id': '300000000000009', 'app_name': 'Ejemplo',
                                                   'config_options': [], 'pistas': []}}
        with mock.patch('meta.autodetect.auto_detectar_meta', return_value=detectado):
            respuesta = cliente.post('/seguridad/conexiones/', {'action': 'detectar_meta', 'red': 'meta'},
                                     HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(respuesta.json()['campos'], {'business_id': '300000000000009'})
        for secreto in (SECRETO, TOKEN):
            self.assertNotIn(secreto, respuesta.content.decode())
        self.assertEqual(self.releer().business_id, '300000000000003')

    def test_enlaces_y_mensajes_apuntan_a_la_pestana_sin_voseo(self):
        textos = {'whatsapp/meta_oauth_view.py': 'Regístralas en Conexiones de la plataforma › Meta › Credenciales',
                  'whatsapp/meta_diagnostico_view.py': 'Cárgalos en Conexiones de la plataforma › Meta › Credenciales',
                  'whatsapp/templates/whatsapp/docs/conectar_whatsapp_business.html': URL_PESTANA.replace('&', '&amp;')}
        for ruta, texto in textos.items():
            self.assertIn(texto, (BASE / ruta).read_text(encoding='utf-8'), ruta)
        for ruta in ('whatsapp/meta_oauth_view.py', 'whatsapp/meta_diagnostico_view.py', 'whatsapp/view_centro.py',
                     'whatsapp/diagnostico_social.py', 'whatsapp/templates/whatsapp/sesiones/tablero.html',
                     'whatsapp/templates/whatsapp/docs/conectar_whatsapp_business.html', 'seguridad/conexiones.py',
                     'seguridad/puesta_en_marcha.py', 'seguridad/permisos_meta.py', 'seguridad/funciones_inicio.py'):
            texto = (BASE / ruta).read_text(encoding='utf-8')
            self.assertNotIn("'/seguridad/credencial-meta/'", texto, ruta)
            self.assertNotIn('href="/seguridad/credencial-meta/"', texto, ruta)
            self.assertNotRegex(texto, r'Registralas|Cargalos|pegala ', ruta)
        from seguridad import etapas
        self.assertIn('/seguridad/credencial-meta/', etapas.ENTRADAS_OCULTAS)
