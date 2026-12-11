"""Candados compartidos entre procesos (`whatsapp/estado_compartido.py`). Sin BD ni Redis real.

    correr_pruebas.py whatsapp.test_candados_compartidos

Un Redis falso hace de servidor común: dos "workers" que piden el mismo candado ven el
mismo estado. Para simular el segundo worker se vacía la caché de Django entre llamadas
(en producción cada proceso tiene la suya). Además se comprueba que los puntos que antes
usaban `cache.add` (una caché por proceso) ahora usan `estado_compartido.add`.
"""
import importlib
import threading
import os
import re
import time
from types import SimpleNamespace
from unittest import mock

import redis
from django.core.cache import cache
from django.test import SimpleTestCase

from whatsapp import estado_compartido

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class RedisFalso:
    """Lo que usa `estado_compartido.add` de redis-py: SET con NX y EX."""

    def __init__(self):
        self.datos = {}

    def _vigente(self, clave):
        actual = self.datos.get(clave)
        if actual is None or actual[1] <= time.monotonic():
            return None
        return actual

    def set(self, clave, valor, ex=None, nx=False):
        if nx and self._vigente(clave) is not None:
            return None
        self.datos[clave] = (valor, time.monotonic() + (ex or 10 ** 9), ex)
        return True

    def delete(self, *claves):
        return sum(self.datos.pop(clave, None) is not None for clave in claves)

    def ttl(self, clave):
        return self.datos[clave][2]

    def vencer(self, clave):
        valor, _, ex = self.datos[clave]
        self.datos[clave] = (valor, time.monotonic() - 1, ex)


class _ConRedisFalso(SimpleTestCase):
    def setUp(self):
        self.redis = RedisFalso()
        parche = mock.patch.object(estado_compartido, '_conexion', return_value=self.redis)
        parche.start()
        self.addCleanup(parche.stop)
        cache.clear()
        self.addCleanup(cache.clear)


class AddCompartidoTest(_ConRedisFalso):
    def test_el_segundo_worker_no_obtiene_el_candado(self):
        self.assertTrue(estado_compartido.add('msg_dedup_7_ABC', 1, 60))
        cache.clear()
        self.assertFalse(estado_compartido.add('msg_dedup_7_ABC', 1, 60))

    def test_usa_el_prefijo_y_el_ttl_pedidos(self):
        estado_compartido.add('regla_dm_3_9', 1, 86400)
        self.assertEqual(self.redis.ttl('fastchatdj:estado:regla_dm_3_9'), 86400)

    def test_al_vencer_se_puede_volver_a_tomar(self):
        self.assertTrue(estado_compartido.add('memoria_rag_write_1_2', 1, 10))
        self.redis.vencer('fastchatdj:estado:memoria_rag_write_1_2')
        self.assertTrue(estado_compartido.add('memoria_rag_write_1_2', 1, 10))

    def test_claves_distintas_no_se_estorban(self):
        self.assertTrue(estado_compartido.add('msg_dedup_7_A', 1, 60))
        self.assertTrue(estado_compartido.add('msg_dedup_7_B', 1, 60))
        self.assertTrue(estado_compartido.add('msg_dedup_8_A', 1, 60))


