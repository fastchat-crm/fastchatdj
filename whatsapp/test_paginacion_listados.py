"""Paginación de los listados con muchas filas: Publicaciones (`/publicaciones/todas/` y sus segmentos), Comentarios
(`/comentarios/todas/`) y Respuestas automáticas, con cientos de filas en SQLite en memoria, Redis falso y las redes
simuladas (ninguna llamada a Meta). Cuenta las consultas por página y comprueba página 1, 2 y fuera de rango:

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_paginacion_listados
"""
import json
import re
import sys
import time
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qsl

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from whatsapp import estado_compartido
from whatsapp import publicaciones_unificadas as pub
from whatsapp.test_cuentas_oauth import base_en_memoria
from whatsapp.test_historial_publicaciones import RedisFalso

CUANTAS = 260


def medir(cliente, url):
    with CaptureQueriesContext(connection) as consultas:
        inicio = time.perf_counter()
        respuesta = cliente.get(url)
        duracion = time.perf_counter() - inicio
    return respuesta, len(consultas.captured_queries), duracion


def informar(pantalla, consultas1, t1, consultas2, t2):
    sys.stderr.write(f'\n{pantalla}: {CUANTAS} filas, página 1 {consultas1} consultas {t1 * 1000:.0f} ms, '
                     f'página 2 {consultas2} consultas {t2 * 1000:.0f} ms\n')


class Base(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        from autenticacion.models import Usuario
        from whatsapp.models import ComentarioSocial, MetricaPublicacionDia, PublicacionImportada, SesionWhatsApp
        cls.dueno = Usuario.objects.create_superuser(username='dueno', password='x', email='d@d.invalid')
        cls.ig = SesionWhatsApp.objects.create(nombre='Instagram prueba', numero='ig', session_id='ig-s', usuario=cls.dueno,
                                               proveedor='instagram', estado='conectado')
        cls.fb = SesionWhatsApp.objects.create(nombre='Facebook prueba', numero='fb', session_id='fb-s', usuario=cls.dueno,
                                               proveedor='messenger', estado='conectado')
        ahora = timezone.now()
        publicaciones, metricas, comentarios = [], [], []
        for n in range(CUANTAS):
            sesion, red, tipo = (cls.ig, 'instagram', 'feed:image') if n % 2 else (cls.fb, 'facebook', 'publicacion')
            pid = f'{red}-{n}'
            publicaciones.append(PublicacionImportada(
                sesion=sesion, red=red, publicacion_id=pid, tipo=tipo, publicada_en=ahora - timedelta(hours=n * 5),
                texto=f'Publicación {n}', enlace=f'https://www.instagram.com/p/{n}/',
                miniatura=f'https://cdn.invalid/{n}.jpg', me_gusta=n, comentarios=n % 7, compartidos=n % 3))
            for dias in (0, 1, 2):
                metricas.append(MetricaPublicacionDia(sesion=sesion, red=red, publicacion_id=pid,
                                                      fecha=(ahora - timedelta(days=dias)).date(), me_gusta=n, vistas=n * 10))
            for k in range(2):
                comentarios.append(ComentarioSocial(
                    sesion=sesion, canal=red, comment_id=f'c-{n}-{k}', media_id=pid, autor_username=f'autor{k}',
                    texto=f'Comentario {k}', fecha_comentario=ahora - timedelta(hours=n), estado='nuevo' if k else 'respondido'))
        PublicacionImportada.objects.bulk_create(publicaciones)
        MetricaPublicacionDia.objects.bulk_create(metricas)
        ComentarioSocial.objects.bulk_create(comentarios)

    def setUp(self):
        mock.patch.object(estado_compartido, '_conexion', return_value=RedisFalso()).start()
        en_vivo = lambda cuentas, actualizar=False, plazo=None: {c.pk: {'publicaciones': [], 'en': time.time()} for c in cuentas}
        mock.patch.object(pub, 'publicaciones_en_vivo', side_effect=en_vivo).start()
        self.addCleanup(mock.patch.stopall)
        self.client.force_login(self.dueno)


class PublicacionesTodas(Base):
    def test_pagina_uno_dos_y_fuera_de_rango(self):
        r1, consultas1, t1 = medir(self.client, '/publicaciones/todas/')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.context['paging']['total'], CUANTAS)
        self.assertEqual(len(r1.context['publicaciones']), pub.POR_PAGINA)
        r2, consultas2, t2 = medir(self.client, '/publicaciones/todas/?page=2')
        self.assertEqual(r2.context['page'].number, 2)
        self.assertNotEqual(r1.context['publicaciones'][0]['id'], r2.context['publicaciones'][0]['id'])
        r9, _, _ = medir(self.client, '/publicaciones/todas/?page=999')
        self.assertEqual(r9.context['page'].number, r9.context['paging']['num_pages'])
        informar('publicaciones/todas', consultas1, t1, consultas2, t2)
        self.assertLess(consultas2, 40)


    def test_segmentos_y_filtro_de_nuevos(self):
        from whatsapp.models import PublicacionImportada
        PublicacionImportada.objects.filter(publicacion_id__in=['instagram-1', 'instagram-3']).update(tipo='reels:video')
        r = self.client.get('/publicaciones/todas/reels/')
        self.assertEqual(r.context['paging']['total'], 2)
        self.assertEqual({p['id'] for p in r.context['publicaciones']}, {'instagram-1', 'instagram-3'})
        todas = self.client.get('/publicaciones/todas/')
        self.assertEqual(todas.context['paging']['total'], CUANTAS - 2)
        nuevos = self.client.get('/publicaciones/todas/?comentarios=nuevos&page=2')
        self.assertEqual(nuevos.context['paging']['total'], CUANTAS - 2)
        self.assertTrue(all(p['comentarios_nuevos'] for p in nuevos.context['publicaciones']))

    def test_orden_por_cifra_pagina_en_memoria(self):
        r = self.client.get('/publicaciones/todas/?orden=reacciones&page=2')
        self.assertEqual(r.context['page'].number, 2)
        reacciones = [p['reacciones'] for p in r.context['publicaciones']]
        self.assertEqual(reacciones, sorted(reacciones, reverse=True))
        self.assertEqual(reacciones[0], CUANTAS - 1 - pub.POR_PAGINA)

    def test_historias_y_dos_paginadores(self):
        r = self.client.get('/publicaciones/todas/historias/')
        self.assertEqual(r.status_code, 200)
        html = self.client.get('/publicaciones/todas/?page=2').content.decode()
        self.assertEqual(html.count('class="dataTables_paginate"'), 2)
        self.assertIn('?page=3', html)
        self.assertNotIn('paginacion_botones', html)

    def test_imagen_vencida_del_cdn_no_se_pinta(self):
        vencida = 'https://scontent.cdninstagram.com/v/a.jpg?stp=x&oe=5F000000&_nc=1'
        vigente = 'https://scontent.cdninstagram.com/v/a.jpg?oe=7FFFFFFF'
        self.assertEqual(pub.imagen_vigente(vencida), '')
        self.assertEqual(pub.imagen_vigente(vigente), vigente)
        self.assertEqual(pub.imagen_vigente('https://cdn.invalid/1.jpg'), 'https://cdn.invalid/1.jpg')
        html = self.client.get('/publicaciones/todas/').content.decode()
        self.assertIn('data-pub-imagen', html)
        self.assertIn('pub-fila-sin-imagen', html)


