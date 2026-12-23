"""Pruebas de Instagram (inicio unificado) en Conexiones de la plataforma (23-dic-2026).

El superusuario guarda solo el Config ID de la configuración «Instagram Login Compatible» de Facebook Login for Business
y ve la URL de retorno con «Copiar». El Instagram App ID y su secreto de «Instagram Login directo» siguen guardados y
sirviendo al flujo viejo, pero la pantalla ya no los pide. «Comprobar» y «Probar estas credenciales» dicen solo lo que se
puede saber sin una cuenta; la pestaña queda «Lista» cuando una cuenta se conecta con el inicio unificado.

Reutiliza la base cortada de seguridad/test_conexiones.py: sin base de datos ni llamadas de red.
"""
import json
import re
from datetime import date
from unittest import mock

from django.template.loader import get_template, render_to_string

from core.crypto import encrypt_text
from seguridad import comprobar_pasos as cp
from seguridad import conexiones as cx
from seguridad import probar_credenciales as pc
from seguridad import test_conexiones as base

CONFIG_ID = '1643169974164325'
APP_ID_IG = '1122334455667788'
SECRETO_IG = 'instagramSecretoDePrueba00000a7c1'
RETORNO = base.BASE + '/instagram/unificado/oauth/callback/'


class InstagramBase(base.SinBase):
    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(pc, 'transaction', base.SIN_TRANSACCION))
        self.parchear(mock.patch.object(cp, 'transaction', base.SIN_TRANSACCION))
        self.post = self.parchear(mock.patch('requests.post', side_effect=AssertionError('POST no esperado')))
        self.cuentas = mock.MagicMock()
        self.cuentas.order_by.return_value.values_list.return_value.first.return_value = None
        self.cuentas.count.return_value = 0
        objetos = self.parchear(mock.patch('whatsapp.models.ConfigInstagram.objects'))
        objetos.filter.return_value = self.cuentas
        self.objetos = objetos

    def cargar(self, config_id=CONFIG_ID):
        self.filas[cx._clave('instagram', 'config_id')] = config_id

    def cargar_viejas(self):
        self.filas.update({'conexion_instagram_client_id': APP_ID_IG,
                           'conexion_instagram_client_secret': encrypt_text(SECRETO_IG)})

    def con_cuenta(self, usuario='panaderiasol'):
        self.cuentas.order_by.return_value.values_list.return_value.first.return_value = (usuario, '1784')
        self.cuentas.count.return_value = 1

    def pintar(self):
        return render_to_string('seguridad/conexiones/_red.html',
                                {'red': cx.red_para_pantalla('instagram'), 'ruta': base.RUTA,
                                 'hoy': date.today().isoformat()})

    def sin_llamadas(self):
        self.assertEqual(self.get.call_count, 0)
        self.assertEqual(self.post.call_count, 0)


class DefinicionTest(InstagramBase):
    def test_la_pestana_pide_solo_el_config_id(self):
        self.assertIn('instagram', cx.REDES)
        definicion = cx._DEFINICION['instagram']
        self.assertEqual(definicion['nombre'], 'Instagram (inicio unificado)')
        red = cx.red_para_pantalla('instagram')
        campos = [c['nombre'] for g in red['credenciales']['grupos'] for c in g['campos']]
        self.assertEqual(campos, ['config_id'])
        self.assertEqual(red['secciones'], ['estado', 'credenciales', 'datos', 'prueba', 'guia'])
        self.assertEqual(red['estado'], cx.SIN_CONFIGURAR)
        html = self.pintar()
        self.assertIn('name="config_id"', html)
        self.assertNotIn('name="client_id"', html)
        self.assertNotIn('name="client_secret"', html)
        self.assertIn('id="cx-guia-instagram"', html)

    def test_la_url_de_retorno_se_ve_con_copiar_en_credenciales_y_en_datos(self):
        datos = {d['clave']: d for d in cx.red_para_pantalla('instagram')['datos']}
        self.assertEqual(datos['oauth']['valor'], RETORNO)
        self.assertEqual(cx.RUTA_RETORNO_UNIFICADO, '/instagram/unificado/oauth/callback/')
        self.assertIn('Valid OAuth Redirect URIs', datos['oauth']['donde'])
        for permiso in ('instagram_basic', 'instagram_manage_messages', 'instagram_manage_comments',
                        'instagram_content_publish'):
            self.assertIn(permiso, datos['permisos']['nota'])
        self.assertNotIn('ads_management,', datos['permisos']['nota'])
        for campo in ('messages', 'messaging_postbacks', 'message_reactions', 'messaging_seen', 'comments', 'mentions'):
            self.assertIn(campo, datos['campos_webhook']['nota'])
        html = self.pintar()
        self.assertGreaterEqual(html.count(f'data-cx-copiar="{RETORNO}"'), 3)
        self.assertIn('id="cx-instagram-retorno"', html)

    def test_el_resumen_tiene_la_fila(self):
        resumen = {fila['clave']: fila for fila in cx.resumen_conexiones()}
        self.assertEqual(resumen['instagram']['nombre'], 'Instagram (inicio unificado)')
        self.assertEqual(resumen['instagram']['url'], '/seguridad/conexiones/?red=instagram')


