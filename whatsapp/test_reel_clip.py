"""Pruebas de la escena en video con IA del reel (`whatsapp/reel_clip.py`): disponibilidad sin mostrar claves, pedir con
"esto es lo que pasará", consulta asíncrona desde el cron, consumo registrado una sola vez, descarga solo desde hosts de
MiniMax con tope de tamaño, armado con el clip (y vuelta a la imagen si falla), pantalla del Administrador y del cliente,
limpieza y un armado real con ffmpeg y un clip sintético (`testsrc`). MiniMax siempre simulado; sin Redis real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_reel_clip
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import Client, override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402

from agents_ai import generacion_video as video  # noqa: E402
from whatsapp import planificador, reel, reel_clip, reel_cola  # noqa: E402
from whatsapp import test_planificador_reels as base  # noqa: E402
from whatsapp.models import PublicacionProgramada, TrabajoVideo  # noqa: E402

URL = base.URL
CANDADO_CLIPS = os.path.join(base.MEDIOS, 'clips.lock')
MP4 = b'\x00\x00\x00\x18ftypmp42clip-de-prueba'
ENLACE = 'https://video.minimax.io/clip.mp4?firma=x'


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


SIN_CLAVE_VIDEO = ('La plataforma todavía no tiene una clave de IA para video. Avisa al administrador de la '
                   'plataforma.')


def clave_falsa(modelo='MiniMax-H3', pk=7):
    return SimpleNamespace(pk=pk, id=pk, modelo=modelo, proveedor=9, descripcion='sk-no-se-muestra-1234')


def descarga(ok=True):
    def bajar(enlace, ruta):
        with open(ruta, 'wb') as archivo:
            archivo.write(MP4)
        return ok
    return bajar


def armar_registrando(falla_con_clips=None):
    llamadas, topes = [], []

    def armar(guion, imagenes, musica_ruta, salida, carpeta, clips=None, tope=None):
        llamadas.append(clips)
        if clips:
            topes.append(tope)
        if clips and falla_con_clips:
            raise falla_con_clips
        with open(salida, 'wb') as archivo:
            archivo.write(b'\x00\x00\x00\x18ftypmp42video-de-prueba')
        return 24.0
    armar.llamadas, armar.topes = llamadas, topes
    return armar


@override_settings(REEL_CLIPS_CANDADO=CANDADO_CLIPS)
class ClipBase(base.Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        for usuario in (cls.dueno, cls.asesor, cls.ajeno):
            usuario.groups.add(grupo)
        from crm.models import ApiKeyIA
        cls.clave = ApiKeyIA.objects.create(proveedor=9, descripcion='sk-prueba-no-se-muestra-0000', modelo='MiniMax-H3',
                                            es_global=True, estado=True)

    def disponible(self, aviso=''):
        perfil = SimpleNamespace(pk=99)
        return mock.patch('whatsapp.reel_clip.disponibilidad',
                          return_value=(perfil, None if aviso else self.clave, aviso))

    def entrar(self, usuario=None):
        cliente = Client()
        cliente.force_login(usuario or self.dueno)
        return cliente

    def con_clip(self, pieza, escena=2, estado='generando', **extra):
        medios = planificador.medios_de(pieza)
        clip = {'id': f'c{escena}', 'imagen': medios[escena - 1].imagen.name, 'descripcion': 'La taza humea',
                'duracion': 7, 'estado': estado, 'tarea': f'tarea{escena}', 'clave': self.clave.pk,
                'modelo': 'MiniMax-H3', 'perfil': None, 'usuario': self.dueno.pk, 'inicio': time.time(), 'archivo': '',
                'motivo': '', 'consumo': False, **extra}
        guion = dict(pieza.guion)
        guion = reel_clip.con_marca(guion, [c for c in guion.get('clips', []) if c['id'] != clip['id']] + [clip])
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(guion=guion)
        return self.recargar(pieza)

    def archivo_clip(self, pieza):
        campo = PublicacionProgramada._meta.get_field('video')
        from django.core.files.base import ContentFile
        return campo.storage.save(campo.generate_filename(pieza, 'clip.mp4'), ContentFile(MP4))


class SistemaTest(ClipBase):
    def test_sin_errores_del_sistema(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])

    def test_duracion_del_clip_cubre_la_escena_entre_4_y_15(self):
        self.assertEqual([reel_clip.duracion_clip(n) for n in (3, 4, 5)], [9, 7, 6])
        for n in (3, 4, 5):
            self.assertGreaterEqual(reel_clip.duracion_clip(n), reel.duracion_escena(n))


class DisponibilidadTest(ClipBase):
    def test_sin_clave_apagada_y_tope_alcanzado_con_la_marca_de_la_pieza(self):
        """Regla nueva (2026-12-07): sin tope propio ya no se bloquea (aplica el tope por defecto) y cada causa dice
        exactamente qué falta, con la versión del administrador aparte (`crm.ia_disponible`)."""
        from crm import claves_defecto, ia_disponible
        from crm.models import PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.dueno)
        pieza = self.pieza()
        with mock.patch('crm.equipos_marca.marca_del_usuario') as marca_del_que_pide:
            with mock.patch('crm.claves_defecto.clave_elegida', return_value=None):
                self.assertEqual(reel_clip.disponibilidad(self.dueno, pieza)[2], SIN_CLAVE_VIDEO)
                self.assertIn('Configúrala en IA · Configuración › Claves y proveedores',
                              reel_clip.disponibilidad(self.dueno, pieza, admin=True)[2])
            with mock.patch('crm.claves_defecto.clave_elegida', return_value=clave_falsa('MiniMax-Hailuo')):
                self.assertIn('La IA de la plataforma para video no está disponible ahora',
                              reel_clip.disponibilidad(self.dueno, pieza)[2])
            with mock.patch('crm.claves_defecto.clave_elegida', return_value=self.clave):
                claves_defecto.guardar('cliente', 'apagada', perfil.pk)
                self.assertEqual(reel_clip.disponibilidad(self.dueno, pieza)[2], ia_disponible.TEXTO_APAGADA)
                claves_defecto.guardar('cliente', 'completa', perfil.pk)
                with mock.patch('crm.claves_defecto.motivo_tope', return_value=('por_defecto', 'mes')):
                    self.assertRegex(reel_clip.disponibilidad(self.dueno, pieza)[2],
                                     r'^Tu cuenta llegó a su límite de uso de IA de este mes\. Se reinicia ')
                with mock.patch('crm.topes_ia.clave_agotada', return_value=True):
                    self.assertIn('para video llegó a su límite de uso', reel_clip.disponibilidad(self.dueno, pieza)[2])
                with mock.patch('whatsapp.reel_clip._pasa_con_pendientes', return_value=True):
                    self.assertEqual(reel_clip.disponibilidad(self.dueno, pieza)[2], reel_clip.TEXTO_TOPE)
                with mock.patch('crm.topes_ia.clave_agotada', return_value=False), \
                        mock.patch('crm.topes_ia.evaluar_topes', return_value=SimpleNamespace(cortar=False)) as topes:
                    quien, clave, aviso = reel_clip.disponibilidad(self.dueno, pieza)
                    self.assertEqual((quien, clave, aviso), (perfil, self.clave, ''))
                    self.assertEqual(topes.call_args.kwargs['perfil_id'], perfil.pk)
                    self.assertEqual(reel_clip.disponibilidad(self.ajeno, pieza)[2], reel_clip.TEXTO_SIN_PERMISO)
            marca_del_que_pide.assert_not_called()
        for texto in (SIN_CLAVE_VIDEO, reel_clip.TEXTO_TOPE,
                      reel_clip.TEXTO_MUCHOS_EN_CURSO):
            self.assertNotIn('MiniMax', texto)
            self.assertNotIn('USD', texto)

    def test_lo_que_pasara_del_cliente_no_lleva_costo_y_el_del_admin_si(self):
        cliente = ' '.join(reel_clip.que_pasara(7, admin=False, clave=self.clave))
        self.assertIn('Usa tu saldo de IA', cliente)
        self.assertNotIn('USD', cliente)
        self.assertNotIn('MiniMax', cliente)
        with mock.patch('agents_ai.generacion_video.costo_estimado_usd', return_value=0.4567):
            admin = ' '.join(reel_clip.que_pasara(7, admin=True, clave=self.clave))
        self.assertIn('≈0,46 USD', admin)
        self.assertIn('7 segundos', admin)
        self.assertIn('Tarda unos minutos', admin)


class PedirTest(ClipBase):
    def test_pide_la_tarea_con_la_duracion_de_la_escena_y_queda_generando(self):
        pieza = self.pieza()
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea', return_value='t-123') as crear:
            mensaje = reel_clip.pedir(self.dueno, pieza.pk, '2', '  La taza   humea  ')
        self.assertIn('escena 2', mensaje)
        self.assertEqual(crear.call_args.args[1:], ('La taza humea', 7, '768P'))
        clip = reel_clip.clips_de(self.recargar(pieza))[0]
        self.assertEqual((clip['estado'], clip['tarea'], clip['duracion'], clip['clave']),
                         ('generando', 't-123', 7, self.clave.pk))
        self.assertEqual(clip['imagen'], planificador.medios_de(pieza)[1].imagen.name)
        from crm.models import ConsumoTokenIA
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            with self.assertRaises(planificador.CambioNoPermitido):
                reel_clip.pedir(self.dueno, pieza.pk, '3', 'Otra')
            crear.assert_not_called()

    def test_reglas_escena_valida_borrador_sin_video_ajeno_aviso_y_maximo(self):
        pieza = self.pieza()
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            for escena, texto in (('9', 'x'), ('0', 'x'), ('abc', 'x'), ('2', '   ')):
                with self.assertRaises(planificador.CambioNoPermitido):
                    reel_clip.pedir(self.dueno, pieza.pk, escena, texto)
            with self.assertRaises(planificador.CambioNoPermitido) as error:
                reel_clip.pedir(self.ajeno, pieza.pk, '2', 'x')
            self.assertEqual(str(error.exception), planificador.NO_ENCONTRADA)
            con_video = self.pieza(video=True)
            with self.assertRaises(planificador.CambioNoPermitido):
                reel_clip.pedir(self.dueno, con_video.pk, '2', 'x')
            crear.assert_not_called()
        with self.disponible(SIN_CLAVE_VIDEO), mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            with self.assertRaises(planificador.CambioNoPermitido) as error:
                reel_clip.pedir(self.dueno, pieza.pk, '2', 'x')
            self.assertEqual(str(error.exception), SIN_CLAVE_VIDEO)
            crear.assert_not_called()
        pieza = self.con_clip(pieza, 1, 'listo', archivo='a.mp4')
        pieza = self.con_clip(pieza, 2, 'listo', archivo='b.mp4')
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            with self.assertRaises(planificador.CambioNoPermitido) as error:
                reel_clip.pedir(self.dueno, pieza.pk, '3', 'x')
            self.assertIn('hasta 2 escenas', str(error.exception))
            crear.assert_not_called()

    def test_un_fallo_del_proveedor_no_deja_clip_ni_muestra_la_clave(self):
        pieza = self.pieza()
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea',
                                           side_effect=video.ErrorVideo('contenido', 1026)):
            with self.assertRaises(planificador.CambioNoPermitido) as error:
                reel_clip.pedir(self.dueno, pieza.pk, '2', 'x')
        self.assertEqual(str(error.exception), reel_clip.TEXTO_CONTENIDO)
        self.assertNotIn('sk-', str(error.exception))
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza)), [])


class ConsultaTest(ClipBase):
    def test_en_curso_listo_y_consumo_una_sola_vez(self):
        pieza = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')):
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['en_curso'], 1)
        self.assertTrue(reel_clip.generando(self.recargar(pieza)))
        from crm.models import ConsumoTokenIA
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', ENLACE)), \
                mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            resumen = reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=descarga(),
                                               sondear=lambda ruta: 7.0)
            self.assertEqual(resumen['listos'], 1)
            clip = reel_clip.clips_de(self.recargar(pieza))[0]
            self.assertEqual((clip['estado'], clip['consumo']), ('listo', True))
            self.assertRegex(clip['archivo'], r'^planificador/u\d+/\d{4}/\d{2}/[0-9a-f]{32}\.mp4$')
            self.assertTrue(PublicacionProgramada._meta.get_field('video').storage.exists(clip['archivo']))
            reel_clip._registrar_consumo(clip)
            reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=descarga(), sondear=lambda ruta: 7.0)
        consumo = ConsumoTokenIA.objects.get()
        self.assertEqual((consumo.tokens_salida, consumo.modelo, consumo.origen), (7000, 'MiniMax-H3', 'contenido'))
        self.assertEqual(consumo.usuario_id, self.dueno.pk)

    def test_tarea_fallida_vencida_o_descarga_rota_dejan_la_imagen(self):
        from crm.models import ConsumoTokenIA
        pieza = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', side_effect=video.ErrorVideo('tarea')):
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['errores'], 1)
        clip = reel_clip.clips_de(self.recargar(pieza))[0]
        self.assertEqual((clip['estado'], clip['motivo']), ('error', reel_clip.TEXTO_FALLO))
        self.assertEqual(ConsumoTokenIA.objects.count(), 0)
        pieza = self.con_clip(self.pieza(), inicio=time.time() - reel_clip.ESPERA_MAX_SEG - 5)
        with mock.patch('agents_ai.generacion_video.consultar_tarea', side_effect=video.ErrorVideo('conexion')):
            reel_clip.procesar_clips(ruta=CANDADO_CLIPS)
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['estado'], 'error')
        pieza = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', side_effect=video.ErrorVideo('conexion')):
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['en_curso'], 1)
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', ENLACE)), \
                mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=descarga(False), sondear=lambda r: 7.0)
        clip = reel_clip.clips_de(self.recargar(pieza))[0]
        self.assertEqual((clip['estado'], clip['motivo'], clip['consumo']), ('error', reel_clip.TEXTO_DESCARGA, True))
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)

    def test_con_el_candado_tomado_no_consulta(self):
        import fcntl
        self.con_clip(self.pieza())
        with open(CANDADO_CLIPS, 'a+') as otro:
            fcntl.flock(otro.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with mock.patch('agents_ai.generacion_video.consultar_tarea') as consultar:
                self.assertTrue(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['ocupado'])
                consultar.assert_not_called()

    def test_descarga_solo_https_de_minimax_sin_redirecciones_y_con_tope(self):
        destino = os.path.join(tempfile.mkdtemp(dir=base.MEDIOS), 'c.mp4')
        sesion = mock.MagicMock()
        for enlace in ('http://video.minimax.io/a.mp4', 'https://otro.ejemplo/a.mp4', 'https://minimax.io.ejemplo/a',
                       'https://user@video.minimax.io/a.mp4', ''):
            self.assertFalse(reel_clip.descargar(enlace, destino, sesion))
        sesion.get.assert_not_called()

        def respuesta(trozos, estado=200, largo=None):
            r = mock.MagicMock(status_code=estado, headers={'Content-Length': str(largo)} if largo else {})
            r.iter_content.return_value = trozos
            r.__enter__.return_value = r
            return r
        sesion.get.return_value = respuesta([MP4])
        self.assertTrue(reel_clip.descargar(ENLACE, destino, sesion))
        self.assertEqual(sesion.get.call_args.kwargs['allow_redirects'], False)
        self.assertEqual(sesion.get.call_args.kwargs['timeout'], reel_clip.TIEMPO_DESCARGA)
        sesion.get.return_value = respuesta([MP4], estado=302)
        self.assertFalse(reel_clip.descargar(ENLACE, destino, sesion))
        sesion.get.return_value = respuesta([MP4], largo=reel_clip.MAX_BYTES + 1)
        self.assertFalse(reel_clip.descargar(ENLACE, destino, sesion))
        with mock.patch.object(reel_clip, 'MAX_BYTES', 10):
            sesion.get.return_value = respuesta([b'x' * 8, b'x' * 8])
            self.assertFalse(reel_clip.descargar(ENLACE, destino, sesion))


class ArmadoTest(ClipBase):
    def test_encolar_espera_al_clip_y_lleva_los_listos_al_guion(self):
        pieza = self.con_clip(self.pieza())
        with self.assertRaises(planificador.CambioNoPermitido) as error:
            planificador.encolar_reel(self.dueno, pieza.pk)
        self.assertEqual(str(error.exception), reel_clip.TEXTO_ESPERA_CLIP)
        nombre = self.archivo_clip(pieza)
        pieza = self.con_clip(pieza, 2, 'listo', archivo=nombre)
        lineas = ' '.join(planificador.que_pasara_armar(pieza, planificador.cupo_reels(self.dueno.pk)))
        self.assertIn('La escena 2 va con tu clip de video con IA', lineas)
        planificador.encolar_reel(self.dueno, pieza.pk)
        self.assertEqual(TrabajoVideo.objects.get().guion['clips'], {'1': nombre})

    def test_la_cola_arma_con_el_clip_y_si_falla_vuelve_a_la_imagen(self):
        pieza = self.pieza()
        nombre = self.archivo_clip(pieza)
        pieza = self.con_clip(pieza, 2, 'listo', archivo=nombre)
        planificador.encolar_reel(self.dueno, pieza.pk)
        armar = armar_registrando()
        reel_cola.procesar_cola(armar=armar, ruta=base.CANDADO)
        self.assertEqual(list(armar.llamadas[0]), [1])
        self.assertTrue(armar.llamadas[0][1].endswith(nombre.split('/')[-1]))
        self.assertTrue(self.recargar(pieza).video)

        otra = self.pieza()
        nombre = self.archivo_clip(otra)
        otra = self.con_clip(otra, 3, 'listo', archivo=nombre)
        planificador.encolar_reel(self.dueno, otra.pk)
        armar = armar_registrando(falla_con_clips=reel.ErrorReel('No se pudo armar el video.'))
        reel_cola.procesar_cola(armar=armar, ruta=base.CANDADO)
        self.assertEqual([bool(c) for c in armar.llamadas], [True, False])
        otra = self.recargar(otra)
        self.assertTrue(otra.video)
        clip = reel_clip.clips_de(otra)[0]
        self.assertEqual((clip['estado'], clip['motivo']), ('error', reel_clip.TEXTO_EN_VIDEO))

    def test_un_clip_que_falta_en_disco_se_omite(self):
        pieza = self.con_clip(self.pieza(), 2, 'listo', archivo='planificador/no/existe.mp4')
        planificador.encolar_reel(self.dueno, pieza.pk)
        armar = base.armado_falso()
        self.assertEqual(reel_cola.procesar_cola(armar=armar, ruta=base.CANDADO)['listos'], 1)

    def test_editar_conserva_los_clips_y_dejar_de_ser_reel_los_borra(self):
        pieza = self.pieza()
        nombre = self.archivo_clip(pieza)
        pieza = self.con_clip(pieza, 2, 'listo', archivo=nombre)
        form = self.formulario(pieza, gancho='Otro gancho')
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza)
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['archivo'], nombre)
        form = self.formulario(self.recargar(pieza), tipo='carrusel')
        if form.is_valid():
            with self.captureOnCommitCallbacks(execute=True):
                planificador.guardar(form, self.dueno, self.recargar(pieza))
            self.assertFalse(PublicacionProgramada._meta.get_field('video').storage.exists(nombre))

    def test_limpieza_borra_los_clips_de_una_pieza_descartada(self):
        from datetime import timedelta
        from django.utils import timezone
        pieza = self.pieza()
        nombre = self.archivo_clip(pieza)
        pieza = self.con_clip(pieza, 2, 'listo', archivo=nombre)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(status=False,
                                                                fecha_modificacion=timezone.now() - timedelta(days=2))
        self.assertEqual(reel_cola.limpiar_videos(), 1)
        self.assertFalse(PublicacionProgramada._meta.get_field('video').storage.exists(nombre))
        self.assertNotIn('clips', PublicacionProgramada.objects.get(pk=pieza.pk).guion)


class PantallaTest(ClipBase):
    def html(self, pieza, usuario=None, admin=False):
        with mock.patch('seguridad.perfiles.es_administrador_plataforma', return_value=admin), \
                mock.patch('agents_ai.generacion_video.costo_estimado_usd', return_value=0.4567):
            return self.entrar(usuario).get(URL, {'pieza': pieza.pk}).content.decode()

    def test_cliente_ve_selector_y_saldo_sin_costo_ni_modelo(self):
        pieza = self.pieza()
        with self.disponible():
            html = self.html(pieza)
        for esperado in ('Escenas en video con IA', 'Convertir una escena en video', 'name="escena" value="2"',
                         'value="clip_pedir"', 'Esto es lo que pasará', 'Usa tu saldo de IA del mes.',
                         'Aceptar y generar el clip', 'data-pl-clip-texto="Tostamos cada mañana" checked', 'maxlength="600"',
                         '>Tostamos cada mañana</textarea>'):
            self.assertIn(esperado, html)
        for prohibido in ('USD', 'MiniMax', 'sk-prueba', 'modelo'):
            self.assertNotIn(prohibido, html.split('Escenas en video con IA')[1].split('Esto es lo que pasará al armar')[0])

    def test_admin_ve_el_costo_estimado(self):
        pieza = self.pieza()
        with self.disponible():
            html = self.html(pieza, admin=True)
        self.assertIn('Costo estimado: ≈0,46 USD', html)
        self.assertNotIn('Usa tu saldo de IA del mes.', html)

    def test_sin_clave_el_boton_explica_que_falta(self):
        pieza = self.pieza()
        with self.disponible(SIN_CLAVE_VIDEO):
            html = self.html(pieza)
        self.assertIn(SIN_CLAVE_VIDEO, html)
        self.assertRegex(html, r'<button type="button" class="btn pl-btn btn-light" disabled aria-describedby="pl-clip-aviso-')
        self.assertNotIn('value="clip_pedir"', html)

    def test_generando_bloquea_armar_y_consulta_el_estado(self):
        pieza = self.con_clip(self.pieza())
        with self.disponible():
            html = self.html(pieza)
        self.assertIn(f'data-pl-reel-espera="?estado_clips={pieza.pk}" data-pl-reel-estado="generando"', html)
        self.assertIn('Generando el clip: tarda unos minutos.', html)
        self.assertIn(reel_clip.TEXTO_ESPERA_CLIP, html)
        self.assertRegex(html, r'<button type="submit" class="btn pl-btn btn-primary" disabled><i class="fa fa-film')
        estado = self.entrar().get(URL, {'estado_clips': pieza.pk}).json()
        self.assertEqual(estado, {'error': False, 'estado': 'generando'})
        respuesta = self.entrar(self.ajeno).get(URL, {'estado_clips': pieza.pk})
        self.assertEqual(respuesta.status_code, 404)

    def test_error_avisa_y_permite_dejar_la_imagen(self):
        pieza = self.con_clip(self.pieza(), 2, 'error', motivo=reel_clip.TEXTO_FALLO)
        with self.disponible():
            html = self.html(pieza)
        self.assertIn(reel_clip.TEXTO_FALLO, html)
        self.assertIn('Entendido, dejar la imagen', html)
        respuesta = self.entrar().post(URL, {'action': 'clip_quitar', 'pieza': pieza.pk, 'clip': 'c2'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza)), [])

    def test_pedir_desde_la_pantalla_y_un_ajeno_no_puede(self):
        pieza = self.pieza()
        with self.disponible(), mock.patch('agents_ai.generacion_video.crear_tarea', return_value='t-1'):
            respuesta = self.entrar(self.ajeno).post(URL, {'action': 'clip_pedir', 'pieza': pieza.pk, 'escena': '2',
                                                           'descripcion': 'x'})
            self.assertEqual(respuesta.status_code, 302)
            self.assertEqual(reel_clip.clips_de(self.recargar(pieza)), [])
            respuesta = self.entrar().post(URL, {'action': 'clip_pedir', 'pieza': pieza.pk, 'escena': '2',
                                                 'descripcion': 'La taza humea'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['estado'], 'generando')

    def test_plantilla_css_y_js_sin_comentarios_ni_celeste_ni_outline(self):
        for ruta in ('templates/whatsapp/planificador/_reel.html', 'static/css/whatsapp/planificador.css',
                     'static/js/whatsapp/planificador.js'):
            with open(os.path.join(base.RAIZ, ruta), encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'btn-info', 'bg-info', 'innerHTML'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')



class RevisionTest(ClipBase):
    """Arreglos de la revisión independiente (v2)."""

    def test_cincuenta_textos_con_generando_no_tapan_el_clip_real(self):
        for _ in range(50):
            falsa = self.pieza()
            guion = dict(falsa.guion, gancho='Seguimos generando confianza', clips=[])
            PublicacionProgramada.objects.filter(pk=falsa.pk).update(guion=guion)
        sin_clips = self.pieza()
        PublicacionProgramada.objects.filter(pk=sin_clips.pk).update(guion=dict(sin_clips.guion, cierre='generando'))
        real = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')) as consultar:
            resumen = reel_clip.procesar_clips(ruta=CANDADO_CLIPS)
        self.assertEqual(resumen['en_curso'], 1)
        self.assertEqual(consultar.call_count, 1)
        self.assertEqual(consultar.call_args.args[1], 'tarea2')
        self.assertTrue(reel_clip.generando(self.recargar(real)))

    def test_un_clip_vencido_no_bloquea_se_puede_quitar_y_el_cron_lo_cierra(self):
        viejo = time.time() - reel_clip.VENCE_SEG - 10
        pieza = self.con_clip(self.pieza(), inicio=viejo)
        self.assertFalse(reel_clip.generando(pieza))
        with mock.patch('agents_ai.generacion_video.consultar_tarea') as consultar:
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['errores'], 1)
            consultar.assert_not_called()
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['estado'], 'error')
        otra = self.con_clip(self.pieza(), inicio=viejo)
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            reel_clip.quitar(self.dueno, otra.pk, 'c2')
        self.assertEqual(reel_clip.clips_de(self.recargar(otra)), [])
        planificador.encolar_reel(self.dueno, otra.pk)

    def test_un_fallo_repetido_al_guardar_termina_por_vencer(self):
        pieza = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', ENLACE)), \
                mock.patch('crm.alertas_consumo.verificar_alerta_consumo'), \
                mock.patch('whatsapp.reel_clip._guardar_mp4', side_effect=OSError('disco lleno')):
            bajar = descarga()
            for _ in range(3):
                reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=bajar, sondear=lambda r: 7.0)
            self.assertTrue(reel_clip.generando(self.recargar(pieza)))
            despues = time.time() + reel_clip.VENCE_SEG + 10
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS, ahora=despues)['errores'], 1)
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['estado'], 'error')

    def test_maximo_dos_clips_en_curso_por_marca(self):
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.create(usuario=self.dueno)
        self.con_clip(self.pieza())
        self.con_clip(self.pieza(), 3)
        tercera = self.pieza()
        with mock.patch('crm.claves_defecto.clave_elegida', return_value=self.clave), \
                mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
            with self.assertRaises(planificador.CambioNoPermitido) as error:
                reel_clip.pedir(self.dueno, tercera.pk, '2', 'La taza humea')
            crear.assert_not_called()
        self.assertEqual(str(error.exception), reel_clip.TEXTO_MUCHOS_EN_CURSO)

    def test_los_clips_en_curso_cuentan_para_el_tope_del_cliente(self):
        from crm.models import PerfilNegocioIA, TopeConsumoIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.dueno)
        TopeConsumoIA.objects.create(perfil=perfil, tope_tokens=10000, periodo='mes')
        pieza = self.pieza()
        with mock.patch('crm.claves_defecto.clave_elegida', return_value=self.clave):
            self.assertEqual(reel_clip.disponibilidad(self.dueno, pieza)[2], '')
            self.con_clip(self.pieza())
            self.assertEqual(reel_clip.disponibilidad(self.dueno, pieza)[2], reel_clip.TEXTO_TOPE)
            with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
                with self.assertRaises(planificador.CambioNoPermitido):
                    reel_clip.pedir(self.dueno, pieza.pk, '2', 'La taza humea')
                crear.assert_not_called()

    def test_no_cambia_de_tipo_mientras_se_genera_y_la_limpieza_registra_el_consumo(self):
        from datetime import timedelta
        from django.utils import timezone
        from crm.models import ConsumoTokenIA
        pieza = self.con_clip(self.pieza())
        pieza.tipo = 'carrusel'
        with self.assertRaises(planificador.CambioNoPermitido) as error:
            planificador._guardar_reel(SimpleNamespace(cleaned_data={}), pieza, self.dueno, [])
        self.assertEqual(str(error.exception), reel_clip.TEXTO_CAMBIO_TIPO)
        self.assertTrue(reel_clip.generando(self.recargar(pieza)))
        self.assertEqual(self.recargar(pieza).tipo, 'reel')
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(
            status=False, fecha_modificacion=timezone.now() - timedelta(days=2))
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            reel_cola.limpiar_videos()
            reel_cola.limpiar_videos()
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)
        self.assertNotIn('clips', PublicacionProgramada.objects.get(pk=pieza.pk).guion)

    def test_descartar_con_dos_clips_en_curso_registra_el_consumo_y_no_libera_cupo(self):
        from crm.models import ConsumoTokenIA, PerfilNegocioIA, TopeConsumoIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.dueno)
        TopeConsumoIA.objects.create(perfil=perfil, tope_tokens=20000, periodo='mes')
        primera = self.con_clip(self.pieza(), perfil=perfil.pk)
        segunda = self.con_clip(self.pieza(), 3, perfil=perfil.pk)
        tercera = self.pieza()
        with mock.patch('crm.claves_defecto.clave_elegida', return_value=self.clave):
            self.assertEqual(reel_clip.disponibilidad(self.dueno, tercera)[2], reel_clip.TEXTO_MUCHOS_EN_CURSO)
            with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'), \
                    self.captureOnCommitCallbacks(execute=True):
                planificador.descartar(self.dueno, primera.pk)
            with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'), \
                    self.captureOnCommitCallbacks(execute=True):
                planificador.descartar(self.dueno, segunda.pk)
            self.assertEqual(ConsumoTokenIA.objects.count(), 2)
            for pieza in (primera, segunda):
                clip = reel_clip.clips_de(PublicacionProgramada.objects.get(pk=pieza.pk))[0]
                self.assertEqual((clip['estado'], clip['motivo']), ('error', reel_clip.TEXTO_DESCARTADA))
            self.assertRegex(reel_clip.disponibilidad(self.dueno, tercera)[2],
                             r'^(%s|Tu cuenta llegó a su límite de uso de IA de este mes\. Se reinicia .*)$'
                             % re.escape(reel_clip.TEXTO_TOPE))
            with mock.patch('agents_ai.generacion_video.crear_tarea') as crear:
                with self.assertRaises(planificador.CambioNoPermitido):
                    reel_clip.pedir(self.dueno, tercera.pk, '2', 'La taza humea')
                crear.assert_not_called()
            with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
                reel_clip.procesar_clips(ruta=CANDADO_CLIPS)
                PublicacionProgramada.objects.filter(pk__in=[primera.pk, segunda.pk]).update(
                    fecha_modificacion=timezone.now() - timedelta(days=2))
                reel_cola.limpiar_videos()
        self.assertEqual(ConsumoTokenIA.objects.count(), 2)

    def test_un_generando_de_una_pieza_descartada_sigue_contando_y_consultandose(self):
        pieza = self.con_clip(self.pieza())
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(status=False)
        self.assertEqual(len(reel_clip.clips_en_curso_de(self.dueno.pk)), 1)
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')) as consultar:
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['en_curso'], 1)
        consultar.assert_called_once()

    def test_el_vencido_que_cierra_el_cron_registra_su_consumo_una_vez(self):
        from crm.models import ConsumoTokenIA
        pieza = self.con_clip(self.pieza(), inicio=time.time() - reel_clip.VENCE_SEG - 10)
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            self.assertEqual(reel_clip.procesar_clips(ruta=CANDADO_CLIPS)['errores'], 1)
            self.assertEqual(ConsumoTokenIA.objects.count(), 1)
            clip = reel_clip.clips_de(self.recargar(pieza))[0]
            self.assertEqual((clip['estado'], clip['consumo']), ('error', True))
            reel_clip.quitar(self.dueno, pieza.pk, 'c2')
            reel_clip.procesar_clips(ruta=CANDADO_CLIPS)
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)

    def test_si_el_armado_con_clips_pasa_su_tope_se_arma_sin_ellos(self):
        import subprocess as sp
        pieza = self.pieza()
        nombre = self.archivo_clip(pieza)
        pieza = self.con_clip(pieza, 2, 'listo', archivo=nombre)
        planificador.encolar_reel(self.dueno, pieza.pk)
        armar = armar_registrando(falla_con_clips=sp.TimeoutExpired('ffmpeg', 180))
        self.assertEqual(reel_cola.procesar_cola(armar=armar, ruta=base.CANDADO)['listos'], 1)
        self.assertEqual([bool(c) for c in armar.llamadas], [True, False])
        self.assertEqual(armar.topes, [reel_cola.TOPE_CON_CLIPS])
        self.assertLess(reel_cola.TOPE_CON_CLIPS + reel.TOPE_SEG + 2 * reel.GRACIA_SEG, reel_cola.LEASE.total_seconds())
        self.assertEqual(reel_clip.clips_de(self.recargar(pieza))[0]['estado'], 'error')

    def test_descarga_con_plazo_total_y_trozos_chicos(self):
        destino = os.path.join(tempfile.mkdtemp(dir=base.MEDIOS), 'c.mp4')
        sesion = mock.MagicMock()

        def lento(tamano):
            self.assertEqual(tamano, 8192)
            for _ in range(5):
                time.sleep(0.6)
                yield b'x' * 10
        respuesta = mock.MagicMock(status_code=200, headers={})
        respuesta.iter_content.side_effect = lento
        respuesta.__enter__.return_value = respuesta
        sesion.get.return_value = respuesta
        with mock.patch.object(reel_clip, 'DESCARGA_MAX_SEG', 1):
            inicio = time.monotonic()
            self.assertFalse(reel_clip.descargar(ENLACE, destino, sesion))
        self.assertLess(time.monotonic() - inicio, 2.5)
        respuesta.close.assert_called()

    def test_ffprobe_y_ffmpeg_fuerzan_el_formato_mp4_del_clip(self):
        visto = {}

        def ejecutar(orden, **opciones):
            visto['orden'] = orden
            return subprocess.CompletedProcess(orden, 0, b'{}', b'')
        reel_clip.sondear_video('/tmp/clip.mp4', ejecutar=ejecutar)
        orden = visto['orden']
        self.assertEqual(orden[orden.index('-f') + 1], 'mp4')
        self.assertLess(orden.index('-f'), orden.index('/tmp/clip.mp4'))
        from PIL import Image
        carpeta = tempfile.mkdtemp(dir=base.MEDIOS)
        rutas = []
        for i in range(3):
            ruta = os.path.join(carpeta, f'{i}.jpg')
            Image.new('RGB', (1080, 1920), (20, 40, 60)).save(ruta, 'JPEG')
            rutas.append(ruta)
        guion = {'gancho': 'G', 'frases': ['A', 'B'], 'cierre': 'C', 'marca': 'M', 'color': '#1d4ed8'}
        orden, _total = reel.comando(guion, rutas, None, os.path.join(carpeta, 'r.mp4'), carpeta, clips={1: '/x/c.mp4'})
        posicion = orden.index('/x/c.mp4')
        self.assertEqual(orden[posicion - 3:posicion], ['-f', 'mp4', '-i'])

FFMPEG = shutil.which('ffmpeg') and shutil.which('ffprobe')


@unittest.skipUnless(FFMPEG, 'Sin ffmpeg en este equipo')
class FfmpegRealTest(ClipBase):
    def test_reel_real_con_un_clip_sintetico(self):
        from PIL import Image
        carpeta = tempfile.mkdtemp(dir=base.MEDIOS)
        imagenes = []
        for i, color in enumerate(((30, 60, 120), (120, 60, 30), (30, 120, 60))):
            ruta = os.path.join(carpeta, f'{i}.jpg')
            Image.new('RGB', (1080, 1350), color).save(ruta, 'JPEG')
            imagenes.append(ruta)
        clip = os.path.join(carpeta, 'clip.mp4')
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i',
                        'testsrc=size=1280x720:rate=24:duration=5', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=5',
                        '-shortest', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', clip], check=True,
                       timeout=60)
        self.assertEqual(reel_clip.sondear_video(clip) > 4, True)
        salida = os.path.join(carpeta, 'reel.mp4')
        guion = {'gancho': 'Gancho', 'frases': ['Frase uno', 'Frase dos'], 'cierre': 'Cierre', 'marca': 'Café Aurora',
                 'color': '#1d4ed8', 'duracion': 12}
        with mock.patch.object(reel, 'PRESET', 'ultrafast'):
            total = reel.armar(guion, imagenes, None, salida, carpeta, clips={1: clip})
        datos = json.loads(subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate:format=duration',
             '-of', 'json', salida], capture_output=True, check=True, timeout=30).stdout)
        flujos = datos['streams']
        self.assertEqual([f['codec_type'] for f in flujos], ['video'])
        self.assertEqual((flujos[0]['width'], flujos[0]['height'], flujos[0]['r_frame_rate']), (1080, 1920, '30/1'))
        self.assertAlmostEqual(float(datos['format']['duration']), total, delta=0.2)
        fotograma = os.path.join(os.environ.get('REEL_CLIP_FOTOGRAMA_DIR') or carpeta, 'escena2.png')
        medio = reel.duracion_escena(3, 12) - reel.TRANSICION + 1.2
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-ss', f'{medio:.2f}', '-i', salida,
                        '-frames:v', '1', fotograma], check=True, timeout=30)
        with Image.open(fotograma) as img:
            colores = len(set(img.convert('RGB').crop((0, 0, 1080, 240)).resize((108, 24)).getdata()))
        self.assertGreater(colores, 8, 'La escena 2 debería mostrar el clip (barras de testsrc), no un fondo liso')


class MarcaEnCursoTest(ClipBase):
    """`guion['clips_en_curso']`: el cron solo recorre las piezas con algún clip generándose."""

    def recorridas(self, **opciones):
        vistas = []
        original = reel_clip.clips_de

        def espiar(pieza):
            vistas.append(pieza.pk)
            return original(pieza)
        with mock.patch.object(reel_clip, 'clips_de', side_effect=espiar):
            resumen = reel_clip.procesar_clips(ruta=CANDADO_CLIPS, **opciones)
        return set(vistas), resumen

    def test_un_borrador_viejo_con_clips_listos_no_se_recorre_y_uno_generando_si(self):
        viejo = self.con_clip(self.pieza(), estado='listo', archivo='planificador/u1/2026/01/viejo.mp4')
        PublicacionProgramada.objects.filter(pk=viejo.pk).update(fecha_modificacion=timezone.now() - timedelta(days=90))
        con_error = self.con_clip(self.pieza(), estado='error')
        nuevo = self.con_clip(self.pieza())
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, self.recargar(viejo).guion)
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, self.recargar(con_error).guion)
        self.assertIs(self.recargar(nuevo).guion[reel_clip.MARCA_EN_CURSO], True)
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')) as consultar:
            vistas, resumen = self.recorridas()
        self.assertEqual(resumen['en_curso'], 1)
        consultar.assert_called_once()
        self.assertIn(nuevo.pk, vistas)
        self.assertNotIn(viejo.pk, vistas)
        self.assertNotIn(con_error.pk, vistas)

    def test_al_terminar_la_marca_desaparece(self):
        pieza = self.con_clip(self.pieza())
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('listo', ENLACE)), \
                mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            resumen = reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=descarga(), sondear=lambda r: 7.0)
        self.assertEqual(resumen['listos'], 1)
        guion = self.recargar(pieza).guion
        self.assertEqual(guion['clips'][0]['estado'], 'listo')
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, guion)
        vistas, _resumen = self.recorridas()
        self.assertNotIn(pieza.pk, vistas)

    def test_con_dos_clips_la_marca_sigue_hasta_que_termina_el_ultimo(self):
        pieza = self.con_clip(self.con_clip(self.pieza()), 3)
        with mock.patch('agents_ai.generacion_video.consultar_tarea',
                        side_effect=lambda clave, tarea: ('listo', ENLACE) if tarea == 'tarea2' else ('en_curso', '')), \
                mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            reel_clip.procesar_clips(ruta=CANDADO_CLIPS, descargar_clip=descarga(), sondear=lambda r: 7.0)
        guion = self.recargar(pieza).guion
        self.assertEqual(sorted(c['estado'] for c in guion['clips']), ['generando', 'listo'])
        self.assertIs(guion[reel_clip.MARCA_EN_CURSO], True)

    def test_pedir_la_pone_y_descartar_y_quitar_la_sacan(self):
        from crm.models import PerfilNegocioIA
        perfil = PerfilNegocioIA.objects.create(usuario=self.dueno)
        pieza = self.pieza()
        with mock.patch('whatsapp.reel_clip.disponibilidad', return_value=(perfil, self.clave, '')), \
                mock.patch('agents_ai.generacion_video.crear_tarea', return_value='tarea-nueva'):
            reel_clip.pedir(self.dueno, pieza.pk, '2', 'La taza humea')
        self.assertIs(self.recargar(pieza).guion[reel_clip.MARCA_EN_CURSO], True)
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'), self.captureOnCommitCallbacks(execute=True):
            planificador.descartar(self.dueno, pieza.pk)
        guion = PublicacionProgramada.objects.get(pk=pieza.pk).guion
        self.assertEqual(guion['clips'][0]['estado'], 'error')
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, guion)
        vencida = self.con_clip(self.pieza(), inicio=time.time() - reel_clip.VENCE_SEG - 10)
        with mock.patch('crm.alertas_consumo.verificar_alerta_consumo'):
            reel_clip.quitar(self.dueno, vencida.pk, 'c2')
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, self.recargar(vencida).guion)

    def test_editar_el_reel_conserva_la_marca_y_una_marca_suelta_se_limpia(self):
        pieza = self.con_clip(self.pieza())
        form = self.formulario(pieza, gancho='Otro gancho')
        self.assertTrue(form.is_valid(), form.errors)
        with self.captureOnCommitCallbacks(execute=True):
            planificador.guardar(form, self.dueno, pieza)
        guion = self.recargar(pieza).guion
        self.assertEqual((guion['gancho'], guion[reel_clip.MARCA_EN_CURSO]), ('Otro gancho', True))
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, reel_clip.con_marca(guion, []))
        suelta = self.con_clip(self.pieza(), estado='listo')
        PublicacionProgramada.objects.filter(pk=suelta.pk).update(
            guion=dict(self.recargar(suelta).guion, **{reel_clip.MARCA_EN_CURSO: True}))
        with mock.patch('agents_ai.generacion_video.consultar_tarea', return_value=('en_curso', '')) as consultar:
            vistas, resumen = self.recorridas()
        self.assertEqual((consultar.call_count, resumen['en_curso']), (1, 1))
        self.assertEqual(vistas, {pieza.pk, suelta.pk})
        self.assertNotIn(reel_clip.MARCA_EN_CURSO, self.recargar(suelta).guion)
        self.assertEqual(reel_clip.clips_de(self.recargar(suelta))[0]['estado'], 'listo')
