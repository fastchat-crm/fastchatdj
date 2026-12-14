"""Lote 7 del Asistente IA, «Reglas útiles» (`.ai/docs/propuesta_asistente_ia.md` §20):

- Reglas listas para usar armadas con las etiquetas y el embudo de la organización (no con los de otra), con «Esto
  es lo que pasará», «Probar» que no toca nada y encender o apagar.
- «El cliente escribió» y «El asesor respondió» por WhatsApp QR (Baileys) y por Meta (bandeja, teléfono y eco de la
  app) hasta el paso de la regla: etiquetar, mover el negocio, pasar a un asesor y devolver al bot (caminos únicos
  del lote 6).
- En «Sugerir» los pasos que escriben quedan como propuesta y el asesor la aprueba en la bandeja.
- Una regla nunca corre con los datos de otra organización. Etiquetar y mover el negocio como acciones del asistente.

  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
      /home/fastchat/staging_diseno/correr_pruebas.py automatizacion.test_reglas_utiles
"""
import os
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from automatizacion import motor  # noqa: E402

DISPARAR = motor.disparar

from django.test import Client  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from automatizacion import reglas  # noqa: E402
from automatizacion.models import AccionAutomatizacion, Automatizacion, EjecucionAutomatizacion  # noqa: E402
from crm import acciones_asistente as acciones  # noqa: E402
from crm.funciones_asistente import poner_sugerir  # noqa: E402
from seguridad import perfiles  # noqa: E402
from whatsapp import funciones_atencion as atencion  # noqa: E402
from whatsapp import meta_webhook_view as meta_mod  # noqa: E402
from whatsapp import webhook_baileys_view as baileys_mod  # noqa: E402
from whatsapp.models import (ConversacionEnPipeline, EtapaPipeline, EtiquetaContacto, MensajeWhatsApp,  # noqa: E402
                             PipelineVenta, SesionWhatsApp, TrazaMensajeIA)
from whatsapp.test_motor_un_camino import Base  # noqa: E402

RUTA = '/automatizacion/'


