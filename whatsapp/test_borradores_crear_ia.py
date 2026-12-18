"""Pruebas de los borradores automáticos de «Crear con IA» (`whatsapp/funciones_borradores_ia.py`): guardar pasa las
imágenes a disco, un token vencido se recupera del borrador, reabrir con `?borrador=`, Mis posts › Borradores, eliminar,
enlazar al enviar, limpieza de vencidos, solo el dueño y que sin la tabla nada se rompa. Sin IA: las imágenes son fotos
subidas con `arte_subir`.

Necesitan la migración del modelo `BorradorCrearIA` (la base de prueba se arma con las migraciones).

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_borradores_crear_ia
"""
import json
import os
import shutil
from datetime import timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.files.storage import default_storage  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import ProgrammingError  # noqa: E402
from django.test import override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from crm.test_equipos_marca import Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia, estado_compartido, funciones_borradores_ia  # noqa: E402
from whatsapp.models import BorradorCrearIA, DestinoPublicacion, PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (MEDIOS, jpeg, setUpModule as _preparar,  # noqa: E402
                                                  tearDownModule as _limpiar)

CREAR = '/publicaciones/generar-con-ia/'


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


class SinTabla:
    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args):
        return self

    def select_related(self, *args):
        return self

    def __getitem__(self, indice):
        return self

    def __iter__(self):
        raise ProgrammingError('relation "whatsapp_borradorcrearia" does not exist')

    def count(self):
        raise ProgrammingError('relation "whatsapp_borradorcrearia" does not exist')


