"""Cuentas en pausa en la bandeja: se leen, no se responden (`permisos_sesion.sesiones_legibles`).

Pausar una cuenta (`SesionWhatsApp.activo=False`) corta los envíos, no el acceso a su historial: la red sigue en
las píldoras, la cuenta en el selector (marcada "en pausa") y sus conversaciones en "Todas" y en la bandeja de su
red, para quien ya las veía (dueño o miembro). Los envíos siguen negados en el servidor, una cuenta eliminada
sigue oculta y la de otro equipo responde igual que una inexistente. Con la base en memoria y datos inventados:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_bandeja_pausadas
"""
import json
import os
import re
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import bandeja, permisos_sesion, view_bandeja
from whatsapp.funcionesWhatsappConversacion import MENSAJE_SESION_PAUSADA
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
RUTAS_EQUIPO = (
    '/conversaciones/', '/whatsapp/sesiones/',
    '/whatsapp/conversaciones/', '/whatsapp/conversaciones-finalizadas/', '/whatsapp/conversaciones-caducadas/',
    '/whatsapp/conversaciones-pendiente-reconexion/',
    '/instagram/conversaciones/', '/instagram/conversaciones-finalizadas/', '/instagram/conversaciones-pendiente-reconexion/',
)
AVISO = 'Esta cuenta está en pausa:</strong> puedes leer la conversación, pero no responder.'


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


def _luminancia(color):
    valores = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineal = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in valores]
    return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]


def contraste(texto, fondo):
    claro, oscuro = sorted((_luminancia(texto), _luminancia(fondo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


class ConDatos(TestCase):
    """Un equipo con sus dos cuentas de WhatsApp en pausa y una de Instagram activa; otro equipo aparte."""

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo
        from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp
        cls.ahora = timezone.now()
        equipo, _ = Group.objects.get_or_create(name='Equipo de prueba')
        asesores, _ = Group.objects.get_or_create(name='Asesores de prueba')
        modulos_equipo, _ = GroupModulo.objects.get_or_create(group=equipo)
        modulos_asesores, _ = GroupModulo.objects.get_or_create(group=asesores)
        for orden, ruta in enumerate(RUTAS_EQUIPO):
            modulo = Modulo.objects.create(url=ruta, nombre=ruta, orden=orden)
            modulos_equipo.modulos.add(modulo)
            if ruta != '/whatsapp/sesiones/':
                modulos_asesores.modulos.add(modulo)

        def usuario(nombre, grupo):
            creado = Usuario.objects.create_user(username=nombre, password='x', is_staff=True, first_name=nombre.title())
            creado.groups.add(grupo)
            return creado

        cls.duena, cls.asesor, cls.ajeno = usuario('duena', equipo), usuario('asesor', asesores), usuario('ajeno', equipo)
        cls.exmiembro = usuario('exmiembro', asesores)

        def cuenta(nombre, numero, proveedor, de, activo=True, status=True):
            return SesionWhatsApp.objects.create(nombre=nombre, numero=numero, proveedor=proveedor, usuario=de, estado='conectado',
                                                 activo=activo, status=status, session_id=f'{proveedor}-{numero}', modo_bot='ninguno')

        cls.ventas = cuenta('Ventas inventada', '593990000101', 'meta', cls.duena, activo=False)
        cls.soporte = cuenta('Soporte inventado', '593990000102', 'meta', cls.duena, activo=False)
        cls.instagram = cuenta('tienda.inventada', 'tienda.inventada', 'instagram', cls.duena)
        cls.eliminada = cuenta('Linea eliminada', '593990000109', 'meta', cls.duena, activo=False, status=False)
        cls.ajena = cuenta('Cuenta ajena', '593990000201', 'meta', cls.ajeno, activo=False)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ventas, usuario=cls.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.ventas, usuario=cls.exmiembro, rol='asesor', status=False)

        cls.abierta = cls.conversacion(cls.ventas, '593987000111', 'Mariana Abierta', horas=3)
        cls.del_asesor = cls.conversacion(cls.ventas, '593987000112', 'Hotel Asignado', horas=5, asignado=cls.asesor)
        cls.de_la_duena = cls.conversacion(cls.ventas, '593987000113', 'Reservada Duena', horas=6, asignado=cls.duena)
        cls.caducada = cls.conversacion(cls.ventas, '593987000114', 'Paula Caducada', horas=72)
        cls.cerrada = cls.conversacion(cls.ventas, '593987000115', 'Andres Cerrado', horas=200, cerrada=True)
        cls.por_reconectar = cls.conversacion(cls.ventas, '593987000116', 'Rosa Reconectar', horas=150, cerrada=True, sonda=True)
        cls.de_soporte = cls.conversacion(cls.soporte, '593987000117', 'Diego Soporte', horas=4)
        cls.de_instagram = cls.conversacion(cls.instagram, 'ig-1001', 'sofia.instagram', horas=1, canal='instagram')
        cls.de_eliminada = cls.conversacion(cls.eliminada, '593987000118', 'Contacto Eliminada', horas=2)
        cls.de_ajena = cls.conversacion(cls.ajena, '593987000119', 'Cliente Ajeno', horas=2)

    @classmethod
    def conversacion(cls, sesion, numero, nombre, horas, cerrada=False, sonda=False, asignado=None, canal='whatsapp'):
        from whatsapp.models import Contacto, ConversacionWhatsApp, MensajeWhatsApp
        ultimo = cls.ahora - timedelta(hours=horas)
        contacto = Contacto.objects.create(sesion=sesion, from_number=numero, contacto_numero=numero, contacto_nombre=nombre,
                                           numero_telefono=numero, canal=canal, ultimo_mensaje=f'Ultimo de {nombre}',
                                           fecha_ultimo_mensaje=ultimo)
        conv = ConversacionWhatsApp.objects.create(
            contacto=contacto, estado_conversacion=1 if cerrada else 0, conversacion_finalizada=cerrada,
            fecha_fin_conversacion=ultimo if cerrada else None, pendiente_reconexion=sonda, asignado_a=asignado,
            proveedor_atencion=sesion.proveedor, ai_activo=False)
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=sesion.numero, mensaje=f'Respuesta para {nombre}',
                                       fecha=ultimo - timedelta(minutes=5), leido=True, estado_envio='entregado')
        MensajeWhatsApp.objects.create(conversacion=conv, remitente=numero, mensaje=f'Historial de {nombre}', fecha=ultimo)
        return conv

    def setUp(self):
        self.servicio = mock.MagicMock(name='servicio de envio')
        for ruta in ('whatsapp.services.get_whatsapp_service', 'whatsapp.view_conversaciones.get_whatsapp_service',
                     'whatsapp.view_conversaciones_finalizadas.get_whatsapp_service'):
            parche = mock.patch(ruta, return_value=self.servicio)
            parche.start()
            self.addCleanup(parche.stop)
        from whatsapp import capacidades
        parche = mock.patch.object(capacidades, '_baileys', return_value=dict(capacidades.ESTATICAS['baileys']))
        parche.start()
        self.addCleanup(parche.stop)
        self.client.force_login(self.duena)

    def cuenta_baileys(self, activo, nombre='Linea Baileys', numero='593990000104'):
        from whatsapp.models import SesionWhatsApp
        return SesionWhatsApp.objects.create(nombre=nombre, numero=numero, proveedor='baileys', usuario=self.duena, estado='conectado',
                                             activo=activo, session_id=f'baileys-{numero}', modo_bot='ninguno')

    def entrar(self, usuario):
        self.client.force_login(usuario)

    def lista(self, estado, sesion=None, red='whatsapp', **consulta):
        datos = {'load_conversations': '1', **consulta}
        if sesion is not None:
            datos['sesion'] = sesion.pk
        respuesta = self.client.get(f'/conversaciones/{red}/{estado}/', datos, **AJAX)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)['html']

    def mensajes(self, estado, conversacion, red='whatsapp'):
        respuesta = self.client.get(f'/conversaciones/{red}/{estado}/', {'action': 'ver_mensajes', 'pk': conversacion.pk}, **AJAX)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def publicar(self, ruta, **datos):
        respuesta = self.client.post(ruta, datos, **AJAX)
        cuerpo = json.loads(respuesta.content)
        return cuerpo[0] if isinstance(cuerpo, list) else cuerpo

    def sin_envios(self):
        self.assertEqual(self.servicio.mock_calls, [])

    def total_mensajes(self):
        from whatsapp.models import MensajeWhatsApp
        return MensajeWhatsApp.objects.count()


