"""Pruebas de la bandeja única (`whatsapp/bandeja.py`, `whatsapp/view_bandeja.py`) y del alcance por
equipo `permisos_sesion.filtro_conversaciones_visibles`, sin base de datos: un mundo simulado de dos
clientes, consultas sustituidas y una guardia que hace fallar la prueba si algo abre la base.
Con el Python del proyecto:

    cd /home/fastchat/staging_diseno/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
    DJANGO_SETTINGS_MODULE=fastchatdj.staging_settings /home/fastchat/fastchatdj/venv/bin/python \\
    -m unittest whatsapp.test_bandeja -v
"""
import os
import unittest
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
django.setup()

from django.contrib.auth.models import AnonymousUser
from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models import Q
from django.db.models.query import QuerySet
from django.http import HttpResponse
from django.test import RequestFactory

from whatsapp import bandeja, permisos_sesion, view_bandeja
from autenticacion.models import Usuario as UsuarioModelo
from whatsapp.models import ConversacionWhatsApp


class Usuario:
    def __init__(self, pk, is_superuser=False, is_staff=True):
        self.pk = self.id = pk
        self.is_superuser = is_superuser
        self.is_staff = is_staff
        self.is_authenticated = True
        self.is_active = True


class Sesion:
    """Imita lo que usa `rol_en_sesion`: `rol_de_usuario` de `SesionWhatsApp`."""

    def __init__(self, pk, dueno, perfiles=(), proveedor='meta', activo=True, status=True):
        self.pk = self.id = pk
        self.usuario_id = dueno
        self.perfiles = list(perfiles)
        self.proveedor = proveedor
        self.activo = activo
        self.status = status

    def rol_de_usuario(self, usuario):
        if self.usuario_id == usuario.id:
            return 'supervisor'
        return next((rol for uid, rol, activo in self.perfiles if uid == usuario.id and activo), None)


class Conversacion:
    def __init__(self, pk, sesion, asignado_a_id=None):
        self.pk = self.id = pk
        self.sesion = sesion
        self.asignado_a_id = asignado_a_id


DUENO_A, SUPERVISOR_A, ASESOR_A, ASESOR_B, DUENO_B, ASESOR_DOS, SIN_EQUIPO, ADMIN = 1, 2, 3, 4, 5, 6, 7, 9
USUARIOS = {pk: Usuario(pk) for pk in (DUENO_A, SUPERVISOR_A, ASESOR_A, ASESOR_B, DUENO_B, ASESOR_DOS, SIN_EQUIPO)}
USUARIOS[ADMIN] = Usuario(ADMIN, is_superuser=True)

SESIONES = {
    10: Sesion(10, DUENO_A, [(SUPERVISOR_A, 'supervisor', True), (ASESOR_A, 'asesor', True), (ASESOR_DOS, 'asesor', True)]),
    11: Sesion(11, DUENO_A, [(ASESOR_A, 'asesor', False), (ADMIN, 'asesor', True)], proveedor='instagram'),
    12: Sesion(12, DUENO_A, [(ASESOR_A, 'asesor', True)], proveedor='messenger', activo=False),
    20: Sesion(20, DUENO_B, [(ASESOR_B, 'asesor', True), (ASESOR_DOS, 'supervisor', True)], proveedor='baileys'),
    21: Sesion(21, DUENO_B, [(ASESOR_B, 'asesor', True)], proveedor='tiktok', status=False),
}
CONVERSACIONES = [
    Conversacion(100, SESIONES[10]), Conversacion(101, SESIONES[10], ASESOR_A),
    Conversacion(102, SESIONES[10], SUPERVISOR_A), Conversacion(103, SESIONES[10], ASESOR_DOS),
    Conversacion(110, SESIONES[11]), Conversacion(111, SESIONES[11], ASESOR_A),
    Conversacion(120, SESIONES[12], ASESOR_A),
    Conversacion(200, SESIONES[20]), Conversacion(201, SESIONES[20], ASESOR_B), Conversacion(202, SESIONES[20], DUENO_B),
    Conversacion(210, SESIONES[21], ASESOR_B),
]


def ve_todo(usuario):
    funcion = getattr(permisos_sesion, 've_toda_la_plataforma', None)
    return funcion(usuario) if funcion else getattr(usuario, 'is_superuser', False)


def _participa(sesion, usuario, rol=None):
    return any(uid == usuario.id and activo and (rol is None or r == rol) for uid, r, activo in sesion.perfiles)


def visibles(usuario):
    return {s.pk for s in SESIONES.values() if s.status and s.activo and (s.usuario_id == usuario.id or _participa(s, usuario))}


def vista_completa(usuario):
    activas = {s.pk for s in SESIONES.values() if s.status and s.activo}
    if ve_todo(usuario):
        return activas
    return {pk for pk in activas if SESIONES[pk].usuario_id == usuario.id or _participa(SESIONES[pk], usuario, 'supervisor')}


def de_asesor(usuario):
    return {pk for pk in visibles(usuario) if _participa(SESIONES[pk], usuario, 'asesor')}


def legibles(usuario):
    """Alcance de lectura: el de `visibles` sin exigir que la sesión esté activa (las pausadas se leen)."""
    return {s.pk for s in SESIONES.values() if s.status and (s.usuario_id == usuario.id or _participa(s, usuario))}


def legibles_vista_completa(usuario):
    vivas = {s.pk for s in SESIONES.values() if s.status}
    if ve_todo(usuario):
        return vivas
    return {pk for pk in vivas if SESIONES[pk].usuario_id == usuario.id or _participa(SESIONES[pk], usuario, 'supervisor')}


def legibles_de_asesor(usuario):
    return {pk for pk in legibles(usuario) if _participa(SESIONES[pk], usuario, 'asesor')}


def evaluar(q, conv):
    """Evalúa un Q de `filtro_conversaciones_visibles` sobre una conversación simulada."""
    resultados = []
    for hijo in q.children:
        if isinstance(hijo, Q):
            resultados.append(evaluar(hijo, conv))
            continue
        campo, valor = hijo
        if campo == 'contacto__sesion__in':
            resultados.append(conv.sesion.pk in valor)
        elif campo == 'asignado_a':
            resultados.append(conv.asignado_a_id == valor.id)
        elif campo == 'asignado_a__isnull':
            resultados.append((conv.asignado_a_id is None) == valor)
        elif campo == 'contacto__sesion_id':
            resultados.append(conv.sesion.pk == valor)
        elif campo == 'contacto__sesion__proveedor__in':
            resultados.append(conv.sesion.proveedor in valor)
        else:
            raise AssertionError(f'Filtro no previsto en la simulación: {campo}')
    resultado = all(resultados) if q.connector == Q.AND else any(resultados)
    return not resultado if q.negated else resultado


class SinBaseDeDatos(unittest.TestCase):
    """Corta y anota todo intento de abrir la base (se anota porque hay código que captura Exception)."""

    def setUp(self):
        self.accesos_a_la_base = []

        def bloquear(conexion):
            self.accesos_a_la_base.append(conexion.alias)
            raise AssertionError('La prueba intentó usar la base de datos')

        self.parchear(mock.patch.object(BaseDatabaseWrapper, 'ensure_connection', autospec=True, side_effect=bloquear))
        self.fabrica = RequestFactory(SERVER_NAME='127.0.0.1')

    def tearDown(self):
        self.assertEqual(self.accesos_a_la_base, [], 'La prueba intentó usar la base de datos')

    def parchear(self, parche):
        simulado = parche.start()
        self.addCleanup(parche.stop)
        return simulado

    def peticion(self, ruta, usuario=None, **datos):
        request = self.fabrica.get(ruta, data=datos)
        request.user = usuario or AnonymousUser()
        request.session = {}
        return request


