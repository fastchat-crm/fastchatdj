"""Secuencias, inscripciones, segmentos y enlaces de captación solo del equipo: dos clientes, y un id ajeno responde
igual que uno inexistente.

Hallazgo IDOR (MEDIO): `view_secuencias` buscaba secuencias, segmentos e inscripciones por id sin dueño, y cualquier
usuario con el módulo podía modificarlas, cancelarlas o inscribir contactos con el segmento de otro cliente. Los
segmentos (`view_segmentos`), su vista previa y sus conteos recorrían los contactos de todos los clientes, y los enlaces
de captación (`view_growth`) se editaban por id y aceptaban etiquetas y secuencias ajenas. Mismo ORM en memoria que
`test_idor_contactos`: corren los alcances y las vistas reales, sin base de datos.
"""
import contextlib
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import RequestFactory

from whatsapp import funciones_segmentos, models, permisos_sesion, view_growth, view_secuencias, view_segmentos
from whatsapp.test_idor_contactos import (
    ADMIN, ASESOR_A, DUENO_A, DUENO_B, EQUIPO, INEXISTENTE, VISIBLES, Consulta, contacto, sesion,
)


class Contable(Consulta):
    def filter(self, *qs, **kwargs):
        return Contable(self.modelo, Consulta.filter(self, *qs, **kwargs).filas)

    def count(self):
        return len(self.filas)

    def order_by(self, *args):
        return self

    def annotate(self, *args, **kwargs):
        return self

    def distinct(self):
        return self


def modelo(nombre, filas):
    clase = type(nombre, (), {'DoesNotExist': type('DoesNotExist', (Exception,), {}),
                              '__init__': lambda self, **datos: self.__dict__.update(datos)})
    clase.objects = Contable(clase, filas)
    return clase


def usuario(pk, superusuario=False):
    return SimpleNamespace(id=pk, pk=pk, is_authenticated=True, is_staff=True, is_superuser=superusuario)


def registro(pk, autor, **datos):
    return SimpleNamespace(pk=pk, id=pk, status=True, usuario_creacion_id=autor, save=mock.Mock(), **datos)