class ConReglas(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.interesado = EtiquetaContacto.objects.create(nombre='Interesado', usuario_creacion=cls.dueno)
        cls.pipeline = PipelineVenta.objects.create(nombre='Ventas ópticas', es_default=True, usuario_creacion=cls.dueno)
        cls.nuevo = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Nuevo Lead', orden=1)
        cls.cotizado = EtapaPipeline.objects.create(pipeline=cls.pipeline, nombre='Cotización Enviada', orden=2)
        cls.otro = Usuario.objects.create_user(username='otro_r7', password='x', is_staff=True)
        SesionWhatsApp.objects.create(nombre='Otra', numero='593990009999', session_id='r7-otra', proveedor='baileys',
                                      usuario=cls.otro, estado='conectado', modo_bot='ia')
        otro_pipeline = PipelineVenta.objects.create(nombre='Embudo ajeno', es_default=True, usuario_creacion=cls.otro)
        cls.etapa_ajena = EtapaPipeline.objects.create(pipeline=otro_pipeline, nombre='Etapa ajena', orden=1)
        EtapaPipeline.objects.create(pipeline=otro_pipeline, nombre='Otra ajena', orden=2)
        cls.etiqueta_ajena = EtiquetaContacto.objects.create(nombre='Ajena', usuario_creacion=cls.otro)

    def setUp(self):
        super().setUp()
        parche = mock.patch('automatizacion.motor.disparar', DISPARAR)
        parche.start()
        self.addCleanup(parche.stop)
        self.dueno_obj = Usuario.objects.get(pk=self.dueno.pk)

    def encender(self, clave):
        return reglas.encender_plantilla(self.dueno_obj, clave)

    def correr(self):
        return motor.procesar_pendientes()

    def cliente(self):
        cliente = Client()
        cliente.force_login(self.dueno_obj)
        sesion = cliente.session
        sesion[perfiles.CLAVE_SESION] = perfiles.CLIENTE
        sesion.save()
        return cliente


class PlantillasTest(ConReglas):
    def test_se_arman_con_los_datos_de_la_organizacion(self):
        plantillas = {p['clave']: p for p in reglas.plantillas_para(self.dueno.pk)}
        self.assertEqual(set(plantillas), {'precio_interesado', 'pide_asesor', 'reclamo_soporte', 'quiere_cita',
                                           'asesor_al_embudo', 'cotizacion_enviada'})
        self.assertIn('«Nuevo Lead»', plantillas['asesor_al_embudo']['nombre'])
        self.assertIn('«Cotización Enviada»', plantillas['cotizacion_enviada']['nombre'])
        self.assertIn('Agrega la etiqueta «Interesado» al contacto.', plantillas['precio_interesado']['que_pasara'])
        self.assertIn(reglas.NOTA_SUGERIR, plantillas['precio_interesado']['que_pasara'])
        self.assertTrue(any('se crea al encenderla' in linea for linea in plantillas['reclamo_soporte']['que_pasara']))
        texto = str(plantillas)
        self.assertNotIn('Embudo ajeno', texto)
        self.assertNotIn('Etapa ajena', texto)
        ajenas = {p['clave']: p for p in reglas.plantillas_para(self.otro.pk)}
        self.assertIn('Embudo ajeno', str(ajenas))
        self.assertNotIn('Ventas ópticas', str(ajenas))

    def test_sin_embudo_las_de_embudo_dicen_que_falta(self):
        nuevo = Usuario.objects.create_user(username='sin_embudo', password='x')
        plantillas = {p['clave']: p for p in reglas.plantillas_para(nuevo.pk)}
        self.assertTrue(plantillas['cotizacion_enviada']['falta'])
        with self.assertRaises(reglas.ErrorRegla):
            reglas.encender_plantilla(nuevo, 'cotizacion_enviada')

    def test_encender_crea_la_regla_y_la_etiqueta_y_apagar_la_conserva(self):
        regla = self.encender('reclamo_soporte')
        self.assertEqual((regla.evento, regla.activo, regla.usuario_id), ('mensaje_recibido', True, self.dueno.pk))
        self.assertTrue(EtiquetaContacto.objects.filter(nombre='Soporte', usuario_creacion=self.dueno).exists())
        Automatizacion.objects.filter(pk=regla.pk).update(activo=False)
        self.assertEqual(self.encender('reclamo_soporte').pk, regla.pk)
        self.assertEqual(Automatizacion.objects.filter(status=True).count(), 1)

    def test_probar_simula_y_no_escribe_nada(self):
        regla = self.encender('precio_interesado')
        antes = (EjecucionAutomatizacion.objects.count(), TrazaMensajeIA.objects.count(),
                 EtiquetaContacto.objects.count(), MensajeWhatsApp.objects.count())
        si = reglas.probar(regla, 'hola, ¿cuánto cuesta el examen?')
        no = reglas.probar(regla, 'buenos días')
        plantilla = reglas.probar_plantilla(self.dueno.pk, 'cotizacion_enviada', 'te paso la cotización')
        self.assertEqual((si['se_activa'], no['se_activa'], plantilla['se_activa']), (True, False, True))
        self.assertEqual(si['lineas'], ['Agrega la etiqueta «Interesado» al contacto.'])
        self.assertIn('«Nuevo Lead»', plantilla['lineas'][0])
        self.assertEqual(antes, (EjecucionAutomatizacion.objects.count(), TrazaMensajeIA.objects.count(),
                                 EtiquetaContacto.objects.count(), MensajeWhatsApp.objects.count()))


class ClienteEscribioTest(ConReglas):
    def test_etiqueta_cuando_pregunta_el_precio_en_qr_y_meta(self):
        self.encender('precio_interesado')
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                numero = self.numero()
                self.entrante(sesion, f'P-{numero}', texto='buenas', numero=numero)
                self.entrante(sesion, f'Q-{numero}', texto='¿Cuánto cuesta el examen?', numero=numero)
                self.assertEqual(self.correr()['completadas'], 1)
                contacto = self.conversacion_de(sesion, numero).contacto
                self.assertEqual(list(contacto.etiquetas.values_list('nombre', flat=True)), ['Interesado'])

    def test_pasa_a_un_asesor_por_el_camino_unico_y_sin_asesores_el_bot_sigue(self):
        self.encender('pide_asesor')
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                numero = self.numero()
                self.entrante(sesion, f'A-{numero}', texto='quiero hablar con un asesor', numero=numero)
                with mock.patch('whatsapp.funciones_atencion.pasar_a_humano', wraps=atencion.pasar_a_humano) as espia:
                    self.correr()
                espia.assert_called_once()
                conv = self.conversacion_de(sesion, numero)
                self.assertEqual((conv.asignado_a_id, conv.ai_activo), (None, True))
                self.asesor(sesion)
                numero = self.numero()
                self.entrante(sesion, f'B-{numero}', texto='¿me pasas con una persona?', numero=numero)
                self.correr()
                conv = self.conversacion_de(sesion, numero)
                self.assertEqual((conv.asignado_a_id, conv.ai_activo), (self.ana.pk, False))

    def test_devolver_al_bot_por_el_camino_unico(self):
        regla = Automatizacion.objects.create(usuario=self.dueno, nombre='Vuelve', evento='mensaje_recibido',
                                              condiciones=[{'campo': 'texto', 'operador': 'contiene', 'valor': 'bot'}])
        AccionAutomatizacion.objects.create(automatizacion=regla, tipo='devolver_al_bot', orden=0)
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        conv.ai_activo = False
        conv.save(update_fields=['ai_activo'])
        self.entrante(self.qr, f'B-{numero}', texto='quiero el bot', numero=numero)
        with mock.patch('whatsapp.funciones_atencion.devolver_al_bot', wraps=atencion.devolver_al_bot) as espia:
            self.correr()
        espia.assert_called_once()
        conv.refresh_from_db()
        self.assertTrue(conv.ai_activo)


class AsesorRespondioTest(ConReglas):
    def respuesta_qr(self, conv, mid, texto):
        evento = {'id': mid, 'from': conv.contacto.from_number, 'fromMe': True, 'message': {'conversation': texto},
                  'origen': 'telefono'}
        baileys_mod.process_sent_message(SesionWhatsApp.objects.get(pk=self.qr.pk), evento,
                                         mock.Mock(group_send=mock.AsyncMock()))

    def eco_meta(self, numero, mid, texto):
        valor = {'message_echoes': [{'id': mid, 'to': numero.split('@')[0], 'type': 'text', 'text': {'body': texto}}]}
        with mock.patch.object(meta_mod, 'get_channel_layer', return_value=mock.Mock()):
            meta_mod._procesar_eco_smb(valor, SesionWhatsApp.objects.get(pk=self.meta.pk))

    def test_al_embudo_la_primera_vez_y_luego_cotizacion_en_qr_y_meta(self):
        self.encender('asesor_al_embudo')
        self.encender('cotizacion_enviada')
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                numero = self.numero()
                self.entrante(sesion, f'A-{numero}', texto='hola', numero=numero)
                conv = self.conversacion_de(sesion, numero)
                responder = (lambda mid, texto: self.respuesta_qr(conv, mid, texto)) if sesion.proveedor == 'baileys' \
                    else (lambda mid, texto: self.eco_meta(numero, mid, texto))
                responder(f'R1-{numero}', 'Hola, soy Ana')
                self.correr()
                card = ConversacionEnPipeline.objects.get(conversacion=conv)
                self.assertEqual(card.etapa_id, self.nuevo.pk)
                responder(f'R2-{numero}', 'Te paso la cotización: 45 dólares')
                self.correr()
                card.refresh_from_db()
                self.assertEqual(card.etapa_id, self.cotizado.pk)
                self.assertEqual(ConversacionEnPipeline.objects.filter(conversacion=conv).count(), 1)

    def test_desde_la_bandeja(self):
        self.encender('asesor_al_embudo')
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        with mock.patch('whatsapp.view_conversaciones.log'), \
                mock.patch('whatsapp.view_conversaciones.get_whatsapp_service', return_value=self.servicio):
            r = self.cliente().post('/conversaciones/whatsapp/abiertas/', {
                'action': 'send', 'pk': conv.pk, 'mensaje': 'Hola, te ayudo'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.correr()
        self.assertEqual(ConversacionEnPipeline.objects.get(conversacion=conv).etapa_id, self.nuevo.pk)


class SugerirTest(ConReglas):
    def test_en_sugerir_queda_propuesta_y_el_asesor_la_aprueba(self):
        self.encender('precio_interesado')
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                poner_sugerir(SesionWhatsApp.objects.get(pk=sesion.pk), True)
                numero = self.numero()
                self.entrante(sesion, f'P-{numero}', texto='¿precio de los lentes?', numero=numero)
                self.correr()
                conv = self.conversacion_de(sesion, numero)
                self.assertFalse(conv.contacto.etiquetas.exists())
                propuestas = atencion.propuestas_pendientes(conv)
                self.assertEqual(len(propuestas), 1)
                self.assertIn('Agrega la etiqueta «Interesado»', propuestas[0]['texto'])
                atencion.resolver_propuesta(conv, propuestas[0]['id'], True)
                self.assertEqual(list(conv.contacto.etiquetas.values_list('nombre', flat=True)), ['Interesado'])
                self.assertEqual(atencion.propuestas_pendientes(conv), [])


class AlcanceTest(ConReglas):
    def test_una_regla_nunca_corre_con_datos_de_otra_organizacion(self):
        ajena = Automatizacion.objects.create(usuario=self.otro, nombre='Ajena', evento='mensaje_recibido')
        AccionAutomatizacion.objects.create(automatizacion=ajena, tipo='agregar_etiqueta',
                                            parametros={'etiqueta': 'Ajena'}, orden=0)
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        self.assertFalse(EjecucionAutomatizacion.objects.filter(automatizacion=ajena).exists())
        propia = Automatizacion.objects.create(usuario=self.dueno, nombre='Mover', evento='mensaje_recibido')
        AccionAutomatizacion.objects.create(automatizacion=propia, tipo='mover_negocio',
                                            parametros={'etapa_id': self.etapa_ajena.pk}, orden=0)
        self.entrante(self.qr, f'B-{numero}', texto='otra vez', numero=numero)
        self.correr()
        self.assertFalse(ConversacionEnPipeline.objects.filter(etapa=self.etapa_ajena).exists())

    def test_la_pantalla_solo_ofrece_lo_propio_y_valida_la_etapa(self):
        cliente = self.cliente()
        html = cliente.get(RUTA).content.decode()
        for texto in ('Reglas listas para usar', 'id="autListas"', 'Nuevo Lead', '/static/js/automatizacion/reglas_utiles.js'):
            self.assertIn(texto, html)
        tarjetas = cliente.get(RUTA, {'action': 'reglas_listas'}).json()['html']
        for texto in ('Esto es lo que pasará', 'Etiquetar como «Interesado»', 'data-plantilla-encender="precio_interesado"'):
            self.assertIn(texto, tarjetas)
        self.assertNotIn('Etapa ajena', html + tarjetas)
        self.assertNotIn('Embudo ajeno', html + tarjetas)
        with mock.patch('automatizacion.view_automatizaciones.log'):
            r = cliente.post(RUTA, {'action': 'plantilla_encender', 'clave': 'precio_interesado'}).json()
        self.assertFalse(r['error'])
        regla = Automatizacion.objects.get(status=True)
        r = cliente.post(RUTA, {'action': 'regla_probar', 'pk': regla.pk, 'texto': '¿cuánto vale?'}).json()
        self.assertTrue(r['se_activa'])
        r = cliente.post(RUTA, {'action': 'add_accion', 'automatizacion_id': regla.pk, 'tipo': 'mover_negocio',
                                'parametros': '{"etapa_id": %d}' % self.etapa_ajena.pk}).json()
        self.assertTrue(r['error'])
        r = cliente.post(RUTA, {'action': 'add_accion', 'automatizacion_id': regla.pk, 'tipo': 'mover_negocio',
                                'parametros': '{"etapa_id": %d}' % self.cotizado.pk}).json()
        self.assertFalse(r['error'])


class AccionesDelAsistenteTest(ConReglas):
    def test_etiquetar_y_mover_como_acciones_del_asistente(self):
        etiquetar = acciones.guardar_accion(self.agente, {'tipo': 'etiquetar', 'etiqueta_id': self.interesado.pk},
                                            self.dueno_obj, False)
        mover = acciones.guardar_accion(self.agente, {'tipo': 'mover_negocio', 'etapa_id': self.cotizado.pk},
                                        self.dueno_obj, False)
        with self.assertRaises(acciones.ErrorAccion):
            acciones.guardar_accion(self.agente, {'tipo': 'etiquetar', 'etiqueta_id': self.etiqueta_ajena.pk},
                                    self.dueno_obj, False)
        with self.assertRaises(acciones.ErrorAccion):
            acciones.guardar_accion(self.agente, {'tipo': 'mover_negocio', 'etapa_id': self.etapa_ajena.pk},
                                    self.dueno_obj, False)
        self.assertIn('Agrega la etiqueta «Interesado» al contacto. Si ya la tiene, no pasa nada.',
                      acciones.que_pasara(etiquetar))
        numero = self.numero()
        self.entrante(self.meta, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.meta, numero)
        self.assertIn('Listo', acciones.ejecutar_accion(etiquetar, {}, conv))
        self.assertIn('Listo', acciones.ejecutar_accion(mover, {}, conv))
        self.assertEqual(list(conv.contacto.etiquetas.values_list('nombre', flat=True)), ['Interesado'])
        self.assertEqual(ConversacionEnPipeline.objects.get(conversacion=conv).etapa_id, self.cotizado.pk)
        poner_sugerir(SesionWhatsApp.objects.get(pk=self.qr.pk), True)
        numero = self.numero()
        self.entrante(self.qr, f'B-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        self.assertTrue(acciones.ejecutar_accion(etiquetar, {}, conv).startswith('PROPUESTA'))
        self.assertFalse(conv.contacto.etiquetas.exists())


class SinReglasSinConsultasTest(ConReglas):
    def test_sin_reglas_que_escuchen_el_mensaje_no_consulta_la_base_y_al_encender_una_corre(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        contexto = {'conversacion_id': 1, 'texto': '¿precio?'}
        motor.disparar('mensaje_recibido', contexto, usuario=self.dueno.pk)
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(motor.disparar('mensaje_recibido', contexto, usuario=self.dueno.pk), 0)
        self.assertEqual(len(consultas), 0)
        self.encender('precio_interesado')
        self.assertEqual(motor.disparar('mensaje_recibido', contexto, usuario=self.dueno.pk), 1)


class EnPalabrasTest(ConReglas):
    def test_la_condicion_usa_el_nombre_del_campo_del_disparador(self):
        cliente = reglas.que_pasara(self.encender('precio_interesado'))[0]
        asesor = reglas.que_pasara(self.encender('cotizacion_enviada'))[0]
        self.assertTrue(cliente.startswith('Cuándo: El cliente escribió, si lo que escribió el cliente contiene'), cliente)
        self.assertTrue(asesor.startswith('Cuándo: El asesor respondió, si lo que escribió el asesor contiene'), asesor)


class AsesorRespondioSinReglasTest(ConReglas):
    def test_sin_reglas_que_escuchen_la_respuesta_del_asesor_no_consulta_la_base(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        mensaje = MensajeWhatsApp.objects.create(conversacion=conv, remitente=self.qr.numero, mensaje='Hola, soy Ana',
                                                 fecha=conv.contacto.fecha_ultimo_mensaje, agente=self.ana)
        motor.eventos_con_reglas()
        with CaptureQueriesContext(connection) as consultas, \
                mock.patch('automatizacion.motor.disparar', wraps=DISPARAR) as disparar:
            atencion.avisar_respuesta_del_asesor(conv, mensaje, 'bandeja')
        self.assertEqual(len(consultas), 0)
        disparar.assert_not_called()

    def test_con_regla_la_primera_respuesta_y_las_siguientes(self):
        self.encender('asesor_al_embudo')
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        primeras = []
        for texto in ('Hola, soy Ana', 'Te escribo de nuevo'):
            mensaje = MensajeWhatsApp.objects.create(conversacion=conv, remitente=self.qr.numero, mensaje=texto,
                                                     fecha=conv.contacto.fecha_ultimo_mensaje, agente=self.ana)
            with mock.patch('automatizacion.motor.disparar', wraps=DISPARAR) as disparar:
                atencion.avisar_respuesta_del_asesor(conv, mensaje, 'bandeja')
            primeras.append(disparar.call_args.args[1]['primera_respuesta'])
        self.assertEqual(primeras, ['si', 'no'])


class TableroGanadoTest(ConReglas):
    def test_mover_al_ganado_desde_el_tablero_dispara_las_reglas_del_dueno(self):
        ganado = EtapaPipeline.objects.create(pipeline=self.pipeline, nombre='Cerrado Ganado', orden=9, es_ganado=True)
        regla = Automatizacion.objects.create(usuario=self.dueno, nombre='Ganada', evento='oportunidad_ganada')
        AccionAutomatizacion.objects.create(automatizacion=regla, tipo='agregar_etiqueta',
                                            parametros={'etiqueta': 'Interesado'}, orden=0)
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        card = ConversacionEnPipeline.objects.create(conversacion=conv, etapa=self.nuevo, usuario_creacion=self.dueno)
        with mock.patch('whatsapp.services_capi.reportar_purchase'):
            r = self.cliente().post('/whatsapp/pipeline/', {'action': 'mover_card', 'card_id': card.pk,
                                                            'etapa_id': ganado.pk}).json()
        self.assertFalse(r['error'])
        ejecucion = EjecucionAutomatizacion.objects.get(automatizacion=regla)
        self.assertEqual((ejecucion.contexto['etapa'], ejecucion.contexto['conversacion_id']), ('Cerrado Ganado', conv.pk))


class PasosLote8Test(ConReglas):
    def regla(self, tipo, parametros=None, palabra='menu'):
        regla = Automatizacion.objects.create(usuario=self.dueno, nombre=f'Regla {tipo}', evento='mensaje_recibido',
                                              condiciones=[{'campo': 'texto', 'operador': 'contiene', 'valor': palabra}])
        AccionAutomatizacion.objects.create(automatizacion=regla, tipo=tipo, parametros=parametros or {}, orden=0)
        return regla

    def test_iniciar_menu_de_la_cuenta_y_el_elegido_en_qr_y_meta(self):
        self.regla('iniciar_menu')
        for sesion in (self.qr, self.meta):
            with self.subTest(cuenta=sesion.proveedor):
                self.ajustar(sesion, modo_bot='hibrido')
                numero = self.numero()
                self.entrante(sesion, f'A-{numero}', texto='¿y el menu?', numero=numero)
                self.salio()
                self.assertEqual(self.correr()['completadas'], 1)
                textos, botones = self.salio()
                self.assertTrue(self.vio_menu(sesion, textos, botones), (textos, botones))
        self.assertIn('Inicia el menú del chat de la cuenta', reglas.que_pasara(Automatizacion.objects.get())[1])
        elegido = reglas.describir_accion(AccionAutomatizacion(tipo='iniciar_menu',
                                                               parametros={'departamento_id': self.depto.pk}))
        self.assertIn(f'«{self.depto.nombre}»', elegido)

    def test_iniciar_menu_no_habla_con_el_bot_pausado_ni_usa_menus_ajenos(self):
        from crm.models import DepartamentoChatBot
        regla = self.regla('iniciar_menu')
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='hola', numero=numero)
        conv = self.conversacion_de(self.qr, numero)
        conv.ai_activo = False
        conv.save(update_fields=['ai_activo'])
        self.entrante(self.qr, f'B-{numero}', texto='el menu', numero=numero)
        self.salio()
        self.correr()
        self.assertEqual(self.salio(), ([], []))
        ajeno = DepartamentoChatBot.objects.create(nombre='Menú ajeno', usuario_creacion=self.otro)
        with mock.patch('automatizacion.view_automatizaciones.log'):
            r = self.cliente().post('/automatizacion/', {
                'action': 'add_accion', 'automatizacion_id': regla.pk, 'tipo': 'iniciar_menu',
                'parametros': '{"departamento_id": %d}' % ajeno.pk}).json()
        self.assertTrue(r['error'])
        paso = AccionAutomatizacion(automatizacion=regla, tipo='iniciar_menu', parametros={'departamento_id': ajeno.pk})
        self.assertEqual(motor.ejecutar_accion(paso, {'conversacion_id': conv.pk})[0], False)

    def test_pausar_el_asistente_sin_asignar_y_asignando_si_la_regla_lo_dice(self):
        self.regla('pausar_asistente', palabra='pausa')
        self.asesor(self.qr)
        numero = self.numero()
        self.entrante(self.qr, f'A-{numero}', texto='pausa por favor', numero=numero)
        with mock.patch('whatsapp.funciones_atencion.pasar_a_humano', wraps=atencion.pasar_a_humano) as espia:
            self.correr()
        self.assertEqual(espia.call_args.kwargs['motivo'], 'regla:Regla pausar_asistente')
        conv = self.conversacion_de(self.qr, numero)
        self.assertEqual((conv.ai_activo, conv.asignado_a_id), (False, None))
        Automatizacion.objects.all().update(status=False)
        self.regla('pausar_asistente', {'asignar': '1'}, palabra='asesor')
        numero = self.numero()
        self.entrante(self.qr, f'B-{numero}', texto='quiero un asesor', numero=numero)
        self.correr()
        conv = self.conversacion_de(self.qr, numero)
        self.assertEqual((conv.ai_activo, conv.asignado_a_id), (False, self.ana.pk))
        textos = reglas.que_pasara(Automatizacion.objects.get(status=True))
        self.assertIn('Además asigna un asesor disponible si no tiene uno.', textos[1])

    def test_en_sugerir_los_dos_pasos_quedan_como_propuesta(self):
        self.regla('iniciar_menu')
        poner_sugerir(SesionWhatsApp.objects.get(pk=self.meta.pk), True)
        self.ajustar(self.meta, modo_bot='hibrido')
        numero = self.numero()
        self.entrante(self.meta, f'A-{numero}', texto='el menu', numero=numero)
        self.salio()
        self.correr()
        conv = self.conversacion_de(self.meta, numero)
        self.assertEqual(self.salio(), ([], []))
        self.assertIn('Inicia el menú del chat', atencion.propuestas_pendientes(conv)[0]['texto'])
