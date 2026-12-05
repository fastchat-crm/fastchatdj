"""Pruebas de aplicar y deshacer del Constructor con IA (lote C1a): "Esto es lo que pasará", todo o nada, doble
aplicar, etiqueta desactivada que se reactiva, cambio entre la revisión y el aplicar, Deshacer con lo usado y lo
editado a mano, IDOR con el paquete de otro cliente y permisos del asesor. Sin IA. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py crm.test_constructor_aplicar
"""
import json
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import TestCase  # noqa: E402

from crm.constructor import aplicar, generar  # noqa: E402
from crm.constructor.acceso import (ErrorConstructor, PaqueteNoEncontrado, SinPermiso, acceso,  # noqa: E402
                                    paquete_de)
from crm.test_constructor_generar import crear_cliente  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        self.c = crear_cliente(self._testMethodName[5:20])
        self.paquete = generar.preparar(self.c.dueno, 'restaurante', 'plantilla', solo_plantilla=True)['paquete']

    def elemento(self, tipo, nombre):
        return next(e for e in self.paquete.elementos.filter(status=True, tipo=tipo)
                    if nombre in (e.propuesta.get('nombre'), e.propuesta.get('titulo')))


class ResumenTest(_Base):
    def test_esto_es_lo_que_pasara_sin_escribir(self):
        from crm.models import ElementoConstructor
        antes = list(ElementoConstructor.objects.values_list('pk', 'marcado', 'objeto_id'))
        datos = aplicar.resumen(self.paquete)
        self.assertEqual(antes, list(ElementoConstructor.objects.values_list('pk', 'marcado', 'objeto_id')))
        self.assertEqual(datos['totales'], {'crear': 11, 'cambiar': 0, 'reutilizar': 0, 'reactivar': 0})
        self.assertEqual(datos['texto'], 'Se crearán 11 cosas y no cambiará nada de lo tuyo. '
                                         'Nada responderá a tus clientes hasta que tú lo enciendas.')
        self.assertEqual(list(datos['partes']), ['etiquetas', 'ventas', 'respuestas'])
        pipeline = datos['partes']['ventas'][0]
        self.assertEqual((pipeline['etiqueta'], pipeline['evidencia']['cita']), ('Nuevo', 'Plantilla de Restaurante'))
        self.assertTrue(pipeline['detalle'].startswith('Etapas: Consulta → Menú enviado'))
        texto = json.dumps(datos, ensure_ascii=False)
        for secreto in ('modelo', 'tokens', 'clave', 'costo'):
            self.assertNotIn(f'"{secreto}', texto)


