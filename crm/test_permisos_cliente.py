"""Pruebas del alcance de clientes del CRM (crm/permisos_cliente.py, docs/SEGURIDAD.md 2.21).

Sin base de datos (la del servidor es la de producción): las consultas se resuelven en memoria y
cualquier intento de abrir la base hace fallar la prueba. Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest crm.test_permisos_cliente -v
"""
import contextlib
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.cookie import CookieStorage
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.test import RequestFactory

from crm import funciones_cliente, permisos_cliente, view_cliente
from crm.models import Cliente, ClienteOrigen
from whatsapp import permisos_sesion
from whatsapp import view_conversaciones

USUARIO, COMPANERO, AJENO, ADMIN = 7, 9, 8, 1
DOBLE, PLATAFORMA, OTRA_EMPRESA = 20, 2, 30
SUPERUSUARIOS = {ADMIN, PLATAFORMA}
LOOKUPS = ('in', 'isnull')


def _cumple_tupla(fila, clave, esperado):
    partes = clave.split('__')
    relacionadas = getattr(fila, partes[0], None)
    if isinstance(relacionadas, list) and len(partes) > 1:
        return any(_cumple_tupla(r, '__'.join(partes[1:]), esperado) for r in relacionadas)
    operador = partes.pop() if partes[-1] in LOOKUPS else 'exact'
    campo = partes[0] if hasattr(fila, partes[0]) else f'{partes[0]}_id'
    actual = getattr(fila, campo)
    if operador == 'in':
        return actual in {getattr(e, 'pk', e) for e in esperado}
    if operador == 'isnull':
        return (actual is None) == esperado
    return actual == getattr(esperado, 'pk', esperado)


def _cumple(fila, condicion):
    if not isinstance(condicion, Q):
        return _cumple_tupla(fila, *condicion)
    if condicion.connector == Q.OR:
        cumple = any(_cumple(fila, h) for h in condicion.children)
    else:
        # Como en Django: en un mismo filter(), las condiciones sobre una relación múltiple
        # (orígenes) se cumplen en la MISMA fila relacionada.
        grupos, resto = {}, []
        for h in condicion.children:
            relacion = h[0].split('__', 1)[0] if isinstance(h, tuple) and '__' in h[0] else ''
            if isinstance(getattr(fila, relacion, None), list):
                grupos.setdefault(relacion, []).append((h[0].split('__', 1)[1], h[1]))
            else:
                resto.append(h)
        cumple = all(_cumple(fila, h) for h in resto) and all(
            any(all(_cumple_tupla(r, c, v) for c, v in conds) for r in getattr(fila, rel))
            for rel, conds in grupos.items())
    return cumple != condicion.negated


class Consulta(list):
    """QuerySet en memoria (también sirve de relación `origenes`)."""
    model = Cliente

    def filter(self, *condiciones, **campos):
        condicion = Q(*condiciones, **campos)
        return type(self)(f for f in self if _cumple(f, condicion))

    def exclude(self, *condiciones, **campos):
        condicion = Q(*condiciones, **campos)
        return type(self)(f for f in self if not _cumple(f, condicion))

    def get(self, **campos):
        filas = self.filter(**campos)
        if not filas:
            raise Cliente.DoesNotExist('Cliente matching query does not exist.')
        return filas[0]

    def values(self, campo):
        return [getattr(f, campo) for f in self]

    def values_list(self, campo, flat=False):
        return Consulta(getattr(f, campo) for f in self)

    def distinct(self):
        return type(self)(dict.fromkeys(self))

    def select_related(self, *a):
        return self

    def prefetch_related(self, *a):
        return self

    def order_by(self, *a):
        return self

    def none(self):
        return type(self)()

    def get_or_create(self, defaults=None, **campos):
        filas = self.filter(**campos)
        if filas:
            return filas[0], False
        fila = self.crear({**campos, **(defaults or {})})
        self.append(fila)
        return fila, True

    def all(self):
        return self

    def exists(self):
        return bool(self)

    def count(self):
        return len(self)


class FilaCliente(SimpleNamespace):
    def __setattr__(self, nombre, valor):
        super().__setattr__(nombre, valor)
        if nombre in permisos_cliente.CAMPOS_ORIGEN and valor is None:
            super().__setattr__(f'{nombre}_id', None)

    def __hash__(self):
        return self.pk

    def save(self, *args, **kwargs):
        self.guardado = True


class FilaOrigen(SimpleNamespace):
    def save(self, *args, **kwargs):
        self.guardado = True


