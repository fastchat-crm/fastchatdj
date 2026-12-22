"""Pruebas del «Crear con IA» por pasos (estilo PostIA), hoy a pantalla completa en `/publicaciones/generar-con-ia/` («Generar con IA»): los textos del post por separado con
la clave de uso general, las variantes de imagen sin letras con la clave de imágenes, que nada se guarde hasta el
borrador y que los datos del arte queden en la pieza. El modelo y el proveedor de imágenes siempre están simulados.

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_crear_pasos
"""
import json
import os
import shutil
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.test import override_settings  # noqa: E402

from crm.models import ApiKeyIA, ConsumoTokenIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import CLAVE_SECRETA, Pantallas  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia  # noqa: E402
from whatsapp.models import PublicacionProgramada  # noqa: E402
from whatsapp.test_planificador_ia_imagen import (ELEGIDA, GENERAL, LLAMAR, MEDIOS, MINIMAX, URL,  # noqa: E402
                                                  archivos_en_disco, jpeg, setUpModule as _preparar,
                                                  tearDownModule as _limpiar)

PIEZAS = json.dumps({'texto_facebook': 'Nuestros servicios de software.', 'hashtags': ['#Software', 'Ecuador'],
                     'texto_instagram': 'Conoce nuestros servicios de software a medida. Escríbenos.',
                     'llamada_a_la_accion': 'Escríbenos por mensaje hoy mismo', 'titulo_arte': 'CONTRATA NUESTRO SERVICIO DE MOODLE YA HOY',
                     'subtitulo': 'Para universidades', 'boton': 'Pide ya', 'precio': '$99', 'posicion': 'Abajo'})
CREAR = '/publicaciones/generar-con-ia/'
ESCENA = json.dumps({'prompt_imagen': 'Young professional working on a laptop in a bright office, empty lower third',
                     'prompt_a_evitar': 'logos', 'proporcion': '4:5', 'estilo': 'natural', 'texto_alternativo': 'Oficina'})


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()