class AplicarTest(_Base):
    def test_aplica_lo_marcado_a_nombre_del_dueno(self):
        from whatsapp.models import EtiquetaContacto, PipelineVenta, RespuestaRapidaGlobal, RespuestaRapidaSesion
        aplicar.marcar(self.paquete, self.c.dueno, self.elemento('etiqueta', 'Evento').pk, False)
        resultado = aplicar.aplicar(self.paquete, self.c.supervisor)
        self.assertTrue(resultado['aplicado'])
        self.assertEqual(resultado['totales']['crear'], 10)
        self.assertEqual(self.paquete.estado, 'aplicado')
        self.assertEqual((self.paquete.aplicado_por, len(self.paquete.huella)), (self.c.supervisor, 64))
        self.assertEqual(set(EtiquetaContacto.objects.filter(status=True).values_list('nombre', flat=True)),
                         {'Cliente frecuente', 'Reserva', 'Pedido a domicilio'})
        self.assertEqual(set(EtiquetaContacto.objects.values_list('usuario_creacion_id', flat=True)), {self.c.dueno.pk})
        pipeline = PipelineVenta.objects.get()
        self.assertEqual((pipeline.usuario_creacion_id, pipeline.etapas.count()), (self.c.dueno.pk, 5))
        self.assertTrue(pipeline.etapas.filter(es_ganado=True, nombre='Ganado').exists())
        self.assertEqual(RespuestaRapidaSesion.objects.filter(sesion=self.c.sesion).count(), 6)
        self.assertFalse(RespuestaRapidaGlobal.objects.exists())
        aplicado = self.elemento('pipeline', pipeline.nombre)
        self.assertEqual((aplicado.objeto_id, len(aplicado.huella_aplicada)), (pipeline.pk, 64))
        self.assertIsNone(self.elemento('etiqueta', 'Evento').objeto_id)

    def test_todo_o_nada(self):
        from whatsapp.models import EtiquetaContacto, PipelineVenta, RespuestaRapidaSesion
        original = aplicar._aplicar_uno

        def falla_en_el_pipeline(elemento, dueno_id, usuario):
            if elemento.tipo == 'pipeline':
                raise RuntimeError('falla simulada')
            return original(elemento, dueno_id, usuario)
        with mock.patch.object(aplicar, '_aplicar_uno', side_effect=falla_en_el_pipeline):
            with self.assertRaises(ErrorConstructor) as caso:
                aplicar.aplicar(self.paquete, self.c.dueno)
        self.assertIn('No se pudo aplicar «Reservas y pedidos»', str(caso.exception))
        self.assertFalse(EtiquetaContacto.objects.exists())
        self.assertFalse(PipelineVenta.objects.exists() or RespuestaRapidaSesion.objects.exists())
        self.paquete.refresh_from_db()
        self.assertEqual(self.paquete.estado, 'borrador')
        self.assertFalse(self.paquete.elementos.filter(objeto_id__isnull=False).exists())

    def test_doble_aplicar_no_hace_nada(self):
        from whatsapp.models import EtiquetaContacto
        copia = type(self.paquete).objects.get(pk=self.paquete.pk)
        aplicar.aplicar(self.paquete, self.c.dueno)
        segunda = aplicar.aplicar(copia, self.c.dueno)
        self.assertEqual((segunda['aplicado'], segunda['mensaje']), (False, aplicar.TEXTO_NO_PENDIENTE))
        self.assertEqual(EtiquetaContacto.objects.count(), 4)

    def test_etiqueta_desactivada_se_reactiva_y_deshacer_la_apaga(self):
        from whatsapp.models import EtiquetaContacto
        vieja = EtiquetaContacto.objects.create(nombre='Evento', color='#111111', usuario_creacion=self.c.dueno)
        EtiquetaContacto.objects.filter(pk=vieja.pk).update(status=False)
        paquete = generar.preparar(self.c.dueno, 'restaurante', 'plantilla', solo_plantilla=True)['paquete']
        aplicar.aplicar(paquete, self.c.dueno)
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.color), (True, '#6f42c1'))
        self.assertEqual(EtiquetaContacto.objects.filter(nombre='Evento').count(), 1)
        aplicar.deshacer(paquete, self.c.dueno)
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.color), (False, '#111111'))

    def test_cambio_entre_revision_y_aplicar_cancela(self):
        from whatsapp.models import EtiquetaContacto, RespuestaRapidaSesion
        EtiquetaContacto.objects.create(nombre='reserva', usuario_creacion=self.c.dueno)
        with self.assertRaises(aplicar.CambioDetectado) as caso:
            aplicar.aplicar(self.paquete, self.c.dueno)
        self.assertIn('«Reserva»', str(caso.exception))
        self.assertIn('Vuelve a generar la parte Etiquetas', str(caso.exception))
        self.assertEqual(EtiquetaContacto.objects.count(), 1)
        respuesta = RespuestaRapidaSesion.objects.create(sesion=self.c.sesion, titulo='Saludo', cuerpo='Hola')
        paquete = generar.preparar(self.c.dueno, 'servicios', 'plantilla', solo_plantilla=True)['paquete']
        cambio = paquete.elementos.get(accion='cambiar')
        aplicar.marcar(paquete, self.c.dueno, cambio.pk, True)
        RespuestaRapidaSesion.objects.filter(pk=respuesta.pk).update(cuerpo='Hola, editado a mano')
        with self.assertRaises(aplicar.CambioDetectado):
            aplicar.aplicar(paquete, self.c.dueno)
        respuesta.refresh_from_db()
        self.assertEqual(respuesta.cuerpo, 'Hola, editado a mano')

    def test_cambio_marcado_se_aplica_y_se_deshace(self):
        from whatsapp.models import RespuestaRapidaSesion
        respuesta = RespuestaRapidaSesion.objects.create(sesion=self.c.sesion, titulo='Saludo', cuerpo='Hola')
        paquete = generar.preparar(self.c.dueno, 'servicios', 'plantilla', solo_plantilla=True)['paquete']
        cambio = paquete.elementos.get(accion='cambiar')
        self.assertFalse(cambio.marcado)
        resumen = aplicar.resumen(paquete)
        item = next(i for i in resumen['partes']['respuestas'] if i['accion'] == 'cambiar')
        self.assertEqual((item['antes'], item['etiqueta']), ('Hola', 'Cambia'))
        aplicar.marcar(paquete, self.c.dueno, cambio.pk, True)
        aplicar.aplicar(paquete, self.c.dueno)
        respuesta.refresh_from_db()
        self.assertTrue(respuesta.cuerpo.startswith('¡Hola! Gracias por escribirnos.'))
        aplicar.deshacer(paquete, self.c.dueno)
        respuesta.refresh_from_db()
        self.assertEqual((respuesta.cuerpo, respuesta.status), ('Hola', True))


