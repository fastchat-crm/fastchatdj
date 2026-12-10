"""Pruebas del asistente de 3 pasos de respuestas automáticas (`whatsapp/asistente_reglas.py`, la vista de reglas de
comentarios, la tarjeta de Publicaciones y el script del voseo) con la base en memoria y Graph simulado:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_asistente_reglas
"""
import json
import os
import re
import tempfile
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import RequestFactory, SimpleTestCase, TestCase

from whatsapp import asistente_reglas as asistente
from whatsapp import publicaciones_unificadas as pub
from whatsapp import reglas_comentarios_base as base
from whatsapp import view_reglas_comentarios as vista
from whatsapp.test_cuentas_oauth import base_en_memoria

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOSEO = re.compile(
    r'\b(contame|decime|escribime|avisame|mandame|pasame|fijate|mirá|podés|tenés|querés|sabés|seguinos|escribinos|'
    r'contanos|vení|andá|elegí|tocá|hacé|acá|dale)\b', re.I)


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class PlantillasTest(SimpleTestCase):
    def test_hay_cuatro_plantillas_con_todo_lo_necesario(self):
        plantillas = asistente.plantillas('instagram')
        self.assertEqual([p['clave'] for p in plantillas], ['enlace', 'precios', 'sorteo', 'cita'])
        for p in plantillas:
            self.assertTrue(p['palabras'] and p['publica'] and p['mensaje'] and p['boton'], p['clave'])
            self.assertLessEqual(len(p['mensaje']), asistente.LIMITE_MENSAJE)
            self.assertLessEqual(len(p['boton']), 20)
            self.assertGreaterEqual(len(asistente.palabras_validas(p['palabras'])), 1)
            self.assertIn('{usuario}', p['mensaje'] + p['publica'], p['clave'])

    def test_sin_voseo_ni_en_plantillas_ni_en_reglas_base(self):
        textos = [campo for p in asistente.plantillas('instagram') for campo in (p['publica'], p['variantes'], p['mensaje'])]
        textos += [r.get(c, '') for r in base.REGLAS_BASE for c in ('respuesta_publica', 'variantes', 'mensaje_dm')]
        for texto in textos:
            self.assertIsNone(VOSEO.search(texto), texto)
        self.assertIsNone(VOSEO.search(leer('whatsapp/reglas_comentarios_base.py')))

    def test_pedir_seguir_solo_en_instagram(self):
        sorteo = lambda canal: next(p for p in asistente.plantillas(canal) if p['clave'] == 'sorteo')
        self.assertTrue(sorteo('instagram')['seguir'])
        self.assertFalse(sorteo('facebook')['seguir'])

    def test_las_plantillas_parten_de_las_reglas_base(self):
        precios = next(p for p in asistente.plantillas('facebook') if p['clave'] == 'precios')
        precio_base = next(r for r in base.REGLAS_BASE if r['nombre'] == 'Pregunta por precio')
        self.assertEqual(precios['publica'], precio_base['respuesta_publica'])
        self.assertIn('precios', precios['palabras'])

    def test_limites_de_meta_visibles(self):
        texto = ' '.join(asistente.LIMITES_META)
        for frase in ('un solo mensaje privado', '7 días', '24 horas'):
            self.assertIn(frase, texto)


class ValidarTest(SimpleTestCase):
    def regla(self, **datos):
        valores = {'keywords': 'precio', 'respuesta_publica': 'Hola', 'respuestas_publicas_extra': '',
                   'mensaje_dm': 'Mensaje', 'media_id': ''}
        valores.update(datos)
        return SimpleNamespace(lista_respuestas_publicas=lambda: [valores['respuesta_publica']] if valores['respuesta_publica'] else [], **valores)

    def test_exige_palabra_respuesta_y_mensaje(self):
        self.assertEqual(asistente.validar(self.regla(), []), '')
        self.assertIn('palabra clave', asistente.validar(self.regla(keywords=''), []))
        self.assertIn('palabra clave', asistente.validar(self.regla(keywords=' , a , '), []))
        self.assertIn('respuesta pública', asistente.validar(self.regla(respuesta_publica=''), []))
        self.assertIn('mensaje privado', asistente.validar(self.regla(mensaje_dm=''), []))
        self.assertIn('640', asistente.validar(self.regla(mensaje_dm='x' * 641), []))

    def test_publicacion_con_formato_valido(self):
        self.assertEqual(asistente.publicacion_valida('17895_123-ab'), '17895_123-ab')
        for malo in ('<script>', 'a b', '', 'x' * 121, "1';--"):
            self.assertEqual(asistente.publicacion_valida(malo), '')
        self.assertIn('no es válida', asistente.validar(self.regla(media_id='<b>'), []))


