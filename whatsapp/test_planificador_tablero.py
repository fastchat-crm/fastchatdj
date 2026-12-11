"""Pruebas del Tablero de contenido del planificador (`/publicaciones/planificador/?pestana=tablero`): pestañas por lo
que toca hacer (Para revisar, Necesitan arreglo con los borradores vencidos y las piezas con error, Programadas,
Publicándose solo cuando hay, Publicadas), una sola acción azul por tarjeta, aviso de lo que falta corregir, qué falló en
cada red, colores de programada y publicada, el detalle con Aprobar arriba, filtros, "Crear con IA" en la cabecera,
enlaces a la red y a los comentarios solo en las publicadas, URL de antes, alcance por usuario y consultas acotadas. Base SQLite en memoria y nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_tablero
"""
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, TestCase, override_settings  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from whatsapp import planificador  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
URL = '/publicaciones/planificador/'
MEDIOS = tempfile.mkdtemp(prefix='planificador_tablero_pruebas_')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIOS)
class TableroTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.supervisor = Usuario.objects.create(username='supervisor', email='sup@ejemplo.com', is_staff=True)
        cls.asesor = Usuario.objects.create(username='asesor', email='asesor@ejemplo.com', is_staff=True)
        cls.ajeno = Usuario.objects.create(username='ajeno', email='ajeno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram', cls.dueno)
        cls.fb = cls.sesion('Café Aurora', 'messenger', cls.dueno)
        cls.otra = cls.sesion('Otra marca', 'instagram', cls.ajeno)
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.supervisor, rol='supervisor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.ig, usuario=cls.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=cls.fb, usuario=cls.asesor, rol='asesor')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.supervisor, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)
        cls.comentarios = Group.objects.create(name='Comentarios')
        modulos = GroupModulo.objects.get_or_create(group=cls.comentarios)[0].modulos
        modulos.add(Modulo.objects.create(url='/instagram/comentarios/', nombre='Comentarios de Instagram'))
        modulos.add(Modulo.objects.create(url='/facebook/comentarios/', nombre='Comentarios de Facebook'))

    @classmethod
    def sesion(cls, nombre, proveedor, usuario):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=usuario,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p', access_token='ficticio',
                                           webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='ficticio',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def pieza(self, titulo, estado='borrador', sesiones=None, destino=None, enlace='', id_externo='', tipo='publicacion',
              creador=None, horas=3, error_codigo=''):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto=f'Texto de {titulo}', tipo=tipo,
                                                     programada_para=datetime.now() + timedelta(hours=horas),
                                                     usuario_creacion=creador or self.dueno)
        for numero, sesion in enumerate(sesiones or (self.fb,)):
            DestinoPublicacion.objects.create(
                publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor],
                estado=destino or {'borrador': 'pendiente', 'programada': 'pendiente'}.get(estado, estado),
                enlace_publicado=enlace, id_externo=f'{id_externo}{numero}' if id_externo else '', error_codigo=error_codigo)
        if estado != 'borrador':
            pieza.estado, pieza.aprobada_por, pieza.aprobada_en = estado, self.dueno, datetime.now() - timedelta(days=1)
            pieza.huella_aprobada = planificador.huella(pieza)
            pieza.save()
        return pieza

    def entrar(self, usuario):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente

    def tablero(self, usuario=None, **consulta):
        respuesta = self.entrar(usuario or self.dueno).get(URL, {'pestana': 'tablero', **consulta})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def lista(self, respuesta):
        return [p.titulo for p in respuesta.context['piezas']]

    def totales(self, respuesta):
        return {t.clave: t.total for t in respuesta.context['pestanas_tablero']}

    def tarjeta(self, html, titulo):
        inicio = html.index(f'>{titulo}</a></h3>')
        return html[html.rindex('<article', 0, inicio):html.index('</article>', inicio)]

    def test_pestanas_por_lo_que_toca_hacer(self):
        self.pieza('Borrador uno')
        self.pieza('Borrador vencido', horas=-2)
        self.pieza('Programada uno', 'programada')
        self.pieza('Publicada uno', 'publicada', horas=-5)
        respuesta = self.tablero()
        self.assertEqual(respuesta.context['filtros']['estado'], '')
        self.assertEqual(self.lista(respuesta), ['Borrador vencido', 'Borrador uno', 'Programada uno', 'Publicada uno'])
        self.assertEqual(self.totales(respuesta), {'revisar': 1, 'arreglar': 1, 'programada': 1, 'publicada': 1})
        self.assertEqual(respuesta.context['pildora_todas'].total, 4)
        self.assertEqual([t.nombre for t in respuesta.context['pestanas_tablero']],
                         ['Necesitan arreglo', 'Para revisar', 'Programadas', 'Publicadas'])
        html = respuesta.content.decode()
        for marca in ('id="pl-tablero"', 'class="pl-pildoras"', 'id="pl-pestana-todas" href="?pestana=tablero" aria-current="page"',
                      'id="pl-pestana-revisar" href="?pestana=tablero&amp;estado=revisar">',
                      'pl-pildora-total pl-pestana-alerta">1<', 'pl-pildora-total pl-pestana-pendiente">1<'):
            self.assertIn(marca, html)
        for viejo in ('id="pl-franja"', 'pl-columnas', 'class="pl-alerta"', 'esperan tu aprobación', 'id="pl-pestana-publicando"'):
            self.assertNotIn(viejo, html)
        self.pieza('Publicando uno', 'publicando', horas=-1)
        self.pieza('Error uno', 'error', error_codigo='formato', horas=-3)
        arreglar = self.tablero(estado='arreglar')
        self.assertEqual(self.lista(arreglar), ['Borrador vencido', 'Error uno'])
        html = arreglar.content.decode()
        self.assertIn('Falta corregir: La hora ya pasó: elige una nueva.', self.tarjeta(html, 'Borrador vencido'))
        self.assertIn('Formato rechazado', self.tarjeta(html, 'Error uno'))
        self.assertIn('id="pl-pestana-publicando"', html)
        self.assertEqual(self.lista(self.tablero(estado='publicando')), ['Publicando uno'])
        self.assertEqual(self.lista(self.tablero(estado='error')), ['Borrador vencido', 'Error uno'])
        self.assertEqual(self.lista(self.tablero(estado='borrador')), ['Borrador uno'])

    def test_sin_borradores_entra_en_lo_que_hay(self):
        self.pieza('Error uno', 'error', error_codigo='formato', horas=-3)
        self.pieza('Programada uno', 'programada')
        self.assertEqual(self.tablero().context['filtros']['estado'], '')
        self.assertEqual(self.lista(self.tablero()), ['Error uno', 'Programada uno'])
        PublicacionProgramada.objects.filter(titulo='Error uno').delete()
        self.assertEqual(self.lista(self.tablero()), ['Programada uno'])
        PublicacionProgramada.objects.all().delete()
        vacio = self.tablero()
        self.assertEqual(vacio.context['filtros']['estado'], '')
        self.assertIn('Todavía no hay piezas. Crea la primera con IA o a mano', vacio.content.decode())
        self.pieza('Programada dos', 'programada')
        self.assertIn('No hay borradores esperando tu aprobación.', self.tablero(estado='revisar').content.decode())
    def test_cada_red_con_error_dice_que_fallo_y_como_arreglarlo(self):
        pieza = self.pieza('Sin permiso', 'error', sesiones=(self.ig, self.fb), horas=-2)
        ig, fb = pieza.destinos.get(red='instagram'), pieza.destinos.get(red='facebook')
        ig.estado, ig.error_codigo, ig.error_detalle = 'error', 'permiso', 'La app no tiene instagram_content_publish.'
        ig.save()
        fb.estado, fb.enlace_publicado = 'publicada', 'https://www.facebook.com/ok'
        fb.save()
        tarjeta = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Sin permiso')
        self.assertIn('aria-hidden="true"></i>Instagram · Café Aurora IG:</strong> Falta un permiso', tarjeta)
        self.assertIn('La app no tiene instagram_content_publish.', tarjeta)
        self.assertIn(f'href="/whatsapp/sesiones/?revisar={self.ig.pk}#cuenta-{self.ig.pk}">Abrir en Conexiones</a>', tarjeta)
        self.assertIn('En Facebook sí salió.', tarjeta)
    def test_fecha_y_hora_primero_con_cuanto_falta(self):
        from whatsapp.view_planificador import cuando_relativo
        ahora = datetime(2026, 12, 4, 10, 0)
        casos = ((timedelta(seconds=20), 'ahora'), (timedelta(minutes=25), 'en 25 min'), (timedelta(hours=5), 'en 5 h'),
                 (timedelta(hours=-30), 'hace 30 h'), (timedelta(days=-6), 'hace 6 días'), (timedelta(days=3), 'en 3 días'))
        for diferencia, texto in casos:
            self.assertEqual(cuando_relativo(ahora + diferencia, ahora), texto)
        self.pieza('Vencida', horas=-50)
        self.pieza('Programada', 'programada', horas=5)
        vencida = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Vencida')
        self.assertIn('class="pl-chip-estado pl-estado-error">Necesita arreglo<', vencida)
        self.assertIn('>hace 2 días · Creó dueno</span>', vencida)
        self.assertLess(vencida.index('pl-pieza-titulo'), vencida.index('pl-pieza-estado'))
        programada = self.tarjeta(self.tablero(estado='programada').content.decode(), 'Programada')
        self.assertIn('class="pl-chip-estado pl-estado-programada">Programada<', programada)
        self.assertRegex(programada, r'>en (4|5) h · Aprobó dueno</span>')

    def test_pendientes_para_el_aviso_de_publicaciones(self):
        from whatsapp.view_publicaciones_unificadas import pendientes_planificador
        rutas = {'/publicaciones/'}
        self.assertIsNone(pendientes_planificador(self.dueno, rutas))
        self.pieza('Para revisar')
        self.pieza('Programada', 'programada')
        self.pieza('Publicada', 'publicada', horas=-5)
        aviso = pendientes_planificador(self.dueno, rutas)
        self.assertEqual((aviso['total'], aviso['revisar'], aviso['arreglar'], aviso['programada'], aviso['urgente']),
                         (2, 1, 0, 1, False))
        self.assertEqual(aviso['url'], '/publicaciones/planificador/?pestana=tablero&estado=revisar')
        self.pieza('Vencida', horas=-2)
        aviso = pendientes_planificador(self.dueno, rutas)
        self.assertEqual((aviso['total'], aviso['arreglar'], aviso['urgente']), (3, 1, True))
        self.assertEqual(aviso['url'], '/publicaciones/planificador/?pestana=tablero&estado=arreglar')
        self.assertIsNone(pendientes_planificador(self.ajeno, rutas))
        self.assertIsNone(pendientes_planificador(self.dueno, {'/instagram/publicaciones/'}))

    def test_lo_que_el_panel_avisa_para_atender(self):
        from whatsapp.view_planificador import para_atender
        self.assertIsNone(para_atender(self.dueno, None))
        self.pieza('Al día')
        self.pieza('Vencida', horas=-30)
        self.pieza('Con error', 'error', error_codigo='permiso', horas=-2)
        aviso = para_atender(self.dueno, {'/publicaciones/'})
        self.assertEqual((aviso.total, aviso.mas), (2, 0))
        self.assertEqual([(p.titulo, p.motivo) for p in aviso.piezas],
                         [('Con error', 'Falta un permiso'), ('Vencida', 'La hora ya pasó')])
        self.assertEqual(aviso.piezas[1].relativo, 'hace 30 h')
        self.assertEqual(aviso.url, '/publicaciones/planificador/?pestana=tablero&estado=arreglar')
        self.assertTrue(aviso.piezas[0].url.endswith(f'&pieza={aviso.piezas[0].id}#pl-detalle'))
        for numero in range(5):
            self.pieza(f'Vieja {numero}', horas=-100 - numero)
        self.assertEqual((para_atender(self.dueno, None).total, para_atender(self.dueno, None).mas), (7, 2))
        self.assertIsNone(para_atender(self.ajeno, None))
        self.assertIsNone(para_atender(self.dueno, {'/instagram/'}))
        plantilla = ''.join(open(os.path.join(RAIZ, ruta), encoding='utf-8').read()
                            for ruta in ('templates/seguridad/index.html', 'templates/seguridad/panel/_ahora.html'))
        for marca in ('id="modalPublicacionesAtender"', 'data-bs-target="#modalPublicacionesAtender"',
                      'href="{{ publicaciones_atender.url }}"', 'href="{{ p.url }}"', "window.sessionStorage"):
            self.assertIn(marca, plantilla)

    def test_la_hora_necesita_margen_para_aprobar_y_al_guardar_se_abre_el_detalle(self):
        pieza = self.pieza('Vencida', horas=-3)
        cliente = self.entrar(self.dueno)
        datos = {'action': 'guardar', 'pieza': pieza.pk, 'titulo': 'Vencida', 'texto': 'Texto', 'tipo': 'publicacion',
                 'cuentas': [self.fb.pk], 'pestana': 'tablero'}
        justa = cliente.post(f'{URL}?pestana=tablero&estado=arreglar', {
            **datos, 'programada_para': (datetime.now() + timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M')})
        self.assertEqual(justa.status_code, 200)
        self.assertIn(planificador.TEXTO_MARGEN_APROBAR, justa.content.decode())
        buena = cliente.post(f'{URL}?pestana=tablero&estado=arreglar', {
            **datos, 'programada_para': (datetime.now() + timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M')})
        self.assertEqual(buena['Location'], f'{URL}?pestana=tablero&estado=revisar&pieza={pieza.pk}')
        detalle = cliente.get(buena['Location']).content.decode()
        self.assertIn('value="aprobar"', detalle)
        self.assertIn('Vencida', self.tarjeta(detalle, 'Vencida'))

    def test_fila_con_fecha_de_publicar_y_de_creacion(self):
        pieza = self.pieza('Con fechas', horas=26)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(fecha_registro=datetime(2026, 11, 30, 9, 15))
        self.dueno.first_name = 'Hector'
        self.dueno.save()
        fila = self.tarjeta(self.tablero().content.decode(), 'Con fechas')
        self.assertIn('class="pl-pieza-cuando"', fila)
        self.assertIn('Creada lun 30 nov · 09:15 por Hector', fila)
        self.assertLess(fila.index('pl-pieza-titulo'), fila.index('pl-pieza-estado'))

    def test_error_parcial_dice_donde_salio_y_donde_fallo(self):
        pieza = self.pieza('Salio a medias', 'error', sesiones=(self.fb, self.ig), horas=-16)
        pieza.destinos.filter(sesion=self.fb).update(estado='publicada', id_externo='77', publicada_en=datetime.now())
        pieza.destinos.filter(sesion=self.ig).update(estado='error', error_codigo='formato')
        fila = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Salio a medias')
        self.assertIn('Publicada en 1 de 2 · 1 con error', fila)
        self.assertNotIn('pl-cuando-hora', fila)
        largo = 'Instagram rechazó la imagen o el texto (código 9007): revisa el formato. Detalle de Meta: Media ID is not available. ' * 2
        pieza.destinos.filter(sesion=self.ig).update(error_detalle=largo)
        fila = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Salio a medias')
        self.assertIn('Ver el error completo', fila)
        self.assertIn(f'<span class="pl-fallo-detalle pl-fallo-entero">{largo}</span>', fila)

    def test_publicada_con_hora_real_y_ver_todo(self):
        pieza = self.pieza('Ya salio', 'publicada', sesiones=(self.ig, self.fb), id_externo='9', horas=-1)
        real = (datetime.now() - timedelta(minutes=20)).replace(second=0, microsecond=0)
        pieza.destinos.update(publicada_en=real)
        fila = self.tarjeta(self.tablero(estado='publicada').content.decode(), 'Ya salio')
        self.assertIn('class="pl-chip-estado pl-estado-publicada">Publicada<', fila)
        self.assertNotIn('Publicada para', fila)
        self.assertIn(f'<strong>{real:%H:%M}</strong>', fila)
        self.assertIn('>hace 20 min · Aprobó dueno</span>', fila)
        self.assertIn('>Ver todo</a>', fila)

    def test_historia_publicada_con_respuestas(self):
        from whatsapp.models import Contacto, ConversacionWhatsApp, InteraccionHistoria, MensajeWhatsApp
        historia = self.pieza('Historia viva', 'publicada', sesiones=(self.ig,), id_externo='st', tipo='historia', horas=-1)
        sola = self.pieza('Historia sola', 'publicada', sesiones=(self.ig,), id_externo='otra', tipo='historia', horas=-2)
        contacto = Contacto.objects.create(sesion=self.ig, contacto_numero='u9', from_number='u9@s.whatsapp.net',
                                           contacto_nombre='Ana', canal='instagram', external_id='u9')
        conversacion = ConversacionWhatsApp.objects.create(contacto=contacto)
        for minutos in (5, 1):
            mensaje = MensajeWhatsApp.objects.create(conversacion=conversacion, remitente='u9', mensaje='hola',
                                                     fecha=datetime.now() - timedelta(minutes=minutos))
            InteraccionHistoria.objects.create(mensaje=mensaje, id_historia='st0')
        self.dueno.groups.add(self.comentarios)
        html = self.tablero(estado='publicada').content.decode()
        viva = self.tarjeta(html, 'Historia viva')
        self.assertIn('2 respuestas</a>', viva)
        self.assertIn('href="/conversaciones/?conv=', viva)
        self.assertNotIn('>Comentarios</a>', viva)
        self.assertIn('Sin respuestas todavía', self.tarjeta(html, 'Historia sola'))
        detalle = self.tablero(estado='publicada', pieza=historia.pk).content.decode()
        self.assertIn('Ver las 2 respuestas a la historia', detalle)
        self.assertTrue(sola.pk)

    def test_publicar_ahora_queda_con_la_hora_actual_y_lanza_la_tarea(self):
        from whatsapp import planificador_publicar
        pieza = self.pieza('Ahora mismo', horas=-1)
        cliente = self.entrar(self.dueno)
        with mock.patch.object(planificador_publicar, 'lanzar_publicacion') as lanzar:
            with self.captureOnCommitCallbacks(execute=True):
                cliente.post(URL, {'action': 'cambiar_hora', 'pieza': pieza.pk, 'pestana': 'tablero', 'ya': '1'})
        pieza.refresh_from_db()
        self.assertEqual(pieza.estado, 'programada')
        self.assertLessEqual(pieza.programada_para, datetime.now())
        self.assertGreater(pieza.programada_para, datetime.now() - timedelta(minutes=1))
        self.assertEqual(pieza.huella_aprobada, planificador.huella(pieza))
        lanzar.assert_called_once_with()
        otra = self.pieza('Solo la hora', horas=-1)
        with mock.patch.object(planificador_publicar, 'lanzar_publicacion') as lanzar:
            with self.captureOnCommitCallbacks(execute=True):
                cliente.post(URL, {'action': 'cambiar_hora', 'pieza': otra.pk, 'pestana': 'tablero', 'aprobar': '1',
                                   'programada_para': (datetime.now() + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')})
        lanzar.assert_not_called()

    def test_lanzar_publicacion_usa_el_candado_del_cron(self):
        from whatsapp import planificador_publicar
        with mock.patch('subprocess.Popen') as popen, mock.patch('threading.Thread'):
            self.assertTrue(planificador_publicar.lanzar_publicacion())
        orden = popen.call_args[0][0]
        self.assertEqual(orden[:3], ['/usr/bin/flock', '-n', planificador_publicar.CANDADO_TAREA])
        self.assertTrue(orden[-1].endswith('cron_jobs/publicar_programadas.py'))
        self.assertTrue(popen.call_args[1]['start_new_session'])

    def test_calendario_con_filtros_y_cambiar_hora(self):
        pendiente = self.pieza('Pendiente cal', horas=2, sesiones=(self.fb,))
        programada = self.pieza('Programada cal', 'programada', horas=3, sesiones=(self.ig,))
        cliente = self.entrar(self.dueno)
        html = cliente.get(URL, {'pestana': 'plan', 'ver': 'pendientes',
                                 'semana': f'{pendiente.programada_para:%Y-%m-%d}'}).content.decode()
        self.assertIn('Pendiente cal', html)
        self.assertNotIn('Programada cal', html)
        self.assertIn('<option value="pendientes" selected', html)
        html = cliente.get(URL, {'pestana': 'plan', 'red': 'instagram',
                                 'semana': f'{programada.programada_para:%Y-%m-%d}'}).content.decode()
        self.assertIn('Programada cal', html)
        self.assertNotIn('Pendiente cal', html)
        self.assertIn('Quitar filtros', html)
        self.assertIn('&amp;red=instagram', html)
        detalle = cliente.get(URL, {'pestana': 'plan', 'pieza': pendiente.pk}).content.decode()
        self.assertIn(f'id="pl-hora-modal-{pendiente.pk}-detalle"', detalle)
        self.assertIn('<input type="hidden" name="pestana" value="plan">', detalle)
        self.assertIn('name="volver" value="vista=semana', detalle)
        nueva = (datetime.now() + timedelta(hours=5)).replace(second=0, microsecond=0)
        respuesta = cliente.post(URL, {'action': 'cambiar_hora', 'pieza': pendiente.pk, 'pestana': 'plan', 'aprobar': '1',
                                       'volver': 'vista=semana&semana=2026-12-07&red=instagram&malo=1',
                                       'programada_para': nueva.strftime('%Y-%m-%dT%H:%M')})
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=plan&vista=semana&semana=2026-12-07&red=instagram')
        pendiente.refresh_from_db()
        self.assertEqual((pendiente.estado, pendiente.programada_para), ('programada', nueva))

    def test_programada_trae_su_hora_en_el_modal(self):
        pieza = self.pieza('Con su hora', 'programada', horas=4)
        fila = self.tarjeta(self.tablero(estado='programada').content.decode(), 'Con su hora')
        self.assertIn(f'value="{pieza.programada_para:%Y-%m-%dT%H:%M}"', fila)

    def test_nueva_con_tipo_elegido(self):
        html = self.tablero(nueva=1, tipo='historia').content.decode()
        self.assertRegex(html, r'id="pl-tipo-historia" value="historia" data-pl-tipo-nombre="[^"]+" checked')
        html = self.tablero(nueva=1, tipo='otra').content.decode()
        self.assertRegex(html, r'id="pl-tipo-publicacion" value="publicacion" data-pl-tipo-nombre="[^"]+" checked')

    def test_programada_vencida_dice_publicando_sin_botones(self):
        self.pieza('Ya toca', 'programada', horas=-0.05)
        self.pieza('Mas tarde', 'programada', horas=3)
        html = self.tablero(estado='programada').content.decode()
        toca = self.tarjeta(html, 'Ya toca')
        self.assertIn('Publicando… en unos segundos aparece en Publicadas', toca)
        self.assertIn('publicando ahora', toca)
        self.assertNotIn('Publicar ahora', toca)
        self.assertNotIn('pl-modal-hora', toca)
        tarde = self.tarjeta(html, 'Mas tarde')
        self.assertNotIn('pl-saliendo', tarde)
        self.assertIn('pl-modal-hora', tarde)

    def test_cambiar_hora_rapido_y_aprobar(self):
        vencida = self.pieza('Solo la hora', horas=-3)
        fila = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Solo la hora')
        self.assertIn('<button type="button" class="btn pl-btn btn-primary" data-bs-toggle="modal" data-bs-target="#pl-hora-modal-%d"><i class="fa fa-clock me-2" aria-hidden="true"></i>Cambiar fecha y hora</button>' % vencida.pk, fila)
        self.assertIn('class="modal fade pl-modal-hora" id="pl-hora-modal-%d"' % vencida.pk, fila)
        self.assertIn('pone la fecha y hora actual, la aprueba y sale en este momento', fila)
        self.assertIn('value="cambiar_hora"', fila)
        self.assertIn('name="aprobar" value="1"', fila)
        self.assertIn('class="dropdown-item" href="?pestana=tablero&amp;estado=arreglar&amp;editar=', fila)
        cliente = self.entrar(self.dueno)
        datos = {'action': 'cambiar_hora', 'pieza': vencida.pk, 'pestana': 'tablero'}
        cerca = (datetime.now() + timedelta(minutes=3)).strftime('%Y-%m-%dT%H:%M')
        cliente.post(f'{URL}?pestana=tablero&estado=arreglar', {**datos, 'programada_para': cerca})
        self.assertEqual(PublicacionProgramada.objects.get(pk=vencida.pk).programada_para < datetime.now(), True)
        self.assertIn(planificador.TEXTO_MARGEN_APROBAR, cliente.get(f'{URL}?pestana=tablero&estado=arreglar').content.decode())
        nueva = datetime.now().replace(second=0, microsecond=0) + timedelta(hours=2)
        respuesta = cliente.post(f'{URL}?pestana=tablero&estado=arreglar',
                                 {**datos, 'programada_para': nueva.strftime('%Y-%m-%dT%H:%M'), 'aprobar': '1'})
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=tablero&estado=programada')
        pieza = PublicacionProgramada.objects.get(pk=vencida.pk)
        self.assertEqual((pieza.estado, pieza.programada_para, pieza.aprobada_por_id), ('programada', nueva, self.dueno.pk))
        self.assertEqual(pieza.huella_aprobada, planificador.huella(pieza))
        error = self.pieza('Con error vencido', 'error', error_codigo='permiso', horas=-2)
        error.destinos.update(id_contenedor='c-1')
        planificador.cambiar_hora(self.dueno, error.pk, nueva.strftime('%Y-%m-%dT%H:%M'))
        error.refresh_from_db()
        destino = error.destinos.get()
        self.assertEqual((error.estado, destino.estado, destino.error_codigo, destino.id_contenedor), ('borrador', 'pendiente', '', 'c-1'))
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.cambiar_hora(self.ajeno, vencida.pk, nueva.strftime('%Y-%m-%dT%H:%M'))
        pronto = self.pieza('Aprobar pronto', horas=-1)
        planificador.cambiar_hora(self.dueno, pronto.pk, (datetime.now() + timedelta(minutes=3)).strftime('%Y-%m-%dT%H:%M'),
                                  y_aprobar=True)
        self.assertEqual(PublicacionProgramada.objects.get(pk=pronto.pk).estado, 'programada')
        ya = self.pieza('Publicar ya', horas=-1)
        self.assertEqual(planificador.cambiar_hora(self.dueno, ya.pk, '', ya=True), planificador.TEXTO_PUBLICANDO_YA)
        ya.refresh_from_db()
        self.assertEqual(ya.estado, 'programada')
        self.assertLessEqual(ya.programada_para, datetime.now() + timedelta(minutes=3))
        self.assertIn('name="ya" value="1" class="btn btn-light pl-btn" formnovalidate', fila)
        with self.assertRaisesMessage(planificador.CambioNoPermitido, 'Elige la nueva fecha y hora.'):
            planificador.cambiar_hora(self.dueno, vencida.pk, 'ayer')
        salio = self.pieza('Ya salió', 'publicada', horas=-5)
        with self.assertRaises(planificador.CambioNoPermitido):
            planificador.cambiar_hora(self.dueno, salio.pk, nueva.strftime('%Y-%m-%dT%H:%M'))

    def test_comprobar_permisos_en_la_tarjeta(self):
        from unittest import mock
        pieza = self.pieza('Sin permiso', 'error', sesiones=(self.ig, self.fb), error_codigo='permiso', horas=-2)
        fila = self.tarjeta(self.tablero(estado='arreglar').content.decode(), 'Sin permiso')
        self.assertIn(f'data-pl-comprobar="{pieza.pk}"', fila)
        self.assertIn('>Abrir en Conexiones</a>', fila)
        self.assertNotIn('data-pl-comprobar', self.tablero(self.asesor, estado='arreglar').content.decode())
        estados = {self.ig.pk: {'funciones': [{'clave': 'publicar', 'estado': 'listo', 'faltan': []}]},
                   self.fb.pk: {'funciones': [{'clave': 'publicar', 'estado': 'falta', 'faltan': ['pages_manage_posts']}]}}
        with mock.patch('whatsapp.permisos_cuenta.permisos_de_cuenta', side_effect=lambda s, forzar=False: estados[s.pk]) as consulta:
            datos = self.entrar(self.dueno).post(URL, {'action': 'comprobar_permisos', 'pieza': pieza.pk}).json()
        self.assertTrue(all(llamada.kwargs['forzar'] for llamada in consulta.call_args_list))
        self.assertEqual((datos['error'], datos['todo_listo']), (False, False))
        self.assertEqual({f['red']: (f['listo'], f['falta']) for f in datos['filas']},
                         {'Instagram': (True, []), 'Facebook': (False, ['pages_manage_posts'])})
        estados[self.fb.pk] = {'funciones': [{'clave': 'publicar', 'estado': 'listo', 'faltan': []}]}
        with mock.patch('whatsapp.permisos_cuenta.permisos_de_cuenta', side_effect=lambda s, forzar=False: estados[s.pk]):
            datos = self.entrar(self.dueno).post(URL, {'action': 'comprobar_permisos', 'pieza': pieza.pk}).json()
        self.assertTrue(datos['todo_listo'])
        self.assertIn('Ya tiene los permisos', datos['mensaje'])
        ajeno = self.entrar(self.ajeno).post(URL, {'action': 'comprobar_permisos', 'pieza': pieza.pk}).json()
        self.assertTrue(ajeno['error'])
        self.assertEqual(PublicacionProgramada.objects.get(pk=pieza.pk).estado, 'error')

    def test_guardar_y_aprobar_en_un_paso(self):
        pieza = self.pieza('Vencida', horas=-3)
        cliente = self.entrar(self.dueno)
        hora = (datetime.now() + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M')
        datos = {'action': 'guardar', 'pieza': pieza.pk, 'titulo': 'Vencida', 'texto': 'Texto', 'tipo': 'publicacion',
                 'cuentas': [self.fb.pk], 'pestana': 'tablero', 'programada_para': hora, 'aprobar': '1'}
        pronto = cliente.post(f'{URL}?pestana=tablero', {**datos, 'programada_para': (datetime.now() + timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M')})
        self.assertEqual(pronto.status_code, 302)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(estado='borrador', aprobada_por=None)
        respuesta = cliente.post(f'{URL}?pestana=tablero&estado=arreglar', datos)
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=tablero&estado=programada')
        pieza.refresh_from_db()
        self.assertEqual((pieza.estado, pieza.aprobada_por_id), ('programada', self.dueno.pk))
        self.assertIn('Pieza guardada y aprobada', cliente.get(respuesta['Location']).content.decode())
        from unittest import mock
        with mock.patch.object(planificador, 'aprobar', side_effect=planificador.CambioNoPermitido('Falta algo.')):
            sin_imagen = cliente.post(f'{URL}?pestana=tablero&estado=programada', datos)
        self.assertEqual(sin_imagen['Location'], f'{URL}?pestana=tablero&estado=revisar&pieza={pieza.pk}')
        pieza.refresh_from_db()
        self.assertEqual(pieza.estado, 'borrador')
        self.assertIn('Se guardó como borrador, pero no se pudo aprobar', cliente.get(sin_imagen['Location']).content.decode())
        formulario = cliente.get(URL, {'pestana': 'tablero', 'nueva': '1'}).content.decode().split('id="pl-modal-pieza"')[1]
        self.assertIn('name="aprobar" value="1" class="btn pl-btn btn-primary"', formulario)
        self.assertIn('class="btn pl-btn btn-light" data-pl-guardar><i class="fa fa-floppy-disk me-2" aria-hidden="true"></i>Guardar para revisar', formulario)
        js = open(os.path.join(RAIZ, 'static/js/whatsapp/planificador.js'), encoding='utf-8').read()
        self.assertIn('evento.submitter', js)

    def test_cada_fila_dice_que_medio_lleva_y_lo_abre(self):
        from django.core.files.base import ContentFile
        from whatsapp.models import MedioPublicacion
        texto = self.pieza('Solo con texto')
        foto = self.pieza('Con foto')
        foto.imagen.save('f.jpg', ContentFile(b'jpg'))
        carrusel = self.pieza('Un carrusel', tipo='carrusel')
        for orden in range(3):
            medio = MedioPublicacion(publicacion=carrusel, orden=orden, usuario_creacion=self.dueno)
            medio.imagen.save('m.jpg', ContentFile(b'jpg'), save=False)
            medio.save()
        reel = self.pieza('Un reel', tipo='reel')
        reel.video.save('r.mp4', ContentFile(b'mp4'), save=False)
        reel.duracion_seg = 24
        reel.save()
        html = self.tablero().content.decode()
        self.assertIn('pl-medio-texto"><i class="fa fa-align-left" aria-hidden="true"></i>Solo texto<', self.tarjeta(html, 'Solo con texto'))
        con_foto = self.tarjeta(html, 'Con foto')
        self.assertIn('>Imagen<', con_foto)
        self.assertIn(f'data-fancybox="pl-tarjeta-{foto.pk}"', con_foto)
        tres = self.tarjeta(html, 'Un carrusel')
        self.assertIn('Carrusel · 3 imágenes', tres)
        self.assertEqual(tres.count(f'data-fancybox="pl-tarjeta-{carrusel.pk}"'), 3)
        video = self.tarjeta(html, 'Un reel')
        self.assertIn('Video · 24 s', video)
        self.assertIn('data-type="html5video"', video)
        self.assertIn('pl-mini-play', video)
        js = open(os.path.join(RAIZ, 'static/js/whatsapp/planificador.js'), encoding='utf-8').read()
        self.assertIn("Fancybox.bind('.pl-lista [data-fancybox^=\"pl-tarjeta-\"]'", js)

    def test_adelantar_una_programada(self):
        pieza = self.pieza('Para mañana', 'programada', horas=20)
        fila = self.tarjeta(self.tablero(estado='programada').content.decode(), 'Para mañana')
        self.assertIn('<input type="hidden" name="ya" value="1">', fila)
        self.assertIn('Publicar ahora', fila)
        self.assertIn('data-pl-confirmar="¿Publicar «Para mañana» ahora?', fila)
        self.assertIn('Guardar nueva hora', fila)
        self.assertNotIn('Solo guardar', fila)
        self.assertNotIn('name="ya" value="1"', self.tarjeta(self.tablero(self.asesor, estado='programada').content.decode(), 'Para mañana'))
        cliente = self.entrar(self.dueno)
        respuesta = cliente.post(f'{URL}?pestana=tablero&estado=programada',
                                 {'action': 'cambiar_hora', 'pieza': pieza.pk, 'pestana': 'tablero', 'ya': '1'})
        self.assertEqual(respuesta['Location'], f'{URL}?pestana=tablero&estado=programada')
        pieza.refresh_from_db()
        self.assertEqual(pieza.estado, 'programada')
        self.assertLessEqual(pieza.programada_para, datetime.now() + timedelta(minutes=3))
        self.assertEqual(pieza.huella_aprobada, planificador.huella(pieza))
        otra = (datetime.now() + timedelta(days=2)).replace(second=0, microsecond=0)
        cliente.post(f'{URL}?pestana=tablero&estado=programada', {'action': 'cambiar_hora', 'pieza': pieza.pk, 'pestana': 'tablero',
                                                                  'aprobar': '1', 'programada_para': otra.strftime('%Y-%m-%dT%H:%M')})
        pieza.refresh_from_db()
        self.assertEqual((pieza.estado, pieza.programada_para), ('programada', otra))

    def test_orden_de_cada_pestana(self):
        for numero in range(3):
            self.pieza(f'Borrador {numero}', horas=10 - numero)
        for numero in range(3):
            self.pieza(f'Publicada {numero}', 'publicada', horas=-10 + numero)
        self.assertEqual(self.lista(self.tablero(estado='revisar')), ['Borrador 2', 'Borrador 1', 'Borrador 0'])
        self.assertEqual(self.lista(self.tablero()), ['Borrador 2', 'Borrador 1', 'Borrador 0', 'Publicada 2', 'Publicada 1',
                                                      'Publicada 0'])
        self.assertEqual(self.lista(self.tablero(estado='publicada')), ['Publicada 2', 'Publicada 1', 'Publicada 0'])
    def test_cada_pestana_pagina_de_a_24(self):
        for numero in range(30):
            self.pieza(f'Borrador {numero:02d}', horas=numero + 1)
        respuesta = self.tablero()
        self.assertEqual(len(self.lista(respuesta)), 24)
        html = respuesta.content.decode()
        self.assertEqual(html.count('Mostrando registros del 1 al 24 de un total de 30 registros'), 2)
        self.assertIn('href="?pagina=2&amp;pestana=tablero"', html)
        self.assertIn('href="?pagina=2&amp;pestana=tablero&amp;estado=revisar"', self.tablero(estado='revisar').content.decode())
        self.assertNotIn('pl-paginacion', html)
        segunda = self.tablero(estado='revisar', pagina='2')
        self.assertEqual(self.lista(segunda), [f'Borrador {n:02d}' for n in range(24, 30)])
        self.assertIn('Mostrando registros del 25 al 30 de un total de 30 registros', segunda.content.decode())
        self.assertEqual(self.tablero(estado='revisar', pagina='99').context['paginacion']['pagina'], 2)
        self.assertEqual(self.tablero(estado='revisar', pagina='x').context['paginacion']['pagina'], 1)
        self.pieza('Programada uno', 'programada')
        una = self.tablero(estado='programada').content.decode()
        self.assertEqual(una.count('Mostrando registros del 1 al 1 de un total de 1 registros'), 1)
    def test_filtros_de_red_tipo_y_texto_dentro_de_la_pestana(self):
        self.pieza('Brunch en Facebook')
        self.pieza('Brunch en Instagram', sesiones=(self.ig,))
        self.pieza('Postres en las dos', 'programada', sesiones=(self.ig, self.fb))
        self.pieza('Historia de brunch', sesiones=(self.ig,), tipo='historia')
        respuesta = self.tablero(red='instagram', estado='revisar')
        self.assertEqual(self.lista(respuesta), ['Brunch en Instagram', 'Historia de brunch'])
        self.assertEqual(self.lista(self.tablero(red='instagram')), ['Brunch en Instagram', 'Postres en las dos', 'Historia de brunch'])
        self.assertEqual((self.totales(respuesta)['revisar'], self.totales(respuesta)['programada']), (2, 1))
        self.assertEqual(self.lista(self.tablero(tipo='historia')), ['Historia de brunch'])
        self.assertEqual(self.lista(self.tablero(q='brunch', red='facebook')), ['Brunch en Facebook'])
        self.assertEqual(self.lista(self.tablero(cuenta=str(self.fb.pk), estado='programada')), ['Postres en las dos'])
        filtrado = self.tablero(red='instagram', estado='programada')
        self.assertEqual(self.lista(filtrado), ['Postres en las dos'])
        pestanas = {t.clave: t for t in filtrado.context['pestanas_tablero']}
        self.assertTrue(pestanas['programada'].activa)
        self.assertEqual(pestanas['revisar'].qs, 'pestana=tablero&estado=revisar&red=instagram')
        html = filtrado.content.decode()
        self.assertIn('<option value="programada" selected>Programadas</option>', html)
        self.assertIn('Quitar filtros', html)
        self.assertIn('href="?pestana=tablero"><i class="fa fa-xmark', html)
        self.assertIn('Sin piezas con estos filtros.', self.tablero(q='nada de esto').content.decode())
        inventado = self.tablero(estado='inventado', red='myspace', tipo='x')
        self.assertEqual(self.lista(inventado), ['Brunch en Facebook', 'Brunch en Instagram', 'Postres en las dos', 'Historia de brunch'])
        self.assertNotIn('Quitar filtros', inventado.content.decode())
    def test_crear_con_ia_es_la_accion_principal(self):
        html = self.tablero().content.decode()
        cabecera = html.split('pl-cabecera-acciones')[1].split('id="pl-tablero"')[0]
        self.assertIn('class="btn pl-btn btn-primary pl-btn-ia" href="/publicaciones/generar-con-ia/"', cabecera)
        self.assertIn('Generar con IA', cabecera)
        self.assertIn('class="btn pl-btn btn-light" href="?pestana=tablero&amp;nueva=1" data-pl-modal="nueva"', cabecera)
        self.assertEqual(cabecera.count('btn-primary'), 1)
        self.assertNotIn('class="pl-pasos"', html)
        asesor = self.tablero(self.asesor).content.decode().split('pl-cabecera-acciones')[1].split('id="pl-tablero"')[0]
        self.assertNotIn('Generar con IA', asesor)
        self.assertIn('class="btn pl-btn btn-primary" href="?pestana=tablero&amp;nueva=1"', asesor)
    def test_acciones_de_la_tarjeta_segun_estado_y_permiso(self):
        borrador = self.pieza('Borrador de brunch', sesiones=(self.fb,))
        error = self.pieza('Con error', 'error', sesiones=(self.fb,), error_codigo='formato')
        html = self.tablero().content.decode()
        self.assertIn(f'href="?pestana=tablero&amp;pieza={borrador.pk}#pl-detalle" aria-label="Revisar y aprobar', html)
        arreglar = self.tablero(estado='arreglar').content.decode()
        self.assertIn('Formato rechazado', arreglar)
        self.assertRegex(arreglar, r'value="reintentar_red">\s*<input type="hidden" name="pieza" value="%d">' % error.pk)
        asesor = self.tablero(self.asesor).content.decode()
        self.assertNotIn('Revisar y aprobar', asesor)
        self.assertNotIn('value="reintentar_red"', self.tablero(self.asesor, estado='arreglar').content.decode())
        self.assertIn(f'href="?pestana=tablero&amp;pieza={borrador.pk}#pl-detalle" aria-label="Ver la pieza', asesor)
        detalle = self.tablero(pieza=borrador.pk).content.decode()
        for marca in ('id="pl-detalle"', 'id="pl-panel-titulo"', 'Revisión antes de publicar', 'value="aprobar"',
                      'name="pestana" value="tablero"', f'action="{URL}?pestana=tablero&amp;pieza={borrador.pk}"'):
            self.assertIn(marca, detalle, marca)
        aprobar = self.entrar(self.dueno).post(f'{URL}?pestana=tablero&estado=revisar&red=facebook&pieza={borrador.pk}',
                                               {'action': 'aprobar', 'pieza': borrador.pk, 'pestana': 'tablero'})
        self.assertEqual(aprobar['Location'], f'{URL}?pestana=tablero&estado=revisar&red=facebook&pieza={borrador.pk}')
        self.assertEqual(PublicacionProgramada.objects.get(pk=borrador.pk).estado, 'programada')

    def test_enlace_a_la_red_solo_https_y_solo_en_publicadas(self):
        buena = self.pieza('Publicada buena', 'publicada', sesiones=(self.ig,), enlace='https://www.instagram.com/p/abc/',
                           id_externo='1789', horas=-3)
        self.pieza('Publicada rara', 'publicada', sesiones=(self.fb,), enlace='javascript:alert(1)', horas=-4)
        self.pieza('Publicada sin https', 'publicada', sesiones=(self.fb,), enlace='http://www.facebook.com/1', horas=-5)
        self.pieza('Programada con enlace', 'programada', sesiones=(self.fb,), enlace='https://www.facebook.com/2')
        html = self.tablero(estado='publicada').content.decode() + self.tablero(estado='programada').content.decode()
        self.assertEqual(html.count('target="_blank" rel="noopener noreferrer"'), 1)
        self.assertIn('href="https://www.instagram.com/p/abc/" target="_blank" rel="noopener noreferrer" '
                      'aria-label="Ver en Instagram: Publicada buena', html)
        for prohibido in ('javascript:alert', 'http://www.facebook.com/1', 'https://www.facebook.com/2', 'Ver en Facebook'):
            self.assertNotIn(prohibido, html)
        self.assertNotIn('Comentarios</a>', html)
        self.dueno.groups.add(self.comentarios)
        html = self.tablero(estado='publicada').content.decode()
        self.assertIn(f'href="/comentarios/instagram/?criterio=17890&amp;sesion={self.ig.pk}" '
                      f'aria-label="Comentarios de {buena.titulo}', html)
        self.assertEqual(html.count('>Comentarios</a>'), 1)
        self.asesor.groups.add(self.comentarios)
        self.assertNotIn('>Comentarios</a>', self.tablero(self.asesor, estado='publicada').content.decode())

    def test_pieza_publicada_en_una_red_y_con_error_en_otra(self):
        self.dueno.groups.add(self.comentarios)
        parcial = self.pieza('Salió solo en Instagram', 'error', sesiones=(self.ig, self.fb), horas=-2)
        ig, fb = parcial.destinos.get(red='instagram'), parcial.destinos.get(red='facebook')
        ig.estado, ig.enlace_publicado, ig.id_externo = 'publicada', 'https://www.instagram.com/p/parcial/', '17895551'
        ig.publicada_en = datetime.now() - timedelta(hours=2)
        ig.save()
        fb.estado, fb.error_codigo, fb.intentos, fb.max_intentos = 'error', 'formato', 3, 5
        fb.save()
        html = self.tablero(estado='arreglar').content.decode()
        self.assertEqual(self.lista(self.tablero()), ['Salió solo en Instagram'])
        self.assertIn('href="https://www.instagram.com/p/parcial/" target="_blank" rel="noopener noreferrer" '
                      'aria-label="Ver en Instagram: Salió solo en Instagram', html)
        self.assertNotIn('Ver en Facebook', html)
        self.assertIn(f'href="/comentarios/instagram/?criterio=17895551&amp;sesion={self.ig.pk}"', html)
        self.assertIn('Intentos: 3 de 5', html)
        self.assertIn('value="reintentar_red"', html)
        detalle = self.tablero(pieza=parcial.pk).content.decode()
        panel = detalle.split('id="pl-detalle"')[1]
        self.assertIn('ID en la red: 17895551', panel)
        self.assertIn('Salió el ', panel)
        self.assertIn('href="https://www.instagram.com/p/parcial/" target="_blank" rel="noopener noreferrer"', panel)
        self.assertIn('Intentos: 3 de 5', panel)
        dos = self.pieza('Salió en las dos', 'publicada', sesiones=(self.ig, self.fb), id_externo='555',
                         enlace='https://www.facebook.com/dos', horas=-3)
        html = self.tablero(estado='publicada').content.decode()
        tarjeta = self.tarjeta(html, 'Salió en las dos')
        self.assertIn('href="/comentarios/todas/?medios=5550%2C5551" aria-label="Comentarios de Salió en las dos en todas sus redes">'
                      '<i class="fa fa-comments me-2" aria-hidden="true"></i>Comentarios</a>', tarjeta)
        self.assertIn('data-bs-toggle="dropdown"', tarjeta)
        self.assertIn('aria-label="Ver todo de la pieza Salió en las dos"', tarjeta)
        panel = self.tablero(estado='publicada', pieza=dos.pk).content.decode().split('id="pl-detalle"')[1]
        self.assertIn('Comentarios en Instagram', panel)
        self.assertIn('Comentarios en Facebook', panel)
        self.assertEqual(tarjeta.count('btn-primary'), 1)
        self.assertNotIn('Detalle', tarjeta)
        self.assertIn('pl-btn-icono pl-btn-red" href="https://www.facebook.com/dos" target="_blank" rel="noopener noreferrer" '
                      'aria-label="Ver en Facebook: Salió en las dos (Café Aurora, se abre en otra pestaña)"', tarjeta)
        self.assertNotIn('>Ver en Facebook<', tarjeta)
        programada = self.pieza('Programada sin enlace', 'programada', sesiones=(self.ig,))
        programada.destinos.update(estado='publicada', enlace_publicado='https://www.instagram.com/p/no/', id_externo='1')
        borrador = self.tablero(estado='programada', pieza=programada.pk).content.decode()
        self.assertNotIn('https://www.instagram.com/p/no/', borrador)
        self.assertIn(dos.titulo, self.tablero(estado='publicada').content.decode())

    def test_una_sola_accion_azul_por_tarjeta(self):
        self.dueno.groups.add(self.comentarios)
        self.pieza('Borrador uno', sesiones=(self.ig, self.fb))
        self.pieza('Programada uno', 'programada', sesiones=(self.ig, self.fb))
        self.pieza('Publicada una red', 'publicada', sesiones=(self.ig,), id_externo='71', enlace='https://www.instagram.com/p/x/', horas=-4)
        self.pieza('Publicada sin permiso', 'publicada', sesiones=(self.fb,), horas=-5)
        html = ''.join(self.tablero(estado=e).content.decode() for e in ('revisar', 'programada', 'publicada'))
        for titulo, azules in (('Borrador uno', 1), ('Programada uno', 0), ('Publicada una red', 1)):
            fuera = re.sub(r'<div class="modal fade pl-modal-hora".*?</form>', '', self.tarjeta(html, titulo), flags=re.S)
            self.assertEqual(fuera.count('btn-primary'), azules, titulo)
        sin_permiso = self.tarjeta(html, 'Publicada sin permiso')
        self.assertEqual(sin_permiso.count('btn-primary'), 0)
        self.assertIn('aria-label="Ver todo de la pieza Publicada sin permiso">', sin_permiso)
        una = self.tarjeta(html, 'Publicada una red')
        self.assertIn('>Comentarios</a>', una)
        self.assertIn('class="dropdown-item" href="?pestana=tablero&amp;estado=publicada&amp;pieza=', una)
        self.assertNotIn('>Detalle<', html)
        cabecera = html.split('pl-cabecera-acciones')[1].split('id="pl-tablero"')[0]
        self.assertEqual(cabecera.count('btn-primary'), 1)

    def test_tarjeta_bloqueada_avisa_que_falta_corregir(self):
        bloqueada = self.pieza('Sin imagen para Instagram', sesiones=(self.ig,))
        lista = self.pieza('Solo texto en Facebook', sesiones=(self.fb,))
        html = self.tablero().content.decode()
        tarjeta = self.tarjeta(html, 'Sin imagen para Instagram')
        self.assertIn('Falta corregir: Instagram necesita una imagen.', tarjeta)
        self.assertNotIn('Revisar y aprobar', tarjeta)
        self.assertIn(f'editar={bloqueada.pk}" data-pl-modal="editar" data-pl-pieza="{bloqueada.pk}" aria-label="Corregir', tarjeta)
        self.assertEqual(tarjeta.count('btn-primary'), 1)
        self.assertIn('Revisar y aprobar', self.tarjeta(html, 'Solo texto en Facebook'))
        self.assertNotIn('Falta corregir', self.tarjeta(html, 'Solo texto en Facebook'))
        asesor = self.tarjeta(self.tablero(self.asesor).content.decode(), 'Sin imagen para Instagram')
        self.assertNotIn('Falta corregir', asesor)
        self.assertIsNotNone(lista)

    def test_programada_en_azul_y_publicada_en_verde(self):
        self.pieza('Programada uno', 'programada', sesiones=(self.ig,))
        publicada = self.pieza('Publicada uno', 'publicada', sesiones=(self.ig,), horas=-4)
        respuesta = self.tablero()
        colores = {t.clave: t.color for t in respuesta.context['pestanas_tablero']}
        self.assertEqual((colores['programada'], colores['publicada']), ('azul', 'verde'))
        programada = PublicacionProgramada.objects.get(titulo='Programada uno')
        calendario = self.entrar(self.dueno).get(URL, {'pestana': 'plan', 'pieza': publicada.pk,
                                                       'semana': f'{programada.programada_para:%Y-%m-%d}'}).content.decode()
        self.assertIn('class="cs-etiqueta cs-et-verde">Programada<', calendario)
        panel = self.tablero(pieza=programada.pk).content.decode().split('id="pl-detalle"')[1]
        self.assertIn('cs-estado cs-azul', panel)

    def test_detalle_con_revision_y_aprobar_antes_de_la_imagen(self):
        borrador = self.pieza('Borrador de brunch', sesiones=(self.fb,))
        panel = self.tablero(pieza=borrador.pk).content.decode().split('id="pl-detalle"')[1]
        self.assertLess(panel.index('Revisión antes de publicar'), panel.index('value="aprobar"'))
        self.assertLess(panel.index('value="aprobar"'), panel.index('pl-panel-contenido'))
        self.assertLess(panel.index('value="aprobar"'), panel.index('Redes y cuentas'))
        self.assertEqual(panel.count('Revisión antes de publicar'), 1)
        programada = self.pieza('Programada', 'programada', sesiones=(self.fb,))
        otro = self.tablero(pieza=programada.pk).content.decode().split('id="pl-detalle"')[1]
        self.assertLess(otro.index('Redes y cuentas'), otro.index('Revisión antes de publicar'))

    def test_filtros_plegados_en_celular_salvo_con_filtros(self):
        self.pieza('Borrador uno')
        html = self.tablero().content.decode()
        self.assertIn('class="pl-filtros-form pl-filtros-linea" method="get"', html)
        self.assertIn('data-pl-auto', html)
        self.assertNotIn('pl-filtros-campos', html)
        self.assertNotIn('Quitar filtros', html)
        self.assertIn('Quitar filtros', self.tablero(q='uno').content.decode())

    def test_las_url_de_antes_abren_el_tablero_con_el_filtro_equivalente(self):
        pieza = self.pieza('Borrador uno')
        self.pieza('Publicada uno', 'publicada', horas=-5)
        cliente = self.entrar(self.dueno)
        for pestana, estado in (('piezas', ''), ('aprobacion', 'revisar'), ('publicadas', 'publicada')):
            respuesta = cliente.get(URL, {'pestana': pestana})
            self.assertEqual(respuesta.context['pestana'], 'tablero', pestana)
            self.assertEqual(respuesta.context['filtros']['estado'], estado, pestana)
            self.assertIn('id="pl-tablero"', respuesta.content.decode())
        self.assertEqual(cliente.get(URL, {'pestana': 'aprobacion', 'estado': 'publicada'}).context['filtros']['estado'], 'publicada')
        for consulta in ({'pestana': 'plan'}, {'pieza': pieza.pk}, {'vista': 'semana'}, {'mes': '2026-11'}, {'nueva': '1'}):
            respuesta = cliente.get(URL, consulta)
            self.assertEqual(respuesta.context['pestana'], 'plan', consulta)
            self.assertIn('id="pl-plan"', respuesta.content.decode())
        inicio = cliente.get(URL)
        self.assertEqual(inicio.context['pestana'], 'tablero')
        html = inicio.content.decode()
        self.assertIn('href="?pestana=tablero" aria-current="page"><i class="fa fa-list me-2" aria-hidden="true"></i>Lista</a>', html)
        self.assertRegex(html, r'href="\?vista=semana&amp;semana=\d{4}-\d{2}-\d{2}&amp;pestana=plan"><i [^>]*></i>Calendario</a>')
        volver = cliente.post(f'{URL}?pestana=piezas&estado=error', {'action': 'descartar', 'pieza': pieza.pk})
        self.assertEqual(volver['Location'], f'{URL}?pestana=tablero&estado=arreglar')

    def test_alcance_por_usuario(self):
        propia = self.pieza('Pieza de Aurora', sesiones=(self.ig,))
        ajena = self.pieza('Pieza de otra marca', sesiones=(self.otra,), creador=self.ajeno)
        mixta = self.pieza('Pieza mixta', sesiones=(self.ig, self.otra))
        html = self.tablero().content.decode()
        self.assertIn('Pieza de Aurora', html)
        self.assertNotIn('Pieza de otra marca', html)
        self.assertNotIn('Pieza mixta', html)
        self.assertEqual(self.totales(self.tablero())['revisar'], 1)
        ajeno = self.tablero(self.ajeno).content.decode()
        self.assertIn('Pieza de otra marca', ajeno)
        self.assertNotIn('Pieza de Aurora', ajeno)
        detalle = self.tablero(pieza=ajena.pk).content.decode()
        self.assertNotIn('id="pl-detalle"', detalle)
        self.assertNotIn('Pieza de otra marca', detalle)
        self.assertNotIn(f'editar={mixta.pk}', html)
        self.assertNotIn(f'editar={propia.pk}', self.tablero(self.asesor).content.decode())

    def test_consultas_acotadas_sin_una_por_tarjeta(self):
        self.dueno.groups.add(self.comentarios)

        def contar():
            cliente = self.entrar(self.dueno)
            cliente.get(URL, {'pestana': 'tablero'})
            with CaptureQueriesContext(connection) as consultas:
                self.assertEqual(cliente.get(URL, {'pestana': 'tablero'}).status_code, 200)
            return len(consultas)

        for estado in ('borrador', 'programada', 'publicando', 'publicada', 'error'):
            self.pieza(f'{estado} 1', estado, sesiones=(self.ig, self.fb), id_externo=f'9{estado}', horas=-1,
                       enlace='https://www.facebook.com/1' if estado == 'publicada' else '')
        pocas = contar()
        for numero in range(5):
            for estado in ('borrador', 'programada', 'publicando', 'publicada', 'error'):
                self.pieza(f'{estado} {numero + 2}', estado, sesiones=(self.ig, self.fb), id_externo=f'8{estado}{numero}',
                           horas=-1, enlace='https://www.facebook.com/1' if estado == 'publicada' else '')
        self.assertLessEqual(contar(), pocas)
        self.assertLessEqual(pocas, 40)

    def test_plantillas_y_estilos_publicados(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
        rutas = [os.path.join(RAIZ, r) for r in ('templates/whatsapp/planificador/_tarjeta.html',
                                                  'templates/whatsapp/planificador/planificador.html',
                                                  'static/css/whatsapp/planificador.css')]
        nuevas = [os.path.join(RAIZ, 'templates/whatsapp/planificador', r)
                  for r in ('_salida.html', '_revision.html', '_panel.html')]
        for ruta in rutas + nuevas:
            texto = open(ruta, encoding='utf-8').read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'bg-info', 'btn-info', '--bs-primary',
                              '{% static', 'Con IA', 'sesión', 'canal'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            self.assertIsNone(re.search(r'(^|\s)//', texto), ruta)
        tarjeta, plantilla, css = (open(r, encoding='utf-8').read() for r in rutas)
        self.assertIn('class="dropdown-item" href="?{{ qs_tablero }}&amp;editar={{ p.id }}&amp;ia=1"', tarjeta)
        self.assertEqual(tarjeta.count('Editar con IA'), 2)
        self.assertIn('class="btn pl-btn btn-primary" href="?{{ qs_tablero }}&amp;pieza={{ p.id }}#pl-detalle" '
                      'aria-label="Revisar y aprobar', tarjeta)
        salida = open(os.path.join(RAIZ, 'templates/whatsapp/planificador/_salida.html'), encoding='utf-8').read()
        self.assertIn('rel="noopener noreferrer"', salida)
        self.assertIn('planificador.css?v4.3', plantilla)
        self.assertFalse(os.path.exists(os.path.join(RAIZ, 'templates/whatsapp/planificador/_fila.html')))
        for viejo in ('.pl-franja', '.pl-fila', '.pl-columnas', '.pl-alerta', '.pl-resumen'):
            self.assertNotIn(viejo, css)
        conmutador = plantilla.split('class="pl-conmutador"')[1].split('</div>')[0]
        self.assertNotIn('btn', conmutador)
        self.assertIn('pl-segmento-activo', conmutador)
        self.assertIn('.pl-planificador .cs-azul .cs-punto {', css)
        compacto = css.split('@media (min-width: 992px) {\n    .pl-cabecera-acciones .pl-btn,')[1].split('\n}\n')[0]
        self.assertIn('min-height: 38px;', compacto)
        movil = css.split('@media (max-width: 991.98px) {\n    .pl-pestanas .nav-link {')[1].split('\n}\n')[0]
        self.assertIn('min-height: var(--fc-tactil, 44px);', movil)