def _origen(sesion=None, creador=None, status=True, conversacion=None):
    return FilaOrigen(sesion_id=sesion, usuario_creacion_id=creador, status=status, conversacion_id=conversacion,
                      veces=1, numero='', fecha_ultima=None)


def _cliente(pk, sesion_origen=None, creador=None, origenes=(), canal='chatbot', conversacion=None):
    fila = FilaCliente(pk=pk, id=pk, status=True, cedula=f'09{pk:08d}', canal_origen=canal,
                       usuario_creacion_id=creador, origenes=Consulta(origenes), nombres='Original',
                       apellidos='', email='', telefono='', ciudad='', sexo='', notas='', edad=None,
                       fecha_nacimiento=None, fecha_ultima_interaccion=None)
    for origen in origenes:
        origen.cliente_id = pk
    for campo in permisos_cliente.CAMPOS_ORIGEN:
        setattr(fila, f'{campo}_id', 50 + pk)
    fila.sesion_origen_id = sesion_origen
    fila.conversacion_origen_id = conversacion
    return fila


def _nuevo_cliente(pk, campos):
    fila = _cliente(pk, sesion_origen=getattr(campos.get('sesion_origen'), 'pk', None))
    for clave in ('cedula', 'nombres', 'apellidos', 'email'):
        setattr(fila, clave, campos.get(clave, getattr(fila, clave)))
    return fila


def _nuevo_origen(campos):
    origen = _origen(sesion=getattr(campos.get('sesion'), 'pk', None), status=campos.get('status', True),
                     conversacion=campos['conversacion'].pk)
    origen.cliente_id = campos['cliente'].pk
    campos['cliente'].origenes.append(origen)
    return origen


def _usuario(pk, superusuario=False):
    return SimpleNamespace(pk=pk, id=pk, is_superuser=superusuario, is_authenticated=True, is_staff=True)


def _sin_decoradores(vista, nombre):
    for celda in vista.__wrapped__.__closure__:
        if getattr(celda.cell_contents, '__name__', '') == nombre:
            return celda.cell_contents
    raise AssertionError('No se encontró la vista sin decoradores')