class AlcancePorEquipoTest(SinBaseDeDatos):
    """`filtro_conversaciones_visibles` = juntar `filtro_conversaciones_por_rol` sesión por sesión."""

    def setUp(self):
        super().setUp()
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_visibles', side_effect=visibles))
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_vista_completa', side_effect=vista_completa))
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_de_asesor', side_effect=de_asesor))
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_legibles', side_effect=legibles))
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_legibles_vista_completa', side_effect=legibles_vista_completa))
        self.parchear(mock.patch.object(permisos_sesion, 'sesiones_legibles_de_asesor', side_effect=legibles_de_asesor))
        if hasattr(permisos_sesion, 've_toda_la_plataforma'):
            self.parchear(mock.patch.object(permisos_sesion, 've_toda_la_plataforma', side_effect=lambda u: u.is_superuser))

    @staticmethod
    def referencia(usuario, alcance=visibles):
        """Lo que el usuario ve recorriendo el inbox sesión por sesión con las reglas de siempre."""
        vistas = set()
        for conv in CONVERSACIONES:
            if conv.sesion.pk not in alcance(usuario):
                continue
            rol = permisos_sesion.rol_en_sesion(usuario, conv.sesion)
            if rol in ('superuser', 'supervisor') or (rol == 'asesor' and conv.asignado_a_id in (None, usuario.id)):
                vistas.add(conv.pk)
        return vistas

    def bandeja_de(self, usuario):
        q = permisos_sesion.filtro_conversaciones_visibles(usuario)
        return {conv.pk for conv in CONVERSACIONES if evaluar(q, conv)}

    def test_sin_leer_por_red_con_el_alcance_de_la_pestana_de_antes(self):
        original = QuerySet.filter
        for pk, simulado in USUARIOS.items():
            usuario = UsuarioModelo(pk=pk, is_superuser=simulado.is_superuser)
            capturados = []

            def filtrar(qs, *args, **kwargs):
                capturados.extend(q for q in args if isinstance(q, Q))
                return original(qs, *args, **kwargs)

            with mock.patch.object(QuerySet, 'filter', filtrar), mock.patch.object(QuerySet, '__iter__', lambda qs: iter([])):
                self.assertEqual(bandeja.no_leidas_por_red(usuario), {})
            alcance = Q()
            for q in capturados:
                alcance &= q
            contadas = {conv.pk for conv in CONVERSACIONES if evaluar(alcance, conv)}
            antes = {conv.pk for conv in CONVERSACIONES if conv.sesion.pk in visibles(usuario)
                     and (conv.sesion.pk in vista_completa(usuario) or conv.asignado_a_id == usuario.id)}
            self.assertEqual(contadas, antes, pk)
        self.assertIn(110, contadas)

    def test_coincide_con_el_inbox_sesion_por_sesion_para_cada_usuario(self):
        for usuario in USUARIOS.values():
            with self.subTest(usuario=usuario.pk):
                self.assertEqual(self.bandeja_de(usuario), self.referencia(usuario))

    def test_nunca_mezcla_clientes(self):
        cliente_a = {c.pk for c in CONVERSACIONES if c.sesion.usuario_id == DUENO_A}
        cliente_b = {c.pk for c in CONVERSACIONES if c.sesion.usuario_id == DUENO_B}
        for pk in (DUENO_A, SUPERVISOR_A, ASESOR_A):
            self.assertFalse(self.bandeja_de(USUARIOS[pk]) & cliente_b, pk)
        for pk in (DUENO_B, ASESOR_B):
            self.assertFalse(self.bandeja_de(USUARIOS[pk]) & cliente_a, pk)
        self.assertEqual(self.bandeja_de(USUARIOS[SIN_EQUIPO]), set())

    def bandeja_todas(self, usuario, proveedores=('meta', 'baileys', 'instagram', 'messenger', 'tiktok'), cuenta=None):
        q = bandeja.filtro_bandeja_todas(usuario, proveedores, cuenta)
        return {conv.pk for conv in CONVERSACIONES if evaluar(q, conv)}

    def test_todas_sin_cuenta_es_el_inbox_de_cada_sesion_en_las_redes_que_abre(self):
        for usuario in USUARIOS.values():
            self.assertEqual(self.bandeja_todas(usuario), self.referencia(usuario, legibles), usuario.pk)
        self.assertEqual(self.bandeja_todas(USUARIOS[DUENO_A], proveedores=('meta', 'baileys')), {100, 101, 102, 103})
        self.assertEqual(self.bandeja_todas(USUARIOS[DUENO_A], proveedores=('messenger',)), {120})
        self.assertEqual(self.bandeja_todas(USUARIOS[ASESOR_A], proveedores=('messenger',)), {120})

    def test_todas_con_cuenta_de_otro_equipo_o_inexistente_no_muestra_nada(self):
        for usuario_pk, cuenta in ((DUENO_A, 20), (SUPERVISOR_A, 20), (ASESOR_A, 20), (DUENO_B, 10), (ASESOR_B, 11),
                                   (ASESOR_DOS, 21), (SIN_EQUIPO, 10), (DUENO_A, 999), (ADMIN, 10),
                                   (DUENO_B, 12), (ASESOR_B, 12), (DUENO_B, 21), (ASESOR_B, 21)):
            with self.subTest(usuario=usuario_pk, cuenta=cuenta):
                self.assertEqual(self.bandeja_todas(USUARIOS[usuario_pk], cuenta=cuenta), set())

    def test_todas_con_cuenta_propia_solo_esa_cuenta(self):
        self.assertEqual(self.bandeja_todas(USUARIOS[DUENO_A], cuenta=11), {110, 111})
        self.assertEqual(self.bandeja_todas(USUARIOS[ASESOR_DOS], cuenta=20), {200, 201, 202})
        self.assertEqual(self.bandeja_todas(USUARIOS[ASESOR_A], cuenta=10), {100, 101})
        self.assertEqual(self.bandeja_todas(USUARIOS[DUENO_A], cuenta=12), {120})

    def test_casos_concretos(self):
        self.assertEqual(self.bandeja_de(USUARIOS[DUENO_A]), {100, 101, 102, 103, 110, 111})
        self.assertEqual(self.bandeja_de(USUARIOS[ASESOR_A]), {100, 101})
        self.assertEqual(self.bandeja_de(USUARIOS[ASESOR_DOS]), {100, 103, 200, 201, 202})
        self.assertEqual(self.bandeja_de(USUARIOS[ADMIN]), {110, 111})


