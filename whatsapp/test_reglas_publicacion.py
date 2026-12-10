"""Pruebas de las respuestas automáticas por publicación: palabras completas, precedencia publicación → cuenta, la
publicación en la URL firmada, la pantalla con «Solo para esta publicación» y «Generales de la cuenta», el formulario por
pasos y lo que hizo cada regla con cada comentario (incluido el atendido solo por privado). Base en memoria y Meta
simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_reglas_publicacion
"""
import json
import os
import shutil
import subprocess
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import SimpleTestCase
from django.utils import timezone

from whatsapp import comentarios_publicacion as ventana
from whatsapp import funciones_comentarios as fc
from whatsapp import reglas_publicacion as rp
from whatsapp import view_respuestas_automaticas as ra
from whatsapp.test_respuestas_automaticas import PLANTILLAS, ConBase, leer

MEDIA = '17890001'


def regla_suelta(**datos):
    valores = {'pk': 1, 'id': 1, 'media_id': '', 'orden': 1, 'keywords': '', 'intencion': '', 'respuesta_publica': '',
               'respuestas_publicas_extra': '', 'mensaje_dm': '', 'mensaje_apertura': '', 'boton_apertura': '', 'usos': 0,
               'ultimo_uso': None, 'sesion_id': 3, 'canal': 'instagram'}
    valores.update(datos)
    from whatsapp.models import ReglaComentario
    regla = ReglaComentario(**{k: v for k, v in valores.items() if k not in ('pk',)})
    return regla


class PalabrasCompletasTest(SimpleTestCase):
    def coincide(self, palabra, texto):
        return fc.palabra_en_texto(palabra, fc._normalizar(texto))

    def test_palabra_entera_sin_tildes_ni_mayusculas(self):
        for texto in ('¿Precio?', 'PRECIO!!', 'cual es el précio', '#precio por favor', 'precio.', 'info: precio'):
            self.assertTrue(self.coincide('precio', texto), texto)
        self.assertTrue(self.coincide('Cuánto', 'y cuanto sale?'))

    def test_no_encuentra_la_palabra_dentro_de_otra(self):
        for palabra, texto in (('precio', 'qué preciosa foto'), ('precio', 'te aprecio'), ('vale', 'hola valeria'),
                               ('hay', 'me voy a la playa'), ('info', 'informática'), ('cita', 'felicitaciones')):
            self.assertFalse(self.coincide(palabra, texto), (palabra, texto))

    def test_varias_palabras_y_espacios(self):
        self.assertTrue(self.coincide('cuánto cuesta', '¿Cuanto   cuesta el curso?'))
        self.assertFalse(self.coincide('cuánto cuesta', 'cuanto cuestan'))
        self.assertTrue(self.coincide('más info', 'quiero MAS INFO'))

    def test_palabra_vacia_o_solo_simbolos_no_responde_a_todo(self):
        for palabra in ('', '   ', '😍', '?!'):
            self.assertFalse(self.coincide(palabra, 'cualquier cosa 😍 ?!'), palabra)

    def test_las_reglas_usan_palabras_completas(self):
        regla = regla_suelta(keywords='precio, info')
        self.assertTrue(fc._keywords_coinciden(regla, fc._normalizar('Info porfa')))
        self.assertFalse(fc._keywords_coinciden(regla, fc._normalizar('preciosa, informática')))


class PrecedenciaTest(SimpleTestCase):
    def test_de_la_publicacion_primero_y_luego_por_orden(self):
        general = regla_suelta(id=1, orden=1)
        propia = regla_suelta(id=2, orden=50, media_id=MEDIA)
        otra = regla_suelta(id=3, orden=5)
        self.assertEqual([r.id for r in sorted([general, otra, propia], key=fc.orden_del_motor)], [2, 1, 3])

    def test_publicacion_de_la_regla(self):
        self.assertTrue(fc.regla_es_de_la_publicacion('123', 'instagram', '123'))
        self.assertFalse(fc.regla_es_de_la_publicacion('123', 'instagram', '9_123'))
        self.assertTrue(fc.regla_es_de_la_publicacion('123', 'facebook', '9_123'))
        self.assertFalse(fc.regla_es_de_la_publicacion('9_123', 'facebook', '123'))
        self.assertFalse(fc.regla_es_de_la_publicacion('', 'facebook', '123'))


