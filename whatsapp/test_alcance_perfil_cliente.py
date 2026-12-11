"""Alcance por perfil: en el perfil Normal el superusuario ve solo lo de su usuario (cuentas de las que es dueño o
miembro activo y lo que cuelga de ellas); en el perfil Administrador, todo (`permisos_sesion.ve_todo`).

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_alcance_perfil_cliente
"""
import os
from datetime import datetime, timedelta

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.contrib.auth import SESSION_KEY  # noqa: E402
from django.contrib.sessions.middleware import SessionMiddleware  # noqa: E402
from django.test import Client, RequestFactory, TestCase  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core import custom_middleware  # noqa: E402
from seguridad.perfiles import ADMINISTRATIVO, CLAVE_SESION, CLIENTE  # noqa: E402
from whatsapp import calendario_publicaciones, cifras_publicacion, permisos_sesion, planificador  # noqa: E402
from whatsapp import publicaciones_unificadas  # noqa: E402
from whatsapp.models import (  # noqa: E402
    ComentarioSocial, Contacto, ConversacionWhatsApp, DestinoPublicacion, PerfilSesionWhatsApp, PublicacionProgramada,
    SesionWhatsApp,
)

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class AlcancePerfilClienteTest(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create(username='admin_alcance', is_superuser=True, is_staff=True)
        self.cliente = Usuario.objects.create(username='cliente_alcance', is_staff=True)
        self.propia = SesionWhatsApp.objects.create(nombre='Propia', usuario=self.admin, proveedor='instagram',
                                                    session_id='alc-propia')
        self.supervisada = SesionWhatsApp.objects.create(nombre='Supervisada', usuario=self.cliente,
                                                         proveedor='messenger', session_id='alc-super')
        PerfilSesionWhatsApp.objects.create(sesion=self.supervisada, usuario=self.admin, rol='supervisor')
        self.ajena = SesionWhatsApp.objects.create(nombre='Exducere', usuario=self.cliente, proveedor='instagram',
                                                   session_id='alc-ajena')

    def tearDown(self):
        custom_middleware._local.request = None

    def en_perfil(self, perfil):
        usuario = Usuario.objects.get(pk=self.admin.pk)
        if perfil:
            permisos_sesion.marcar_perfil(usuario, perfil)
        return usuario

    def conversacion(self, sesion, numero):
        contacto = Contacto.objects.create(sesion=sesion, contacto_nombre=f'C{numero}', contacto_numero=numero)
        return ConversacionWhatsApp.objects.create(contacto=contacto)

    def pieza(self, sesion, titulo):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto=titulo, tipo='publicacion',
                                                     programada_para=datetime.now() + timedelta(hours=3),
                                                     usuario_creacion=sesion.usuario)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion,
                                          red=planificador.PROVEEDOR_RED[sesion.proveedor], estado='pendiente')
        return pieza

    def test_ve_todo_segun_el_perfil(self):
        self.assertFalse(permisos_sesion.ve_todo(self.en_perfil(CLIENTE)))
        self.assertTrue(permisos_sesion.ve_todo(self.en_perfil(ADMINISTRATIVO)))
        self.assertTrue(permisos_sesion.ve_todo(self.en_perfil(None)), 'sin petición (crons) sigue como antes')
        self.assertFalse(permisos_sesion.ve_todo(permisos_sesion.marcar_perfil(self.cliente, ADMINISTRATIVO)))

    def test_un_perfil_que_no_tiene_queda_como_cliente(self):
        usuario = permisos_sesion.marcar_perfil(self.cliente, ADMINISTRATIVO)
        self.assertEqual(permisos_sesion.perfil_de_usuario(usuario), CLIENTE)

    def test_el_perfil_sale_de_la_peticion_en_curso(self):
        request = RequestFactory().get('/publicaciones/todas/')
        SessionMiddleware(lambda r: None).process_request(request)
        request.session[CLAVE_SESION] = CLIENTE
        request.user = Usuario.objects.get(pk=self.admin.pk)
        custom_middleware._local.request = request
        otra_copia = Usuario.objects.get(pk=self.admin.pk)
        self.assertEqual(permisos_sesion.perfil_de_usuario(otra_copia), CLIENTE)
        self.assertFalse(permisos_sesion.ve_todo(otra_copia))
        self.assertIsNone(permisos_sesion.perfil_de_usuario(self.cliente), 'la petición es de otro usuario')
        request.session[CLAVE_SESION] = ADMINISTRATIVO
        del request._fc_perfil_activo
        self.assertTrue(permisos_sesion.ve_todo(Usuario.objects.get(pk=self.admin.pk)))

    def test_el_socket_toma_el_perfil_de_la_sesion_web(self):
        usuario = permisos_sesion.marcar_perfil_de_sesion(self.en_perfil(None), {CLAVE_SESION: CLIENTE})
        self.assertFalse(permisos_sesion.ve_todo(usuario))
        usuario = permisos_sesion.marcar_perfil_de_sesion(self.en_perfil(None), {})
        self.assertFalse(permisos_sesion.ve_todo(usuario), 'sin perfil guardado es el Normal, como perfil_activo')

    def test_publicaciones_y_calendario_solo_con_sus_cuentas(self):
        cliente = self.en_perfil(CLIENTE)
        self.assertEqual(set(publicaciones_unificadas.cuentas_visibles(cliente)), {self.propia, self.supervisada})
        self.assertEqual({c.pk for c in calendario_publicaciones.cuentas(cliente, None)},
                         {self.propia.pk, self.supervisada.pk})
        administrador = self.en_perfil(ADMINISTRATIVO)
        self.assertIn(self.ajena, set(publicaciones_unificadas.cuentas_visibles(administrador)))

    def test_abrir_por_id_una_cuenta_ajena_se_niega_en_el_perfil_cliente(self):
        cliente = self.en_perfil(CLIENTE)
        self.assertIsNone(cifras_publicacion.cuenta_visible(cliente, None, str(self.ajena.pk)))
        self.assertEqual(cifras_publicacion.cuenta_visible(cliente, None, str(self.propia.pk)), self.propia)
        self.assertEqual(cifras_publicacion.cuenta_visible(self.en_perfil(ADMINISTRATIVO), None, str(self.ajena.pk)),
                         self.ajena)
        request = RequestFactory().get('/')
        request.user = cliente
        self.assertIsNone(permisos_sesion.sesion_propia(request, self.ajena.pk))
        request.user = self.en_perfil(ADMINISTRATIVO)
        self.assertEqual(permisos_sesion.sesion_propia(request, self.ajena.pk), self.ajena)

    def test_comentarios_del_cliente_fuera_del_alcance(self):
        ComentarioSocial.objects.create(sesion=self.ajena, canal='instagram', comment_id='c-ajeno', media_id='m1',
                                        autor_username='otro', texto='hola')
        propio = ComentarioSocial.objects.create(sesion=self.propia, canal='instagram', comment_id='c-propio',
                                                 media_id='m2', autor_username='ana', texto='hola')
        visibles = ComentarioSocial.objects.filter(sesion__in=permisos_sesion.sesiones_vista_completa(
            self.en_perfil(CLIENTE)))
        self.assertEqual(list(visibles), [propio])
        self.assertFalse(permisos_sesion.es_vista_completa(self.en_perfil(CLIENTE), self.ajena))
        self.assertTrue(permisos_sesion.es_vista_completa(self.en_perfil(ADMINISTRATIVO), self.ajena))

    def test_bandeja_y_conversacion_por_id(self):
        propia = self.conversacion(self.propia, '593990000101')
        ajena = self.conversacion(self.ajena, '593990000102')
        cliente = self.en_perfil(CLIENTE)
        legibles = ConversacionWhatsApp.objects.filter(permisos_sesion.filtro_conversaciones_legibles(cliente))
        self.assertEqual(list(legibles), [propia])
        self.assertFalse(permisos_sesion.puede_ver_conversacion(cliente, ajena))
        self.assertTrue(permisos_sesion.puede_ver_conversacion(cliente, propia))
        self.assertIsNone(permisos_sesion.rol_en_sesion(cliente, self.ajena))
        self.assertTrue(permisos_sesion.puede_ver_conversacion(self.en_perfil(ADMINISTRATIVO), ajena))
        self.assertNotIn(ajena, list(permisos_sesion.conversaciones_del_equipo(cliente)))

    def test_planificador_aprueba_solo_en_sus_cuentas(self):
        self.assertEqual(planificador.ids_vista_completa(self.en_perfil(CLIENTE)), {self.propia.pk, self.supervisada.pk})
        self.assertIsNone(planificador.ids_vista_completa(self.en_perfil(ADMINISTRATIVO)))
        propia = self.pieza(self.propia, 'Propia')
        ajena = self.pieza(self.ajena, 'Ajena')
        visibles = set(planificador.piezas_visibles(self.en_perfil(CLIENTE)))
        self.assertIn(propia, visibles)
        self.assertNotIn(ajena, visibles)

    def test_panel_mosaico_solo_con_sus_cuentas(self):
        cliente = self.en_perfil(CLIENTE)
        equipo = [self.propia.pk, self.supervisada.pk, self.ajena.pk]
        completa = set(permisos_sesion.sesiones_vista_completa(cliente).filter(pk__in=equipo)
                       .values_list('pk', flat=True))
        self.assertEqual(completa, {self.propia.pk, self.supervisada.pk})

    def test_entrar_como_el_cliente_muestra_sus_cuentas_y_regresar_devuelve_el_perfil(self):
        web = Client()
        web.force_login(self.admin)
        sesion = web.session
        sesion[CLAVE_SESION] = CLIENTE
        sesion.save()
        respuesta = web.post('/seguridad/cambiar-sesion/', {'pk': self.cliente.pk, 'path': '/publicaciones/todas/'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(web.session[SESSION_KEY], str(self.cliente.pk))
        request = RequestFactory().get('/publicaciones/todas/')
        request.session = web.session
        request.user = Usuario.objects.get(pk=self.cliente.pk)
        custom_middleware._local.request = request
        visibles = set(publicaciones_unificadas.cuentas_visibles(request.user))
        self.assertEqual(visibles, {self.supervisada, self.ajena}, 'suplantando se ve lo del cliente, no lo del admin')
        custom_middleware._local.request = None
        web.get('/seguridad/regresar-sesion/')
        self.assertEqual(web.session[SESSION_KEY], str(self.admin.pk))
        self.assertEqual(web.session[CLAVE_SESION], CLIENTE)