class ComentariosTodas(Base):
    def test_pagina_uno_dos_y_fuera_de_rango(self):
        r1, consultas1, t1 = medir(self.client, '/comentarios/todas/')
        self.assertEqual(r1.status_code, 200)
        total = r1.context['paging']['total']
        self.assertEqual(total, CUANTAS * 2)
        r2, consultas2, t2 = medir(self.client, '/comentarios/todas/?page=2')
        self.assertEqual(r2.context['page'].number, 2)
        self.assertNotEqual(r1.context['filas'][0], r2.context['filas'][0])
        r9 = self.client.get('/comentarios/todas/?page=999')
        self.assertEqual(r9.context['page'].number, r9.context['paging']['num_pages'])
        self.assertEqual(r2.content.decode().count('class="dataTables_paginate"'), 2)
        informar('comentarios/todas', consultas1, t1, consultas2, t2)
        self.assertLess(consultas2, 40)


class ContactosConCuentaPausada(Base):
    def test_unificados_muestran_la_pausada_como_historial_y_paginan(self):
        from whatsapp.models import Contacto, SesionWhatsApp
        pausada = SesionWhatsApp.objects.create(nombre='WhatsApp pausado', numero='593', session_id='wa-p', usuario=self.dueno,
                                                proveedor='meta', estado='conectado', activo=False)
        Contacto.objects.bulk_create([Contacto(sesion=pausada, contacto_nombre=f'Cliente {n:03d}', contacto_numero=f'59399{n:07d}',
                                               from_number=f'59399{n:07d}') for n in range(50)])
        r1 = self.client.get('/contactos/whatsapp/')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.context['paging']['total'], 50)
        self.assertTrue(all(f['pausada'] for f in r1.context['filas']))
        html = r1.content.decode()
        self.assertIn('Cuenta pausada', html)
        self.assertIn('WhatsApp pausado (pausada)', html)
        self.assertEqual(html.count('class="dataTables_paginate"'), 2)
        r2 = self.client.get('/contactos/whatsapp/?page=2')
        self.assertNotEqual(r1.context['filas'][0]['id'], r2.context['filas'][0]['id'])
        r9 = self.client.get('/contactos/whatsapp/?page=99')
        self.assertEqual(r9.context['page'].number, r9.context['paging']['num_pages'])

    def test_por_red_deshabilita_acciones_de_la_pausada(self):
        from whatsapp.models import Contacto, SesionWhatsApp
        from whatsapp.permisos_sesion import contactos_visibles
        pausada = SesionWhatsApp.objects.create(nombre='WhatsApp pausado', numero='593', session_id='wa-p2', usuario=self.dueno,
                                                proveedor='meta', estado='conectado', activo=False)
        contacto = Contacto.objects.create(sesion=pausada, contacto_nombre='Ana', contacto_numero='593990000001')
        r = self.client.get('/whatsapp/contacto/')
        self.assertEqual(r.status_code, 200)
        self.assertIn(contacto, list(r.context['listado']))
        self.assertIn('La cuenta está pausada: solo historial', r.content.decode())
        self.assertNotIn(contacto, list(contactos_visibles(self.dueno)))


