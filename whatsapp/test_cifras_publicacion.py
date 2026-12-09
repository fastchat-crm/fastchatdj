"""Pruebas de la ventana "Cifras de la publicación" (`whatsapp/cifras_publicacion.py` y
`view_publicaciones_unificadas.cifrasPublicacionView`) sin base de datos ni red: cuentas, Graph y Redis simulados con las
herramientas de `whatsapp.test_publicaciones_unificadas`. Desde la raíz del árbol:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cifras_publicacion
"""
import json
import re
import unittest
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

from django.http import HttpResponse
from django.template.loader import render_to_string

from whatsapp import bandeja
from whatsapp import cifras_publicacion as cifras
from whatsapp import publicaciones_unificadas as pub
from whatsapp import test_publicaciones_unificadas as base
from whatsapp import view_publicaciones_unificadas as vista
from whatsapp.models import MetricaPublicacionDia

INSTAGRAM, FACEBOOK = base.INSTAGRAM, base.FACEBOOK
HOY = date(2026, 12, 5)


def foto(dias_atras, **valores):
    datos = {'fecha': HOY - timedelta(days=dias_atras), 'tipo': '', 'publicada_en': None, 'texto_corto': 'Guardada',
             'enlace': '', 'miniatura': '', 'faltan': []}
    for campo in ('me_gusta', 'comentarios', 'compartidos', 'guardados', 'vistas', 'alcance'):
        datos[campo] = valores.pop(campo, None)
    datos.update(valores)
    return datos


class ServicioFalso:
    def __init__(self, respuesta=None, error=None):
        self.respuesta, self.error, self.llamadas = respuesta, error, []

    def _graph_request(self, metodo, ruta, config, params=None, timeout=15, **_):
        self.llamadas.append((metodo, ruta, dict(params or {})))
        if self.error:
            raise self.error
        return self.respuesta


def reacciones_graph(total=30, personas=(('Ana Pérez', 'LOVE'), ('Luis Mora', 'LIKE'))):
    datos = {'reactions': {'data': [{'id': str(n), 'name': nombre, 'type': tipo} for n, (nombre, tipo) in enumerate(personas)],
                           'summary': {'total_count': total}}}
    for tipo, cantidad in (('like', 20), ('love', 8), ('haha', 2), ('wow', 0), ('sad', 0), ('angry', 0), ('care', 0)):
        datos[f'reaccion_{tipo}'] = {'data': [], 'summary': {'total_count': cantidad}}
    return {'success': True, 'status': 200, 'data': datos, 'error': None}


class Base(base.SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(cifras, 'estado_compartido', self.redis))
        self.fotos = self.parchear(mock.patch.object(cifras, 'fotos', return_value=[]))
        self.usuario = base.Usuario(base.DUENO)

    def servicio(self, **kw):
        servicio = ServicioFalso(**kw)
        self.parchear(mock.patch.object(pub, '_servicio', return_value=servicio))
        return servicio

    def abrir(self, cuenta, red, media_id, pestana='reacciones'):
        request = self.peticion(cifras.URL, self.usuario, pestana=pestana)
        return vista._render_cifras(request, cuenta=cuenta, red=red, media_id=media_id)


