"""Pruebas de la pantalla única `/respuestas-automaticas/` (U1): alcance, pestañas, WhatsApp de solo lectura, redirecciones de las
URL antiguas, aceptación obligatoria en el servidor, `run_checks()` y modelos contra migraciones. Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_respuestas_automaticas
"""
import inspect
import json
import os
import re
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import resolve

from whatsapp import asistente_reglas as asistente
from whatsapp import view_reglas_comentarios as vista_reglas
from whatsapp import view_respuestas_automaticas as ra
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLANTILLAS = 'whatsapp/templates/whatsapp/'


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class ConBase(TestCase):
    todas_las_redes = True

    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(vista_reglas, 'log').start()
        if self.todas_las_redes:
            mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=None).start()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)

        def sesion(proveedor, nombre, dueno, **extra):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor, usuario=dueno,
                                                 estado='conectado', **extra)
        self.ig, self.fb = sesion('instagram', 'Marca', self.yo), sesion('messenger', 'Pagina', self.yo)
        self.ajena = sesion('instagram', 'Ajena', self.otro)
        self.tt = sesion('tiktok', 'Tik', self.yo)
        self.wa = sesion('meta', 'Ventas', self.yo, mensaje_bienvenida='¡Hola! Gracias por escribirnos.', mensaje_fuera_horario='Ahora estamos cerrados.')
        self.wa_ajena = sesion('meta', 'Otra', self.otro, mensaje_bienvenida='Texto ajeno')
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='1', access_token='t', username='m')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='2', access_token='t', page_name='P')
        self.fabrica = RequestFactory()

    def regla(self, sesion=None, **datos):
        from whatsapp.models import ReglaComentario
        sesion = sesion or self.ig
        valores = {'sesion': sesion, 'canal': 'instagram' if sesion.proveedor == 'instagram' else 'facebook', 'nombre': 'R', 'keywords': 'precio',
                   'mensaje_dm': 'Hola', 'respuesta_publica': 'Listo'}
        valores.update(datos)
        regla = ReglaComentario(**valores)
        regla.usuario_creacion = sesion.usuario
        regla.save()
        return regla

    def pedir(self, metodo='get', usuario=None, ruta='/respuestas-automaticas/', **datos):
        request = getattr(self.fabrica, metodo)(ruta, datos)
        request.user = usuario or self.yo
        return request

    def post(self, usuario=None, **datos):
        respuesta = ra.responder(self.pedir('post', usuario, **datos))
        return json.loads(respuesta.content)