class TokenTest(SimpleTestCase):
    def test_ida_y_vuelta(self):
        token = rp.token_publicacion(7, '9_123', 'facebook')
        self.assertNotIn('9_123', token)
        self.assertEqual(rp.leer_token(token), {'cuenta': 7, 'publicacion': '9_123', 'red': 'facebook'})

    def test_token_alterado_o_basura(self):
        token = rp.token_publicacion(7, '123', 'instagram')
        for valor in (token[:-2] + 'xx', 'abc', '', None, '7', 'x' * 700):
            self.assertIsNone(rp.leer_token(valor), valor)

    def test_red_o_cuenta_invalidas(self):
        from core.funciones import get_encrypt
        for datos in ({'c': 7, 'p': '1', 'r': 'tiktok'}, {'c': 0, 'p': '1', 'r': 'instagram'}, {'c': 'x', 'p': '1', 'r': 'instagram'},
                      {'c': 7, 'p': '', 'r': 'instagram'}, [1, 2]):
            self.assertIsNone(rp.leer_token(get_encrypt(datos)[1]), datos)

    def test_url_lleva_red_y_token(self):
        url = rp.url_de_publicacion(7, '123', 'instagram', crear=1)
        self.assertTrue(url.startswith('/respuestas-automaticas/?red=instagram&pub='))
        self.assertTrue(url.endswith('&crear=1'))


class DescribirTest(SimpleTestCase):
    def test_palabras_publica_y_privado(self):
        ahora = timezone.now()
        regla = rp.describir(regla_suelta(keywords='a1, b2, c3, d4, e5, f6', media_id=MEDIA, respuesta_publica='Hola {usuario}',
                                          respuestas_publicas_extra='Otra\nY otra', mensaje_dm='Te escribo', usos=3,
                                          ultimo_uso=ahora - timedelta(hours=2)), ahora=ahora)
        self.assertEqual((regla.vista_alcance, regla.vista_disparo), ('publicacion', 'palabras'))
        self.assertEqual((regla.vista_palabras, regla.vista_palabras_mas), (['a1', 'b2', 'c3', 'd4'], 2))
        self.assertEqual((regla.vista_publica, regla.vista_variantes, regla.vista_dm), ('Hola {usuario}', 2, 'Te escribo'))
        self.assertEqual(regla.vista_uso, 'Se usó 3 veces · última hace 2 h')
        self.assertIn('pub=', regla.vista_url_publicacion)

    def test_cualquier_comentario_ia_historia_y_menciones(self):
        self.assertEqual(rp.describir(regla_suelta()).vista_disparo, 'todos')
        self.assertEqual(rp.describir(regla_suelta()).vista_alcance, 'cuenta')
        self.assertEqual(rp.describir(regla_suelta(intencion='pide precio')).vista_disparo, 'ia')
        historia = rp.describir(regla_suelta(media_id='st1', respuesta_publica='no aplica', mensaje_dm='Hola'), {'st1'})
        self.assertEqual((historia.vista_alcance, historia.vista_disparo, historia.vista_publica), ('historia', 'historia', ''))
        self.assertEqual(rp.describir(regla_suelta(media_id='solo_menciones')).vista_alcance, 'menciones')
        self.assertEqual(rp.describir(regla_suelta(usos=1, ultimo_uso=None)).vista_uso, 'Se usó 1 vez')
        self.assertEqual(rp.describir(regla_suelta()).vista_uso, 'Todavía no se usó')

    def test_paso_cuando(self):
        self.assertEqual(rp.validar_pasos(regla_suelta(), 'palabras'), rp.FALTA_PALABRA)
        self.assertEqual(rp.validar_pasos(regla_suelta(intencion='x'), 'palabras'), '')
        self.assertEqual(rp.validar_pasos(regla_suelta(keywords='precio'), 'palabras'), '')
        self.assertEqual(rp.validar_pasos(regla_suelta(), 'todos'), '')
        self.assertEqual(rp.validar_pasos(regla_suelta(), None), '')


