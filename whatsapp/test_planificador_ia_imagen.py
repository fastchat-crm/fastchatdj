"""Pruebas de "Editar con IA" con imagen en el Planificador: elegir solo texto, solo imagen o texto e imagen, la
imagen con la clave de imágenes de la plataforma y el cliente de MiniMax (siempre simulado: nunca una llamada paga),
la proporción por tipo, los permisos (dueño, supervisor, asesor y otra marca), los topes (del mes, por hora y por
pieza), el aviso sin clave, el consumo registrado para el Consumo del administrador y que nada se guarde hasta "Usar
esta imagen" y "Guardar borrador". SQLite en memoria:

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \\
        /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_ia_imagen
"""
import io
import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.http import QueryDict  # noqa: E402
from django.test import override_settings  # noqa: E402
from django.utils.datastructures import MultiValueDict  # noqa: E402

from crm.models import ApiKeyIA, ConsumoTokenIA, TopeConsumoIA  # noqa: E402
from crm.test_equipos_marca import Pantallas, setUpModule as _preparar, tearDownModule as _limpiar  # noqa: E402
from seguridad.models import GroupModulo, Modulo  # noqa: E402
from whatsapp import crear_con_ia  # noqa: E402
from whatsapp.models import DestinoPublicacion, PublicacionProgramada  # noqa: E402

URL = '/publicaciones/planificador/'
GENERAL = 'crm.claves_defecto.clave_general_para_contenido'
ELEGIDA = 'crm.claves_defecto.clave_elegida'
LLAMAR = 'crm.equipos_marca_motor._llamar'
MINIMAX = 'agents_ai.generacion_imagen.solicitar_imagenes'
SIN_CLAVE_IMAGEN = 'La plataforma todavía no tiene una clave de IA para imágenes. Avisa al administrador de la plataforma.'
TEXTO = json.dumps({'texto_facebook': 'Pan recién horneado.', 'texto_instagram': 'Pan recién horneado a las 7. Reserva el tuyo.',
                    'hashtags': ['#Pan'], 'llamada_a_la_accion': 'Escríbenos'})
ARTE = json.dumps({'prompt_imagen': 'Panes sobre madera clara con luz de mañana', 'prompt_a_evitar': 'logos',
                   'proporcion': '4:5', 'estilo': 'natural', 'texto_alternativo': 'Panes'})
MEDIOS = tempfile.mkdtemp(prefix='planificador_ia_imagen_')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setUpModule():
    _preparar()


def tearDownModule():
    _limpiar()
    shutil.rmtree(MEDIOS, ignore_errors=True)


def jpeg(ancho=864, alto=1080, color=(180, 120, 60)):
    from PIL import Image
    salida = io.BytesIO()
    Image.new('RGB', (ancho, alto), color).save(salida, 'JPEG')
    return salida.getvalue()


def archivos_en_disco():
    return [os.path.join(r, f) for r, _d, fs in os.walk(MEDIOS) for f in fs]


