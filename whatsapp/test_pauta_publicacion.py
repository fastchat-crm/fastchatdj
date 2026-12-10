"""Pruebas de «Pauta (opcional)» en «Generar con IA» (`whatsapp/pauta_publicacion.py`): el anuncio siempre en pausa, un
`act_` inválido que no llama a Meta, el permiso ads_management que falta, el anuncio creado después de publicar (y la
publicación que no se frena si falla) y el botón «Activar» del Planificador. Toda llamada HTTP a Meta está simulada.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_pauta_publicacion
"""
import json
import os
import shutil
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from crm.models import ApiKeyIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import pauta_publicacion as pauta  # noqa: E402
from whatsapp import planificador_publicar  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, ConfigMeta, DestinoPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)
from whatsapp.services_ads import MOTIVO_ID_INVALIDO, MOTIVO_SIN_ADS_MANAGEMENT  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, LLAMAR, MEDIOS, MINIMAX, jpeg,  # noqa: E402
                                                  setUpModule as _preparar, tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'
PLANIFICADOR = '/publicaciones/planificador/'
POST = 'whatsapp.services_ads.requests.post'
GET = 'whatsapp.services_ads.requests.get'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


class Respuesta:
    def __init__(self, datos, status=200):
        self.datos, self.status_code, self.headers = datos, status, {}

    def json(self):
        return self.datos


def sin_permiso():
    return Respuesta({'error': {'message': '(#200) Requires ads_management permission', 'code': 200}}, 403)


