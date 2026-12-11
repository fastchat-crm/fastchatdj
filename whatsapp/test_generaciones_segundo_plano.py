"""Pruebas de las generaciones en segundo plano de «Generar con IA» (`whatsapp/generaciones_ia_fondo.py`,
`cambio_video_ia.avanzar`, `funciones_borradores_ia.con_borrador` / `unir_video`): el cron termina el clip aunque la
pantalla se haya ido (MP4 a disco, consumo una vez, clip en el borrador y aviso en la campana), el navegador y el cron
que llegan juntos cobran una sola vez, la espera máxima avisa el error, reabrir el borrador retoma la tarea o muestra el
clip y vuelven las fotos del producto y la música. Proveedores, ffmpeg y ffprobe simulados; el estado compartido es el
local de las pruebas y el conjunto se prueba además contra un Redis falso.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_generaciones_segundo_plano
"""
import json
import os
import secrets
import time
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.files.storage import default_storage  # noqa: E402
from django.test import SimpleTestCase, override_settings  # noqa: E402

from crm.models import ConsumoTokenIA  # noqa: E402
from seguridad.models import Notificacion  # noqa: E402
from whatsapp import (cambio_video_ia, estado_compartido, funciones_borradores_ia, generaciones_ia_fondo,  # noqa: E402
                      musica_crear_ia)
from whatsapp.models import BorradorCrearIA  # noqa: E402
from whatsapp.test_crear_ia_carrusel_reel import (CREAR, MP4, BaseTiposIA, setUpModule as _preparar,  # noqa: E402
                                                  tearDownModule as _limpiar)
from whatsapp.test_planificador_ia_imagen import MEDIOS, MINIMAX, jpeg  # noqa: E402

PUSH = 'core.notificacion_config.enviar_not_push'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


def bajar(_clave, _enlace, destino):
    with open(destino, 'wb') as archivo:
        archivo.write(MP4)
    return True


class RedisConjuntos:
    """SADD, SREM, SMEMBERS y EXPIRE de redis-py, lo que usan los conjuntos de `estado_compartido`."""

    def __init__(self):
        self.conjuntos, self.vencen = {}, {}

    def sadd(self, clave, miembro):
        self.conjuntos.setdefault(clave, set()).add(miembro.encode())

    def srem(self, clave, miembro):
        self.conjuntos.get(clave, set()).discard(miembro.encode())

    def smembers(self, clave):
        return set(self.conjuntos.get(clave, set()))

    def expire(self, clave, segundos):
        self.vencen[clave] = segundos


class ConjuntoCompartidoTest(SimpleTestCase):
    def test_el_conjunto_usa_sadd_srem_y_smembers_de_redis(self):
        falso = RedisConjuntos()
        with mock.patch.object(estado_compartido, '_conexion', return_value=falso):
            estado_compartido.sumar_a_conjunto('pendientes', '7:abc', ttl=60)
            estado_compartido.sumar_a_conjunto('pendientes', '8:def', ttl=60)
            estado_compartido.quitar_de_conjunto('pendientes', '7:abc')
            self.assertEqual(estado_compartido.miembros('pendientes'), ['8:def'])
        self.assertEqual(falso.vencen[estado_compartido.PREFIJO + 'pendientes'], 60)

    def test_sin_redis_el_conjunto_vive_en_la_cache_local(self):
        estado_compartido.sumar_a_conjunto('local', 'a', ttl=60)
        estado_compartido.sumar_a_conjunto('local', 'a', ttl=60)
        estado_compartido.sumar_a_conjunto('local', 'b', ttl=60)
        estado_compartido.quitar_de_conjunto('local', 'a')
        self.assertEqual(estado_compartido.miembros('local'), ['b'])


