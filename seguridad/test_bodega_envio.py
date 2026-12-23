"""Pruebas de las reglas de envío de la Bodega de videos (seguridad/bodega_videos.py, seguridad/view_bodega_videos.py y
seguridad/funciones_bodega_videos.py): un ensayo o un video con rótulos de relleno nunca pasa a «Listo para enviar»,
«Enviado» ni «Aprobado» (se valida en el servidor), y el rechazo y el reemplazo quedan registrados sin migración.
Base SQLite en memoria creada desde los modelos (setUpModule de test_bodega_videos, sin migraciones) y media en una
carpeta temporal. Desde la raíz del proyecto:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_bodega_envio
"""
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase

from seguridad import bodega_videos as bodega
from seguridad import view_bodega_videos as vista
from seguridad.funciones_bodega_videos import registrar_rechazo, registrar_reemplazo
from seguridad.models import VideoAutorizacion
from seguridad.test_bodega_videos import MP4, Base, setUpModule, tearDownModule  # noqa: F401  base propia del módulo

FFMPEG = shutil.which('ffmpeg')


def mp4_con_textos(carpeta, comentario='', subtitulo=''):
    """Un mp4 mínimo (64x64, medio segundo) con la etiqueta comment y, si se pide, una pista de subtítulos."""
    destino = os.path.join(carpeta, 'muestra.mp4')
    orden = [FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=white:s=64x64:d=0.5:r=10']
    if subtitulo:
        srt = os.path.join(carpeta, 'muestra.srt')
        with open(srt, 'w', encoding='utf-8') as f:
            f.write(f'1\n00:00:00,000 --> 00:00:00,400\n{subtitulo}\n\n')
        orden += ['-i', srt, '-map', '0:v', '-map', '1:s', '-c:s', 'mov_text']
    orden += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-metadata', f'comment={comentario}', destino]
    subprocess.run(orden, check=True, timeout=60)
    with open(destino, 'rb') as f:
        return f.read()


class MarcasTest(TestCase):
    def test_detecta_rotulos_rehearsal_y_ensayo(self):
        for texto in ('MANUAL CLIP GOES HERE', 'ENSAYO · MANUAL CLIP GOES HERE', '[Rehearsal] No account',
                      '[Rehearsal: not sent] In the real recording', 'TikTok · Publicar directo (ensayo)',
                      'Ensayo: nada se escribió en las redes', 'ensayo_video5_publishing.mp4',
                      'MensajerIA · modo=ensayo · rotulos=2', 'a placeholder card'):
            self.assertTrue(bodega.marcas_en_texto(texto), texto)

    def test_no_marca_un_final(self):
        for texto in ('TikTok · Publicar directo (Content Posting API)', 'MensajerIA · modo=final · rotulos=0',
                      'tiktok2_direct_post.mp4', 'Clip manual: el video en el perfil de TikTok', '', None):
            self.assertEqual(bodega.marcas_en_texto(texto), [], texto)

    def test_las_notas_no_cuentan(self):
        datos = {'titulo': 'TikTok · Login Kit', 'descripcion': 'Demo final.', 'guion': '', 'nombre_original': 'a.mp4',
                 'notas_revisor': 'Reemplaza a «TikTok · Login Kit (ensayo)»'}
        self.assertEqual(bodega.motivos_de_ensayo(datos), [])


class ValidacionEnvioTest(Base):
    def crear(self, **campos):
        datos = dict(titulo='TikTok · Publicar directo', red='tiktok', descripcion='Demo final.', estado='ensayo',
                     nombre_original='tiktok2_direct_post.mp4')
        datos.update(campos)
        video = VideoAutorizacion(**datos)
        video.archivo.save('tiktok2_direct_post.mp4', SimpleUploadedFile('x.mp4', MP4), save=False)
        video.save()
        return video

    def editar(self, video, **cambios):
        datos = {'action': 'editar', 'id': str(video.pk), 'titulo': video.titulo, 'red': video.red,
                 'permisos': video.permisos, 'descripcion': video.descripcion, 'estado': video.estado,
                 'donde_se_usa': video.donde_se_usa, 'guion': video.guion, 'notas_revisor': video.notas_revisor}
        datos.update(cambios)
        return self.responder(datos)

    def test_subir_un_ensayo_como_listo_se_rechaza(self):
        for cambios in ({'titulo': 'TikTok · Publicar directo (ensayo)'},
                        {'descripcion': 'Ensayo: nada se escribió en las redes.'},
                        {'guion': '4. MANUAL CLIP GOES HERE'},
                        {'nombre': 'ensayo_video5_publishing.mp4'}):
            for estado in bodega.ESTADOS_DE_ENVIO:
                respuesta, datos = self.subir(estado=estado, **cambios)
                self.assertEqual(respuesta.status_code, 400, (cambios, estado))
                self.assertIn('estado', datos['campos'])
                self.assertIn('Listo para enviar', datos['campos']['estado'][0])
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_subir_un_ensayo_como_ensayo_sigue_permitido(self):
        respuesta, datos = self.subir(titulo='Demo (ensayo)', estado='ensayo')
        self.assertEqual(respuesta.status_code, 200, datos)

    def test_subir_un_final_limpio_como_listo_se_acepta(self):
        respuesta, datos = self.subir(estado='listo')
        self.assertEqual(respuesta.status_code, 200, datos)
        self.assertEqual(VideoAutorizacion.objects.get().estado, 'listo')

    def test_subir_como_listo_un_archivo_que_se_grabo_en_ensayo_se_rechaza(self):
        with mock.patch.object(bodega, 'textos_del_archivo', return_value='MensajerIA · modo=ensayo · rotulos=1'):
            respuesta, datos = self.subir(estado='listo')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('El archivo', datos['campos']['estado'][0])
        self.assertFalse(VideoAutorizacion.objects.exists())

    def test_pasar_un_ensayo_a_listo_enviado_o_aprobado_se_rechaza_en_el_servidor(self):
        video = self.crear(titulo='TikTok · Publicar directo (ensayo)')
        for estado in bodega.ESTADOS_DE_ENVIO:
            respuesta, datos = self.editar(video, estado=estado)
            self.assertEqual(respuesta.status_code, 400, estado)
            self.assertIn('estado', datos['campos'])
        video.refresh_from_db()
        self.assertEqual(video.estado, 'ensayo')

    def test_el_archivo_con_rotulo_impide_pasar_a_listo(self):
        video = self.crear()
        with mock.patch.object(bodega, 'textos_del_archivo', return_value='ENSAYO · MANUAL CLIP GOES HERE') as leer:
            respuesta, datos = self.editar(video, estado='listo')
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(leer.call_args[0][0], bodega.ruta_en_disco(video))
        self.assertIn('MANUAL CLIP GOES HERE', datos['campos']['estado'][0])

    def test_un_final_limpio_pasa_a_listo(self):
        video = self.crear()
        respuesta, datos = self.editar(video, estado='listo')
        self.assertEqual(respuesta.status_code, 200, datos)
        video.refresh_from_db()
        self.assertEqual(video.estado, 'listo')

    def test_un_ensayo_si_puede_quedar_rechazado_o_reemplazado(self):
        video = self.crear(titulo='TikTok · Publicar directo (ensayo)', estado='enviado')
        respuesta, datos = self.editar(video, estado='rechazado', notas_revisor='TikTok lo rechazó el 23-dic-2026.')
        self.assertEqual(respuesta.status_code, 200, datos)
        video.refresh_from_db()
        self.assertEqual(video.estado, 'rechazado')

    def test_meter_una_marca_en_el_titulo_de_un_listo_se_rechaza(self):
        video = self.crear(estado='listo')
        respuesta, datos = self.editar(video, titulo='TikTok · Publicar directo [Rehearsal]')
        self.assertEqual(respuesta.status_code, 400)
        video.refresh_from_db()
        self.assertEqual(video.titulo, 'TikTok · Publicar directo')

    def test_reemplazar_el_archivo_de_un_listo_por_un_ensayo_se_rechaza(self):
        video = self.crear(estado='listo')
        anterior = video.archivo.name
        with mock.patch.object(bodega, 'textos_del_archivo', return_value='MensajerIA · modo=ensayo'):
            respuesta, datos = self.responder({'action': 'reemplazar', 'id': str(video.pk),
                                               'archivo': SimpleUploadedFile('final.mp4', MP4)})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('archivo', datos['campos'])
        video.refresh_from_db()
        self.assertEqual(video.archivo.name, anterior)
        respuesta, datos = self.responder({'action': 'reemplazar', 'id': str(video.pk),
                                           'archivo': SimpleUploadedFile('final.mp4', MP4)})
        self.assertEqual(respuesta.status_code, 200, datos)


class ArchivoRealTest(TestCase):
    """Con ffmpeg de verdad sobre un mp4 sintético de medio segundo (nada de media/ ni de producción)."""

    def setUp(self):
        if not FFMPEG:
            self.fail('Falta ffmpeg en el servidor de pruebas.')
        self.carpeta = tempfile.mkdtemp(prefix='bodega_envio_')
        self.addCleanup(shutil.rmtree, self.carpeta, True)

    def test_lee_el_modo_de_las_etiquetas(self):
        mp4_con_textos(self.carpeta, comentario='MensajerIA · modo=ensayo · rotulos=2')
        textos = bodega.textos_del_archivo(os.path.join(self.carpeta, 'muestra.mp4'))
        self.assertIn('modo=ensayo', textos)
        self.assertTrue(bodega.motivos_de_ensayo({}, textos))

    def test_lee_el_texto_en_pantalla_de_la_pista_de_subtitulos(self):
        mp4_con_textos(self.carpeta, comentario='MensajerIA · modo=final · rotulos=0',
                       subtitulo='[Rehearsal] No TikTok account is connected yet.')
        textos = bodega.textos_del_archivo(os.path.join(self.carpeta, 'muestra.mp4'))
        self.assertIn('[Rehearsal]', textos)
        self.assertIn('El archivo', bodega.motivos_de_ensayo({}, textos)[0])

    def test_un_final_limpio_no_tiene_motivos(self):
        contenido = mp4_con_textos(self.carpeta, comentario='MensajerIA · modo=final · rotulos=0',
                                   subtitulo='The user presses Publish.')
        self.assertEqual(bodega.motivos_de_ensayo({}, bodega.textos_de_subida(SimpleUploadedFile('f.mp4', contenido))),
                         [])

    def test_un_archivo_que_no_es_video_no_rompe(self):
        ruta = os.path.join(self.carpeta, 'roto.mp4')
        with open(ruta, 'wb') as f:
            f.write(MP4)
        self.assertEqual(bodega.textos_del_archivo(ruta), '')
        self.assertEqual(bodega.textos_del_archivo(''), '')


class ReemplazoYRechazoTest(Base):
    def nuevo(self, titulo, estado='ensayo', red='tiktok', notas=''):
        video = VideoAutorizacion(titulo=titulo, red=red, descripcion='x', estado=estado, notas_revisor=notas)
        video.archivo.save('v.mp4', SimpleUploadedFile('v.mp4', MP4), save=False)
        video.save()
        return video

    def test_registrar_rechazo_deja_estado_fecha_y_motivo(self):
        video = self.nuevo('TikTok · Publicar directo (ensayo)', estado='enviado', notas='Enviado a TikTok.')
        registrar_rechazo(video, 'TikTok: eran ensayos con rótulos.', fecha=datetime(2026, 12, 23))
        video.refresh_from_db()
        self.assertEqual(video.estado, 'rechazado')
        self.assertEqual(video.notas_revisor, 'Enviado a TikTok.\n23/12/2026 · Rechazado: TikTok: eran ensayos con rótulos.')
        with self.assertRaises(ValueError):
            registrar_rechazo(video, '  ')

    def test_registrar_reemplazo_enlaza_los_dos(self):
        anterior = self.nuevo('TikTok · Publicar directo (ensayo)', estado='rechazado')
        nuevo = self.nuevo('TikTok · Publicar directo', estado='listo')
        registrar_reemplazo(anterior, nuevo, fecha=datetime(2026, 12, 24))
        anterior.refresh_from_db()
        nuevo.refresh_from_db()
        self.assertEqual((anterior.estado, nuevo.estado), ('reemplazado', 'listo'))
        self.assertIn(f'Reemplazado por el video n.º {nuevo.pk}', anterior.notas_revisor)
        self.assertIn('antes estaba en «Rechazado»', anterior.notas_revisor)
        self.assertIn(f'Reemplaza a el video n.º {anterior.pk}', nuevo.notas_revisor)
        self.assertEqual(bodega.fila(nuevo, 'https://x')['reemplazos'], [nuevo.notas_revisor])
        self.assertEqual(bodega.motivos_de_ensayo({'titulo': nuevo.titulo, 'descripcion': nuevo.descripcion}), [])

    def test_reemplazo_invalido(self):
        tiktok = self.nuevo('A', estado='rechazado')
        youtube = self.nuevo('B', red='youtube')
        aprobado = self.nuevo('C', estado='aprobado')
        for anterior, nuevo in ((tiktok, tiktok), (youtube, tiktok), (aprobado, tiktok)):
            with self.assertRaises(ValueError):
                registrar_reemplazo(anterior, nuevo)
        tiktok.refresh_from_db()
        self.assertEqual(tiktok.estado, 'rechazado')

    def test_subir_con_reemplaza_a_marca_el_anterior_y_audita(self):
        anterior = self.nuevo('Video 1 · WhatsApp (ensayo)', red='meta', estado='rechazado')
        with mock.patch.object(vista, 'log') as log:
            respuesta, datos = self.subir(estado='listo', reemplaza_a=str(anterior.pk))
        self.assertEqual(respuesta.status_code, 200, datos)
        self.assertIn('Reemplazado', datos['message'])
        anterior.refresh_from_db()
        self.assertEqual(anterior.estado, 'reemplazado')
        nuevo = VideoAutorizacion.objects.exclude(pk=anterior.pk).get()
        self.assertIn(f'n.º {anterior.pk}', nuevo.notas_revisor)
        self.assertTrue(any(llamada.kwargs.get('obj') == anterior.pk for llamada in log.call_args_list))

    def test_editar_con_reemplaza_a_de_otra_red_se_rechaza(self):
        otro = self.nuevo('YouTube (ensayo)', red='youtube', estado='rechazado')
        video = self.nuevo('TikTok final', estado='listo')
        respuesta, datos = self.responder({'action': 'editar', 'id': str(video.pk), 'titulo': video.titulo,
                                           'red': 'tiktok', 'permisos': '', 'descripcion': 'x', 'estado': 'listo',
                                           'donde_se_usa': '', 'guion': '', 'notas_revisor': '',
                                           'reemplaza_a': str(otro.pk)})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('reemplaza_a', datos['campos'])
        otro.refresh_from_db()
        self.assertEqual(otro.estado, 'rechazado')

    def test_la_lista_de_reemplazables_no_incluye_al_mismo_ni_a_los_cerrados(self):
        video = self.nuevo('Actual', estado='listo')
        self.nuevo('Ya reemplazado', estado='reemplazado')
        rechazado = self.nuevo('Rechazado', estado='rechazado')
        form = bodega.EdicionForm(instance=video)
        self.assertEqual(list(form.fields['reemplaza_a'].queryset), [rechazado])


class PlantillasTest(Base):
    def test_el_formulario_muestra_reemplaza_a_y_el_aviso(self):
        respuesta = vista.bodega_videos_view(self.peticion('get', {'action': 'formulario', 'modo': 'subir'}))
        html = json.loads(respuesta.content)['html']
        self.assertIn('name="reemplaza_a"', html)
        self.assertIn('no pasa a «Listo para enviar»', html)
        self.assertIn('data-bv-error="reemplaza_a"', html)

    def test_la_fila_muestra_el_reemplazo(self):
        video = VideoAutorizacion(titulo='Final', red='tiktok', descripcion='x', estado='listo',
                                  notas_revisor='24/12/2026 · Reemplaza a el video n.º 3 «X».')
        video.archivo.name = 'videos_autorizacion/abc/final.mp4'
        html = render_to_string('seguridad/bodega_videos/panel.html', {
            'filas': [bodega.fila(video, 'https://x')], 'total': 1, 'estados': VideoAutorizacion.ESTADOS,
            'redes': VideoAutorizacion.REDES, 'paging': {'total': 1}})
        self.assertIn('Reemplaza a el video n.º 3', html)

    def test_plantillas_sin_estilos_en_linea_ni_comentarios(self):
        carpeta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               'templates', 'seguridad', 'bodega_videos')
        nombres = sorted(os.listdir(carpeta))
        self.assertEqual(nombres, ['_formulario.html', 'panel.html'])
        for nombre in nombres:
            with open(os.path.join(carpeta, nombre), encoding='utf-8') as f:
                texto = f.read()
            for prohibido in ('<style', 'style="', '{% static', '<!--', '{#', 'btn-outline'):
                self.assertNotIn(prohibido, texto, f'{nombre}: {prohibido}')
