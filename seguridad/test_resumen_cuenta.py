"""«Resumen» del perfil cliente y datos de la cuenta del menú (`seguridad/funciones_inicio.py`: `resumen_del_inicio`,
`organizacion_y_rol`, `atajos_de_cuenta`, `cuenta_del_usuario`). Base en memoria, sin red ni Redis:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_resumen_cuenta
"""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client, SimpleTestCase, TestCase  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from django.utils import timezone  # noqa: E402

from seguridad import funciones_inicio as fi  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402


def plan(dias=None, programadas=3, por_aprobar=2):
    return {'programadas': programadas, 'por_aprobar': por_aprobar, 'url': '/publicaciones/planificador/',
            'url_revisar': '/publicaciones/planificador/?pestana=tablero&estado=revisar',
            'url_nueva': '/publicaciones/planificador/?nueva=1', 'dias': dias or []}


def pieza(titulo, hora='10:00', chip=None, iconos=('fab fa-instagram',)):
    return {'titulo': titulo, 'hora': hora, 'chip': chip, 'iconos': list(iconos), 'hecha': False,
            'url': f'/publicaciones/planificador/?pieza={titulo}'}


def panel(conteos=None, plan_=None, cuadros=(), avisos=(), que_hacer=None):
    return {'nueva': False, 'conteos': conteos, 'plan': plan_,
            'ahora': {'cuadros': list(cuadros), 'avisos': list(avisos), 'que_hacer': que_hacer}}


CONTEOS = {'total_mensajes': 5, 'total_comentarios': 1, 'url_bandeja': '/conversaciones/',
           'url_comentarios': '/comentarios/?estado=nuevo', 'puede_bandeja': True}