class GuardarTest(InstagramBase):
    def test_guardar_el_config_id_sin_tocar_las_credenciales_viejas(self):
        self.cargar_viejas()
        antes = dict(self.filas)
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'instagram',
                                            'config_id': CONFIG_ID})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertEqual(self.filas['conexion_instagram_config_id'], CONFIG_ID)
        self.assertEqual(self.etiquetas['conexion_instagram_config_id'],
                         'Conexión Instagram (inicio unificado): Config ID')
        for clave in ('conexion_instagram_client_id', 'conexion_instagram_client_secret'):
            self.assertEqual(self.filas[clave], antes[clave])
        self.sin_llamadas()

    def test_el_config_id_es_solo_numeros_y_obligatorio(self):
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'instagram', 'config_id': 'abc'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(cuerpo['campos'], {'config_id': cx.FORMATO_CONFIG_UNIFICADO})
        respuesta, cuerpo = self.responder({'action': 'guardar_credenciales', 'red': 'instagram'})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('config_id', cuerpo['campos'])
        self.assertEqual(self.filas, {})

    def test_el_flujo_viejo_sigue_leyendo_sus_credenciales(self):
        self.cargar()
        self.cargar_viejas()
        datos = cx.credenciales_de('instagram')
        self.assertEqual((datos['config_id'], datos['client_id'], datos['client_secret']),
                         (CONFIG_ID, APP_ID_IG, SECRETO_IG))
        self.assertTrue(cx.red_disponible('instagram'))
        self.filas.pop('conexion_instagram_client_id')
        self.assertFalse(cx.red_disponible('instagram'))
        self.assertNotIn(SECRETO_IG, self.pintar())
        self.assertNotIn(SECRETO_IG, json.dumps(cx.resumen_conexiones(), default=str))


class ComprobarTest(InstagramBase):
    def probar(self):
        respuesta, cuerpo = self.responder({'action': 'probar_credenciales', 'red': 'instagram', 'bloque': 'unificado'})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        return cuerpo

    def comprobar(self, paso):
        respuesta, cuerpo = self.responder({'action': 'comprobar_paso', 'red': 'instagram', 'paso': paso})
        self.assertEqual(respuesta.status_code, 200, cuerpo)
        self.assertNotIn(base.SECRETO_META, respuesta.content.decode())
        return cuerpo

    def test_probar_sin_config_id_no_funciona(self):
        cuerpo = self.probar()
        self.assertEqual(cuerpo['resultado'], pc.FALLA)
        self.assertIn('Falta el Config ID', cuerpo['texto'])
        self.sin_llamadas()

    def test_probar_avisa_el_app_id_de_meta_y_las_credenciales_de_meta_que_faltan(self):
        self.cargar(self.fila_meta.app_id)
        self.assertIn('App ID de Meta', self.probar()['texto'])
        self.cargar()
        self.meta = (self.fila_meta, self.fila_meta.app_id, '', 'pantalla')
        self.assertIn('Meta › Credenciales', self.probar()['texto'])
        self.sin_llamadas()

    def test_probar_sin_cuenta_no_dice_funciona_y_con_cuenta_lo_deduce(self):
        self.cargar()
        cuerpo = self.probar()
        self.assertEqual((cuerpo['resultado'], cuerpo['titulo']), (pc.SIN_COMPROBAR, 'No se pudo comprobar'))
        self.assertIn('primera cuenta', cuerpo['texto'])
        self.con_cuenta()
        cuerpo = self.probar()
        self.assertEqual(cuerpo['resultado'], pc.FUNCIONA)
        self.assertIn('@panaderiasol', cuerpo['texto'])
        self.objetos.filter.assert_called_with(via='unificado', status=True, sesion__status=True)
        self.sin_llamadas()

    def test_estado_no_queda_lista_hasta_que_se_conecta_una_cuenta(self):
        self.cargar()
        red = cx.red_para_pantalla('instagram')
        pasos = {item['paso']: item for item in red['comprobacion']}
        self.assertEqual(list(pasos), ['credenciales', 'cuenta_conectada'])
        self.assertEqual(pasos['credenciales']['texto'], 'Config ID cargado')
        self.assertEqual(pasos['credenciales']['estado'], 'ok')
        self.assertEqual(pasos['cuenta_conectada']['estado'], 'falta')
        self.assertEqual(red['estado'], cx.INCOMPLETA)
        with mock.patch.object(cx, '_ruta_activa', return_value=True):
            self.assertEqual(self.comprobar('cuenta_conectada')['resultado'], cp.NO_LISTO)
            self.con_cuenta()
            self.assertEqual(self.comprobar('cuenta_conectada')['resultado'], cp.COMPROBADO)
            self.assertEqual(self.comprobar('credenciales')['resultado'], cp.COMPROBADO)
            self.assertEqual(cx.red_para_pantalla('instagram')['estado'], cx.LISTA)
        self.sin_llamadas()

    def test_sin_la_ruta_de_retorno_la_cuenta_no_se_puede_comprobar(self):
        self.cargar()
        with mock.patch.object(cx, '_ruta_activa', return_value=False):
            estado, texto = cp._instagram_cuenta('instagram', {})
        self.assertEqual(estado, cp.NO_LISTO)
        self.assertIn('URL de retorno', texto)


class PlantillasTest(InstagramBase):
    def test_sin_comentarios_estilos_ni_outline(self):
        for nombre in ('_guia_instagram.html', '_red.html', '_retorno_instagram.html'):
            texto = open(get_template(f'seguridad/conexiones/{nombre}').origin.name, encoding='utf-8').read()
            self.assertNotRegex(texto, r'\{#|<!--|<style|style=|\|safe|btn-outline|\{% static')

    def test_la_guia_explica_el_inicio_unificado(self):
        self.cargar()
        html = self.pintar()
        self.assertIn('Facebook Login for Business', html)
        self.assertIn('Instagram Login Compatible', html)
        self.assertEqual(re.findall(r'data-cx-probar-bloque="([a-z]+)" data-cx-probar-red="instagram"', html),
                         ['unificado'])