class AlcanceClientesTest(unittest.TestCase):
    """Equipo de USUARIO: sesión 1 y COMPANERO. Sesión 2 y AJENO son de otra organización."""

    def setUp(self):
        self.accesos = []

        def bloquear(conexion):
            self.accesos.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.clientes = [
            _cliente(1, sesion_origen=1, canal='chatbot', conversacion=100),
            _cliente(2, sesion_origen=2, canal='cotizador', origenes=[_origen(sesion=1, conversacion=100), _origen(sesion=2)]),
            _cliente(3, creador=COMPANERO, canal='manual'),
            _cliente(4, sesion_origen=2, canal='agenda'),
            _cliente(5, creador=AJENO, canal='ajeno'),
            _cliente(6, sesion_origen=2, canal='ajeno', origenes=[_origen(sesion=1, status=False)]),
            _cliente(10, sesion_origen=5, canal='otra'),
            _cliente(11, sesion_origen=6, creador=PLATAFORMA, canal='tercera'),
            _cliente(12, creador=PLATAFORMA, canal='tercera'),
            _cliente(13, sesion_origen=6, creador=OTRA_EMPRESA, canal='tercera'),
        ]
        self.origenes = [o for c in self.clientes for o in c.origenes]
        clientes, origenes = Consulta(self.clientes), Consulta(self.origenes)
        clientes.crear = lambda c: _nuevo_cliente(len(self.clientes) + 100, c)
        origenes.crear = _nuevo_origen
        self.parchear(mock.patch.object(Cliente, 'objects', clientes))
        self.parchear(mock.patch.object(ClienteOrigen, 'objects', origenes))
        self.parchear(mock.patch.object(permisos_cliente, '_sin_superusuarios',
                                        side_effect=lambda ids: {i for i in ids if i not in SUPERUSUARIOS}))
        equipos = {USUARIO: ([1], {USUARIO, COMPANERO}),
                   DOBLE: ([1, 5], {DOBLE, USUARIO, COMPANERO, PLATAFORMA, OTRA_EMPRESA})}
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_del_usuario',
                                        side_effect=lambda u: [{'pk': s} for s in equipos.get(u.pk, ([], set()))[0]]))
        self.parchear(mock.patch.object(permisos_sesion, 'companeros_de_equipo',
                                        side_effect=lambda u: equipos.get(u.pk, ([], {u.pk}))[1]))
        self.parchear(mock.patch.object(view_cliente, 'transaction', SimpleNamespace(atomic=contextlib.nullcontext)))
        for nombre in ('addData', 'log'):
            self.parchear(mock.patch.object(view_cliente, nombre))
        self.parchear(mock.patch.object(view_cliente, 'paginador',
                                        side_effect=lambda r, listado, n, data, url: data.update(listado=list(listado))))
        self.render = self.parchear(mock.patch.object(view_cliente, 'render', return_value=HttpResponse('ok')))
        self.vista = _sin_decoradores(view_cliente.clienteView, 'clienteView')

    def tearDown(self):
        self.assertEqual(self.accesos, [], 'Se intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def pedir(self, usuario, metodo='get', **datos):
        request = getattr(RequestFactory(SERVER_NAME='127.0.0.1'), metodo)('/crm/cliente/', datos)
        request.user, request.session = usuario, {}
        request._messages = CookieStorage(request)
        return self.vista(request)

    def listado(self, usuario):
        self.pedir(usuario)
        data = self.render.call_args.args[2]
        return {c.pk for c in data['listado']}, set(data['canales'])

    def test_listado_y_canales_solo_de_clientes_visibles(self):
        self.assertEqual(self.listado(_usuario(USUARIO)), ({1, 2, 3}, {'chatbot', 'cotizador', 'manual'}))

    def test_sin_sesiones_solo_ve_lo_que_creo(self):
        self.assertEqual(self.listado(_usuario(AJENO))[0], {5})

    def test_superusuario_ve_todos(self):
        self.assertEqual(self.listado(_usuario(ADMIN, superusuario=True))[0], {1, 2, 3, 4, 5, 6, 10, 11, 12, 13})

    def test_usuario_con_sesiones_en_dos_organizaciones(self):
        # Comparte sesiones con la cuenta de la plataforma (superusuario) y con gente de otra empresa:
        # ve lo de sus dos organizaciones, nunca lo que ellos crearon con origen en una tercera.
        self.assertEqual(self.listado(_usuario(DOBLE))[0], {1, 2, 3, 10})

    def test_ver_cliente_ajeno_404_igual_que_inexistente(self):
        for pk in ('4', '999'):
            with self.assertRaises(Http404):
                self.pedir(_usuario(USUARIO), action='ver', id=pk)

    def test_editar_y_eliminar_id_ajeno_igual_que_inexistente(self):
        for accion, clave in (('change', 'pk'), ('delete', 'id')):
            ajeno = self.pedir(_usuario(USUARIO), 'post', action=accion, **{clave: '4'})
            inexistente = self.pedir(_usuario(USUARIO), 'post', action=accion, **{clave: '999'})
            self.assertEqual(ajeno.content, inexistente.content)
        self.assertFalse(any(getattr(c, 'guardado', False) for c in self.clientes))
        self.assertTrue(all(c.status for c in self.clientes))

    def test_formulario_de_edicion_de_cliente_ajeno_no_se_entrega(self):
        respuesta = json.loads(self.pedir(_usuario(USUARIO), action='change', id='4').content)
        self.assertFalse(respuesta['result'])

    def test_eliminar_cliente_compartido_se_rechaza_sin_borrar(self):
        respuesta = json.loads(self.pedir(_usuario(USUARIO), 'post', action='delete', id='2').content)
        self.assertEqual(respuesta[0]['error'], True)
        self.assertFalse(getattr(self.clientes[1], 'guardado', False))
        self.assertTrue(self.clientes[1].status)
        self.pedir(_usuario(USUARIO), 'post', action='delete', id='1')
        self.assertTrue(self.clientes[0].guardado)
        self.assertFalse(self.clientes[0].status)

    def test_solo_origenes_y_origen_principal_propios(self):
        usuario = _usuario(USUARIO)
        self.assertEqual([o.sesion_id for o in permisos_cliente.origenes_visibles(usuario)], [1])
        superusuario = _usuario(ADMIN, superusuario=True)
        self.assertEqual(sorted(o.sesion_id for o in permisos_cliente.origenes_visibles(superusuario)), [1, 2])
        compartido, propio = permisos_cliente.ocultar_origen_ajeno(usuario, [self.clientes[1], self.clientes[0]])
        self.assertTrue(all(getattr(compartido, f'{c}_id') is None for c in permisos_cliente.CAMPOS_ORIGEN))
        self.assertEqual(propio.sesion_origen_id, 1)

    def test_formulario_limita_opciones_y_conserva_origen_ajeno(self):
        sesiones = mock.Mock(filter=mock.Mock(side_effect=lambda **k: Consulta([SimpleNamespace(pk=1)]).filter(**k)))
        vacio = Consulta()
        with mock.patch('whatsapp.models.SesionWhatsApp.objects', sesiones), \
                mock.patch('whatsapp.models.Contacto.objects', mock.Mock(filter=mock.Mock(return_value=vacio))), \
                mock.patch.object(permisos_sesion, 'conversaciones_del_equipo', return_value=vacio), \
                mock.patch('crm.permisos_departamento.departamentos_visibles', return_value=vacio):
            nuevo = SimpleNamespace(fields={c: SimpleNamespace(queryset=None) for c in permisos_cliente.CAMPOS_ORIGEN},
                                    instance=SimpleNamespace(pk=None))
            permisos_cliente.limitar_formulario(nuevo, _usuario(USUARIO))
            self.assertEqual([s.pk for s in nuevo.fields['sesion_origen'].queryset], [1])
            edicion = SimpleNamespace(fields={c: SimpleNamespace(queryset=None) for c in permisos_cliente.CAMPOS_ORIGEN},
                                      instance=SimpleNamespace(pk=2, sesion_origen_id=2, contacto_origen_id=None,
                                                               conversacion_origen_id=None, departamento_origen_id=None))
            permisos_cliente.limitar_formulario(edicion, _usuario(USUARIO))
            self.assertNotIn('sesion_origen', edicion.fields)
            self.assertIn('departamento_origen', edicion.fields)

    def test_ficha_de_la_conversacion_solo_clientes_visibles_y_origenes_propios(self):
        clientes = view_conversaciones._clientes_de_conversacion(SimpleNamespace(pk=100), _usuario(USUARIO))
        self.assertEqual({c.pk for c in clientes}, {1, 2})
        self.assertIsNone(next(c for c in clientes if c.pk == 2).sesion_origen_id)


    def _conversacion(self, pk, sesion_pk):
        dueno = SimpleNamespace(pk={1: USUARIO, 2: AJENO}[sesion_pk], is_superuser=False)
        return SimpleNamespace(pk=pk, id=pk, contacto=None, estado_flujo=None,
                               sesion=SimpleNamespace(pk=sesion_pk, id=sesion_pk, usuario=dueno))

    def _upsert(self, canal, cedula, conversacion, nombres='Intruso'):
        """Como los dos llamadores: el chatbot (funciones_chatbot) y el alta manual de la conversación."""
        sesiones = Consulta([SimpleNamespace(pk=1, usuario_id=USUARIO, status=True),
                             SimpleNamespace(pk=2, usuario_id=AJENO, status=True)])
        with mock.patch('whatsapp.models.SesionWhatsApp.objects', sesiones), \
                mock.patch.object(permisos_sesion, 'equipo_de_sesion', side_effect=lambda s: {s.usuario.pk}):
            return funciones_cliente.cliente_upsert(
                conversacion, {'cedula': cedula, 'nombres': nombres, 'email': 'x@ejemplo.test'}, {'canal_origen': canal})

    def test_upsert_con_cedula_de_otra_organizacion_no_toca_ni_devuelve_la_ficha(self):
        ajena = self.clientes[3]
        for canal, conversacion in (('chatbot', 900), ('manual', 901)):
            respuesta = self._upsert(canal, ajena.cedula, self._conversacion(conversacion, 1))
            self.assertEqual((respuesta['etiqueta'], respuesta['body']['cliente_id']), ('ok', None))
            self.assertIs(respuesta['body']['cliente_creado'], True)
            self.assertEqual(respuesta['body']['cliente_nombre'], 'Intruso')
        self.assertEqual((ajena.nombres, ajena.email), ('Original', ''))
        self.assertFalse(getattr(ajena, 'guardado', False))
        self.assertEqual([o.status for o in ajena.origenes], [False, False])
        self.assertNotIn(4, {c.pk for c in permisos_cliente.clientes_visibles(_usuario(USUARIO))})
        alta_nueva = self._upsert('manual', '0999999999', self._conversacion(902, 1))
        self.assertEqual(set(alta_nueva['body']), set(respuesta['body']))
        self.assertIs(alta_nueva['body']['cliente_creado'], True)

    def test_upsert_con_ficha_propia_la_actualiza_con_origen_activo(self):
        propia = self.clientes[0]
        respuesta = self._upsert('chatbot', propia.cedula, self._conversacion(903, 1), nombres='Corregido')
        self.assertEqual((respuesta['body']['cliente_id'], respuesta['body']['cliente_creado']), (1, False))
        self.assertEqual((propia.nombres, getattr(propia, 'guardado', False)), ('Corregido', True))
        self.assertTrue(propia.origenes[-1].status)


if __name__ == '__main__':
    unittest.main()