class DosClientesTest(unittest.TestCase):
    """Cliente A: dueño 1 y asesor 3. Cliente B: dueño 5. Cada uno con su contacto, etiqueta, secuencia, segmento,
    inscripción y enlace."""

    def setUp(self):
        s10, s20 = sesion(10, DUENO_A), sesion(20, DUENO_B)
        s10.usuario, s20.usuario = usuario(DUENO_A), usuario(DUENO_B)
        self.c100, self.c200 = contacto(100, s10, 'Cliente de A'), contacto(200, s20, 'Cliente de B')
        self.q300, self.q400 = registro(300, DUENO_A, activa=True, nombre='Bienvenida A'), registro(400, DUENO_B, activa=True, nombre='Bienvenida B')
        self.g700, self.g800 = registro(700, ASESOR_A, condiciones={}), registro(800, DUENO_B, condiciones={'canales': ['x']})
        self.i910 = registro(910, None, secuencia=self.q300, contacto=self.c100, estado='activa')
        self.i920 = registro(920, None, secuencia=self.q400, contacto=self.c200, estado='activa')
        self.l60 = registro(60, DUENO_A, sesion=s10, activo=True, nombre='Enlace A', etiqueta_id=None, secuencia_id=None)
        self.l70 = registro(70, DUENO_B, sesion=s20, activo=True, nombre='Enlace B', etiqueta_id=None, secuencia_id=None)
        self.Contacto = modelo('Contacto', [self.c100, self.c200])
        self.Etiqueta = modelo('EtiquetaContacto', [registro(500, DUENO_A), registro(600, DUENO_B)])
        self.Secuencia = modelo('SecuenciaWhatsApp', [self.q300, self.q400])
        self.Segmento = modelo('SegmentoContacto', [self.g700, self.g800])
        self.Inscripcion = modelo('InscripcionSecuencia', [self.i910, self.i920])
        self.Enlace = modelo('EnlaceCrecimiento', [self.l60, self.l70])
        rutas = {'/whatsapp/secuencias/', '/whatsapp/segmentos/', '/whatsapp/enlaces/'}
        parches = [
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection',
                              side_effect=AssertionError('La prueba intentó usar la base de datos')),
            mock.patch('django.db.transaction.atomic', return_value=contextlib.nullcontext()),
            mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None),
            mock.patch('seguridad.perfiles.RUTAS_LIBRES', rutas),
            mock.patch.object(permisos_sesion, 'sesiones_visibles', side_effect=lambda u: VISIBLES[u.id]),
            mock.patch.object(permisos_sesion, 'companeros_de_equipo', side_effect=lambda u: EQUIPO[u.id]),
        ]
        falsos = {'Contacto': self.Contacto, 'EtiquetaContacto': self.Etiqueta, 'SecuenciaWhatsApp': self.Secuencia,
                  'SegmentoContacto': self.Segmento, 'InscripcionSecuencia': self.Inscripcion, 'EnlaceCrecimiento': self.Enlace}
        parches += [mock.patch.object(models, nombre, falso) for nombre, falso in falsos.items() if nombre != 'EnlaceCrecimiento']
        for modulo, nombres in ((view_secuencias, ('Contacto', 'EtiquetaContacto', 'SecuenciaWhatsApp', 'SegmentoContacto', 'InscripcionSecuencia')),
                                (view_segmentos, ('SegmentoContacto',)),
                                (view_growth, ('EtiquetaContacto', 'SecuenciaWhatsApp', 'EnlaceCrecimiento'))):
            parches += [mock.patch.object(modulo, 'addData'), mock.patch.object(modulo, 'log')]
            parches += [mock.patch.object(modulo, nombre, falsos[nombre]) for nombre in nombres]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    def post(self, vista, ruta, como=DUENO_A, **datos):
        request = RequestFactory().post(ruta, datos)
        request.user, request.session = usuario(como), {}
        return json.loads(vista(request).content)

    def get(self, vista, ruta, como=DUENO_A, **datos):
        request = RequestFactory().get(ruta, datos)
        request.user, request.session = usuario(como), {}
        return vista(request)

    def assertComoInexistente(self, vista, ruta, campo, ajeno, mensaje, **datos):
        respuesta = self.post(vista, ruta, **{campo: str(ajeno)}, **datos)
        self.assertEqual(respuesta, self.post(vista, ruta, **{campo: str(INEXISTENTE)}, **datos), (campo, datos))
        self.assertEqual(respuesta, {'error': True, 'message': mensaje}, (campo, datos))

    def test_alcances_por_cliente(self):
        for pk, secuencias, segmentos in ((DUENO_A, [300], [700]), (ASESOR_A, [300], [700]), (DUENO_B, [400], [800])):
            self.assertEqual([s.pk for s in permisos_sesion.secuencias_del_equipo(usuario(pk))], secuencias, pk)
            self.assertEqual([s.pk for s in permisos_sesion.segmentos_del_equipo(usuario(pk))], segmentos, pk)
        self.assertEqual([s.pk for s in permisos_sesion.secuencias_del_equipo(usuario(ADMIN, True))], [300, 400])

    def test_secuencia_ajena_es_como_inexistente(self):
        vista, ruta = view_secuencias.secuenciasView, '/whatsapp/secuencias/'
        self.assertComoInexistente(vista, ruta, 'pk', 400, 'Secuencia no encontrada.', action='change', nombre='X', pasos_json='[]')
        for accion in ('delete', 'toggle_activa'):
            self.assertComoInexistente(vista, ruta, 'id', 400, 'Secuencia no encontrada.', action=accion)
        self.assertComoInexistente(vista, ruta, 'secuencia_id', 400, 'Secuencia no encontrada.', action='inscribir', contacto_id='100')
        self.assertComoInexistente(vista, ruta, 'secuencia_id', 400, 'Secuencia no encontrada.', action='inscribir_segmento', segmento_id='700')
        self.assertEqual((self.q400.activa, self.q400.status), (True, True))
        self.q400.save.assert_not_called()
        self.assertEqual(self.post(vista, ruta, como=ASESOR_A, action='toggle_activa', id='300'), {'error': False, 'activa': False})
        for accion in ('pasos', 'inscripciones'):
            for pk in (400, INEXISTENTE):
                with self.assertRaises(self.Secuencia.DoesNotExist):
                    self.get(vista, ruta, action=accion, id=str(pk))

    def test_inscripciones_y_segmentos_solo_del_equipo(self):
        vista, ruta = view_secuencias.secuenciasView, '/whatsapp/secuencias/'
        with mock.patch.object(view_secuencias, 'cancelar_manual', return_value=True) as cancelar:
            self.assertComoInexistente(vista, ruta, 'id', 920, 'Inscripción no encontrada.', action='cancelar_inscripcion')
            cancelar.assert_not_called()
            self.assertEqual(self.post(vista, ruta, action='cancelar_inscripcion', id='910'), {'error': False, 'message': 'Inscripción cancelada.'})
            cancelar.assert_called_once_with(self.i910)
        self.assertComoInexistente(vista, ruta, 'segmento_id', 800, 'Segmento no encontrado.', action='inscribir_segmento', secuencia_id='300')
        capturados = []

        def recorrer(segmento, sesion=None, contactos=None):
            capturados.append((segmento, list(contactos)))
            return contactos

        with mock.patch.object(funciones_segmentos, 'queryset_segmento', side_effect=recorrer), \
                mock.patch.object(view_secuencias, 'inscribir_contacto', return_value=(object(), 'ok')) as inscribir:
            resultado = self.post(vista, ruta, action='inscribir_segmento', secuencia_id='300', segmento_id='700')
        self.assertFalse(resultado['error'])
        self.assertEqual(capturados, [(self.g700, [self.c100])])
        inscribir.assert_called_once_with(self.q300, self.c100)

    def test_etiqueta_disparadora_solo_del_equipo(self):
        vista, ruta = view_secuencias.secuenciasView, '/whatsapp/secuencias/'
        pasos = json.dumps([{'espera_horas': 1, 'mensaje': 'Hola'}])
        self.Secuencia.objects.create = mock.Mock(return_value=mock.MagicMock(id=301, nombre='Nueva'))
        with mock.patch.object(view_secuencias, 'PasoSecuencia'):
            self.assertComoInexistente(vista, ruta, 'etiqueta_disparadora', 600, 'Etiqueta no encontrada.',
                                       action='add', nombre='Nueva', pasos_json=pasos)
            self.Secuencia.objects.create.assert_not_called()
            self.assertComoInexistente(vista, ruta, 'etiqueta_disparadora', 600, 'Etiqueta no encontrada.',
                                       action='change', pk='300', nombre='Otra', pasos_json=pasos)
            self.q300.save.assert_not_called()
            self.assertEqual(self.post(vista, ruta, action='add', nombre='Nueva', pasos_json=pasos, etiqueta_disparadora='500'),
                             {'error': False, 'reload': True})
        self.assertEqual(self.Secuencia.objects.create.call_args.kwargs['etiqueta_disparadora_id'], 500)

    def test_segmentos_solo_del_equipo(self):
        vista, ruta = view_segmentos.segmentosView, '/whatsapp/segmentos/'
        self.assertComoInexistente(vista, ruta, 'pk', 800, 'Segmento no encontrado.', action='change', nombre='X', condiciones_json='{}')
        self.assertComoInexistente(vista, ruta, 'id', 800, 'Segmento no encontrado.', action='delete')
        self.assertEqual((self.g800.status, self.g800.condiciones), (True, {'canales': ['x']}))
        self.g800.save.assert_not_called()
        for pk in (800, INEXISTENTE):
            with self.assertRaises(self.Segmento.DoesNotExist):
                self.get(vista, ruta, action='condiciones', id=str(pk))
        capturados = []

        def recorrer(segmento, sesion=None, contactos=None):
            capturados.append(list(contactos))
            return contactos

        with mock.patch.object(view_segmentos, 'queryset_segmento', side_effect=recorrer):
            resultado = self.post(vista, ruta, action='preview', condiciones_json=json.dumps({'canales': ['whatsapp']}))
        self.assertEqual(resultado['total'], 1)
        self.assertEqual([m['nombre'] for m in resultado['muestra']], ['Cliente de A'])
        self.assertEqual(capturados, [[self.c100]])

    def test_queryset_segmento_parte_de_los_contactos_del_usuario(self):
        contactos = permisos_sesion.contactos_visibles(usuario(DUENO_B))
        self.assertEqual(list(funciones_segmentos.queryset_segmento(self.g700, contactos=contactos)), [self.c200])

    def test_enlaces_de_captacion_solo_del_usuario(self):
        vista, ruta = view_growth.growthView, '/whatsapp/enlaces/'
        self.assertComoInexistente(vista, ruta, 'pk', 70, 'Enlace no encontrado.', action='change', nombre='X')
        for accion in ('delete', 'toggle_activo'):
            self.assertComoInexistente(vista, ruta, 'id', 70, 'Enlace no encontrado.', action=accion)
        self.l70.save.assert_not_called()
        self.assertEqual((self.l70.status, self.l70.activo), (True, True))
        self.assertComoInexistente(vista, ruta, 'secuencia_id', 400, 'Secuencia no encontrada.', action='change', pk='60', nombre='X')
        self.assertComoInexistente(vista, ruta, 'etiqueta_id', 600, 'Etiqueta no encontrada.', action='change', pk='60', nombre='X')
        self.l60.save.assert_not_called()
        self.assertEqual(self.post(vista, ruta, action='change', pk='60', nombre='Enlace A', etiqueta_id='500', secuencia_id='300'),
                         {'error': False, 'reload': True})
        self.assertEqual((self.l60.etiqueta_id, self.l60.secuencia_id), (500, 300))

    def test_campanas_solo_ofrecen_y_aceptan_segmentos_del_equipo(self):
        import os
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'view_campanas.py'), encoding='utf-8') as archivo:
            fuente = archivo.read()
        self.assertIn("data['segmentos'] = segmentos_del_equipo(request.user).order_by('nombre')", fuente)
        self.assertIn("segmentos_del_equipo(request.user).get(pk=int(request.POST['segmento_id'])).pk", fuente)
        self.assertIn("except SegmentoContacto.DoesNotExist:\n        return JsonResponse({'error': True, 'message': 'Segmento no encontrado.'})", fuente)
        self.assertNotIn('SegmentoContacto.objects', fuente)


if __name__ == '__main__':
    unittest.main()