@override_settings(MEDIA_ROOT=MEDIOS)
class BorradoresCrearIATest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def subir(self, usuario=None):
        cliente = self.entrar(usuario or self.dueno)
        foto = SimpleUploadedFile('foto.jpg', jpeg(), content_type='image/jpeg')
        datos = cliente.post(CREAR, {'action': 'arte_subir', 'tipo': 'publicacion', 'foto': foto}).json()
        self.assertFalse(datos['error'], datos)
        return datos['token']

    def guardar(self, tokens, borrador='', usuario=None, elegido=None, **datos):
        estado = {'tipo': 'publicacion', 'vista': 'arte', 'idea': 'Promo 2x1',
                  'campos': {'titulo_arte': 'Servicios de exducere', 'subtitulo': '', 'boton': 'Reserva', 'precio': '',
                             'escena': 'oficina'}, 'copy': 'Escríbenos', 'diseno': {'posicion': 'arriba'}, **datos}
        return self.entrar(usuario or self.dueno).post(CREAR, {
            'action': 'guardar_borrador', 'borrador': borrador, 'datos': json.dumps(estado),
            'tokens': json.dumps(tokens), 'elegido': tokens[0] if elegido is None and tokens else (elegido or '')})

    def test_guardar_crea_el_borrador_y_pasa_las_imagenes_a_disco(self):
        token = self.subir()
        datos = self.guardar([token]).json()
        self.assertFalse(datos['error'], datos)
        borrador = BorradorCrearIA.objects.get(pk=datos['borrador'])
        self.assertEqual((borrador.usuario, borrador.titulo, borrador.tipo), (self.dueno, 'Servicios de exducere', 'publicacion'))
        self.assertEqual(borrador.datos['elegido'], token)
        self.assertEqual([i['token'] for i in borrador.imagenes], [token])
        ruta = borrador.imagenes[0]['ruta']
        self.assertTrue(ruta.startswith(f'crear_ia/u{self.dueno.pk}/'))
        self.assertTrue(default_storage.exists(ruta))
        self.assertTrue(borrador.miniatura)

    def test_un_segundo_guardado_actualiza_el_mismo_borrador_sin_duplicar(self):
        token = self.subir()
        primero = self.guardar([token]).json()['borrador']
        segundo = self.guardar([token], borrador=primero, copy='Otro copy').json()
        self.assertEqual(segundo['borrador'], primero)
        self.assertEqual(BorradorCrearIA.objects.filter(usuario=self.dueno, status=True).count(), 1)
        self.assertEqual(BorradorCrearIA.objects.get(pk=primero).datos['copy'], 'Otro copy')

    def test_un_token_vencido_se_recupera_del_borrador(self):
        token = self.subir()
        self.guardar([token])
        crear_con_ia.olvidar_imagen(self.dueno, token)
        self.assertIsNone(estado_compartido.get(crear_con_ia._clave_variante(self.dueno, token)))
        self.assertTrue(crear_con_ia.imagen_pendiente(self.dueno, token))
        respuesta = self.entrar(self.dueno).get(CREAR, {'ia_imagen': token})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'image/jpeg')
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.supervisor, token))

    def test_reabrir_con_borrador_devuelve_el_estado_y_las_imagenes(self):
        token = self.subir()
        borrador = self.guardar([token]).json()['borrador']
        crear_con_ia.olvidar_imagen(self.dueno, token)
        html = self.entrar(self.dueno).get(CREAR, {'borrador': borrador}).content.decode()
        self.assertIn('data-ci-borrador="', html)
        self.assertIn(token, html)
        self.assertIn('Servicios de exducere', html)
        self.assertIsNotNone(estado_compartido.get(crear_con_ia._clave_variante(self.dueno, token)))

    def test_el_sello_de_la_copia_local_vuelve_al_reabrir_y_la_pantalla_trae_el_respaldo(self):
        token = self.subir()
        borrador = self.guardar([token], sello_local=1797600000123).json()['borrador']
        self.assertEqual(BorradorCrearIA.objects.get(pk=borrador).datos['sello_local'], 1797600000123)
        html = self.entrar(self.dueno).get(CREAR, {'borrador': borrador}).content.decode()
        self.assertIn('&quot;sello_local&quot;: 1797600000123', html)
        self.assertIn(f'data-ci-usuario="{self.dueno.pk}"', html)
        self.assertIn('data-ci-respaldo hidden', html)
        respaldo = html.index('/static/js/whatsapp/crear_ia_respaldo.js?v')
        for despues in ('crear_con_ia.js?v', 'crear_con_ia_tipos.js?v', 'crear_ia_editar.js?v'):
            self.assertLess(respaldo, html.index('/static/js/whatsapp/' + despues))

    def test_solo_el_dueno_ve_y_cambia_su_borrador(self):
        token = self.subir()
        borrador = self.guardar([token]).json()['borrador']
        html = self.entrar(self.ajeno).get(CREAR, {'borrador': borrador}).content.decode()
        self.assertNotIn(token, html)
        respuesta = self.guardar([], borrador=borrador, usuario=self.ajeno).json()
        self.assertTrue(respuesta[0]['error'])
        respuesta = self.entrar(self.ajeno).post(CREAR, {'action': 'eliminar_borrador', 'borrador': borrador}).json()
        self.assertTrue(respuesta[0]['error'])
        self.assertTrue(BorradorCrearIA.objects.get(pk=borrador).status)
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.ajeno, token))

    def test_mis_posts_lista_los_borradores_y_eliminar_borra_archivos(self):
        token = self.subir()
        borrador = BorradorCrearIA.objects.get(pk=self.guardar([token]).json()['borrador'])
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertIn('Borradores', html)
        self.assertIn(f'?borrador={borrador.pk}', html)
        rutas = [borrador.imagenes[0]['ruta'], borrador.miniatura.name]
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.entrar(self.dueno).post(CREAR, {'action': 'eliminar_borrador', 'borrador': borrador.pk}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        borrador.refresh_from_db()
        self.assertFalse(borrador.status)
        for ruta in rutas:
            self.assertFalse(default_storage.exists(ruta), ruta)
        self.assertNotIn(f'?borrador={borrador.pk}', self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode())

    def test_la_imagen_de_cada_post_se_abre_con_fancybox_a_tamano_completo(self):
        import io
        from unittest import mock

        from PIL import Image

        from whatsapp import funciones_crear_ia
        borrador = BorradorCrearIA.objects.get(pk=self.guardar([self.subir()]).json()['borrador'])
        pieza = self.pieza_ia('publicada', 'Pieza con imagen')
        pieza.imagen.save('arte.jpg', SimpleUploadedFile('arte.jpg', jpeg(), content_type='image/jpeg'))
        html = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'}).content.decode()
        self.assertIn(f'href="{CREAR}?borrador_arte={borrador.pk}" data-fancybox="ci-post-b{borrador.pk}"', html)
        self.assertIn(f'href="{pieza.imagen.url}" data-fancybox="ci-post-p{pieza.pk}"', html)
        self.assertIn('data-caption="Pieza con imagen"', html)
        self.assertIn(f'href="{CREAR}?borrador={borrador.pk}"', html)
        completo = self.entrar(self.dueno).get(CREAR, {'borrador_arte': borrador.pk})
        self.assertEqual(completo['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(io.BytesIO(completo.content)).size, (1080, 1350))
        self.assertEqual(self.entrar(self.ajeno).get(CREAR, {'borrador_arte': borrador.pk}).status_code, 404)
        medios = [mock.Mock(imagen=mock.Mock(url=f'/media/c{i}.jpg')) for i in range(3)]
        carrusel = mock.Mock(tipo='carrusel')
        with mock.patch.object(funciones_crear_ia.planificador, 'medios_de', return_value=medios):
            galeria = funciones_crear_ia._galeria(carrusel, '/media/c0.jpg', '')
        self.assertEqual([g['url'] for g in galeria], ['/media/c0.jpg', '/media/c1.jpg', '/media/c2.jpg'])
        self.assertEqual(funciones_crear_ia._galeria(mock.Mock(tipo='reel'), '', '/media/v.mp4'),
                         [{'url': '/media/v.mp4', 'video': True}])

    def test_quitar_una_imagen_de_la_pantalla_la_borra_del_disco(self):
        uno, dos = self.subir(), self.subir()
        borrador = BorradorCrearIA.objects.get(pk=self.guardar([uno, dos]).json()['borrador'])
        ruta_dos = next(i['ruta'] for i in borrador.imagenes if i['token'] == dos)
        with self.captureOnCommitCallbacks(execute=True):
            self.guardar([uno], borrador=borrador.pk)
        borrador.refresh_from_db()
        self.assertEqual([i['token'] for i in borrador.imagenes], [uno])
        self.assertFalse(default_storage.exists(ruta_dos))

    def test_enviar_enlaza_el_borrador_a_la_pieza_y_sale_de_la_lista(self):
        token = self.subir()
        borrador = BorradorCrearIA.objects.get(pk=self.guardar([token]).json()['borrador'])
        pieza = PublicacionProgramada.objects.create(titulo='Servicios', texto='x', tipo='publicacion',
                                                     programada_para=timezone.now() + timedelta(days=1))
        ruta = borrador.imagenes[0]['ruta']
        with self.captureOnCommitCallbacks(execute=True):
            funciones_borradores_ia.enlazar_pieza(self.dueno, borrador.pk, pieza)
        borrador.refresh_from_db()
        self.assertEqual(borrador.pieza, pieza)
        self.assertFalse(default_storage.exists(ruta))
        self.assertEqual(funciones_borradores_ia.lista(self.dueno), [])
        self.assertIsNone(funciones_borradores_ia.enlazar_pieza(self.ajeno, borrador.pk, pieza))

    def test_limpieza_da_de_baja_solo_los_vencidos(self):
        viejo = BorradorCrearIA.objects.get(pk=self.guardar([self.subir()]).json()['borrador'])
        nuevo = BorradorCrearIA.objects.get(pk=self.guardar([self.subir()]).json()['borrador'])
        BorradorCrearIA.objects.filter(pk=viejo.pk).update(fecha_actividad=timezone.now() - timedelta(days=31))
        ruta = viejo.imagenes[0]['ruta']
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(funciones_borradores_ia.limpiar_vencidos(), 1)
        viejo.refresh_from_db()
        nuevo.refresh_from_db()
        self.assertFalse(viejo.status)
        self.assertTrue(nuevo.status)
        self.assertFalse(default_storage.exists(ruta))

    def test_datos_raros_no_rompen_y_lo_grande_se_rechaza(self):
        respuesta = self.entrar(self.dueno).post(CREAR, {'action': 'guardar_borrador', 'datos': '[1,2]',
                                                         'tokens': '"basura"', 'elegido': '../x'}).json()
        self.assertFalse(respuesta['error'], respuesta)
        borrador = BorradorCrearIA.objects.get(pk=respuesta['borrador'])
        self.assertEqual(borrador.imagenes, [])
        self.assertEqual(borrador.datos['vista'], 'crear')
        respuesta = self.entrar(self.dueno).post(CREAR, {'action': 'guardar_borrador',
                                                         'datos': json.dumps({'idea': 'x' * 70000})}).json()
        self.assertTrue(respuesta[0]['error'])
        self.assertEqual(respuesta[0]['message'], funciones_borradores_ia.TEXTO_GRANDE)

    def pieza_ia(self, estado, titulo):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto='x', tipo='publicacion', estado=estado,
                                                     generado_con_ia=True, usuario_creacion=self.dueno,
                                                     programada_para=timezone.now() + timedelta(days=2))
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        return pieza

    def test_mis_posts_tiene_filtros_por_estado_y_accion_segun_el_estado(self):
        self.guardar([self.subir()])
        self.pieza_ia('borrador', 'Pieza por aprobar')
        self.pieza_ia('programada', 'Pieza programada')
        publicada = self.pieza_ia('publicada', 'Pieza publicada')
        self.pieza_ia('error', 'Pieza con error')
        cliente = self.entrar(self.dueno)
        html = cliente.get(CREAR, {'vista': 'posts'}).content.decode()
        for nombre, total in (('Todos', 5), ('Borradores', 1), ('Por aprobar', 1), ('Programados', 1), ('Publicados', 1),
                              ('Con error', 1)):
            self.assertRegex(html, rf'{nombre} <span class="ci-filtro-total">{total}</span>')
        for etiqueta in ('Borrador', 'Por aprobar', 'Programada', 'Publicada', 'Con error'):
            self.assertIn(f'>{etiqueta}</span>', html)
        self.assertIn('Continuar', html)
        self.assertIn('Ver en el Planificador', html)
        self.assertIn(f'pieza={publicada.pk}', html)
        filtrado = cliente.get(CREAR, {'vista': 'posts', 'filtro': 'borradores'}).content.decode()
        self.assertIn('Servicios de exducere', filtrado)
        self.assertNotIn('Pieza publicada', filtrado)
        self.assertIn('aria-current="page">Borradores', filtrado)
        publicados = cliente.get(CREAR, {'vista': 'posts', 'filtro': 'publicados'}).content.decode()
        self.assertIn('Pieza publicada', publicados)
        self.assertNotIn('Pieza programada', publicados)
        self.assertNotIn('Continuar</a>', publicados)
        raro = cliente.get(CREAR, {'vista': 'posts', 'filtro': '<script>'}).content.decode()
        self.assertIn('aria-current="page">Todos', raro)

    def test_sin_la_tabla_las_lecturas_devuelven_vacio(self):
        with mock.patch.object(funciones_borradores_ia, '_activos', return_value=SinTabla()), \
                self.assertLogs('whatsapp.funciones_borradores_ia', level='WARNING'):
            self.assertEqual(funciones_borradores_ia.lista(self.dueno), [])
            self.assertIsNone(funciones_borradores_ia.buscar(self.dueno, 1))
            self.assertIsNone(funciones_borradores_ia.imagen_guardada(self.dueno, 'a' * 24))
            respuesta = self.entrar(self.dueno).get(CREAR, {'vista': 'posts'})
        self.assertEqual(respuesta.status_code, 200)
