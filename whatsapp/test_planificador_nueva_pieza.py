"""Pruebas de «Nueva pieza» del Planificador (15-dic-2026): cómo sale la pieza en cada red según su tipo (las reglas
que ya existen, sin inventar otras), «Proponer con IA» (título, texto y hashtags con la voz de la marca, borrador que no
se guarda, consumo registrado con el modelo real, sin modelo ni costo en la respuesta, límite de la red más
restrictiva, permisos y aviso sin IA) y el texto por red (guardado en `opciones_red['texto_red']` sin migración; cada
destino publica el suyo y, sin texto por red, todo sigue igual). La IA siempre es simulada y la base, SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_nueva_pieza
"""
import io
import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402

from crm.models import ApiKeyIA, ConsumoTokenIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas, setUpModule as _preparar, tearDownModule as _limpiar  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia, planificador, planificador_ia_texto, planificador_publicar, planificador_redes  # noqa: E402
from whatsapp.models import (ConfigMessenger, DestinoPublicacion, PerfilSesionWhatsApp,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

URL = '/publicaciones/planificador/'
GENERAL = 'crm.claves_defecto.clave_general_para_contenido'
LLAMAR = 'crm.equipos_marca_motor._llamar'
MEDIOS = tempfile.mkdtemp(prefix='planificador_nueva_pieza_')
LARGO = ' '.join(['Pan recién horneado todos los días a las siete de la mañana.'] * 60)


def respuesta_ia(**extra):
    return json.dumps({'texto_facebook': 'Pan fresco a las 7. Reserva el tuyo.',
                       'texto_instagram': 'Pan recién horneado a las 7. Reserva el tuyo.',
                       'hashtags': ['#Pan', '#Quito'], 'llamada_a_la_accion': 'Escríbenos',
                       'titulo': 'Pan de las 7', **extra}, ensure_ascii=False)


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()
    shutil.rmtree(MEDIOS, ignore_errors=True)


def jpeg(ancho=1080, alto=1350):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), (30, 90, 160)).save(salida, 'JPEG')
    return salida.getvalue()


class ComoSaleTest(SimpleTestCase):
    def test_el_nombre_con_que_sale_en_cada_red(self):
        esperado = {('instagram', 'publicacion'): 'Post en el feed', ('instagram', 'reel'): 'Reel',
                    ('instagram', 'historia'): 'Historia', ('facebook', 'publicacion'): 'Publicación',
                    ('facebook', 'reel'): 'Reel', ('tiktok', 'video'): 'Video', ('linkedin', 'publicacion'): 'Publicación',
                    ('youtube', 'video'): 'Video'}
        for (red, tipo), etiqueta in esperado.items():
            self.assertEqual(planificador_redes.como_sale(red, tipo).etiqueta, etiqueta, (red, tipo))

    def test_una_red_que_no_recibe_el_tipo_no_muestra_nada(self):
        for red, tipo in (('tiktok', 'historia'), ('tiktok', 'reel'), ('linkedin', 'carrusel'), ('youtube', 'publicacion'),
                          ('linkedin', 'historia')):
            self.assertIsNone(planificador_redes.como_sale(red, tipo), (red, tipo))

    def test_medida_y_limites_salen_de_las_reglas_que_ya_existen(self):
        ig = planificador_redes.como_sale('instagram', 'publicacion')
        self.assertEqual((ig.medida, ig.limite, ig.hashtags), ('1080 × 1350 px', 2200, 30))
        self.assertEqual(planificador_redes.como_sale('instagram', 'historia').medida, '1080 × 1920 px')
        self.assertFalse(planificador_redes.como_sale('instagram', 'historia').publica_texto)
        self.assertEqual(planificador_redes.como_sale('linkedin', 'publicacion').limite, planificador.LIMITE_TEXTO_LINKEDIN)
        self.assertEqual(planificador_redes.como_sale('tiktok', 'video').limite, 2200)
        self.assertEqual(planificador_redes.como_sale('tiktok', 'publicacion').limite, 4000)
        self.assertEqual(planificador_redes.como_sale('facebook', 'reel').medida, 'Vertical 9:16 · 3 a 90 s')
        self.assertEqual(planificador_redes.como_sale('instagram', 'reel').medida, 'Vertical 9:16 · 3 s a 15 min')
        self.assertIn('Short', planificador_redes.como_sale('youtube', 'video').nota)

    def test_lo_que_no_existe_en_el_codigo_no_se_muestra(self):
        self.assertEqual(planificador_redes.como_sale('tiktok', 'publicacion').medida, '')
        self.assertEqual(planificador_redes.como_sale('linkedin', 'publicacion').medida, '')
        self.assertEqual(planificador_redes.como_sale('linkedin', 'publicacion').hashtags, 0)

    def test_el_limite_mas_estricto_de_las_redes_elegidas(self):
        self.assertEqual(planificador_redes.limites_texto(['instagram', 'linkedin'], 'publicacion'), (2200, 30))
        self.assertEqual(planificador_redes.limites_texto(['linkedin', 'facebook'], 'publicacion'), (3000, 0))
        self.assertEqual(planificador_redes.limites_texto(['facebook'], 'publicacion'), (planificador.LIMITE_TEXTO, 0))
        self.assertEqual(planificador_redes.limites_texto([], 'publicacion'), (planificador.LIMITE_TEXTO, 0))
        self.assertEqual(planificador_redes.limites_texto(['instagram'], 'historia'), (planificador.LIMITE_TEXTO, 0))


