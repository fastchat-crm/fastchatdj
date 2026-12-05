"""POST de campañas con dos clientes: los errores vuelven como JSON, nunca como excepción (500).

Corre sin base de datos: los modelos son listas en memoria (ver test_idor_contactos). Los modelos falsos lanzan
el DoesNotExist del modelo real, que es el que la vista atrapa.
"""
import contextlib
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import RequestFactory

from core.errores_usuario import MENSAJE_GENERAL
from whatsapp import models, permisos_sesion, view_campanas
from whatsapp.test_idor_contactos import ASESOR_A, DUENO_A, DUENO_B, EQUIPO, INEXISTENTE, Consulta, sesion
from whatsapp.test_idor_secuencias import Contable, registro, usuario

RUTA = '/whatsapp/campanas/'


class Primera(Contable):
    def filter(self, *qs, **kwargs):
        return Primera(self.modelo, Consulta.filter(self, *qs, **kwargs).filas)

    def first(self):
        return self.filas[0] if self.filas else None


def modelo(nombre, filas):
    clase = type(nombre, (), {'DoesNotExist': getattr(models, nombre).DoesNotExist})
    clase.objects = Primera(clase, filas)
    return clase


class CampanasDosClientesBase(unittest.TestCase):
    """Cliente A: dueño 1 con la sesión 10 y asesor 3. Cliente B: dueño 5 con la sesión 20. Cada cliente tiene su
    segmento, su plantilla y su etiqueta; la etiqueta 510 la creó el asesor de A."""

    def setUp(self):
        s10, s20 = sesion(10, DUENO_A), sesion(20, DUENO_B)
        s10.usuario, s20.usuario = usuario(DUENO_A), usuario(DUENO_B)
        self.sesion_de = {DUENO_A: '10', DUENO_B: '20'}
        segmentos = modelo('SegmentoContacto', [registro(700, DUENO_A), registro(800, DUENO_B)])
        plantillas = modelo('PlantillaWhatsApp', [registro(30, None, config_meta=SimpleNamespace(sesion=s10)),
                                                  registro(40, None, config_meta=SimpleNamespace(sesion=s20))])
        etiquetas = modelo('EtiquetaContacto', [registro(500, DUENO_A), registro(510, ASESOR_A), registro(600, DUENO_B)])
        self.creadas = []
        campana = mock.Mock()
        campana.objects.create.side_effect = self._crear
        parches = [
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection',
                              side_effect=AssertionError('La prueba intentó usar la base de datos')),
            mock.patch('django.db.transaction.atomic', return_value=contextlib.nullcontext()),
            mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None),
            mock.patch('seguridad.perfiles.RUTAS_LIBRES', {RUTA}),
            mock.patch.object(permisos_sesion, 'companeros_de_equipo', side_effect=lambda u: EQUIPO[u.id]),
            mock.patch.object(models, 'SegmentoContacto', segmentos),
            mock.patch.object(models, 'EtiquetaContacto', etiquetas),
            mock.patch.object(view_campanas, 'addData'),
            mock.patch.object(view_campanas, 'log'),
            mock.patch.object(view_campanas, 'Campana', campana),
            mock.patch.object(view_campanas, 'SesionWhatsApp', modelo('SesionWhatsApp', [s10, s20])),
            mock.patch.object(view_campanas, 'PlantillaWhatsApp', plantillas),
            mock.patch.object(view_campanas, 'EtiquetaContacto', etiquetas),
        ]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    def _crear(self, **datos):
        campana = SimpleNamespace(id=len(self.creadas) + 1, nombre=datos['nombre'], datos=datos,
                                  etiquetas_incluir=mock.Mock(), etiquetas_excluir=mock.Mock())
        self.creadas.append(campana)
        return campana

    def post(self, como=DUENO_A, **datos):
        datos = {'action': 'add', 'sesion': self.sesion_de[como], 'nombre': 'Promo', **datos}
        request = RequestFactory().post(RUTA, datos)
        request.user, request.session = usuario(como), {}
        return json.loads(view_campanas.campanasView(request).content)


class ErroresComoJsonTest(CampanasDosClientesBase):

    def test_segmento_ajeno_responde_como_inexistente(self):
        no_encontrado = {'error': True, 'message': 'Segmento no encontrado.'}
        for como, ajeno in ((DUENO_A, '800'), (DUENO_A, str(INEXISTENTE)), (DUENO_B, '700')):
            self.assertEqual(self.post(como, segmento_id=ajeno), no_encontrado, (como, ajeno))
        self.assertEqual(self.creadas, [])
        self.assertFalse(self.post(segmento_id='700')['error'])
        self.assertEqual(self.creadas[0].datos['segmento_id'], 700)

    def test_dato_invalido_vuelve_como_json(self):
        respuesta = self.post(sesion='abc')
        self.assertTrue(respuesta['error'])
        self.assertNotIn('abc', respuesta['message'])
        self.assertEqual(respuesta['message'], MENSAJE_GENERAL)
        self.assertEqual(self.creadas, [])


if __name__ == '__main__':
    unittest.main()
