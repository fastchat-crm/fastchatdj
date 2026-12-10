from types import SimpleNamespace
"""Pruebas del lote Mis posts de «Generar con IA»: miniatura del arte al guardar el borrador, «Duplicar como nuevo»
(copia archivos y datos a rutas nuevas, sin IA y sin consumos) y costo de IA por post (`whatsapp/consumos_crear_ia.py`:
captura de consumos de la petición, validación, resumen, paso del borrador a la pieza y quién lo ve).

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_mis_posts_costo
"""
import json
import os
import shutil
from datetime import datetime, timedelta
from decimal import Decimal
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.test import TestCase, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from crm.models import ConsumoTokenIA  # noqa: E402
from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import consumos_crear_ia, crear_con_ia, funciones_borradores_ia, funciones_crear_ia  # noqa: E402
from whatsapp.models import BorradorCrearIA, PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (MEDIOS, jpeg, setUpModule as _preparar,  # noqa: E402
                                                  tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


@override_settings(MEDIA_ROOT=MEDIOS)
class MisPostsCostoTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def subir(self):
        foto = SimpleUploadedFile('foto.jpg', jpeg(), content_type='image/jpeg')
        datos = self.entrar(self.dueno).post(CREAR, {'action': 'arte_subir', 'tipo': 'publicacion', 'foto': foto}).json()
        self.assertFalse(datos['error'], datos)
        return datos['token']

    def guardar(self, tokens, borrador='', **datos):
        estado = {'tipo': 'publicacion', 'vista': 'arte', 'idea': 'Promo 2x1', 'hashtags': '#Promo',
                  'campos': {'titulo_arte': 'Servicios de exducere', 'subtitulo': 'Hecho aquí', 'boton': 'Reserva',
                             'precio': '', 'escena': 'oficina'},
                  'copy': 'Escríbenos', 'diseno': {'posicion': 'arriba'}, 'textos_red': {'instagram': 'Copy IG'}, **datos}
        return self.entrar(self.dueno).post(CREAR, {
            'action': 'guardar_borrador', 'borrador': borrador, 'datos': json.dumps(estado),
            'tokens': json.dumps(tokens), 'elegido': tokens[0] if tokens else ''}).json()

    def consumo(self, perfil='marca', **campos):
        valores = {'apikey': self.clave_plataforma, 'modelo': 'magnific-flux-2-pro', 'unidad': 'imagen',
                   'unidades': Decimal('2'), 'tokens_total': 2000, 'costo_usd': Decimal('0.08'),
                   'origen': 'contenido_imagen', 'perfil': self.perfil if perfil == 'marca' else perfil}
        valores.update(campos)
        return ConsumoTokenIA.objects.create(**valores)

    def test_la_miniatura_es_el_arte_con_sus_textos_y_solo_se_rehace_si_cambia(self):
        token = self.subir()
        with mock.patch.object(crear_con_ia, 'componer_arte', wraps=crear_con_ia.componer_arte) as componer:
            primero = self.guardar([token])['borrador']
            self.assertEqual(componer.call_count, 1)
            self.assertEqual(componer.call_args.args[2]['titulo'], 'Servicios de exducere')
            self.guardar([token], borrador=primero, copy='Otro copy')
            self.assertEqual(componer.call_count, 1)
            self.guardar([token], borrador=primero, campos={'titulo_arte': 'Otro título', 'escena': 'oficina'})
            self.assertEqual(componer.call_count, 2)
        borrador = BorradorCrearIA.objects.get(pk=primero)
        self.assertTrue(borrador.miniatura and default_storage.exists(borrador.miniatura.name))

    def test_sin_imagen_la_tarjeta_lleva_el_titulo(self):
        self.guardar([])
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertIn('<span class="ci-post-vacia-titulo">Servicios de exducere</span>', html)

    def test_la_captura_anota_solo_los_consumos_de_la_peticion(self):
        fuera = self.consumo()
        ficha = consumos_crear_ia.empezar()
        try:
            dentro = self.consumo()
        finally:
            consumos_crear_ia.terminar(ficha)
        self.consumo()
        self.assertEqual(consumos_crear_ia.ids(ficha), [dentro.pk])
        self.assertNotIn(fuera.pk, consumos_crear_ia.ids(ficha))

    def test_ia_textos_devuelve_sus_consumos(self):
        def proponer(*args, **kwargs):
            self.consumo(modelo='deepseek-v4.1-flash-1017', unidad='tokens', unidades=None, tokens_total=2400,
                         costo_usd=Decimal('0.002'), origen='contenido')
            return {'titulo_arte': 'Hola'}
        with mock.patch.object(crear_con_ia, 'proponer_piezas', side_effect=proponer):
            datos = self.entrar(self.dueno).post(CREAR, {'action': 'ia_textos', 'idea': 'Promo'}).json()
        self.assertEqual(datos['consumos'], list(ConsumoTokenIA.objects.values_list('pk', flat=True)))

    def test_consumos_validos_y_resumen(self):
        imagen = self.consumo()
        texto = self.consumo(modelo='deepseek-v4.1-flash-1017', unidad='tokens', unidades=None, tokens_total=2400,
                             costo_usd=Decimal('0.002'), origen='contenido')
        video = self.consumo(perfil=None, modelo='magnific-kling-v2-6-pro', unidad='segundo', unidades=Decimal('5'),
                             tokens_total=5000, costo_usd=Decimal('0.35'))
        ajeno = self.consumo(perfil=self.perfil_ajeno)
        viejo = self.consumo()
        ConsumoTokenIA.objects.filter(pk=viejo.pk).update(fecha=timezone.now() - timedelta(days=40))
        pedidos = json.dumps([imagen.pk, texto.pk, video.pk, ajeno.pk, viejo.pk, 'x', -3, imagen.pk])
        self.assertEqual(consumos_crear_ia.validos(self.dueno, pedidos), [imagen.pk, texto.pk, video.pk])
        resumen = consumos_crear_ia.resumen([imagen.pk, texto.pk, video.pk])
        self.assertEqual(resumen['total_texto'], '$0,43')
        self.assertEqual([l['texto'] for l in resumen['lineas']], [
            'Textos · deepseek-v4.1-flash-1017 · 2.400 tokens · $0,002',
            'Imágenes · magnific-flux-2-pro · 2 imágenes · $0,08',
            'Video · magnific-kling-v2-6-pro · 5 s · $0,35'])

    def test_el_borrador_guarda_sus_consumos_y_pasan_a_la_pieza(self):
        primero, segundo = self.consumo(), self.consumo(costo_usd=Decimal('0.04'), unidades=Decimal('1'))
        token = self.subir()
        borrador = self.guardar([token], consumos=[primero.pk, self.consumo(perfil=self.perfil_ajeno).pk])['borrador']
        self.guardar([token], borrador=borrador, consumos=[segundo.pk])
        guardado = BorradorCrearIA.objects.get(pk=borrador)
        self.assertEqual(guardado.datos['consumos'], [primero.pk, segundo.pk])
        pieza = PublicacionProgramada.objects.create(titulo='Servicios', texto='x', tipo='publicacion',
                                                     programada_para=timezone.now() + timedelta(days=1))
        tercero = self.consumo(costo_usd=Decimal('0.01'))
        funciones_crear_ia.guardar_consumos(self.dueno, pieza, {'borrador': str(borrador),
                                                                'consumos': json.dumps([tercero.pk])})
        pieza.refresh_from_db()
        self.assertEqual(pieza.datos_ia['consumos'], [primero.pk, segundo.pk, tercero.pk])
        tarjetas = funciones_crear_ia.vista_mis_posts(self.dueno, 'todos', True)['tarjetas']
        self.assertEqual([t['costo'] for t in tarjetas if t.get('borrador')], ['$0,12'])

    def test_duplicar_un_borrador_copia_todo_a_rutas_nuevas_sin_ia_y_sin_costo(self):
        token = self.subir()
        original = BorradorCrearIA.objects.get(pk=self.guardar([token], consumos=[self.consumo().pk])['borrador'])
        with mock.patch.object(crear_con_ia, 'generar_variantes') as variantes, \
                mock.patch.object(crear_con_ia, 'proponer_piezas') as textos:
            respuesta = self.entrar(self.dueno).post(CREAR, {'action': 'duplicar', 'borrador': original.pk}).json()[0]
        variantes.assert_not_called()
        textos.assert_not_called()
        nuevo = BorradorCrearIA.objects.exclude(pk=original.pk).get(usuario=self.dueno, status=True)
        self.assertEqual(respuesta['to'], f'{CREAR}?borrador={nuevo.pk}')
        self.assertEqual(nuevo.titulo, 'Servicios de exducere (copia)')
        self.assertEqual(nuevo.datos['consumos'], [])
        self.assertEqual((nuevo.datos['idea'], nuevo.datos['copy'], nuevo.datos['hashtags'], nuevo.datos['textos_red']),
                         ('Promo 2x1', 'Escríbenos', '#Promo', {'instagram': 'Copy IG'}))
        self.assertEqual((nuevo.datos['cuentas'], nuevo.datos['fecha']), ([], ''))
        self.assertEqual(nuevo.datos['diseno'], original.datos['diseno'])
        viejas = {i['ruta'] for i in original.imagenes}
        nuevas = {i['ruta'] for i in nuevo.imagenes}
        self.assertEqual(len(nuevas), 1)
        self.assertFalse(viejas & nuevas)
        self.assertNotEqual(nuevo.imagenes[0]['token'], original.imagenes[0]['token'])
        self.assertEqual(nuevo.datos['elegido'], nuevo.imagenes[0]['token'])
        self.assertTrue(nuevo.miniatura)
        with self.captureOnCommitCallbacks(execute=True):
            funciones_borradores_ia.eliminar(self.dueno, original)
        self.assertTrue(default_storage.exists(nuevo.imagenes[0]['ruta']))
        self.assertEqual(consumos_crear_ia.resumen(nuevo.datos['consumos'])['total_texto'], '$0,00')

    def test_duplicar_una_pieza_usa_su_imagen_base_y_sus_textos(self):
        base = crear_con_ia.guardar_base_de_pieza(jpeg())
        pieza = PublicacionProgramada.objects.create(
            titulo='Hosting 2x1', texto='x', tipo='publicacion', generado_con_ia=True,
            programada_para=timezone.now() + timedelta(days=1),
            datos_ia={'arte': {'base': base, 'titulo_arte': 'Hosting 2x1', 'boton': 'Contrata', 'diseno': {'posicion': 'abajo'}},
                      'crear': {'idea': 'Promo hosting', 'copy': 'Copy', 'hashtags': '#Hosting', 'textos_red': {}},
                      'consumos': [self.consumo().pk]})
        with mock.patch('whatsapp.planificador.buscar', return_value=pieza):
            funciones_borradores_ia.duplicar(self.dueno, pieza_id=str(pieza.pk))
        nuevo = BorradorCrearIA.objects.get(usuario=self.dueno, status=True)
        self.assertEqual(nuevo.titulo, 'Hosting 2x1 (copia)')
        self.assertEqual((nuevo.datos['idea'], nuevo.datos['hashtags'], nuevo.datos['campos']['titulo_arte']),
                         ('Promo hosting', '#Hosting', 'Hosting 2x1'))
        self.assertEqual(nuevo.datos['diseno'], {'posicion': 'abajo'})
        self.assertEqual(nuevo.datos['consumos'], [])
        self.assertNotEqual(nuevo.imagenes[0]['ruta'], base)
        self.assertTrue(default_storage.exists(nuevo.imagenes[0]['ruta']))
        with mock.patch('whatsapp.planificador.buscar', return_value=None):
            with self.assertRaisesMessage(ValueError, funciones_borradores_ia.TEXTO_SIN_ORIGEN):
                funciones_borradores_ia.duplicar(self.dueno, pieza_id='999')

    def test_el_costo_solo_lo_ve_el_superusuario(self):
        self.assertFalse(consumos_crear_ia.puede_ver(self.dueno))
        self.assertFalse(consumos_crear_ia.puede_ver(self.supervisor))
        self.assertFalse(consumos_crear_ia.puede_ver(self.asesor))
        self.assertTrue(consumos_crear_ia.puede_ver(SimpleNamespace(is_superuser=True)))
        self.guardar([self.subir()], consumos=[self.consumo().pk])
        self.assertNotIn('IA: $0,08', self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode())
        tarjetas = funciones_crear_ia.vista_mis_posts(self.dueno, 'todos', False)['tarjetas']
        self.assertTrue(all('costo' not in t for t in tarjetas))


class FechaDelDiaTest(TestCase):
    def test_el_dia_del_calendario_queda_a_las_nueve_y_hoy_o_pasado_dejan_ahora_mas_cinco(self):
        inicial = datetime(2026, 12, 10, 15, 51)
        self.assertEqual(funciones_crear_ia.fecha_del_dia('2026-12-12', inicial), datetime(2026, 12, 12, 9, 0))
        self.assertEqual(funciones_crear_ia.fecha_del_dia('2026-12-10', inicial), inicial)
        self.assertEqual(funciones_crear_ia.fecha_del_dia('2026-12-01', inicial), inicial)
        self.assertEqual(funciones_crear_ia.fecha_del_dia('raro', inicial), inicial)
        self.assertEqual(funciones_crear_ia.fecha_del_dia('', inicial), inicial)


class MiniaturaTest(TestCase):
    def test_carrusel_usa_su_primera_imagen_y_reel_sin_imagen_usa_su_video(self):
        archivo = lambda url: SimpleNamespace(url=url)
        carrusel = SimpleNamespace(imagen=None, pk=1, tipo='carrusel',
                                   medios_activos=[SimpleNamespace(imagen=archivo('/media/1.jpg'))])
        self.assertEqual(funciones_crear_ia._miniatura(carrusel), '/media/1.jpg')
        reel = SimpleNamespace(imagen=None, pk=2, tipo='reel', medios_activos=[], video_subido=archivo('/media/r.mp4'),
                               video=None)
        self.assertEqual(funciones_crear_ia._miniatura(reel), '')
        self.assertEqual(funciones_crear_ia._video(reel), '/media/r.mp4')
