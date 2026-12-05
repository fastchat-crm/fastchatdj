"""Contactos y etiquetas solo del equipo del usuario: dos clientes, y un pk ajeno responde igual que uno inexistente.

Hallazgo IDOR: `asignar_a_contacto` y `quitar_de_contacto` (etiquetas), las acciones por pk de `contactoView`
(editar, borrar, ver y mensajes programados, también desde Instagram y TikTok) y `inscribir`/`buscar_contactos` de
secuencias tomaban el contacto por pk sin mirar el dueño. Sin base de datos: un ORM en memoria con los filtros que
usan los alcances, así corren los alcances y las vistas reales.
"""
import contextlib
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.staging_settings')
django.setup()

from django.db.backends.base.base import BaseDatabaseWrapper  # noqa: E402
from django.db.models import Q  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from core.errores_usuario import MENSAJE_GENERAL  # noqa: E402
from whatsapp import models, permisos_sesion, view_contacto, view_etiquetas, view_secuencias  # noqa: E402

DUENO_A, ASESOR_A, DUENO_B, ADMIN = 1, 3, 5, 9
INEXISTENTE = 999


def _valor(fila, ruta):
    for parte in ruta:
        fila = getattr(fila, parte)
    return fila


def _cumple_campo(fila, clave, valor):
    partes = clave.split('__')
    operador = partes[-1] if partes[-1] in ('in', 'icontains') else 'exact'
    actual = _valor(fila, partes[:-1] if operador != 'exact' else partes)
    if operador == 'in':
        conjunto = list(valor)
        return actual in conjunto or getattr(actual, 'pk', None) in conjunto
    if operador == 'icontains':
        return str(valor).lower() in str(actual or '').lower()
    return actual == valor or getattr(actual, 'pk', None) == valor


def _cumple(fila, q):
    resultados = [_cumple(fila, hijo) if isinstance(hijo, Q) else _cumple_campo(fila, *hijo) for hijo in q.children]
    resultado = all(resultados) if q.connector == Q.AND else any(resultados)
    return not resultado if q.negated else resultado


class Consulta:
    """Lo mínimo de un QuerySet: filter con kwargs y Q, get que lanza DoesNotExist, recorte e iteración."""

    def __init__(self, modelo, filas):
        self.modelo, self.filas = modelo, list(filas)

    def filter(self, *qs, **kwargs):
        return Consulta(self.modelo, [f for f in self.filas
                                      if all(_cumple(f, q) for q in qs) and all(_cumple_campo(f, k, v) for k, v in kwargs.items())])

    def get(self, **kwargs):
        filas = self.filter(**kwargs).filas
        if len(filas) != 1:
            raise self.modelo.DoesNotExist(f'{self.modelo.__name__} matching query does not exist.')
        return filas[0]

    def select_related(self, *args):
        return self

    def __iter__(self):
        return iter(self.filas)

    def __getitem__(self, indice):
        return self.filas[indice]


def modelo_falso(nombre, filas):
    modelo = type(nombre, (), {'DoesNotExist': type('DoesNotExist', (Exception,), {})})
    modelo.objects = Consulta(modelo, filas)
    return modelo


def sesion(pk, dueno):
    return SimpleNamespace(pk=pk, id=pk, usuario_id=dueno, status=True, activo=True, proveedor='baileys',
                           es_baileys=True, nombre=f'Sesión {pk}', session_id=f's{pk}')


def contacto(pk, ses, nombre):
    return SimpleNamespace(pk=pk, id=pk, sesion=ses, status=True, opt_out=False, whatsapp_invalido=False,
                           contacto_nombre=nombre, contacto_numero=f'59399{pk}', etiquetas=mock.Mock(), save=mock.Mock())


S10, S20 = sesion(10, DUENO_A), sesion(20, DUENO_B)
VISIBLES = {DUENO_A: {10}, ASESOR_A: {10}, DUENO_B: {20}, ADMIN: set()}
EQUIPO = {DUENO_A: {DUENO_A, ASESOR_A}, ASESOR_A: {DUENO_A, ASESOR_A}, DUENO_B: {DUENO_B}, ADMIN: {ADMIN}}


