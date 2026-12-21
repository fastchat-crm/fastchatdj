"""Pruebas de Instagram (Instagram Login) en Conexiones de la plataforma, lote 1 de «Instagram Login directo».

El superusuario guarda el Instagram App ID y el Instagram app secret del producto «API setup with Instagram business
login» de la app de Meta y ve las direcciones que se registran en Meta. Sin trámites marcables: «Comprobar» de Estado y
«Probar estas credenciales» dicen solo lo que se puede saber sin una cuenta, nunca un «Funciona» inventado.

Reutiliza la base cortada de seguridad/test_conexiones.py: sin base de datos ni llamadas de red.
"""
import json
import re
from datetime import date
from unittest import mock

from django.template.loader import render_to_string

from core.crypto import encrypt_text
from seguridad import comprobar_pasos as cp
from seguridad import conexiones as cx
from seguridad import probar_credenciales as pc
from seguridad import test_conexiones as base

APP_ID = '1122334455667788'
SECRETO = 'instagramSecretoDePrueba00000a7c1'


class InstagramBase(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(pc, 'transaction', base.SIN_TRANSACCION))
        self.parchear(mock.patch.object(cp, 'transaction', base.SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=AssertionError('POST no esperado')))

    def cargar(self, app_id=APP_ID, secreto=SECRETO):
        self.filas.update({'conexion_instagram_client_id': app_id,
                           'conexion_instagram_client_secret': encrypt_text(secreto)})

    def pintar(self):
        return render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('instagram'), 'ruta': base.RUTA,
                                 'hoy': date.today().isoformat()})

    def sin_llamadas(self):
        self.assertEqual(self.get.call_count, 0)
        self.assertEqual(self.post.call_count, 0)


class DefinicionTest(InstagramBase):
    def test_la_red_aparece_con_sus_dos_campos(self):
        self.assertIn('instagram', cx.REDES)
        definicion = cx._DEFINICION['instagram']
        self.assertEqual(definicion['nombre'], 'Instagram (Instagram Login)')
        campos = {c['nombre']: c for c in definicion['campos']}
        self.assertEqual(list(campos), ['client_id', 'client_secret'])
        self.assertEqual((campos['client_id']['etiqueta'], campos['client_id']['secreto']), ('Instagram App ID', False))
        self.assertEqual((campos['client_secret']['etiqueta'], campos['client_secret']['secreto']),
                         ('Instagram app secret', True))
        self.assertIn('Business login settings', campos['client_id']['donde'])
        self.assertEqual(definicion['tramites'], ())
        red = cx.red_para_pantalla('instagram')
        self.assertEqual(red['secciones'], ['estado', 'credenciales', 'datos', 'prueba', 'guia'])
        self.assertEqual(red['estado'], cx.SIN_CONFIGURAR)
        self.assertTrue(all(c['doc_url'].startswith('https://developers.facebook.com/docs/instagram-platform/')
                            for g in red['credenciales']['grupos'] for c in g['campos']))

    def test_la_pantalla_lleva_la_pestana_con_las_subpestanas_propias_y_sin_huerfanas(self):
        vista_respuesta = base.vista.conexiones_view(self.peticion(datos={'red': 'instagram'}))
        self.assertEqual(vista_respuesta.status_code, 200)
        contexto = self.contexto()
        self.assertEqual(contexto['activa'], 'instagram')
        self.assertIn('instagram', [red['clave'] for red in contexto['redes']])
        html = self.pintar()
        propias = ['estado', 'credenciales', 'datos', 'prueba', 'guia']
        self.assertEqual(re.findall(r'data-cx-subpestana="([a-z]+)"', html), propias)
        self.assertEqual(re.findall(r'id="cx-instagram-sub-([a-z]+)"', html), ['estado', 'datos', 'credenciales',
                                                                              'prueba', 'guia'])
        self.assertIn('Qué revisar en Meta', html)
        self.assertNotIn('data-cx-marcar-paso', html)
        self.assertNotIn('guardar_tramite', html)
        self.assertNotIn('data-cx-sub="tramites"', html)
        self.assertNotIn('data-cx-sub="permisos"', html)
        self.assertIn('id="cx-guia-instagram"', html)

    def test_el_resumen_y_el_inicio_tienen_la_fila(self):
        resumen = {fila['clave']: fila for fila in cx.resumen_conexiones()}
        self.assertEqual(resumen['instagram']['estado'], cx.SIN_CONFIGURAR)
        self.assertEqual(resumen['instagram']['url'], '/seguridad/conexiones/?red=instagram')


