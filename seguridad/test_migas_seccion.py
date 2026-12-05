"""La sección de la ruta de migas sale del módulo de URL más larga (SQLite en memoria)."""
import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import TestCase  # noqa: E402

from seguridad import migas  # noqa: E402
from seguridad.models import Modulo, ModuloGrupo  # noqa: E402

_entorno = {}


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])


class SeccionTest(TestCase):
    def test_dos_modulos_coinciden_y_gana_la_seccion_del_mas_especifico(self):
        general = Modulo.objects.create(url='/whatsapp/', nombre='WhatsApp')
        campanas = Modulo.objects.create(url='/whatsapp/campanas/', nombre='Campañas')
        ajustes = ModuloGrupo.objects.create(nombre='Ajustes', icono='fa', prioridad=1)
        seguimiento = ModuloGrupo.objects.create(nombre='Seguimiento', icono='fa', prioridad=2)
        ajustes.modulos.add(general)
        seguimiento.modulos.add(campanas)
        coincidentes = list(Modulo.objects.filter(pk__in=[general.pk, campanas.pk]).values('id', 'url', 'nombre'))
        grupos = ModuloGrupo.objects.filter(status=True).order_by('prioridad')
        for ruta in ('/whatsapp/campanas/', '/whatsapp/campanas/9/'):
            modulo = migas.modulo_mas_especifico(ruta, coincidentes)
            self.assertEqual(modulo['url'], '/whatsapp/campanas/')
            seccion = migas.seccion_del_modulo(grupos, modulo)
            self.assertEqual(seccion, 'Seguimiento')
            self.assertEqual([m['texto'] for m in migas.construir(ruta, coincidentes, seccion, 'Campañas')][:3],
                             ['Inicio', 'Seguimiento', 'Campañas'])
        modulo = migas.modulo_mas_especifico('/whatsapp/otra/', coincidentes)
        self.assertEqual(migas.seccion_del_modulo(grupos, modulo), 'Ajustes')

    def test_sin_modulo_o_fuera_de_los_grupos_visibles_no_hay_seccion(self):
        modulo = Modulo.objects.create(url='/x/', nombre='X')
        grupo = ModuloGrupo.objects.create(nombre='Plataforma', icono='fa')
        grupo.modulos.add(modulo)
        self.assertEqual(migas.seccion_del_modulo(ModuloGrupo.objects.filter(status=True), None), '')
        self.assertEqual(migas.seccion_del_modulo(ModuloGrupo.objects.exclude(nombre='Plataforma'),
                                                  {'id': modulo.pk, 'url': '/x/', 'nombre': 'X'}), '')