class SinRedisTest(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        estado_compartido._aviso_fallo.clear()
        self.addCleanup(estado_compartido._aviso_fallo.clear)

    def test_si_redis_falla_cae_a_la_cache_del_proceso(self):
        conexion = mock.Mock()
        conexion.set.side_effect = redis.ConnectionError('sin Redis')
        with mock.patch.object(estado_compartido, '_conexion', return_value=conexion):
            self.assertTrue(estado_compartido.add('transcribiendo_5', True, 300))
            self.assertFalse(estado_compartido.add('transcribiendo_5', True, 300))


class ReglaDmEntreWorkersTest(_ConRedisFalso):
    """`procesar_reglas_dm` manda el DM una sola vez en 24 h aunque el segundo mensaje caiga en otro worker."""

    def setUp(self):
        super().setUp()
        self.fc = importlib.import_module('whatsapp.funciones_comentarios')
        regla = SimpleNamespace(id=3, mensaje_dm='Hola {nombre}', media_id='')
        consulta = mock.MagicMock()
        consulta.filter.return_value.prefetch_related.return_value.order_by.return_value = [regla]
        self.entregas = mock.Mock(return_value={'success': True})
        for nombre, valor in (
            ('_keywords_coinciden', mock.Mock(return_value=True)),
            ('_aplicar_etiqueta', mock.Mock()),
            ('_contar_uso', mock.Mock()),
            ('_botones_link', mock.Mock(return_value=[])),
            ('service_por_canal', mock.Mock(return_value=object())),
            ('_entregar_regla', self.entregas),
            ('_ids_de_historias', mock.Mock(return_value=set())),
        ):
            parche = mock.patch.object(self.fc, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        parche = mock.patch.object(self.fc.ReglaComentario, 'objects', consulta)
        parche.start()
        self.addCleanup(parche.stop)
        self.contacto = SimpleNamespace(id=9, canal='instagram', sesion=object(), external_id='ig-9',
                                        from_number='ig-9', contacto_nombre='Ana')

    def test_el_segundo_worker_no_repite_el_dm(self):
        self.assertTrue(self.fc.procesar_reglas_dm(self.contacto, 'precio'))
        cache.clear()
        self.assertFalse(self.fc.procesar_reglas_dm(self.contacto, 'precio'))
        self.assertEqual(self.entregas.call_count, 1)


class PuntosDeUsoTest(SimpleTestCase):
    """Los candados de H4 ya no usan la caché por proceso."""

    CASOS = (
        ('whatsapp/procesar_mensaje.py', 'msg_dedup_'),
        ('whatsapp/meta_webhook_view.py', 'msg_dedup_'),
        ('whatsapp/funciones_comentarios.py', 'regla_pedir_seguir_'),
        ('whatsapp/funciones_comentarios.py', 'regla_dm_'),
        ('agents_ai/agente_consultor.py', 'memoria_rag_write_'),
    )
    MODULOS = (
        'whatsapp.procesar_mensaje', 'whatsapp.meta_webhook_view', 'whatsapp.funciones_comentarios',
        'agents_ai.agente_consultor', 'whatsapp.view_conversaciones',
    )

    def _fuente(self, ruta):
        with open(os.path.join(RAIZ, ruta), encoding='utf-8') as fh:
            return fh.read()

    def test_cada_candado_usa_estado_compartido(self):
        for ruta, prefijo in self.CASOS:
            with self.subTest(ruta=ruta, prefijo=prefijo):
                fuente = self._fuente(ruta)
                self.assertRegex(fuente, r"estado_compartido\.add\(f'" + re.escape(prefijo))
                self.assertNotRegex(fuente, r"\bcache\.add\(f'" + re.escape(prefijo))

    def test_candado_de_transcripcion_es_atomico(self):
        fuente = self._fuente('whatsapp/view_conversaciones.py')
        self.assertIn('estado_compartido.add(lock_tr, True, 300)', fuente)
        self.assertNotIn('_cache.get(lock_tr)', fuente)

    def test_los_modulos_tocados_importan(self):
        for modulo in self.MODULOS:
            with self.subTest(modulo=modulo):
                importlib.import_module(modulo)


class LiberarCandadoMensajeTest(_ConRedisFalso):
    """process_incoming_message: si falla después de tomar msg_dedup_ suelta el candado
    (el reintento inmediato pasa); si termina bien, el candado queda y bloquea."""

    def setUp(self):
        super().setUp()
        self.pm = importlib.import_module('whatsapp.procesar_mensaje')
        contacto = mock.MagicMock(contacto_nombre='Ana', contacto_numero='593900000001', canal='whatsapp',
                                  external_id='x', meta_user_id='x', referral_meta='x')
        self.Contacto = mock.MagicMock()
        self.Contacto.objects.get_or_create.return_value = (contacto, False)
        self.Mensaje = mock.MagicMock()
        for nombre, valor in (('Contacto', self.Contacto), ('MensajeWhatsApp', self.Mensaje),
                              ('_traza', mock.Mock()), ('logger', mock.Mock())):
            parche = mock.patch.object(self.pm, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.sesion = mock.MagicMock(id=7, activo=True, numero='593900000000', session_id='s7')
        self.evento = {'id': 'MID1', 'from': '593900000001@s.whatsapp.net', 'timestamp': 1700000000,
                       'pushName': 'Ana', 'message': {'conversation': 'hola'}}

    def _entregar(self):
        cache.clear()
        self.pm.process_incoming_message(self.sesion, dict(self.evento), mock.Mock())

    def test_si_falla_el_reintento_inmediato_pasa(self):
        self.Mensaje.objects.filter.side_effect = RuntimeError('BD caída')
        self._entregar()
        self.assertNotIn('fastchatdj:estado:msg_dedup_7_MID1', self.redis.datos)
        self._entregar()
        self.assertEqual(self.Mensaje.objects.filter.call_count, 2)

    def test_si_termina_bien_el_candado_sigue_bloqueando(self):
        self.Mensaje.objects.filter.return_value.exists.return_value = True
        self._entregar()
        self.assertIn('fastchatdj:estado:msg_dedup_7_MID1', self.redis.datos)
        self._entregar()
        self.assertEqual(self.Mensaje.objects.filter.call_count, 1)


class LiberarCandadoEcoMetaTest(_ConRedisFalso):
    """_procesar_eco_smb: mismo contrato para los ecos de la app de WhatsApp Business."""

    def setUp(self):
        super().setUp()
        self.vista = importlib.import_module('whatsapp.meta_webhook_view')
        self.Contacto = mock.MagicMock()
        self.Contacto.objects.get_or_create.return_value = (mock.MagicMock(), False)
        self.Conversacion = mock.MagicMock()
        self.Conversacion.obtener_o_crear_activa.return_value = (mock.MagicMock(id=9), False)
        self.Mensaje = mock.MagicMock()
        self.Mensaje.objects.filter.return_value.exists.return_value = False
        for objetivo, valor in (('whatsapp.models.Contacto', self.Contacto),
                                ('whatsapp.models.ConversacionWhatsApp', self.Conversacion),
                                ('whatsapp.models.MensajeWhatsApp', self.Mensaje),
                                ('whatsapp.meta_webhook_view.get_channel_layer', mock.Mock()),
                                ('whatsapp.funciones_atencion.pausar_por_respuesta_del_telefono', mock.Mock()),
                                ('django.db.transaction.on_commit', mock.Mock())):
            parche = mock.patch(objetivo, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.sesion = SimpleNamespace(id=7, numero='593900000000')
        self.valor = {'message_echoes': [{'id': 'E1', 'to': '593900000001', 'type': 'text',
                                          'text': {'body': 'hola'}, 'timestamp': '1700000000'}]}

    def test_si_falla_se_suelta_y_el_reintento_pasa(self):
        self.Contacto.objects.get_or_create.side_effect = RuntimeError('BD caída')
        with self.assertRaises(RuntimeError):
            self.vista._procesar_eco_smb(self.valor, self.sesion)
        self.assertNotIn('fastchatdj:estado:msg_dedup_7_E1', self.redis.datos)
        with self.assertRaises(RuntimeError):
            self.vista._procesar_eco_smb(self.valor, self.sesion)
        self.assertEqual(self.Contacto.objects.get_or_create.call_count, 2)

    def test_si_termina_bien_el_reintento_se_descarta(self):
        self.vista._procesar_eco_smb(self.valor, self.sesion)
        self.vista._procesar_eco_smb(self.valor, self.sesion)
        self.assertEqual(self.Mensaje.objects.create.call_count, 1)
        self.assertIn('fastchatdj:estado:msg_dedup_7_E1', self.redis.datos)


class LiberarCandadoTranscripcionTest(_ConRedisFalso):
    """WhatsAppService.transcribe_audio (corre en un hilo): si falla suelta transcribiendo_<id>."""

    def setUp(self):
        super().setUp()
        self.servicios = importlib.import_module('whatsapp.services')
        self.termino = threading.Event()
        for nombre, valor in (('get_channel_layer', mock.Mock()),
                              ('async_to_sync', lambda f: (lambda *a, **k: self.termino.set())),
                              ('extract_voiced_audio', mock.Mock(return_value='/tmp/no-existe-v.wav')),
                              ('transcribe_audio', mock.Mock(return_value='hola'))):
            parche = mock.patch.object(self.servicios, nombre, valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.mensaje = SimpleNamespace(tipo='audio', id=55, get_archivo_path='/tmp/no-existe.ogg',
                                       conversacion=SimpleNamespace(id=9), mensaje_original='', save=mock.Mock())
        self.clave = self.servicios.clave_transcripcion(55)
        self.assertTrue(estado_compartido.add(self.clave, True, 300))

    def _transcribir(self, convertir):
        with mock.patch.object(self.servicios, 'convert_audio', convertir):
            self.servicios.WhatsAppService.__new__(self.servicios.WhatsAppService).transcribe_audio(self.mensaje)
            self.assertTrue(self.termino.wait(10), 'la transcripción no terminó')

    def test_si_falla_se_puede_volver_a_pulsar(self):
        self._transcribir(mock.Mock(side_effect=RuntimeError('ffmpeg falló')))
        self.assertTrue(estado_compartido.add(self.clave, True, 300))

    def test_si_termina_bien_sigue_bloqueado(self):
        self._transcribir(mock.Mock(return_value='/tmp/no-existe.wav'))
        self.mensaje.save.assert_called_once()
        self.assertFalse(estado_compartido.add(self.clave, True, 300))

    def test_la_vista_autoriza_antes_de_tomar_el_candado_y_lo_suelta_si_falla(self):
        with open(os.path.join(RAIZ, 'whatsapp/view_conversaciones.py'), encoding='utf-8') as fh:
            fuente = fh.read()
        rama = fuente[fuente.index("elif action == 'transcribe_audio':"):fuente.index("elif action == 'feedback-mensaje':")]
        self.assertLess(rama.index('puede_ver_conversacion(request.user, msg.conversacion)'),
                        rama.index('estado_compartido.add(lock_tr, True, 300)'))
        self.assertIn('estado_compartido.delete(lock_tr)', rama)