@override_settings(MEDIA_ROOT=MEDIOS)
class GeneracionesSegundoPlanoTest(BaseTiposIA):
    def cuadro(self):
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)]):
            datos = self.post({'action': 'tipos_imagen', 'tipo': 'video', 'escena': 'Barista'}).json()
        self.assertFalse(datos['error'], datos)
        return datos['imagen']['token']

    def animar(self, token, accion='video_animar', borrador=''):
        tarea = f'tarea-{secrets.token_hex(6)}'
        with mock.patch('agents_ai.generacion_video.crear_tarea', return_value=tarea):
            datos = self.post({'action': accion, 'imagen_ia': token, 'movimiento': 'slow push in', 'segundos': '5',
                               'tipo': 'video', 'borrador': borrador}).json()
        self.assertFalse(datos['error'], datos)
        return datos

    def proveedor(self, situacion=('listo', 'https://cdn.minimax.io/c.mp4')):
        return [mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=situacion),
                mock.patch.object(cambio_video_ia, '_descargar', side_effect=bajar),
                mock.patch('whatsapp.reel_clip.sondear_video', return_value=5.0),
                mock.patch('whatsapp.arte_video.cuadro', return_value=jpeg(1080, 1920))]

    def con(self, parches, funcion, *args, **kwargs):
        for parche in parches:
            parche.start()
        try:
            return funcion(*args, **kwargs)
        finally:
            for parche in parches:
                parche.stop()

    def cron(self, situacion=('listo', 'https://cdn.minimax.io/c.mp4'), ahora=None):
        with mock.patch(PUSH) as push:
            resumen = self.con(self.proveedor(situacion), generaciones_ia_fondo.sondear_pendientes, ahora=ahora)
        return resumen, push

    def sin_freno(self, id_cambio):
        estado_compartido.delete(f'{cambio_video_ia._llave(self.dueno, id_cambio)}:consulta')

    def test_el_cron_termina_el_video_si_la_pantalla_se_fue(self):
        cuadro = self.cuadro()
        datos = self.animar(cuadro)
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'])
        self.assertEqual(borrador.datos['generar_video']['tarea']['id'], datos['id'])
        self.assertIn(f'{self.dueno.pk}:{datos["id"]}', estado_compartido.miembros(cambio_video_ia.LLAVE_PENDIENTES))
        antes = ConsumoTokenIA.objects.count()
        resumen, push = self.cron()
        self.assertEqual((resumen['listos'], resumen['avisos']), (1, 1), resumen)
        self.assertEqual(ConsumoTokenIA.objects.count(), antes + 1)
        consumo = ConsumoTokenIA.objects.latest('id')
        borrador.refresh_from_db()
        token = borrador.datos['elegido']
        self.assertTrue(token)
        self.assertIsNone(borrador.datos['generar_video']['tarea'])
        self.assertEqual(borrador.datos['vista'], 'arte')
        self.assertIn(consumo.pk, borrador.datos['consumos'])
        guardada = next(i for i in borrador.imagenes if i['token'] == token)
        self.assertTrue(default_storage.exists(guardada['ruta']))
        self.assertTrue(guardada['video'].startswith('planificador/video_base/'))
        self.assertTrue(default_storage.exists(guardada['video']))
        aviso = Notificacion.objects.get(destinatario=self.dueno)
        self.assertEqual((aviso.titulo, aviso.tipo), ('Tu video está listo', 3))
        self.assertEqual(aviso.url, f'{CREAR}?borrador={borrador.pk}')
        push.assert_called_once()
        self.assertEqual(push.call_args.args[3], aviso.url)
        self.assertNotIn('USD', aviso.cuerpo)
        self.assertEqual(estado_compartido.miembros(cambio_video_ia.LLAVE_PENDIENTES), [])
        self.assertIsNone(estado_compartido.get(cambio_video_ia._llave_en_curso(self.dueno)))
        cache.clear()
        reabierto = funciones_borradores_ia.para_reabrir(self.dueno, borrador)
        por_token = {i['token']: i for i in reabierto['imagenes']}
        self.assertTrue(por_token[token]['video'])
        self.assertEqual(self.entrar(self.dueno).get(f'{CREAR}?ia_imagen={token}').status_code, 200)
        self.assertEqual(self.cron()[0]['listos'], 0)
        self.assertEqual(ConsumoTokenIA.objects.count(), antes + 1)

    def test_el_navegador_y_el_cron_juntos_cobran_una_sola_vez(self):
        datos = self.animar(self.cuadro(), 'reel_animar')
        llave = cambio_video_ia._llave(self.dueno, datos['id'])
        estado_compartido.set(f'{llave}:procesando', 'otro', 60)
        antes = ConsumoTokenIA.objects.count()
        ocupado, _push = self.cron()
        self.assertEqual((ocupado['listos'], ocupado['en_curso']), (0, 1), ocupado)
        self.assertEqual(ConsumoTokenIA.objects.count(), antes)
        estado_compartido.delete(f'{llave}:procesando')
        self.sin_freno(datos['id'])
        listo = self.con(self.proveedor(), self.post, {'action': 'ia_video_estado', 'id': datos['id']}).json()
        self.assertEqual(listo['estado'], 'listo', listo)
        self.sin_freno(datos['id'])
        resumen, push = self.cron()
        self.assertEqual(resumen['listos'], 0)
        self.sin_freno(datos['id'])
        otra = self.con(self.proveedor(), cambio_video_ia.avanzar, self.dueno, datos['id'])
        self.assertEqual(otra, (estado_compartido.get(llave), False))
        self.assertEqual(ConsumoTokenIA.objects.count(), antes + 1)
        push.assert_not_called()
        self.assertFalse(Notificacion.objects.exists())
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'])
        self.assertEqual(borrador.datos['reel']['video'], listo['token'])
        self.assertIsNone(borrador.datos['reel']['tarea'])

    def test_si_la_pantalla_esta_mirando_el_cron_cierra_sin_avisar(self):
        datos = self.animar(self.cuadro())
        estado_compartido.set(f'{cambio_video_ia._llave(self.dueno, datos["id"])}:latido', 1, 30)
        resumen, push = self.cron()
        self.assertEqual((resumen['listos'], resumen['avisos']), (1, 0))
        push.assert_not_called()
        self.assertFalse(Notificacion.objects.exists())

    def test_la_espera_maxima_cierra_con_error_y_avisa(self):
        datos = self.animar(self.cuadro())
        tarde = time.time() + cambio_video_ia.ESPERA_MAX_SEG + 5
        antes = ConsumoTokenIA.objects.count()
        resumen, push = self.cron(('en_curso', ''), ahora=tarde)
        self.assertEqual((resumen['errores'], resumen['avisos']), (1, 1), resumen)
        self.assertEqual(ConsumoTokenIA.objects.count(), antes)
        aviso = Notificacion.objects.get(destinatario=self.dueno)
        self.assertEqual((aviso.titulo, aviso.cuerpo, aviso.tipo),
                         ('No se pudo generar tu video', cambio_video_ia.TEXTO_TARDO, 4))
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'])
        self.assertEqual(borrador.datos['aviso_generacion'], cambio_video_ia.TEXTO_TARDO)
        self.assertIsNone(borrador.datos['generar_video']['tarea'])
        self.assertIsNone(estado_compartido.get(cambio_video_ia._llave_en_curso(self.dueno)))
        self.assertEqual(estado_compartido.miembros(cambio_video_ia.LLAVE_PENDIENTES), [])
        push.assert_called_once()

    def test_sin_borrador_se_crea_uno_y_al_reabrir_se_retoma_la_tarea(self):
        datos = self.animar(self.cuadro(), 'reel_animar')
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'], usuario=self.dueno)
        self.assertEqual(borrador.datos['tipo'], 'reel')
        self.assertEqual(borrador.datos['reel'], {'tarea': {'id': datos['id'], 'segundos': datos['segundos']},
                                                  'modo': 'ia'})
        html = self.entrar(self.dueno).get(f'{CREAR}?borrador={borrador.pk}').content.decode()
        self.assertIn(datos['id'], html)
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')):
            sigue = self.post({'action': 'ia_video_estado', 'id': datos['id']}).json()
        self.assertEqual(sigue['estado'], 'generando')
        self.assertIn('transcurrido', sigue)
        cambio_video_ia._cerrar(self.dueno, estado_compartido.get(cambio_video_ia._llave(self.dueno, datos['id'])),
                                estado=cambio_video_ia.ERROR, motivo='x')
        segundo = self.animar(self.cuadro(), 'reel_animar', borrador=str(borrador.pk))
        self.assertEqual(segundo['borrador'], borrador.pk)
        self.assertEqual(BorradorCrearIA.objects.filter(usuario=self.dueno).count(), 1)

    def test_si_el_pedido_falla_no_queda_un_borrador_vacio(self):
        from agents_ai import generacion_video
        with mock.patch('agents_ai.generacion_video.crear_tarea', side_effect=generacion_video.ErrorVideo('conexion')):
            datos = self.post({'action': 'reel_animar', 'imagen_ia': self.cuadro(), 'segundos': '5'}).json()
        self.assertTrue(datos['error'])
        self.assertFalse(BorradorCrearIA.objects.exists())

    def test_una_pantalla_vieja_no_borra_el_clip_que_dejo_el_cron(self):
        cuadro = self.cuadro()
        datos = self.animar(cuadro)
        vieja = {'tipo': 'video', 'vista': 'crear', 'idea': 'café', 'imagenes': [],
                 'generar_video': {'cuadro': cuadro, 'tarea': {'id': datos['id'], 'segundos': 5}}}
        self.cron()
        token = BorradorCrearIA.objects.get(pk=datos['borrador']).datos['elegido']
        guardado = self.post({'action': 'guardar_borrador', 'borrador': datos['borrador'], 'datos': json.dumps(vieja),
                              'tokens': json.dumps([cuadro]), 'elegido': ''}).json()
        self.assertFalse(guardado['error'], guardado)
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'])
        self.assertEqual(borrador.datos['elegido'], token)
        self.assertIsNone(borrador.datos['generar_video']['tarea'])
        self.assertIn(token, {i['token'] for i in borrador.imagenes})

    def test_las_fotos_del_producto_y_la_musica_quedan_en_el_borrador(self):
        fotos = [self.subir(), self.subir((20, 40, 60))]
        ruta = default_storage.save(f'{musica_crear_ia.DIR_MUSICA}/{secrets.token_hex(8)}.m4a', ContentFile(b'm4a'))
        musica = musica_crear_ia._guardar(self.dueno, ruta, 'Mi canción', 30, 'subida')
        estado = {'tipo': 'video', 'vista': 'crear', 'idea': 'promo', 'imagenes': [],
                  'referencias': {'productos': {'ci': {'tokens': fotos, 'modo': 'tal_cual'}},
                                  'musicas': {'ci': {'si': True, 'modo': 'subir', 'token': musica,
                                                     'nombre': 'Mi canción', 'segundos': 30, 'origen': 'subir'}}}}
        guardado = self.post({'action': 'guardar_borrador', 'datos': json.dumps(estado),
                              'tokens': json.dumps(fotos)}).json()
        self.assertFalse(guardado['error'], guardado)
        cache.clear()
        self.assertEqual(musica_crear_ia.buscar(self.dueno, musica)['ruta'], ruta)
        self.assertIsNone(musica_crear_ia.buscar(self.supervisor, musica))
        cache.clear()
        borrador = funciones_borradores_ia.buscar(self.dueno, guardado['borrador'])
        reabierto = funciones_borradores_ia.para_reabrir(self.dueno, borrador)
        self.assertEqual({i['token'] for i in reabierto['imagenes']}, set(fotos))
        self.assertEqual(reabierto['musicas'][musica]['nombre'], 'Mi canción')
        self.assertTrue(reabierto['musicas'][musica]['url'].endswith('.m4a'))
        self.assertEqual(reabierto['datos']['referencias']['productos']['ci']['tokens'], fotos)
        self.assertEqual(self.entrar(self.dueno).get(f'{CREAR}?ia_imagen={fotos[0]}').status_code, 200)
        copia = funciones_borradores_ia.duplicar(self.dueno, borrador_id=borrador.pk)
        nuevos = copia.datos['referencias']['productos']['ci']['tokens']
        self.assertEqual(len(nuevos), 2)
        self.assertFalse(set(nuevos) & set(fotos))
        self.assertTrue(set(nuevos) <= {i['token'] for i in copia.imagenes})

    def test_el_cambio_de_video_en_una_pieza_reabierta_se_retoma(self):
        usuario = self.dueno
        cambio_video_ia.registrar(usuario, 'abc123', {'tarea': 't', 'clave': self.clave_video.pk,
                                                      'modelo': self.clave_video.modelo, 'duracion': 5}, pieza=41)
        self.assertEqual(cambio_video_ia.de_pieza(usuario, 41), {'id': 'abc123', 'segundos': 5})
        self.assertIsNone(cambio_video_ia.de_pieza(self.supervisor, 41))
        cambio = estado_compartido.get(cambio_video_ia._llave(usuario, 'abc123'))
        self.assertEqual(generaciones_ia_fondo.url_de(cambio), f'{CREAR}?pieza=41')
        cambio_video_ia._cerrar(usuario, cambio, estado=cambio_video_ia.ERROR, motivo='x')
        self.assertEqual(cambio_video_ia.estado(usuario, 'abc123')['estado'], cambio_video_ia.ERROR)
        self.assertIsNone(cambio_video_ia.de_pieza(usuario, 41))