class PermisosTest(Base):
    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=base.RUTAS_PUBLICACIONES))
        self.guardia = self.parchear(mock.patch.object(bandeja, 'con_guardia', return_value=HttpResponse('ok')))
        self.visibles = self.parchear(mock.patch.object(pub, 'cuentas_visibles'))
        self.encontrada = None
        self.visibles.return_value.filter.return_value.only.return_value.first.side_effect = lambda: self.encontrada

    def pedir(self, **datos):
        from autenticacion.models import Usuario as UsuarioModelo
        request = self.peticion(cifras.URL, UsuarioModelo(pk=base.DUENO, is_superuser=False, is_staff=True), **datos)
        return vista.cifrasPublicacionView(request)

    def test_cuenta_visible_pasa_por_la_guardia_de_la_llave_de_su_red(self):
        self.encontrada = INSTAGRAM
        self.assertEqual(self.pedir(cuenta='11', publicacion='ig-1', pestana='vistas').content, b'ok')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/publicaciones/instagram/', vista._render_cifras))
        self.assertEqual(kw, {'cuenta': INSTAGRAM, 'red': 'instagram', 'media_id': 'ig-1'})
        self.visibles.return_value.filter.assert_called_with(pk=11)

    def test_ajena_inexistente_o_rara_da_404_sin_revelar_nada(self):
        respuestas = []
        for valor in ('21', '999'):
            respuestas.append(self.pedir(cuenta=valor, publicacion='ig-1'))
        self.encontrada = INSTAGRAM
        respuestas.append(self.pedir(cuenta='11', publicacion=''))
        respuestas.append(self.pedir(cuenta='11', publicacion='x' * (cifras.LARGO_ID + 1)))
        self.visibles.reset_mock()
        for valor in ('x', '-1', '0', '²', '99999999999', ''):
            respuestas.append(self.pedir(cuenta=valor, publicacion='ig-1'))
        self.visibles.assert_not_called()
        for respuesta in respuestas:
            self.assertEqual(respuesta.status_code, 404)
            self.assertEqual(json.loads(respuesta.content), {'error': True, 'message': 'Publicación no encontrada.'})
        self.guardia.assert_not_called()

    def test_una_red_que_el_rol_no_abre_da_404(self):
        self.rutas.return_value = base.SOLO_FACEBOOK
        self.encontrada = INSTAGRAM
        self.assertEqual(self.pedir(cuenta='11', publicacion='ig-1').status_code, 404)
        self.guardia.assert_not_called()
        self.encontrada = FACEBOOK
        self.pedir(cuenta='12', publicacion='fb-1')
        self.assertEqual(self.guardia.call_args.args[1], '/publicaciones/facebook/')

    def test_publicacion_que_no_es_de_la_cuenta_da_404(self):
        self.graph_simulado()
        respuesta = self.abrir(INSTAGRAM, 'instagram', 'fb-1')
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(json.loads(respuesta.content)['message'], 'Publicación no encontrada.')

    def test_ruta_registrada_antes_de_la_pantalla(self):
        urls = base.leer('fastchatdj/urls.py')
        self.assertIn("path('publicaciones/cifras/', cifrasPublicacionView),", urls)
        self.assertLess(urls.index("path('publicaciones/cifras/'"), urls.index('publicacionesUnificadasView),'))