class AlcanceDeLecturaTest(ConDatos):
    def test_legibles_suma_las_pausadas_y_visibles_queda_igual(self):
        self.assertEqual(set(permisos_sesion.sesiones_legibles(self.duena)), {self.ventas, self.soporte, self.instagram})
        self.assertEqual(set(permisos_sesion.sesiones_visibles(self.duena)), {self.instagram})
        self.assertEqual(set(permisos_sesion.sesiones_vista_completa(self.duena)), {self.instagram})
        self.assertEqual(set(permisos_sesion.sesiones_legibles_vista_completa(self.duena)),
                         {self.ventas, self.soporte, self.instagram})
        self.assertEqual(set(permisos_sesion.sesiones_legibles(self.asesor)), {self.ventas})
        self.assertEqual(set(permisos_sesion.sesiones_legibles_de_asesor(self.asesor)), {self.ventas})
        self.assertEqual(set(permisos_sesion.sesiones_legibles_vista_completa(self.asesor)), set())
        self.assertEqual(set(permisos_sesion.sesiones_legibles(self.ajeno)), {self.ajena})
        self.assertEqual(set(permisos_sesion.sesiones_legibles(self.exmiembro)), set())

    def test_los_caminos_que_envian_o_cuentan_siguen_sin_las_pausadas(self):
        from core.funciones import WA_SESION_ACTIVA_KEY, leer_sesion_id
        from django.test import RequestFactory
        self.assertEqual(set(permisos_sesion.contactos_visibles(self.duena).values_list('contacto_nombre', flat=True)),
                         {'sofia.instagram'})
        self.assertEqual(bandeja.no_leidas_por_red(self.duena), {'instagram': 1})
        request = RequestFactory().get('/whatsapp/campanas/', {'sesion': self.ventas.pk})
        request.user, request.session = self.duena, {}
        self.assertIsNone(leer_sesion_id(request))
        self.assertNotIn(WA_SESION_ACTIVA_KEY, request.session)

    def test_pausar_no_cambia_quien_lee_cada_conversacion(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp

        def ids(usuario, filtro):
            return set(ConversacionWhatsApp.objects.filter(filtro(usuario)).values_list('pk', flat=True))

        en_pausa = {u: ids(u, permisos_sesion.filtro_conversaciones_legibles) for u in (self.duena, self.asesor, self.ajeno, self.exmiembro)}
        SesionWhatsApp.objects.filter(pk__in=[self.ventas.pk, self.soporte.pk, self.ajena.pk]).update(activo=True)
        for usuario, vistas in en_pausa.items():
            self.assertEqual(vistas, ids(usuario, permisos_sesion.filtro_conversaciones_visibles), usuario.username)
        self.assertEqual(en_pausa[self.asesor], {self.abierta.pk, self.del_asesor.pk, self.caducada.pk, self.cerrada.pk,
                                                 self.por_reconectar.pk})
        self.assertEqual(en_pausa[self.ajeno], {self.de_ajena.pk})
        self.assertEqual(en_pausa[self.exmiembro], set())
        self.assertNotIn(self.de_eliminada.pk, en_pausa[self.duena])

    def test_la_red_sigue_en_la_bandeja_con_todas_sus_cuentas_en_pausa(self):
        from whatsapp.models import SesionWhatsApp
        self.assertEqual(bandeja.redes_conversacion(self.duena), ['whatsapp', 'instagram'])
        SesionWhatsApp.objects.filter(pk=self.instagram.pk).update(status=False)
        from autenticacion.models import Usuario
        self.assertEqual(bandeja.redes_conversacion(Usuario.objects.get(pk=self.duena.pk)), ['whatsapp'])
        self.assertEqual(bandeja.redes_conversacion(Usuario.objects.get(pk=self.exmiembro.pk)), [])

    def test_django_no_reporta_errores(self):
        from django.core.checks import ERROR, run_checks
        self.assertEqual([str(e) for e in run_checks() if e.level >= ERROR], [])


class LeerEnPausaTest(ConDatos):
    def test_todas_muestra_la_red_las_cuentas_y_las_conversaciones_en_pausa(self):
        respuesta = self.client.get('/conversaciones/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/conversaciones/todas/abiertas/'))
        respuesta = self.client.get('/conversaciones/todas/abiertas/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([r['clave'] for r in respuesta.context['bandeja']['redes']], ['todas', 'whatsapp', 'instagram'])
        self.assertEqual({(c['id'], c['en_pausa']) for c in respuesta.context['cuentas']},
                         {(self.ventas.pk, True), (self.soporte.pk, True), (self.instagram.pk, False)})
        self.assertEqual({(f['conversacion'].pk, f['en_pausa']) for f in respuesta.context['filas']},
                         {(self.abierta.pk, True), (self.del_asesor.pk, True), (self.de_la_duena.pk, True),
                          (self.de_soporte.pk, True), (self.de_instagram.pk, False)})
        html = respuesta.content.decode()
        self.assertIn('class="chat-filtro chat-filtro-whatsapp"', html)
        self.assertIn('WhatsApp · en pausa · Ventas inventada</option>', html)
        self.assertIn('Instagram · tienda.inventada</option>', html)
        self.assertEqual(html.count('class="ci-badge cs-bandeja-pausa-marca"'), 4)
        self.assertIn('donde la respondes por la misma red.', html)
        for oculto in ('Contacto Eliminada', 'Cliente Ajeno', 'Linea eliminada', 'Cuenta ajena'):
            self.assertNotIn(oculto, html)

    def test_todas_caducadas_y_cerradas_incluyen_las_cuentas_en_pausa(self):
        caducadas = self.client.get('/conversaciones/todas/caducadas/')
        self.assertEqual([f['conversacion'].pk for f in caducadas.context['filas']], [self.caducada.pk])
        cerradas = self.client.get('/conversaciones/todas/cerradas/')
        self.assertEqual({f['conversacion'].pk for f in cerradas.context['filas']}, {self.cerrada.pk, self.por_reconectar.pk})

    def test_todas_filtra_por_cuenta_busca_y_pagina(self):
        por_cuenta = self.client.get('/conversaciones/todas/abiertas/', {'cuenta': self.soporte.pk})
        self.assertEqual([f['conversacion'].pk for f in por_cuenta.context['filas']], [self.de_soporte.pk])
        self.assertIn(f'<option value="{self.soporte.pk}" selected>WhatsApp · en pausa · Soporte inventado</option>',
                      por_cuenta.content.decode())
        busqueda = self.client.get('/conversaciones/todas/abiertas/', {'criterio': 'hotel'})
        self.assertEqual([f['conversacion'].pk for f in busqueda.context['filas']], [self.del_asesor.pk])
        with mock.patch.object(view_bandeja, 'POR_PAGINA', 2):
            primera = self.client.get('/conversaciones/todas/abiertas/', {'cuenta': self.ventas.pk})
            segunda = self.client.get('/conversaciones/todas/abiertas/', {'cuenta': self.ventas.pk, 'page': 2})
        self.assertEqual([f['conversacion'].pk for f in primera.context['filas']], [self.abierta.pk, self.del_asesor.pk])
        self.assertEqual([f['conversacion'].pk for f in segunda.context['filas']], [self.de_la_duena.pk])
        self.assertIn(f'href="?page=2&cuenta={self.ventas.pk}"', primera.content.decode())
        self.assertEqual((primera.context['pagina'].paginator.num_pages, segunda.context['pagina'].number), (2, 2))

    def test_cada_fila_de_todas_abre_la_conversacion_en_la_bandeja_de_su_red(self):
        todas = self.client.get('/conversaciones/todas/abiertas/', {'cuenta': self.soporte.pk})
        fila = todas.context['filas'][0]
        self.assertTrue(fila['url'].startswith('/conversaciones/whatsapp/abiertas/?conv='))
        respuesta = self.client.get(fila['url'])
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['sesion_seleccionada'], self.soporte)
        self.assertEqual(respuesta.context['auto_open_conv_id'], self.de_soporte.pk)

    def test_la_bandeja_de_whatsapp_abre_con_todas_sus_cuentas_en_pausa(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.instagram.pk).update(status=False)
        respuesta = self.client.get('/conversaciones/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/conversaciones/whatsapp/abiertas/'))
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(set(respuesta.context['sesiones']), {self.ventas, self.soporte})
        self.assertFalse(respuesta.context['sesion_seleccionada'].activo)
        self.assertFalse(respuesta.context['bandeja']['sin_redes'])
        html = respuesta.content.decode()
        opciones = [' '.join(o.split()) for o in re.findall(r'<option value="\d+" data-activo="false"[^>]*>(.*?)</option>', html, re.S)]
        self.assertEqual(sorted(opciones), ['En pausa · Soporte inventado · 593990000102', 'En pausa · Ventas inventada · 593990000101'])
        self.assertNotIn('data-activo="true"', html)
        self.assertIn('si-paused" role="img" aria-label="Cuenta en pausa" title="Cuenta en pausa"></div>', html)
        self.assertIn('<div class="cs-bandeja-pausa" id="aviso-cuenta-en-pausa" role="status">', html)
        self.assertNotIn('Linea eliminada', html)
        self.assertNotIn('Cuenta ajena', html)

    def test_cada_pestana_de_la_red_lista_las_conversaciones_de_la_cuenta_en_pausa(self):
        abiertas = self.lista('abiertas', self.ventas)
        for nombre in ('Mariana Abierta', 'Hotel Asignado', 'Reservada Duena'):
            self.assertIn(nombre, abiertas)
        for nombre in ('Paula Caducada', 'Andres Cerrado', 'Diego Soporte', 'Contacto Eliminada', 'Cliente Ajeno'):
            self.assertNotIn(nombre, abiertas)
        self.assertNotIn('ci-tomar-btn', abiertas)
        self.assertIn('Paula Caducada', self.lista('caducadas', self.ventas))
        self.assertNotIn('Mariana Abierta', self.lista('caducadas', self.ventas))
        cerradas = self.lista('cerradas', self.ventas)
        self.assertIn('Andres Cerrado', cerradas)
        self.assertIn('Rosa Reconectar', cerradas)
        por_reconectar = self.lista('por-reconectar', self.ventas)
        self.assertIn('Rosa Reconectar', por_reconectar)
        self.assertNotIn('Andres Cerrado', por_reconectar)
        self.assertIn('Diego Soporte', self.lista('abiertas', self.soporte))

    def test_la_busqueda_de_la_red_encuentra_en_la_cuenta_en_pausa(self):
        self.assertIn('Hotel Asignado', self.lista('abiertas', self.ventas, criterio='hotel'))
        self.assertNotIn('Mariana Abierta', self.lista('abiertas', self.ventas, criterio='hotel'))
        self.assertIn('Andres Cerrado', self.lista('cerradas', self.ventas, criterio='593987000115'))
        self.assertNotIn('Rosa Reconectar', self.lista('cerradas', self.ventas, criterio='593987000115'))

    def test_los_contadores_de_las_pestanas_cuentan_la_cuenta_en_pausa(self):
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/', {'sesion': self.ventas.pk})
        self.assertEqual(respuesta.context['sesion_seleccionada'], self.ventas)
        self.assertEqual((respuesta.context['total_abiertas'], respuesta.context['total_caducadas'],
                          respuesta.context['total_finalizadas']), (3, 1, 2))
        self.assertFalse(respuesta.context['puede_asignar_masivo'])

    def test_se_abre_y_se_lee_el_historial_en_cada_pestana(self):
        for estado, conversacion in (('abiertas', self.abierta), ('caducadas', self.caducada), ('cerradas', self.cerrada),
                                     ('por-reconectar', self.por_reconectar)):
            datos = self.mensajes(estado, conversacion)
            nombre = conversacion.contacto.contacto_nombre
            self.assertNotIn('error', datos, estado)
            self.assertIn(f'Historial de {nombre}', datos['html'], estado)
            self.assertIn(f'Respuesta para {nombre}', datos['html'], estado)
            self.assertIs(datos['cuenta_en_pausa'], True, estado)
            self.assertEqual(datos['contacto_nombre'], nombre)
        self.assertIs(self.mensajes('abiertas', self.de_instagram, red='instagram')['cuenta_en_pausa'], False)
        self.sin_envios()

    def test_leer_no_escribe_en_la_base(self):
        from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp, SesionWhatsApp
        antes = (list(MensajeWhatsApp.objects.order_by('pk').values('pk', 'leido', 'mensaje')),
                 list(ConversacionWhatsApp.objects.order_by('pk').values('pk', 'estado_conversacion', 'asignado_a', 'ai_activo')),
                 list(SesionWhatsApp.objects.order_by('pk').values('pk', 'activo', 'status', 'estado')))
        self.client.get('/conversaciones/todas/abiertas/')
        self.client.get('/conversaciones/whatsapp/abiertas/', {'sesion': self.ventas.pk})
        self.lista('abiertas', self.ventas)
        self.lista('cerradas', self.ventas)
        self.mensajes('abiertas', self.abierta)
        despues = (list(MensajeWhatsApp.objects.order_by('pk').values('pk', 'leido', 'mensaje')),
                   list(ConversacionWhatsApp.objects.order_by('pk').values('pk', 'estado_conversacion', 'asignado_a', 'ai_activo')),
                   list(SesionWhatsApp.objects.order_by('pk').values('pk', 'activo', 'status', 'estado')))
        self.assertEqual(antes, despues)

    def test_ingresar_por_cuenta_en_pausa_lleva_a_su_bandeja(self):
        from urllib.parse import parse_qs, urlparse
        from core.funciones import decrypt_sesion_id
        respuesta = self.client.get('/conversaciones/', {'cuenta': self.soporte.pk, 'red': 'whatsapp'})
        url = urlparse(respuesta['Location'])
        self.assertEqual((respuesta.status_code, url.path), (302, '/conversaciones/whatsapp/abiertas/'))
        self.assertEqual(decrypt_sesion_id(parse_qs(url.query)['sesion'][0]), self.soporte.pk)
        destino = self.client.get(respuesta['Location'])
        self.assertEqual(destino.context['sesion_seleccionada'], self.soporte)

    def test_la_cuenta_en_pausa_elegida_se_recuerda_solo_en_la_bandeja(self):
        from core.funciones import WA_SESION_ACTIVA_KEY
        from whatsapp.models import SesionWhatsApp
        activa = SesionWhatsApp.objects.create(nombre='Linea activa', numero='593990000103', proveedor='baileys', usuario=self.duena,
                                               estado='conectado', session_id='baileys-593990000103', modo_bot='ninguno')
        self.assertEqual(self.client.get('/conversaciones/whatsapp/abiertas/').context['sesion_seleccionada'], activa)
        self.lista('abiertas', self.soporte)
        self.assertEqual(self.client.session[bandeja.CLAVE_CUENTA_EN_PAUSA][0], self.soporte.pk)
        self.assertNotEqual(self.client.session.get(WA_SESION_ACTIVA_KEY), self.soporte.pk)
        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            self.assertEqual(self.client.get(f'/conversaciones/whatsapp/{estado}/').context['sesion_seleccionada'], self.soporte, estado)
        self.lista('abiertas', activa)
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        self.assertEqual(self.client.session[WA_SESION_ACTIVA_KEY], activa.pk)
        self.assertEqual(self.client.get('/conversaciones/whatsapp/cerradas/').context['sesion_seleccionada'], activa)

    def test_la_cuenta_recordada_se_olvida_si_cambia_la_sesion_global_o_se_reactiva(self):
        from core.funciones import WA_SESION_ACTIVA_KEY
        from whatsapp.models import SesionWhatsApp
        activa = SesionWhatsApp.objects.create(nombre='Linea activa', numero='593990000103', proveedor='baileys', usuario=self.duena,
                                               estado='conectado', session_id='baileys-593990000103', modo_bot='ninguno')
        self.lista('abiertas', self.soporte)
        self.assertEqual(self.client.get('/conversaciones/whatsapp/abiertas/').context['sesion_seleccionada'], self.soporte)
        sesion = self.client.session
        sesion[WA_SESION_ACTIVA_KEY] = activa.pk
        sesion.save()
        self.assertEqual(self.client.get('/conversaciones/whatsapp/abiertas/').context['sesion_seleccionada'], activa)
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        self.lista('abiertas', self.soporte)
        self.assertIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        SesionWhatsApp.objects.filter(pk=self.soporte.pk).update(activo=True)
        self.client.get('/conversaciones/whatsapp/abiertas/')
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)

    def test_la_sesion_global_que_quedo_en_pausa_cede_ante_una_cuenta_activa(self):
        from core.funciones import WA_SESION_ACTIVA_KEY
        activa = self.cuenta_baileys(activo=True, nombre='Linea activa')
        sesion = self.client.session
        sesion[WA_SESION_ACTIVA_KEY] = self.ventas.pk
        sesion.save()
        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            respuesta = self.client.get(f'/conversaciones/whatsapp/{estado}/')
            self.assertEqual(respuesta.context['sesion_seleccionada'], activa, estado)
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        html = self.client.get('/conversaciones/whatsapp/abiertas/').content.decode()
        self.assertIn('si-active" role="img" aria-label="Cuenta activa" title="Cuenta activa"></div>', html)
        self.assertIn('<div class="cs-bandeja-pausa d-none" id="aviso-cuenta-en-pausa" role="status">', html)
        opciones = [' '.join(o.split()) for o in re.findall(r'<option value="\d+" data-activo="(?:true|false)"[^>]*>(.*?)</option>', html, re.S)]
        self.assertEqual(opciones[0], '📱 Baileys · 593990000104 | Linea activa (Conectado)')
        self.assertEqual(sorted(opciones[1:]), ['En pausa · Soporte inventado · 593990000102', 'En pausa · Ventas inventada · 593990000101'])
        pedida = self.client.get('/conversaciones/whatsapp/abiertas/', {'sesion': self.ventas.pk})
        self.assertEqual(pedida.context['sesion_seleccionada'], self.ventas)
        self.assertEqual(self.client.get('/conversaciones/whatsapp/cerradas/').context['sesion_seleccionada'], self.ventas)

    def test_sin_cuentas_activas_la_sesion_global_en_pausa_se_abre_para_leer(self):
        from core.funciones import WA_SESION_ACTIVA_KEY
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(ultima_conexion=self.ahora)
        SesionWhatsApp.objects.filter(pk=self.soporte.pk).update(ultima_conexion=self.ahora - timedelta(days=1))
        self.assertEqual(self.client.get('/conversaciones/whatsapp/abiertas/').context['sesion_seleccionada'], self.ventas)
        sesion = self.client.session
        sesion[WA_SESION_ACTIVA_KEY] = self.soporte.pk
        sesion.save()
        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            respuesta = self.client.get(f'/conversaciones/whatsapp/{estado}/')
            self.assertEqual(respuesta.context['sesion_seleccionada'], self.soporte, estado)

    def test_sesion_global_vigente(self):
        cuentas = permisos_sesion.sesiones_legibles(self.duena).filter(proveedor__in=('meta', 'baileys'))
        self.assertEqual(bandeja.sesion_global_vigente(cuentas, self.ventas.pk), self.ventas.pk)
        activa = self.cuenta_baileys(activo=True)
        self.assertIsNone(bandeja.sesion_global_vigente(cuentas, self.ventas.pk))
        self.assertEqual(bandeja.sesion_global_vigente(cuentas, activa.pk), activa.pk)
        self.assertEqual(bandeja.sesion_global_vigente(cuentas, self.ajena.pk), self.ajena.pk)
        self.assertIsNone(bandeja.sesion_global_vigente(cuentas, None))

    def test_el_sin_leer_no_se_muestra_en_las_filas_de_una_cuenta_en_pausa(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        self.assertEqual(bandeja.no_leidas_por_red(self.duena), {'instagram': 1})
        todas = self.client.get('/conversaciones/todas/abiertas/')
        self.assertEqual({r['clave']: r['contador'] for r in todas.context['bandeja']['redes']}, {'todas': 1, 'whatsapp': 0, 'instagram': 1})
        self.assertEqual(sum(1 for f in todas.context['filas'] if f['conversacion'].no_leidos and not f['en_pausa']), 1)
        self.assertEqual(todas.content.decode().count('<span class="ci-unread">'), 1)
        self.assertNotIn('ci-unread', self.lista('abiertas', self.ventas))
        self.assertIn('<span class="ci-unread">1</span>', self.lista('abiertas', self.instagram, red='instagram'))
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)
        self.assertEqual(bandeja.no_leidas_por_red(Usuario.objects.get(pk=self.duena.pk)), {'instagram': 1, 'whatsapp': 4})
        self.assertEqual(self.lista('abiertas', self.ventas).count('<span class="ci-unread">1</span>'), 3)
        self.assertEqual(self.client.get('/conversaciones/todas/abiertas/', {'cuenta': ''}).content.decode().count('<span class="ci-unread">'), 4)
        self.assertEqual(self.client.get('/conversaciones/todas/abiertas/').content.decode().count('<span class="ci-unread">'), 3)

    def test_el_aviso_enlaza_a_conectar_redes_solo_si_el_usuario_puede_abrirla(self):
        def aviso(html):
            return re.search(r'<div class="cs-bandeja-pausa" id="aviso-cuenta-en-pausa" role="status">(.*?)</div>', html, re.S).group(1)

        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            bloque = aviso(self.client.get(f'/conversaciones/whatsapp/{estado}/').content.decode())
            self.assertIn(AVISO, bloque, estado)
            self.assertIn('Reactívala en <a href="/whatsapp/sesiones/">Conectar redes</a>.', bloque, estado)
        self.entrar(self.asesor)
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/')
        self.assertEqual(respuesta.context['sesion_seleccionada'], self.ventas)
        bloque = aviso(respuesta.content.decode())
        self.assertIn(AVISO, bloque)
        self.assertNotIn('<a ', bloque)
        self.assertIn('Pide a quien administra tu equipo que la reactive.', bloque)


