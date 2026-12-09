"""Aislamiento entre clientes en la agenda (lote aislamiento_clientes, 9-dic-2026): Configuración de agenda
(`agenda/view_configuracion.py`, `agenda/forms.py`) y Citas (`agenda/view_citas.py`). Dos clientes, A y B, cada uno
con su cuenta, su grupo de agenda, recurso, servicio, excepción, horario, contacto y cita. A no ve, no edita, no borra
ni dispara nada de B: un pk de B responde igual que uno inexistente y la fila de B no cambia. SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py agenda.test_aislamiento_agenda
"""
import json
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

CONFIG = '/agenda/configuracion/'
CITAS = '/agenda/citas/'
NO_ENCONTRADO = [{'error': True, 'message': 'Registro no encontrado.'}]
_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


def dar_modulos(usuario, *urls):
    """Rol con los módulos `urls`, como lo arma Seguridad → Roles."""
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    grupo = Group.objects.create(name=f'rol-{usuario.pk}')
    rol, _ = GroupModulo.objects.get_or_create(group=grupo)
    for url in urls:
        rol.modulos.add(Modulo.objects.get_or_create(url=url, defaults={'nombre': url})[0])
    usuario.groups.add(grupo)


class AgendaDosClientes(TestCase):
    def setUp(self):
        from agenda.models import ExcepcionAgenda, GrupoAgenda, HorarioLaboral, Recurso, Servicio, Turno
        from autenticacion.models import Usuario
        from whatsapp.models import Contacto, SesionWhatsApp
        cache.clear()
        self.addCleanup(cache.clear)
        self.datos = {}
        for clave in ('a', 'b'):
            dueno = Usuario.objects.create(username=f'dueno_{clave}', is_staff=True, first_name=f'Dueño {clave}')
            dar_modulos(dueno, CONFIG, CITAS)
            sesion = SesionWhatsApp.objects.create(nombre=f'Cuenta {clave}', usuario=dueno, session_id=f'ses-{clave}')
            contacto = Contacto.objects.create(sesion=sesion, contacto_numero=f'59399000{len(clave)}{ord(clave)}',
                                               contacto_nombre=f'Paciente de {clave}')
            grupo = GrupoAgenda.objects.create(nombre=f'Clínica {clave}', usuario_creacion=dueno, responsable=dueno)
            recurso = Recurso.objects.create(grupo_agenda=grupo, nombre=f'Dra. {clave}', usuario_creacion=dueno)
            servicio = Servicio.objects.create(grupo_agenda=grupo, nombre=f'Consulta {clave}', duracion_min=30,
                                               precio=Decimal('20.00'), usuario_creacion=dueno)
            servicio.recursos.add(recurso)
            excepcion = ExcepcionAgenda.objects.create(recurso=recurso, fecha=date.today(), tipo='block_day',
                                                       motivo=f'Feriado {clave}', usuario_creacion=dueno)
            horario = HorarioLaboral.objects.create(recurso=recurso, dia_semana=0, hora_inicio=time(8),
                                                    hora_fin=time(12), usuario_creacion=dueno)
            inicio = datetime.now().replace(microsecond=0) + timedelta(days=2)
            turno = Turno.objects.create(recurso=recurso, servicio=servicio, contacto=contacto, inicio=inicio,
                                         fin=inicio + timedelta(minutes=30), estado='confirmed',
                                         notas=f'Cédula: 09{ord(clave)}', usuario_creacion=dueno)
            self.datos[clave] = {'dueno': dueno, 'sesion': sesion, 'contacto': contacto, 'grupo': grupo,
                                 'recurso': recurso, 'servicio': servicio, 'excepcion': excepcion,
                                 'horario': horario, 'turno': turno}
        self.a, self.b = self.datos['a'], self.datos['b']
        self.cliente = Client()
        self.cliente.force_login(self.a['dueno'])

    def post(self, url, datos):
        respuesta = self.cliente.post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def get_json(self, url, datos):
        respuesta = self.cliente.get(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        return json.loads(respuesta.content)

    def fila(self, objeto):
        return list(type(objeto).objects.filter(pk=objeto.pk).values())


class ConfiguracionAgendaTest(AgendaDosClientes):
    def test_listado_solo_trae_los_grupos_de_su_organizacion(self):
        respuesta = self.cliente.get(CONFIG)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(list(respuesta.context['listado_grupos']), [self.a['grupo']])
        self.assertNotContains(respuesta, 'Clínica b')

    def test_sublistados_con_el_grupo_de_otro_cliente_no_muestran_nada(self):
        for seccion in ('recursos', 'servicios', 'excepciones', 'horarios'):
            respuesta = self.cliente.get(CONFIG, {'action': seccion, 'grupo_id': self.b['grupo'].pk})
            self.assertEqual(respuesta.status_code, 200)
            self.assertIn('error_message', respuesta.context, seccion)
            self.assertNotContains(respuesta, 'Dra. b')
            self.assertNotContains(respuesta, 'Consulta b')
            self.assertNotContains(respuesta, 'Feriado b')

    def test_abrir_editar_y_borrar_lo_de_otro_cliente_es_no_encontrado(self):
        datos_cambio = {
            'grupo': {'nombre': 'HACKEADO', 'moneda': 'USD', 'recordatorio_horas_antes': 1, 'zona_horaria': 'UTC'},
            'recurso': {'grupo_agenda': self.b['grupo'].pk, 'nombre': 'HACKEADO', 'color': '#000000'},
            'servicio': {'grupo_agenda': self.b['grupo'].pk, 'nombre': 'HACKEADO', 'duracion_min': 10, 'precio': '1'},
            'excepcion': {'recurso': self.b['recurso'].pk, 'fecha': str(date.today()), 'tipo': 'block_day'},
        }
        for entidad, datos in datos_cambio.items():
            objeto = self.b[entidad]
            antes = self.fila(objeto)
            abierto = self.get_json(CONFIG, {'action': 'change', 'entity': entidad, 'id': objeto.pk})
            self.assertEqual(abierto, {'result': False, 'message': 'Registro no encontrado.'}, entidad)
            cambio = self.post(CONFIG, {'action': 'change', 'entity': entidad, 'pk': objeto.pk, **datos})
            self.assertEqual(cambio, NO_ENCONTRADO, entidad)
            borrado = self.post(CONFIG, {'action': 'delete', 'entity': entidad, 'id': objeto.pk})
            self.assertEqual(borrado, NO_ENCONTRADO, entidad)
            self.assertEqual(self.fila(objeto), antes, entidad)

    def test_lo_propio_se_edita_y_borra_como_siempre(self):
        cambio = self.post(CONFIG, {'action': 'change', 'entity': 'servicio', 'pk': self.a['servicio'].pk,
                                    'grupo_agenda': self.a['grupo'].pk, 'nombre': 'Consulta nueva',
                                    'duracion_min': 45, 'precio': '25', 'recursos': [self.a['recurso'].pk]})
        self.assertEqual(cambio, [{'error': False, 'reload': True}])
        self.a['servicio'].refresh_from_db()
        self.assertEqual((self.a['servicio'].nombre, self.a['servicio'].duracion_min), ('Consulta nueva', 45))
        borrado = self.post(CONFIG, {'action': 'delete', 'entity': 'excepcion', 'id': self.a['excepcion'].pk})
        self.assertEqual(borrado, [{'error': False, 'reload': True}])
        self.a['excepcion'].refresh_from_db()
        self.assertFalse(self.a['excepcion'].status)

    def test_no_cuelga_recursos_ni_servicios_de_un_grupo_ajeno(self):
        from agenda.models import Recurso, Servicio
        recurso = self.post(CONFIG, {'action': 'add', 'entity': 'recurso', 'grupo_agenda': self.b['grupo'].pk,
                                     'nombre': 'Intruso', 'color': '#000000'})
        self.assertTrue(recurso[0]['error'])
        servicio = self.post(CONFIG, {'action': 'add', 'entity': 'servicio', 'grupo_agenda': self.a['grupo'].pk,
                                      'grupo_id': self.a['grupo'].pk, 'nombre': 'Intruso', 'duracion_min': 10,
                                      'precio': '1', 'recursos': [self.b['recurso'].pk]})
        self.assertTrue(servicio[0]['error'])
        self.assertFalse(Recurso.objects.filter(nombre='Intruso').exists())
        self.assertFalse(Servicio.objects.filter(nombre='Intruso').exists())

    def test_reordenar_y_horarios_de_otro_cliente_no_cambian_nada(self):
        antes = (self.fila(self.b['recurso']), self.fila(self.b['servicio']), self.fila(self.b['horario']))
        self.post(CONFIG, {'action': 'reorder', 'entity': 'recurso', 'ids': f"0,{self.b['recurso'].pk}"})
        self.post(CONFIG, {'action': 'reorder', 'entity': 'servicio', 'ids': f"0,{self.b['servicio'].pk}"})
        for accion in ('load', 'save'):
            respuesta = self.post(CONFIG, {'action': accion, 'entity': 'horario', 'recurso_id': self.b['recurso'].pk,
                                           'blocks': '[]'})
            self.assertEqual(respuesta, {'error': True, 'message': 'Recurso no encontrado.'}, accion)
        self.assertEqual((self.fila(self.b['recurso']), self.fila(self.b['servicio']), self.fila(self.b['horario'])),
                         antes)

    def test_selectores_solo_con_su_equipo_y_sus_grupos(self):
        from agenda.forms import ExcepcionAgendaForm, GrupoAgendaForm, RecursoForm, ServicioForm
        peticion = mock.Mock(user=self.a['dueno'])
        self.assertEqual(list(GrupoAgendaForm(request=peticion).fields['responsable'].queryset), [self.a['dueno']])
        recurso = RecursoForm(request=peticion)
        self.assertEqual(list(recurso.fields['grupo_agenda'].queryset), [self.a['grupo']])
        self.assertEqual(list(recurso.fields['usuario'].queryset), [self.a['dueno']])
        self.assertEqual(list(ServicioForm(request=peticion).fields['recursos'].queryset), [self.a['recurso']])
        self.assertEqual(list(ExcepcionAgendaForm(request=peticion).fields['recurso'].queryset), [self.a['recurso']])
        self.assertEqual(list(ExcepcionAgendaForm(request=None).fields['recurso'].queryset), [])
        formulario = self.get_json(CONFIG, {'action': 'add', 'entity': 'grupo'})
        self.assertNotIn('Dueño b', formulario['data'])

    def test_grupo_que_el_administrador_ligo_a_su_cuenta_si_lo_ve(self):
        from agenda.models import GrupoAgenda
        from autenticacion.models import Usuario
        admin = Usuario.objects.create(username='admin_plataforma', is_staff=True, is_superuser=True)
        ligado = GrupoAgenda.objects.create(nombre='Armado por la plataforma', usuario_creacion=admin)
        self.a['sesion'].grupo_agenda = ligado
        self.a['sesion'].save()
        respuesta = self.cliente.get(CONFIG)
        self.assertEqual(set(respuesta.context['listado_grupos']), {self.a['grupo'], ligado})


class CitasTest(AgendaDosClientes):
    def test_listado_y_calendario_solo_con_sus_citas(self):
        respuesta = self.cliente.get(CITAS)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(list(respuesta.context['listado']), [self.a['turno']])
        self.assertEqual(list(respuesta.context['agenda_grupos']), [self.a['grupo']])
        self.assertNotContains(respuesta, 'Paciente de b')
        eventos = self.post(CITAS, {'action': 'events'})
        self.assertEqual([item['id'] for item in eventos['items']], [self.a['turno'].pk])

    def test_cita_de_otro_cliente_por_su_token_no_se_ve(self):
        from core.funciones import encrypt_sesion_id
        respuesta = self.cliente.get(CITAS, {'cita': encrypt_sesion_id(self.b['turno'].pk)})
        self.assertEqual(list(respuesta.context['listado']), [])

    def test_reagendar_marcar_y_borrar_la_cita_de_otro_cliente_es_no_encontrado(self):
        turno = self.b['turno']
        antes = self.fila(turno)
        inicio = (turno.inicio + timedelta(days=1)).isoformat()
        fin = (turno.fin + timedelta(days=1)).isoformat()
        with mock.patch('automatizacion.motor.disparar') as disparar:
            for datos in ({'action': 'reschedule', 'pk': turno.pk, 'inicio': inicio, 'fin': fin},
                          {'action': 'mark_status', 'pk': turno.pk, 'estado': 'fulfilled'},
                          {'action': 'delete', 'id': turno.pk}):
                self.assertEqual(self.post(CITAS, datos), [{'error': True, 'message': 'Turno no encontrado.'}],
                                 datos['action'])
        disparar.assert_not_called()
        self.assertEqual(self.fila(turno), antes)

    def test_crear_cita_con_contacto_o_recurso_de_otro_cliente_no_crea_nada(self):
        from agenda.models import Turno
        total = Turno.objects.count()
        inicio = (datetime.now().replace(microsecond=0) + timedelta(days=5)).isoformat()
        propio = {'action': 'create', 'recurso': self.a['recurso'].pk, 'servicio': self.a['servicio'].pk,
                  'inicio': inicio}
        with mock.patch('automatizacion.motor.disparar') as disparar:
            contacto_ajeno = self.post(CITAS, {**propio, 'contacto': self.b['contacto'].pk})
            recurso_ajeno = self.post(CITAS, {**propio, 'recurso': self.b['recurso'].pk,
                                              'servicio': self.b['servicio'].pk, 'contacto': self.a['contacto'].pk})
        self.assertEqual(contacto_ajeno, {'error': True, 'message': 'Contacto no encontrado.'})
        self.assertEqual(recurso_ajeno, [{'error': True, 'message': 'Recurso o servicio no encontrado.'}])
        disparar.assert_not_called()
        self.assertEqual(Turno.objects.count(), total)

    def test_crear_y_marcar_su_propia_cita_funciona(self):
        from agenda.models import Turno
        inicio = (datetime.now().replace(microsecond=0) + timedelta(days=6)).isoformat()
        with mock.patch('agenda.view_citas.notificar_turno_creado'):
            creada = self.post(CITAS, {'action': 'create', 'recurso': self.a['recurso'].pk,
                                       'servicio': self.a['servicio'].pk, 'contacto': self.a['contacto'].pk,
                                       'inicio': inicio})
        self.assertFalse(creada['error'])
        turno = Turno.objects.get(pk=creada['id'])
        self.assertEqual(turno.contacto, self.a['contacto'])
        marcada = self.post(CITAS, {'action': 'mark_status', 'pk': turno.pk, 'estado': 'cancelled'})
        self.assertEqual(marcada, {'error': False, 'reload': True})


class MiembroCompartidoYAdministradorTest(AgendaDosClientes):
    """Revisión A1, B1 y M3 (lote 1 v2). Un CM atiende cuentas de A y de B: B lo pone de responsable de un grupo y lo
    usa para crear otro; A no ve ninguno de los dos. El Administrador de la plataforma (grupo, sin superusuario) ve
    todo y crea citas con contactos de cualquier cliente; el dueño las crea con contactos de una cuenta pausada."""

    def setUp(self):
        super().setUp()
        from agenda.models import GrupoAgenda, Recurso, Servicio, Turno
        from autenticacion.models import Usuario
        from whatsapp.models import PerfilSesionWhatsApp
        self.cm = Usuario.objects.create(username='cm_compartido', is_staff=True, first_name='CM compartido')
        for clave in ('a', 'b'):
            PerfilSesionWhatsApp.objects.create(sesion=self.datos[clave]['sesion'], usuario=self.cm, rol='asesor')
        self.grupo_cm = GrupoAgenda.objects.create(nombre='Agenda B a cargo del CM', usuario_creacion=self.b['dueno'],
                                                   responsable=self.cm)
        self.grupo_creado_cm = GrupoAgenda.objects.create(nombre='Agenda creada por el CM', usuario_creacion=self.cm)
        recurso = Recurso.objects.create(grupo_agenda=self.grupo_cm, nombre='Box CM', usuario_creacion=self.b['dueno'])
        servicio = Servicio.objects.create(grupo_agenda=self.grupo_cm, nombre='Servicio CM', duracion_min=30,
                                           precio=Decimal('9.00'), usuario_creacion=self.b['dueno'])
        servicio.recursos.add(recurso)
        inicio = datetime.now().replace(microsecond=0) + timedelta(days=3)
        self.turno_cm = Turno.objects.create(recurso=recurso, servicio=servicio, contacto=self.b['contacto'],
                                             inicio=inicio, fin=inicio + timedelta(minutes=30), estado='confirmed',
                                             notas='Cédula: 0912345678', usuario_creacion=self.b['dueno'])

    def test_a_no_ve_ni_toca_los_grupos_ni_las_citas_que_pasan_por_el_cm(self):
        from crm.permisos_departamento import grupos_agenda_visibles
        self.assertEqual(set(grupos_agenda_visibles(self.a['dueno'])), {self.a['grupo']})
        respuesta = self.cliente.get(CITAS)
        self.assertNotIn(self.turno_cm, list(respuesta.context['listado']))
        self.assertNotContains(respuesta, '0912345678')
        abierto = self.get_json(CONFIG, {'action': 'change', 'entity': 'grupo', 'id': self.grupo_cm.pk})
        self.assertEqual(abierto, {'result': False, 'message': 'Registro no encontrado.'})
        antes = self.fila(self.turno_cm)
        self.assertEqual(self.post(CITAS, {'action': 'delete', 'id': self.turno_cm.pk}),
                         [{'error': True, 'message': 'Turno no encontrado.'}])
        self.assertEqual(self.fila(self.turno_cm), antes)

    def test_b_ve_su_grupo_aunque_el_responsable_sea_el_cm(self):
        from crm.permisos_departamento import grupos_agenda_visibles
        self.assertEqual(set(grupos_agenda_visibles(self.b['dueno'])), {self.b['grupo'], self.grupo_cm})

    def test_selectores_sin_el_cm_ni_el_otro_dueno(self):
        from agenda.forms import GrupoAgendaForm, RecursoForm
        peticion = mock.Mock(user=self.a['dueno'])
        self.assertEqual(list(GrupoAgendaForm(request=peticion).fields['responsable'].queryset), [self.a['dueno']])
        self.assertEqual(list(RecursoForm(request=peticion).fields['usuario'].queryset), [self.a['dueno']])

    def test_administrador_sin_superusuario_ve_todo_y_crea_citas_de_cualquier_cliente(self):
        from agenda.models import Turno
        from autenticacion.models import Usuario
        from crm.permisos_departamento import grupos_agenda_visibles
        admin = Usuario.objects.create(username='admin_grupo', is_staff=True)
        dar_modulos(admin, CONFIG, CITAS)
        from django.contrib.auth.models import Group
        admin.groups.add(Group.objects.get_or_create(name='Administrador')[0])
        self.assertEqual(set(grupos_agenda_visibles(admin)),
                         {self.a['grupo'], self.b['grupo'], self.grupo_cm, self.grupo_creado_cm})
        cliente = Client()
        cliente.force_login(admin)
        inicio = (datetime.now().replace(microsecond=0) + timedelta(days=8)).isoformat()
        with mock.patch('agenda.view_citas.notificar_turno_creado'):
            respuesta = json.loads(cliente.post(CITAS, {'action': 'create', 'recurso': self.b['recurso'].pk,
                                                        'servicio': self.b['servicio'].pk,
                                                        'contacto': self.b['contacto'].pk, 'inicio': inicio}).content)
        self.assertFalse(respuesta['error'], respuesta)
        self.assertEqual(Turno.objects.get(pk=respuesta['id']).contacto, self.b['contacto'])

    def test_el_dueno_crea_citas_con_contactos_de_su_cuenta_pausada(self):
        sesion = self.a['sesion']
        sesion.activo = False
        sesion.save()
        inicio = (datetime.now().replace(microsecond=0) + timedelta(days=9)).isoformat()
        with mock.patch('agenda.view_citas.notificar_turno_creado'):
            respuesta = self.post(CITAS, {'action': 'create', 'recurso': self.a['recurso'].pk,
                                          'servicio': self.a['servicio'].pk, 'contacto': self.a['contacto'].pk,
                                          'inicio': inicio})
        self.assertFalse(respuesta['error'], respuesta)
