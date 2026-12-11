"""Pruebas del lote integrar_permisos_red: llaves de red integradas (regla B1 de `whatsapp/bandeja.py`), URLs por red
de antes que solo redirigen, formularios de YouTube y LinkedIn bajo su llave, editor de roles con la pestaña de redes y
`scripts/integrar_permisos_red.py`. Base y estado en memoria (nunca la base ni el Redis reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_integrar_permisos_red
"""
import contextlib
import io
import json
import os
import sys
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.http import HttpResponse  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402

from whatsapp import bandeja, estado_compartido  # noqa: E402
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

ROLES_HOY = {
    '/facebook/comentarios/': ('Administrador', 'Cliente'),
    '/facebook/contactos/': ('Administrador',),
    '/facebook/conversaciones-finalizadas/': ('Administrador', 'Cliente'),
    '/facebook/conversaciones/': ('Administrador', 'Cliente'),
    '/facebook/publicaciones/': ('Administrador', 'Cliente'),
    '/facebook/reglas-comentarios/': ('Administrador',),
    '/instagram/comentarios/': ('Administrador', 'Cliente'),
    '/instagram/contactos/': ('Administrador',),
    '/instagram/conversaciones-finalizadas/': ('Administrador', 'Cliente'),
    '/instagram/conversaciones-pendiente-reconexion/': ('Administrador', 'Cliente'),
    '/instagram/conversaciones/': ('Administrador', 'Cliente'),
    '/instagram/publicaciones/': ('Administrador', 'Cliente'),
    '/instagram/reglas-comentarios/': ('Administrador',),
    '/linkedin/comentarios/': ('Administrador', 'Cliente'),
    '/linkedin/publicaciones/': ('Administrador', 'Cliente'),
    '/seguridad/credencial-meta/': ('Administrador',),
    '/tiktok/comentarios/': ('Administrador', 'Cliente'),
    '/tiktok/contactos/': ('Administrador',),
    '/tiktok/conversaciones-finalizadas/': ('Administrador', 'Cliente'),
    '/tiktok/conversaciones/': ('Administrador', 'Cliente'),
    '/tiktok/publicaciones/': ('Administrador', 'Cliente'),
    '/whatsapp/contacto/': ('Administrador',),
    '/whatsapp/conversaciones-caducadas/': ('Administrador', 'Cliente'),
    '/whatsapp/conversaciones-finalizadas/': ('Administrador', 'Asesores', 'Cliente'),
    '/whatsapp/conversaciones-pendiente-reconexion/': ('Administrador', 'Cliente'),
    '/whatsapp/conversaciones/': ('Administrador', 'Asesores', 'Cliente'),
    '/youtube/comentarios/': ('Administrador', 'Cliente'),
    '/youtube/publicaciones/': ('Administrador', 'Cliente'),
}
RAICES_HOY = {'/conversaciones/': ('Administrador', 'Asesores', 'Cliente'), '/comentarios/': ('Administrador', 'Cliente'),
              '/publicaciones/': ('Administrador', 'Cliente'), '/respuestas-automaticas/': ('Administrador',),
              '/contactos/': ('Administrador',)}
CONTACTOS = ('/whatsapp/contacto/', '/instagram/contactos/', '/facebook/contactos/', '/tiktok/contactos/')