class EscribirSigueNegadoTest(ConDatos):
    ABIERTAS = '/conversaciones/whatsapp/abiertas/'
    CERRADAS = '/conversaciones/whatsapp/cerradas/'

    def negado(self, respuesta):
        self.assertIs(respuesta.get('error'), True)
        self.assertEqual(respuesta['message'], MENSAJE_SESION_PAUSADA)

    def test_responder_con_texto_o_con_adjunto(self):
        total = self.total_mensajes()
        self.negado(self.publicar(self.ABIERTAS, action='send', pk=self.abierta.pk, mensaje='No debe salir'))
        anterior = self.client.post('/whatsapp/conversaciones/', {'action': 'send', 'pk': self.abierta.pk,
                                                                   'mensaje': 'No debe salir'}, **AJAX)
        self.assertEqual((anterior.status_code, anterior['Location']), (302, self.ABIERTAS))
        adjunto = SimpleUploadedFile('catalogo.pdf', b'%PDF-1.4 inventado', content_type='application/pdf')
        self.negado(self.publicar(self.ABIERTAS, action='send', pk=self.abierta.pk, mensaje='Con adjunto', archivo=adjunto))
        self.assertEqual(self.total_mensajes(), total)
        self.sin_envios()

    def test_enviar_plantilla(self):
        self.negado(self.publicar(self.ABIERTAS, action='enviar_plantilla_meta', pk=self.caducada.pk, plantilla_id=1))
        for ruta in (self.CERRADAS, '/conversaciones/whatsapp/por-reconectar/'):
            self.negado(self.publicar(ruta, action='enviar_plantilla_meta', pk=self.cerrada.pk, plantilla_id=1))
        self.sin_envios()

    def test_responder_una_conversacion_cerrada(self):
        total = self.total_mensajes()
        self.negado(self.publicar(self.CERRADAS, action='send', pk=self.cerrada.pk, mensaje='No debe salir'))
        self.cerrada.refresh_from_db()
        self.assertEqual((self.cerrada.estado_conversacion, self.total_mensajes()), (1, total))
        self.sin_envios()

    def test_reenviar_un_mensaje_fallido(self):
        from whatsapp.models import MensajeWhatsApp
        fallido = MensajeWhatsApp.objects.create(conversacion=self.abierta, remitente=self.ventas.numero, mensaje='Fallido',
                                                 fecha=self.ahora, leido=True, estado_envio='fallido')
        self.negado(self.publicar(self.ABIERTAS, action='reenviar_mensaje', id=fallido.pk))
        fallido.refresh_from_db()
        self.assertEqual(fallido.estado_envio, 'fallido')
        self.sin_envios()

    def test_devolver_la_conversacion_al_bot_se_niega_por_la_pausa(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(modo_bot='tradicional')
        with mock.patch('crm.motor_flujo_chatbot.reiniciar_flujo_tradicional') as reiniciar:
            self.negado(self.publicar(self.ABIERTAS, action='reiniciar-flujo', id=self.abierta.pk))
        reiniciar.assert_not_called()
        self.assertIs(ConversacionWhatsApp.objects.get(pk=self.abierta.pk).ai_activo, False)
        self.negado(self.publicar(self.ABIERTAS, action='toggle-bot', id=self.abierta.pk))
        self.assertIs(ConversacionWhatsApp.objects.get(pk=self.abierta.pk).ai_activo, False)
        self.sin_envios()

    def test_con_la_cuenta_activa_el_bot_si_se_puede_activar(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)
        respuesta = self.publicar(self.ABIERTAS, action='toggle-bot', id=self.abierta.pk)
        self.assertEqual((respuesta['error'], respuesta['ai_activo']), (False, True))
        self.assertIs(ConversacionWhatsApp.objects.get(pk=self.abierta.pk).ai_activo, True)

    def test_editar_o_eliminar_un_mensaje_enviado(self):
        from whatsapp.models import MensajeWhatsApp
        baileys = self.cuenta_baileys(activo=False)
        conversacion = self.conversacion(baileys, '593987000131', 'Elena Baileys', horas=2)
        saliente = MensajeWhatsApp.objects.get(conversacion=conversacion, remitente=baileys.numero)
        MensajeWhatsApp.objects.filter(pk=saliente.pk).update(mensaje_id_externo='3EB0INVENTADO', tipo='texto')
        fallido = MensajeWhatsApp.objects.create(conversacion=conversacion, remitente=baileys.numero, mensaje='No salio',
                                                 fecha=self.ahora, leido=True, estado_envio='fallido')
        datos = self.mensajes('abiertas', conversacion)
        self.assertIs(datos['cuenta_en_pausa'], True)
        self.assertIn('Respuesta para Elena Baileys', datos['html'])
        self.assertIn('No entregado:', datos['html'])
        for boton in ('btn-editar-mensaje', 'btn-eliminar-mensaje', 'btn-reenviar'):
            self.assertNotIn(boton, datos['html'], boton)
        self.negado(self.publicar(self.ABIERTAS, action='editar_mensaje', id=saliente.pk, texto='Texto cambiado'))
        self.negado(self.publicar(self.ABIERTAS, action='eliminar_mensaje', id=saliente.pk))
        self.negado(self.publicar(self.ABIERTAS, action='reenviar_mensaje', id=fallido.pk))
        saliente.refresh_from_db()
        self.assertEqual((saliente.mensaje, saliente.editado, saliente.eliminado),
                         ('Respuesta para Elena Baileys', False, False))
        self.sin_envios()

    def test_con_la_cuenta_activa_editar_y_eliminar_siguen_disponibles(self):
        from whatsapp.models import MensajeWhatsApp
        baileys = self.cuenta_baileys(activo=True)
        conversacion = self.conversacion(baileys, '593987000131', 'Elena Baileys', horas=2)
        saliente = MensajeWhatsApp.objects.get(conversacion=conversacion, remitente=baileys.numero)
        MensajeWhatsApp.objects.filter(pk=saliente.pk).update(mensaje_id_externo='3EB0INVENTADO', tipo='texto')
        MensajeWhatsApp.objects.create(conversacion=conversacion, remitente=baileys.numero, mensaje='No salio',
                                       fecha=self.ahora, leido=True, estado_envio='fallido')
        datos = self.mensajes('abiertas', conversacion)
        self.assertIs(datos['cuenta_en_pausa'], False)
        for boton in ('btn-editar-mensaje', 'btn-eliminar-mensaje', 'btn-reenviar'):
            self.assertIn(boton, datos['html'], boton)
        self.servicio.edit_message.return_value = {'success': True}
        respuesta = self.publicar(self.ABIERTAS, action='editar_mensaje', id=saliente.pk, texto='Texto cambiado')
        self.assertIs(respuesta['error'], False)
        self.servicio.edit_message.assert_called_once()
        self.assertIn('btn-editar-mensaje', respuesta['mensaje_html'])
        saliente.refresh_from_db()
        self.assertEqual((saliente.mensaje, saliente.editado), ('Texto cambiado', True))

    def test_cerrar_la_conversacion_no_envia_la_despedida(self):
        from whatsapp.models import ConversacionWhatsApp, SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(mensaje_despedida='Gracias por escribirnos')
        total = self.total_mensajes()
        respuesta = self.publicar(self.ABIERTAS, action='marcar-resuelto', id=self.abierta.pk)
        self.assertIs(respuesta['error'], False)
        self.assertIs(respuesta['despedida_enviada'], False)
        self.assertEqual(respuesta['message'], 'Conversación cerrada. No se envió la despedida porque la cuenta está en pausa.')
        cerrada = ConversacionWhatsApp.objects.get(pk=self.abierta.pk)
        self.assertEqual((cerrada.estado_conversacion, cerrada.conversacion_finalizada, cerrada.despedida_enviado), (1, True, False))
        self.assertEqual(self.total_mensajes(), total)
        self.sin_envios()

    def test_con_la_cuenta_activa_cerrar_si_envia_la_despedida(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True, mensaje_despedida='Gracias por escribirnos')
        self.servicio.send_text_message.return_value = {'success': True, 'message_id': 'wamid.despedida'}
        respuesta = self.publicar(self.ABIERTAS, action='marcar-resuelto', id=self.abierta.pk)
        self.assertEqual((respuesta['error'], respuesta['despedida_enviada'], respuesta['message']), (False, True, 'Conversación cerrada.'))
        self.servicio.send_text_message.assert_called_once()
        self.assertEqual(self.servicio.send_text_message.call_args.args[2], 'Gracias por escribirnos')

    def test_enviar_un_menu_rapido(self):
        from whatsapp.models import MenuRapidoSesion
        menu = MenuRapidoSesion.objects.create(sesion=self.ventas, nombre='Opciones', cuerpo='Elige',
                                               opciones=[{'etiqueta': 'Uno', 'valor': 'uno'}])
        total = self.total_mensajes()
        self.negado(self.publicar('/whatsapp/sesiones/', action='menu_rapido_enviar', conversacion_id=self.abierta.pk, menu_id=menu.pk))
        self.assertEqual(self.total_mensajes(), total)
        self.sin_envios()

    def test_con_la_cuenta_activa_el_menu_rapido_si_sale(self):
        from whatsapp.models import MenuRapidoSesion
        activa = self.cuenta_baileys(activo=True)
        conversacion = self.conversacion(activa, '593987000132', 'Lucas Activo', horas=1)
        menu = MenuRapidoSesion.objects.create(sesion=activa, nombre='Opciones', cuerpo='Elige',
                                               opciones=[{'etiqueta': 'Uno', 'valor': 'uno'}])
        self.servicio.send_text_message.return_value = {'success': True}
        self.servicio.format_phone_number.side_effect = lambda numero: numero
        total = self.total_mensajes()
        respuesta = self.publicar('/whatsapp/sesiones/', action='menu_rapido_enviar', conversacion_id=conversacion.pk, menu_id=menu.pk)
        self.assertIs(respuesta['error'], False)
        self.servicio.send_text_message.assert_called_once()
        self.assertEqual(self.total_mensajes(), total + 1)

    def test_tomar_la_conversacion_no_envia_la_presentacion(self):
        total = self.total_mensajes()
        respuesta = self.publicar(self.ABIERTAS, action='tomar-conversacion', pk=self.abierta.pk)
        self.assertIs(respuesta['error'], False)
        self.assertEqual(self.total_mensajes(), total)
        self.sin_envios()

    def test_el_reparto_masivo_no_toca_la_cuenta_en_pausa(self):
        from whatsapp.models import ConversacionWhatsApp, PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=self.ventas, usuario=self.duena, rol='supervisor', puede_asignar_masivo_asesores=True)
        self.lista('abiertas', self.ventas)
        for accion, extra in (('asignacion-automatica-masiva', {}),
                              ('reasignacion-masiva-asesor', {'origen_id': self.asesor.pk, 'destino_id': self.duena.pk})):
            respuesta = self.publicar(self.ABIERTAS, action=accion, **extra)
            self.assertIs(respuesta['error'], True, accion)
            self.assertIn('Esta cuenta está en pausa', respuesta['message'], accion)
        self.assertIsNone(ConversacionWhatsApp.objects.get(pk=self.abierta.pk).asignado_a_id)
        self.assertEqual(ConversacionWhatsApp.objects.get(pk=self.del_asesor.pk).asignado_a_id, self.asesor.pk)
        self.sin_envios()

    def test_con_la_cuenta_activa_el_envio_si_llega_al_servicio(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk=self.ventas.pk).update(activo=True)
        self.servicio.send_text_message.return_value = {'success': True, 'message_id': 'wamid.inventado'}
        respuesta = self.publicar(self.ABIERTAS, action='send', pk=self.abierta.pk, mensaje='Ahora sí')
        self.assertIs(respuesta['error'], False)
        self.servicio.send_text_message.assert_called_once()