class RespuestasAutomaticas(Base):
    def test_reglas_por_pestana_paginadas_en_el_servidor(self):
        from whatsapp.models import ReglaComentario
        from whatsapp.view_respuestas_automaticas import POR_PAGINA_REGLAS
        ReglaComentario.objects.bulk_create([ReglaComentario(sesion=self.ig, canal='instagram', nombre=f'Regla {n:02d}',
                                                             keywords=f'precio{n}', mensaje_dm='Hola', orden=n)
                                             for n in range(45)])
        r1, consultas1, t1 = medir(self.client, '/respuestas-automaticas/')
        self.assertEqual(r1.status_code, 200)
        comentarios = r1.context['tipos'][0]
        self.assertEqual((comentarios['total'], len(comentarios['reglas'])), (45, POR_PAGINA_REGLAS))
        self.assertEqual(comentarios['reglas'][0].nombre, 'Regla 00')
        self.assertTrue(hasattr(comentarios['reglas'][0], 'total_clics'))
        r2, consultas2, t2 = medir(self.client, '/respuestas-automaticas/?pestana=comentarios&pagina_comentarios=2')
        self.assertEqual(r2.context['tipos'][0]['reglas'][0].nombre, f'Regla {POR_PAGINA_REGLAS:02d}')
        self.assertTrue(r2.context['tipos'][0]['activa'])
        html = r2.content.decode()
        self.assertIn('pagina_comentarios=3', html)
        self.assertIn('pestana=comentarios', html)
        r9 = self.client.get('/respuestas-automaticas/?pagina_comentarios=99')
        self.assertEqual(len(r9.context['tipos'][0]['reglas']), 45 - 2 * POR_PAGINA_REGLAS)
        facebook = self.client.get('/respuestas-automaticas/?red=facebook')
        self.assertEqual(facebook.context['tipos'][0]['total'], 0)
        self.assertIn('Nada en esta red todavía.', facebook.content.decode())
        informar('respuestas-automaticas (45 reglas)', consultas1, t1, consultas2, t2)


class MisPosts(Base):
    def test_borradores_primero_y_piezas_paginadas_con_filtro(self):
        from whatsapp import funciones_crear_ia as fci
        from whatsapp.models import BorradorCrearIA, DestinoPublicacion, PublicacionProgramada
        ahora = timezone.now()
        for n in range(5):
            BorradorCrearIA.objects.create(usuario=self.dueno, titulo=f'Borrador {n}', fecha_actividad=ahora - timedelta(minutes=n))
        for n in range(30):
            pieza = PublicacionProgramada.objects.create(titulo=f'Pieza {n:02d}', texto='x', tipo='publicacion', generado_con_ia=True,
                                                         estado='borrador' if n % 3 else 'publicada',
                                                         programada_para=ahora + timedelta(days=1))
            DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.ig, red='instagram')
        por = fci.LIMITE_MIS_POSTS
        primera = fci.vista_mis_posts(self.dueno, 'todos', True, 1)
        self.assertEqual(primera['total'], 35)
        self.assertEqual(len(primera['tarjetas']), por)
        self.assertEqual([t['titulo'] for t in primera['tarjetas'][:5]], [f'Borrador {n}' for n in range(4, -1, -1)])
        self.assertTrue(all('costo' in t for t in primera['tarjetas']))
        segunda = fci.vista_mis_posts(self.dueno, 'todos', False, 2)
        self.assertEqual(len(segunda['tarjetas']), 35 - por)
        vistas = {t['titulo'] for t in primera['tarjetas']} | {t['titulo'] for t in segunda['tarjetas']}
        self.assertEqual(len(vistas), 35)
        fuera = fci.vista_mis_posts(self.dueno, 'todos', False, 99)
        self.assertEqual(fuera['paginacion']['page'].number, 2)
        revisar = fci.vista_mis_posts(self.dueno, 'revisar', False, 1)
        self.assertEqual({f['clave']: f['total'] for f in revisar['filtros']}['revisar'], 20)
        self.assertTrue(all(t['filtro'] == 'revisar' for t in revisar['tarjetas']))
        self.assertEqual(revisar['paginacion']['url_vars'], '&vista=posts&filtro=revisar')
        self.assertEqual(len(fci.vista_mis_posts(self.dueno, 'borradores', False, 1)['tarjetas']), 5)


