"""Pruebas de la agenda del Planificador (`/publicaciones/planificador/`, pestaña Lista) y de la nueva pieza por pasos:
grupos con sus bordes (hoy, mañana, esta semana, más adelante, atrasadas y con error primero, publicadas recientes),
píldoras y filtros (también la cuenta del encabezado), URL de antes (`?pestana=tablero&estado=`), los cuatro pasos
del formulario con `?nueva=1&tipo=reel` y la opción «Video» de Crear con IA según el tipo y la clave de video. Base
SQLite en memoria y nunca red real:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_agenda
"""
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, RequestFactory, TestCase, override_settings  # noqa: E402

from autenticacion.models import Usuario  # noqa: E402
from core.funciones import WA_SESION_ACTIVA_KEY  # noqa: E402
from whatsapp import planificador, view_planificador  # noqa: E402
from whatsapp.models import (ConfigInstagram, ConfigMessenger, DestinoPublicacion,  # noqa: E402
                             PublicacionProgramada, SesionWhatsApp)

_entorno = {}
URL = '/publicaciones/planificador/'
MEDIOS = tempfile.mkdtemp(prefix='planificador_agenda_pruebas_')
AHORA = datetime(2026, 12, 5, 10, 0)


def setUpModule():
    from django.test.runner import DiscoverRunner
    ejecutor = DiscoverRunner(verbosity=0, interactive=False)
    _entorno['ejecutor'], _entorno['bases'] = ejecutor, ejecutor.setup_databases()


def tearDownModule():
    _entorno['ejecutor'].teardown_databases(_entorno['bases'])
    shutil.rmtree(MEDIOS, ignore_errors=True)