class AlcancePorUsuarioTest(ConDatos):
    def test_otro_equipo_no_ve_ni_abre_nada_de_la_cuenta_en_pausa(self):
        self.entrar(self.ajeno)
        todas = self.client.get('/conversaciones/todas/abiertas/')
        self.assertEqual([f['conversacion'].pk for f in todas.context['filas']], [self.de_ajena.pk])
        self.assertEqual([c['id'] for c in todas.context['cuentas']], [self.ajena.pk])
        for estado in ('abiertas', 'caducadas', 'cerradas'):
            filtrada = self.client.get(f'/conversaciones/todas/{estado}/', {'cuenta': self.ventas.pk})
            self.assertEqual(filtrada.context['filas'], [], estado)
        pagina = self.client.get('/conversaciones/whatsapp/abiertas/', {'sesion': self.ventas.pk})
        self.assertEqual(list(pagina.context['sesiones']), [self.ajena])
        self.assertEqual(pagina.context['sesion_seleccionada'], self.ajena)
        self.assertNotIn('Ventas inventada', pagina.content.decode())
        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            html = self.lista(estado, self.ventas)
            for nombre in ('Mariana Abierta', 'Paula Caducada', 'Andres Cerrado', 'Rosa Reconectar'):
                self.assertNotIn(nombre, html, estado)
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        for estado, conversacion in (('abiertas', self.abierta), ('cerradas', self.cerrada), ('por-reconectar', self.por_reconectar)):
            datos = self.mensajes(estado, conversacion)
            self.assertIs(datos['error'], True, estado)
            self.assertNotIn('html', datos, estado)
        entrada = self.client.get('/conversaciones/', {'cuenta': self.ventas.pk})
        self.assertEqual(entrada.status_code, 200)
        self.assertTrue(entrada.context['cuenta_no_disponible'])
        self.assertIs(self.publicar('/conversaciones/whatsapp/abiertas/', action='send', pk=self.abierta.pk, mensaje='x')['error'], True)
        self.sin_envios()

    def test_el_menu_rapido_de_otro_equipo_responde_como_una_conversacion_inexistente(self):
        from whatsapp.models import MenuRapidoSesion
        activa = self.cuenta_baileys(activo=True)
        de_activa = self.conversacion(activa, '593987000132', 'Lucas Activo', horas=1)
        menus = {sesion.pk: MenuRapidoSesion.objects.create(sesion=sesion, nombre='Opciones', cuerpo='Elige',
                                                            opciones=[{'etiqueta': 'Uno', 'valor': 'uno'}])
                 for sesion in (activa, self.ventas)}
        self.entrar(self.ajeno)
        total = self.total_mensajes()
        inexistente = self.publicar('/whatsapp/sesiones/', action='menu_rapido_enviar', conversacion_id=999999,
                                    menu_id=menus[activa.pk].pk)
        self.assertEqual(inexistente, {'error': True, 'message': 'Conversación no encontrada.'})
        for conversacion in (de_activa, self.abierta, self.cerrada):
            respuesta = self.publicar('/whatsapp/sesiones/', action='menu_rapido_enviar', conversacion_id=conversacion.pk,
                                      menu_id=menus[conversacion.sesion.pk].pk)
            self.assertEqual(respuesta, inexistente, conversacion.contacto.contacto_nombre)
        self.assertEqual(self.total_mensajes(), total)
        self.sin_envios()

    def test_otro_equipo_no_edita_ni_elimina_mensajes_ni_devuelve_al_bot(self):
        from whatsapp.models import ConversacionWhatsApp, MensajeWhatsApp
        activa = self.cuenta_baileys(activo=True)
        de_activa = self.conversacion(activa, '593987000132', 'Lucas Activo', horas=1)
        saliente = MensajeWhatsApp.objects.get(conversacion=de_activa, remitente=activa.numero)
        MensajeWhatsApp.objects.filter(pk=saliente.pk).update(mensaje_id_externo='3EB0INVENTADO', tipo='texto')
        self.entrar(self.ajeno)
        ruta = '/conversaciones/whatsapp/abiertas/'
        for accion, datos in (('editar_mensaje', {'id': saliente.pk, 'texto': 'Ajeno'}), ('eliminar_mensaje', {'id': saliente.pk}),
                              ('toggle-bot', {'id': de_activa.pk}), ('reiniciar-flujo', {'id': self.abierta.pk}),
                              ('marcar-resuelto', {'id': self.abierta.pk})):
            respuesta = self.publicar(ruta, action=accion, **datos)
            self.assertEqual((respuesta['error'], respuesta['message']), (True, 'No autorizado.'), accion)
        saliente.refresh_from_db()
        self.assertEqual((saliente.mensaje, saliente.eliminado), ('Respuesta para Lucas Activo', False))
        self.assertIs(ConversacionWhatsApp.objects.get(pk=de_activa.pk).ai_activo, False)
        self.assertEqual(ConversacionWhatsApp.objects.get(pk=self.abierta.pk).estado_conversacion, 0)
        self.sin_envios()

    def test_el_asesor_lee_lo_mismo_que_antes_de_la_pausa(self):
        self.entrar(self.asesor)
        todas = self.client.get('/conversaciones/whatsapp/abiertas/')
        self.assertEqual(list(todas.context['sesiones']), [self.ventas])
        abiertas = self.lista('abiertas', self.ventas)
        self.assertIn('Mariana Abierta', abiertas)
        self.assertIn('Hotel Asignado', abiertas)
        self.assertNotIn('Reservada Duena', abiertas)
        self.assertNotIn('Diego Soporte', self.lista('abiertas', self.soporte))
        self.assertIn('Historial de Hotel Asignado', self.mensajes('abiertas', self.del_asesor)['html'])
        for ajena_al_asesor in (self.de_la_duena, self.de_soporte):
            self.assertIs(self.mensajes('abiertas', ajena_al_asesor)['error'], True)

    def test_un_miembro_dado_de_baja_no_recupera_acceso(self):
        self.entrar(self.exmiembro)
        self.assertEqual(bandeja.redes_conversacion(self.exmiembro), [])
        entrada = self.client.get('/conversaciones/', {'sesion': self.ventas.pk})
        self.assertEqual(entrada.status_code, 200)
        self.assertTrue(entrada.context['bandeja']['sin_redes'])
        self.assertNotIn('Ventas inventada', entrada.content.decode())
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/', {'action': 'ver_mensajes', 'pk': self.abierta.pk}, **AJAX)
        datos = json.loads(respuesta.content)
        self.assertIs(datos['error'], True)
        self.assertNotIn('html', datos)
        anterior = self.client.get('/whatsapp/conversaciones/', {'action': 'ver_mensajes', 'pk': self.abierta.pk}, **AJAX)
        self.assertEqual(anterior.status_code, 302)
        self.assertTrue(anterior['Location'].startswith('/conversaciones/whatsapp/abiertas/?'))
        self.assertNotIn('Mariana Abierta', self.client.get(
            '/conversaciones/whatsapp/abiertas/', {'load_conversations': '1', 'sesion': self.ventas.pk}, **AJAX).content.decode())
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)