@override_settings(MEDIA_ROOT=MEDIOS)
class PautaTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                    alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        for objetivo, valor in ((GENERAL, {'return_value': self.clave_plataforma}),
                                (ELEGIDA, {'side_effect': lambda f: self.clave_imagen if f == 'imagenes' else None})):
            parche = mock.patch(objetivo, **valor)
            parche.start()
            self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)
        ConfigInstagram.objects.create(sesion=self.sesion, ig_user_id='1784000111', page_id='5550001',
                                       access_token='EAApagina', webhook_verify_token='v' * 20)
        self.fb = SesionWhatsApp.objects.create(nombre='Café Aurora FB', proveedor='messenger', estado='conectado',
                                                usuario=self.dueno, session_id='fb-aurora')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='5550001', access_token='EAApagina',
                                       webhook_verify_token='v' * 20)
        self.wa = SesionWhatsApp.objects.create(nombre='WhatsApp Aurora', proveedor='meta', estado='conectado',
                                                usuario=self.dueno, session_id='wa-aurora')
        self.config = ConfigMeta.objects.create(sesion=self.wa, waba_id='1', phone_number_id='2001',
                                                access_token='EAAwhatsapp', webhook_verify_token='v' * 20,
                                                ad_account_id='act_123', ads_access_token='EAAanuncios')
        self.fin = (pauta.hoy_local() + timedelta(days=5)).isoformat()

    def nueva(self, **extra):
        return {'modo': 'nueva', 'cuenta': self.wa.pk, 'objetivo': 'interaccion', 'presupuesto': '5', 'fin': self.fin,
                'pais': 'EC', 'edad_min': '18', 'edad_max': '45', 'intereses': ['Café'], **extra}

    def enviar(self, eleccion, cuenta=None):
        with mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.entrar(self.dueno).post(CREAR, {
                'action': 'ia_variantes', 'escena': 'Coffee', 'estilo': 'fotografia', 'posicion': 'abajo',
                'variantes': '1', 'tipo': 'publicacion'}).json()['imagenes'][0]['token']
        cuenta = cuenta or self.sesion
        return self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'titulo': 'Promo café', 'texto': 'Promo 2x1 en café.', 'tipo': 'publicacion',
            'cuentas': [cuenta.pk], 'imagen_ia': token, 'datos_arte': json.dumps({'titulo_arte': 'Promo café'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'),
            'pauta': json.dumps({str(cuenta.pk): eleccion})}).json()

    def publicada(self, pieza, id_externo='17900000001'):
        destino = DestinoPublicacion.objects.get(publicacion=pieza)
        DestinoPublicacion.objects.filter(pk=destino.pk).update(estado='publicada', id_externo=id_externo)
        return destino

    def eleccion(self, pieza):
        return PublicacionProgramada.objects.get(pk=pieza.pk).datos_ia['pauta']['destinos'][str(self.sesion.pk)]

    def test_el_bloque_sale_con_sus_cuentas_y_el_motivo_cuando_no_se_puede(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn('data-pauta="ci"', html)
        self.assertIn('data-pauta="ct"', html)
        self.assertIn('/static/js/whatsapp/pauta_crear.js?v', html)
        self.assertNotIn('EAAanuncios', html)
        cuentas = pauta.cuentas_pauta(self.dueno)
        self.assertEqual(cuentas[str(self.sesion.pk)]['motivo'], '')
        self.assertEqual(cuentas[str(self.fb.pk)]['cuentas'][0]['act'], 'act_123')
        ConfigMeta.objects.filter(pk=self.config.pk).update(ad_account_id='admin')
        self.assertEqual(pauta.cuentas_pauta(self.dueno)[str(self.sesion.pk)]['motivo'], MOTIVO_ID_INVALIDO)
        ConfigMeta.objects.filter(pk=self.config.pk).update(ad_account_id='')
        self.assertEqual(pauta.cuentas_pauta(self.dueno)[str(self.sesion.pk)]['motivo'], pauta.TEXTO_SIN_CUENTA_ADS)

    def test_enviar_guarda_la_pauta_en_espera_sin_llamar_a_meta(self):
        with mock.patch(POST) as post, mock.patch(GET) as get:
            respuesta = self.enviar(self.nueva())
        self.assertFalse(respuesta[0]['error'], respuesta)
        post.assert_not_called()
        get.assert_not_called()
        pieza = PublicacionProgramada.objects.get()
        self.assertTrue(pieza.datos_ia['pauta']['pendiente'])
        eleccion = self.eleccion(pieza)
        self.assertEqual((eleccion['estado'], eleccion['ubicacion'], eleccion['act'], eleccion['presupuesto']),
                         ('esperando', 'feed', 'act_123', '5.00'))
        texto = pauta.texto_pasara(eleccion)
        self.assertIn('se crea un anuncio PAUSADO', texto)
        self.assertIn('$5/día hasta el', texto)
        self.assertIn('Lo activas tú', texto)

    def test_un_id_invalido_no_guarda_la_pieza_ni_llama_a_meta(self):
        ConfigMeta.objects.filter(pk=self.config.pk).update(ad_account_id='admin')
        with mock.patch(POST) as post, mock.patch(GET) as get:
            respuesta = self.enviar(self.nueva())
        self.assertTrue(respuesta[0]['error'])
        self.assertIn(MOTIVO_ID_INVALIDO, respuesta[0]['message'])
        self.assertFalse(PublicacionProgramada.objects.exists())
        post.assert_not_called()
        get.assert_not_called()

    def test_datos_malos_de_la_pauta_avisan(self):
        respuesta = self.enviar(self.nueva(presupuesto='0', edad_min='40', edad_max='20'))
        self.assertTrue(respuesta[0]['error'])
        self.assertIn('presupuesto', respuesta[0]['message'])
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_despues_de_publicar_crea_todo_en_pausa_con_el_post_de_instagram(self):
        self.enviar(self.nueva())
        pieza = PublicacionProgramada.objects.get()
        with mock.patch(POST, return_value=Respuesta({'id': '900'})):
            self.assertEqual(pauta.crear_pendientes(), 0)
        self.assertEqual(self.eleccion(pieza)['estado'], 'esperando')
        self.publicada(pieza)
        respuestas = [Respuesta({'id': '901'}), Respuesta({'id': '902'}), Respuesta({'id': '903'}), Respuesta({'id': '904'})]
        with mock.patch(POST, side_effect=respuestas) as post, \
                mock.patch(GET, return_value=Respuesta({'data': [{'id': '6003', 'name': 'Café'}]})):
            self.assertEqual(pauta.crear_pendientes(), 1)
        rutas = [llamada.args[0].rsplit('/', 1)[-1] for llamada in post.call_args_list]
        self.assertEqual(rutas, ['campaigns', 'adsets', 'adcreatives', 'ads'])
        datos = [llamada.kwargs['data'] for llamada in post.call_args_list]
        for paso in (0, 1, 3):
            self.assertEqual(datos[paso]['status'], 'PAUSED')
        self.assertEqual(datos[0]['daily_budget'], 500)
        publico = json.loads(datos[1]['targeting'])
        self.assertEqual(publico['instagram_positions'], ['stream'])
        self.assertEqual(publico['flexible_spec'][0]['interests'][0]['id'], '6003')
        self.assertEqual((datos[2]['source_instagram_media_id'], datos[2]['instagram_user_id'], datos[2]['object_id']),
                         ('17900000001', '1784000111', '5550001'))
        self.assertEqual(datos[3]['adset_id'], '902')
        eleccion = self.eleccion(pieza)
        self.assertEqual(eleccion['estado'], 'pausado')
        self.assertEqual(eleccion['creado'], {'campana_id': '901', 'conjunto_id': '902', 'creativo_id': '903',
                                              'anuncio_id': '904'})
        self.assertFalse(PublicacionProgramada.objects.get(pk=pieza.pk).datos_ia['pauta']['pendiente'])
        with mock.patch(POST) as otra:
            self.assertEqual(pauta.crear_pendientes(), 0)
        otra.assert_not_called()

    def test_facebook_usa_el_post_de_la_pagina(self):
        self.enviar(self.nueva(objetivo='mensajes'), cuenta=self.fb)
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza, '5550001_777')
        with mock.patch(POST, side_effect=[Respuesta({'id': str(i)}) for i in range(1, 5)]) as post, \
                mock.patch(GET, return_value=Respuesta({'data': []})):
            pauta.crear_pendientes()
        datos = [llamada.kwargs['data'] for llamada in post.call_args_list]
        self.assertEqual(datos[1]['destination_type'], 'MESSENGER')
        self.assertNotIn('flexible_spec', json.loads(datos[1]['targeting']))
        self.assertEqual(datos[2]['object_story_id'], '5550001_777')

    def test_sin_permiso_ads_management_queda_el_motivo_y_no_sigue(self):
        self.enviar(self.nueva())
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza)
        with mock.patch(POST, return_value=sin_permiso()) as post:
            pauta.crear_pendientes()
        self.assertEqual(post.call_count, 1)
        eleccion = self.eleccion(pieza)
        self.assertEqual((eleccion['estado'], eleccion['motivo']), ('error', MOTIVO_SIN_ADS_MANAGEMENT))
        self.assertNotIn('EAAanuncios', json.dumps(eleccion))
        filas = pauta.para_panel(self.dueno, pieza.pk)
        self.assertEqual((filas[0]['titulo'], filas[0]['motivo']), ('No se creó el anuncio', MOTIVO_SIN_ADS_MANAGEMENT))

    def test_un_id_invalido_al_crear_no_llama_a_meta(self):
        self.enviar(self.nueva())
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza)
        ConfigMeta.objects.filter(pk=self.config.pk).update(ad_account_id='admin')
        with mock.patch(POST) as post, mock.patch(GET) as get:
            pauta.crear_pendientes()
        post.assert_not_called()
        get.assert_not_called()
        self.assertEqual(self.eleccion(pieza)['motivo'], MOTIVO_ID_INVALIDO)

    def test_un_fallo_de_red_reintenta_y_sigue_desde_el_paso_que_falto(self):
        self.enviar(self.nueva(intereses=[]))
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza)
        import requests
        with mock.patch(POST, side_effect=[Respuesta({'id': '901'}), requests.ConnectionError()]):
            pauta.crear_pendientes()
        eleccion = self.eleccion(pieza)
        self.assertEqual((eleccion['estado'], eleccion['creado']), ('esperando', {'campana_id': '901'}))
        luego = timezone.now() + timedelta(hours=1)
        with mock.patch(POST, side_effect=[Respuesta({'id': '902'}), Respuesta({'id': '903'}), Respuesta({'id': '904'})]) as post:
            pauta.crear_pendientes(luego)
        self.assertEqual([c.args[0].rsplit('/', 1)[-1] for c in post.call_args_list], ['adsets', 'adcreatives', 'ads'])
        self.assertEqual(self.eleccion(pieza)['estado'], 'pausado')

    def test_campana_existente_lista_y_solo_crea_creativo_y_anuncio(self):
        campanas = Respuesta({'data': [{'id': '11', 'name': 'Ventas dic', 'effective_status': 'PAUSED'},
                                       {'id': '12', 'name': 'Vieja', 'effective_status': 'ARCHIVED'}]})
        conjuntos = Respuesta({'data': [{'id': '21', 'name': 'Quito 25-45', 'campaign_id': '11', 'daily_budget': '700',
                                         'effective_status': 'PAUSED'}]})
        with mock.patch(GET, side_effect=[campanas, conjuntos]) as get:
            lista = self.entrar(self.dueno).post(CREAR, {'action': 'pauta_campanas', 'cuenta': self.wa.pk}).json()
            otra = self.entrar(self.dueno).post(CREAR, {'action': 'pauta_campanas', 'cuenta': self.wa.pk}).json()
        self.assertEqual(get.call_count, 2)
        self.assertEqual(lista, otra)
        self.assertEqual([c['nombre'] for c in lista['campanas']], ['Ventas dic'])
        self.assertEqual(lista['campanas'][0]['conjuntos'][0]['presupuesto'], '7.00')
        ajena = self.entrar(self.ajeno).post(CREAR, {'action': 'pauta_campanas', 'cuenta': self.wa.pk}).json()
        self.assertTrue((ajena[0] if isinstance(ajena, list) else ajena)['error'])
        self.enviar({'modo': 'existente', 'cuenta': self.wa.pk, 'campana': {'id': '11', 'nombre': 'Ventas dic'},
                     'conjunto': {'id': '21', 'nombre': 'Quito 25-45', 'presupuesto': '7.00'}})
        pieza = PublicacionProgramada.objects.get()
        self.assertIn('campaña «Ventas dic», conjunto «Quito 25-45», $7/día', pauta.texto_pasara(self.eleccion(pieza)))
        self.publicada(pieza)
        with mock.patch(POST, side_effect=[Respuesta({'id': '31'}), Respuesta({'id': '32'})]) as post:
            pauta.crear_pendientes()
        datos = [c.kwargs['data'] for c in post.call_args_list]
        self.assertEqual((datos[1]['adset_id'], datos[1]['status']), ('21', 'PAUSED'))

    def test_activar_desde_el_planificador(self):
        self.enviar(self.nueva())
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza)
        with mock.patch(POST, side_effect=[Respuesta({'id': str(i)}) for i in (901, 902, 903, 904)]), \
                mock.patch(GET, return_value=Respuesta({'data': []})):
            pauta.crear_pendientes()
        html = self.entrar(self.dueno).get(PLANIFICADOR, {'pestana': 'tablero', 'pieza': pieza.pk}).content.decode()
        self.assertIn('Anuncio creado en pausa', html)
        self.assertIn('activar_anuncio', html)
        self.assertIn('empieza a gastar hasta $5/día', html)
        datos = {'action': 'activar_anuncio', 'pieza': pieza.pk, 'destino': self.sesion.pk}
        with mock.patch(POST) as post:
            self.assertEqual(self.entrar(self.asesor).post(PLANIFICADOR, datos).status_code, 403)
        post.assert_not_called()
        with mock.patch(POST, return_value=Respuesta({'success': True})) as post:
            respuesta = self.entrar(self.dueno).post(PLANIFICADOR, datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual([c.args[0].rsplit('/', 1)[-1] for c in post.call_args_list], ['901', '902', '904'])
        self.assertTrue(all(c.kwargs['data']['status'] == 'ACTIVE' for c in post.call_args_list))
        self.assertEqual(self.eleccion(pieza)['estado'], 'activo')

    def test_activar_sin_permiso_de_meta_avisa_y_sigue_en_pausa(self):
        self.enviar(self.nueva())
        pieza = PublicacionProgramada.objects.get()
        self.publicada(pieza)
        with mock.patch(POST, side_effect=[Respuesta({'id': str(i)}) for i in (901, 902, 903, 904)]), \
                mock.patch(GET, return_value=Respuesta({'data': []})):
            pauta.crear_pendientes()
        with mock.patch(POST, return_value=sin_permiso()):
            self.entrar(self.dueno).post(PLANIFICADOR, {'action': 'activar_anuncio', 'pieza': pieza.pk,
                                                        'destino': self.sesion.pk})
        eleccion = self.eleccion(pieza)
        self.assertEqual((eleccion['estado'], eleccion['motivo']), ('pausado', MOTIVO_SIN_ADS_MANAGEMENT))

    def test_la_publicacion_no_se_frena_si_falla_la_pauta(self):
        with mock.patch.object(pauta, 'crear_pendientes', side_effect=RuntimeError('x')) as crear:
            resumen = planificador_publicar.publicar_pendientes(servicios={'instagram': mock.Mock(),
                                                                          'facebook': mock.Mock(),
                                                                          'tiktok': mock.Mock()})
        crear.assert_called_once()
        self.assertNotIn('anuncios', resumen)
        with mock.patch.object(pauta, 'crear_pendientes', return_value=2):
            resumen = planificador_publicar.publicar_pendientes(servicios={'instagram': mock.Mock(),
                                                                          'facebook': mock.Mock(),
                                                                          'tiktok': mock.Mock()})
        self.assertEqual(resumen['anuncios'], 2)

    def test_la_ia_sugiere_intereses_desde_el_copy(self):
        salida = json.dumps({'texto_facebook': 'Café', 'texto_instagram': 'Café', 'hashtags': ['#Cafe'],
                             'llamada_a_la_accion': 'Pide', 'intereses': ['Café', 'café', 'Cafeterías', '  ', 'Desayunos']})
        with mock.patch(LLAMAR, return_value=(salida, 10, 10)) as llamar:
            datos = self.entrar(self.dueno).post(CREAR, {'action': 'pauta_intereses', 'texto': 'Promo 2x1 en café'}).json()
        self.assertFalse(datos['error'], datos)
        self.assertIn('intereses', str(llamar.call_args))
        self.assertEqual(datos['intereses'], ['Café', 'Cafeterías', 'Desayunos'])