class ServicioFalso:
    def __init__(self):
        self.llamadas = []

    def responder_comentario(self, sid, cid, texto):
        self.llamadas.append(('publica', cid, texto))
        return {'success': True}

    def enviar_dm_desde_comentario(self, sid, cid, texto):
        self.llamadas.append(('dm', cid, texto))
        return {'success': True}

    def enviar_botones_desde_comentario(self, sid, cid, texto, botones):
        self.llamadas.append(('botones', cid, texto))
        return {'success': True}


class MotorTest(ConBase):
    def setUp(self):
        super().setUp()
        self.servicio = ServicioFalso()
        mock.patch.object(fc, 'service_por_canal', return_value=self.servicio).start()
        mock.patch.object(fc, '_clasificar_ia', return_value=None).start()

    def comentario(self, texto, sesion=None, media=MEDIA, **extra):
        from whatsapp.models import ComentarioSocial
        sesion = sesion or self.ig
        return ComentarioSocial.objects.create(sesion=sesion, canal='instagram' if sesion.proveedor == 'instagram' else 'facebook',
                                               comment_id=f'c{ComentarioSocial.objects.count() + 1}', media_id=media,
                                               autor_username='ana', texto=texto, **extra)

    def test_la_de_la_publicacion_gana_aunque_tenga_orden_mayor(self):
        self.regla(nombre='General', keywords='precio', orden=1, respuesta_publica='general', mensaje_dm='')
        propia = self.regla(nombre='Propia', keywords='precio', orden=50, media_id=MEDIA, respuesta_publica='propia', mensaje_dm='')
        self.assertEqual(fc.procesar_reglas_comentario(self.comentario('¿precio?')), propia)
        self.assertEqual(self.servicio.llamadas[-1][2], 'propia')

    def test_en_otra_publicacion_solo_la_general(self):
        general = self.regla(nombre='General', keywords='precio', orden=10, mensaje_dm='')
        self.regla(nombre='Propia', keywords='precio', orden=1, media_id=MEDIA, mensaje_dm='')
        self.assertEqual(fc.procesar_reglas_comentario(self.comentario('precio', media='otra')), general)

    def test_una_propia_para_todos_tapa_a_las_generales_en_esa_publicacion(self):
        self.regla(nombre='General', keywords='precio', orden=1, mensaje_dm='')
        propia = self.regla(nombre='Todos', keywords='', orden=90, media_id=MEDIA, mensaje_dm='')
        self.assertEqual(fc.procesar_reglas_comentario(self.comentario('precio')), propia)

    def test_palabra_dentro_de_otra_no_dispara(self):
        self.regla(nombre='Precio', keywords='precio', mensaje_dm='')
        self.assertIsNone(fc.procesar_reglas_comentario(self.comentario('¡Qué preciosa!')))
        self.assertEqual(self.servicio.llamadas, [])

    def test_video_de_facebook_por_su_id_de_video(self):
        propia = self.regla(self.fb, nombre='Video', keywords='info', media_id='555', mensaje_dm='')
        self.assertEqual(fc.procesar_reglas_comentario(self.comentario('info', sesion=self.fb, media='2_555')), propia)