class CatalogoTest(SimpleTestCase):
    def test_cada_url_de_antes_tiene_su_llave_integrada(self):
        llaves = bandeja.llaves_de_red()
        anteriores = {anterior: llave for llave, anterior in llaves.items()}
        integrables = set(ROLES_HOY) - set(CONTACTOS) - {'/seguridad/credencial-meta/'}
        self.assertEqual(set(anteriores), integrables)
        self.assertEqual(anteriores['/whatsapp/conversaciones-caducadas/'], '/conversaciones/whatsapp/caducadas/')
        self.assertEqual(anteriores['/instagram/conversaciones-pendiente-reconexion/'], '/conversaciones/instagram/por-reconectar/')
        self.assertEqual(anteriores['/tiktok/conversaciones-finalizadas/'], '/conversaciones/tiktok/cerradas/')
        self.assertEqual(anteriores['/linkedin/comentarios/'], '/comentarios/linkedin/')
        self.assertEqual(anteriores['/youtube/publicaciones/'], '/publicaciones/youtube/')
        self.assertEqual(anteriores['/facebook/reglas-comentarios/'], '/respuestas-automaticas/facebook/')
        self.assertTrue(all(bandeja.es_llave_de_red(llave) for llave in llaves))

    def test_la_entrada_del_menu_no_concede_ninguna_red(self):
        raices = tuple(RAICES_HOY)
        for llave in bandeja.llaves_de_red():
            self.assertFalse(bandeja.puede_abrir(raices, llave), llave)
            self.assertTrue(bandeja.puede_abrir(raices + (llave,), llave), llave)
        self.assertTrue(bandeja.puede_abrir(raices, '/conversaciones/'))
        self.assertTrue(bandeja.puede_abrir(('/publicaciones/youtube/',), '/publicaciones/youtube/nueva/'))
        self.assertTrue(bandeja.puede_abrir(('/publicaciones/',), '/publicaciones/todas/reels/'))
        self.assertFalse(bandeja.puede_abrir(('/publicaciones/',), '/publicaciones/linkedin/nueva/'))

    def test_equivalencias_en_los_dos_sentidos(self):
        rutas = bandeja.con_equivalentes(['/Conversaciones/', '/instagram/conversaciones/', '/publicaciones/youtube/'])
        self.assertIn('/conversaciones/instagram/abiertas/', rutas)
        self.assertIn('/youtube/publicaciones/', rutas)
        self.assertNotIn('/conversaciones/whatsapp/abiertas/', rutas)
        self.assertEqual(rutas[0], '/conversaciones/')

    def test_las_llaves_no_son_el_modulo_de_la_miga(self):
        from seguridad import migas
        modulos = [{'id': 1, 'url': '/conversaciones/', 'nombre': 'Conversaciones'},
                   {'id': 2, 'url': '/conversaciones/instagram/abiertas/', 'nombre': 'Conversaciones · Instagram · Abiertas'}]
        self.assertEqual(migas.modulo_mas_especifico('/conversaciones/instagram/abiertas/', modulos)['id'], 1)


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        estado = EstadoEnMemoria()
        for nombre in ('get', 'set', 'add', 'delete', 'incr', 'delete_many'):
            if hasattr(estado, nombre) and hasattr(estado_compartido, nombre):
                parche = mock.patch.object(estado_compartido, nombre, getattr(estado, nombre))
                parche.start()
                self.addCleanup(parche.stop)

    def modulo(self, url, nombre=None, status=True):
        from seguridad.models import Modulo
        return Modulo.objects.create(url=url, nombre=nombre or url, orden=0, status=status)

    def rol(self, nombre, *modulos):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo
        rol, _ = GroupModulo.objects.get_or_create(group=Group.objects.get_or_create(name=nombre)[0])
        rol.modulos.add(*modulos)
        return rol

    def usuario(self, nombre, rol=None, superusuario=False):
        from autenticacion.models import Usuario
        usuario = Usuario.objects.create_user(username=nombre, password='x', is_staff=True, is_superuser=superusuario,
                                              bienvenida_vista=True)
        if rol is not None:
            usuario.groups.add(rol.group)
        return usuario

    def cliente(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente


class RedireccionesTest(ConBase):
    def setUp(self):
        super().setUp()
        self.web = self.cliente(self.usuario('alguien'))

    def destino(self, ruta, metodo='get', **datos):
        respuesta = getattr(self.web, metodo)(ruta, datos)
        self.assertEqual(respuesta.status_code, 302, ruta)
        return respuesta['Location']

    def test_conversaciones_y_comentarios_redirigen_a_su_llave_con_la_consulta(self):
        for llave, anterior in bandeja.llaves_de_red().items():
            if llave.startswith(('/conversaciones/', '/comentarios/')):
                self.assertEqual(self.destino(anterior), llave)
        self.assertEqual(self.destino('/instagram/conversaciones/', conv='abc', sesion='x1'),
                         '/conversaciones/instagram/abiertas/?conv=abc&sesion=x1')
        self.assertEqual(self.destino('/whatsapp/conversaciones-caducadas/', 'post', action='send'),
                         '/conversaciones/whatsapp/caducadas/')

    def test_publicaciones_redirigen_con_la_cuenta_validada(self):
        self.assertEqual(self.destino('/instagram/publicaciones/', cuenta='12'), '/publicaciones/instagram/?cuenta=12')
        self.assertEqual(self.destino('/facebook/publicaciones/', cuenta='<x>'), '/publicaciones/facebook/')
        self.assertEqual(self.destino('/tiktok/publicaciones/', cuenta='7'), '/publicaciones/tiktok/?cuenta=7')
        self.assertEqual(self.destino('/youtube/publicaciones/', cuenta='5'), '/publicaciones/youtube/nueva/?cuenta=5')
        self.assertEqual(self.destino('/linkedin/publicaciones/'), '/publicaciones/linkedin/nueva/')
        self.assertEqual(self.destino('/instagram/publicaciones/', 'post', action='publicar_post'), '/publicaciones/instagram/')

    def test_reglas_y_su_llave_llevan_a_respuestas_automaticas(self):
        self.assertEqual(self.destino('/facebook/reglas-comentarios/'), '/respuestas-automaticas/?red=facebook')
        self.assertEqual(self.destino('/instagram/reglas-comentarios/', 'post', action='crear'),
                         '/respuestas-automaticas/?red=instagram')
        self.assertEqual(self.destino('/respuestas-automaticas/instagram/', asistente='1'),
                         '/respuestas-automaticas/?red=instagram&asistente=1')

    def test_sin_sesion_las_redirecciones_con_login_piden_entrar(self):
        respuesta = Client().get('/instagram/publicaciones/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertNotIn('/publicaciones/instagram/', respuesta['Location'])


class LlaveEnPantallasTest(ConBase):
    """Un rol con la llave ve la red; con solo la entrada del menú, «Sin acceso»."""

    def setUp(self):
        super().setUp()
        from whatsapp.models import SesionWhatsApp
        self.raices = [self.modulo(url) for url in RAICES_HOY]
        self.con = self.usuario('con_llave', self.rol('Con llave', *self.raices, *[self.modulo(llave) for llave in (
            '/conversaciones/instagram/abiertas/', '/comentarios/instagram/', '/publicaciones/instagram/',
            '/publicaciones/youtube/')]))
        self.sin = self.usuario('sin_llave', self.rol('Sin llave', *self.raices))
        for usuario in (self.con, self.sin):
            SesionWhatsApp.objects.create(nombre=f'IG {usuario.username}', session_id=f'ig-{usuario.pk}',
                                          proveedor='instagram', usuario=usuario)
        self.llamadas = []

        def stub(nombre):
            def vista(request, *args, **kwargs):
                self.llamadas.append((nombre, request.path))
                return HttpResponse(f'VISTA {nombre}')
            return vista
        from whatsapp import view_bandeja, view_publicaciones_unificadas
        from youtube import views as youtube
        for modulo, nombre in ((view_bandeja, 'conversacionesSinGuardia'), (view_bandeja, 'comentariosSinGuardia'),
                               (view_publicaciones_unificadas, '_render'), (youtube, '_formulario')):
            parche = mock.patch.object(modulo, nombre, stub(nombre))
            parche.start()
            self.addCleanup(parche.stop)

    def test_conversaciones(self):
        respuesta = self.cliente(self.con).get('/conversaciones/instagram/abiertas/')
        self.assertEqual((respuesta.status_code, respuesta.content), (200, b'VISTA conversacionesSinGuardia'))
        respuesta = self.cliente(self.sin).get('/conversaciones/instagram/abiertas/')
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('Esta sección no está en tu perfil', respuesta.content.decode())
        self.assertNotIn(('conversacionesSinGuardia', '/conversaciones/instagram/abiertas/'), self.llamadas[1:])

    def test_comentarios(self):
        respuesta = self.cliente(self.con).get('/comentarios/instagram/')
        self.assertEqual((respuesta.status_code, respuesta.content), (200, b'VISTA comentariosSinGuardia'))
        respuesta = self.cliente(self.sin).get('/comentarios/instagram/', follow=True)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(len(self.llamadas), 1)

    def test_publicaciones_y_formulario_de_youtube(self):
        respuesta = self.cliente(self.con).get('/publicaciones/instagram/')
        self.assertEqual((respuesta.status_code, respuesta.content), (200, b'VISTA _render'))
        self.assertEqual(self.cliente(self.con).get('/publicaciones/youtube/nueva/').content, b'VISTA _formulario')
        with mock.patch('whatsapp.view_publicaciones_unificadas._render_vacio',
                        lambda request, sin_permiso=False, **_: HttpResponse(f'VACIO {sin_permiso}')):
            respuesta = self.cliente(self.sin).get('/publicaciones/instagram/', follow=True)
        self.assertEqual(respuesta.content, b'VACIO True')
        self.assertEqual(self.cliente(self.sin).get('/publicaciones/youtube/nueva/').status_code, 403)
        self.assertEqual([nombre for nombre, _ in self.llamadas], ['_render', '_formulario'])

    def test_con_la_url_de_antes_el_rol_sigue_viendo_la_red_hasta_correr_el_script(self):
        anterior = self.usuario('anterior', self.rol('Anterior', *self.raices, self.modulo('/instagram/conversaciones/')))
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.create(nombre='IG ant', session_id='ig-ant', proveedor='instagram', usuario=anterior)
        respuesta = self.cliente(anterior).get('/conversaciones/instagram/abiertas/')
        self.assertEqual(respuesta.content, b'VISTA conversacionesSinGuardia')
        sin_entrada = self.usuario('sin_entrada', self.rol('Sin entrada', self.modulo('/instagram/comentarios/')))
        SesionWhatsApp.objects.create(nombre='IG sin', session_id='ig-sin', proveedor='instagram', usuario=sin_entrada)
        self.assertEqual(self.cliente(sin_entrada).get('/comentarios/instagram/').content, b'VISTA comentariosSinGuardia')


class EditorDeRolesTest(ConBase):
    def setUp(self):
        super().setUp()
        from seguridad.models import ModuloGrupo
        from autenticacion.models import PerfilAdministrativo
        self.en_menu = self.modulo('/prueba/panel/', 'Panel')
        ModuloGrupo.objects.create(nombre='Sección', icono='fa fa-home', prioridad=1).modulos.add(self.en_menu)
        self.llave = self.modulo('/conversaciones/instagram/abiertas/', 'Conversaciones · Instagram · Abiertas')
        self.otra_llave = self.modulo('/comentarios/youtube/', 'Comentarios · YouTube')
        self.suelta = self.modulo('/prueba/suelta/', 'Pantalla suelta')
        self.inactiva = self.modulo('/prueba/inactiva/', 'Inactiva', status=False)
        self.rol_editado = self.rol('Editado', self.en_menu, self.llave, self.suelta, self.inactiva)
        admin = self.usuario('admin', superusuario=True)
        PerfilAdministrativo.objects.create(usuario=admin)
        self.web = self.cliente(admin)
        from seguridad.perfiles import ADMINISTRATIVO, CLAVE_SESION
        sesion = self.web.session
        sesion[CLAVE_SESION] = ADMINISTRATIVO
        sesion.save()
        self.ruta = f'/seguridad/grupo/urls/{self.rol_editado.pk}/editado/'

    def asignados(self):
        return set(self.rol_editado.modulos.values_list('pk', flat=True))

    def guardar(self, marcados, pintados):
        respuesta = self.web.post(self.ruta, {'action': 'change', 'pk': self.rol_editado.pk, 'group': self.rol_editado.group_id,
                                              'modulos': [m.pk for m in marcados], 'pintados': [m.pk for m in pintados]})
        self.assertFalse(respuesta.json()[0]['error'], respuesta.content)

    def test_pinta_las_pestanas_de_redes_y_de_otras_pantallas(self):
        html = self.web.get(self.ruta, {'action': 'change'}).content.decode()
        self.assertIn('Redes que ve este rol', html)
        self.assertIn('Otras pantallas sin sección', html)
        self.assertIn(f'name="pintados" value="{self.llave.pk}"', html)
        self.assertIn(f'name="pintados" value="{self.suelta.pk}"', html)
        self.assertNotIn(f'value="{self.inactiva.pk}"', html)
        self.assertIn('/static/css/seguridad/grupourls.css?v1.2', html)

    def test_buscador_filtra_las_tres_pestanas_sin_enviarse(self):
        import re
        html = self.web.get(self.ruta, {'action': 'change'}).content.decode()
        buscador = re.search(r'<input type="search"[^>]*id="gruBuscar"[^>]*>', html)
        self.assertIsNotNone(buscador)
        self.assertNotIn('name=', buscador.group(0))
        for panel in ('gru-menu', 'gru-redes', 'gru-otras'):
            self.assertIn(f'gru-cuenta d-none" data-panel="{panel}"', html)
        self.assertEqual(html.count('gru-item">'), html.count('name="modulos"') + html.count('· sin módulo'))

    def test_las_acciones_masivas_solo_tocan_la_pestana_menu(self):
        html = self.web.get(self.ruta, {'action': 'change'}).content.decode()
        self.assertIn(f'class="form-check-input module-checkbox group-1"', html)
        self.assertIn(f'class="form-check-input gru-casilla" name="modulos" value="{self.llave.pk}"', html)
        self.assertIn(f'class="form-check-input gru-casilla" name="modulos" value="{self.suelta.pk}"', html)
        for selector in ('$(".module-checkbox', '$(".select-group', '$("form input[type=checkbox]")'):
            self.assertNotIn(selector, html)
        for selector in ('$("#gru-menu .module-checkbox")', '$("#gru-menu .module-checkbox:checked")',
                         '$("#gru-menu .select-group")', '$("#gru-menu input[type=checkbox]")'):
            self.assertIn(selector, html)

    def test_guardar_sin_tocar_nada_deja_los_mismos_modulos(self):
        antes = self.asignados()
        self.guardar([self.en_menu, self.llave, self.suelta], [self.llave, self.otra_llave, self.suelta])
        self.assertEqual(self.asignados(), antes)

    def test_quitar_y_dar_redes_desde_la_pestana(self):
        self.guardar([self.en_menu, self.otra_llave, self.suelta], [self.llave, self.otra_llave, self.suelta])
        self.assertEqual(self.asignados(), {self.en_menu.pk, self.otra_llave.pk, self.suelta.pk, self.inactiva.pk})

    def test_un_formulario_sin_pintados_conserva_lo_que_no_mostro(self):
        self.guardar([], [])
        self.assertEqual(self.asignados(), {self.llave.pk, self.suelta.pk, self.inactiva.pk})


class ScriptTest(ConBase):
    def setUp(self):
        super().setUp()
        from scripts import integrar_permisos_red as script
        self.script = script
        self.roles = {}
        for nombre in ('Administrador', 'Asesores', 'Staff', 'Cliente'):
            self.roles[nombre] = self.rol(nombre)
        for url, roles in list(ROLES_HOY.items()) + list(RAICES_HOY.items()):
            modulo = self.modulo(url)
            for nombre in roles:
                self.roles[nombre].modulos.add(modulo)
        self.modulo('/instagram/publicaciones/', 'Duplicado inactivo', status=False)
        self.respaldos = tempfile.mkdtemp()

    def foto(self):
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return (sorted(Modulo.objects.values_list('id', 'url', 'status')),
                sorted(GroupModulo.modulos.through.objects.values_list('groupmodulo_id', 'modulo_id')),
                sorted(ModuloGrupo.modulos.through.objects.values_list('modulogrupo_id', 'modulo_id')))

    def correr(self, *argumentos):
        salida = io.StringIO()
        with mock.patch.object(sys, 'argv', ['integrar_permisos_red.py', *argumentos]), \
                mock.patch.object(self.script, 'preparar_django', lambda: None), \
                mock.patch.object(self.script, 'DIRECTORIO_RESPALDO', self.respaldos), \
                contextlib.redirect_stdout(salida):
            self.script.main()
        return salida.getvalue()

    def roles_de(self, url):
        from seguridad.models import GroupModulo
        return tuple(sorted(GroupModulo.objects.filter(modulos__url=url, modulos__status=True)
                            .values_list('group__name', flat=True).distinct()))

    def test_vista_previa_no_escribe(self):
        antes = self.foto()
        salida = self.correr()
        self.assertIn('Modo vista previa', salida)
        self.assertIn('/whatsapp/conversaciones/ -> /conversaciones/whatsapp/abiertas/', salida)
        self.assertEqual(self.foto(), antes)
        self.assertEqual(os.listdir(self.respaldos), [])

    def test_aplicar_reproduce_los_roles_de_la_tabla_y_es_idempotente(self):
        from seguridad.models import Modulo
        salida = self.correr('--aplicar')
        self.assertIn('APLICADO', salida)
        for llave, anterior in bandeja.llaves_de_red().items():
            self.assertEqual(self.roles_de(llave), tuple(sorted(ROLES_HOY[anterior])), llave)
            self.assertFalse(Modulo.objects.filter(url=anterior).exists(), anterior)
        self.assertEqual(Modulo.objects.get(url='/conversaciones/instagram/por-reconectar/').nombre,
                         'Conversaciones · Instagram · Por reconectar')
        self.assertFalse(Modulo.objects.filter(url='/seguridad/credencial-meta/').exists())
        for url in CONTACTOS:
            self.assertEqual(self.roles_de(url), ROLES_HOY[url])
        for url, roles in RAICES_HOY.items():
            self.assertEqual(self.roles_de(url), tuple(sorted(roles)))
        archivos = os.listdir(self.respaldos)
        self.assertEqual(len(archivos), 1)
        with open(os.path.join(self.respaldos, archivos[0]), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertTrue(respaldo['aplicado'])
        self.assertIn('/whatsapp/conversaciones/', {m['url'] for m in respaldo['modulos']})
        despues = self.foto()
        self.assertIn('Nada que hacer', self.correr('--aplicar'))
        self.assertEqual(self.foto(), despues)
        self.assertEqual(len(os.listdir(self.respaldos)), 1)

    def test_revertir_deja_todo_como_estaba_y_es_idempotente(self):
        from seguridad.models import ModuloGrupo
        seccion = ModuloGrupo.objects.create(nombre='Antigua', icono='fa fa-home', prioridad=9, status=False)
        from seguridad.models import Modulo
        seccion.modulos.add(*Modulo.objects.filter(url__in=('/instagram/comentarios/', '/whatsapp/conversaciones/')))
        llave_previa = self.modulo('/comentarios/youtube/', 'Comentarios · YouTube', status=False)
        antes = self.foto()
        self.correr('--aplicar')
        self.assertNotEqual(self.foto(), antes)
        respaldo = os.path.join(self.respaldos, os.listdir(self.respaldos)[0])
        self.assertIn('REVERTIDO', self.correr('--revertir', respaldo))
        self.assertEqual(self.foto(), antes)
        self.assertFalse(Modulo.objects.get(pk=llave_previa.pk).status)
        self.assertIn('Nada que revertir', self.correr('--revertir', respaldo))
        self.assertEqual(self.foto(), antes)
        self.correr('--aplicar')
        self.assertEqual(len(os.listdir(self.respaldos)), 2)
        self.assertIn('Aviso: este no es el último respaldo aplicado', self.correr('--revertir', respaldo))


class ScriptsObsoletosTest(SimpleTestCase):
    def test_los_scripts_del_menu_de_antes_se_niegan_a_correr(self):
        import runpy
        for nombre in ('agregar_menu_linkedin_youtube', 'unificar_menu_bandeja', 'unificar_menu_publicaciones',
                       'unificar_menu_respuestas_automaticas'):
            ruta = os.path.join(RAIZ, 'scripts', f'{nombre}.py')
            with mock.patch.object(sys, 'argv', [ruta, '--aplicar']), self.assertRaises(SystemExit) as salida:
                runpy.run_path(ruta, run_name='__main__')
            self.assertIn('OBSOLETO', str(salida.exception.code), nombre)


LISTA_BLANCA_CLIENTE_ANTES = (
    '/tiktok/publicaciones/',
    '/whatsapp/conversaciones/', '/instagram/conversaciones/', '/facebook/conversaciones/', '/tiktok/conversaciones/',
    '/whatsapp/conversaciones-finalizadas/', '/instagram/conversaciones-finalizadas/',
    '/facebook/conversaciones-finalizadas/', '/tiktok/conversaciones-finalizadas/',
    '/whatsapp/conversaciones-caducadas/',
    '/whatsapp/conversaciones-pendiente-reconexion/', '/instagram/conversaciones-pendiente-reconexion/',
    '/instagram/comentarios/', '/facebook/comentarios/', '/tiktok/comentarios/', '/youtube/comentarios/',
    '/linkedin/comentarios/',
    '/instagram/publicaciones/', '/facebook/publicaciones/', '/youtube/publicaciones/', '/linkedin/publicaciones/',
)


class ListasQueSiembranTest(SimpleTestCase):
    """`seed_modulos` y `scripts/crear_grupo_cliente.py` siembran y asignan las llaves integradas, nunca las URLs por red
    de antes, y el rol Cliente recibe exactamente las redes y estados que antes le daban esas URLs."""

    def test_seed_siembra_las_llaves_y_ninguna_url_de_antes(self):
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        anteriores = set(bandeja.llaves_de_red().values())
        sembradas = {url for url, _n, _o in FUERA_DEL_MENU} | {m[0] for s in SECCIONES for m in s['modulos']}
        self.assertFalse(sembradas & anteriores)
        self.assertTrue(set(bandeja.llaves_de_red()) <= sembradas)
        nombres = {url: nombre for url, nombre, _o in FUERA_DEL_MENU}
        self.assertEqual(nombres['/conversaciones/whatsapp/por-reconectar/'], 'Conversaciones · WhatsApp · Por reconectar')
        self.assertEqual(nombres['/respuestas-automaticas/facebook/'], 'Respuestas automáticas · Facebook')

    def test_la_lista_blanca_del_cliente_es_la_de_antes_con_sus_llaves(self):
        from scripts import crear_grupo_cliente
        anteriores = set(bandeja.llaves_de_red().values())
        lista = set(crear_grupo_cliente.PANTALLAS_SEGURAS_CLIENTE)
        self.assertFalse(lista & anteriores)
        equivalentes = {bandeja.ruta_unificada(url) for url in LISTA_BLANCA_CLIENTE_ANTES}
        self.assertEqual({url for url in lista if bandeja.es_llave_de_red(url)}, equivalentes)


class RolClienteCreadoTest(ConBase):
    def test_el_rol_cliente_recibe_las_llaves_integradas(self):
        from scripts import crear_grupo_cliente as script
        from seguridad.models import GroupModulo
        for url in script.PANTALLAS_SEGURAS_CLIENTE:
            self.modulo(url)
        self.usuario('cliente_nuevo')
        salida = io.StringIO()
        with mock.patch.object(script, 'preparar_django'), mock.patch.object(script, 'DIRECTORIO_RESPALDO', tempfile.mkdtemp()), \
                contextlib.redirect_stdout(salida):
            self.assertEqual(script.main(['--usuario', 'cliente_nuevo', '--aplicar']), 0)
        rol = GroupModulo.objects.get(group__name=script.NOMBRE_GRUPO)
        rutas = tuple(rol.modulos.values_list('url', flat=True))
        for url in LISTA_BLANCA_CLIENTE_ANTES:
            self.assertTrue(bandeja.puede_abrir(rutas, bandeja.ruta_unificada(url)), url)
            self.assertNotIn(url, rutas)
        self.assertFalse(bandeja.puede_abrir(rutas, '/conversaciones/instagram/caducadas/'))
        self.assertTrue(bandeja.puede_abrir(rutas, '/publicaciones/tiktok/'))
