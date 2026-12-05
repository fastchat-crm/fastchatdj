"""Pruebas de `scripts/crear_grupo_cliente.py` con la base en memoria (nunca toca datos reales):
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py scripts.test_crear_grupo_cliente
El menú se arma con las mismas tuplas de `seed_modulos` (secciones y FUERA_DEL_MENU), más las pantallas de la lista
blanca que agregan otros scripts (Constructor con IA, Resultados por red).
"""
import contextlib
import io
import json
import os
import tempfile
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from scripts import crear_grupo_cliente as script  # noqa: E402
from whatsapp.test_cuentas_oauth import base_en_memoria  # noqa: E402

# Pantallas del menú Normal que la revisión de seguridad dejó fuera: no filtran todavía por cliente.
FUERA_DE_LA_LISTA = ('/automatizacion/', '/agenda/citas/', '/agenda/configuracion/', '/crm/perfil_empresa/',
                     '/crm/departamentos_chatbots/', '/crm/entrenamiento/', '/crm/entrenamiento/wizard/',
                     '/whatsapp/horarios/', '/crm/cliente/', '/objetos/')


class CrearGrupoClienteTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from django.contrib.auth.models import Group
        from django.core.cache import cache
        from autenticacion.models import Usuario
        from seguridad.management.commands.seed_modulos import FUERA_DEL_MENU, SECCIONES
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        cache.clear()
        self.addCleanup(cache.clear)
        todos = []
        for numero, seccion in enumerate(SECCIONES):
            grupo = ModuloGrupo.objects.create(nombre=seccion['nombre'], icono=seccion['icono'], prioridad=numero)
            for url, nombre, orden in seccion['modulos']:
                modulo = Modulo.objects.create(url=url, nombre=nombre, orden=orden)
                grupo.modulos.add(modulo)
                todos.append(modulo)
        for url, nombre, orden in FUERA_DEL_MENU:
            todos.append(Modulo.objects.create(url=url, nombre=nombre, orden=orden))
        for url in script.PANTALLAS_SEGURAS_CLIENTE:
            if not Modulo.objects.filter(url=url).exists():
                todos.append(Modulo.objects.create(url=url, nombre=f'Agregada {url}', orden=0))
        Modulo.objects.create(url='/whatsapp/inactiva/', nombre='Inactiva', orden=0, status=False)
        self.administrador = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Administrador'))[0]
        self.administrador.modulos.add(*todos)
        self.asesores = GroupModulo.objects.get_or_create(group=Group.objects.create(name='Asesores'))[0]
        self.asesores.modulos.add(*Modulo.objects.filter(url__in=('/crm/cliente/', '/conversaciones/',
                                                                   '/crm/constructor/')))
        self.prueba = Usuario.objects.create(username='prueba', email='prueba@ejemplo.com', is_staff=True)
        self.prueba.groups.add(self.asesores.group)
        self.otro = Usuario.objects.create(username='otro', email='otro@ejemplo.com', is_staff=True)
        self.jefe = Usuario.objects.create(username='jefe', email='jefe@ejemplo.com', is_staff=True)
        self.jefe.groups.add(self.administrador.group)
        self.raiz = Usuario.objects.create(username='raiz', email='raiz@ejemplo.com', is_staff=True,
                                           is_superuser=True)
        self.directorio = tempfile.mkdtemp()
        for parche in (mock.patch.object(script, 'DIRECTORIO_RESPALDO', self.directorio),
                       mock.patch.object(script, 'preparar_django')):
            parche.start()
            self.addCleanup(parche.stop)

    def correr(self, *argumentos):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            codigo = script.main(list(argumentos))
        return codigo, salida.getvalue()

    def estado(self):
        from django.contrib.auth.models import Group
        from autenticacion.models import Usuario
        from seguridad.models import GroupModulo, Modulo, ModuloGrupo
        return {
            'grupos': sorted(Group.objects.values_list('id', 'name')),
            'roles': {gm.group.name: (gm.status, sorted(gm.modulos.values_list('url', flat=True)))
                      for gm in GroupModulo.objects.all()},
            'usuarios': {u.username: sorted(u.groups.values_list('name', flat=True)) for u in Usuario.objects.all()},
            'modulos': sorted(Modulo.objects.values_list('id', 'url', 'nombre', 'status', 'orden')),
            'secciones': {g.nombre: (g.status, sorted(g.modulos.values_list('url', flat=True)))
                          for g in ModuloGrupo.objects.all()},
        }

    def respaldos(self):
        return sorted(os.listdir(self.directorio))

    def ultimo_respaldo(self):
        return os.path.join(self.directorio, self.respaldos()[-1])

    def rol_cliente(self):
        from seguridad.models import GroupModulo
        return GroupModulo.objects.get(group__name=script.NOMBRE_GRUPO)

    def test_entra_exactamente_la_lista_blanca(self):
        self.assertEqual(self.correr('--usuario', 'prueba', '--aplicar')[0], 0)
        urls = sorted(self.rol_cliente().modulos.values_list('url', flat=True))
        self.assertEqual(urls, sorted(script.PANTALLAS_SEGURAS_CLIENTE))
        for url in FUERA_DE_LA_LISTA:
            self.assertNotIn(url, urls)

    def test_ninguna_de_la_lista_es_administrativa(self):
        from seguridad import perfiles
        rutas = perfiles.rutas_administrativas()
        for url in script.PANTALLAS_SEGURAS_CLIENTE:
            self.assertFalse(perfiles.es_ruta_administrativa(url, rutas), url)
        self.assertEqual(len(set(script.PANTALLAS_SEGURAS_CLIENTE)), len(script.PANTALLAS_SEGURAS_CLIENTE))
        self.assertTrue(set(FUERA_DE_LA_LISTA).isdisjoint(script.PANTALLAS_SEGURAS_CLIENTE))

    def test_una_url_administrativa_o_que_falta_no_aplica(self):
        from seguridad.models import Modulo
        antes = self.estado()
        with mock.patch.object(script, 'PANTALLAS_SEGURAS_CLIENTE',
                               script.PANTALLAS_SEGURAS_CLIENTE + ('/seguridad/configuracion/',)):
            codigo, texto = self.correr('--usuario', 'prueba')
            self.assertIn('ADMINISTRATIVA: /seguridad/configuracion/', texto)
            self.assertIn('NO SE PUEDE APLICAR', texto)
            with self.assertRaises(SystemExit):
                self.correr('--usuario', 'prueba', '--aplicar')
        Modulo.objects.filter(url='/crm/constructor/').update(status=False)
        codigo, texto = self.correr('--usuario', 'prueba')
        self.assertIn('FALTA: /crm/constructor/', texto)
        with self.assertRaises(SystemExit):
            self.correr('--usuario', 'prueba', '--aplicar')
        Modulo.objects.filter(url='/crm/constructor/').update(status=True)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])

    def test_la_vista_previa_no_escribe(self):
        antes = self.estado()
        codigo, texto = self.correr('--usuario', 'prueba', '--quitar-de-asesores')
        self.assertEqual(codigo, 0)
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])
        self.assertIn('Modo vista previa', texto)
        self.assertIn(f'Grupo: "{script.NOMBRE_GRUPO}" no existe; se crea', texto)
        self.assertIn(f'Pantallas de la lista blanca ({len(script.PANTALLAS_SEGURAS_CLIENTE)} de', texto)
        self.assertIn('Se saca de Asesores (--quitar-de-asesores).', texto)
        self.assertNotIn('NO SE PUEDE APLICAR', texto)
        for url in FUERA_DE_LA_LISTA:
            self.assertNotIn(f'    {url}  ', texto)
        self.assertIn('AVISO: sigue en Asesores', self.correr('--usuario', 'prueba')[1])

    def test_aplicar_y_revertir_vuelven_al_estado_inicial(self):
        antes = self.estado()
        codigo, texto = self.correr('--usuario', 'prueba', '--aplicar')
        self.assertEqual(codigo, 0, texto)
        self.assertIn('APLICADO', texto)
        self.assertEqual(sorted(self.prueba.groups.values_list('name', flat=True)), ['Asesores', 'Cliente'])
        self.assertFalse(self.otro.groups.exists())
        self.assertEqual(len(self.respaldos()), 1)
        codigo, texto = self.correr('--revertir', self.ultimo_respaldo())
        self.assertEqual(codigo, 0, texto)
        self.assertIn('REVERTIDO', texto)
        self.assertEqual(self.estado(), antes)

    def test_quitar_de_asesores_y_revertir_lo_devuelve(self):
        antes = self.estado()
        self.assertEqual(self.correr('--usuario', 'prueba', '--quitar-de-asesores', '--aplicar')[0], 0)
        self.assertEqual(list(self.prueba.groups.values_list('name', flat=True)), ['Cliente'])
        with open(self.ultimo_respaldo(), encoding='utf-8') as archivo:
            respaldo = json.load(archivo)
        self.assertEqual(respaldo['usuarios_quitados_de_asesores'], [self.prueba.id])
        self.assertEqual(respaldo['asesores_id'], self.asesores.group_id)
        codigo, texto = self.correr('--usuario', 'prueba', '--quitar-de-asesores', '--aplicar')
        self.assertIn('Nada que hacer', texto)
        self.assertEqual(self.correr('--revertir', self.ultimo_respaldo())[0], 0)
        self.assertEqual(self.estado(), antes)
        self.assertIn('Asesores', self.prueba.groups.values_list('name', flat=True))

    def test_quitar_de_asesores_con_grupo_existente_y_revertir(self):
        from django.contrib.auth.models import Group
        Group.objects.create(name=script.NOMBRE_GRUPO)
        antes = self.estado()
        self.assertEqual(self.correr('--usuario', 'prueba', '--quitar-de-asesores', '--aplicar')[0], 0)
        self.assertEqual(list(self.prueba.groups.values_list('name', flat=True)), ['Cliente'])
        self.assertEqual(self.correr('--revertir', self.ultimo_respaldo())[0], 0)
        self.assertEqual(self.estado(), antes)

    def test_revertir_con_grupo_existente_devuelve_sus_modulos_y_usuarios(self):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        grupo = Group.objects.create(name=script.NOMBRE_GRUPO)
        rol = GroupModulo.objects.get_or_create(group=grupo)[0]
        rol.status = False
        rol.save()
        rol.modulos.add(*Modulo.objects.filter(url__in=('/seguridad/configuracion/', '/automatizacion/')))
        self.otro.groups.add(grupo)
        antes = self.estado()
        codigo, texto = self.correr('--usuario', 'prueba', '--usuario', 'otro')
        self.assertIn('Se le quitan: ', texto)
        self.assertIn('/seguridad/configuracion/', texto)
        self.assertIn('ya está en el grupo', texto)
        self.assertEqual(self.correr('--usuario', 'prueba', '--usuario', 'otro', '--aplicar')[0], 0)
        rol.refresh_from_db()
        self.assertTrue(rol.status)
        self.assertFalse(rol.modulos.filter(url__in=('/seguridad/configuracion/', '/automatizacion/')).exists())
        self.assertEqual(self.correr('--revertir', self.ultimo_respaldo())[0], 0)
        self.assertEqual(self.estado(), antes)

    def test_respaldo_manipulado_no_toca_administrador(self):
        self.assertEqual(self.correr('--usuario', 'prueba', '--aplicar')[0], 0)
        with open(self.ultimo_respaldo(), encoding='utf-8') as archivo:
            original = json.load(archivo)
        admin = (self.administrador.status, sorted(self.administrador.modulos.values_list('id', flat=True)))
        manipulados = (
            {'grupo_creado': None, 'rol_creado': self.administrador.id},
            {'grupo_creado': None, 'rol_creado': None,
             'rol_anterior': {'id': self.administrador.id, 'status': False, 'modulos': []}},
            {'grupo_id': self.administrador.group_id, 'grupo_creado': self.administrador.group_id},
        )
        for numero, cambio in enumerate(manipulados):
            ruta = os.path.join(self.directorio, f'manipulado_{numero}.json')
            with open(ruta, 'w', encoding='utf-8') as archivo:
                json.dump({**original, **cambio}, archivo)
            try:
                self.correr('--revertir', ruta)
            except SystemExit:
                pass
            self.administrador.refresh_from_db()
            self.assertEqual((self.administrador.status,
                              sorted(self.administrador.modulos.values_list('id', flat=True))), admin, cambio)
            self.assertTrue(self.administrador.group.__class__.objects.filter(pk=self.administrador.group_id).exists())
        self.assertTrue(self.asesores.group.__class__.objects.filter(name='Asesores').exists())
        self.assertEqual(self.asesores.modulos.count(), 3)

    def test_rechaza_superusuario_y_administrador(self):
        antes = self.estado()
        for nombre in ('jefe', 'raiz'):
            codigo, texto = self.correr('--usuario', nombre)
            self.assertIn('RECHAZADO', texto)
            self.assertIn('NO SE PUEDE APLICAR', texto)
            with self.assertRaises(SystemExit):
                self.correr('--usuario', 'prueba', '--usuario', nombre, '--aplicar')
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])

    def test_asesores_y_administrador_no_cambian(self):
        roles = {nombre: (rol.status, sorted(rol.modulos.values_list('id', flat=True)))
                 for nombre, rol in (('Administrador', self.administrador), ('Asesores', self.asesores))}
        self.assertEqual(self.correr('--usuario', 'prueba', '--quitar-de-asesores', '--aplicar')[0], 0)
        for nombre, rol in (('Administrador', self.administrador), ('Asesores', self.asesores)):
            rol.refresh_from_db()
            self.assertEqual((rol.status, sorted(rol.modulos.values_list('id', flat=True))), roles[nombre])
        self.assertEqual(self.correr('--revertir', self.ultimo_respaldo())[0], 0)
        for nombre, rol in (('Administrador', self.administrador), ('Asesores', self.asesores)):
            rol.refresh_from_db()
            self.assertEqual((rol.status, sorted(rol.modulos.values_list('id', flat=True))), roles[nombre])

    def test_es_idempotente(self):
        self.assertEqual(self.correr('--usuario', 'prueba', '--aplicar')[0], 0)
        despues = self.estado()
        codigo, texto = self.correr('--usuario', 'prueba', '--aplicar')
        self.assertEqual(codigo, 0)
        self.assertIn('Nada que hacer', texto)
        self.assertEqual(self.estado(), despues)
        self.assertEqual(len(self.respaldos()), 1)

    def test_usuario_inexistente_no_aplica(self):
        antes = self.estado()
        codigo, texto = self.correr('--usuario', 'no-existe')
        self.assertIn('no-existe: NO EXISTE', texto)
        with self.assertRaises(SystemExit):
            self.correr('--usuario', 'prueba', '--usuario', 'no-existe', '--aplicar')
        self.assertEqual(self.estado(), antes)
        self.assertEqual(self.respaldos(), [])

    def test_revertir_sin_respaldo_o_sin_aplicar(self):
        self.assertEqual(self.correr('--revertir')[0], 2)
        self.assertEqual(self.correr('--usuario')[0], 2)
        ruta = os.path.join(self.directorio, 'sin_aplicar.json')
        with open(ruta, 'w', encoding='utf-8') as archivo:
            json.dump({'aplicado': False}, archivo)
        codigo, texto = self.correr('--revertir', ruta)
        self.assertEqual(codigo, 0)
        self.assertIn('no llegó a aplicarse', texto)