class CuentaEliminadaTest(ConDatos):
    def test_la_cuenta_eliminada_no_aparece_ni_en_pausa(self):
        self.assertNotIn(self.eliminada, permisos_sesion.sesiones_legibles(self.duena))
        for estado in ('abiertas', 'caducadas', 'cerradas'):
            todas = self.client.get(f'/conversaciones/todas/{estado}/', {'cuenta': self.eliminada.pk})
            self.assertEqual(todas.context['filas'], [], estado)
        todas = self.client.get('/conversaciones/todas/abiertas/')
        self.assertNotIn(self.eliminada.pk, [c['id'] for c in todas.context['cuentas']])
        self.assertNotIn(self.de_eliminada.pk, [f['conversacion'].pk for f in todas.context['filas']])
        pagina = self.client.get('/conversaciones/whatsapp/abiertas/', {'sesion': self.eliminada.pk})
        self.assertNotIn(self.eliminada, pagina.context['sesiones'])
        self.assertNotEqual(pagina.context['sesion_seleccionada'], self.eliminada)
        self.assertNotIn('Linea eliminada', pagina.content.decode())
        for estado in ('abiertas', 'caducadas', 'cerradas', 'por-reconectar'):
            self.assertNotIn('Contacto Eliminada', self.lista(estado, self.eliminada), estado)
        self.assertNotIn(bandeja.CLAVE_CUENTA_EN_PAUSA, self.client.session)
        entrada = self.client.get('/conversaciones/', {'cuenta': self.eliminada.pk})
        self.assertTrue(entrada.context['cuenta_no_disponible'])

    def test_la_red_desaparece_si_sus_cuentas_estan_eliminadas(self):
        from autenticacion.models import Usuario
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.filter(pk__in=[self.ventas.pk, self.soporte.pk]).update(status=False)
        self.assertEqual(bandeja.redes_conversacion(Usuario.objects.get(pk=self.duena.pk)), ['instagram'])
        respuesta = self.client.get('/conversaciones/whatsapp/abiertas/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/conversaciones/'))