class ConsultasRealesTest(SinBaseDeDatos):
    """El SQL real (compilado, sin ejecutar) lleva los filtros que la simulación da por hechos."""

    def test_sesiones_de_asesor(self):
        sql = str(permisos_sesion.sesiones_de_asesor(UsuarioModelo(pk=ASESOR_A)).query)
        self.assertIn('"rol" = asesor', sql)
        self.assertIn('"activo"', sql)
        self.assertIn(f'"usuario_id" = {ASESOR_A}', sql)

    def test_filtro_y_contadores_por_red(self):
        usuario = UsuarioModelo(pk=ASESOR_A, is_superuser=False)
        capturadas = []

        def capturar(qs):
            capturadas.append(str(qs.query))
            return iter([])

        sql = str(ConversacionWhatsApp.objects.filter(permisos_sesion.filtro_conversaciones_visibles(usuario)).query)
        with mock.patch.object(QuerySet, '__iter__', capturar):
            self.assertEqual(bandeja.no_leidas_por_red(usuario), {})
        self.assertIn('"asignado_a_id" IS NULL', sql)
        self.assertIn(f'"asignado_a_id" = {ASESOR_A}', sql)
        self.assertIn('= supervisor', sql)
        self.assertIn('= asesor', sql)
        agrupada = capturadas[0]
        self.assertIn('GROUP BY "whatsapp_sesionwhatsapp"."proveedor"', agrupada)
        self.assertIn('NOT "whatsapp_mensajewhatsapp"."leido"', agrupada)
        self.assertIn('"estado_conversacion" = 0', agrupada)
        self.assertNotIn('"asignado_a_id" IS NULL', agrupada)
        self.assertIn(f'"asignado_a_id" = {ASESOR_A}', agrupada)
        self.assertIn('= supervisor', agrupada)

    def test_consulta_de_todas_lleva_alcance_red_cuenta_y_pagina(self):
        conteos = []

        def contar(qs):
            conteos.append(str(qs.query))
            return 120

        with mock.patch.object(QuerySet, 'count', contar):
            pagina = view_bandeja._consultar_todas(UsuarioModelo(pk=ASESOR_A, is_superuser=False), 'abiertas', ['meta'], 20, 'ana', '1')
        sql = str(pagina.object_list.query)
        for fragmento in ('"whatsapp_sesionwhatsapp"."proveedor" IN (meta)', '"whatsapp_contacto"."sesion_id" = 20',
                          f'"asignado_a_id" = {ASESOR_A}', '"asignado_a_id" IS NULL', 'COUNT(', 'LIMIT 50',
                          'ORDER BY "whatsapp_contacto"."fecha_ultimo_mensaje" DESC NULLS LAST'):
            self.assertIn(fragmento, sql)
        self.assertRegex(sql, r'"whatsapp_contacto"\."contacto_nombre"(::text)?\)? (LIKE|ILIKE) (UPPER\()?%ana%')

        def condiciones(nodo):
            for hijo in getattr(nodo, 'children', ()):
                if hasattr(hijo, 'children'):
                    yield from condiciones(hijo)
                else:
                    yield hijo
        busqueda = {(c.lhs.target.name, c.lookup_name, c.rhs) for c in condiciones(pagina.object_list.query.where)
                    if getattr(getattr(c, 'lhs', None), 'target', None) is not None and c.rhs == 'ana'}
        self.assertEqual(busqueda, {('contacto_nombre', 'icontains', 'ana'), ('contacto_numero', 'icontains', 'ana')})
        self.assertIn('COUNT(U0."id")', sql)
        self.assertNotIn('GROUP BY', sql)
        self.assertEqual(len(conteos), 1)
        self.assertNotIn('GROUP BY', conteos[0])

    def test_el_conteo_del_paginador_no_calcula_no_leidos(self):
        from django.db.models.sql.compiler import SQLCompiler
        consultas = []

        def ejecutar(compilador, *args, **kwargs):
            consultas.append(compilador.as_sql()[0])
            return (120,)

        for estado in ('abiertas', 'cerradas'):
            consultas.clear()
            with mock.patch.object(SQLCompiler, 'execute_sql', ejecutar):
                pagina = view_bandeja._consultar_todas(UsuarioModelo(pk=ASESOR_A, is_superuser=False), estado, ['meta'], 20, 'ana', '1')
            self.assertEqual((len(consultas), pagina.paginator.count), (1, 120), estado)
            self.assertTrue(consultas[0].startswith('SELECT COUNT(*)'), consultas[0][:80])
            for fuera in ('GROUP BY', '"leido"', 'ultimo_texto', 'no_leidos'):
                self.assertNotIn(fuera, consultas[0], estado)

    def test_caducadas_de_todas_usan_la_misma_ventana_que_whatsapp(self):
        from datetime import datetime
        consultas = {}
        with mock.patch.object(QuerySet, 'count', lambda qs: 120), \
                mock.patch('django.utils.timezone.now', return_value=datetime(2026, 11, 26, 12, 0)):
            for estado in ('abiertas', 'caducadas'):
                pagina = view_bandeja._consultar_todas(UsuarioModelo(pk=ASESOR_A, is_superuser=False), estado,
                                                       ['baileys', 'meta'], None, '', '1')
                consultas[estado] = str(pagina.object_list.query)

        def donde(sql):
            resto = sql[sql.index(' FROM "whatsapp_conversacionwhatsapp"'):]
            return resto[resto.index(' WHERE '):]

        abiertas, caducadas = donde(consultas['abiertas']), donde(consultas['caducadas'])
        ventana = 'ORDER BY U0."fecha" DESC LIMIT 1) <= 2026-11-25 12:00:00'
        for fragmento in ('NOT "whatsapp_conversacionwhatsapp"."conversacion_finalizada" AND "whatsapp_conversacionwhatsapp"."estado_conversacion" = 0',
                          'AND "whatsapp_sesionwhatsapp"."proveedor" = meta AND (SELECT U0."fecha"', ventana,
                          '"whatsapp_sesionwhatsapp"."proveedor" IN (baileys, meta)',
                          f'"asignado_a_id" = {ASESOR_A}', '"asignado_a_id" IS NULL', 'LIMIT 50'):
            self.assertIn(fragmento, caducadas)
        self.assertNotIn('"fecha_hora_expira"', caducadas)
        self.assertIn('NOT CASE WHEN ("whatsapp_conversacionwhatsapp"."fecha_hora_expira"', abiertas)
        self.assertIn('NOT ("whatsapp_sesionwhatsapp"."proveedor" = meta AND (SELECT U0."fecha"', abiertas)
        self.assertIn(ventana, abiertas)

    def test_contadores_suman_proveedores_por_red(self):
        filas = [
            {'contacto__sesion__proveedor': 'meta', 'total': 2},
            {'contacto__sesion__proveedor': 'baileys', 'total': 3},
            {'contacto__sesion__proveedor': 'messenger', 'total': 1},
            {'contacto__sesion__proveedor': 'raro', 'total': 9},
        ]
        manager = mock.MagicMock()
        manager.filter.return_value.values.return_value.annotate.return_value.order_by.return_value = filas
        usuario = Usuario(DUENO_A)
        with mock.patch.object(ConversacionWhatsApp, 'objects', manager), \
                mock.patch.object(permisos_sesion, 'sesiones_visibles', return_value='visibles') as vis, \
                mock.patch.object(permisos_sesion, 'sesiones_vista_completa', return_value='completas'):
            self.assertEqual(bandeja.no_leidas_por_red(usuario), {'whatsapp': 5, 'facebook': 1})
        vis.assert_called_once_with(usuario)
        self.assertEqual(manager.filter.call_args.args,
                         (Q(contacto__sesion__in='visibles'), Q(contacto__sesion__in='completas') | Q(asignado_a=usuario)))


class CatalogoTest(SinBaseDeDatos):
    def test_estados_por_red(self):
        self.assertEqual(bandeja.estados_de_red('whatsapp'), ['abiertas', 'caducadas', 'por-reconectar', 'cerradas'])
        self.assertEqual(bandeja.estados_de_red('instagram'), ['abiertas', 'por-reconectar', 'cerradas'])
        self.assertEqual(bandeja.estados_de_red('facebook'), ['abiertas', 'cerradas'])
        self.assertEqual(bandeja.estados_de_red('tiktok'), ['abiertas', 'cerradas'])

    def test_red_de_canal(self):
        self.assertEqual(bandeja.red_de_canal(None), 'whatsapp')
        self.assertEqual(bandeja.red_de_canal(''), 'whatsapp')
        self.assertEqual(bandeja.red_de_canal('messenger'), 'facebook')
        self.assertEqual(bandeja.red_de_canal('instagram'), 'instagram')

    def test_llaves_y_urls_de_la_bandeja(self):
        self.assertEqual(bandeja.url_conversaciones_red('whatsapp', 'caducadas'), '/conversaciones/whatsapp/caducadas/')
        self.assertEqual(bandeja.url_conversaciones_red('facebook', 'cerradas'), '/conversaciones/facebook/cerradas/')
        self.assertEqual(bandeja.url_conversaciones_red('facebook', 'por-reconectar'), '')
        self.assertEqual(bandeja.url_conversaciones('instagram', 'cerradas'), '/conversaciones/instagram/cerradas/')
        self.assertEqual(bandeja.url_comentarios_red('facebook'), '/comentarios/facebook/')
        self.assertEqual(bandeja.url_comentarios_red('todas'), '')
        self.assertEqual(bandeja.llaves_de_red()['/conversaciones/whatsapp/caducadas/'], '/whatsapp/conversaciones-caducadas/')
        self.assertEqual(bandeja.llaves_de_red()['/comentarios/facebook/'], '/facebook/comentarios/')

    def test_branding_solo_cambia_dentro_de_la_bandeja(self):
        fuera = bandeja.branding_inbox(self.peticion('/instagram/conversaciones/'), 'instagram')
        self.assertEqual(fuera['url_finalizadas'], '/instagram/conversaciones-finalizadas/')
        dentro = bandeja.branding_inbox(self.peticion('/conversaciones/instagram/abiertas/'), 'instagram')
        self.assertEqual(dentro['url_conversaciones'], '/conversaciones/instagram/abiertas/')
        self.assertEqual(dentro['url_finalizadas'], '/conversaciones/instagram/cerradas/')
        self.assertEqual(dentro['url_pendientes'], '/conversaciones/instagram/por-reconectar/')
        self.assertEqual(dentro['url_sesiones'], '/whatsapp/sesiones/?red=instagram')
        whatsapp = bandeja.branding_inbox(self.peticion('/conversaciones/whatsapp/caducadas/'), None)
        self.assertEqual(whatsapp['url_caducadas'], '/conversaciones/whatsapp/caducadas/')
        facebook = bandeja.branding_inbox(self.peticion('/conversaciones/facebook/abiertas/'), 'messenger')
        self.assertEqual(facebook['url_pendientes'], '')
        self.assertFalse(fuera is dentro)


ASESORES = ('/crm/cliente/', '/whatsapp/conversaciones-finalizadas/', '/whatsapp/conversaciones/')