class GuardarTest(InstagramBase):
    def test_guardar_cifra_el_secreto_y_audita_sin_valores(self):
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'instagram',
                                            'client_id': APP_ID, 'client_secret': SECRETO})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual(cuerpo['message'], 'Credenciales guardadas.')
        self.assertEqual(self.filas['conexion_instagram_client_id'], APP_ID)
        cifrado = self.filas['conexion_instagram_client_secret']
        self.assertNotEqual(cifrado, SECRETO)
        self.assertTrue(cifrado.startswith('gAAAAA'))
        self.assertEqual(cx._descifrar(cifrado), (SECRETO, True))
        self.assertEqual(self.etiquetas['conexion_instagram_client_secret'],
                         'Conexión Instagram (Instagram Login): Instagram app secret')
        mensaje = self.log.call_args[0][0]
        self.assertIn('client_id', mensaje)
        self.assertNotIn(SECRETO, mensaje)
        self.assertNotIn(APP_ID, mensaje)
        self.assertNotIn(SECRETO, json.dumps(base.sin_panel(cuerpo)))
        self.sin_llamadas()

    def test_el_app_id_es_solo_numeros(self):
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'instagram',
                                            'client_id': 'abc-123', 'client_secret': SECRETO})
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(cuerpo['campos'], {'client_id': 'El Instagram App ID son solo números (de 5 a 25).'})
        self.assertEqual(self.filas, {})

    def test_credenciales_de_devuelve_client_id_y_client_secret_en_claro(self):
        self.cargar()
        self.assertEqual(cx.credenciales_de('instagram'), {'client_id': APP_ID, 'client_secret': SECRETO})
        self.assertTrue(cx.red_disponible('instagram'))

    def test_el_secreto_se_ve_en_claro_solo_en_la_pantalla(self):
        self.cargar()
        campos = {c['nombre']: c for g in cx.red_para_pantalla('instagram')['credenciales']['grupos']
                  for c in g['campos']}
        self.assertEqual(campos['client_secret']['valor'], SECRETO)
        self.assertIn('data-cx-copiar-campo="cx-instagram-client_secret"', self.pintar())
        self.assertNotIn(SECRETO, json.dumps(cx.resumen_conexiones(), default=str))


class DatosTest(InstagramBase):
    def test_url_de_retorno_reservada_y_webhook_activo(self):
        datos = {d['clave']: d for d in cx.red_para_pantalla('instagram')['datos']}
        self.assertEqual(datos['oauth']['valor'], base.BASE + '/instagram/oauth/callback/')
        self.assertEqual(cx.RUTA_RETORNO_INSTAGRAM, '/instagram/oauth/callback/')
        self.assertIs(datos['oauth']['activa'], False)
        self.assertIn('OAuth redirect URIs', datos['oauth']['donde'])
        self.assertEqual(datos['webhook']['valor'], base.BASE + '/instagram/webhook/')
        self.assertIs(datos['webhook']['activa'], True)
        self.assertIn('Configure webhooks', datos['webhook']['donde'])
        for campo in ('messages', 'comments', 'messaging_postbacks', 'message_reactions', 'messaging_seen',
                      'mentions'):
            self.assertIn(campo, datos['campos_webhook']['nota'])
        for permiso in cx.PERMISOS_INSTAGRAM_LOGIN:
            self.assertIn(permiso, datos['permisos']['nota'])
        html = self.pintar()
        self.assertIn(f'data-cx-copiar="{base.BASE}/instagram/oauth/callback/"', html)
        self.assertIn(f'data-cx-copiar="{base.BASE}/instagram/webhook/"', html)
        self.assertIn('Reservada', html)

    def test_estado_avisa_que_los_clientes_aun_no_conectan(self):
        red = cx.red_para_pantalla('instagram')
        self.assertFalse(red['flujo_activo'])
        self.assertIn('Instagram testers', red['como_se_prueba'])