class ConBase(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigInstagram, ConfigMessenger, SesionWhatsApp
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(vista, 'log').start()
        self.yo = Usuario.objects.create_user(username='yo', password='x', is_staff=True)
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True)

        def sesion(proveedor, dueno, nombre):
            return SesionWhatsApp.objects.create(nombre=nombre, session_id=f'{proveedor}-{nombre}', proveedor=proveedor,
                                                 usuario=dueno, estado='conectado')

        self.ig = sesion('instagram', self.yo, 'Marca')
        self.fb = sesion('messenger', self.yo, 'Pagina')
        self.ig_ajena = sesion('instagram', self.otro, 'Ajena')
        ConfigInstagram.objects.create(sesion=self.ig, ig_user_id='ig1', access_token='t', username='u1')
        ConfigInstagram.objects.create(sesion=self.ig_ajena, ig_user_id='ig2', access_token='t', username='u2')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='pg1', access_token='t', page_name='Pagina')
        self.fabrica = RequestFactory()

    def post(self, usuario, canal='instagram', **datos):
        request = self.fabrica.post('/instagram/reglas-comentarios/', datos)
        request.user = usuario
        respuesta = vista.reglasComentariosView(request, canal)
        return json.loads(respuesta.content)

    def get(self, usuario, canal='instagram', **consulta):
        request = self.fabrica.get('/instagram/reglas-comentarios/', consulta)
        request.user = usuario
        return vista.reglasComentariosView(request, canal)

    def datos_regla(self, sesion, **extra):
        datos = {'action': 'add', 'asistente': '1', 'sesion_id': str(sesion.pk), 'nombre': 'Precios · precio',
                 'keywords': 'precio, info', 'media_id': '', 'respuesta_publica': '¡Listo {usuario}!',
                 'respuestas_publicas_extra': 'Revisa tus mensajes\nTe escribimos', 'mensaje_dm': 'Hola {usuario}',
                 'link1_titulo': 'Ver precios', 'link1_url': 'https://tienda.com/precios', 'activa': 'on', 'acepto': '1'}
        datos.update(extra)
        return datos