@override_settings(MEDIA_ROOT=MEDIOS)
class CrearPorPasosTest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                    alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        parche = mock.patch(GENERAL, return_value=self.clave_plataforma)
        parche.start()
        self.addCleanup(parche.stop)
        parche = mock.patch(ELEGIDA, side_effect=lambda funcion: self.clave_imagen if funcion == 'imagenes' else None)
        parche.start()
        self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def textos(self, usuario=None, **extra):
        datos = {'action': 'ia_textos', 'idea': 'contrata nuestro serivico de moodle por $99', 'tipo': 'publicacion', **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def variantes(self, usuario=None, **extra):
        datos = {'action': 'ia_variantes', 'escena': 'Young professional on a laptop', 'estilo': 'fotografia',
                 'posicion': 'abajo', 'variantes': '2', 'tipo': 'publicacion', **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos)

    def test_los_textos_salen_por_separado_y_limpios_sin_guardar_nada(self):
        with mock.patch(LLAMAR, side_effect=[(PIEZAS, 10, 10), (ESCENA, 10, 10)]) as llamar:
            datos = self.textos().json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(llamar.call_count, 2)
        self.assertEqual(datos['titulo_arte'], 'Contrata nuestro servicio de moodle ya')
        self.assertEqual((datos['subtitulo'], datos['boton'], datos['precio'], datos['posicion']),
                         ('Para universidades', 'Pide ya', '$99', 'abajo'))
        self.assertEqual(datos['copy'], 'Conoce nuestros servicios de software a medida. Escríbenos.')
        self.assertEqual(datos['hashtags'], ['#Software'])
        self.assertTrue(datos['escena'].startswith('Young professional'))
        pedido_escena = llamar.call_args_list[1].args[4]
        self.assertIn('keep the lower third of the frame empty', pedido_escena)
        self.assertIn('no lleva texto', pedido_escena)
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_sin_precio_en_la_idea_no_se_inventa_y_la_posicion_rara_vuelve_a_arriba(self):
        sin_precio = json.loads(PIEZAS)
        sin_precio.update(precio='$50', posicion='diagonal', titulo_arte='')
        with mock.patch(LLAMAR, side_effect=[(json.dumps(sin_precio), 1, 1), (ESCENA, 1, 1)]):
            datos = self.textos(idea='Feliz Navidad a nuestros clientes').json()
        self.assertEqual((datos['precio'], datos['posicion'], datos['titulo_arte']),
                         ('', 'arriba', 'Feliz Navidad a nuestros clientes'))

    def test_sin_directora_de_arte_la_escena_es_la_idea(self):
        from crm.equipos_marca_motor import ErrorMotor
        with mock.patch('crm.equipos_marca_motor.pedir', side_effect=[mock.Mock(datos=json.loads(PIEZAS)), ErrorMotor('caída')]):
            datos = self.textos(idea='Taller gratuito el sábado').json()
        self.assertEqual(datos['escena'], 'Taller gratuito el sábado')

    def test_el_asesor_no_y_la_idea_vacia_avisa(self):
        with mock.patch(LLAMAR) as llamar:
            asesor = self.textos(self.asesor).json()
            vacia = self.textos(idea='  ').json()
        self.assertTrue(asesor['error'])
        self.assertEqual(asesor['message'], crear_con_ia.TEXTO_SOLO_QUIEN_APRUEBA)
        self.assertEqual(vacia['message'], crear_con_ia.TEXTO_SIN_IDEA)
        llamar.assert_not_called()

    def test_las_variantes_salen_sin_letras_en_una_llamada_y_no_se_guarda_nada(self):
        with mock.patch(MINIMAX, return_value=[jpeg(), jpeg(color=(20, 40, 90))]) as minimax:
            respuesta = self.variantes(variantes='2', estilo='ilustracion_3d')
        datos = respuesta.json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(len(datos['imagenes']), 2)
        self.assertTrue(all(i['url'].startswith(f'{CREAR}?ia_imagen=') for i in datos['imagenes']))
        clave, prompt, proporcion, cantidad = minimax.call_args.args
        self.assertEqual((clave.pk, proporcion, cantidad), (self.clave_imagen.pk, '4:5', 2))
        self.assertIn('No text, no letters', prompt)
        self.assertIn('3D render', prompt)
        self.assertIn('keep the lower third of the frame empty', prompt)
        self.assertEqual(ConsumoTokenIA.objects.filter(origen='contenido_imagen').count(), 1)
        for oculto in ('image-01', 'MiniMax', 'mm-secreta', 'tokens', 'costo'):
            self.assertNotIn(oculto, respuesta.content.decode())
        self.assertEqual(archivos_en_disco(), [])
        token = datos['imagenes'][1]['token']
        self.assertEqual(self.entrar(self.dueno).get(CREAR, {'ia_imagen': token}).status_code, 200)
        self.assertEqual(self.entrar(self.supervisor).get(CREAR, {'ia_imagen': token}).status_code, 404)

    def test_historia_es_9_16_y_las_variantes_van_de_1_a_4(self):
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)] * 4) as minimax:
            self.assertFalse(self.variantes(tipo='historia', variantes='9').json()['error'])
        self.assertEqual((minimax.call_args.args[2], minimax.call_args.args[3]), ('9:16', 4))
        with mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
            self.assertFalse(self.variantes(variantes='0', tipo='reel').json()['error'])
        self.assertEqual((minimax.call_args.args[2], minimax.call_args.args[3]), ('4:5', 1))

    def test_sin_escena_avisa_y_el_asesor_no_genera(self):
        with mock.patch(MINIMAX) as minimax:
            vacia = self.variantes(escena='').json()
            asesor = self.variantes(self.asesor).json()
        self.assertEqual(vacia['message'], crear_con_ia.TEXTO_SIN_ESCENA)
        self.assertTrue(asesor['error'])
        minimax.assert_not_called()

    def test_enviar_con_la_variante_elegida_deja_por_aprobar_con_imagen_y_datos_del_arte(self):
        with mock.patch(MINIMAX, return_value=[jpeg(), jpeg(color=(20, 40, 90))]):
            imagenes = self.variantes().json()['imagenes']
        arte = {'titulo_arte': 'Servicios de software', 'subtitulo': '', 'boton': 'Reserva', 'precio': '',
                'posicion': 'abajo', 'estilo': 'fotografia', 'escena': 'Young professional on a laptop'}
        respuesta = self.entrar(self.dueno).post(CREAR, {
            'action': 'enviar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.', 'tipo': 'publicacion',
            'cuentas': [self.sesion.pk], 'imagen_ia': imagenes[1]['token'], 'datos_arte': json.dumps(arte),
            'arte_diseno': json.dumps({'posicion': 'abajo'}),
            'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')}).json()
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertIn(f'pieza={pieza.pk}', respuesta[0]['to'])
        self.assertEqual(pieza.estado, 'borrador')
        self.assertTrue(pieza.imagen)
        self.assertTrue(pieza.generado_con_ia)
        self.assertEqual({c: pieza.datos_ia['arte'][c] for c in arte}, arte)
        self.assertEqual(pieza.datos_ia['arte']['diseno']['posicion'], 'abajo')
        self.assertTrue(pieza.datos_ia['arte']['base'].startswith(crear_con_ia.DIR_BASES_ARTE + '/'))
        self.assertEqual(pieza.idea_imagen, 'Young professional on a laptop')
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.dueno, imagenes[1]['token']))
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, imagenes[0]['token']))

    def test_enviar_sin_cuentas_o_sin_imagen_avisa_y_no_guarda(self):
        with mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.variantes(variantes='1').json()['imagenes'][0]['token']
        cliente = self.entrar(self.dueno)
        sin_cuentas = cliente.post(CREAR, {'action': 'enviar', 'tipo': 'publicacion', 'imagen_ia': token}).json()
        sin_imagen = cliente.post(CREAR, {'action': 'enviar', 'tipo': 'publicacion', 'cuentas': [self.sesion.pk]}).json()
        self.assertEqual(sin_cuentas[0]['message'], 'Elige al menos una cuenta donde publicar.')
        self.assertEqual(sin_imagen[0]['message'], crear_con_ia.TEXTO_SIN_BASE)
        self.assertFalse(PublicacionProgramada.objects.exists())

    def enviar(self, usuario=None, **extra):
        with mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.variantes(variantes='1').json()['imagenes'][0]['token']
        datos = {'action': 'enviar', 'titulo': 'Servicios', 'texto': 'Conoce nuestros servicios.\n\n#Software',
                 'tipo': 'publicacion', 'cuentas': [self.sesion.pk], 'imagen_ia': token,
                 'datos_arte': json.dumps({'titulo_arte': 'Servicios', 'posicion': 'arriba'}),
                 'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'), **extra}
        return self.entrar(usuario or self.dueno).post(CREAR, datos).json()

    def test_enviar_guarda_idea_copy_y_hashtags_y_al_reabrir_vuelven(self):
        from whatsapp import funciones_crear_ia
        respuesta = self.enviar(idea='Promo 2x1 en hosting', copy='Conoce nuestros servicios.', hashtags='#Software',
                                textos_red=json.dumps({'instagram': 'Solo para Instagram'}))
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.datos_ia['crear'], {'idea': 'Promo 2x1 en hosting', 'copy': 'Conoce nuestros servicios.',
                                                   'hashtags': '#Software',
                                                   'textos_red': {'instagram': 'Solo para Instagram'}})
        abierta = funciones_crear_ia.reabrir(self.dueno, pieza)
        self.assertEqual((abierta['idea'], abierta['copy'], abierta['hashtags']),
                         ('Promo 2x1 en hosting', 'Conoce nuestros servicios.', '#Software'))
        self.assertEqual(abierta['textos_red'], {'instagram': 'Solo para Instagram'})

    def test_una_pieza_enviada_antes_toma_los_textos_de_su_borrador(self):
        from whatsapp import funciones_crear_ia
        from whatsapp.models import BorradorCrearIA
        self.assertFalse(self.enviar()[0]['error'])
        pieza = PublicacionProgramada.objects.get()
        datos_ia = dict(pieza.datos_ia)
        datos_ia.pop('crear')
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(datos_ia=datos_ia)
        pieza.refresh_from_db()
        BorradorCrearIA.objects.create(usuario=self.dueno, pieza=pieza, datos={
            'idea': 'Idea del borrador', 'copy': 'Copy del borrador', 'hashtags': '#Hosting #Ecuador'})
        abierta = funciones_crear_ia.reabrir(self.dueno, pieza)
        self.assertEqual((abierta['idea'], abierta['copy'], abierta['hashtags']),
                         ('Idea del borrador', 'Copy del borrador', '#Hosting #Ecuador'))

    def test_red_con_formatos_y_sin_cuenta_no_se_envia(self):
        from whatsapp.models import SesionWhatsApp
        SesionWhatsApp.objects.create(nombre='Café Aurora FB', proveedor='messenger', estado='conectado',
                                      usuario=self.dueno, session_id='fb-aurora')
        respuesta = self.enviar(formatos_red=json.dumps({'instagram': ['feed'], 'facebook': ['feed']}))
        self.assertTrue(respuesta[0]['error'])
        self.assertEqual(respuesta[0]['message'], 'Marca la cuenta de Facebook o quita sus formatos.')
        self.assertFalse(PublicacionProgramada.objects.exists())

    def test_una_sola_cuenta_por_red_viene_marcada_en_un_post_nuevo(self):
        from whatsapp import funciones_crear_ia
        from whatsapp.models import SesionWhatsApp
        sola = {g['red']: g['cuentas'] for g in funciones_crear_ia.cuentas_por_red(self.dueno)}
        self.assertEqual([c['marcada'] for c in sola['instagram']], [sola['instagram'][0]['conectada']])
        self.assertTrue(sola['instagram'][0]['aprueba'])
        SesionWhatsApp.objects.create(nombre='Otra IG', proveedor='instagram', estado='conectado',
                                      usuario=self.dueno, session_id='ig-otra-2')
        grupos = {g['red']: g['cuentas'] for g in funciones_crear_ia.cuentas_por_red(self.dueno)}
        self.assertEqual([c['marcada'] for c in grupos['instagram']], [False, False])
        reabierta = {g['red']: g['cuentas'] for g in funciones_crear_ia.cuentas_por_red(self.dueno, elegidas=[self.sesion.pk])}
        self.assertEqual(sum(c['marcada'] for c in reabierta['instagram']), 1)
        with mock.patch('whatsapp.planificador.cuenta_lista', return_value=None):
            una = {g['red']: g['cuentas'] for g in funciones_crear_ia.cuentas_por_red(self.supervisor)}
        self.assertEqual([c['marcada'] for c in una['instagram']], [True])

    def test_publicar_ahora_aprueba_si_puede_y_si_no_queda_por_aprobar(self):
        from django.utils import timezone
        with mock.patch('whatsapp.planificador_publicar.lanzar_publicacion'):
            respuesta = self.enviar(publicar_ahora='1', programada_para='')
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.get()
        self.assertEqual(pieza.estado, 'programada')
        self.assertLessEqual(pieza.programada_para, timezone.now())
        self.assertEqual(pieza.aprobada_por, self.dueno)
        with mock.patch('whatsapp.planificador.puede_aprobar', return_value=False):
            respuesta = self.enviar(publicar_ahora='1', programada_para='')
        self.assertFalse(respuesta[0]['error'], respuesta)
        pieza = PublicacionProgramada.objects.order_by('-pk').first()
        self.assertEqual(pieza.estado, 'borrador')
        self.assertGreater(pieza.programada_para, timezone.now())

    def test_datos_del_arte_se_validan(self):
        self.assertEqual(crear_con_ia.datos_arte('no es json'), {})
        self.assertEqual(crear_con_ia.datos_arte('[1, 2]'), {})
        self.assertEqual(crear_con_ia.datos_arte(json.dumps({'posicion': 'abajo'})), {})
        arte = crear_con_ia.datos_arte(json.dumps({'titulo_arte': 'UNO DOS TRES CUATRO CINCO SEIS SIETE', 'boton': 'a b c d',
                                                  'posicion': 'diagonal', 'estilo': 'acuarela', 'escena': 'x' * 2000}))
        self.assertEqual(arte['titulo_arte'], 'Uno dos tres cuatro cinco seis')
        self.assertEqual((arte['boton'], arte['posicion'], arte['estilo'], len(arte['escena'])),
                         ('a b c', 'arriba', 'fotografia', crear_con_ia.MAX_ESCENA))

    def test_crear_con_ia_es_otra_pantalla_y_nueva_pieza_es_carga_directa(self):
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for marca in ('data-ci-idea', 'Describe tu post', '¿Qué debe mostrar la imagen?', '¿Dónde irá el texto?',
                      'Generar textos', 'Subir mi foto', 'Subir mi video', 'Ajusta tu arte', '¿Dónde lo vas a publicar?',
                      'Mis posts', 'Me gusta, elegir redes', 'Enviar a publicación', 'Volver a adaptar',
                      'Promo 2×1 este fin de semana', 'Moderna', 'Franja de color', 'Inf. der.', 'data-ci-sonido-arte',
                      'Voz en off y efectos de sonido'):
            self.assertIn(marca, html)
        self.assertRegex(html, r'/static/js/whatsapp/crear_con_ia\.js\?v\d+\.\d+')
        self.assertRegex(html, r'/static/css/whatsapp/crear_con_ia\.css\?v\d+\.\d+')
        for oculto in ('mm-secreta', 'image-01', CLAVE_SECRETA):
            self.assertNotIn(oculto, html)
        modal = self.entrar(self.dueno).get(URL, {'nueva': '1'}).content.decode()
        for fuera in ('Describe tu post', 'data-pc-crear', 'data-pl-ia ', 'planificador_crear.js'):
            self.assertNotIn(fuera, modal)
        self.assertIn(f'href="{CREAR}"', modal)
        self.assertIn('Nueva pieza', modal)

    def test_editar_mi_marca_solo_si_el_rol_abre_esa_pantalla(self):
        cabecera = 'pc-enlace-marca" href="/crm/perfil_empresa/"'
        self.assertNotIn(cabecera, self.entrar(self.dueno).get(URL, {'nueva': '1'}).content.decode())
        self.assertNotIn('href="/crm/perfil_empresa/"', self.entrar(self.dueno).get(CREAR).content.decode())
        GroupModulo.objects.get(group__name='Marketing').modulos.add(
            Modulo.objects.create(url='/crm/perfil_empresa/', nombre='Perfil de empresa'))
        html = self.entrar(self.dueno).get(URL, {'nueva': '1'}).content.decode()
        self.assertEqual(html.count(cabecera), 1)
        self.assertNotIn('/crm/mi-equipo-de-marca/', html)
        crear = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn('href="/crm/perfil_empresa/">Mi marca', crear)
        self.assertIn('href="/crm/perfil_empresa/?material=1#mm-material">Material de la empresa', crear)

    def test_el_arte_arranca_con_la_letra_de_mi_marca(self):
        from whatsapp import funciones_crear_ia
        self.assertEqual(funciones_crear_ia.letra_de_marca(None), 'moderna')
        self.assertEqual(funciones_crear_ia.letra_de_marca({'letra_clave': ''}), 'moderna')
        self.assertEqual(funciones_crear_ia.letra_de_marca({'letra_clave': 'no_existe'}), 'moderna')
        self.perfil.tipografia = 'elegante'
        self.perfil.save()
        crear = self.entrar(self.dueno).get(CREAR).content.decode()
        self.assertIn('id="ci-arte-letra-elegante" value="elegante" data-ci-diseno="letra" checked>', crear)
        self.assertIn('id="ci-arte-letra-moderna" value="moderna" data-ci-diseno="letra">', crear)
        self.assertIn('<option value="elegante" selected>Letra: Elegante</option>', crear)
        self.assertEqual(crear.count('data-ci-diseno="letra" checked'), 1)

    def test_posicion_segun_el_tipo_y_porcentajes_del_estudio(self):
        self.assertEqual(crear_con_ia.posicion_sugerida('abajo', 'publicacion'), 'abajo')
        self.assertEqual(crear_con_ia.posicion_sugerida('abajo', 'historia'), 'arriba')
        self.assertEqual(crear_con_ia.posicion_sugerida('derecha', 'historia'), 'arriba')
        self.assertEqual(crear_con_ia.posicion_sugerida('centro', 'historia'), 'centro')
        self.assertEqual(crear_con_ia.posicion_sugerida('cualquiera', 'historia'), 'arriba')
        self.assertEqual(sum(crear_con_ia.USO_POSICION.values()), 100)
        self.assertEqual(set(crear_con_ia.USO_POSICION), set(crear_con_ia.POSICIONES))
        with mock.patch(MINIMAX, return_value=[jpeg(1080, 1920)]) as minimax:
            self.variantes(tipo='historia', posicion='arriba', variantes='1')
        self.assertIn(crear_con_ia.ZONA_SEGURA_HISTORIA, minimax.call_args.args[1])
        html = self.entrar(self.dueno).get(CREAR).content.decode()
        for marca in ('37%', '5%', 'Montaje con mi producto', 'data-ci-historia="arriba centro izquierda sin_texto"',
                      'value="montaje" disabled'):
            self.assertIn(marca, html)