class AtendidoPorPrivadoTest(ConBase):
    def crear(self, **extra):
        from whatsapp.models import ComentarioSocial
        valores = {'sesion': self.ig, 'canal': 'instagram', 'comment_id': f'k{ComentarioSocial.objects.count()}', 'media_id': MEDIA,
                   'autor_username': 'ana', 'texto': 'precio', 'fecha_comentario': timezone.now()}
        valores.update(extra)
        return ComentarioSocial.objects.create(**valores)

    def test_solo_por_privado_no_es_sin_responder(self):
        from whatsapp.models import ComentarioSocial
        regla = self.regla(nombre='Solo DM', respuesta_publica='', mensaje_dm='Hola {usuario}, aquí va')
        por_dm = self.crear(dm_enviado=True, regla=regla, via_regla='palabra')
        nuevo = self.crear()
        base = ventana.con_ultima_actividad(ComentarioSocial.objects.filter(status=True))
        self.assertEqual(list(base.filter(ventana.PENDIENTES).values_list('pk', flat=True)), [nuevo.pk])
        self.assertEqual(list(base.filter(ventana.RESPONDIDOS).values_list('pk', flat=True)), [por_dm.pk])
        self.assertEqual(ventana.estado_visible(por_dm), ('respondido', 'Respondido por privado'))
        fila = ventana.fila(base.get(pk=por_dm.pk), {}, timezone.now(), usuario=self.yo)
        self.assertFalse(fila['pendiente'])
        self.assertEqual((fila['estado_clave'], fila['estado_texto']), ('respondido', 'Respondido por privado'))
        self.assertEqual(fila['auto']['privado'], 'Hola ana, aquí va')
        self.assertTrue(ventana.fila(base.get(pk=nuevo.pk), {}, timezone.now(), usuario=self.yo)['pendiente'])

    def test_lo_que_hizo_la_regla(self):
        regla = self.regla(nombre='Precio', respuesta_publica='Listo', mensaje_dm='Hola {usuario}')
        ambos = self.crear(estado='respondido', respuesta_texto='Listo', dm_enviado=True, regla=regla, via_regla='palabra')
        datos = ventana.automatica(ambos, '/respuestas-automaticas/?x=1')
        self.assertEqual(datos, {'regla': 'Precio', 'via': 'por palabra clave', 'publica': 'Listo', 'privado': 'Hola ana',
                                 'espera': '', 'url_regla': '/respuestas-automaticas/?x=1'})
        self.assertIsNone(ventana.automatica(self.crear()))
        manual = self.crear(estado='respondido', respuesta_texto='Yo', respondido_por=self.yo, regla=regla, via_regla='todos')
        self.assertEqual(ventana.automatica(manual)['publica'], '')
        boton = self.regla(nombre='Boton', mensaje_apertura='¿Te lo envío, {usuario}?', boton_apertura='Sí', mensaje_dm='Aquí va')
        espera = ventana.automatica(self.crear(dm_enviado=True, regla=boton, via_regla='ia'))
        self.assertEqual((espera['privado'], espera['via']), ('¿Te lo envío, ana?', 'la IA reconoció la intención'))
        self.assertIn('toque el botón', espera['espera'])

    def test_el_hilo_lo_muestra(self):
        from whatsapp.models import SesionWhatsApp
        regla = self.regla(nombre='Solo DM', respuesta_publica='', mensaje_dm='Hola')
        self.crear(dm_enviado=True, regla=regla, via_regla='palabra')
        request = self.pedir('get', cuenta=str(self.ig.pk), publicacion=MEDIA, solo_hilo='1')
        with mock.patch.object(ventana.bandeja, 'rutas_del_usuario', return_value=None):
            datos = json.loads(ventana.respuesta_hilo(request, SesionWhatsApp.objects.filter(usuario=self.yo)).content)
        mensaje = datos['comentarios'][0]
        self.assertEqual((mensaje['estado'], mensaje['estado_texto']), ('respondido', 'Respondido por privado'))
        self.assertEqual(datos['pagina']['nuevos'], 0)
        self.assertEqual(mensaje['automatica']['regla'], 'Solo DM')
        self.assertIn('pub=', mensaje['automatica']['url_regla'])

    def test_publicaciones_no_cuenta_como_nuevo_al_atendido_por_privado(self):
        from whatsapp import publicaciones_unificadas as pub
        self.crear(dm_enviado=True)
        self.crear()
        publicacion = {'id': MEDIA, 'cuenta_id': self.ig.pk, 'comentarios': 0}
        pub.anotar_comentarios([publicacion])
        self.assertEqual(publicacion.get('comentarios_nuevos'), 1)