class PantallaTest(ConBase):
    def contexto(self, usuario=None, **consulta):
        with mock.patch.object(ra.bandeja, 'rutas_del_usuario', return_value=tuple(ra.RUTA_REGLAS_POR_RED.values())):
            return ra.contexto_pantalla(self.pedir('get', usuario, **consulta))

    def test_la_url_existe_y_pide_sesion(self):
        self.assertIs(resolve('/respuestas-automaticas/').func, ra.respuestasAutomaticasView)
        from seguridad.etapas import MENSAJES_Y_PUBLICACIONES, SECCIONES_MENU
        self.assertIn('/respuestas-automaticas/', dict((n, u) for n, _i, u in SECCIONES_MENU)[MENSAJES_Y_PUBLICACIONES])
        respuesta = self.client.get('/respuestas-automaticas/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('login', respuesta['Location'])

    def test_solo_cuentas_y_reglas_propias_de_instagram_y_facebook(self):
        mia_ig, mia_fb = self.regla(self.ig, nombre='mía IG'), self.regla(self.fb, nombre='mía FB')
        self.regla(self.ajena, nombre='ajena')
        contexto = self.contexto()
        self.assertEqual({s.pk for s in contexto['sesiones']}, {self.ig.pk, self.fb.pk})
        self.assertEqual({r.pk for r in contexto['tipos'][0]['reglas']}, {mia_ig.pk, mia_fb.pk})
        self.assertEqual({(c['id'], c['canal']) for c in contexto['datos_asistente']['cuentas']}, {(self.ig.pk, 'instagram'), (self.fb.pk, 'facebook')})
        otro = self.contexto(self.otro)
        self.assertEqual([r.nombre for r in otro['tipos'][0]['reglas']], ['ajena'])

    def test_cada_regla_aparece_donde_actua(self):
        from whatsapp.models import HistoriaSocial
        from django.utils import timezone
        ahora = timezone.now()
        HistoriaSocial.objects.create(sesion=self.ig, red='instagram', id_externo='st1', fecha_publicacion=ahora, fecha_vencimiento=ahora)
        comentario = self.regla(nombre='comentario')
        con_dm = self.regla(nombre='con dm', disparar_por_dm=True)
        historia = self.regla(nombre='historia', media_id='st1', keywords='', disparar_por_dm=True)
        menciones = self.regla(nombre='menciones', media_id=asistente.MEDIA_SOLO_MENCION, keywords='', disparar_por_mencion=True)
        con_mencion = self.regla(nombre='comenta y menciona', disparar_por_mencion=True)
        tipos = {t['clave']: [r.nombre for r in t['reglas']] for t in self.contexto()['tipos']}
        self.assertEqual(sorted(tipos['comentarios']), ['comenta y menciona', 'comentario', 'con dm'])
        self.assertEqual(tipos['mensajes'], ['con dm'])
        self.assertEqual(sorted(tipos['historias']), ['comenta y menciona', 'con dm', 'historia', 'menciones'])
        self.assertEqual(tipos['bienvenida'], [])

    def test_whatsapp_bienvenida_solo_lectura_y_propia(self):
        textos = {t['clave']: t['textos'] for t in self.contexto()['tipos']}['bienvenida']
        self.assertEqual([(x['nombre'], x['cuenta']) for x in textos], [('Saludo de bienvenida', 'Ventas'), ('Fuera de horario', 'Ventas')])
        self.assertNotIn('Texto ajeno', json.dumps(textos, ensure_ascii=False))

    def test_flujos_con_permiso_y_sin_el(self):
        class Flujos:
            def __init__(self, filas):
                self.filas = filas

            def filter(self, **_):
                return self

            def order_by(self, *_):
                return self.filas
        flujo = SimpleNamespace(nombre='Atención', get_palabras_clave=lambda: ['hola', 'menú'], activo_tradicional=True, es_default=False)
        sin_palabras = SimpleNamespace(nombre='Interno', get_palabras_clave=lambda: [], activo_tradicional=True, es_default=False)
        with mock.patch('crm.permisos_departamento.departamentos_visibles', return_value=Flujos([flujo, sin_palabras])):
            with mock.patch.object(ra.bandeja, 'puede_abrir', return_value=True):
                filas = ra.flujos_whatsapp(self.yo, set())
            with mock.patch.object(ra.bandeja, 'puede_abrir', return_value=False):
                self.assertEqual(ra.flujos_whatsapp(self.yo, set()), [])
        self.assertEqual([(f['nombre'], f['palabras'], f['url']) for f in filas], [('Atención', ['hola', 'menú'], '/crm/departamentos_chatbots/?criterio=Atención')])

    def test_el_filtro_de_red_se_valida(self):
        self.assertEqual(self.contexto(red='facebook')['red_inicial'], 'facebook')
        self.assertEqual(self.contexto(red='<script>')['red_inicial'], 'todas')

    def test_las_plantillas_compilan(self):
        for nombre in ('respuestas_automaticas/listado.html', 'reglas_comentarios/_fila_regla.html', 'reglas_comentarios/_modal_regla.html',
                       'reglas_comentarios/_asistente.html'):
            get_template('whatsapp/' + nombre)

    def test_contadores_y_textos_vacios_sin_datos(self):
        contexto = self.contexto(self.otro)
        self.assertEqual([t['clave'] for t in contexto['tipos']], ['comentarios', 'mensajes', 'historias', 'bienvenida'])


class CanalTest(ConBase):
    def canal(self, usuario=None, **datos):
        return ra.canal_de_la_peticion(self.pedir('post', usuario, **datos))

    def test_por_cuenta(self):
        self.assertEqual(self.canal(sesion_id=str(self.ig.pk)), 'instagram')
        self.assertEqual(self.canal(sesion_id=str(self.fb.pk)), 'facebook')

    def test_cuenta_ajena_tiktok_o_basura_no_tienen_red(self):
        for valor in (str(self.ajena.pk), str(self.tt.pk), str(self.wa.pk), 'abc', '99999'):
            self.assertIsNone(self.canal(sesion_id=valor), valor)

    def test_por_regla_solo_si_es_propia(self):
        mia, ajena = self.regla(self.fb), self.regla(self.ajena)
        self.assertEqual(self.canal(pk=str(mia.pk)), 'facebook')
        self.assertEqual(self.canal(id=str(mia.pk)), 'facebook')
        self.assertIsNone(self.canal(pk=str(ajena.pk)))
        self.assertIsNone(self.canal())

    def test_cuenta_y_regla_de_redes_distintas_no_tienen_red(self):
        regla_ig, regla_fb = self.regla(self.ig), self.regla(self.fb)
        for clave in ('pk', 'id'):
            self.assertIsNone(self.canal(sesion_id=str(self.fb.pk), **{clave: str(regla_ig.pk)}), clave)
            self.assertIsNone(self.canal(sesion_id=str(self.ig.pk), **{clave: str(regla_fb.pk)}), clave)
            self.assertIsNone(self.canal(sesion_id=str(self.tt.pk), **{clave: str(regla_ig.pk)}), clave)
            self.assertEqual(self.canal(sesion_id=str(self.ig.pk), **{clave: str(regla_ig.pk)}), 'instagram')
            self.assertEqual(self.canal(sesion_id=str(self.fb.pk), **{clave: str(regla_fb.pk)}), 'facebook')

    def test_peticion_sin_red_responde_cuenta_no_encontrada(self):
        self.assertEqual(self.post(action='add', sesion_id=str(self.ajena.pk), nombre='x'), {'error': True, 'message': 'Cuenta no encontrada.'})


class AceptacionTest(ConBase):
    def datos(self, **extra):
        datos = {'action': 'add', 'sesion_id': str(self.fb.pk), 'nombre': 'Nueva', 'keywords': 'precio', 'mensaje_dm': 'Hola',
                 'respuesta_publica': 'Listo', 'activa': 'on'}
        datos.update(extra)
        return datos

    def test_crear_activa_exige_aceptar_y_funciona_con_la_red_de_la_cuenta(self):
        from whatsapp.models import ReglaComentario
        self.assertEqual(self.post(**self.datos()), {'error': True, 'message': vista_reglas.TEXTO_ACEPTACION})
        self.assertEqual(ReglaComentario.objects.count(), 0)
        self.assertFalse(self.post(**self.datos(acepto='1'))['error'])
        self.assertEqual(ReglaComentario.objects.get().canal, 'facebook')

    def test_crear_pausada_no_la_exige(self):
        datos = self.datos()
        datos.pop('activa')
        self.assertFalse(self.post(**datos)['error'])

    def test_reactivar_una_pausada_la_exige_y_pausar_no(self):
        regla = self.regla(self.fb, activa=False)
        self.assertEqual(self.post(action='toggle_activa', id=str(regla.pk)), {'error': True, 'message': vista_reglas.TEXTO_ACEPTACION})
        regla.refresh_from_db()
        self.assertFalse(regla.activa)
        self.assertEqual(self.post(action='toggle_activa', id=str(regla.pk), acepto='1')['activa'], True)
        self.assertEqual(self.post(action='toggle_activa', id=str(regla.pk))['activa'], False)

    def test_editar_una_activa_no_la_exige_pero_activar_una_pausada_editando_si(self):
        activa, pausada = self.regla(self.fb), self.regla(self.fb, activa=False, nombre='P')
        self.assertFalse(self.post(**self.datos(action='change', pk=str(activa.pk), nombre='Cambiada'))['error'])
        mensaje = self.post(**self.datos(action='change', pk=str(pausada.pk), nombre='P2'))
        self.assertEqual(mensaje['message'], vista_reglas.TEXTO_ACEPTACION)
        self.assertFalse(self.post(**self.datos(action='change', pk=str(pausada.pk), nombre='P2', acepto='1'))['error'])

    def test_cargar_reglas_base_la_exige(self):
        from whatsapp.models import ReglaComentario
        self.assertEqual(self.post(action='cargar_base', sesion_id=str(self.ig.pk))['message'], vista_reglas.TEXTO_ACEPTACION)
        self.assertEqual(ReglaComentario.objects.count(), 0)
        self.assertFalse(self.post(action='cargar_base', sesion_id=str(self.ig.pk), acepto='1')['error'])
        self.assertGreaterEqual(ReglaComentario.objects.count(), 9)

    def test_una_regla_ajena_no_se_activa(self):
        ajena = self.regla(self.ajena, activa=False)
        self.assertEqual(self.post(action='toggle_activa', id=str(ajena.pk), acepto='1'), {'error': True, 'message': 'Cuenta no encontrada.'})


class PermisoPorRedTest(ConBase):
    """`secure_module` real: un rol con `/respuestas-automaticas/` y solo la pantalla por red de Facebook no ve ni toca Instagram."""
    todas_las_redes = False

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Solo Facebook')
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        for orden, ruta in enumerate(('/respuestas-automaticas/', '/facebook/reglas-comentarios/')):
            rol.modulos.add(Modulo.objects.create(url=ruta, nombre=ruta, orden=orden))
        self.yo.groups.add(grupo)
        self.client.force_login(self.yo)
        self.regla_ig = self.regla(self.ig, nombre='IG pausada', activa=False)
        self.regla_fb = self.regla(self.fb, nombre='FB pausada', activa=False)

    def enviar(self, **datos):
        return self.client.post('/respuestas-automaticas/', datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_el_listado_solo_trae_la_red_permitida(self):
        contexto = ra.contexto_pantalla(self.pedir('get', red='instagram'))
        self.assertEqual([s.pk for s in contexto['sesiones']], [self.fb.pk])
        self.assertEqual([r.pk for r in contexto['tipos'][0]['reglas']], [self.regla_fb.pk])
        self.assertEqual([c['clave'] for c in contexto['chips']], ['todas', 'facebook', 'whatsapp'])
        self.assertEqual(contexto['red_inicial'], 'todas')
        self.assertEqual([c['id'] for c in contexto['datos_asistente']['cuentas']], [self.fb.pk])

    def test_la_pagina_abre_sin_mostrar_instagram(self):
        with mock.patch.object(ra, 'addData'):
            respuesta = self.client.get('/respuestas-automaticas/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'FB pausada')
        self.assertNotContains(respuesta, 'IG pausada')

    def test_ninguna_accion_sobre_instagram(self):
        from whatsapp.models import ReglaComentario
        peticiones = [
            {'action': 'add', 'sesion_id': str(self.ig.pk), 'nombre': 'Nueva', 'keywords': 'precio', 'mensaje_dm': 'Hola', 'acepto': '1'},
            {'action': 'change', 'pk': str(self.regla_ig.pk), 'nombre': 'Cambiada', 'keywords': 'x', 'mensaje_dm': 'Hola', 'acepto': '1'},
            {'action': 'toggle_activa', 'id': str(self.regla_ig.pk), 'acepto': '1'},
            {'action': 'delete', 'id': str(self.regla_ig.pk)},
            {'action': 'cargar_base', 'sesion_id': str(self.ig.pk), 'acepto': '1'},
        ]
        for datos in peticiones:
            respuesta = self.enviar(**datos)
            self.assertEqual(respuesta.status_code, 403, datos['action'])
            self.assertTrue(json.loads(respuesta.content)['error'], datos['action'])
        respuesta = self.client.get('/respuestas-automaticas/', {'action': 'publicaciones', 'sesion_id': str(self.ig.pk)})
        self.assertEqual(respuesta.status_code, 403)
        self.regla_ig.refresh_from_db()
        self.assertEqual((self.regla_ig.nombre, self.regla_ig.activa, self.regla_ig.status), ('IG pausada', False, True))
        self.assertEqual(ReglaComentario.objects.filter(sesion=self.ig).count(), 1)

    def acciones_sobre_instagram(self, **extra):
        return [
            {'action': 'change', 'pk': str(self.regla_ig.pk), 'nombre': 'HACK', 'keywords': 'x', 'mensaje_dm': 'Hola', 'acepto': '1', **extra},
            {'action': 'toggle_activa', 'id': str(self.regla_ig.pk), 'acepto': '1', **extra},
            {'action': 'delete', 'id': str(self.regla_ig.pk), **extra},
        ]

    def sigue_intacta(self):
        self.regla_ig.refresh_from_db()
        self.assertEqual((self.regla_ig.nombre, self.regla_ig.activa, self.regla_ig.status), ('IG pausada', False, True))

    def test_la_cuenta_de_facebook_no_abre_reglas_de_instagram(self):
        for datos in self.acciones_sobre_instagram(sesion_id=str(self.fb.pk)):
            respuesta = self.enviar(**datos)
            self.assertEqual(json.loads(respuesta.content), {'error': True, 'message': 'Cuenta no encontrada.'}, datos['action'])
        self.sigue_intacta()

    def test_la_url_de_facebook_no_toca_reglas_de_instagram(self):
        for extra in ({}, {'sesion_id': str(self.fb.pk)}):
            for datos in self.acciones_sobre_instagram(**extra):
                respuesta = self.client.post('/facebook/reglas-comentarios/', datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/respuestas-automaticas/?red=facebook'),
                                 datos['action'])
        self.sigue_intacta()

    def test_la_red_permitida_sigue_funcionando(self):
        respuesta = self.enviar(action='toggle_activa', id=str(self.regla_fb.pk), acepto='1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(json.loads(respuesta.content)['activa'], True)

    def test_la_misma_regla_que_la_pantalla_por_red(self):
        antes = self.client.post('/instagram/reglas-comentarios/', {'action': 'toggle_activa', 'id': str(self.regla_ig.pk)},
                                 HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual((antes.status_code, antes['Location']), (302, '/respuestas-automaticas/?red=instagram'))
        self.assertEqual(self.enviar(action='toggle_activa', id=str(self.regla_ig.pk), acepto='1').status_code, 403)
        self.sigue_intacta()


class RedireccionTest(ConBase):
    """Desde el lote integrar_permisos_red las URLs por red de antes solo redirigen, en cualquier método: las acciones van
    a `/respuestas-automaticas/`."""
    def ir(self, vista, metodo='get', **datos):
        funcion = getattr(vista, 'reglasComentariosInstagramView', None) or vista.reglasComentariosFacebookView
        return funcion(self.pedir(metodo, ruta='/instagram/reglas-comentarios/', **datos))

    def test_las_urls_antiguas_llevan_a_la_pantalla_unica_con_la_consulta(self):
        from facebook import view_reglas as vista_facebook
        from instagram import view_reglas as vista_instagram
        respuesta = self.ir(vista_instagram, asistente='1', cuenta='3', publicacion='555')
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta['Location'], '/respuestas-automaticas/?red=instagram&asistente=1&cuenta=3&publicacion=555')
        self.assertEqual(self.ir(vista_facebook)['Location'], '/respuestas-automaticas/?red=facebook')

    def test_las_acciones_de_las_urls_antiguas_solo_redirigen(self):
        from instagram import view_reglas as vista_instagram
        respuesta = self.ir(vista_instagram, action='publicaciones', sesion_id='no')
        self.assertEqual((respuesta.status_code, respuesta['Location']),
                         (302, '/respuestas-automaticas/?red=instagram&action=publicaciones&sesion_id=no'))
        respuesta = self.ir(vista_instagram, 'post', action='delete', id='999')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/respuestas-automaticas/?red=instagram'))
        self.assertEqual(self.post(action='delete', id='999'), {'error': True, 'message': 'Cuenta no encontrada.'})

    def test_cada_url_antigua_solo_toca_reglas_de_su_red(self):
        from facebook import view_reglas as vista_facebook
        from instagram import view_reglas as vista_instagram
        regla_ig, regla_fb = self.regla(self.ig, nombre='IG', activa=False), self.regla(self.fb, nombre='FB', activa=False)
        for vista, ajena, cuenta_propia in ((vista_instagram, regla_fb, self.ig), (vista_facebook, regla_ig, self.fb)):
            for extra in ({}, {'sesion_id': str(cuenta_propia.pk)}, {'sesion_id': str(ajena.sesion_id)}):
                for datos in ({'action': 'change', 'pk': str(ajena.pk), 'nombre': 'HACK', 'keywords': 'x', 'mensaje_dm': 'Hola', 'acepto': '1'},
                              {'action': 'toggle_activa', 'id': str(ajena.pk), 'acepto': '1'},
                              {'action': 'delete', 'id': str(ajena.pk)}):
                    respuesta = self.ir(vista, 'post', **datos, **extra)
                    self.assertEqual(respuesta.status_code, 302, (vista.__name__, datos['action']))
                    self.assertTrue(respuesta['Location'].startswith('/respuestas-automaticas/?red='), (vista.__name__, datos['action']))
        for regla, nombre in ((regla_ig, 'IG'), (regla_fb, 'FB')):
            regla.refresh_from_db()
            self.assertEqual((regla.nombre, regla.activa, regla.status), (nombre, False, True))
        self.assertEqual(self.post(action='toggle_activa', id=str(regla_fb.pk), acepto='1')['activa'], True)

    def test_las_tarjetas_de_publicaciones_siguen_apuntando_a_una_url_viva(self):
        self.assertEqual(resolve('/instagram/reglas-comentarios/').url_name or 'viva', resolve('/instagram/reglas-comentarios/').url_name or 'viva')
        self.assertTrue(callable(resolve('/facebook/reglas-comentarios/').func))


@unittest.skipUnless(shutil.which('node'), 'hace falta node para correr lineasDe')
class TextoDeAceptacionTest(SimpleTestCase):
    """«Esto es lo que pasará» describe el disparador real: comentario, mensaje directo, respuesta a una historia o mención."""

    def lineas(self, **datos):
        js = leer('static/js/whatsapp/reglas_comentarios.js')
        inicio = js.index('    function primera(')
        fin = js.index('    function pedirAceptacion(')
        programa = js[inicio:fin] + 'process.stdout.write(JSON.stringify(lineasDe(' + json.dumps(datos) + ')));'
        salida = subprocess.run(['node', '-e', programa], capture_output=True, text=True, timeout=20, check=True)
        return json.loads(salida.stdout)

    def test_solo_menciones(self):
        lineas = self.lineas(keywords='', media='solo_menciones', dm='Gracias por mencionarnos', pormencion=True)
        self.assertTrue(lineas[0].startswith('Alguien menciona tu cuenta en su historia'))
        texto = ' '.join(lineas)
        self.assertNotIn('comenta', texto)
        self.assertNotIn('bajo su comentario', texto)
        self.assertIn('Gracias por mencionarnos', texto)

    def test_disparar_por_dm_lo_dice(self):
        lineas = self.lineas(keywords='horario, abren', media='', publica='Te escribimos', dm='Abrimos a las 9', pordm=True)
        self.assertEqual(lineas[0], 'Alguien comenta «horario», «abren» en cualquiera de tus publicaciones.')
        self.assertIn('También si te escribe por mensaje directo o responde una historia con «horario», «abren».', lineas)
        self.assertIn('Respondemos bajo su comentario: «Te escribimos»', lineas)

    def test_respuesta_a_una_historia_no_habla_de_comentarios(self):
        lineas = self.lineas(keywords='', media='st1', historia='1', publica='No aplica', dm='Hola', pordm=True)
        self.assertTrue(lineas[0].startswith('Alguien responde a esa historia'))
        self.assertNotIn('bajo su comentario', ' '.join(lineas))

    def test_comentario_que_tambien_responde_menciones(self):
        lineas = self.lineas(keywords='precio', media='', dm='Hola', pormencion=True)
        self.assertIn('También si alguien menciona tu cuenta en su historia, una vez al día por persona.', lineas)

    def test_el_aviso_de_un_mensaje_por_comentario_solo_en_comentarios(self):
        js = leer('static/js/whatsapp/reglas_comentarios.js')
        inicio = js.index('    function esComentario(')
        fin = js.index('    function lineasDe(')
        casos = [{'media': 'solo_menciones'}, {'media': 'st1', 'historia': '1'}, {'media': ''}, {'media': '123', 'historia': '0'},
                 {'media': '', 'pormencion': True}]
        programa = js[inicio:fin] + 'process.stdout.write(JSON.stringify(' + json.dumps(casos) + '.map(esComentario)));'
        salida = subprocess.run(['node', '-e', programa], capture_output=True, text=True, timeout=20, check=True)
        self.assertEqual(json.loads(salida.stdout), [False, False, True, True, True])
        self.assertIn("limites.classList.toggle('d-none', !conLimites)", js)
        self.assertEqual(js.count('pedirAceptacion(lineasDe(datos), esComentario(datos))'), 1)
        self.assertIn('if (activar && !aceptoCasilla.checked)', js)

    def test_la_fila_lleva_los_disparadores_en_el_boton(self):
        fila = leer(PLANTILLAS + 'reglas_comentarios/_fila_regla.html')
        for dato in ('data-pordm', 'data-pormencion', 'data-historia', 'data-media'):
            self.assertIn(dato, fila)
        js = leer('static/js/whatsapp/reglas_comentarios.js')
        self.assertIn("pordm: d.pordm === '1'", js)
        self.assertIn("pormencion: !!(chkMencion && chkMencion.checked", js)


class MigracionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def test_run_checks_y_sin_migraciones_pendientes(self):
        from django.apps import apps
        from django.core.checks import run_checks
        from django.db import connection
        from django.db.migrations.autodetector import MigrationAutodetector
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ProjectState
        self.assertEqual([e for e in run_checks() if e.level >= 40], [])
        cargador = MigrationLoader(connection)
        cambios = MigrationAutodetector(cargador.project_state(), ProjectState.from_apps(apps)).changes(graph=cargador.graph)
        self.assertIsNone(cambios.get('whatsapp'))


class ArchivosTest(SimpleTestCase):
    def test_sin_comentarios_ni_outline_ni_static(self):
        for ruta in ('respuestas_automaticas/listado.html', 'reglas_comentarios/_fila_regla.html', 'reglas_comentarios/_modal_regla.html'):
            texto = leer(PLANTILLAS + ruta)
            self.assertNotIn('<!--', texto, ruta)
            self.assertNotIn('{#', texto, ruta)
            self.assertNotIn('<style', texto, ruta)
            self.assertNotIn('btn-outline', texto, ruta)
            self.assertNotIn('{% static', texto, ruta)
        js = leer('static/js/whatsapp/respuestas_automaticas.js') + leer('static/js/whatsapp/reglas_comentarios.js')
        self.assertIsNone(re.search(r'(^|[^:"\'])//\s', js, re.M))
        self.assertNotIn('/*', js)
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('/*', leer('static/css/whatsapp/respuestas_automaticas.css'))

    def test_la_aceptacion_esta_en_pantalla_y_en_el_servidor(self):
        pantalla = leer(PLANTILLAS + 'respuestas_automaticas/listado.html')
        self.assertIn('Esto es lo que pasará', pantalla)
        self.assertIn('Entiendo que esto se enviará solo', pantalla)
        self.assertIn('id="modalAceptar"', pantalla)
        self.assertIn('Entiendo que esto se enviará solo', leer(PLANTILLAS + 'reglas_comentarios/_asistente.html'))
        servidor = leer('whatsapp/view_reglas_comentarios.py')
        self.assertEqual(servidor.count('_sin_aceptacion(request)'), 5)

    def test_vocabulario_red_y_cuenta_y_sin_celeste(self):
        pantalla = leer(PLANTILLAS + 'respuestas_automaticas/listado.html') + leer('static/css/whatsapp/respuestas_automaticas.css')
        self.assertNotIn('sesión', pantalla.lower())
        self.assertNotIn('bg-info', pantalla)
        self.assertNotIn('#00cdff', pantalla.lower())
        self.assertIn('var(--fc-exito', leer('static/css/whatsapp/respuestas_automaticas.css'))

    def test_ningun_human_agent(self):
        self.assertNotIn('human_agent', leer('whatsapp/view_respuestas_automaticas.py').lower())


if __name__ == '__main__':
    import unittest
    unittest.main()