@override_settings(MEDIA_ROOT=MEDIOS)
class ImagenConIATest(Pantallas):
    def setUp(self):
        super().setUp()
        GroupModulo.objects.get(group__name='Marketing').modulos.add(Modulo.objects.create(url='/publicaciones/', nombre='Publicaciones'))
        self.clave_imagen = ApiKeyIA.objects.create(perfil=None, es_global=True, descripcion='mm-secreta-0000111122223333',
                                                    alias='MiniMax imágenes', proveedor=9, modelo='image-01')
        TopeConsumoIA.objects.create(perfil=self.perfil, periodo='mes', tope_tokens=200000)
        for nombre, valor in ((GENERAL, self.clave_plataforma),):
            parche = mock.patch(nombre, return_value=valor)
            parche.start()
            self.addCleanup(parche.stop)
        self.sin_clave = False
        parche = mock.patch(ELEGIDA, side_effect=lambda funcion: None if self.sin_clave or funcion != 'imagenes' else self.clave_imagen)
        parche.start()
        self.addCleanup(parche.stop)
        shutil.rmtree(MEDIOS, ignore_errors=True)
        os.makedirs(MEDIOS, exist_ok=True)

    def pieza(self, tipo='publicacion'):
        pieza = PublicacionProgramada.objects.create(titulo='El pan de las 7', texto='Pan recién horneado a las 7.', tipo=tipo,
                                                     programada_para=datetime.now() + timedelta(days=2), usuario_creacion=self.dueno)
        DestinoPublicacion.objects.create(publicacion=pieza, sesion=self.sesion, red='instagram')
        return pieza

    def pedir(self, usuario=None, csrf=False, **extra):
        datos = {'action': 'ia_imagen', 'modo': 'imagen', 'mensaje': 'Una foto con más luz', 'historial': '[]',
                 'texto_actual': 'Pan recién horneado a las 7.', 'tipo': 'publicacion', **extra}
        return self.entrar(usuario or self.dueno, csrf=csrf).post(URL, datos)

    def test_solo_imagen_genera_con_la_clave_de_imagenes_y_registra_el_consumo_sin_guardar_nada(self):
        pieza = self.pieza()
        with mock.patch(LLAMAR, return_value=(ARTE, 10, 10)) as llamar, mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
            respuesta = self.pedir(pieza=pieza.pk)
        datos = respuesta.json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(datos['texto'], '')
        self.assertEqual(datos['imagen']['proporcion'], 'vertical 4:5')
        self.assertTrue(datos['imagen']['url'].startswith(f'{URL}?ia_imagen='))
        self.assertEqual(llamar.call_count, 1)
        clave, prompt, proporcion, cantidad = minimax.call_args.args
        self.assertEqual((clave.pk, proporcion, cantidad), (self.clave_imagen.pk, '4:5', 1))
        self.assertIn('Panes sobre madera clara', prompt)
        self.assertIn('Café Aurora', prompt)
        consumo = ConsumoTokenIA.objects.get(origen='contenido_imagen')
        self.assertEqual((consumo.origen, consumo.perfil_id, consumo.apikey_id), ('contenido_imagen', self.perfil.pk, self.clave_imagen.pk))
        cuerpo = respuesta.content.decode()
        for oculto in ('image-01', 'MiniMax', 'mm-secreta', 'tokens', 'costo'):
            self.assertNotIn(oculto, cuerpo)
        pieza.refresh_from_db()
        self.assertFalse(pieza.imagen)
        self.assertEqual(archivos_en_disco(), [])

    def test_texto_e_imagen_propone_las_dos_cosas(self):
        with mock.patch(LLAMAR, side_effect=[(TEXTO, 10, 10), (ARTE, 10, 10)]), mock.patch(MINIMAX, return_value=[jpeg()]):
            datos = self.pedir(modo='ambos').json()
        self.assertFalse(datos['error'], datos)
        self.assertEqual(datos['texto'], 'Pan recién horneado a las 7. Reserva el tuyo.\n\n#Pan')
        self.assertEqual(datos['idea_imagen'], 'Panes sobre madera clara con luz de mañana')
        self.assertIn('token', datos['imagen'])

    def test_proporcion_por_tipo(self):
        for tipo, esperada in (('historia', '9:16'), ('reel', '9:16'), ('publicacion', '4:5'), ('carrusel', '4:5')):
            with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
                self.assertFalse(self.pedir(tipo=tipo).json()['error'])
            self.assertEqual(minimax.call_args.args[2], esperada, tipo)
        self.assertEqual(crear_con_ia.proporcion_para('desconocido'), '4:5')

    def test_el_supervisor_puede_y_el_asesor_no(self):
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
            self.assertFalse(self.pedir(self.supervisor).json()['error'])
            asesor = self.pedir(self.asesor).json()
        self.assertTrue(asesor['error'])
        self.assertEqual(asesor['message'], crear_con_ia.TEXTO_SOLO_QUIEN_APRUEBA)
        self.assertEqual(minimax.call_count, 1)

    def test_la_imagen_solo_la_ve_quien_la_genero(self):
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            url = self.pedir().json()['imagen']['url']
        propia = self.entrar(self.dueno).get(url)
        self.assertEqual(propia.status_code, 200)
        self.assertEqual(propia['Content-Type'], 'image/jpeg')
        self.assertEqual(propia['Cache-Control'], 'private, no-store')
        for otro in (self.supervisor, self.asesor, self.ajeno):
            self.assertEqual(self.entrar(otro).get(url).status_code, 404, otro.username)
        self.assertEqual(self.entrar(self.dueno).get(URL, {'ia_imagen': 'otro-token'}).status_code, 404)

    def test_sin_clave_de_imagenes_un_aviso_simple_y_ninguna_llamada(self):
        self.sin_clave = True
        with mock.patch(LLAMAR) as llamar, mock.patch(MINIMAX) as minimax:
            datos = self.pedir().json()
        self.assertEqual(datos['message'], SIN_CLAVE_IMAGEN)
        llamar.assert_not_called()
        minimax.assert_not_called()
        html = self.entrar(self.dueno).get(URL, {'editar': self.pieza().pk}).content.decode()
        self.assertIn(f'data-pl-ia-sin-imagen="{SIN_CLAVE_IMAGEN}"', html)
        self.assertRegex(html, r'id="pl-ia-modo-imagen" value="imagen" data-pl-ia-modo disabled>')
        self.assertRegex(html, r'id="pl-ia-modo-ambos" value="ambos" data-pl-ia-modo disabled>')
        self.assertIn(f'data-pl-ia-bloqueo="imagen"><i class="fa fa-circle-info me-2" aria-hidden="true"></i>{SIN_CLAVE_IMAGEN}', html)
        self.assertNotIn('MiniMax', html)

    def test_sin_tope_propio_aplica_el_tope_por_defecto(self):
        """Regla nueva (2026-12-07): sin tope propio ya no se bloquea; al llegar al tope por defecto, el aviso dice cuándo
        se reinicia."""
        from crm import claves_defecto
        claves_defecto.fijar_corte()
        TopeConsumoIA.objects.filter(perfil=self.perfil).update(activo=False)
        claves_defecto.guardar('tope', '1000')
        ConsumoTokenIA.objects.create(apikey=self.clave_imagen, perfil=self.perfil, tokens_total=5000, origen='contenido_imagen')
        with mock.patch(MINIMAX) as minimax:
            self.assertRegex(self.pedir().json()['message'], r'^Tu cuenta llegó a su límite de uso de IA de este mes\. '
                                                             r'Se reinicia ')
        minimax.assert_not_called()

    def test_tope_del_mes_alcanzado(self):
        ConsumoTokenIA.objects.create(apikey=self.clave_imagen, perfil=self.perfil, tokens_total=300000, tokens_salida=300000,
                                      origen='contenido_imagen')
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX) as minimax:
            datos = self.pedir().json()
        self.assertTrue(datos['error'])
        self.assertRegex(datos['message'], r'^Tu cuenta llegó a su límite de uso de IA de este mes\. Se reinicia ')
        minimax.assert_not_called()
        self.assertEqual(ConsumoTokenIA.objects.count(), 1)

    def test_turnos_por_hora_y_por_pieza(self):
        diez = json.dumps([{'rol': 'yo', 'texto': 'a'}, {'rol': 'ia', 'texto': 'b'}] * crear_con_ia.MAX_TURNOS_PIEZA)
        with mock.patch(LLAMAR) as llamar, mock.patch(MINIMAX) as minimax:
            self.assertEqual(self.pedir(historial=diez).json()['message'], crear_con_ia.TEXTO_MUCHOS_TURNOS)
            with mock.patch('whatsapp.crear_con_ia._contar_hora', return_value=crear_con_ia.MAX_TURNOS_HORA + 1):
                self.assertEqual(self.pedir().json()['message'], crear_con_ia.TEXTO_MUCHOS_POR_HORA)
        llamar.assert_not_called()
        minimax.assert_not_called()

    def test_las_vueltas_por_pieza_se_cuentan_en_el_servidor_aunque_el_historial_llegue_vacio(self):
        pieza = self.pieza()
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]) as minimax:
            for _vuelta in range(crear_con_ia.MAX_TURNOS_PIEZA):
                self.assertFalse(self.pedir(pieza=pieza.pk, historial='[]').json()['error'])
            corte = self.pedir(pieza=pieza.pk, historial='[]').json()
            otra = self.pedir(pieza=self.pieza().pk, historial='[]').json()
        self.assertEqual(corte['message'], crear_con_ia.TEXTO_MUCHOS_TURNOS)
        self.assertFalse(otra['error'])
        self.assertEqual(minimax.call_count, crear_con_ia.MAX_TURNOS_PIEZA + 1)

    def test_con_el_candado_de_la_marca_tomado_no_llama_al_proveedor(self):
        from whatsapp import estado_compartido
        candado = f'crear_ia:generando:{self.perfil.pk}'
        estado_compartido.add(candado, 1, ttl=60)
        with mock.patch(LLAMAR) as llamar, mock.patch(MINIMAX) as minimax:
            datos = self.pedir().json()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_GENERANDO)
        llamar.assert_not_called()
        minimax.assert_not_called()
        estado_compartido.delete(candado)
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            self.assertFalse(self.pedir().json()['error'])
        self.assertIsNone(estado_compartido.get(candado))
        from agents_ai.generacion_imagen import ErrorImagen
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, side_effect=ErrorImagen('conexion')):
            self.assertTrue(self.pedir().json()['error'])
        self.assertIsNone(estado_compartido.get(candado))

    def test_el_candado_es_de_quien_lo_toma_y_dura_lo_que_una_generacion_larga(self):
        from whatsapp import estado_compartido
        candado = f'crear_ia:generando:{self.perfil.pk}'
        self.assertGreaterEqual(crear_con_ia.TTL_CANDADO, 600)
        visto = []

        def otro_proceso_lo_toma(*_args):
            visto.append(estado_compartido.get(candado))
            estado_compartido.set(candado, 'de-otro-proceso', ttl=60)
            return [jpeg()]

        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, side_effect=otro_proceso_lo_toma), \
                mock.patch('whatsapp.estado_compartido.add', wraps=estado_compartido.add) as tomar:
            self.assertFalse(self.pedir().json()['error'])
        self.assertEqual(tomar.call_args.kwargs['ttl'], crear_con_ia.TTL_CANDADO)
        self.assertIsInstance(visto[0], str)
        self.assertGreaterEqual(len(visto[0]), 16)
        self.assertEqual(estado_compartido.get(candado), 'de-otro-proceso')
        estado_compartido.delete(candado)

    def test_la_vuelta_se_devuelve_si_no_hubo_imagen(self):
        from agents_ai.generacion_imagen import ErrorImagen
        from whatsapp import estado_compartido
        pieza = self.pieza()
        vueltas = f'crear_ia:imagen_pieza:{self.perfil.pk}:{pieza.pk}'
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, side_effect=ErrorImagen('conexion')):
            for _vez in range(crear_con_ia.MAX_TURNOS_PIEZA + 2):
                self.assertEqual(self.pedir(pieza=pieza.pk).json()['message'], crear_con_ia.TEXTO_FALLO_IMAGEN)
        self.assertEqual(estado_compartido.get(vueltas), 0)
        with mock.patch('whatsapp.crear_con_ia._contar_hora', return_value=crear_con_ia.MAX_TURNOS_HORA + 1), \
                mock.patch(LLAMAR) as llamar, mock.patch(MINIMAX) as minimax:
            for modo in ('imagen', 'ambos'):
                self.assertEqual(self.pedir(pieza=pieza.pk, modo=modo).json()['message'], crear_con_ia.TEXTO_MUCHOS_POR_HORA, modo)
        llamar.assert_not_called()
        minimax.assert_not_called()
        self.assertEqual(estado_compartido.get(vueltas), 0)
        with mock.patch('agents_ai.generacion_imagen._clave_con_cupo', return_value=None), \
                mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX) as minimax:
            self.assertEqual(self.pedir(pieza=pieza.pk).json()['message'], crear_con_ia.TEXTO_TOPE_IMAGEN)
        minimax.assert_not_called()
        self.assertEqual(estado_compartido.get(vueltas), 0)
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            self.assertFalse(self.pedir(pieza=pieza.pk).json()['error'])
        self.assertEqual(estado_compartido.get(vueltas), 1)

    def test_la_imagen_espera_sin_recomprimir(self):
        original = jpeg()
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[original]):
            url = self.pedir().json()['imagen']['url']
        self.assertEqual(self.entrar(self.dueno).get(url).content, original)

    def test_un_fallo_del_proveedor_no_muestra_detalles(self):
        from agents_ai.generacion_imagen import ErrorImagen
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, side_effect=ErrorImagen('saldo', 1008)):
            datos = self.pedir().json()
        self.assertEqual(datos['message'], crear_con_ia.TEXTO_FALLO_IMAGEN)
        self.assertFalse(ConsumoTokenIA.objects.filter(origen='contenido_imagen').exists())

    def test_exige_csrf(self):
        with mock.patch(MINIMAX) as minimax:
            self.assertEqual(self.pedir(csrf=True).status_code, 403)
        minimax.assert_not_called()

    def guardar(self, pieza, token, usuario=None, **extra):
        datos = {'action': 'guardar', 'pieza': pieza.pk, 'titulo': pieza.titulo, 'texto': pieza.texto, 'tipo': pieza.tipo,
                 'cuentas': [self.sesion.pk], 'imagen_ia': token,
                 'programada_para': (datetime.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'), **extra}
        return self.entrar(usuario or self.dueno).post(URL, datos)

    def test_lo_hecho_con_ia_queda_marcado_y_no_se_desmarca(self):
        from django.core.files.base import ContentFile
        a_mano, con_texto, con_imagen = self.pieza(), self.pieza(), self.pieza()
        for pieza in (a_mano, con_texto):
            pieza.imagen.save('imagen.jpg', ContentFile(jpeg()))
        self.assertEqual(self.guardar(a_mano, '').status_code, 302)
        self.assertEqual(self.guardar(con_texto, '', texto_ia='1').status_code, 302)
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.pedir(pieza=con_imagen.pk).json()['imagen']['token']
        self.assertEqual(self.guardar(con_imagen, token).status_code, 302)
        for pieza, esperado in ((a_mano, False), (con_texto, True), (con_imagen, True)):
            pieza.refresh_from_db()
            self.assertIs(pieza.generado_con_ia, esperado)
        self.assertEqual(self.guardar(con_texto, '').status_code, 302)
        con_texto.refresh_from_db()
        self.assertIs(con_texto.generado_con_ia, True)

    def test_nada_se_guarda_hasta_usarla_y_guardar_el_borrador(self):
        pieza = self.pieza()
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.pedir(pieza=pieza.pk).json()['imagen']['token']
        pieza.refresh_from_db()
        self.assertFalse(pieza.imagen)
        self.assertEqual(archivos_en_disco(), [])
        vencida = self.guardar(pieza, 'token-que-no-existe')
        self.assertEqual(vencida.status_code, 200)
        self.assertIn(crear_con_ia.TEXTO_IMAGEN_VENCIDA, vencida.content.decode())
        pieza.refresh_from_db()
        self.assertFalse(pieza.imagen)
        respuesta = self.guardar(pieza, token)
        self.assertEqual(respuesta.status_code, 302)
        pieza.refresh_from_db()
        self.assertRegex(pieza.imagen.name, r'^planificador/u%d/\d{4}/\d{2}/[0-9a-f]{32}\.jpg$' % self.dueno.pk)
        self.assertEqual(len(archivos_en_disco()), 1)
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.dueno, token))
        self.assertEqual(self.entrar(self.dueno).get(URL, {'ia_imagen': token}).status_code, 404)

    def test_otro_usuario_no_puede_guardar_la_imagen_de_otro(self):
        pieza = self.pieza()
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            token = self.pedir(pieza=pieza.pk).json()['imagen']['token']
        respuesta = self.guardar(pieza, token, self.supervisor)
        self.assertIn(crear_con_ia.TEXTO_IMAGEN_VENCIDA, respuesta.content.decode())
        pieza.refresh_from_db()
        self.assertFalse(pieza.imagen)
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, token))

    def test_una_generacion_nueva_reemplaza_la_anterior(self):
        with mock.patch(LLAMAR, return_value=(ARTE, 1, 1)), mock.patch(MINIMAX, return_value=[jpeg()]):
            primera = self.pedir().json()['imagen']['token']
            segunda = self.pedir().json()['imagen']['token']
        self.assertIsNone(crear_con_ia.imagen_pendiente(self.dueno, primera))
        self.assertIsNotNone(crear_con_ia.imagen_pendiente(self.dueno, segunda))
        self.assertEqual(archivos_en_disco(), [])

    def test_en_carrusel_reemplaza_la_portada(self):
        datos = QueryDict('tipo=carrusel&orden_medios=m4,m5,n0', mutable=True)
        archivos = MultiValueDict({'imagenes': ['subida']})
        nuevos_datos, nuevos_archivos = crear_con_ia.con_imagen(datos, archivos, jpeg())
        self.assertEqual(nuevos_datos['orden_medios'], 'n1,m5,n0')
        self.assertEqual(len(nuevos_archivos.getlist('imagenes')), 2)
        self.assertEqual(archivos.getlist('imagenes'), ['subida'])
        self.assertEqual(datos['orden_medios'], 'm4,m5,n0')
        sencilla, subida = crear_con_ia.con_imagen(QueryDict('tipo=historia'), MultiValueDict(), jpeg())
        self.assertEqual(subida['imagen'].name, 'imagen_ia.jpg')

    def test_el_formulario_ofrece_elegir_y_avisa_antes_de_generar(self):
        html = self.entrar(self.dueno).get(URL, {'editar': self.pieza().pk, 'ia': '1'}).content.decode()
        for marca in ('value="texto" data-pl-ia-modo checked', 'Solo texto', 'Solo imagen', 'Texto e imagen',
                      crear_con_ia.TEXTO_PASARA_IMAGEN, 'data-pl-ia-generar', 'Usar esta imagen', 'data-pl-ia-token',
                      'data-fancybox="pl-ia-comparar" data-type="image"'):
            self.assertIn(marca, html, marca)
        self.assertNotIn('data-pl-ia-sin-imagen', html)
        self.assertNotIn('Solo imagen', self.entrar(self.asesor).get(URL, {'nueva': '1'}).content.decode())

    def test_aviso_con_el_tope_correcto_y_documentacion(self):
        self.assertEqual(crear_con_ia.TEXTO_PASARA_IMAGEN, 'Se generará 1 imagen con IA; cuenta para el tope de IA del mes.')
        with open(os.path.join(RAIZ, '.ai/docs/planificador_contenido.md'), encoding='utf-8') as archivo:
            doc = archivo.read()
        for marca in ('Imagen con IA (30-nov-2026)', 'action=ia_imagen', 'proporcion_para', 'imagen_ia', 'contenido_imagen',
                      'tope de IA del mes'):
            self.assertIn(marca, doc, marca)

    def test_plantillas_estilos_y_js(self):
        from django.core.checks import run_checks
        self.assertEqual([m for m in run_checks() if m.is_serious()], [])
        rutas = ['templates/whatsapp/planificador/_form.html', 'templates/whatsapp/planificador/planificador.html',
                 'static/css/whatsapp/planificador_ia.css', 'static/js/whatsapp/planificador.js']
        for ruta in rutas:
            with open(os.path.join(RAIZ, ruta), encoding='utf-8') as archivo:
                texto = archivo.read()
            for prohibido in ('btn-outline', '<style', '{#', '<!--', '/*', '00cdff', 'bg-info', 'btn-info', '--bs-primary',
                              '{% static', 'innerHTML', 'sesión'):
                self.assertNotIn(prohibido, texto, f'{prohibido} en {ruta}')
            self.assertIsNone(re.search(r'(^|\s)//', texto), ruta)
            self.assertIsNone(re.search(r'\b(vos|podés|tenés|elegí|subí|usá|generá)\b', texto), ruta)
        with open(os.path.join(RAIZ, rutas[1]), encoding='utf-8') as archivo:
            plantilla = archivo.read()
        self.assertRegex(plantilla, r'/static/css/whatsapp/planificador_ia\.css\?v\d+\.\d+')
        self.assertRegex(plantilla, r'/static/js/whatsapp/planificador\.js\?v\d+\.\d+')
        with open(os.path.join(RAIZ, rutas[3]), encoding='utf-8') as archivo:
            js = archivo.read()
        self.assertIn("Fancybox.bind('#pl-modal-pieza [data-fancybox^=\"pl-ia-\"]', opciones(editor))", js)
        self.assertLess(js.index('window.confirm('), js.index('titulo.value = propuesta.titulo'))