class PlantillasYEstilosTest(SimpleTestCase):
    LISTADOS = ('listado.html', 'listado_expirado.html', 'listado_pendiente_reconexion.html')

    def test_el_aviso_va_en_el_lugar_de_la_caja_de_respuesta_y_ya_no_tapa_el_historial(self):
        aviso = leer('whatsapp/templates/whatsapp/bandeja/_aviso_pausa.html')
        self.assertIn(AVISO, aviso)
        self.assertIn('{% if bandeja.puede_conectar %} {% trans \'Reactívala en <a href="/whatsapp/sesiones/">Conectar redes</a>.\' %}', aviso)
        for ruta in self.LISTADOS:
            plantilla = leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}')
            self.assertEqual(plantilla.count("{% include 'whatsapp/bandeja/_aviso_pausa.html' %}"), 1, ruta)
            self.assertLess(plantilla.index("{% include 'whatsapp/bandeja/_aviso_pausa.html' %}"),
                            plantilla.index('<div class="cm-composer" id="chat-footer"'), ruta)
            for fuera in ('offline-overlay', 'alert-sesion-pausada', 'btn-cambiar-sesion-pausada', 'PAUSADA'):
                self.assertNotIn(fuera, plantilla, ruta)
            self.assertIn("cuenta_en_pausa === true || !_SESION_ACTIVA", plantilla, ruta)
            self.assertIn("$('#aviso-cuenta-en-pausa').removeClass('d-none');", plantilla, ruta)

    def test_la_pausa_se_lee_en_la_lista_antes_de_abrir_una_conversacion(self):
        aviso = leer('whatsapp/templates/whatsapp/bandeja/_aviso_pausa.html')
        self.assertIn('class="cs-bandeja-pausa{% if not sesion_seleccionada or sesion_seleccionada.activo %} d-none{% endif %}"', aviso)
        for ruta in self.LISTADOS:
            plantilla = leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}')
            self.assertIn('{% if not sesion.activo %}En pausa · {{ sesion.nombre|default:sesion.numero }}', plantilla, ruta)
            self.assertNotIn('· en pausa{% endif %})', plantilla, ruta)
            self.assertIn('role="img" aria-label="{% if sesion_seleccionada.activo %}Cuenta activa{% else %}Cuenta en pausa{% endif %}"', plantilla, ruta)
            self.assertIn('title="{% if sesion_seleccionada.activo %}Cuenta activa{% else %}Cuenta en pausa{% endif %}"', plantilla, ruta)
            self.assertIn(".attr({'aria-label': _SESION_ACTIVA ? 'Cuenta activa' : 'Cuenta en pausa', 'title': _SESION_ACTIVA ? 'Cuenta activa' : 'Cuenta en pausa'});",
                          plantilla, ruta)
            self.assertIn("$('#aviso-cuenta-en-pausa').toggleClass('d-none', _SESION_ACTIVA);", plantilla, ruta)

    def test_los_mensajes_no_ofrecen_editar_eliminar_ni_reenviar_en_pausa(self):
        mensajes = leer('whatsapp/templates/whatsapp/conversaciones/mensajes_partial.html')
        enviado = leer('whatsapp/templates/whatsapp/conversaciones/mensaje_enviado_partial.html')
        for plantilla, sesion in ((mensajes, 'conversacion.sesion'), (enviado, 'mensaje.conversacion.sesion')):
            self.assertIn(f'{{% if {sesion}.activo and not mensaje.eliminado and caps.editar or {sesion}.activo and not mensaje.eliminado '
                          'and caps.eliminar %}', plantilla)
            reenviar = plantilla.index('btn-reenviar')
            self.assertIn(f'{{% if {sesion}.activo %}}', plantilla[plantilla.rindex("{% if mensaje.estado_envio == 'fallido' %}", 0, reenviar):reenviar])

    def test_los_menus_rapidos_y_tomar_no_se_ofrecen_en_pausa(self):
        listado = leer('whatsapp/templates/whatsapp/conversaciones/listado.html')
        self.assertIn("if (!sesionId || !bar || $('#sesion-selector option:selected').data('activo') !== true) {", listado)
        item = leer('whatsapp/templates/whatsapp/conversaciones/conversacion_item.html')
        self.assertIn('and not conversacion.asignado_a and conversacion.sesion.activo %}', item)

    def test_todas_corrige_el_texto_y_marca_las_cuentas_en_pausa(self):
        todas = leer('whatsapp/templates/whatsapp/bandeja/todas.html')
        self.assertNotIn('por el misma red', todas)
        self.assertIn('donde la respondes por la misma red.', todas)
        self.assertIn('{{ cuenta.texto }}</option>', todas)
        self.assertIn('{% if fila.en_pausa %}<span class="ci-badge cs-bandeja-pausa-marca"', todas)
        self.assertIn('{% if conversacion.no_leidos and not fila.en_pausa %}<span class="ci-unread">', todas)
        item = leer('whatsapp/templates/whatsapp/conversaciones/conversacion_item.html')
        self.assertIn('{% if no_leidos > 0 and conversacion.sesion.activo %}', item)

    def test_pildoras_y_pestanas_activas_en_azul_relleno_sin_celeste_ni_contorno(self):
        css = leer('static/css/whatsapp/bandeja.css')

        def regla(selector):
            return re.search(re.escape(selector) + r' \{([^}]*)\}', css).group(1)

        azul = 'var(--fc-btn-primario, #2563eb)'
        for selector in ('.chat-filtro.active', '.cs-tabs[data-bandeja] .cs-tab-btn.active:not(.cs-tab-caducadas)'):
            cuerpo = regla(selector)
            self.assertIn(f'background: {azul};', cuerpo, selector)
            self.assertIn(f'border-color: {azul};', cuerpo, selector)
            self.assertIn('color: var(--fc-btn-primario-texto, #ffffff);', cuerpo, selector)
        self.assertIn(f'background: {azul};', regla('.chat-filtro-contador'))
        chip = regla('.chat-sidebar .cs-chip.active:not(.cs-chip-alert),\n.chat-sidebar .cs-chip.active:not(.cs-chip-alert):hover')
        self.assertIn(f'background: {azul};', chip)
        self.assertIn(f'border-color: {azul};', chip)
        self.assertIn('color: var(--fc-btn-primario-texto, #ffffff);', chip)
        self.assertIn('box-shadow: none;', chip)
        self.assertIn(f'background: {azul};', regla('.chat-sidebar .ci-unread'))
        self.assertIn('color: var(--fc-btn-primario-texto, #ffffff);', regla('.chat-sidebar .ci-unread'))
        for fuera in ('--chat-acento)', '--chat-acento-suave', '--chat-acento-rgb', 'var(--bs-', '#00cdff', 'outline-'):
            for selector in ('.chat-filtro.active', '.chat-filtro-contador', '.cs-tabs[data-bandeja] .cs-tab-btn.active:not(.cs-tab-caducadas)',
                             '.cs-tabs[data-bandeja] .cs-tab-btn.active .cs-tab-total', '.chat-sidebar .ci-unread',
                             '.chat-sidebar .cs-chip.active:not(.cs-chip-alert),\n.chat-sidebar .cs-chip.active:not(.cs-chip-alert):hover'):
                self.assertNotIn(fuera, regla(selector), (selector, fuera))
        componentes = leer('static/css/core/componentes.css')
        self.assertIn('--fc-btn-primario: #2563eb;', componentes)
        self.assertGreaterEqual(contraste('#ffffff', '#2563eb'), 4.5)
        self.assertGreaterEqual(contraste('#2563eb', '#ffffff'), 4.5)
        self.assertGreaterEqual(contraste('#B91C1C', '#ffffff'), 4.5)

    def test_el_aviso_y_la_marca_cumplen_contraste_y_tacto(self):
        css = leer('static/css/whatsapp/bandeja.css')
        for selector in ('.cs-bandeja-pausa-marca', '.cs-bandeja-pausa-icono'):
            cuerpo = re.search(re.escape(selector) + r' \{([^}]*)\}', css).group(1)
            fondo = re.search(r'background:\s*(#[0-9a-fA-F]{6})', cuerpo).group(1)
            texto = re.search(r'(?:^|\s)color:\s*(#[0-9a-fA-F]{6})', cuerpo).group(1)
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, selector)
        escritorio = css.index('@media (min-width: 992px)')
        tactil, compacto = css[:escritorio], css[escritorio:]
        self.assertIn('padding: 12px 0;', re.search(r'\.cs-bandeja-pausa a \{([^}]*)\}', tactil).group(1))
        self.assertIn('font-size: 1rem;', re.search(r'\.cs-bandeja-pausa \{([^}]*)\}', tactil).group(1))
        self.assertIn('padding: 0;', re.search(r'\.cs-bandeja-pausa a \{([^}]*)\}', compacto).group(1))
        self.assertIn('font-size: .9rem;', re.search(r'\.cs-bandeja-pausa \{([^}]*)\}', compacto).group(1))
        sin_mascara = re.sub(r'(?:-webkit-)?mask-image:[^;]*;', '', css)
        for prohibido in ('#00cdff', 'bg-info', 'btn-outline', 'backdrop-filter', 'linear-gradient', '!important'):
            self.assertNotIn(prohibido, sin_mascara)
            self.assertNotIn(prohibido, leer('whatsapp/templates/whatsapp/bandeja/_aviso_pausa.html'))

    def test_en_celular_caben_todas_las_redes_y_la_cuenta_va_en_su_fila(self):
        css = leer('static/css/whatsapp/bandeja.css')
        tablet = css[css.index('@media (max-width: 991.98px)'):css.index('@media (max-width: 767.98px)')]
        celular = css[css.index('@media (max-width: 767.98px)'):]

        def regla(bloque, selector):
            return re.search(r'\n    ' + re.escape(selector) + r' \{([^}]*)\}', bloque).group(1)

        nombre = regla(tablet, '.chat-filtro:not(.active) > span:not(.chat-filtro-contador)')
        for declaracion in ('position: absolute;', 'width: 1px;', 'height: 1px;', 'overflow: hidden;', 'clip-path: inset(50%);'):
            self.assertIn(declaracion, nombre)
        self.assertNotIn('display: none', nombre)
        self.assertIn('position: relative;', regla(tablet, '.chat-filtro'))
        pildora = regla(celular, '.chat-filtro')
        self.assertIn('height: 44px;', pildora)
        self.assertIn('min-width: 44px;', pildora)
        self.assertIn('flex-wrap: wrap;', regla(celular, '.chat-filtros'))
        tira = regla(celular, '.chat-filtros-redes')
        self.assertIn('flex: 1 0 100%;', tira)
        self.assertIn('padding-right: 16px;', tira)
        self.assertIn('mask-image: linear-gradient(to right, #000000 calc(100% - 16px), transparent);', tira)
        cuenta = regla(celular, '.chat-filtros-cuenta')
        self.assertIn('flex: 1 0 100%;', cuenta)
        self.assertIn('max-width: none;', cuenta)
        selector = regla(celular, '.chat-filtros-cuenta .cs-session-select')
        self.assertIn('height: 44px;', selector)
        self.assertIn('font-size: 1rem;', selector)
        self.assertIn('--chat-navbar-h: 154px;', regla(celular, '.chat-app-body:has(.chat-filtros-redes):not(.chat-mobile-open)'))
        self.assertIn('--chat-navbar-h: 104px;', regla(celular, '.chat-app-body:has(.chat-filtros):not(.chat-mobile-open)'))
        base = re.search(r'\n\.chat-filtros-cuenta \{([^}]*)\}', css).group(1)
        self.assertIn('flex: 1 1 120px;', base)
        self.assertIn('max-width: 220px;', base)

    def test_todas_las_plantillas_cargan_la_version_nueva_de_la_hoja(self):
        for ruta in ('bandeja/todas.html', 'bandeja/sin_canales.html', 'comentarios/listado.html') + tuple(
                f'conversaciones/{nombre}' for nombre in self.LISTADOS):
            plantilla = leer(f'whatsapp/templates/whatsapp/{ruta}')
            self.assertIn('/static/css/whatsapp/bandeja.css?v1.3', plantilla, ruta)
            for vieja in ('bandeja.css?v1.1', 'bandeja.css?v1.2'):
                self.assertNotIn(vieja, plantilla, ruta)

    def test_lo_nuevo_no_trae_comentarios_ni_estilos_en_linea(self):
        aviso = leer('whatsapp/templates/whatsapp/bandeja/_aviso_pausa.html')
        for prohibido in ('<!--', '{#', '<style', 'style=', '{% static', '{% load static'):
            self.assertNotIn(prohibido, aviso)
        css = leer('static/css/whatsapp/bandeja.css')
        self.assertNotIn('/*', css)
        for voseo in ('podés', 'reactivala', 'Reactivala', 'tenés', 'querés'):
            self.assertNotIn(voseo, aviso)