class DeshacerTest(_Base):
    def test_deshacer_respeta_lo_usado_y_lo_editado(self):
        from whatsapp.models import (Contacto, ConversacionEnPipeline, ConversacionWhatsApp, EtiquetaContacto,
                                     PipelineVenta, RespuestaRapidaSesion)
        aplicar.aplicar(self.paquete, self.c.dueno)
        frecuente = EtiquetaContacto.objects.get(nombre='Cliente frecuente')
        for n in range(40):
            Contacto.objects.create(sesion=self.c.sesion, contacto_numero=f'59399{n:05d}', from_number=f'59399{n:05d}').etiquetas.add(frecuente)
        reserva = EtiquetaContacto.objects.get(nombre='Reserva')
        reserva.color = '#000000'
        reserva.save()
        pipeline = PipelineVenta.objects.get()
        conversacion = ConversacionWhatsApp.objects.create(contacto=Contacto.objects.first())
        ConversacionEnPipeline.objects.create(conversacion=conversacion, etapa=pipeline.etapas.first())
        plan = aplicar.resumen_deshacer(self.paquete)
        motivos = {i['titulo']: (i['accion'], i['marcado'], i['motivo']) for i in plan['elementos']}
        self.assertEqual(motivos['Cliente frecuente'],
                         ('se_queda', False, 'Esta etiqueta ya la tienen 40 contactos; no se quitó.'))
        self.assertEqual(motivos['Reserva'], ('se_queda', False, 'Lo cambiaste después; no se tocó.'))
        self.assertEqual(motivos[pipeline.nombre], ('se_queda', False, 'Este pipeline ya tiene 1 tarjeta; no se quitó.'))
        self.assertEqual(motivos['Evento'][0], 'quitar')
        self.assertEqual(plan['totales'], {'quitar': 8, 'restaurar': 0, 'se_queda': 3})
        self.assertEqual([i['parte'] for i in plan['elementos']][:2], ['respuestas', 'respuestas'])
        resultado = aplicar.deshacer(self.paquete, self.c.supervisor)
        self.assertTrue(resultado['deshecho'])
        self.assertEqual(len(resultado['se_quedan']), 3)
        self.assertEqual(self.paquete.estado, 'deshecho')
        self.assertEqual(self.paquete.deshecho_por, self.c.supervisor)
        self.assertEqual(set(EtiquetaContacto.objects.filter(status=True).values_list('nombre', flat=True)),
                         {'Cliente frecuente', 'Reserva'})
        self.assertEqual(EtiquetaContacto.objects.count(), 4)
        self.assertTrue(PipelineVenta.objects.get().status)
        self.assertFalse(RespuestaRapidaSesion.objects.filter(status=True).exists())
        self.assertEqual(aplicar.deshacer(self.paquete, self.c.dueno)['deshecho'], False)

    def test_deshacer_un_borrador_no_hace_nada(self):
        self.assertEqual(aplicar.deshacer(self.paquete, self.c.dueno)['mensaje'], aplicar.TEXTO_NO_APLICADO)