class ResumenTest(SimpleTestCase):
    def test_sin_panel_o_cuenta_nueva_no_hay_resumen(self):
        self.assertIsNone(fi.resumen_del_inicio(None))
        self.assertIsNone(fi.resumen_del_inicio({'nueva': True}))

    def test_cuatro_cifras_reales_con_su_enlace_y_en_singular_o_plural(self):
        resumen = fi.resumen_del_inicio(panel(CONTEOS, plan(programadas=1, por_aprobar=2)))
        self.assertEqual([(c['clave'], c['total'], c['texto'], c['url']) for c in resumen['cifras']], [
            ('mensajes', 5, 'Conversaciones sin responder', '/conversaciones/'),
            ('comentarios', 1, 'Comentario sin responder', '/comentarios/?estado=nuevo'),
            ('programadas', 1, 'Publicación programada en 7 días', '/publicaciones/planificador/'),
            ('por_aprobar', 2, 'Piezas por aprobar', '/publicaciones/planificador/?pestana=tablero&estado=revisar'),
        ])
        self.assertTrue(resumen['con_planificador'])

    def test_una_cifra_sin_permiso_de_su_pantalla_no_sale(self):
        sin_bandeja = dict(CONTEOS, url_bandeja='', url_comentarios='')
        resumen = fi.resumen_del_inicio(panel(sin_bandeja, None))
        self.assertEqual(resumen['cifras'], [])
        self.assertFalse(resumen['con_planificador'])
        self.assertEqual(resumen['proximas'], [])
        resumen = fi.resumen_del_inicio(panel(None, plan()))
        self.assertEqual([c['clave'] for c in resumen['cifras']], ['programadas', 'por_aprobar'])

    def test_las_cifras_en_cero_si_salen(self):
        resumen = fi.resumen_del_inicio(panel(dict(CONTEOS, total_mensajes=0, total_comentarios=0),
                                              plan(programadas=0, por_aprobar=0)))
        self.assertEqual([c['total'] for c in resumen['cifras']], [0, 0, 0, 0])

    def test_pendientes_salen_de_lo_urgente_y_los_avisos_con_su_enlace(self):
        cuadros = [{'clave': 'por_vencer', 'total': 1, 'icono': 'fa fa-hourglass-half', 'boton': 'Responder ahora',
                    'url': '/conversaciones/?conv=x', 'urgente': True, 'nota': 'La primera vence en 40 min'},
                   {'clave': 'por_aprobar', 'total': 2, 'icono': 'fa fa-circle-check', 'boton': 'Revisar',
                    'url': '/publicaciones/planificador/?estado=revisar', 'nota': 'La primera sale mañana a las 10:00'}]
        avisos = [{'tono': 'peligro', 'icono': 'fab fa-tiktok', 'red': 'tiktok', 'texto': 'TikTok está desconectada.',
                   'detalle': '', 'boton': {'texto': 'Reconectar', 'url': '/whatsapp/sesiones/?red=tiktok',
                                            'clase': 'btn-danger', 'etiqueta': 'Reconectar TikTok'}, 'nota': ''},
                  {'tono': 'peligro', 'icono': 'fab fa-instagram', 'red': 'instagram', 'texto': 'Instagram está caída.',
                   'detalle': '', 'boton': None, 'nota': 'Avisa al responsable'}]
        pendientes = fi.resumen_del_inicio(panel(CONTEOS, plan(), cuadros, avisos))['pendientes']
        self.assertEqual([p['texto'] for p in pendientes], [
            '1 cliente está por quedarse sin respuesta', '2 publicaciones esperan tu aprobación',
            'TikTok está desconectada.', 'Instagram está caída.'])
        self.assertEqual(pendientes[0]['tono'], 'peligro')
        self.assertEqual(pendientes[0]['boton'], {'texto': 'Responder ahora', 'url': '/conversaciones/?conv=x'})
        self.assertEqual(pendientes[1]['detalle'], 'La primera sale mañana a las 10:00')
        self.assertEqual(pendientes[2]['boton']['url'], '/whatsapp/sesiones/?red=tiktok')
        self.assertIsNone(pendientes[3]['boton'])
        self.assertEqual(pendientes[3]['nota'], 'Avisa al responsable')

    def test_sin_pendientes_queda_que_hacer_para_todo_al_dia(self):
        que_hacer = {'texto': 'Nadie espera respuesta en tus redes.', 'boton': 'Abrir la bandeja', 'url': '/conversaciones/'}
        resumen = fi.resumen_del_inicio(panel(CONTEOS, plan(), que_hacer=que_hacer))
        self.assertEqual(resumen['pendientes'], [])
        self.assertEqual(resumen['que_hacer'], que_hacer)

    def test_proximas_publicaciones_en_orden_con_su_estado_y_hasta_cinco(self):
        dias = [{'hoy': True, 'corto': 'Hoy', 'numero': 17,
                 'piezas': [pieza('A', '09:00', {'texto': 'Publicada', 'clase': 'gris'})]},
                {'hoy': False, 'corto': 'Vie', 'numero': 18,
                 'piezas': [pieza('B'), pieza('C', '18:00', {'texto': 'Por aprobar', 'clase': 'aviso'})]},
                {'hoy': False, 'corto': 'Sáb', 'numero': 19, 'piezas': [pieza('D'), pieza('E'), pieza('F')]}]
        proximas = fi.resumen_del_inicio(panel(CONTEOS, plan(dias)))['proximas']
        self.assertEqual([(p['titulo'], p['cuando'], p['estado']['texto']) for p in proximas], [
            ('A', 'Hoy · 09:00', 'Publicada'), ('B', 'Vie 18 · 10:00', 'Programada'),
            ('C', 'Vie 18 · 18:00', 'Por aprobar'), ('D', 'Sáb 19 · 10:00', 'Programada'),
            ('E', 'Sáb 19 · 10:00', 'Programada')])
        self.assertEqual(proximas[1]['estado']['clase'], 'programada')
        self.assertEqual(proximas[0]['url'], '/publicaciones/planificador/?pieza=A')

    def test_el_resumen_no_consulta_la_base(self):
        with CaptureQueriesContext(connection) as consultas:
            fi.resumen_del_inicio(panel(CONTEOS, plan([{'hoy': True, 'corto': 'Hoy', 'numero': 1,
                                                        'piezas': [pieza('A')]}])))
        self.assertEqual(len(consultas), 0)