@override_settings(MEDIA_ROOT=MEDIOS)
class GenerarConIARutaPropiaTest(Pantallas):
    """Generar con IA tiene su ruta y su módulo (2026-12-10): el del Planificador ya no la abre y la ruta vieja redirige."""

    def setUp(self):
        super().setUp()
        self.rol = GroupModulo.objects.get(group__name='Marketing')
        self.rol.modulos.add(Modulo.objects.create(url='/publicaciones/planificador/', nombre='Planificador'))

    def test_sin_su_modulo_no_entra_y_con_el_si(self):
        sin = self.entrar(self.dueno).get(CREAR)
        self.assertNotIn('id="ci"', sin.content.decode())
        self.rol.modulos.add(Modulo.objects.create(url=CREAR, nombre='Generar con IA'))
        con = self.entrar(self.dueno).get(CREAR)
        self.assertEqual(con.status_code, 200)
        html = con.content.decode()
        self.assertIn('id="ci"', html)
        self.assertIn('Generar con IA', html)

    def test_la_ruta_vieja_redirige_con_su_consulta(self):
        vieja = self.entrar(self.dueno).get('/publicaciones/planificador/crear/', {'vista': 'posts', 'filtro': 'borradores'})
        self.assertEqual(vieja.status_code, 302)
        self.assertEqual(vieja['Location'], f'{CREAR}?vista=posts&filtro=borradores')
        simple = self.entrar(self.dueno).get('/publicaciones/planificador/crear/')
        self.assertEqual(simple['Location'], CREAR)