class ComprobarTest(InstagramBase):
    def probar(self):
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'instagram', 'bloque': 'principal'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertNotIn(SECRETO, respuesta.content.decode())
        self.assertNotIn(SECRETO, self.filas.get(pc.llave('instagram'), ''))
        return cuerpo

    def comprobar(self, paso):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'instagram', 'paso': paso})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertNotIn(SECRETO, respuesta.content.decode())
        return cuerpo

    def test_probar_sin_credenciales_no_funciona(self):
        cuerpo = self.probar()
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('Falta el Instagram App ID', cuerpo['texto'])
        self.sin_llamadas()

    def test_probar_con_credenciales_nunca_dice_funciona(self):
        self.cargar()
        cuerpo = self.probar()
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo']), (pc.SIN_COMPROBAR, 'No se pudo comprobar'))
        self.assertIn('no se comprobaron con Instagram', cuerpo['texto'])
        self.assertIn('primera cuenta', cuerpo['texto'])
        self.sin_llamadas()

    def test_probar_detecta_el_app_id_o_el_secreto_de_facebook(self):
        self.cargar(app_id=self.fila_meta.app_id)
        cuerpo = self.probar()
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('App ID de Facebook', cuerpo['texto'])
        self.cargar(secreto=base.SECRETO_META)
        cuerpo = self.probar()
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('App Secret de Facebook', cuerpo['texto'])
        self.assertNotIn(base.SECRETO_META, json.dumps(cuerpo))

    def test_probar_avisa_un_secreto_ilegible_y_un_app_id_no_numerico(self):
        self.filas.update({'conexion_instagram_client_id': APP_ID,
                           'conexion_instagram_client_secret': 'gAAAAA' + 'x' * 60})
        with mock.patch.object(cx, '_descifrar', return_value=('', False)):
            self.assertIn('ya no se puede leer', pc._instagram(dict(self.filas))[1])
        self.cargar(app_id='abc12345')
        self.assertEqual(pc._instagram(dict(self.filas))[0], pc.FALLA)

    def test_estado_tiene_comprobar_en_cada_paso_y_no_queda_lista(self):
        self.cargar()
        red = cx.red_para_pantalla('instagram')
        pasos = {item['paso']: item for item in red['comprobacion']}
        self.assertEqual(list(pasos), ['credenciales', 'cuenta_conectada'])
        self.assertTrue(all(item['comprobable'] and not item['marcable'] for item in pasos.values()))
        self.assertEqual(pasos['credenciales']['estado'], 'ok')
        self.assertEqual(pasos['cuenta_conectada']['estado'], 'falta')
        self.assertEqual(red['estado'], cx.INCOMPLETA)
        html = self.pintar()
        self.assertIn('data-cx-comprobar-paso="credenciales"', html)
        self.assertIn('data-cx-comprobar-paso="cuenta_conectada"', html)

    def test_comprobar_credenciales_y_cuenta_conectada_son_honestos(self):
        self.cargar()
        cuerpo = self.comprobar('credenciales')
        self.assertEqual(cuerpo['resultado'], cp.SIN_COMPROBAR)
        self.assertIn('primera cuenta', cuerpo['texto'])
        cuerpo = self.comprobar('cuenta_conectada')
        self.assertEqual(cuerpo['resultado'], cp.NO_LISTO)
        self.assertIn('no atiende la URL de retorno', cuerpo['texto'])
        red = cx.red_para_pantalla('instagram')
        self.assertNotEqual(red['estado'], cx.LISTA)
        self.sin_llamadas()

    def test_con_la_ruta_de_retorno_activa_mira_las_cuentas_conectadas_con_instagram_login(self):
        cuentas = mock.MagicMock()
        cuentas.order_by.return_value.values_list.return_value.first.return_value = None
        with mock.patch.object(cx, '_ruta_activa', return_value=True), \
                mock.patch('whatsapp.models.ConfigInstagram.objects') as objetos:
            objetos.filter.return_value = cuentas
            estado, texto = cp._instagram_cuenta('instagram', {})
            self.assertEqual(estado, cp.NO_LISTO)
            self.assertIn('Nadie ha conectado todavía', texto)
            objetos.filter.assert_called_with(via='instagram', status=True, sesion__status=True)
            cuentas.order_by.return_value.values_list.return_value.first.return_value = ('panaderiasol', '1784')
            cuentas.count.return_value = 2
            estado, texto = cp._instagram_cuenta('instagram', {})
        self.assertEqual(estado, cp.COMPROBADO)
        self.assertIn('2 cuenta(s)', texto)
        self.assertIn('@panaderiasol', texto)
        self.sin_llamadas()

    def test_pasos_desconocidos_y_marcar_se_rechazan(self):
        self.cargar()
        for datos in ({'action': 'comprobar_paso', 'paso': 'prueba'}, {'action': 'comprobar_paso', 'paso': 'webhook'},
                      {'action': 'marcar_paso', 'paso': 'cuenta_conectada', 'hecho': '1'},
                      {'action': 'probar'}):
            respuesta, cuerpo = self.responder({**datos, 'red': 'instagram'})
            self.assertEqual(respuesta.status_code, 400, (datos, cuerpo))
        self.sin_llamadas()


class PlantillasTest(InstagramBase):
    def test_guia_sin_comentarios_estilos_ni_outline(self):
        for nombre in ('_guia_instagram.html', '_red.html', '_probar_bloque.html'):
            texto = (base.PLANTILLAS / nombre).read_text(encoding='utf-8')
            self.assertNotRegex(texto, r'\{#|<!--|<style|style=|\|safe|btn-outline|\{% static')

    def test_el_bloque_de_credenciales_dice_que_no_llama_a_instagram(self):
        self.cargar()
        html = self.pintar()
        self.assertIn('Revisa lo guardado sin llamar a Instagram', html)
        self.assertIn('data-cx-probar-bloque="principal" data-cx-probar-red="instagram"', html)