class PantallaPublicacionTest(ConBase):
    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Reglas')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        for orden, ruta in enumerate(('/respuestas-automaticas/', '/respuestas-automaticas/instagram/')):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        self.yo.groups.add(grupo)

    def vivo(self, *cuentas, **extra):
        return {self.ig.pk: {'publicaciones': [{'id': MEDIA, 'caption': 'Curso de mayo', 'media_type': 'IMAGE', 'media_product_type': 'FEED',
                                                'media_url': 'https://img.test/a.jpg', 'permalink': 'https://www.instagram.com/p/x/',
                                                'timestamp': '2026-12-08T15:00:00+0000'}]}}

    def contexto(self, **consulta):
        with mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=None), \
                mock.patch('whatsapp.publicaciones_unificadas.publicaciones_en_vivo', side_effect=self.vivo):
            return ra.contexto_pantalla(self.pedir('get', **consulta))

    def test_separa_propias_y_generales_en_el_orden_del_motor(self):
        propia = self.regla(nombre='Propia', media_id=MEDIA, orden=9)
        general = self.regla(nombre='General', orden=1)
        self.regla(nombre='Otra publicación', media_id='999')
        self.regla(self.fb, nombre='Facebook')
        self.regla(nombre='Menciones', media_id='solo_menciones')
        contexto = self.contexto(red='instagram', pub=rp.token_publicacion(self.ig.pk, MEDIA, 'instagram'), crear='1')['contexto_pub']
        self.assertFalse(contexto['invalido'])
        self.assertEqual([r.pk for r in contexto['propias']], [propia.pk])
        self.assertEqual([r.pk for r in contexto['generales']], [general.pk])
        self.assertEqual(contexto['publicacion']['imagen'], 'https://img.test/a.jpg')
        self.assertTrue(contexto['datos_js']['crear'])
        self.assertEqual(contexto['datos_js']['media_id'], MEDIA)
        self.assertIn('Primero se prueban las de esta publicación', contexto['precedencia'])

    def test_cuenta_ajena_o_token_malo(self):
        for token in (rp.token_publicacion(self.ajena.pk, MEDIA, 'instagram'), rp.token_publicacion(self.ig.pk, MEDIA, 'facebook'), 'basura'):
            self.assertEqual(self.contexto(pub=token)['contexto_pub'], {'invalido': True}, token)
        self.assertIsNone(self.contexto()['contexto_pub'])

    def test_la_pagina_muestra_los_dos_grupos(self):
        self.regla(nombre='Propia del curso', media_id=MEDIA, respuesta_publica='Te escribimos', mensaje_dm='Hola por privado')
        self.regla(nombre='Cortesía general', keywords='', mensaje_dm='', respuesta_publica='Gracias')
        self.client.force_login(self.yo)
        token = rp.token_publicacion(self.ig.pk, MEDIA, 'instagram')
        with mock.patch.object(ra, 'addData'), mock.patch('whatsapp.publicaciones_unificadas.publicaciones_en_vivo', side_effect=self.vivo):
            html = self.client.get('/respuestas-automaticas/', {'red': 'instagram', 'pub': token}).content.decode()
        for texto in ('Solo para esta publicación', 'Generales de la cuenta que también aplican', '¿Cuál gana?', 'Propia del curso',
                      'Cortesía general', 'Responde el comentario', 'Escribe por privado (DM)', 'Cualquier comentario', 'Toda la cuenta',
                      'Solo esta publicación', 'Todavía no se usó', 'Curso de mayo', 'id="raPublicacion"', 'Crear para esta publicación'):
            self.assertIn(texto, html, texto)

    def test_sin_propias_dice_que_usa_las_generales(self):
        self.regla(nombre='General')
        self.client.force_login(self.yo)
        token = rp.token_publicacion(self.ig.pk, MEDIA, 'instagram')
        with mock.patch.object(ra, 'addData'), mock.patch('whatsapp.publicaciones_unificadas.publicaciones_en_vivo', side_effect=self.vivo):
            html = self.client.get('/respuestas-automaticas/', {'pub': token}).content.decode()
        self.assertIn('Esta publicación no tiene respuestas propias.', html)
        self.assertIn('usan las 1 regla general activa', html)
        self.assertIn('Crear una para esta publicación', html)

    def test_cuando_con_palabras_las_exige_en_el_servidor(self):
        respuesta = self.post(action='add', sesion_id=str(self.ig.pk), nombre='X', cuando='palabras', keywords='', mensaje_dm='Hola',
                              acepto='1', activa='on')
        self.assertEqual(respuesta['message'], rp.FALTA_PALABRA)
        respuesta = self.post(action='add', sesion_id=str(self.ig.pk), nombre='X', cuando='todos', keywords='', media_id=MEDIA,
                              mensaje_dm='Hola', acepto='1', activa='on')
        self.assertFalse(respuesta['error'])