class PermisosTest(_Base):
    def test_roles(self):
        self.assertEqual({k: acceso(self.c.dueno)[k] for k in ('rol', 'puede_cambiar')},
                         {'rol': 'dueno', 'puede_cambiar': True})
        self.assertEqual({k: acceso(self.c.supervisor)[k] for k in ('rol', 'puede_cambiar', 'perfil')},
                         {'rol': 'supervisor', 'puede_cambiar': True, 'perfil': self.c.perfil})
        self.assertEqual({k: acceso(self.c.asesor)[k] for k in ('rol', 'puede_ver', 'puede_cambiar')},
                         {'rol': 'asesor', 'puede_ver': True, 'puede_cambiar': False})

    def test_asesor_ve_pero_no_aplica_ni_deshace_ni_marca(self):
        from whatsapp.models import EtiquetaContacto
        visto = paquete_de(self.c.asesor, self.paquete.pk)
        self.assertEqual(aplicar.resumen(visto)['totales']['crear'], 11)
        for funcion in (lambda: aplicar.aplicar(visto, self.c.asesor),
                        lambda: aplicar.marcar(visto, self.c.asesor, visto.elementos.first().pk, False),
                        lambda: aplicar.descartar(visto, self.c.asesor)):
            with self.assertRaises(SinPermiso):
                funcion()
        self.assertFalse(EtiquetaContacto.objects.exists())
        aplicar.aplicar(visto, self.c.dueno)
        with self.assertRaises(SinPermiso):
            aplicar.deshacer(visto, self.c.asesor)

    def test_paquete_de_otro_cliente_responde_como_inexistente(self):
        otro = crear_cliente('ajeno')
        mensajes = set()
        for pk in (self.paquete.pk, 999999, 'abc', '../1', ''):
            with self.assertRaises(PaqueteNoEncontrado) as caso:
                paquete_de(otro.dueno, pk)
            mensajes.add(str(caso.exception))
        self.assertEqual(mensajes, {'No encontramos ese borrador.'})
        with self.assertRaises(PaqueteNoEncontrado):
            paquete_de(otro.supervisor, self.paquete.pk)
        with self.assertRaises(SinPermiso):
            aplicar.aplicar(self.paquete, otro.dueno)
        self.assertEqual(paquete_de(self.c.supervisor, str(self.paquete.pk)), self.paquete)

    def test_descartar(self):
        self.assertTrue(aplicar.descartar(self.paquete, self.c.dueno))
        self.assertEqual(self.paquete.estado, 'descartado')
        self.assertEqual(aplicar.aplicar(self.paquete, self.c.dueno)['aplicado'], False)


class RevisionC1aTest(_Base):
    """Correcciones de la revisión de C1a."""

    def test_cambio_desmarcado_no_sale_al_deshacer_ni_como_aplicado(self):
        from whatsapp.models import RespuestaRapidaSesion
        respuesta = RespuestaRapidaSesion.objects.create(sesion=self.c.sesion, titulo='Saludo', cuerpo='Hola')
        paquete = generar.preparar(self.c.dueno, 'servicios', 'plantilla', solo_plantilla=True)['paquete']
        cambio = paquete.elementos.get(accion='cambiar')
        self.assertFalse(cambio.marcado)
        aplicar.aplicar(paquete, self.c.dueno)
        item = next(i for i in aplicar.resumen(paquete)['partes']['respuestas'] if i['id'] == cambio.pk)
        self.assertFalse(item['aplicado'])
        self.assertNotIn(cambio.pk, [i['id'] for i in aplicar.resumen_deshacer(paquete)['elementos']])
        resultado = aplicar.deshacer(paquete, self.c.dueno)
        self.assertNotIn('Saludo', [s['titulo'] for s in resultado['se_quedan']])
        respuesta.refresh_from_db()
        self.assertEqual((respuesta.cuerpo, respuesta.status), ('Hola', True))

    def test_marcar_un_paquete_ya_aplicado_no_toca_las_filas(self):
        viejo = type(self.paquete).objects.get(pk=self.paquete.pk)
        aplicar.aplicar(self.paquete, self.c.dueno)
        elemento = self.paquete.elementos.exclude(huella_aplicada='').first()
        antes = (elemento.objeto_id, elemento.huella_aplicada, elemento.marcado)
        with self.assertRaises(ErrorConstructor):
            aplicar.marcar(viejo, self.c.dueno, elemento.pk, False)
        elemento.refresh_from_db()
        self.assertEqual((elemento.objeto_id, elemento.huella_aplicada, elemento.marcado), antes)

    def test_etiqueta_reactivada_con_contactos_vuelve_a_desactivarse(self):
        from whatsapp.models import Contacto, EtiquetaContacto
        vieja = EtiquetaContacto.objects.create(nombre='Evento', color='#111111', usuario_creacion=self.c.dueno)
        EtiquetaContacto.objects.filter(pk=vieja.pk).update(status=False)
        Contacto.objects.create(sesion=self.c.sesion, contacto_numero='593990000001',
                                from_number='593990000001').etiquetas.add(vieja)
        paquete = generar.preparar(self.c.dueno, 'restaurante', 'plantilla', solo_plantilla=True)['paquete']
        aplicar.aplicar(paquete, self.c.dueno)
        plan = {i['titulo']: i['accion'] for i in aplicar.resumen_deshacer(paquete)['elementos']}
        self.assertEqual(plan['Evento'], 'restaurar')
        aplicar.deshacer(paquete, self.c.dueno)
        vieja.refresh_from_db()
        self.assertEqual((vieja.status, vieja.color), (False, '#111111'))