@override_settings(MEDIA_ROOT=MEDIOS)
class AgendaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        cls.dueno = Usuario.objects.create(username='dueno', email='dueno@ejemplo.com', is_staff=True)
        cls.ig = cls.sesion('Café Aurora IG', 'instagram')
        cls.fb = cls.sesion('Café Aurora', 'messenger')
        grupo = Group.objects.create(name='Marketing')
        GroupModulo.objects.get_or_create(group=grupo)[0].modulos.add(
            Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        cls.dueno.groups.add(grupo)

    @classmethod
    def sesion(cls, nombre, proveedor):
        sesion = SesionWhatsApp.objects.create(nombre=nombre, proveedor=proveedor, estado='conectado', usuario=cls.dueno,
                                               session_id=f'{proveedor}-{nombre}')
        if proveedor == 'instagram':
            ConfigInstagram.objects.create(sesion=sesion, ig_user_id=f'1784{sesion.pk}', page_id='p',
                                           access_token='ficticio', webhook_verify_token='v')
        else:
            ConfigMessenger.objects.create(sesion=sesion, page_id=f'10{sesion.pk}', access_token='ficticio',
                                           webhook_verify_token='v')
        return sesion

    def setUp(self):
        cache.clear()

    def pieza(self, titulo, momento, estado='borrador', sesiones=None, tipo='publicacion'):
        pieza = PublicacionProgramada.objects.create(titulo=titulo, texto=f'Texto de {titulo}', tipo=tipo,
                                                     programada_para=momento, usuario_creacion=self.dueno)
        for sesion in sesiones or (self.fb,):
            DestinoPublicacion.objects.create(
                publicacion=pieza, sesion=sesion, red=planificador.PROVEEDOR_RED[sesion.proveedor],
                estado={'borrador': 'pendiente', 'programada': 'pendiente'}.get(estado, estado))
        if estado != 'borrador':
            pieza.estado = estado
            pieza.save()
        return pieza

    def entrar(self, cuenta=None):
        cliente = Client()
        cliente.force_login(self.dueno)
        if cuenta is not None:
            sesion = cliente.session
            sesion[WA_SESION_ACTIVA_KEY] = cuenta
            sesion.save()
        return cliente

    def agenda(self, cliente=None, **consulta):
        respuesta = (cliente or self.entrar()).get(URL, {'pestana': 'tablero', **consulta})
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def bordes(self):
        dia = AHORA.replace(hour=0)
        return {
            'Borrador vencido hoy': (self.pieza('Borrador vencido hoy', AHORA - timedelta(hours=1)), 'arreglar'),
            'Con error futura': (self.pieza('Con error futura', AHORA + timedelta(days=3), 'error'), 'arreglar'),
            'Programada que ya llegó': (self.pieza('Programada que ya llegó', AHORA - timedelta(minutes=5), 'programada'), 'hoy'),
            'Borrador de esta noche': (self.pieza('Borrador de esta noche', dia + timedelta(hours=23, minutes=59)), 'hoy'),
            'Mañana a medianoche': (self.pieza('Mañana a medianoche', dia + timedelta(days=1), 'programada'), 'manana'),
            'Mañana tarde': (self.pieza('Mañana tarde', dia + timedelta(days=1, hours=23, minutes=59)), 'manana'),
            'Pasado mañana': (self.pieza('Pasado mañana', dia + timedelta(days=2), 'programada'), 'semana'),
            'Sexto día': (self.pieza('Sexto día', dia + timedelta(days=6, hours=23, minutes=59)), 'semana'),
            'Séptimo día': (self.pieza('Séptimo día', dia + timedelta(days=7), 'programada'), 'despues'),
            'Publicada reciente': (self.pieza('Publicada reciente', AHORA - timedelta(days=2), 'publicada'), 'publicadas'),
            'Publicada vieja': (self.pieza('Publicada vieja', AHORA - timedelta(days=20), 'publicada'), 'publicadas'),
        }

    def test_grupos_con_sus_bordes_en_python_y_en_sql(self):
        casos = self.bordes()
        for titulo, (pieza, grupo) in casos.items():
            self.assertEqual(view_planificador.grupo_de(pieza, AHORA), grupo, titulo)
            en_sql = [clave for clave, _n, _d in view_planificador.GRUPOS_AGENDA
                      if PublicacionProgramada.objects.filter(view_planificador.condicion_grupo(clave, AHORA, todas=False),
                                                              pk=pieza.pk).exists()]
            self.assertEqual(en_sql, [grupo], titulo)
        recientes = PublicacionProgramada.objects.filter(view_planificador.condicion_grupo('publicadas', AHORA))
        self.assertEqual([p.titulo for p in recientes], ['Publicada reciente'])

    def test_agenda_en_orden_con_atrasadas_primero(self):
        self.bordes()
        fuente = view_planificador.FuenteReal(self.dueno)
        filtros = {'estado': '', 'red': '', 'cuenta': '', 'tipo': '', 'q': ''}
        conteo = fuente.conteo(filtros, AHORA)
        self.assertEqual(conteo['todas'], 10)
        self.assertEqual((conteo['arreglar'], conteo['publicada']), (2, 2))
        peticion = RequestFactory().get(URL)
        grupos, piezas, paginacion = view_planificador._agenda(peticion, fuente, filtros, conteo, AHORA, None, self.dueno.pk)
        self.assertEqual([g.clave for g in grupos], ['arreglar', 'hoy', 'manana', 'semana', 'despues', 'publicadas'])
        self.assertEqual([p.titulo for p in piezas], [
            'Con error futura', 'Borrador vencido hoy', 'Programada que ya llegó', 'Borrador de esta noche',
            'Mañana a medianoche', 'Mañana tarde', 'Pasado mañana', 'Sexto día', 'Séptimo día', 'Publicada reciente'])
        self.assertEqual(grupos[1].detalle, 'sábado 5 de diciembre')
        self.assertEqual(grupos[3].detalle, 'lunes 7 de diciembre al viernes 11 de diciembre')
        self.assertEqual(grupos[-1].detalle, 'Últimos 7 días')
        self.assertEqual((piezas[2].dia_fila, piezas[4].dia_fila, piezas[6].dia_fila), ('Hoy', 'Mañana', 'Lun 7'))
        self.assertEqual(paginacion['paging']['total'], 10)
        solo = {**filtros, 'estado': 'publicada'}
        grupos, piezas, _p = view_planificador._agenda(peticion, fuente, solo, fuente.conteo(solo, AHORA), AHORA, None,
                                                        self.dueno.pk)
        self.assertEqual([p.titulo for p in piezas], ['Publicada reciente', 'Publicada vieja'])
        self.assertEqual((grupos[0].clave, grupos[0].detalle), ('publicadas', ''))

    def test_paginacion_cruza_los_grupos(self):
        for numero in range(20):
            self.pieza(f'Atrasada {numero:02d}', AHORA - timedelta(hours=numero + 1))
        for numero in range(10):
            self.pieza(f'Futura {numero:02d}', AHORA + timedelta(days=10, hours=numero), 'programada')
        fuente = view_planificador.FuenteReal(self.dueno)
        filtros = {'estado': '', 'red': '', 'cuenta': '', 'tipo': '', 'q': ''}
        conteo = fuente.conteo(filtros, AHORA)
        grupos, piezas, paginacion = view_planificador._agenda(RequestFactory().get(URL, {'pagina': '2'}), fuente, filtros,
                                                               conteo, AHORA, None, self.dueno.pk)
        self.assertEqual(paginacion['paging']['num_pages'], 2)
        self.assertEqual([g.clave for g in grupos], ['despues'])
        self.assertEqual([p.titulo for p in piezas], [f'Futura {n:02d}' for n in range(4, 10)])
        self.assertEqual((paginacion['pagina'], paginacion['url_vars']), (2, '&pestana=tablero'))

    def test_pildoras_y_filtros_en_la_pagina(self):
        ahora = datetime.now()
        self.pieza('Borrador IG', ahora + timedelta(days=1), sesiones=(self.ig,))
        self.pieza('Programada FB', ahora + timedelta(days=2), 'programada')
        self.pieza('Con error FB', ahora - timedelta(hours=2), 'error')
        self.pieza('Historia IG', ahora + timedelta(days=3), sesiones=(self.ig,), tipo='historia')
        respuesta = self.agenda()
        self.assertEqual(respuesta.context['filtros']['estado'], '')
        self.assertEqual(respuesta.context['pildora_todas'].total, 4)
        self.assertEqual({t.clave: t.total for t in respuesta.context['pestanas_tablero']},
                         {'arreglar': 1, 'revisar': 2, 'programada': 1, 'publicada': 0})
        self.assertEqual([t.clave for t in respuesta.context['pestanas_tablero']], ['arreglar', 'revisar', 'programada', 'publicada'])
        html = respuesta.content.decode()
        self.assertIn('id="pl-pestana-todas" href="?pestana=tablero" aria-current="page"', html)
        self.assertIn('href="?pestana=tablero&amp;estado=programada"', html)
        self.assertIn('data-pl-auto', html)
        for campo in ('name="q"', 'name="red"', 'name="cuenta"', 'name="estado"', 'name="tipo"'):
            self.assertIn(campo, html)
        self.assertLess(html.index('Con error FB'), html.index('Borrador IG'))
        self.assertIn('Atrasadas y con error', html)
        self.assertEqual([p.titulo for p in self.agenda(estado='programada').context['piezas']], ['Programada FB'])
        self.assertEqual([p.titulo for p in self.agenda(cuenta=str(self.ig.pk)).context['piezas']], ['Borrador IG', 'Historia IG'])
        self.assertEqual([p.titulo for p in self.agenda(tipo='historia').context['piezas']], ['Historia IG'])
        self.assertEqual([p.titulo for p in self.agenda(red='facebook', estado='revisar').context['piezas']], [])
        self.assertIn('Sin piezas con estos filtros.', self.agenda(q='nada de esto').content.decode())

    def test_la_cuenta_del_encabezado_es_el_filtro_por_defecto(self):
        ahora = datetime.now()
        self.pieza('Borrador IG', ahora + timedelta(days=1), sesiones=(self.ig,))
        self.pieza('Borrador FB', ahora + timedelta(days=1, hours=1))
        cliente = self.entrar(cuenta=self.ig.pk)
        respuesta = self.agenda(cliente)
        self.assertEqual(respuesta.context['filtros']['cuenta'], str(self.ig.pk))
        self.assertEqual([p.titulo for p in respuesta.context['piezas']], ['Borrador IG'])
        html = respuesta.content.decode()
        self.assertIn(f'<option value="{self.ig.pk}" selected>', html)
        self.assertIn('href="?pestana=tablero&amp;cuenta=todas"><i class="fa fa-xmark', html)
        self.assertIn(f'href="?pestana=tablero&amp;estado=revisar&amp;cuenta={self.ig.pk}"', html)
        todas = self.agenda(cliente, cuenta='todas')
        self.assertEqual([p.titulo for p in todas.context['piezas']], ['Borrador IG', 'Borrador FB'])
        self.assertEqual([p.titulo for p in self.agenda(self.entrar(cuenta=999999)).context['piezas']],
                         ['Borrador IG', 'Borrador FB'])
        self.assertEqual(self.agenda(cliente, cuenta='x').context['filtros']['cuenta'], '')

    def test_url_de_antes_abren_la_agenda_con_ese_estado(self):
        ahora = datetime.now()
        self.pieza('Vencida', ahora - timedelta(hours=3))
        self.pieza('Para revisar', ahora + timedelta(hours=3))
        self.pieza('Programada', ahora + timedelta(hours=5), 'programada')
        casos = {(('pestana', 'tablero'), ('estado', 'arreglar')): ('arreglar', ['Vencida']),
                 (('pestana', 'tablero'), ('estado', 'error')): ('arreglar', ['Vencida']),
                 (('pestana', 'tablero'), ('estado', 'borrador')): ('revisar', ['Para revisar']),
                 (('pestana', 'tablero'), ('estado', 'programada')): ('programada', ['Programada']),
                 (('pestana', 'aprobacion'),): ('revisar', ['Para revisar']),
                 (('pestana', 'piezas'),): ('', ['Vencida', 'Para revisar', 'Programada'])}
        cliente = self.entrar()
        for consulta, (estado, titulos) in casos.items():
            respuesta = cliente.get(URL, dict(consulta))
            self.assertEqual(respuesta.context['pestana'], 'tablero', consulta)
            self.assertEqual(respuesta.context['filtros']['estado'], estado, consulta)
            self.assertEqual([p.titulo for p in respuesta.context['piezas']], titulos, consulta)
            self.assertIn('id="pl-tablero"', respuesta.content.decode())
        from whatsapp.view_publicaciones_unificadas import pendientes_planificador
        aviso = pendientes_planificador(self.dueno, {'/publicaciones/'})
        self.assertTrue(aviso['url'].startswith('/publicaciones/planificador/?pestana=tablero&estado='))

    def test_la_fila_trae_una_accion_principal_y_el_menu(self):
        ahora = datetime.now()
        borrador = self.pieza('Borrador listo', ahora + timedelta(hours=4), sesiones=(self.fb,))
        PublicacionProgramada.objects.filter(pk=borrador.pk).update(texto='Texto suficiente')
        programada = self.pieza('Programada mañana', ahora + timedelta(days=1), 'programada')
        html = self.agenda().content.decode()
        fila = html[html.rindex('<article', 0, html.index('>Programada mañana</a>')):]
        fila = fila[:fila.index('</article>')]
        self.assertIn(f'data-bs-target="#pl-hora-modal-{programada.pk}"><i class="fa fa-clock me-2" aria-hidden="true"></i>Cambiar fecha y hora</button>', fila)
        self.assertIn('data-bs-toggle="dropdown"', fila)
        self.assertIn('<input type="hidden" name="ya" value="1">', fila)
        self.assertIn(f'class="modal fade pl-modal-hora" id="pl-hora-modal-{programada.pk}"', fila)
        fuera = re.sub(r'<div class="modal fade pl-modal-hora".*?</form>', '', fila, flags=re.S)
        self.assertEqual(fuera.count('btn-primary'), 0)
        self.assertIn('>Ver</a>', fila)
        otra = html[html.rindex('<article', 0, html.index('>Borrador listo</a>')):]
        otra = otra[:otra.index('</article>')]
        self.assertEqual(otra.count('btn-primary'), 1)
        self.assertIn('Revisar y aprobar</a>', otra)

    def test_nueva_pieza_en_cuatro_pasos_con_tipo_reel(self):
        html = self.entrar().get(URL, {'pestana': 'tablero', 'nueva': '1', 'tipo': 'reel'}).content.decode()
        modal = html[html.index('id="pl-modal-pieza"'):]
        self.assertIn('data-pl-pasos data-pl-paso-inicial="1"', modal)
        for numero in (1, 2, 3, 4):
            self.assertIn(f'data-pl-paso="{numero}"', modal)
            self.assertIn(f'data-pl-ir="{numero}"', modal)
        for paso in ('1. Qué', '2. Dónde', '3. Contenido', '4. Cuándo'):
            self.assertIn(paso, modal)
        self.assertRegex(modal, r'name="tipo" id="pl-tipo-reel" value="reel" data-pl-tipo-nombre="Reel" checked')
        self.assertNotRegex(modal, r'id="pl-tipo-publicacion" value="publicacion" [^>]*checked')
        self.assertRegex(modal, f'id="pl-cuenta-{self.ig.pk}" name="cuentas" value="{self.ig.pk}" data-pl-red="instagram" '
                                r'[^>]*data-pl-tipos="publicacion historia carrusel reel video"')
        self.assertIn('id="pl-cuando-ahora"', modal)
        self.assertIn('id="pl-fecha" name="programada_para"', modal)
        self.assertIn('Guardar para revisar', modal)
        self.assertIn('name="aprobar" value="1" class="btn pl-btn btn-primary"', modal)
        self.assertIn('data-pl-siguiente hidden', modal)
        self.assertIn('Subir mi video', modal)
        self.assertRegex(modal, r'<button type="button" class="btn btn-light pl-btn" disabled aria-describedby="pl-subir-video-nota">')

    def test_paso_inicial_segun_el_error_y_al_editar(self):
        form = planificador.PiezaForm({'titulo': 'x', 'tipo': 'publicacion', 'programada_para': '2000-01-01T10:00'},
                                      usuario=self.dueno, ahora=datetime.now())
        form.is_valid()
        self.assertEqual(view_planificador._paso_inicial(form, None), 2)
        limpio = planificador.PiezaForm(usuario=self.dueno, ahora=datetime.now())
        self.assertEqual(view_planificador._paso_inicial(limpio, None), 1)
        self.assertEqual(view_planificador._paso_inicial(limpio, object()), 3)

    def modal_ia(self, tipo, clave):
        from crm import ia_disponible

        def estado(perfil_id, funcion='general', *args, **kwargs):
            return ia_disponible.Estado('' if clave is not None or funcion != 'video' else ia_disponible.SIN_CLAVE, funcion)
        with mock.patch('whatsapp.crear_con_ia.disponible', return_value=True), \
                mock.patch('crm.ia_disponible.estado', side_effect=estado):
            pieza = self.pieza(f'Pieza {tipo}', datetime.now() + timedelta(days=2), tipo=tipo)
            html = self.entrar().get(URL, {'pestana': 'tablero', 'editar': pieza.pk, 'ia': '1'}).content.decode()
        return html[html.index('id="pl-modal-pieza"'):]

    def nota(self, modal, tipo):
        return re.search(r'<p class="pl-ia-video-nota[^"]*" data-pl-video-tipo="%s" data-pl-video-ok="(\d)"([^>]*)>(.*?)</p>' % tipo,
                         modal, re.S)

    def test_video_de_ia_con_y_sin_clave(self):
        con = self.modal_ia('reel', SimpleNamespace(modelo='MiniMax-Hailuo-02'))
        self.assertIn('<button type="button" class="pl-ia-segmento pl-ia-video" data-pl-ia-video aria-pressed="false">', con)
        reel = self.nota(con, 'reel')
        self.assertEqual(reel.group(1), '1')
        self.assertIn('hasta 2 escenas en video con IA', reel.group(3))
        sin = self.modal_ia('reel', None)
        self.assertIn('data-pl-ia-video aria-pressed="false" disabled>', sin)
        reel = self.nota(sin, 'reel')
        self.assertEqual(reel.group(1), '0')
        self.assertNotIn('hidden', reel.group(2))
        self.assertIn('La plataforma todavía no tiene una clave de IA para video. Avisa al administrador de la plataforma.',
                      reel.group(3))
        self.assertNotIn('href="/crm/centro-ia/claves/"', reel.group(3))
        self.dueno.is_superuser = True
        self.dueno.save()
        admin = self.nota(self.modal_ia('reel', None), 'reel').group(3)
        self.assertIn('Configúrala en IA · Configuración › Claves y proveedores.', admin)
        self.assertIn('<a href="/crm/centro-ia/claves/">Abrir Configurar IA</a>', admin)

    def test_video_por_tipo_solo_reel_se_puede(self):
        clave = SimpleNamespace(modelo='MiniMax-Hailuo-02')
        for tipo, texto in (('publicacion', 'Todavía no se puede publicar un video como publicación o historia'),
                            ('historia', 'Todavía no se puede publicar un video como publicación o historia'),
                            ('carrusel', 'Un carrusel solo lleva imágenes.')):
            modal = self.modal_ia(tipo, clave)
            self.assertIn('data-pl-ia-video aria-pressed="false" disabled>', modal, tipo)
            nota = self.nota(modal, tipo)
            self.assertEqual(nota.group(1), '0', tipo)
            self.assertNotIn('hidden', nota.group(2), tipo)
            self.assertIn(texto, nota.group(3), tipo)
            self.assertEqual(self.nota(modal, 'reel').group(1), '1', tipo)
        opciones = {v.tipo: v.habilitada for v in view_planificador._video_ia(self.dueno)}
        self.assertEqual(set(opciones), {'publicacion', 'historia', 'carrusel', 'reel', 'video'})
        self.assertFalse(any(opciones[t] for t in ('publicacion', 'historia', 'carrusel', 'video')))