class DosClientesTest(unittest.TestCase):
    """Cliente A: dueño 1 y asesor 3 en la sesión 10. Cliente B: dueño 5 en la sesión 20."""

    def setUp(self):
        self.c100, self.c200 = contacto(100, S10, 'Cliente de A'), contacto(200, S20, 'Cliente de B')
        self.etiquetas = [SimpleNamespace(pk=pk, id=pk, status=True, usuario_creacion_id=autor)
                          for pk, autor in ((500, DUENO_A), (501, ASESOR_A), (600, DUENO_B))]
        self.p700 = SimpleNamespace(pk=700, id=700, status=True, contacto=self.c100, enviado=False, save=mock.Mock(),
                                    sesion=S10, from_number='593990100', archivo=None, mensaje='Hola')
        self.p800 = SimpleNamespace(pk=800, id=800, status=True, contacto=self.c200, enviado=False, save=mock.Mock())
        self.Contacto = modelo_falso('Contacto', [self.c100, self.c200])
        self.Etiqueta = modelo_falso('EtiquetaContacto', self.etiquetas)
        self.Programado = modelo_falso('MensajeWhatsAppProgramado', [self.p700, self.p800])
        self.Secuencia = modelo_falso('SecuenciaWhatsApp', [SimpleNamespace(pk=900, id=900, status=True, usuario_creacion_id=DUENO_A)])
        rutas = {'/whatsapp/etiquetas/', '/whatsapp/contacto/', '/whatsapp/secuencias/'}
        parches = [
            mock.patch.object(BaseDatabaseWrapper, 'ensure_connection',
                              side_effect=AssertionError('La prueba intentó usar la base de datos')),
            mock.patch('django.db.transaction.atomic', return_value=contextlib.nullcontext()),
            mock.patch('seguridad.perfiles.respuesta_por_perfil', return_value=None),
            mock.patch('seguridad.perfiles.RUTAS_LIBRES', rutas),
            mock.patch.object(permisos_sesion, 'sesiones_visibles', side_effect=lambda u: VISIBLES[u.id]),
            mock.patch.object(permisos_sesion, 'companeros_de_equipo', side_effect=lambda u: EQUIPO[u.id]),
            mock.patch.object(models, 'Contacto', self.Contacto),
            mock.patch.object(models, 'EtiquetaContacto', self.Etiqueta),
            mock.patch.object(models, 'SecuenciaWhatsApp', self.Secuencia),
        ]
        for modulo in (view_etiquetas, view_contacto, view_secuencias):
            parches += [mock.patch.object(modulo, 'Contacto', self.Contacto), mock.patch.object(modulo, 'addData'),
                        mock.patch.object(modulo, 'log')]
        parches += [mock.patch.object(view_etiquetas, 'EtiquetaContacto', self.Etiqueta),
                    mock.patch.object(view_contacto, 'MensajeWhatsAppProgramado', self.Programado),
                    mock.patch.object(view_contacto, 'messages'),
                    mock.patch.object(view_secuencias, 'SecuenciaWhatsApp', self.Secuencia)]
        for parche in parches:
            parche.start()
            self.addCleanup(parche.stop)

    @staticmethod
    def usuario(pk, superusuario=False):
        return SimpleNamespace(id=pk, pk=pk, is_authenticated=True, is_staff=True, is_superuser=superusuario)

    def post(self, vista, ruta, pk=DUENO_A, **datos):
        request = RequestFactory().post(ruta, datos)
        request.user, request.session = self.usuario(pk), {}
        return json.loads(vista(request).content)

    def get(self, vista, ruta, pk=DUENO_A, **datos):
        request = RequestFactory().get(ruta, datos)
        request.user, request.session = self.usuario(pk), {}
        return json.loads(vista(request).content)

    def test_alcances_por_cliente(self):
        for pk, contactos, etiquetas in ((DUENO_A, [100], [500, 501]), (ASESOR_A, [100], [500, 501]), (DUENO_B, [200], [600])):
            usuario = self.usuario(pk)
            self.assertEqual([c.pk for c in permisos_sesion.contactos_visibles(usuario)], contactos, pk)
            self.assertEqual([e.pk for e in permisos_sesion.etiquetas_del_equipo(usuario)], etiquetas, pk)
        self.assertEqual([e.pk for e in permisos_sesion.etiquetas_del_equipo(self.usuario(ADMIN, True))], [500, 501, 600])

    def test_asignar_y_quitar_etiqueta_solo_dentro_del_equipo(self):
        vista, ruta = view_etiquetas.etiquetasView, '/whatsapp/etiquetas/'
        for accion, metodo, mensaje in (('asignar_a_contacto', 'add', 'Etiqueta asignada.'), ('quitar_de_contacto', 'remove', 'Etiqueta quitada.')):
            self.assertEqual(self.post(vista, ruta, ASESOR_A, action=accion, contacto_id='100', etiqueta_id='500'),
                             {'error': False, 'message': mensaje})
            getattr(self.c100.etiquetas, metodo).assert_called_once_with(self.etiquetas[0])
            ajeno_contacto = self.post(vista, ruta, action=accion, contacto_id='200', etiqueta_id='500')
            self.assertEqual(ajeno_contacto, self.post(vista, ruta, action=accion, contacto_id=str(INEXISTENTE), etiqueta_id='500'))
            self.assertEqual(ajeno_contacto, {'error': True, 'message': 'Contacto no encontrado.'})
            ajena_etiqueta = self.post(vista, ruta, action=accion, contacto_id='100', etiqueta_id='600')
            self.assertEqual(ajena_etiqueta, self.post(vista, ruta, action=accion, contacto_id='100', etiqueta_id=str(INEXISTENTE)))
            self.assertEqual(ajena_etiqueta, {'error': True, 'message': 'Etiqueta no encontrada.'})
            getattr(self.c200.etiquetas, metodo).assert_not_called()

    def test_borrar_contacto_ajeno_es_como_inexistente(self):
        vista, ruta = view_contacto.contactoView, '/whatsapp/contacto/'
        ajeno = self.post(vista, ruta, action='delete', id='200')
        self.assertEqual(ajeno, self.post(vista, ruta, action='delete', id=str(INEXISTENTE)))
        self.assertTrue(ajeno[0]['error'])
        self.assertTrue(self.c200.status)
        self.c200.save.assert_not_called()
        self.assertEqual(self.post(vista, ruta, action='delete', id='100'), {'error': False})
        self.assertFalse(self.c100.status)

    def test_mensaje_programado_ajeno_no_se_envia_ni_se_borra(self):
        vista, ruta = view_contacto.contactoView, '/whatsapp/contacto/'
        servicio = mock.Mock()
        servicio.send_text_message.return_value = {'success': True}
        with mock.patch.object(view_contacto, 'get_whatsapp_service', return_value=servicio) as obtener:
            for accion in ('sendMensajeProgramado', 'deleteMensajeProgramado'):
                ajeno = self.post(vista, ruta, action=accion, id='800')
                self.assertEqual(ajeno, self.post(vista, ruta, action=accion, id=str(INEXISTENTE)), accion)
                self.assertTrue(ajeno[0]['error'], accion)
            obtener.assert_not_called()
            self.assertEqual((self.p800.status, self.p800.enviado), (True, False))
            self.p800.save.assert_not_called()
            self.assertEqual(self.post(vista, ruta, action='sendMensajeProgramado', id='700'), [{'error': False, 'reload': True}])
            obtener.assert_called_once_with(S10)
            self.assertTrue(self.p700.enviado)

    def test_ver_o_editar_contacto_ajeno_es_como_inexistente(self):
        vista, ruta = view_contacto.contactoView, '/whatsapp/contacto/'
        ajeno = self.get(vista, ruta, action='change', id='200')
        self.assertEqual(ajeno, self.get(vista, ruta, action='change', id=str(INEXISTENTE)))
        self.assertEqual(ajeno['result'], False)
        self.assertEqual(ajeno['message'], MENSAJE_GENERAL)

    def test_secuencias_solo_inscriben_y_buscan_contactos_propios(self):
        vista, ruta = view_secuencias.secuenciasView, '/whatsapp/secuencias/'
        with mock.patch.object(view_secuencias, 'inscribir_contacto', return_value=(object(), 'Inscrito.')) as inscribir:
            ajeno = self.post(vista, ruta, action='inscribir', secuencia_id='900', contacto_id='200')
            self.assertEqual(ajeno, self.post(vista, ruta, action='inscribir', secuencia_id='900', contacto_id=str(INEXISTENTE)))
            self.assertEqual(ajeno, {'error': True, 'message': 'Contacto no encontrado.'})
            inscribir.assert_not_called()
            self.assertEqual(self.post(vista, ruta, action='inscribir', secuencia_id='900', contacto_id='100'),
                             {'error': False, 'message': 'Inscrito.'})
        encontrados = self.get(vista, ruta, action='buscar_contactos', criterio='Cliente')
        self.assertEqual([c['id'] for c in encontrados['contactos']], [100])
        encontrados = self.get(vista, ruta, DUENO_B, action='buscar_contactos', criterio='Cliente')
        self.assertEqual([c['id'] for c in encontrados['contactos']], [200])


if __name__ == '__main__':
    unittest.main()