class CrearTest(ConBase):
    def test_crea_regla_activa_con_enlace_rastreado_y_orden(self):
        from whatsapp.models import EnlaceRastreado, ReglaComentario
        respuesta = self.post(self.yo, **self.datos_regla(self.ig))
        self.assertFalse(respuesta['error'], respuesta)
        regla = ReglaComentario.objects.get()
        self.assertEqual((regla.sesion_id, regla.canal, regla.activa, regla.orden), (self.ig.pk, 'instagram', True, asistente.ORDEN_TODAS))
        self.assertEqual(regla.lista_keywords(), ['precio', 'info'])
        self.assertEqual(len(regla.lista_respuestas_publicas()), 3)
        enlace = EnlaceRastreado.objects.get(regla=regla)
        self.assertEqual((enlace.titulo, enlace.url_destino, len(enlace.codigo) > 3), ('Ver precios', 'https://tienda.com/precios', True))

    def test_con_publicacion_va_primero(self):
        from whatsapp.models import ReglaComentario
        self.post(self.yo, **self.datos_regla(self.ig, media_id='17895_42'))
        regla = ReglaComentario.objects.get()
        self.assertEqual((regla.media_id, regla.orden), ('17895_42', asistente.ORDEN_PUBLICACION))

    def test_cuenta_ajena_no_se_puede_usar(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(self.yo, **self.datos_regla(self.ig_ajena))
        self.assertEqual(respuesta, {'error': True, 'message': 'Cuenta no encontrada.'})
        respuesta = self.post(self.otro, **self.datos_regla(self.ig))
        self.assertEqual(respuesta, {'error': True, 'message': 'Cuenta no encontrada.'})
        self.assertEqual(ReglaComentario.objects.count(), 0)

    def test_cuenta_de_otra_red_no_se_mezcla(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(self.yo, canal='instagram', **self.datos_regla(self.fb))
        self.assertTrue(respuesta['error'])
        self.assertEqual(ReglaComentario.objects.count(), 0)

    def test_sin_palabra_clave_no_se_crea(self):
        from whatsapp.models import ReglaComentario
        for malas in ('', ' , ', 'a'):
            respuesta = self.post(self.yo, **self.datos_regla(self.ig, keywords=malas))
            self.assertTrue(respuesta['error'])
            self.assertIn('palabra clave', respuesta['message'])
        self.assertEqual(ReglaComentario.objects.count(), 0)

    def test_enlace_con_otro_esquema_no_se_guarda(self):
        from whatsapp.models import ReglaComentario
        for url in ('javascript:alert(1)', 'ftp://x.com/a', 'tienda.com', 'http://tienda.com/precios'):
            respuesta = self.post(self.yo, **self.datos_regla(self.ig, link1_url=url))
            self.assertTrue(respuesta['error'], url)
        self.assertEqual(ReglaComentario.objects.count(), 0)

    def test_publicacion_con_formato_raro_se_rechaza(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(self.yo, **self.datos_regla(self.ig, media_id='"><script>'))
        self.assertTrue(respuesta['error'])
        self.assertEqual(ReglaComentario.objects.count(), 0)

    def test_exigir_seguir_solo_en_instagram(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(self.yo, canal='facebook', **self.datos_regla(self.fb, exigir_seguir='on'))
        self.assertTrue(respuesta['error'])
        respuesta = self.post(self.yo, **self.datos_regla(self.ig, exigir_seguir='on'))
        self.assertFalse(respuesta['error'])
        self.assertTrue(ReglaComentario.objects.get().exigir_seguir)

    def test_facebook_crea_con_su_canal(self):
        from whatsapp.models import ReglaComentario
        respuesta = self.post(self.yo, canal='facebook', **self.datos_regla(self.fb))
        self.assertFalse(respuesta['error'], respuesta)
        self.assertEqual(ReglaComentario.objects.get().canal, 'facebook')

    def test_nombre_largo_se_recorta(self):
        from whatsapp.models import ReglaComentario
        self.post(self.yo, **self.datos_regla(self.ig, nombre='n' * 300))
        self.assertEqual(len(ReglaComentario.objects.get().nombre), 120)

    def test_el_formulario_clasico_sigue_igual(self):
        from whatsapp.models import ReglaComentario
        datos = self.datos_regla(self.ig, keywords='')
        datos.pop('asistente')
        datos['orden'] = '7'
        respuesta = self.post(self.yo, **datos)
        self.assertFalse(respuesta['error'], respuesta)
        self.assertEqual(ReglaComentario.objects.get().orden, 7)


class PublicacionesTest(ConBase):
    def crudo(self, id_, tipo='IMAGE', producto='FEED'):
        return {'id': id_, 'media_type': tipo, 'media_product_type': producto, 'caption': f'Texto {id_} ' + 'x' * 200,
                'media_url': f'https://cdn.ejemplo.com/{id_}.jpg', 'permalink': f'https://www.instagram.com/p/{id_}/',
                'timestamp': '2026-11-20T10:00:00+0000', 'like_count': 1, 'comments_count': 2}

    def pedir(self, usuario, sesion, canal='instagram', resultado=None):
        with mock.patch.object(pub, 'publicaciones_en_vivo', return_value={sesion.pk: resultado or {'publicaciones': []}}) as en_vivo:
            respuesta = self.get(usuario, canal, action='publicaciones', sesion_id=str(sesion.pk))
        return json.loads(respuesta.content), en_vivo

    def test_devuelve_las_publicaciones_de_la_cuenta_propia(self):
        json_, en_vivo = self.pedir(self.yo, self.ig, resultado={'publicaciones': [self.crudo('a1'), self.crudo('a2', 'VIDEO', 'REELS')]})
        self.assertFalse(json_['error'])
        self.assertEqual({p['id'] for p in json_['publicaciones']}, {'a1', 'a2'})
        primera = json_['publicaciones'][0]
        self.assertLessEqual(len(primera['texto']), asistente.LIMITE_TEXTO)
        self.assertEqual(set(primera), {'id', 'imagen', 'texto', 'tipo', 'icono', 'fecha'})
        self.assertEqual([c.pk for c in en_vivo.call_args.args[0]], [self.ig.pk])

    def test_cuenta_ajena_o_de_otra_red_responde_como_inexistente(self):
        for usuario, sesion, canal in ((self.yo, self.ig_ajena, 'instagram'), (self.otro, self.ig, 'instagram'),
                                       (self.yo, self.fb, 'instagram'), (self.yo, self.ig, 'facebook')):
            json_, en_vivo = self.pedir(usuario, sesion, canal)
            self.assertEqual(json_, {'error': True, 'message': 'Cuenta no encontrada.'})
            en_vivo.assert_not_called()
        respuesta = self.get(self.yo, action='publicaciones', sesion_id='no-es-un-numero')
        self.assertTrue(json.loads(respuesta.content)['error'])

    def test_sin_historias_y_con_error_legible(self):
        solo = self.crudo('h1', 'IMAGE', 'STORY')
        json_, _ = self.pedir(self.yo, self.ig, resultado={'publicaciones': [solo]})
        self.assertEqual(json_['publicaciones'], [])
        json_, _ = self.pedir(self.yo, self.ig, resultado={'error': 'Meta no respondió a tiempo. Vuelve a cargar en un momento.'})
        self.assertEqual(json_, {'error': True, 'message': 'Meta no respondió a tiempo. Vuelve a cargar en un momento.', 'historias': []})

    def test_tiktok_no_tiene_asistente(self):
        respuesta = self.get(self.yo, canal='tiktok', action='publicaciones', sesion_id=str(self.ig.pk))
        self.assertTrue(json.loads(respuesta.content)['error'])


class DatosAsistenteTest(ConBase):
    """Datos del asistente en Respuestas automáticas (`datos_asistente_unificado`), la única pantalla de reglas desde el
    lote integrar_permisos_red (la lista por red de `view_reglas_comentarios` era inalcanzable y se borró)."""

    def datos(self, canal='instagram', **consulta):
        from whatsapp.view_respuestas_automaticas import datos_asistente_unificado
        request = self.fabrica.get('/respuestas-automaticas/', consulta)
        request.user = self.yo
        sesiones = [self.ig] if canal == 'instagram' else [self.fb] if canal == 'facebook' else []
        for sesion in sesiones:
            sesion.canal_regla = canal
        return datos_asistente_unificado(request, sesiones)

    def test_abre_con_cuenta_y_publicacion_validas(self):
        datos = self.datos(asistente='1', cuenta=str(self.ig.pk), publicacion='123_456')
        self.assertEqual((datos['abrir'], datos['cuenta'], datos['publicacion']), (True, self.ig.pk, '123_456'))

    def test_ignora_cuenta_ajena_y_publicacion_rara(self):
        datos = self.datos(asistente='1', cuenta=str(self.ig_ajena.pk), publicacion='<img src=x>')
        self.assertEqual((datos['cuenta'], datos['publicacion']), (None, ''))
        self.assertFalse(self.datos()['abrir'])

    def test_no_aplica_a_tiktok(self):
        self.assertIsNone(self.datos(canal='tiktok'))

    def test_las_cuentas_solo_traen_id_nombre_y_red(self):
        datos = self.datos()
        self.assertEqual(datos['cuentas'], [{'id': self.ig.pk, 'nombre': 'Marca', 'canal': 'instagram'}])


class TarjetaTest(SimpleTestCase):
    def publicacion(self, **datos):
        base_ = {'red': 'instagram', 'cuenta_id': 7, 'id': '555', 'propia': True, 'segmento': 'publicaciones',
                 'url_pantalla': '', 'url_comentarios': '', 'url_reglas': '', 'url_asistente': ''}
        base_.update(datos)
        return base_

    def enlazar(self, **datos):
        p = self.publicacion(**datos)
        with mock.patch.object(pub.bandeja, 'puede_abrir', return_value=True), \
                mock.patch.object(pub.bandeja, 'url_comentarios', return_value='/comentarios/instagram/'), \
                mock.patch.object(pub.bandeja, 'url_comentarios_red', return_value='/instagram/comentarios/'):
            pub.enlazar([p], set())
        return p

    def test_la_tarjeta_propia_lleva_crear_con_la_publicacion_firmada(self):
        from whatsapp.reglas_publicacion import url_de_publicacion
        p = self.enlazar()
        self.assertEqual(p['url_asistente'], url_de_publicacion(7, '555', 'instagram', crear=1))

    def test_ni_la_ajena_ni_la_historia_lo_llevan(self):
        self.assertEqual(self.enlazar(propia=False)['url_asistente'], '')
        self.assertEqual(self.enlazar(segmento='historias')['url_asistente'], '')

    def test_la_tarjeta_muestra_la_opcion_solo_si_hay_enlace(self):
        html = leer('whatsapp/templates/whatsapp/publicaciones/_tarjeta.html')
        self.assertIn('{% if p.url_asistente %}', html)
        self.assertIn('Crear respuesta automática', html)


class ArchivosTest(SimpleTestCase):
    def test_sin_comentarios_ni_style_ni_human_agent(self):
        html = leer('whatsapp/templates/whatsapp/reglas_comentarios/_asistente.html')
        js = leer('static/js/whatsapp/asistente_reglas.js')
        css = leer('static/css/whatsapp/asistente_reglas.css')
        self.assertNotIn('<!--', html)
        self.assertNotIn('{#', html)
        self.assertNotIn('<style', html)
        self.assertNotIn('/*', css)
        self.assertIsNone(re.search(r'(^|[^:"\'])//\s', js, re.M))
        self.assertNotIn('/*', js)
        self.assertIn('{% csrf_token %}', html)
        self.assertNotIn('{% static', html)
        for ruta in ('whatsapp/asistente_reglas.py', 'whatsapp/view_reglas_comentarios.py',
                     'static/js/whatsapp/asistente_reglas.js', 'whatsapp/templates/whatsapp/reglas_comentarios/_asistente.html'):
            self.assertNotIn('human_agent', leer(ruta).lower().replace('"human_agent"', ''), ruta)
            self.assertNotIn('HUMAN_AGENT', leer(ruta))

    def test_el_js_no_usa_html_crudo_de_graph(self):
        js = leer('static/js/whatsapp/asistente_reglas.js')
        self.assertNotIn('innerHTML', js)
        self.assertNotIn('insertAdjacentHTML', js)
        self.assertNotIn('document.write', js)

    def test_sin_outline_ni_voseo_en_la_pantalla(self):
        for ruta in ('whatsapp/templates/whatsapp/reglas_comentarios/_asistente.html',
                     'static/js/whatsapp/asistente_reglas.js', 'whatsapp/asistente_reglas.py'):
            texto = leer(ruta)
            self.assertNotIn('btn-outline', texto, ruta)
            self.assertIsNone(VOSEO.search(texto), ruta)

    def test_el_listado_enlaza_la_hoja_y_el_script_con_version(self):
        html = leer('whatsapp/templates/whatsapp/respuestas_automaticas/listado.html')
        self.assertIn('/static/css/whatsapp/asistente_reglas.css?v1.5', html)
        self.assertIn('/static/js/whatsapp/asistente_reglas.js?v1.3', html)
        self.assertIn("{% include 'whatsapp/reglas_comentarios/_asistente.html' %}", html)
        self.assertIn('Crear respuesta automática', html)


class ScriptVoseoTest(ConBase):
    def setUp(self):
        super().setUp()
        from scripts import corregir_voseo_reglas_base as script
        self.script = script

    def regla(self, nombre, **campos):
        from whatsapp.models import ReglaComentario
        regla = ReglaComentario(sesion=self.ig, canal='instagram', nombre=nombre, keywords='x', **campos)
        regla.usuario_creacion = self.yo
        regla.save()
        return regla

    def test_los_cambios_coinciden_con_las_reglas_base_actuales(self):
        por_nombre = {r['nombre']: r for r in base.REGLAS_BASE}
        columna = {'respuesta_publica': 'respuesta_publica', 'variantes': 'variantes', 'mensaje_dm': 'mensaje_dm'}
        self.assertEqual(len(self.script.CAMBIOS), 7)
        for nombre, campos in self.script.CAMBIOS.items():
            for campo, (antes, despues) in campos.items():
                self.assertEqual(despues, por_nombre[nombre][columna[campo]], (nombre, campo))
                self.assertIsNotNone(VOSEO.search(antes), (nombre, campo))
                self.assertIsNone(VOSEO.search(despues), (nombre, campo))

    def test_vista_previa_aplicar_y_revertir(self):
        from whatsapp.models import ReglaComentario
        antes, despues = self.script.CAMBIOS['Pregunta por precio']['mensaje_dm']
        sembrada = self.regla('Pregunta por precio', mensaje_dm=antes)
        editada = self.regla('Quiere comprar', mensaje_dm='Texto propio del cliente que no se debe tocar')
        ya = self.regla('Pide información', mensaje_dm=self.script.CAMBIOS['Pide información']['mensaje_dm'][1])
        estados = {(f[1], f[5]) for f in self.script.plan()}
        self.assertEqual(estados, {('Pregunta por precio', 'cambiar'), ('Quiere comprar', 'editada'), ('Pide información', 'ya_corregida')})
        self.assertEqual(ReglaComentario.objects.get(pk=sembrada.pk).mensaje_dm, antes)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta, cuantos = self.script.aplicar(carpeta)
            self.assertEqual(cuantos, 1)
            self.assertEqual(ReglaComentario.objects.get(pk=sembrada.pk).mensaje_dm, despues)
            self.assertEqual(ReglaComentario.objects.get(pk=editada.pk).mensaje_dm, 'Texto propio del cliente que no se debe tocar')
            self.assertEqual(self.script.aplicar(carpeta)[1], 0)
            ReglaComentario.objects.filter(pk=sembrada.pk).update(mensaje_dm='El cliente lo volvió a editar')
            self.assertEqual(self.script.revertir(ruta), (0, 1))
            ReglaComentario.objects.filter(pk=sembrada.pk).update(mensaje_dm=despues)
            self.assertEqual(self.script.revertir(ruta), (1, 1))
            self.assertEqual(ReglaComentario.objects.get(pk=sembrada.pk).mensaje_dm, antes)

    def test_el_respaldo_se_escribe_antes_de_los_update(self):
        from whatsapp.models import ReglaComentario
        antes, _despues = self.script.CAMBIOS['Pregunta por precio']['mensaje_dm']
        sembrada = self.regla('Pregunta por precio', mensaje_dm=antes)
        with tempfile.TemporaryDirectory() as carpeta:
            with mock.patch('django.db.models.query.QuerySet.update', side_effect=RuntimeError('falla el UPDATE')):
                with self.assertRaises(RuntimeError):
                    self.script.aplicar(carpeta)
            archivos = os.listdir(carpeta)
            self.assertEqual(len(archivos), 1)
            with open(os.path.join(carpeta, archivos[0]), encoding='utf-8') as archivo:
                cambios = json.load(archivo)['cambios']
        self.assertEqual([(c['id'], c['columna'], c['antes']) for c in cambios], [(sembrada.pk, 'mensaje_dm', antes)])
        self.assertEqual(ReglaComentario.objects.get(pk=sembrada.pk).mensaje_dm, antes)

    def test_el_script_solo_escribe_las_tres_columnas_de_texto(self):
        fuente = leer('scripts/corregir_voseo_reglas_base.py')
        self.assertEqual(sorted(re.findall(r"'(\w+)': '(\w+)'", fuente.split('COLUMNA =')[1].split('\n')[0])),
                         [('mensaje_dm', 'mensaje_dm'), ('respuesta_publica', 'respuesta_publica'), ('variantes', 'respuestas_publicas_extra')])
        self.assertIn('--aplicar', fuente)
        self.assertIn('--revertir', fuente)


if __name__ == '__main__':
    import unittest
    unittest.main()