class AtajosTest(SimpleTestCase):
    MODULOS = [
        {'id': 1, 'url': '/crm/perfil_empresa/', 'nombre': 'Perfil de empresa', 'perfil': 'cliente'},
        {'id': 2, 'url': '/seguridad/grupo/', 'nombre': 'Roles de Usuario', 'perfil': 'administrativo'},
        {'id': 3, 'url': '/autenticacion/usuario/', 'nombre': 'Administrativos', 'perfil': 'ambos'},
        {'id': 4, 'url': '/whatsapp/campanas/', 'nombre': 'Campañas', 'perfil': 'cliente'},
    ]

    def test_solo_los_modulos_de_sus_roles_en_el_perfil_activo_con_el_nombre_de_la_tabla(self):
        self.assertEqual([(a['url'], a['nombre']) for a in fi.atajos_de_cuenta(self.MODULOS, 'cliente')],
                         [('/autenticacion/usuario/', 'Administrativos'), ('/crm/perfil_empresa/', 'Perfil de empresa')])
        self.assertEqual([a['url'] for a in fi.atajos_de_cuenta(self.MODULOS, 'administrativo')],
                         ['/autenticacion/usuario/', '/seguridad/grupo/'])

    def test_sin_modulos_no_hay_atajos(self):
        self.assertEqual(fi.atajos_de_cuenta([], 'cliente'), [])
        self.assertEqual(fi.atajos_de_cuenta(None, 'cliente'), [])

    def test_si_la_organizacion_falla_la_cuenta_sale_sin_ella(self):
        usuario = SimpleNamespace(pk=5, first_name='Héctor', last_name='Llerena', username='hector')
        with mock.patch.object(fi, 'organizacion_y_rol', side_effect=RuntimeError('falla')), \
                self.assertLogs('seguridad.funciones_inicio', 'ERROR'):
            cuenta = fi.cuenta_del_usuario(usuario, self.MODULOS, 'cliente')
        self.assertEqual((cuenta['iniciales'], cuenta['organizacion'], cuenta['rol']), ('HL', '', ''))
        self.assertEqual(len(cuenta['atajos']), 2)


class OrganizacionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        cache.clear()
        self.n = 0

    def usuario(self, nombre, *grupos):
        from django.contrib.auth.models import Group
        from autenticacion.models import PerfilAdministrativo, Usuario
        u = Usuario.objects.create(username=nombre, first_name=nombre.title(), last_name='Prueba', is_staff=True,
                                   bienvenida_vista=True, email=f'{nombre}@ejemplo.ec')
        for grupo in grupos:
            u.groups.add(Group.objects.get_or_create(name=grupo)[0])
        PerfilAdministrativo.objects.create(usuario=u)
        return u

    def sesion(self, dueno):
        from whatsapp.models import SesionWhatsApp
        self.n += 1
        return SesionWhatsApp.objects.create(nombre=f'Cuenta {self.n}', numero=f'n{self.n}', session_id=f's{self.n}',
                                             proveedor='baileys', usuario=dueno, estado='conectado')

    def empresa(self, dueno, nombre='Exducere'):
        from seguridad.models import Empresa
        empresa = Empresa(nombre=nombre)
        empresa.save()
        empresa.responsables.add(dueno)
        return empresa

    def miembro(self, sesion, usuario, rol):
        from whatsapp.models import PerfilSesionWhatsApp
        PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=usuario, rol=rol)

    def test_el_dueno_ve_su_organizacion_y_rol_dueno(self):
        dueno = self.usuario('hector')
        self.sesion(dueno)
        self.empresa(dueno)
        self.assertEqual(fi.organizacion_y_rol(dueno), ('Exducere', 'Dueño'))

    def test_un_miembro_ve_la_organizacion_del_dueno_y_su_rol_mas_alto(self):
        dueno = self.usuario('hector')
        a, b = self.sesion(dueno), self.sesion(dueno)
        self.empresa(dueno)
        marta = self.usuario('marta', 'Asesores')
        self.miembro(a, marta, 'asesor')
        self.assertEqual(fi.organizacion_y_rol(marta), ('Exducere', 'Agente'))
        luis = self.usuario('luis')
        self.miembro(a, luis, 'asesor')
        self.miembro(b, luis, 'supervisor')
        self.assertEqual(fi.organizacion_y_rol(luis), ('Exducere', 'Supervisor'))

    def test_sin_empresa_usa_el_nombre_de_la_marca_del_dueno(self):
        from crm.models import PerfilNegocioIA
        dueno = self.usuario('hector')
        self.sesion(dueno)
        PerfilNegocioIA.objects.create(usuario=dueno, nombre_empresa='  Mi Marca  ')
        self.assertEqual(fi.organizacion_y_rol(dueno), ('Mi Marca', 'Dueño'))

    def test_sin_organizacion_no_hay_rol(self):
        self.assertEqual(fi.organizacion_y_rol(self.usuario('nadie', 'Asesores')), ('', ''))

    def test_un_miembro_sin_rol_en_las_cuentas_usa_su_grupo(self):
        dueno = self.usuario('hector')
        a = self.sesion(dueno)
        self.empresa(dueno)
        ana = self.usuario('ana', 'Community manager')
        self.miembro(a, ana, 'asesor')
        from whatsapp.models import PerfilSesionWhatsApp
        with mock.patch('crm.tema_resolucion.dueno_del_tema', return_value=dueno.pk):
            PerfilSesionWhatsApp.objects.filter(usuario=ana).update(status=False)
            self.assertEqual(fi.organizacion_y_rol(ana), ('Exducere', 'Community manager'))

    def test_queda_en_cache_y_otra_organizacion_no_se_mezcla(self):
        dueno = self.usuario('hector')
        self.sesion(dueno)
        self.empresa(dueno)
        otro = self.usuario('otro')
        self.sesion(otro)
        self.empresa(otro, 'Otra')
        self.assertEqual(fi.organizacion_y_rol(dueno), ('Exducere', 'Dueño'))
        self.assertEqual(fi.organizacion_y_rol(otro), ('Otra', 'Dueño'))
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(fi.organizacion_y_rol(dueno), ('Exducere', 'Dueño'))
        self.assertEqual(len(consultas), 0)

    def test_el_inicio_entrega_el_resumen_y_la_cuenta_sin_romper_las_plantillas(self):
        from seguridad.models import GroupModulo, Modulo
        dueno = self.usuario('hector', 'Dueños')
        lista = GroupModulo.objects.get_or_create(group=dueno.groups.first())[0].modulos
        for url in ('/whatsapp/sesiones/', '/conversaciones/', '/whatsapp/conversaciones/',
                    '/publicaciones/planificador/', '/crm/perfil_empresa/'):
            lista.add(Modulo.objects.create(url=url, nombre=url, perfil='cliente'))
        sesion = self.sesion(dueno)
        self.empresa(dueno)
        from whatsapp.models import DestinoPublicacion, PublicacionProgramada
        pieza = PublicacionProgramada.objects.create(titulo='Promo', texto='Promo', estado='programada',
                                                     programada_para=timezone.now() + timedelta(days=1),
                                                     usuario_creacion=dueno)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=sesion, red='facebook')
        cliente = Client()
        cliente.force_login(dueno)
        respuesta = cliente.get('/panel/')
        self.assertEqual(respuesta.status_code, 200)
        resumen = respuesta.context['resumen']
        self.assertEqual([c['clave'] for c in resumen['cifras']], ['mensajes', 'programadas', 'por_aprobar'])
        self.assertEqual(resumen['cifras'][1]['total'], 1)
        self.assertEqual([p['titulo'] for p in resumen['proximas']], ['Promo'])
        cuenta = respuesta.context['cuenta_usuario']
        self.assertEqual((cuenta['iniciales'], cuenta['organizacion'], cuenta['rol']), ('HP', 'Exducere', 'Dueño'))
        self.assertEqual([a['url'] for a in cuenta['atajos']], ['/crm/perfil_empresa/'])