class PermisosTest(SinBaseDeDatos):
    def test_misma_regla_que_secure_module(self):
        self.assertTrue(bandeja.puede_abrir(None, '/lo-que-sea/'))
        self.assertTrue(bandeja.puede_abrir(('/whatsapp/conversaciones/',), '/WhatsApp/Conversaciones/'))
        self.assertFalse(bandeja.puede_abrir(('/whatsapp/conversaciones/',), '/whatsapp/conversaciones-caducadas/x'))
        self.assertTrue(bandeja.puede_abrir(('/whatsapp/conversaciones',), '/whatsapp/conversaciones-caducadas/'))
        self.assertFalse(bandeja.puede_abrir((), '/conversaciones/'))
        self.assertFalse(bandeja.puede_abrir(('/conversaciones/',), ''))

    def test_rutas_sin_staff_ni_superusuario(self):
        self.assertIsNone(bandeja.rutas_del_usuario(Usuario(ADMIN, is_superuser=True)))
        self.assertEqual(bandeja.rutas_del_usuario(Usuario(SIN_EQUIPO, is_staff=False)), ())

    def test_conversaciones_con_permisos_de_antes(self):
        self.assertEqual(bandeja.ruta_permiso_conversaciones(ASESORES, 'whatsapp', 'abiertas'), '/conversaciones/whatsapp/abiertas/')
        self.assertEqual(bandeja.ruta_permiso_conversaciones(ASESORES, 'whatsapp', 'cerradas'),
                         '/conversaciones/whatsapp/cerradas/')
        llaves = ('/conversaciones/whatsapp/abiertas/', '/conversaciones/whatsapp/cerradas/')
        self.assertEqual(bandeja.ruta_permiso_conversaciones(llaves, 'whatsapp', 'abiertas'), '/conversaciones/whatsapp/abiertas/')
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(llaves, 'whatsapp', 'caducadas'))
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(ASESORES, 'whatsapp', 'caducadas'))
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(ASESORES, 'instagram', 'abiertas'))
        for red in bandeja.REDES:
            for estado in bandeja.estados_de_red(red):
                self.assertIsNone(bandeja.ruta_permiso_conversaciones(('/conversaciones/',), red, estado), (red, estado))
        con_entrada = ASESORES + ('/conversaciones/',)
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(con_entrada, 'whatsapp', 'caducadas'))
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(con_entrada, 'whatsapp', 'por-reconectar'))
        self.assertIsNone(bandeja.ruta_permiso_conversaciones(con_entrada, 'instagram', 'abiertas'))
        self.assertEqual(bandeja.ruta_permiso_conversaciones(con_entrada, 'whatsapp', 'abiertas'), '/conversaciones/whatsapp/abiertas/')
        self.assertEqual(bandeja.ruta_permiso_conversaciones(None, 'tiktok', 'cerradas'), '/conversaciones/tiktok/cerradas/')

    def test_comentarios_y_todas(self):
        dos = ('/instagram/comentarios/', '/facebook/comentarios/')
        self.assertEqual(bandeja.ruta_permiso_comentarios(dos, 'facebook', ['instagram', 'facebook']), '/comentarios/facebook/')
        self.assertEqual(bandeja.ruta_permiso_comentarios(dos, 'todas', ['instagram', 'facebook']), '/comentarios/instagram/')
        llaves = ('/comentarios/instagram/', '/comentarios/facebook/')
        self.assertEqual(bandeja.ruta_permiso_comentarios(llaves, 'todas', ['instagram', 'facebook']), '/comentarios/instagram/')
        self.assertIsNone(bandeja.ruta_permiso_comentarios(dos[:1], 'todas', ['instagram', 'facebook']))
        self.assertIsNone(bandeja.ruta_permiso_comentarios(dos, 'tiktok', ['tiktok']))
        for red, redes in (('todas', []), ('todas', ['instagram', 'facebook']), ('instagram', ['instagram'])):
            self.assertIsNone(bandeja.ruta_permiso_comentarios(('/comentarios/',), red, redes), red)

    def test_guardia_evalua_la_ruta_del_permiso_y_la_vista_recibe_la_peticion_original(self):
        vistas = []

        def guardia(vista):
            def envuelta(copia):
                vistas.append(copia.path)
                return vista(copia)
            return envuelta

        recibidas = []
        with mock.patch.object(bandeja, 'secure_module', guardia):
            request = self.peticion('/conversaciones/whatsapp/abiertas/')
            bandeja.con_guardia(request, '/whatsapp/conversaciones/', lambda req, **kw: recibidas.append((req, kw)) or 'ok',
                                canal_fijo=None)
        self.assertEqual(vistas, ['/whatsapp/conversaciones/'])
        self.assertIs(recibidas[0][0], request)
        self.assertEqual(request.path, '/conversaciones/whatsapp/abiertas/')
        self.assertEqual(recibidas[0][1], {'canal_fijo': None})


class BarraTest(SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=ASESORES))
        self.redes = self.parchear(mock.patch.object(bandeja, 'redes_conversacion', return_value=['whatsapp', 'facebook']))
        self.no_leidas = self.parchear(mock.patch.object(bandeja, 'no_leidas_por_red', return_value={'whatsapp': 4, 'facebook': 2}))

    def test_asesor_con_permisos_de_antes(self):
        barra = bandeja.barra_conversaciones(self.peticion('/whatsapp/conversaciones/', Usuario(ASESOR_A)), None, 'abiertas',
                                             {'total_abiertas': 7, 'total_caducadas': 2, 'total_finalizadas': 30,
                                              'total_sin_leer': 3})
        self.assertEqual([(r['clave'], r['activa'], r['contador']) for r in barra['redes']], [('whatsapp', True, 4)])
        self.no_leidas.assert_called_once()
        self.assertEqual([e['clave'] for e in barra['estados']], ['abiertas', 'cerradas'])
        self.assertEqual(barra['estados'][0], {
            'clave': 'abiertas', 'nombre': 'Abiertas', 'icono': 'fa fa-comment-dots', 'ayuda': 'Conversaciones en curso',
            'url': '/conversaciones/whatsapp/abiertas/', 'activo': True, 'total': 7, 'id_total': 'total-abiertas-badge',
        })
        self.assertEqual(barra['estados'][1]['id_total'], 'total-finalizadas-badge')
        self.assertFalse(barra['puede_conectar'])
        self.assertEqual(barra['url_conversaciones'], '/conversaciones/')
        self.assertEqual((barra['area'], barra['areas']), ('Mensajes', []))

    def test_area_seguimiento_enlaza_conversaciones_y_comentarios(self):
        self.rutas.return_value = ASESORES + ('/facebook/comentarios/',)
        barra = bandeja.barra_conversaciones(self.peticion('/whatsapp/conversaciones/', Usuario(DUENO_A)), None, 'abiertas')
        self.assertEqual([(a['nombre'], a['url'], a['activa']) for a in barra['areas']],
                         [('Conversaciones', '/conversaciones/', True), ('Comentarios', '/comentarios/', False)])
        self.assertEqual(bandeja.areas_seguimiento(('/comentarios/',), 'comentarios'), [])
        self.assertEqual(len(bandeja.areas_seguimiento(None, 'comentarios')), 2)

    def test_cambiar_de_red_conserva_el_estado_y_cuenta_cada_red(self):
        self.rutas.return_value = None
        barra = bandeja.barra_conversaciones(self.peticion('/conversaciones/whatsapp/cerradas/', Usuario(DUENO_A)),
                                             None, 'cerradas')
        self.assertEqual({r['clave']: (r['url'], r['contador']) for r in barra['redes']}, {
            'todas': ('/conversaciones/todas/cerradas/', 6),
            'whatsapp': ('/conversaciones/whatsapp/cerradas/', 4), 'facebook': ('/conversaciones/facebook/cerradas/', 2),
        })
        self.assertEqual(barra['redes'][0]['clave'], 'todas')
        caducadas = bandeja.barra_conversaciones(self.peticion('/conversaciones/whatsapp/caducadas/', Usuario(DUENO_A)),
                                                 None, 'caducadas')
        self.assertEqual({r['clave']: r['url'] for r in caducadas['redes']}['facebook'], '/conversaciones/facebook/abiertas/')
        self.assertEqual({r['clave']: r['url'] for r in caducadas['redes']}['todas'], '/conversaciones/todas/caducadas/')
        self.assertEqual([e['clave'] for e in caducadas['estados']], ['abiertas', 'caducadas', 'por-reconectar', 'cerradas'])
        self.assertIsNone(caducadas['estados'][2]['total'])
        self.assertEqual(caducadas['url_conversaciones'], '/conversaciones/')

    def test_la_red_actual_aparece_aunque_no_tenga_sesiones(self):
        self.redes.return_value = []
        barra = bandeja.barra_conversaciones(self.peticion('/whatsapp/conversaciones/', Usuario(SIN_EQUIPO)), None, 'abiertas')
        self.assertEqual([(r['clave'], r['activa'], r['contador']) for r in barra['redes']], [('whatsapp', True, 0)])
        self.no_leidas.assert_not_called()
        self.assertEqual([e['clave'] for e in barra['estados']], ['abiertas', 'cerradas'])
        self.assertTrue(barra['sin_redes'])

    def test_barra_de_todas(self):
        self.rutas.return_value = None
        barra = bandeja.barra_todas(self.peticion('/conversaciones/todas/abiertas/', Usuario(DUENO_A)), 'abiertas',
                                    ['whatsapp', 'facebook'], cuenta=11)
        self.assertEqual([(r['clave'], r['activa'], r['contador']) for r in barra['redes']],
                         [('todas', True, 6), ('whatsapp', False, 4), ('facebook', False, 2)])
        self.assertEqual([(e['clave'], e['url']) for e in barra['estados']],
                         [('abiertas', '/conversaciones/todas/abiertas/?cuenta=11'),
                          ('caducadas', '/conversaciones/todas/caducadas/?cuenta=11'),
                          ('cerradas', '/conversaciones/todas/cerradas/?cuenta=11')])
        self.rutas.return_value = ASESORES
        solo_whatsapp = bandeja.barra_todas(self.peticion('/conversaciones/todas/abiertas/', Usuario(ASESOR_A)), 'abiertas', ['whatsapp'])
        self.assertEqual([r['clave'] for r in solo_whatsapp['redes']], ['todas', 'whatsapp'])
        self.assertEqual([e['clave'] for e in solo_whatsapp['estados']], ['abiertas', 'cerradas'])
        self.rutas.return_value = None
        self.redes.return_value = ['instagram', 'facebook']
        sin_whatsapp = bandeja.barra_todas(self.peticion('/conversaciones/todas/abiertas/', Usuario(DUENO_A)), 'abiertas', ['instagram', 'facebook'])
        self.assertEqual([e['clave'] for e in sin_whatsapp['estados']], ['abiertas', 'cerradas'])

    def test_comentarios(self):
        self.rutas.return_value = ('/instagram/comentarios/', '/facebook/comentarios/')
        with mock.patch.object(bandeja, 'redes_comentario', return_value=['instagram', 'facebook']), \
                mock.patch.object(bandeja, 'nuevos_por_red', return_value={'instagram': 3, 'facebook': 1}):
            barra = bandeja.barra_comentarios(self.peticion('/comentarios/todas/', Usuario(DUENO_A)), None)
            facebook = bandeja.barra_comentarios(self.peticion('/comentarios/facebook/', Usuario(DUENO_A)), 'facebook')
        self.assertEqual([(r['clave'], r['activa'], r['contador']) for r in barra['redes']],
                         [('todas', True, 0), ('instagram', False, 3), ('facebook', False, 1)])
        self.assertEqual([(r['clave'], r['contador']) for r in facebook['redes']], [('todas', 4), ('instagram', 3), ('facebook', 0)])
        self.rutas.return_value = ('/comentarios/',)
        with mock.patch.object(bandeja, 'redes_comentario', return_value=['instagram', 'facebook']), \
                mock.patch.object(bandeja, 'nuevos_por_red', return_value={}):
            solo_entrada = bandeja.barra_comentarios(self.peticion('/comentarios/todas/', Usuario(DUENO_A)), None)
        self.assertEqual(solo_entrada['redes'], [])

    def test_comentarios_sin_cuentas(self):
        with mock.patch.object(bandeja, 'redes_comentario', return_value=[]), \
                mock.patch.object(bandeja, 'nuevos_por_red') as nuevos:
            barra = bandeja.barra_comentarios(self.peticion('/comentarios/todas/', Usuario(ASESOR_A)), None)
        nuevos.assert_not_called()
        self.assertTrue(barra['sin_redes'])


