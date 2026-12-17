"""Pruebas de «Efecto con IA» en Editar video (VFX de Magnific): cuerpo de la API, pedido sobre una escena y sobre una versión
armada, URL temporal, audio original conservado, consumo con el modelo real, tope diario, tarea que sobrevive a recargar y
negativas. Magnific siempre simulado: ninguna llamada real ni gasto.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_efecto_video_ia
"""
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, override_settings

from agents_ai.providers import magnific
from crm import costos_ia
from crm.models import ConsumoTokenIA
from whatsapp import edicion_video as ev, efecto_video_ia, generaciones_ia_fondo, video_referencia
from whatsapp.models import BorradorCrearIA
from whatsapp.test_edicion_video import clip, sembrar
from whatsapp.test_planificador_ia_imagen import MEDIOS
from whatsapp.test_video_producto import ConClaveDeMagnific, respuesta, setUpModule, tearDownModule  # noqa: F401

PUBLICA = 'https://prueba.example'
ENLACE = 'https://ai-statics.freepik.com/vfx.mp4'


class FalsoVfx:
    def __init__(self, situacion='COMPLETED', fallan=()):
        self.situacion, self.creadas, self.consultas, self.fallan = situacion, [], [], set(fallan)

    def __call__(self, metodo, url, **kwargs):
        if metodo == 'POST':
            self.creadas.append((url, kwargs['json']))
            return respuesta({'data': {'task_id': f'v{len(self.creadas)}', 'status': 'CREATED'}})
        self.consultas.append(url)
        tarea = url.rsplit('/', 1)[-1]
        datos = {'task_id': tarea, 'status': 'FAILED' if tarea in self.fallan else self.situacion}
        if datos['status'] == 'COMPLETED':
            datos['generated'] = [ENLACE]
        return respuesta({'data': datos})


class CuerpoTest(SimpleTestCase):
    def test_el_cuerpo_lleva_la_url_el_efecto_y_los_fps(self):
        self.assertEqual(magnific.cuerpo_vfx('https://a.example/v.mp4', 4, 30), {'video': 'https://a.example/v.mp4', 'filter_type': 4, 'fps': 30})
        self.assertEqual(magnific.RUTAS[magnific.MODELO_VFX][0], 'video/vfx')
        for malo in (('http://a.example/v.mp4', 4, 30), ('https://a.example/v.mp4', 9, 30), ('https://a.example/v.mp4', 0, 30),
                     ('https://a.example/v.mp4', True, 30), ('https://a.example/v.mp4', 1, 61), ('https://a.example/v.mp4', 1, 0), ('', 1, 30)):
            with self.assertRaises(magnific.ErrorMagnific, msg=str(malo)):
                magnific.cuerpo_vfx(*malo)

    def test_los_ocho_efectos_tienen_nombre_simple_y_coinciden_con_la_api(self):
        self.assertEqual(sorted(f for _n, _d, f in efecto_video_ia.EFECTOS.values()), list(magnific.FILTROS_VFX))
        for nombre, descripcion, _f in efecto_video_ia.EFECTOS.values():
            self.assertTrue(nombre and descripcion)
            self.assertNotRegex(nombre.lower(), r'filter|vfx|anamorphic|bloom')

    def test_el_precio_es_el_publicado_y_tiene_su_enlace_oficial(self):
        self.assertEqual(costos_ia.precio_por_unidad(magnific.MODELO_VFX, 'segundo'), 0.017)
        self.assertFalse(costos_ia.precio_por_confirmar(magnific.MODELO_VFX))
        fila = [f for f in costos_ia.filas_unidad() if f['modelo'] == magnific.MODELO_VFX][0]
        self.assertEqual(fila['rotulo'], 'por segundo de video con efecto')
        self.assertIn('docs.magnific.com/pricing', fila['enlace'])

    def test_el_aviso_trae_las_marcas_que_completa_la_pantalla(self):
        for marca in ('{efecto}', '{donde}', '{segundos}', '{partes}', '{original}', '{volver}'):
            self.assertIn(marca, efecto_video_ia.TEXTO_PASARA)

    def test_el_comando_del_audio_lleva_los_topes_de_cpu(self):
        orden = efecto_video_ia.comando_audio('/e.mp4', '/o.mp4', 1.5, 3, '/s.mp4')
        self.assertEqual(orden[:6], ['timeout', '-k', '10', '120', 'nice', '-n'])
        self.assertIn('-threads', orden)
        self.assertIn('1:a:0?', orden)


def crear_con_ia_ruta(borrador):
    return [i for i in borrador.imagenes if i.get('video')][0]['video']