class ReaccionesTest(Base):
    def test_facebook_cuenta_cada_tipo_y_quien_reacciono_en_una_llamada_guardada_5_minutos(self):
        self.graph_simulado()
        servicio = self.servicio(respuesta=reacciones_graph())
        html = self.abrir(FACEBOOK, 'facebook', 'fb-1').content.decode()
        self.assertEqual(len(servicio.llamadas), 1)
        metodo, ruta, params = servicio.llamadas[0]
        self.assertEqual((metodo, ruta), ('get', 'fb-1'))
        self.assertIn('reactions.limit(25).summary(total_count){name,type}', params['fields'])
        for tipo in ('LIKE', 'LOVE', 'HAHA', 'WOW', 'SAD', 'ANGRY', 'CARE'):
            self.assertIn(f'reactions.type({tipo}).limit(0).summary(total_count).as(reaccion_{tipo.lower()})', params['fields'])
        self.assertIn('<strong>30</strong><span>reacciones en total</span>', html)
        tipos = re.findall(r'<span class="cif-tipo-nombre">([^<]+)</span><strong>(\d+)</strong>', html)
        self.assertEqual(tipos, [('Me gusta', '20'), ('Me encanta', '8'), ('Me importa', '0'), ('Me divierte', '2'),
                                 ('Me asombra', '0'), ('Me entristece', '0'), ('Me enoja', '0')])
        personas = re.findall(r'<span class="cif-persona-nombre">([^<]+)</span><span class="cif-persona-tipo">'
                              r'<i class="([^"]+)" aria-hidden="true"></i>([^<]+)</span>', html)
        self.assertEqual(personas, [('Ana Pérez', 'fa fa-heart', 'Me encanta'), ('Luis Mora', 'fa fa-thumbs-up', 'Me gusta')])
        self.assertIn('Mostramos las primeras 2 de 30.', html)
        self.assertIn('class="nav-link cif-pestana active" id="cif-pestana-reacciones"', html)
        clave = next(c for c in self.redis.datos if c.startswith('publicaciones_cifras:reacciones:12:'))
        self.assertEqual(self.redis.ttl[clave], 300)
        self.abrir(FACEBOOK, 'facebook', 'fb-1', 'compartidas')
        self.assertEqual(len(servicio.llamadas), 1)

    def test_instagram_youtube_y_linkedin_solo_el_total_con_su_nota(self):
        self.graph_simulado()
        servicio = self.servicio(respuesta=reacciones_graph())
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-1').content.decode()
        self.assertEqual(servicio.llamadas, [])
        self.assertIn('<strong>10</strong><span>me gusta en total</span>', html)
        self.assertIn('Instagram solo entrega el total de me gusta; no dice quién los dio.', html)
        self.assertNotIn('cif-personas', html)
        self.assertIn('no dice quién los dio', cifras.NOTA_SOLO_TOTAL['youtube'])
        self.assertIn('no dice quién reaccionó', cifras.NOTA_SOLO_TOTAL['linkedin'])

    def test_errores_de_meta_en_palabras_del_usuario_nunca_un_500(self):
        casos = (
            ({'code': 190, 'error_subcode': 463, 'message': 'Session has expired access_token=SECRETO'}, 'Vuelve a conectar'),
            ({'code': 200, 'message': '(#200) Permissions error access_token=SECRETO'}, 'pages_read_engagement'),
            ({'code': 10, 'message': 'x'}, 'pages_read_engagement'),
            ({'code': 4, 'message': 'x'}, 'esperar unos minutos'),
            ({'code': 1, 'message': 'x'}, 'Facebook no entregó el detalle de las reacciones'),
            ('https://graph.facebook.com/?access_token=SECRETO timeout', 'Facebook no entregó el detalle de las reacciones'),
        )
        for error, esperado in casos:
            with self.subTest(error=error):
                self.redis.datos.clear()
                self.graph_simulado()
                self.servicio(respuesta={'success': False, 'status': 400, 'data': {}, 'error': error})
                respuesta = self.abrir(FACEBOOK, 'facebook', 'fb-1')
                html = respuesta.content.decode()
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn(esperado, html)
                self.assertNotIn('SECRETO', html)
                self.assertIn('cif-nota-error', html)
                clave = next(c for c in self.redis.datos if c.startswith('publicaciones_cifras:reacciones:'))
                self.assertEqual(self.redis.ttl[clave], cifras.TTL_ERROR)

    def test_una_excepcion_del_servicio_o_del_armado_no_rompe_la_ventana(self):
        self.graph_simulado()
        self.servicio(error=RuntimeError('access_token=SECRETO'))
        html = self.abrir(FACEBOOK, 'facebook', 'fb-1').content.decode()
        self.assertIn('Facebook no entregó el detalle de las reacciones', html)
        with mock.patch.object(cifras, 'contexto', side_effect=ValueError('roto')):
            respuesta = self.abrir(FACEBOOK, 'facebook', 'fb-1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(cifras.ERROR_GENERAL, respuesta.content.decode())

    def test_sin_configuracion_guardada(self):
        self.graph_simulado()
        with mock.patch.object(pub, 'configuraciones', return_value={}):
            self.assertEqual(cifras.reacciones_facebook(FACEBOOK, 'fb-1'), {'error': cifras.SIN_CONEXION})

    def test_si_la_red_no_entrega_la_lista_se_explica_sin_404(self):
        self.graph_simulado({INSTAGRAM.session_id: {'success': False, 'error': {'code': 190, 'error_subcode': 463}}})
        respuesta = self.abrir(INSTAGRAM, 'instagram', 'ig-9')
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Vuelve a conectar', respuesta.content.decode())
        self.assertIn('role="alert"', respuesta.content.decode())


class FotosDiariasTest(Base):
    def test_vistas_con_evolucion_barras_alcance_y_guardados(self):
        self.graph_simulado()
        self.fotos.return_value = [foto(2, vistas=100, alcance=80, guardados=1, compartidos=2),
                                   foto(1, vistas=None, alcance=90, compartidos=3),
                                   foto(0, vistas=200, alcance=150, guardados=4, compartidos=5)]
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-1', 'vistas').content.decode()
        self.assertIn('class="nav-link cif-pestana active" id="cif-pestana-vistas"', html)
        self.assertIn('<strong>200</strong><span>vistas</span>', html)
        self.assertIn('<strong>150</strong><span>alcance</span>', html)
        self.assertIn('<strong>4</strong><span>guardados</span>', html)
        panel = html.split('id="cif-panel-vistas"', 1)[1].split('id="cif-panel-compartidas"', 1)[0]
        barras = re.findall(r'class="cif-barra (cif-nivel-\d+)( cif-barra-vacia)?"', panel)
        self.assertEqual(barras, [('cif-nivel-5', ''), ('cif-nivel-0', ' cif-barra-vacia'), ('cif-nivel-10', '')])
        filas = re.findall(r'<tr>\s*<th scope="row"><time datetime="([\d-]+)">[^<]+</time></th>\s*'
                           r'<td class="text-end">([^<]+)</td>\s*<td class="text-end">([^<]+)</td>', panel)
        self.assertEqual(filas, [('2026-12-05', '200', '+100'), ('2026-12-04', '—', '—'), ('2026-12-03', '100', '—')])
        self.assertIn('<th scope="col" class="text-end">Alcance</th>', panel)
        compartidas = html.split('id="cif-panel-compartidas"', 1)[1]
        self.assertIn('Las redes no dicen quién compartió', compartidas)
        self.assertIn('<td class="text-end">+2</td>', compartidas)
        self.assertNotIn('Alcance', compartidas)

    def test_sin_fotos_explica_por_que(self):
        self.graph_simulado()
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-1', 'vistas').content.decode()
        self.assertIn('Todavía no hay fotos diarias de esta publicación; se toman una vez al día.', html)
        self.assertNotIn('cif-barras', html)

    def test_vistas_que_la_red_no_entrego_dicen_por_que(self):
        self.graph_simulado()
        self.fotos.return_value = [foto(0, me_gusta=3, faltan=['vistas', 'alcance'])]
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-1', 'vistas').content.decode()
        self.assertIn('instagram_manage_insights', html)
        self.fotos.return_value = [foto(0, me_gusta=3)]
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-1', 'vistas').content.decode()
        self.assertIn(cifras.SIN_VISTAS, html)

    def test_una_publicacion_vieja_sale_de_su_ultima_foto(self):
        self.graph_simulado()
        self.fotos.return_value = [foto(0, me_gusta=7, vistas=40, texto_corto='Del verano')]
        html = self.abrir(INSTAGRAM, 'instagram', 'ig-vieja').content.decode()
        self.assertIn('Del verano', html)
        self.assertIn('<strong>7</strong><span>me gusta en total</span>', html)

    def test_serie(self):
        filas = cifras.serie([foto(1, vistas=0), foto(0, vistas=0)], 'vistas')
        self.assertEqual([(f['nivel'], f['sumo']) for f in filas], [(0, None), (0, 0)])


class ConsultasTest(base.SinBaseDeDatos):
    def test_las_cuentas_salen_del_alcance_de_la_pantalla(self):
        from autenticacion.models import Usuario as UsuarioModelo
        capturadas = self.consultas_capturadas()
        self.assertIsNone(cifras.cuenta_visible(UsuarioModelo(pk=base.DUENO, is_superuser=False, is_staff=True), (), '11'))
        sql = [texto for modelo, texto in capturadas if '"id" = 11' in texto]
        self.assertEqual(len(sql), 1)
        self.assertIn(f'"usuario_id" = {base.DUENO}', sql[0])

    def test_las_fotos_son_de_esa_cuenta_y_publicacion_en_los_ultimos_14_dias(self):
        capturadas = self.consultas_capturadas()
        self.assertEqual(cifras.fotos(INSTAGRAM, 'ig-1', HOY), [])
        modelo, sql = capturadas[0]
        self.assertIs(modelo, MetricaPublicacionDia)
        self.assertIn('"sesion_id" = 11', sql)
        self.assertIn('"publicacion_id" = ig-1', sql)
        self.assertIn('2026-11-21', sql)


class PlantillasTest(unittest.TestCase):
    def fila(self, p):
        return render_to_string('whatsapp/publicaciones/_tarjeta.html', {'p': p})

    def test_cada_cifra_es_un_boton_accesible(self):
        p = pub.normalizar('instagram', INSTAGRAM, base.post('ig-1', 1), base.Usuario(base.DUENO))
        p.update(url_comentarios='/comentarios/instagram/?criterio=ig-1&sesion=11', url_ventana='/comentarios/instagram/')
        html = self.fila(p)
        self.assertIn('data-cifras-cuenta="11" data-cifras-publicacion="ig-1"', html)
        for clave, etiqueta in (('reacciones', 'Ver detalle de reacciones'), ('vistas', 'Ver detalle de vistas'),
                                ('compartidas', 'Ver detalle de compartidas')):
            self.assertIn(f'<button type="button" class="pub-cifra-boton" data-cifras-abrir="{clave}" aria-label="{etiqueta}" '
                          f'aria-describedby="cifra-11-ig-1-{clave}"', html)
            self.assertIn(f'id="cifra-11-ig-1-{clave}"', html)
        self.assertIn('<button type="button" class="pub-cifra-boton" data-cv-abrir aria-label="Ver los comentarios"', html)
        self.assertEqual(html.count('class="pub-fila-cifra"'), 4)
        p.update(url_ventana='')
        self.assertIn('<a href="/comentarios/instagram/?criterio=ig-1&amp;sesion=11" class="pub-cifra-boton"', self.fila(p))
        p.update(url_comentarios='')
        self.assertIn('<span class="pub-cifra-dato" title="Comentarios">', self.fila(p))

    def test_una_historia_no_abre_cifras(self):
        historia = pub.normalizar_historia(INSTAGRAM, SimpleNamespace(
            red='instagram', tipo='IMAGE', id_externo='h', fecha_publicacion=base.AHORA, imagen_url='', permalink='',
            fecha_vencimiento=base.AHORA + timedelta(hours=1)), base.Usuario(base.DUENO), base.AHORA)
        html = self.fila(historia)
        self.assertNotIn('data-cifras', html)
        self.assertNotIn('pub-cifra-boton', html)

    def test_ventana_clara_compacta_y_reglas_del_repositorio(self):
        listado = base.leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertIn("{% include 'whatsapp/publicaciones/_cifras_ventana.html' %}", listado)
        ventana = base.leer('whatsapp/templates/whatsapp/publicaciones/_cifras_ventana.html')
        self.assertIn('<div class="modal-header">', ventana)
        self.assertIn('class="btn-close"', ventana)
        self.assertIn('modal-fullscreen-sm-down', ventana)
        self.assertIn('data-cifras-url="{{ url_cifras }}"', ventana)
        self.assertIn('/static/js/whatsapp/cifras_publicacion.js?v1.0', ventana)
        self.assertEqual(cifras.URL, '/publicaciones/cifras/')
        for ruta in ('whatsapp/templates/whatsapp/publicaciones/_cifras_ventana.html',
                     'whatsapp/templates/whatsapp/publicaciones/_cifras.html',
                     'whatsapp/templates/whatsapp/publicaciones/_cifras_serie.html',
                     'static/js/whatsapp/cifras_publicacion.js'):
            texto = base.leer(ruta)
            for prohibido in ('<style', 'style="', '{#', '<!--', '/*', '{% static', 'btn-outline', '!important'):
                self.assertNotIn(prohibido, texto, (ruta, prohibido))
        javascript = base.leer('static/js/whatsapp/cifras_publicacion.js')
        self.assertIsNone(re.search(r'(^|\s)//', javascript))
        self.assertIn("fcT('No pudimos cargar las cifras. Revisa tu conexión y vuelve a intentarlo.')", javascript)
        self.assertIn('parrafo.textContent = texto', javascript)
        css = base.leer('static/css/whatsapp/publicaciones.css')
        boton = css.split('.pub-cifra-boton {', 1)[1].split('}', 1)[0]
        self.assertIn('cursor: pointer;', boton)
        self.assertIn('text-decoration: underline;', css.split('.pub-cifra-boton:hover {', 1)[1].split('}', 1)[0])
        self.assertIn('outline: 2px solid', css.split('.pub-cifra-boton:focus-visible {', 1)[1].split('}', 1)[0])
        self.assertIn('min-height: var(--pub-tactil);', css.split('.pub-cifra-boton,\n.pub-cifra-dato {', 1)[1].split('}', 1)[0])
        for nivel in range(cifras.NIVELES + 1):
            self.assertIn(f'.cif-nivel-{nivel} {{', css)

    def test_avisos_con_el_boton_a_la_derecha(self):
        listado = base.leer('whatsapp/templates/whatsapp/publicaciones/listado.html')
        self.assertIn('class="btn btn-primary btn-sm pub-aviso-boton"', listado)
        self.assertIn('class="btn btn-sm pub-boton-sec pub-aviso-boton"', listado)
        self.assertEqual(listado.count('pub-aviso-texto'), 2)
        css = base.leer('static/css/whatsapp/publicaciones.css')
        planificadas = css.split('.pub-aviso-planificadas {', 1)[1].split('}', 1)[0]
        for regla in ('display: flex;', 'align-items: center;', 'justify-content: space-between;', 'padding: 10px 16px;'):
            self.assertIn(regla, planificadas)
        self.assertIn('min-height: 36px;', css.split('.pub-aviso .pub-aviso-boton {', 1)[1].split('}', 1)[0])
        celular = css.split('@media (max-width: 575.98px) {', 1)[1]
        self.assertIn('min-height: 44px;', celular.split('.pub-aviso .pub-aviso-boton {', 1)[1].split('}', 1)[0])

    def test_respuestas_automaticas_en_la_fila(self):
        tarjeta = base.leer('whatsapp/templates/whatsapp/publicaciones/_tarjeta.html')
        self.assertNotIn('{% trans "Reglas" %}', tarjeta)
        self.assertEqual(tarjeta.count('{% trans "Respuestas automáticas" %}'), 2)
        self.assertEqual(pub.url_respuestas('facebook'), '/respuestas-automaticas/?red=facebook')


if __name__ == '__main__':
    unittest.main()