class ListaDeChats(Base):
    def pedir(self, consulta):
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        from whatsapp.view_conversaciones import conversacionesSinGuardia
        peticion = RequestFactory().get('/conversaciones/whatsapp/', consulta, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        sesion = SessionStore()
        sesion.create()
        peticion.user, peticion.session = self.dueno, sesion
        respuesta = conversacionesSinGuardia(peticion)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)['html']

    def test_cargar_mas_de_a_un_tramo(self):
        from whatsapp.bandeja import CONVERSACIONES_POR_TRAMO
        from whatsapp.models import Contacto, ConversacionWhatsApp, SesionWhatsApp
        wa = SesionWhatsApp.objects.create(nombre='WhatsApp', numero='593000', session_id='wa-s', usuario=self.dueno,
                                           proveedor='baileys', estado='conectado')
        ahora = timezone.now()
        for n in range(CONVERSACIONES_POR_TRAMO + 10):
            contacto = Contacto.objects.create(sesion=wa, contacto_nombre=f'Cliente {n}', contacto_numero=f'5939{n:08d}',
                                               from_number=f'5939{n:08d}', fecha_ultimo_mensaje=ahora - timedelta(minutes=n))
            ConversacionWhatsApp.objects.create(contacto=contacto, fecha_hora_expira=ahora + timedelta(hours=6))
        html = self.pedir({'load_conversations': 'true'})
        self.assertEqual(html.count('class="conversacion-item"'), CONVERSACIONES_POR_TRAMO)
        siguiente = re.search(r'data-url="([^"]+)"', html).group(1).replace('&amp;', '&')
        self.assertIn(f'desde={CONVERSACIONES_POR_TRAMO}', siguiente)
        resto = self.pedir(dict(parse_qsl(siguiente.split('?', 1)[1])))
        self.assertEqual(resto.count('class="conversacion-item"'), 10)
        self.assertNotIn('cm-cargar-mas', resto)


class LlamadasDeUsoYCostos(Base):
    def test_llamadas_paginadas_con_traza(self):
        from crm import uso_ia
        from crm.models import ApiKeyIA, ConsumoTokenIA, PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.dueno)
        clave = ApiKeyIA.objects.create(perfil=perfil, descripcion='prueba', alias='Prueba', proveedor=3)
        ConsumoTokenIA.objects.bulk_create([ConsumoTokenIA(apikey=clave, modelo='modelo-prueba', tokens_total=100 + n)
                                            for n in range(uso_ia.LIMITE_LLAMADAS + 7)])
        periodo = uso_ia.leer_periodo({})
        primera = uso_ia.llamadas(periodo, 1)
        self.assertEqual(len(primera['listado']), uso_ia.LIMITE_LLAMADAS)
        self.assertEqual(primera['paging']['total'], uso_ia.LIMITE_LLAMADAS + 7)
        segunda = uso_ia.llamadas(periodo, '2')
        self.assertEqual(len(segunda['listado']), 7)
        self.assertFalse({f['id'] for f in primera['listado']} & {f['id'] for f in segunda['listado']})
        self.assertEqual(uso_ia.llamadas(periodo, 99)['page'].number, 2)
        resumen = uso_ia.resumen_uso(periodo)
        self.assertEqual((len(resumen['llamadas']), resumen['llamadas_paginacion']['paging']['num_pages']),
                         (uso_ia.LIMITE_LLAMADAS, 2))
        respuesta = self.client.post('/crm/centro-ia/', {'action': 'uso_llamadas', 'pagina': '2'})
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.json()['html']
        self.assertIn('ciaUsoLlamadasLista', html)
        self.assertIn('cia-uso-llamadas-paginas', html)
        self.assertIn('href="?pagina=1"', html)