@override_settings(MEDIA_ROOT=MEDIOS, BASE_URL_PRODUCCION=PUBLICA)
@mock.patch('agents_ai.providers.magnific.exigir_clave', lambda valor, **_k: valor)
class PedidoTest(ConClaveDeMagnific):
    def setUp(self):
        super().setUp()
        self.fuente = sembrar(self.dueno, 'ab', segundos=6, audio=True)
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        with open(clip(os.path.join(carpeta, 'efecto.mp4'), segundos=3, audio=False), 'rb') as archivo:
            self.resultado = archivo.read()

    def pedir(self, falso, **extra):
        datos = {'action': 'efecto_video_pedir', 'fuente': self.fuente, 'entrada': '1', 'salida': '4', 'efecto': 'vhs', **extra}
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso):
            return self.post(datos).json()

    def terminar(self, falso, id_tarea, consumir=''):
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = self.resultado
        efecto_video_ia.estado_compartido.delete(f'{efecto_video_ia._llave(self.dueno, id_tarea)}:consulta')
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga):
            return self.post({'action': 'efecto_video_estado', 'id': id_tarea, 'consumir': consumir}).json()

    def temporales(self):
        base = default_storage.path(video_referencia.DIR_TEMPORAL)
        return os.listdir(base) if os.path.isdir(base) else []

    def test_el_pedido_manda_el_tramo_normalizado_con_su_efecto_y_queda_anotado_en_el_borrador(self):
        falso = FalsoVfx()
        pedido = self.pedir(falso)
        self.assertFalse(pedido['error'], pedido)
        self.assertEqual(pedido['segundos'], 3)
        url, cuerpo = falso.creadas[0]
        self.assertEqual(url, 'https://api.magnific.com/v1/ai/video/vfx')
        self.assertEqual((cuerpo['filter_type'], cuerpo['fps']), (4, 30))
        self.assertRegex(cuerpo['video'], r'^https://prueba\.example/media/video_ref_tmp/[0-9a-f]{32}/ref\.mp4$')
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertEqual(borrador.datos['efecto_tarea']['id'], pedido['id'])
        self.assertEqual(len(self.temporales()), 1)

    def test_al_terminar_la_escena_recibe_un_clip_nuevo_con_el_audio_original_y_se_cobra_el_modelo_real(self):
        falso = FalsoVfx()
        pedido = self.pedir(falso)
        listo = self.terminar(falso, pedido['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertEqual(listo['origen'], {'fuente': self.fuente, 'entrada': 1.0, 'salida': 4.0})
        ficha = listo['ficha']
        self.assertRegex(ficha['fuente'], r'^[0-9a-f]{32}\.mp4$')
        self.assertNotEqual(ficha['fuente'], self.fuente)
        self.assertTrue(ficha['audio'])
        self.assertAlmostEqual(ficha['duracion'], 3, delta=0.5)
        self.assertTrue(default_storage.exists(f'{ev.carpeta_de(self.dueno)}/{self.fuente}'))
        consumo = ConsumoTokenIA.objects.get(accion='generar_efecto_video')
        self.assertEqual((consumo.modelo, consumo.unidad, int(consumo.unidades)), (magnific.MODELO_VFX, 'segundo', 3))
        self.assertEqual(float(consumo.costo_usd), 0.051)
        self.assertEqual(consumo.usuario_id, self.dueno.pk)
        self.assertEqual(self.temporales(), [])
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertEqual(borrador.datos['efecto_tarea']['id'], pedido['id'])
        self.terminar(falso, pedido['id'], consumir='1')
        borrador.refresh_from_db()
        self.assertIsNone(borrador.datos['efecto_tarea'])
        self.assertEqual(ConsumoTokenIA.objects.filter(accion='generar_efecto_video').count(), 1)

    def test_el_cron_cierra_la_tarea_y_avisa_si_la_persona_se_fue(self):
        from seguridad.models import Notificacion
        falso = FalsoVfx()
        self.pedir(falso)
        descarga = mock.Mock(status_code=200)
        descarga.raw.read.return_value = self.resultado
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=falso), \
                mock.patch('agents_ai.providers.magnific.requests.get', return_value=descarga):
            resumen = generaciones_ia_fondo.sondear_pendientes()
        self.assertEqual((resumen['listos'], resumen['avisos']), (1, 1))
        self.assertEqual(Notificacion.objects.get(destinatario=self.dueno).titulo, 'Tu efecto con IA está listo')

    def video_armado(self, segundos=9):
        from whatsapp import crear_con_ia
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        with open(clip(os.path.join(carpeta, 'armado.mp4'), segundos=segundos, audio=True), 'rb') as archivo:
            return default_storage.save(f'{crear_con_ia.DIR_VIDEOS_BASE}/versionprueba.mp4', ContentFile(archivo.read()))

    def pedir_todo(self, falso, ruta, **extra):
        with mock.patch('whatsapp.crear_con_ia.video_de_variante', return_value=ruta):
            return self.pedir(falso, modo='todo', token='T' * 20, fuente='', entrada='', salida='', **extra)

    def test_las_partes_salen_de_hasta_20_s_en_los_cortes_de_escena_y_ninguna_de_menos_de_2(self):
        self.assertEqual(efecto_video_ia.partir(15), [(0, 15)])
        self.assertEqual(efecto_video_ia.partir(20), [(0, 20)])
        self.assertEqual(efecto_video_ia.partir(24), [(0, 20), (20, 4)])
        self.assertEqual(efecto_video_ia.partir(20.5), [(0, 18), (18, 2.5)])
        self.assertEqual(efecto_video_ia.partir(24, cortes=[7.0, 16.2, 21]), [(0, 16), (16, 8)])
        self.assertEqual(efecto_video_ia.partir(45, cortes=[9, 19.8, 38]), [(0, 20), (20, 18), (38, 7)])
        partes = efecto_video_ia.partir(90)
        self.assertEqual([s for _d, s in partes], [20, 20, 20, 20, 10])
        for duracion in (20.5, 21.9, 41, 61.5, 90):
            todas = efecto_video_ia.partir(duracion)
            self.assertTrue(all(2 <= s <= 20 for _d, s in todas), (duracion, todas))
            self.assertAlmostEqual(sum(s for _d, s in todas), duracion, delta=0.01)

    def test_aplicar_a_todo_el_video_trocea_pide_de_a_dos_une_y_conserva_el_audio(self):
        ruta = self.video_armado(9)
        falso = FalsoVfx()
        with mock.patch.object(efecto_video_ia, 'MAX_SEGUNDOS', 4):
            pedido = self.pedir_todo(falso, ruta)
            self.assertFalse(pedido['error'], pedido)
            self.assertEqual((pedido['segundos'], pedido['partes']), (9, 3))
            self.assertEqual(len(falso.creadas), 2)
            self.assertEqual([c['filter_type'] for _u, c in falso.creadas], [4, 4])
            primera = self.terminar(falso, pedido['id'])
            self.assertEqual((primera['estado'], primera['partes'], primera['listas']), ('generando', 3, 2), primera)
            self.assertEqual(len(falso.creadas), 3)
            listo = self.terminar(falso, pedido['id'])
        self.assertEqual(listo['estado'], 'listo', listo)
        self.assertTrue(listo['token'])
        consumos = ConsumoTokenIA.objects.filter(accion='generar_efecto_video').order_by('pk')
        self.assertEqual([int(c.unidades) for c in consumos], [4, 3, 2])
        self.assertAlmostEqual(sum(float(c.costo_usd) for c in consumos), 0.153, places=3)
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertEqual(len(borrador.datos['edicion_versiones']), 1)
        self.assertIsNone(borrador.datos['efecto_tarea'])
        ruta_final = default_storage.path(crear_con_ia_ruta(borrador))
        medidas = ev.sondear_clip(ruta_final)
        self.assertAlmostEqual(medidas['duracion'], 9, delta=1.2)
        self.assertTrue(medidas['audio'])
        self.assertEqual(self.temporales(), [])
        self.assertFalse(os.path.isdir(default_storage.path(f'{efecto_video_ia.DIR_PARTES}/{pedido["id"]}')))

    def test_si_un_tramo_falla_la_tarea_falla_entera_y_solo_se_anotan_los_que_salieron(self):
        ruta = self.video_armado(9)
        falso = FalsoVfx(fallan={'v2'})
        with mock.patch.object(efecto_video_ia, 'MAX_SEGUNDOS', 4):
            pedido = self.pedir_todo(falso, ruta)
            listo = self.terminar(falso, pedido['id'])
        self.assertEqual(listo['estado'], 'error', listo)
        self.assertEqual(listo['message'], efecto_video_ia.TEXTO_PARTE)
        self.assertEqual(len(falso.creadas), 2)
        consumos = ConsumoTokenIA.objects.filter(accion='generar_efecto_video')
        self.assertEqual([int(c.unidades) for c in consumos], [4])
        borrador = BorradorCrearIA.objects.get(pk=pedido['borrador'])
        self.assertFalse(borrador.datos.get('edicion_versiones'))
        self.assertEqual(self.temporales(), [])
        self.assertIsNone(efecto_video_ia.estado_compartido.get(efecto_video_ia._llave_en_curso(self.dueno)))

    def test_el_video_armado_de_mas_de_90_s_se_niega_y_un_troceado_cuenta_como_un_solo_efecto(self):
        ruta = self.video_armado(9)
        falso = FalsoVfx()
        with mock.patch.object(efecto_video_ia, 'MAX_SEGUNDOS_TODO', 5):
            self.assertEqual(self.pedir_todo(falso, ruta)['message'], efecto_video_ia.TEXTO_TODO_LARGO)
        self.assertEqual(falso.creadas, [])
        with mock.patch.object(efecto_video_ia, 'MAX_SEGUNDOS', 4), \
                mock.patch.object(efecto_video_ia.estado_compartido, 'incr', wraps=efecto_video_ia.estado_compartido.incr) as contar:
            self.pedir_todo(falso, ruta)
        self.assertEqual(len([c for c in contar.call_args_list if c.kwargs.get('cantidad') is None]), 1)

    def test_las_negativas_no_llaman_a_nadie(self):
        falso = FalsoVfx()
        casos = ((self.pedir(falso, efecto='raro'), efecto_video_ia.TEXTO_EFECTO),
                 (self.pedir(falso, salida='1.2'), efecto_video_ia.TEXTO_MUY_CORTO),
                 (self.pedir(falso, salida='30'), efecto_video_ia.TEXTO_MUY_LARGO),
                 (self.pedir(falso, fuente='../x.mp4'), efecto_video_ia.TEXTO_SIN_VIDEO),
                 (self.pedir(falso, fuente='z' * 32 + '.mp4'), efecto_video_ia.TEXTO_SIN_VIDEO))
        for respuesta_json, mensaje in casos:
            self.assertEqual(respuesta_json['message'], mensaje)
        with override_settings(BASE_URL_PRODUCCION=''):
            self.assertEqual(self.pedir(falso)['message'], efecto_video_ia.TEXTO_CLAVE_NO_SIRVE)
        self.assertEqual(falso.creadas, [])
        self.assertEqual(self.temporales(), [])
        with mock.patch.object(efecto_video_ia.estado_compartido, 'incr', return_value=efecto_video_ia.MAX_EFECTOS_DIA + 1):
            self.assertEqual(self.pedir(falso)['message'], efecto_video_ia.TEXTO_MUCHOS)
        self.assertEqual(falso.creadas, [])

    def test_un_efecto_a_la_vez_y_si_la_api_falla_no_quedan_temporal_ni_turno(self):
        import requests
        falso = FalsoVfx()
        primero = self.pedir(falso)
        self.assertFalse(primero['error'])
        self.assertEqual(self.pedir(falso)['message'], efecto_video_ia.TEXTO_EN_CURSO)
        efecto_video_ia.estado_compartido.delete(efecto_video_ia._llave_en_curso(self.dueno))
        with mock.patch('agents_ai.providers.magnific.requests.request', side_effect=requests.ConnectionError('sin red')):
            malo = self.post({'action': 'efecto_video_pedir', 'fuente': self.fuente, 'entrada': '0', 'salida': '3', 'efecto': 'grano'}).json()
        self.assertTrue(malo['error'])
        self.assertEqual(len(self.temporales()), 1)
        self.assertIsNone(efecto_video_ia.estado_compartido.get(efecto_video_ia._llave_en_curso(self.dueno)))

    def test_si_el_proveedor_falla_la_tarea_cierra_con_aviso_y_sin_consumo(self):
        falso = FalsoVfx('FAILED')
        pedido = self.pedir(falso)
        listo = self.terminar(falso, pedido['id'])
        self.assertEqual(listo['estado'], 'error')
        self.assertTrue(listo['message'])
        self.assertFalse(ConsumoTokenIA.objects.filter(accion='generar_efecto_video').exists())
        self.assertEqual(self.temporales(), [])

    def test_con_otra_clave_de_video_el_pedido_se_niega_y_el_contexto_sale_deshabilitado(self):
        from crm.models import ApiKeyIA
        self.clave_actual = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-video-0000111122223333',
                                                    alias='MiniMax video', proveedor=9, modelo='MiniMax-H3')
        falso = FalsoVfx()
        self.assertEqual(self.pedir(falso)['message'], efecto_video_ia.TEXTO_CLAVE_NO_SIRVE)
        contexto = efecto_video_ia.contexto(self.dueno)
        self.assertFalse(contexto['sirve'])
        self.assertEqual(contexto['aviso'], efecto_video_ia.TEXTO_CLAVE_NO_SIRVE)
        self.assertEqual(falso.creadas, [])

    def test_el_costo_en_dinero_solo_lo_ve_el_superusuario(self):
        self.assertEqual(efecto_video_ia.contexto(self.dueno, False)['precio_segundo'], '')
        self.assertEqual(efecto_video_ia.contexto(self.root, True)['precio_segundo'], '0.017')