@override_settings(MEDIA_ROOT=MEDIOS)
class NuevaPiezaTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        self.fb = SesionWhatsApp.objects.create(nombre='Café Aurora FB', proveedor='messenger', estado='conectado',
                                                usuario=self.dueno, session_id='fb-aurora')
        ConfigMessenger.objects.create(sesion=self.fb, page_id='10', access_token='EAAFB', webhook_verify_token='v')
        parche = mock.patch(GENERAL, return_value=self.clave_plataforma)
        parche.start()
        self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def proponer(self, usuario=None, **extra):
        datos = {'action': 'ia_texto', 'idea': 'Pan recién horneado', 'titulo': '', 'tipo': 'publicacion',
                 'redes': 'instagram', 'adaptar': '0', **extra}
        return self.entrar(usuario or self.dueno).post(URL, datos)

    def datos_pieza(self, **extra):
        futuro = (datetime.now() + timedelta(days=2)).replace(second=0, microsecond=0)
        datos = {'action': 'guardar', 'titulo': 'Pan de las 7', 'texto': 'Pan recién horneado a las 7.',
                 'tipo': 'publicacion', 'programada_para': futuro.strftime(planificador.FORMATO_FECHA),
                 'cuentas': [self.sesion.pk, self.fb.pk], 'imagen': SimpleUploadedFile('a.jpg', jpeg(), 'image/jpeg')}
        datos.update(extra)
        return datos

    def guardar(self, **extra):
        respuesta = self.entrar(self.dueno).post(URL, self.datos_pieza(**extra))
        return respuesta, PublicacionProgramada.objects.order_by('-pk').first()

    def texto_de(self, pieza, red):
        destino = DestinoPublicacion.objects.get(publicacion=pieza, red=red)
        return planificador_publicar.texto_para(pieza, red, destino)

    def test_el_paso_donde_trae_como_sale_cada_cuenta_para_cada_tipo(self):
        respuesta = self.entrar(self.dueno).get(URL, {'nueva': 1})
        cuentas = {c.red: c for c in respuesta.context['opciones_cuentas']}
        formas = {c: {f.tipo: f.etiqueta for f in cuentas[c].formas} for c in cuentas}
        self.assertEqual(formas['instagram']['publicacion'], 'Post en el feed')
        self.assertEqual(formas['instagram']['historia'], 'Historia')
        self.assertEqual(formas['facebook']['reel'], 'Reel')
        self.assertNotIn('video', {f.tipo for f in cuentas['facebook'].formas if f.etiqueta == 'Video'})

    def test_proponer_con_ia_trae_titulo_texto_y_hashtags_sin_guardar_nada_y_registra_el_consumo(self):
        with mock.patch(LLAMAR, return_value=(respuesta_ia(), 120, 80)) as llamar:
            respuesta = self.proponer()
        datos = respuesta.json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(datos['titulo'], 'Pan de las 7')
        self.assertEqual(datos['texto'], 'Pan recién horneado a las 7. Reserva el tuyo.\n\n#Pan #Quito')
        self.assertEqual(datos['hashtags'], ['#Pan', '#Quito'])
        self.assertEqual((datos['caracteres'], datos['max_hashtags']), (2200, 30))
        self.assertEqual(datos['textos_red'], {})
        self.assertEqual(llamar.call_count, 1)
        self.assertIn('Pan recién horneado', llamar.call_args.args[-1])
        self.assertEqual(PublicacionProgramada.objects.count(), 0)
        consumo = ConsumoTokenIA.objects.get(origen='contenido')
        self.assertEqual((consumo.perfil_id, consumo.apikey_id, consumo.tokens_total), (self.perfil.pk, self.clave_plataforma.pk, 200))
        self.assertTrue(consumo.modelo)
        cuerpo = respuesta.content.decode()
        for oculto in ('modelo', 'tokens', 'costo', 'consumo', consumo.modelo):
            self.assertNotIn(oculto, cuerpo)

    def test_sin_idea_usa_el_titulo_y_sin_las_dos_pide_la_idea_sin_llamar_a_la_ia(self):
        with mock.patch(LLAMAR, return_value=(respuesta_ia(), 1, 1)) as llamar:
            ok = self.proponer(idea='', titulo='Oferta de panes').json()
            vacio = self.proponer(idea='  ', titulo='').json()
        self.assertFalse(ok['error'], ok)
        self.assertIn('Oferta de panes', llamar.call_args.args[-1])
        self.assertTrue(vacio['error'])
        self.assertIn('idea corta', vacio['message'])
        self.assertEqual(llamar.call_count, 1)

    def test_respeta_el_limite_de_la_red_mas_restrictiva_y_de_hashtags(self):
        etiquetas = [f'#e{i}' for i in range(40)]
        crudo = respuesta_ia(texto_instagram='Pan recién horneado. ' + ' '.join(etiquetas), hashtags=etiquetas[:5])
        with mock.patch(LLAMAR, return_value=(crudo, 1, 1)):
            datos = self.proponer(redes='instagram,facebook').json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(len(datos['hashtags']), 30)
        self.assertEqual((datos['caracteres'], datos['max_hashtags']), (2200, 30))
        with mock.patch(LLAMAR, return_value=(respuesta_ia(), 1, 1)):
            datos = self.proponer(redes='linkedin,facebook').json()
        self.assertEqual((datos['caracteres'], datos['max_hashtags']), (3000, 0))

    def test_ajustar_corta_en_palabra_completa_y_quita_los_hashtags_que_sobran(self):
        largo = planificador_ia_texto.ajustar(LARGO, 2200, 30)
        self.assertLessEqual(len(largo), 2200)
        self.assertIn(largo.split(' ')[-1], LARGO.split(' '))
        texto = planificador_ia_texto.ajustar('Hola ' + ' '.join(f'#t{i}' for i in range(35)), 2200, 30)
        self.assertEqual(texto.count('#'), 30)

    def test_adaptar_trae_una_version_por_red_que_difiere_del_texto_general(self):
        crudo = respuesta_ia(texto_linkedin='Compartimos nuestro proceso: pan de masa madre horneado cada mañana.')
        with mock.patch(LLAMAR, return_value=(crudo, 1, 1)):
            datos = self.proponer(redes='instagram,facebook,linkedin', adaptar='1').json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(set(datos['textos_red']), {'facebook', 'linkedin'})
        self.assertEqual(datos['textos_red']['facebook'], 'Pan fresco a las 7. Reserva el tuyo.')
        self.assertNotIn('instagram', datos['textos_red'])
        with mock.patch(LLAMAR, return_value=(crudo, 1, 1)):
            sin = self.proponer(redes='instagram,facebook,linkedin', adaptar='0').json()
        self.assertEqual(sin['textos_red'], {})

    def test_permisos_el_asesor_no_y_el_supervisor_si(self):
        with mock.patch(LLAMAR, return_value=(respuesta_ia(), 1, 1)) as llamar:
            asesor = self.proponer(self.asesor).json()
            supervisor = self.proponer(self.supervisor).json()
        self.assertTrue(asesor['error'])
        self.assertEqual(asesor['message'], crear_con_ia.TEXTO_SOLO_QUIEN_APRUEBA)
        self.assertFalse(supervisor['error'], supervisor)
        self.assertEqual(llamar.call_count, 1)

    def test_tope_del_mes_alcanzado_avisa_y_no_propone(self):
        ConsumoTokenIA.objects.create(apikey=self.clave_plataforma, perfil=self.perfil, rol_experto='redactor',
                                      origen='contenido', modelo='m', tokens_entrada=150000, tokens_salida=60000,
                                      tokens_total=210000)
        with mock.patch(LLAMAR, return_value=(respuesta_ia(), 1, 1)) as llamar:
            datos = self.proponer().json()
        self.assertTrue(datos['error'])
        self.assertEqual(llamar.call_count, 0)

    def test_el_modal_nuevo_trae_el_aviso_si_no_hay_ia_y_no_lo_trae_si_la_hay(self):
        con_ia = self.entrar(self.dueno).get(URL, {'nueva': 1}).context
        self.assertTrue(con_ia['ia_texto_nueva'])
        self.assertEqual(con_ia['ia_texto_aviso'], '')
        sin_ia = self.entrar(self.asesor).get(URL, {'nueva': 1}).context
        self.assertTrue(sin_ia['ia_texto_nueva'])
        self.assertIn(crear_con_ia.TEXTO_SOLO_QUIEN_APRUEBA, sin_ia['ia_texto_aviso'])
        editar = self.entrar(self.dueno).get(URL, {'nueva': 1}).context
        self.assertEqual(editar['pieza_form'], None)

    def test_cada_destino_publica_su_texto_y_sin_texto_por_red_todo_sigue_igual(self):
        respuesta, pieza = self.guardar(texto_por_red_envia='1', texto_por_red='1', texto_red_facebook='Versión para Facebook')
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, 'context', None) and respuesta.context['form'].errors)
        self.assertEqual(pieza.opciones_red['texto_red'], {'facebook': 'Versión para Facebook'})
        self.assertEqual(self.texto_de(pieza, 'facebook'), 'Versión para Facebook')
        self.assertEqual(self.texto_de(pieza, 'instagram'), 'Pan recién horneado a las 7.')
        _, simple = self.guardar()
        self.assertNotIn('texto_red', simple.opciones_red)
        for red in ('instagram', 'facebook'):
            self.assertEqual(self.texto_de(simple, red), 'Pan recién horneado a las 7.')

    def test_el_texto_igual_al_general_o_de_una_red_no_elegida_no_se_guarda(self):
        _, pieza = self.guardar(texto_por_red_envia='1', texto_por_red='1', texto_red_facebook='Pan recién horneado a las 7.',
                                texto_red_linkedin='Para otra red', texto_red_instagram='Solo para Instagram')
        self.assertEqual(pieza.opciones_red['texto_red'], {'instagram': 'Solo para Instagram'})
        self.assertEqual(self.texto_de(pieza, 'facebook'), 'Pan recién horneado a las 7.')

    def test_apagar_la_casilla_quita_los_textos_y_no_enviarla_no_toca_lo_guardado(self):
        _, pieza = self.guardar(texto_por_red_envia='1', texto_por_red='1', texto_red_facebook='Versión FB')
        self.assertEqual(pieza.opciones_red['texto_red'], {'facebook': 'Versión FB'})
        cliente = self.entrar(self.dueno)
        base = self.datos_pieza(pieza=pieza.pk)
        cliente.post(URL, {**base, 'imagen': SimpleUploadedFile('b.jpg', jpeg(), 'image/jpeg')})
        pieza.refresh_from_db()
        self.assertEqual(pieza.opciones_red['texto_red'], {'facebook': 'Versión FB'})
        cliente.post(URL, {**base, 'imagen': SimpleUploadedFile('c.jpg', jpeg(), 'image/jpeg'), 'texto_por_red_envia': '1'})
        pieza.refresh_from_db()
        self.assertNotIn('texto_red', pieza.opciones_red)
        self.assertEqual(self.texto_de(pieza, 'facebook'), 'Pan recién horneado a las 7.')

    def test_un_texto_de_red_que_no_cabe_se_rechaza_con_su_red(self):
        respuesta, pieza = self.guardar(texto_por_red_envia='1', texto_por_red='1', texto_red_instagram='x' * 2300)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('Instagram acepta hasta 2.200 caracteres.', respuesta.context['form'].errors['texto_red_instagram'])
        self.assertIsNone(pieza)

    def test_editar_una_pieza_con_texto_por_red_lo_trae_a_las_pestanas(self):
        _, pieza = self.guardar(texto_por_red_envia='1', texto_por_red='1', texto_red_facebook='Versión FB')
        contexto = self.entrar(self.dueno).get(URL, {'editar': pieza.pk}).context
        self.assertTrue(contexto['texto_por_red_activo'])
        valores = {r.red: r.valor for r in contexto['redes_texto']}
        self.assertEqual(valores['facebook'], 'Versión FB')
        self.assertEqual(valores['instagram'], '')