class DespachoConversacionesTest(SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario', return_value=None))
        self.redes = self.parchear(mock.patch.object(bandeja, 'redes_conversacion', return_value=['instagram', 'facebook']))
        self.pedido = self.parchear(mock.patch.object(view_bandeja, '_destino_pedido', return_value=None))
        self.guardia = self.parchear(mock.patch.object(bandeja, 'con_guardia', return_value=HttpResponse('ok')))
        self.usuario = Usuario(DUENO_A)

    def abrir(self, ruta, red=None, estado=None, **datos):
        return view_bandeja.bandejaConversacionesView(self.peticion(ruta, self.usuario, **datos), red=red, estado=estado)

    def test_la_raiz_va_a_la_primera_red_y_conserva_la_consulta(self):
        respuesta = self.abrir('/conversaciones/', sesion='abc', action='send', load_conversations='1')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/conversaciones/todas/abiertas/?sesion=abc'))
        self.redes.return_value = ['instagram']
        respuesta = self.abrir('/conversaciones/', sesion='abc', action='send')
        self.assertEqual(respuesta['Location'], '/conversaciones/instagram/abiertas/?sesion=abc')
        respuesta = self.abrir('/conversaciones/?red=instagram&estado=cerradas')
        self.assertEqual(respuesta['Location'], '/conversaciones/instagram/cerradas/')
        self.guardia.assert_not_called()

    def test_entrada_estable_por_cuenta(self):
        from urllib.parse import parse_qs, urlparse
        from core.funciones import decrypt_sesion_id
        with mock.patch.object(view_bandeja, '_cuenta_visible', return_value=(11, 'instagram')) as visible:
            for ruta, destino in (('/conversaciones/?red=instagram&cuenta=11', '/conversaciones/instagram/abiertas/'),
                                  ('/conversaciones/?cuenta=11&estado=cerradas', '/conversaciones/instagram/cerradas/')):
                respuesta = self.abrir(ruta)
                url = urlparse(respuesta['Location'])
                self.assertEqual((respuesta.status_code, url.path), (302, destino))
                token = parse_qs(url.query)['sesion'][0]
                self.assertNotEqual(token, '11')
                self.assertEqual(decrypt_sesion_id(token), 11)
        self.assertEqual(visible.call_args.args[1], '11')
        self.guardia.assert_not_called()

    def test_cuenta_de_otro_equipo_o_inexistente_no_muestra_nada(self):
        for visible, red in ((None, 'whatsapp'), ((20, 'baileys'), 'instagram')):
            self.guardia.reset_mock()
            with mock.patch.object(view_bandeja, '_cuenta_visible', return_value=visible):
                respuesta = self.abrir(f'/conversaciones/?red={red}&cuenta=20')
            self.assertEqual(respuesta.status_code, 200)
            args, kw = self.guardia.call_args
            self.assertIs(args[2], view_bandeja._render_sin_canales)
            self.assertEqual(kw, {'sin_permiso': False, 'cuenta_no_disponible': True})

    def test_cuenta_visible_consulta_solo_las_sesiones_del_usuario(self):
        capturadas = []

        def capturar(qs):
            capturadas.append(str(qs.query))
            return iter([])

        with mock.patch.object(QuerySet, '__iter__', capturar):
            self.assertIsNone(view_bandeja._cuenta_visible(UsuarioModelo(pk=DUENO_A), '20'))
            self.assertIsNone(view_bandeja._cuenta_visible(UsuarioModelo(pk=DUENO_A), 'x'))
        self.assertEqual(len(capturadas), 1)
        self.assertIn(f'"usuario_id" = {DUENO_A}', capturadas[0])
        self.assertIn('"id" = 20', capturadas[0])

    def test_todas_respeta_los_permisos_de_antes(self):
        self.rutas.return_value = ASESORES
        self.redes.return_value = ['whatsapp', 'instagram']
        self.abrir('/conversaciones/todas/abiertas/', 'todas', 'abiertas')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/conversaciones/whatsapp/abiertas/', view_bandeja._render_todas))
        self.assertEqual(kw, {'estado': 'abiertas', 'redes': ['whatsapp']})
        self.assertEqual(self.abrir('/conversaciones/todas/caducadas/', 'todas', 'caducadas')['Location'],
                         '/conversaciones/todas/abiertas/')

    def test_enlace_a_una_conversacion_va_a_su_red_y_estado(self):
        self.pedido.return_value = ('facebook', 'cerradas')
        respuesta = self.abrir('/conversaciones/', conv='tok')
        self.assertEqual(respuesta['Location'], '/conversaciones/facebook/cerradas/?conv=tok')

    def test_conversacion_de_una_sesion_ajena_al_selector_no_entra_en_bucle(self):
        self.pedido.return_value = ('whatsapp', 'abiertas')
        respuesta = self.abrir('/conversaciones/whatsapp/abiertas/', 'whatsapp', 'abiertas', conv='tok')
        self.assertEqual(respuesta.status_code, 200)
        self.guardia.assert_called_once()

    def test_red_sin_sesiones_vuelve_a_la_raiz(self):
        respuesta = self.abrir('/conversaciones/tiktok/abiertas/', 'tiktok', 'abiertas')
        self.assertEqual(respuesta['Location'], '/conversaciones/')

    def test_estado_que_la_red_no_tiene(self):
        respuesta = self.abrir('/conversaciones/facebook/caducadas/', 'facebook', 'caducadas')
        self.assertEqual(respuesta['Location'], '/conversaciones/facebook/abiertas/')
        respuesta = self.abrir('/conversaciones/facebook/', 'facebook')
        self.assertEqual(respuesta['Location'], '/conversaciones/facebook/abiertas/')

    def test_delega_en_la_vista_de_cada_estado_con_la_guardia_unificada(self):
        casos = {
            ('instagram', 'abiertas'): ('/conversaciones/instagram/abiertas/', view_bandeja.conversacionesSinGuardia, 'instagram'),
            ('instagram', 'por-reconectar'): ('/conversaciones/instagram/por-reconectar/',
                                              view_bandeja.conversacionesPendienteReconexionSinGuardia, 'instagram'),
            ('facebook', 'cerradas'): ('/conversaciones/facebook/cerradas/', view_bandeja.conversacionesFinalizadasSinGuardia, 'messenger'),
        }
        for (red, estado), (permiso, vista, canal) in casos.items():
            self.guardia.reset_mock()
            self.abrir(f'/conversaciones/{red}/{estado}/', red, estado)
            args, kw = self.guardia.call_args
            self.assertEqual(args[1:], (permiso, vista))
            self.assertEqual(kw, {'canal_fijo': canal})

    def test_caducadas_de_whatsapp(self):
        self.redes.return_value = ['whatsapp']
        self.abrir('/conversaciones/whatsapp/caducadas/', 'whatsapp', 'caducadas')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/conversaciones/whatsapp/caducadas/', view_bandeja.conversacionesSinGuardia))
        self.assertEqual(kw, {'canal_fijo': None, 'forzar_caducada': True})

    def test_todas_caducadas_solo_whatsapp_con_su_permiso_de_caducadas(self):
        self.redes.return_value = ['whatsapp', 'instagram', 'facebook']
        self.abrir('/conversaciones/todas/caducadas/', 'todas', 'caducadas')
        args, kw = self.guardia.call_args
        self.assertEqual(args[1:], ('/conversaciones/whatsapp/caducadas/', view_bandeja._render_todas))
        self.assertEqual(kw, {'estado': 'caducadas', 'redes': ['whatsapp']})
        self.redes.return_value = ['instagram', 'facebook']
        self.assertEqual(self.abrir('/conversaciones/todas/caducadas/', 'todas', 'caducadas')['Location'], '/conversaciones/todas/abiertas/')

    def test_fila_caducada_abre_en_caducadas_de_su_red(self):
        from types import SimpleNamespace
        from urllib.parse import parse_qs, urlparse
        from core.funciones import decrypt_sesion_id
        conversacion = SimpleNamespace(id=42, contacto=SimpleNamespace(sesion=SimpleNamespace(proveedor='meta')))
        fila = view_bandeja._fila(conversacion, 'caducadas')
        url = urlparse(fila['url'])
        self.assertEqual((url.path, fila['red'], fila['caducada']), ('/conversaciones/whatsapp/caducadas/', 'whatsapp', True))
        self.assertEqual(decrypt_sesion_id(parse_qs(url.query)['conv'][0]), 42)
        abierta = view_bandeja._fila(conversacion, 'abiertas')
        self.assertEqual((urlparse(abierta['url']).path, abierta['caducada']), ('/conversaciones/whatsapp/abiertas/', False))

    def test_asesor_sin_entrada_unificada_usa_el_permiso_de_antes_y_no_gana_estados(self):
        self.rutas.return_value = ASESORES
        self.redes.return_value = ['whatsapp', 'instagram']
        self.abrir('/conversaciones/whatsapp/cerradas/', 'whatsapp', 'cerradas')
        self.assertEqual(self.guardia.call_args.args[1], '/conversaciones/whatsapp/cerradas/')
        respuesta = self.abrir('/conversaciones/whatsapp/caducadas/', 'whatsapp', 'caducadas')
        self.assertEqual(respuesta['Location'], '/conversaciones/whatsapp/abiertas/')
        self.guardia.reset_mock()
        self.abrir('/conversaciones/instagram/abiertas/', 'instagram', 'abiertas')
        self.assertEqual(self.guardia.call_args.args[1], '/conversaciones/instagram/abiertas/')

    def test_la_entrada_sola_no_abre_redes_ni_estados(self):
        self.rutas.return_value = ASESORES + ('/conversaciones/',)
        self.redes.return_value = ['whatsapp', 'instagram']
        respuesta = self.abrir('/conversaciones/whatsapp/caducadas/', 'whatsapp', 'caducadas')
        self.assertEqual(respuesta['Location'], '/conversaciones/whatsapp/abiertas/')
        respuesta = self.abrir('/conversaciones/whatsapp/por-reconectar/', 'whatsapp', 'por-reconectar')
        self.assertEqual(respuesta['Location'], '/conversaciones/whatsapp/abiertas/')
        self.guardia.assert_not_called()
        self.abrir('/conversaciones/instagram/abiertas/', 'instagram', 'abiertas')
        self.assertEqual(self.guardia.call_args.args[1], '/conversaciones/instagram/abiertas/')

    def test_post_o_ajax_fuera_de_lugar_recibe_json_403(self):
        request = self.fabrica.post('/conversaciones/tiktok/abiertas/', data={'action': 'send'})
        request.user, request.session = self.usuario, {}
        respuesta = view_bandeja.bandejaConversacionesView(request, red='tiktok', estado='abiertas')
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn(b'no est', respuesta.content)
        ajax = self.fabrica.get('/conversaciones/facebook/caducadas/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        ajax.user, ajax.session = self.usuario, {}
        self.assertEqual(view_bandeja.bandejaConversacionesView(ajax, red='facebook', estado='caducadas').status_code, 403)
        self.pedido.assert_not_called()

    def test_sin_ninguna_sesion_muestra_la_pantalla_vacia(self):
        self.redes.return_value = []
        self.rutas.return_value = ASESORES
        self.abrir('/conversaciones/')
        args, _ = self.guardia.call_args
        self.assertEqual(args[1:], ('/conversaciones/whatsapp/abiertas/', view_bandeja._render_sin_canales))
        self.abrir('/conversaciones/whatsapp/cerradas/', 'whatsapp', 'cerradas')
        self.assertEqual(self.guardia.call_args.args[2], view_bandeja._render_sin_canales)


class DespachoComentariosTest(SinBaseDeDatos):
    def setUp(self):
        super().setUp()
        self.rutas = self.parchear(mock.patch.object(bandeja, 'rutas_del_usuario',
                                                     return_value=('/instagram/comentarios/', '/facebook/comentarios/')))
        self.redes = self.parchear(mock.patch.object(bandeja, 'redes_comentario', return_value=['instagram', 'facebook']))
        self.guardia = self.parchear(mock.patch.object(bandeja, 'con_guardia', return_value=HttpResponse('ok')))

    def abrir(self, ruta, red=None, **datos):
        return view_bandeja.bandejaComentariosView(self.peticion(ruta, Usuario(DUENO_A), **datos), red=red)

    def test_raiz_va_a_todas_con_dos_redes(self):
        self.assertEqual(self.abrir('/comentarios/', estado='nuevo')['Location'], '/comentarios/todas/?estado=nuevo')

    def test_con_una_red_no_hay_todas(self):
        self.redes.return_value = ['facebook']
        self.assertEqual(self.abrir('/comentarios/todas/', 'todas')['Location'], '/comentarios/facebook/')

    def test_delega_con_el_canal(self):
        self.abrir('/comentarios/todas/', 'todas')
        self.assertEqual(self.guardia.call_args.args[1:], ('/comentarios/instagram/', view_bandeja.comentariosSinGuardia))
        self.assertEqual(self.guardia.call_args.kwargs, {'canal_fijo': None})
        self.abrir('/comentarios/facebook/', 'facebook')
        self.assertEqual(self.guardia.call_args.kwargs, {'canal_fijo': 'facebook'})

    def test_permiso_de_antes_por_red(self):
        self.rutas.return_value = ('/facebook/comentarios/',)
        self.assertEqual(self.abrir('/comentarios/', None)['Location'], '/comentarios/facebook/')
        self.assertEqual(self.abrir('/comentarios/instagram/', 'instagram')['Location'], '/comentarios/facebook/')
        self.abrir('/comentarios/facebook/', 'facebook')
        self.assertEqual(self.guardia.call_args.args[1], '/comentarios/facebook/')

    def test_sin_cuentas_muestra_el_vacio_detras_de_la_guardia(self):
        self.redes.return_value = []
        self.rutas.return_value = ASESORES
        self.assertEqual(self.abrir('/comentarios/', None)['Location'], '/comentarios/todas/')
        self.abrir('/comentarios/todas/', 'todas')
        self.assertEqual(self.guardia.call_args.args[1], '/comentarios/')

    def test_la_entrada_sola_no_abre_comentarios(self):
        self.rutas.return_value = ('/comentarios/',)
        self.assertEqual(self.abrir('/comentarios/facebook/', 'facebook')['Location'], '/comentarios/todas/')
        self.abrir('/comentarios/todas/', 'todas')
        self.assertEqual(self.guardia.call_args.args[1], '/comentarios/instagram/')


class EnlaceCerradaTest(SinBaseDeDatos):
    """El token `?conv=` de una conversación cerrada viaja codificado al redirigir (revisión v3, bajo 2)."""

    def test_el_token_conv_va_codificado(self):
        from types import SimpleNamespace
        from django.http import HttpResponseRedirect
        from whatsapp import view_conversaciones as vc
        conversacion = SimpleNamespace(id=5, conversacion_finalizada=True, sesion=SimpleNamespace(proveedor='meta'),
                                       contacto=SimpleNamespace(sesion=SimpleNamespace(id=3)))
        modelo = mock.MagicMock()
        modelo.objects.filter.return_value.select_related.return_value.first.return_value = conversacion
        with mock.patch.object(vc, 'addData'), mock.patch.object(vc, 'sesiones_visibles'), \
                mock.patch.object(vc, 'sesiones_legibles'), \
                mock.patch.object(vc, 'leer_sesion_id', return_value=None), \
                mock.patch.object(vc, 'decrypt_sesion_id', return_value=5), \
                mock.patch.object(vc, 'ConversacionWhatsApp', modelo), \
                mock.patch.object(vc, 'puede_ver_conversacion', return_value=True) as puede, \
                mock.patch.object(vc, 'redirect', HttpResponseRedirect):
            respuesta = vc.conversacionesSinGuardia(self.peticion('/conversaciones/whatsapp/abiertas/', Usuario(DUENO_A), conv='a+b/c=&x'))
        self.assertEqual(respuesta['Location'], '/conversaciones/whatsapp/cerradas/?conv=a%2Bb%2Fc%3D%26x')
        puede.assert_called_once()


def _luminancia(color):
    valores = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lineal = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in valores]
    return 0.2126 * lineal[0] + 0.7152 * lineal[1] + 0.0722 * lineal[2]


def contraste(texto, fondo):
    claro, oscuro = sorted((_luminancia(texto), _luminancia(fondo)), reverse=True)
    return (claro + 0.05) / (oscuro + 0.05)


RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
        return archivo.read()


class PlantillasTest(SinBaseDeDatos):
    """Barra superior "Bandeja de conversaciones" y acento cian (revisión v4)."""

    BANDEJA = {
        'area': 'Mensajes',
        'areas': [{'clave': 'conversaciones', 'nombre': 'Conversaciones', 'url': '/conversaciones/', 'activa': True},
                  {'clave': 'comentarios', 'nombre': 'Comentarios', 'url': '/comentarios/', 'activa': False}],
        'redes': [{'clave': 'todas', 'nombre': 'Todas', 'icono': 'fa fa-layer-group', 'url': '/conversaciones/todas/abiertas/',
                   'activa': False, 'contador': 5, 'etiqueta_contador': 'sin leer'},
                  {'clave': 'instagram', 'nombre': 'Instagram', 'icono': 'fab fa-instagram', 'url': '/conversaciones/instagram/abiertas/',
                   'activa': True, 'contador': 2, 'etiqueta_contador': 'sin leer'}],
        'estados': [{'clave': 'abiertas', 'nombre': 'Abiertas', 'icono': 'fa fa-comment-dots', 'ayuda': 'x', 'url': '#',
                     'activo': True, 'total': 7, 'id_total': 'total-abiertas-badge'}],
    }

    def render(self, parte):
        from django.template.loader import render_to_string
        return render_to_string('whatsapp/bandeja/_barra.html', {'bandeja': self.BANDEJA, 'parte': parte})

    def test_chips_de_la_barra_superior(self):
        html = self.render('filtros')
        self.assertIn('class="chat-filtros-redes"', html)
        self.assertIn('class="chat-filtro chat-filtro-instagram active" aria-current="page"', html)
        self.assertIn('class="chat-filtro chat-filtro-todas"', html)
        self.assertIn('<span class="chat-filtro-contador">2<span class="visually-hidden"> sin leer</span></span>', html)
        self.assertNotIn('cs-tabs', html)

    def test_columna_izquierda_sin_redes_ni_contador_duplicado(self):
        area, estados = self.render('area'), self.render('estados')
        self.assertIn('cs-bandeja-area', area)
        self.assertNotIn('chat-filtro', area + estados)
        self.assertIn('id="total-abiertas-badge"', estados)
        self.assertNotIn('cs-tab-count', estados)

    def test_las_pestanas_conservan_los_contadores_que_actualiza_el_tiempo_real(self):
        import re
        from django.template.loader import render_to_string
        estados = [{'clave': clave, 'nombre': info['nombre'], 'icono': info['icono'], 'ayuda': info['ayuda'], 'url': '#',
                    'activo': clave == 'abiertas', 'total': 3, 'id_total': info['id_total']}
                   for clave, info in bandeja.ESTADOS_CONVERSACION.items() if info['clave_total']]
        html = render_to_string('whatsapp/bandeja/_barra.html', {'bandeja': {'estados': estados}, 'parte': 'estados'})
        en_pestanas = set(re.findall(r'id="(total-[a-z]+-badge)"', html))
        for ruta in ('listado.html', 'listado_expirado.html', 'listado_pendiente_reconexion.html'):
            usados = set(re.findall(r"\$\('#(total-[a-z]+-badge)'\)", leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}')))
            self.assertLessEqual(usados, en_pestanas, ruta)
        self.assertEqual(en_pestanas, {'total-abiertas-badge', 'total-caducadas-badge', 'total-finalizadas-badge'})

    def test_base_chat_es_la_bandeja_de_conversaciones(self):
        base = leer('templates/base_chat.html')
        self.assertIn('{% block subtitulo_chat %}{% trans "Bandeja de conversaciones" %}{% endblock %}', base)
        self.assertIn('{% block barra_chat %}{% endblock %}', base)
        for fuera in ('Workspace', 'canal_fijo', 'chat_tema_canal.css', '#22C55E', '#007b99'):
            self.assertNotIn(fuera, base)
        self.assertIn('color:var(--chat-acento-texto)', base)
        capa = base.index('/static/css/whatsapp/chat_layout.css')
        marca = base.index('/static/css/whatsapp/chat_marca.css')
        self.assertLess(capa, marca)
        self.assertLess(marca, base.index('/static/sweetalert2/sweetalert2.css'))
        self.assertLess(marca, base.index('{% block head %}'))

    def test_el_selector_de_cuenta_va_arriba(self):
        for ruta in ('listado.html', 'listado_expirado.html', 'listado_pendiente_reconexion.html'):
            plantilla = leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}')
            barra = plantilla[plantilla.index('{% block barra_chat %}'):plantilla.index('{% block content %}')]
            self.assertIn("parte='filtros'", barra, ruta)
            self.assertEqual(plantilla.count('id="sesion-selector"'), 1, ruta)
            self.assertIn('id="sesion-selector"', barra, ruta)
            self.assertIn("parte='area'", plantilla, ruta)
        todas = leer('whatsapp/templates/whatsapp/bandeja/todas.html')
        barra = todas[todas.index('{% block barra_chat %}'):todas.index('{% block content %}')]
        self.assertIn('<select name="cuenta"', barra)
        self.assertEqual(todas.count('<select name="cuenta"'), 1)

    def test_el_acento_sale_de_las_variables_del_tema(self):
        import re
        css = leer('static/css/whatsapp/chat_marca.css')
        raiz = re.match(r'\s*:root\s*\{([^}]*)\}', css)
        self.assertIsNotNone(raiz)
        definidas = dict(re.findall(r'(--chat-[\w-]+):\s*([^;]+);', raiz.group(1)))
        self.assertEqual({clave: definidas[clave] for clave in ('--chat-acento', '--chat-acento-rgb', '--chat-acento-suave',
                                                               '--chat-acento-texto', '--chat-sobre-primario')},
                         {'--chat-acento': 'var(--bs-primary)', '--chat-acento-rgb': 'var(--bs-primary-rgb)',
                          '--chat-acento-suave': 'color-mix(in srgb, rgb(var(--chat-acento-rgb)) 6%, #ffffff)',
                          '--chat-acento-texto': '#007b99', '--chat-sobre-primario': '#1f2937'})
        self.assertNotRegex(raiz.group(1), r'--bs-[\w-]+\s*:')
        resto = css[raiz.end():]
        valores = ''.join(bloque.group(2) for bloque in re.finditer(r'([^{}]+)\{([^{}]*)\}', resto))
        self.assertEqual(set(re.findall(r'#[0-9a-fA-F]{3,6}\b', valores)), {'#ffffff'})
        self.assertNotIn('var(--bs-', resto)
        self.assertEqual(set(re.findall(r'var\((--[\w-]+)\)', resto)) - {'--chat-primary-glow', '--chat-primary-light'},
                         {'--chat-acento', '--chat-acento-suave', '--chat-acento-texto', '--chat-sobre-primario'})
        self.assertIn('@keyframes chat-conv-nueva', css)
        self.assertIn('animation-name: chat-conv-nueva;', css)
        self.assertNotIn('conv-nueva-pulse', css)
        pares = {}
        for bloque in re.finditer(r'([^{}]+)\{([^{}]*)\}', resto):
            fondo = re.search(r'(?:^|;)\s*background:\s*([^;]+);', bloque.group(2))
            texto = re.search(r'(?:^|;)\s*color:\s*([^;]+);', bloque.group(2))
            if fondo and texto:
                pares[bloque.group(1).strip()] = (texto.group(1).strip(), fondo.group(1).strip())
        esperado = {'var(--chat-acento)': 'var(--chat-sobre-primario)',
                    'var(--chat-acento-suave)': 'var(--chat-acento-texto)',
                    '#ffffff': 'var(--chat-acento-texto)',
                    'var(--chat-acento-texto)': '#ffffff'}
        self.assertGreaterEqual(len(pares), 8)
        for selector, (texto, fondo) in pares.items():
            self.assertEqual(texto, esperado[fondo], selector)
        for estado, fondo, texto in (('', 'var(--chat-acento)', 'var(--chat-sobre-primario)'),
                                     ('hover-', 'var(--chat-acento-texto)', '#ffffff'),
                                     ('active-', 'var(--chat-acento-texto)', '#ffffff'),
                                     ('disabled-', 'var(--chat-acento)', 'var(--chat-sobre-primario)')):
            self.assertIn(f'--bs-btn-{estado}bg: {fondo};', css)
            self.assertIn(f'--bs-btn-{estado}color: {texto};', css)
        bandeja = leer('static/css/whatsapp/bandeja.css')
        self.assertNotIn('var(--bs-', bandeja)
        for literal in ('#00cdff', '#007b99', '#1f2937', '#f0f7f9'):
            self.assertNotIn(literal, bandeja)
        self.assertIn('background: var(--fc-btn-primario, #2563eb);\n    color: var(--fc-btn-primario-texto, #ffffff);', bandeja)
        listado = leer('whatsapp/templates/whatsapp/conversaciones/listado.html')
        self.assertNotIn('var(--bs-primary', listado)
        self.assertIn("confirmButtonColor: 'var(--chat-acento-texto)'", listado)
        self.assertIn("(porDefecto || 'var(--chat-acento-texto)')", listado)
        self.assertNotIn("m.color || '#", listado)

    def test_contraste_de_los_valores_por_defecto(self):
        import re
        css = leer('static/css/whatsapp/chat_marca.css')
        raiz = dict(re.findall(r'(--[\w-]+):\s*(#[0-9a-fA-F]{6});', re.match(r'\s*:root\s*\{([^}]*)\}', css).group(1)))
        vendor = leer('static/assets_riz/css/bootstrap.min.css')
        primario = re.search(r'--bs-primary:\s*(#[0-9a-fA-F]{6})', vendor).group(1).lower()
        rgb = [int(v) for v in re.search(r'--bs-primary-rgb:\s*(\d+),\s*(\d+),\s*(\d+)', vendor).groups()]
        self.assertEqual(primario, '#00cdff')

        def mezcla(color, porcentaje):
            canales = color if isinstance(color, list) else [int(color[i:i + 2], 16) for i in (1, 3, 5)]
            return '#' + ''.join(f'{round(c * porcentaje + 255 * (1 - porcentaje)):02x}' for c in canales)

        suave, texto, sobre = mezcla(rgb, .06), raiz['--chat-acento-texto'], raiz['--chat-sobre-primario']
        panel = dict(re.findall(r'(--fc-[\w-]+):\s*(#[0-9a-fA-F]{6});', leer('static/css/core/tokens_compat.css')))
        self.assertEqual((primario, sobre, texto), (panel['--fc-marca'], panel['--fc-marca-contraste'], panel['--fc-accion']))
        self.assertTrue(all(abs(int(suave[i:i + 2], 16) - int(panel['--fc-accion-suave'][i:i + 2], 16)) <= 2 for i in (1, 3, 5)), suave)
        for primer_plano, fondo in ((sobre, primario), (texto, suave), (texto, '#ffffff'), ('#ffffff', texto),
                                    ('#1f2937', mezcla(primario, .16)), ('#ffffff', '#DC2626')):
            self.assertGreaterEqual(contraste(primer_plano, fondo), 4.5, (primer_plano, fondo))
        self.assertLess(contraste('#ffffff', primario), 4.5)

    def test_todas_marca_cada_fila_caducada(self):
        import re
        todas = leer('whatsapp/templates/whatsapp/bandeja/todas.html')
        self.assertIn('{% if fila.caducada %}<span class="ci-badge cs-bandeja-caducada"', todas)
        self.assertIn('Caducada · requiere plantilla', todas)
        self.assertIn("{% if estado == 'caducadas' %}", todas)
        regla = re.search(r'\.cs-bandeja-caducada \{([^}]*)\}', leer('static/css/whatsapp/bandeja.css')).group(1)
        fondo = re.search(r'background:\s*(#[0-9a-fA-F]{6})', regla).group(1)
        texto = re.search(r'color:\s*(#[0-9a-fA-F]{6})', regla).group(1)
        self.assertGreaterEqual(contraste(texto, fondo), 4.5)

    def test_textos_del_chat_en_espanol(self):
        base = leer('templates/base_chat.html')
        for texto in ('title="{% trans "Volver al panel" %}"', '></i>{% trans "Perfil" %}</a>', '></i>{% trans "Administración" %}</a>',
                      '></i>{% trans "Cerrar sesión" %}</a>'):
            self.assertIn(texto, base)
        self.assertEqual(base.count('aria-label="{% trans "Cerrar" %}"'), 3)
        plantillas = {ruta: leer(f'whatsapp/templates/whatsapp/conversaciones/{ruta}') for ruta in (
            'mensajes_partial.html', 'mensaje_enviado_partial.html', 'conversacion_item.html', 'listado.html',
            'listado_expirado.html', 'listado_pendiente_reconexion.html')}
        plantillas['base_chat.html'] = base
        for ruta, texto in plantillas.items():
            for ingles in ('Back to dashboard', '>Profile<', 'Sign out', '>Admin<', 'aria-label="Close"', '</i>Agent', '>Agent<',
                           'Pending reconnection', 'Via template', 'Reconnection template', 'reconnection template',
                           "'Bot ON'", '>OFF<'):
                self.assertNotIn(ingles, texto, ruta)
        self.assertIn('</i>{% trans "Asesor" %}{% endif %}', plantillas['mensajes_partial.html'])
        self.assertIn('</i>{% trans "Asesor" %}</span>', plantillas['mensaje_enviado_partial.html'])
        self.assertIn('</i>Por reconectar</span>', plantillas['conversacion_item.html'])
        self.assertIn("label.text('{{ _(\"Bot ACTIVO\")|escapejs }}');", plantillas['listado.html'])

if __name__ == '__main__':
    unittest.main()