class PublicacionesEnlazaTest(SimpleTestCase):
    def test_menu_lleva_la_publicacion_firmada(self):
        from whatsapp import publicaciones_unificadas as pub
        publicacion = {'red': 'instagram', 'cuenta_id': 4, 'id': MEDIA, 'segmento': 'publicaciones', 'propia': True,
                       'url_pantalla': '', 'url_comentarios': '', 'url_ventana': '', 'url_reglas': '', 'url_asistente': ''}
        from urllib.parse import parse_qs, urlsplit
        pub.enlazar([publicacion], None)
        consulta = parse_qs(urlsplit(publicacion['url_reglas']).query)
        self.assertEqual(consulta['red'], ['instagram'])
        self.assertEqual(rp.leer_token(consulta['pub'][0]), {'cuenta': 4, 'publicacion': MEDIA, 'red': 'instagram'})
        self.assertTrue(publicacion['url_asistente'].endswith('&crear=1'))

    def test_la_fila_muestra_auto_n_reglas(self):
        tarjeta = leer(PLANTILLAS + 'publicaciones/_tarjeta.html')
        self.assertIn('Auto: {{ n }} regla{% plural %}Auto: {{ n }} reglas', tarjeta)
        self.assertIn('publicaciones_auto.css?v1.0', leer(PLANTILLAS + 'publicaciones/listado.html'))


@unittest.skipUnless(shutil.which('node'), 'hace falta node')
class ResumenEnVivoTest(SimpleTestCase):
    def lineas(self, **datos):
        js = leer('static/js/whatsapp/reglas_comentarios.js')
        inicio = js.index('    function primera(')
        fin = js.index('    const TEXTOS_ACEPTACION')
        programa = js[inicio:fin] + 'process.stdout.write(JSON.stringify(lineasDe(' + json.dumps(datos) + ')));'
        salida = subprocess.run(['node', '-e', programa], capture_output=True, text=True, timeout=20, check=True)
        return json.loads(salida.stdout)

    def test_esta_publicacion_publico_y_privado(self):
        lineas = self.lineas(keywords='precio', media=MEDIA, enEsta=True, publica='Te escribimos', dm='Hola')
        self.assertEqual(lineas[0], 'Alguien comenta «precio» en esta publicación.')
        self.assertIn('Respondemos bajo su comentario: «Te escribimos»', lineas)
        self.assertIn('Le enviamos un mensaje privado: «Hola»', lineas)

    def test_intencion_boton_y_sin_acciones(self):
        lineas = self.lineas(keywords='', intencion='pide precio', media='', dm='Aquí va', apertura='¿Te lo envío?', boton='Sí')
        self.assertEqual(lineas[0], 'Alguien comenta algo que, según la IA, quiere decir «pide precio» en cualquiera de tus publicaciones.')
        self.assertIn('Le enviamos por privado «¿Te lo envío?» con el botón «Sí». Al tocarlo recibe: «Aquí va»', lineas)
        vacia = self.lineas(keywords='precio', media='')
        self.assertIn('No responde ni escribe: activa al menos una acción en «¿Qué hace?».', vacia)

    def test_formulario_por_pasos(self):
        modal = leer(PLANTILLAS + 'reglas_comentarios/_modal_regla.html')
        for texto in ('¿Dónde aplica?', '¿Cuándo?', '¿Qué hace?', 'Responder en público', 'Enviar mensaje privado (DM)',
                      'Esto es lo que pasará', 'name="alcance"', 'name="cuando"', 'id="rfAceptoCasilla"', 'nav nav-pills'):
            self.assertIn(texto, modal, texto)
        for prohibido in ('<!--', '{#', '<style', 'btn-outline', 'style="'):
            self.assertNotIn(prohibido, modal + leer(PLANTILLAS + 'reglas_comentarios/_fila_regla.html')
                             + leer(PLANTILLAS + 'respuestas_automaticas/_publicacion.html'), prohibido)
        js = leer('static/js/whatsapp/reglas_comentarios.js')
        self.assertNotIn('innerHTML', js)
        self.assertIn('reglas_comentarios.js?v2.0', leer(PLANTILLAS + 'respuestas_automaticas/listado.html'))
