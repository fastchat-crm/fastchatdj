"""Documentación (/seguridad/documentacion/): documentos vivos del repo y pestaña «Tareas programadas (cron)».
El crontab, git y los logs se simulan: nunca se lee el crontab real. Base en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_documentacion
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.ajustes_prueba_memoria')
django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, TestCase  # noqa: E402

from seguridad import funciones_documentacion as docs  # noqa: E402
from seguridad import funciones_tareas_programadas as cron  # noqa: E402
from whatsapp import estado_compartido  # noqa: E402
from whatsapp.test_cuentas_oauth import EstadoEnMemoria, base_en_memoria  # noqa: E402

CRONTAB = """# Renovar certificados
0 3 * * 0 certbot renew --quiet
MAILTO=root

# Campanas: cada 1 minuto
* * * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-ejecutar_campanas.lock /home/fastchat/fastchatdj/venv/bin/python cron_jobs/ejecutar_campanas.py >> /var/log/fastchat_crons.log 2>&1
30 4 * * * cd /home/fastchat/fastchatdj && venv/bin/python cron_jobs/recolectar_metricas.py --organico >> /var/log/fastchat_crons.log 2>&1
*/5 * * * * /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/script_borrado.py
0 2 * * * API_TOKEN=EAAGabc123XYZ /home/otro/correr.sh --password s3creta
"""
README = """| Script | En una frase | Si NO lo conectas | Frecuencia |
|---|---|---|---|
| `ejecutar_campanas.py` | Envía las campañas de `/whatsapp/campanas/` | Quedan en **programada** | Cada 1 min |
| `enviar_correo_prueba.py` | Diagnóstico manual del SMTP | — | Manual |
| `reanudar_flujos.py` | Sigue el flujo | Se queda parado | Servicio |

```
* * * * *    cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/ejecutar_campanas.py
*/5 * * * *  cd /ruta/fastchatdj && /ruta/venv/bin/python cron_jobs/ejecutar_secuencias.py
```
"""
LOG = [
    '[2026-12-10 04:30:22,308] WARNING whatsapp.colector_metricas Instagram no entregó métricas',
    'Traceback (most recent call last):',
    '  File "/home/fastchat/fastchatdj/cron_jobs/ejecutar_campanas.py", line 362, in main',
    '    run()',
    'ValueError: token=abcSecreto123',
    '[2026-12-10 05:00:00,000] WARNING otra.cosa nada que ver',
]


def respuesta(codigo=0, salida='', error=''):
    return SimpleNamespace(returncode=codigo, stdout=salida, stderr=error)


class HorarioTest(unittest.TestCase):
    def test_horarios_en_palabras(self):
        casos = {
            '* * * * *': 'cada minuto',
            '*/5 * * * *': 'cada 5 minutos',
            '10 6 * * *': 'cada día a las 06:10',
            '0 3 * * 0': 'cada domingo a las 03:00',
            '0 3 * * 7': 'cada domingo a las 03:00',
            '0 * * * *': 'cada hora en punto',
            '15 * * * *': 'cada hora, a los 15 minutos',
            '30 4 * * 1-5': 'de lunes a viernes a las 04:30',
            '0 2 * * 1,3': 'los lunes y miércoles a las 02:00',
            '0 9 1 * *': 'el día 1 de cada mes a las 09:00',
            '0 3,15 * * *': 'cada día a las 03:00 y 15:00',
            '*/10 8-18 * * *': 'cada 10 minutos, entre las 08:00 y las 18:59',
            '0 */2 * * *': 'cada 2 horas, en punto',
            '0 3 * 1 *': 'cada día en enero a las 03:00',
            '0 6 * * mon-fri': 'de lunes a viernes a las 06:00',
            '@reboot': 'al encender el servidor',
            '@daily': 'cada día a las 00:00',
        }
        for expresion, esperado in casos.items():
            with self.subTest(expresion=expresion):
                self.assertEqual(cron.humanizar(expresion), esperado)

    def test_expresion_que_no_se_entiende_se_muestra_tal_cual(self):
        self.assertEqual(cron.humanizar('99 * * * *'), 'expresión cron «99 * * * *»')
        self.assertEqual(cron.humanizar('nada'), 'expresión cron «nada»')


class EnmascararTest(unittest.TestCase):
    def test_oculta_lo_que_parece_secreto(self):
        texto = cron.enmascarar('API_TOKEN=abc123 curl -H "Authorization: Bearer EAAGzzzzzzzzzzzzzzzzzzzzzzzz" '
                                'https://yo:clave@db.local/x --password s3cr3t --token=xyz '
                                'aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY2 sk-abcdefghijklmnopqrstu')
        for secreto in ('abc123', 'EAAGzzzz', ':clave@', 's3cr3t', 'xyz', 'aB3dE5fG7hJ9', 'sk-abcdef'):
            self.assertNotIn(secreto, texto)
        self.assertIn('API_TOKEN=••••••', texto)
        self.assertIn('https://yo:••••••@db.local/x', texto)

    def test_no_toca_rutas_ni_nombres_de_candado(self):
        comando = ('cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-enviar_mensajes_programados.lock '
                   'venv/bin/python cron_jobs/enviar_mensajes_programados.py >> /var/log/fastchat_crons.log 2>&1')
        self.assertEqual(cron.enmascarar(comando), comando)


class CrontabTest(unittest.TestCase):
    def test_leer_crontab_con_subprocess_simulado(self):
        ejecutar = mock.Mock(return_value=respuesta(0, CRONTAB))
        self.assertEqual(cron.leer_crontab(ejecutar), (CRONTAB, None))
        self.assertEqual(ejecutar.call_args.args[0], ['crontab', '-l'])
        self.assertEqual(ejecutar.call_args.kwargs['timeout'], 5)

    def test_leer_crontab_cuando_no_se_puede(self):
        self.assertEqual(cron.leer_crontab(mock.Mock(return_value=respuesta(1, '', 'no crontab for www'))), ('', None))
        texto, motivo = cron.leer_crontab(mock.Mock(return_value=respuesta(1, '', 'permission denied')))
        self.assertIsNone(texto)
        self.assertIn('no puede leer', motivo)
        texto, motivo = cron.leer_crontab(mock.Mock(side_effect=FileNotFoundError()))
        self.assertIsNone(texto)
        texto, motivo = cron.leer_crontab(mock.Mock(side_effect=subprocess.TimeoutExpired('crontab', 5)))
        self.assertIn('a tiempo', motivo)

    def test_parsear_salta_variables_y_guarda_el_comentario(self):
        entradas = cron.parsear_crontab(CRONTAB)
        self.assertEqual(len(entradas), 5)
        self.assertEqual(entradas[0]['comentario'], 'Renovar certificados')
        self.assertEqual(entradas[1]['comentario'], 'Campanas: cada 1 minuto')
        self.assertEqual(entradas[1]['expresion'], '* * * * *')

    def test_detalles_del_comando(self):
        detalles = cron.detalles_comando(cron.parsear_crontab(CRONTAB)[1]['comando'])
        self.assertEqual(detalles['script'], 'ejecutar_campanas.py')
        self.assertEqual(detalles['lock'], '/run/lock/fastchat-ejecutar_campanas.lock')
        self.assertEqual(detalles['log'], '/var/log/fastchat_crons.log')
        self.assertEqual(cron.detalles_comando(cron.parsear_crontab(CRONTAB)[2]['comando'])['argumentos'],
                         '--organico')

    def test_sin_programar_faltantes_y_otras(self):
        scripts = ['ejecutar_campanas.py', 'recolectar_metricas.py', 'enviar_correo_prueba.py', 'reanudar_flujos.py']
        systemd = [{'unidad': 'reanudar_flujos.service', 'script': 'reanudar_flujos.py', 'horario': 'servicio',
                    'comando': 'x'}]
        datos = cron.armar_tareas(CRONTAB, scripts, README, systemd, leer_log=lambda ruta: LOG)
        self.assertEqual([t['script'] for t in datos['tareas']],
                         ['ejecutar_campanas.py', 'recolectar_metricas.py', 'script_borrado.py'])
        self.assertEqual([t['script'] for t in datos['faltantes']], ['script_borrado.py'])
        self.assertEqual([s['script'] for s in datos['sin_programar']], ['enviar_correo_prueba.py'])
        self.assertEqual(datos['sin_programar'][0]['frecuencia'], 'Manual')
        self.assertEqual(len(datos['otras']), 2)
        self.assertNotIn('EAAGabc123XYZ', datos['otras'][1]['comando'])
        self.assertNotIn('s3creta', datos['otras'][1]['comando'])
        campanas = datos['tareas'][0]
        self.assertEqual(campanas['horario'], 'cada minuto')
        self.assertEqual(campanas['descripcion'], 'Envía las campañas de /whatsapp/campanas/')
        self.assertEqual(campanas['ancla'], 'ejecutar-campanas-py')
        self.assertTrue(campanas['existe'])
        self.assertEqual(len(campanas['lineas']), 1)
        self.assertIn('ejecutar_campanas.py, línea 362', campanas['lineas'][0]['texto'])
        self.assertNotIn('abcSecreto123', campanas['lineas'][0]['texto'])
        self.assertEqual(campanas['ultima']['fecha'], '2026-12-10 04:30:22')
        self.assertTrue(campanas['ultima']['aprox'])

    def test_log_ilegible(self):
        datos = cron.armar_tareas(CRONTAB, ['ejecutar_campanas.py'], README, [], leer_log=lambda ruta: None)
        self.assertIs(datos['tareas'][0]['log_legible'], False)
        self.assertEqual(datos['tareas'][0]['lineas'], [])

    def test_respaldo_documentado_si_no_se_lee_el_crontab(self):
        cache.delete(cron.CLAVE_CACHE)
        with mock.patch.object(cron, 'leer_cola_log', return_value=[]), \
                mock.patch.object(cron, 'unidades_systemd', return_value=[]):
            datos = cron.tareas_programadas(ejecutar=mock.Mock(return_value=respuesta(1, '', 'denegado')),
                                            usar_cache=False)
        self.assertEqual(datos['origen'], 'documentado')
        self.assertIn('no puede leer', datos['motivo'])
        self.assertTrue(any(t['script'] == 'ejecutar_campanas.py' for t in datos['tareas']))

    def test_cache_de_60_segundos(self):
        cache.delete(cron.CLAVE_CACHE)
        ejecutar = mock.Mock(return_value=respuesta(0, CRONTAB))
        with mock.patch.object(cron, 'leer_cola_log', return_value=[]), \
                mock.patch.object(cron, 'unidades_systemd', return_value=[]), \
                mock.patch.object(cron.cache, 'set', wraps=cron.cache.set) as guardar:
            cron.tareas_programadas(ejecutar=ejecutar)
            cron.tareas_programadas(ejecutar=ejecutar)
        self.assertEqual(ejecutar.call_count, 1)
        self.assertEqual(guardar.call_args.args[2], 60)
        cache.delete(cron.CLAVE_CACHE)

    def test_lineas_documentadas_del_readme(self):
        lineas = cron.lineas_documentadas(README).splitlines()
        self.assertEqual(len(lineas), 2)
        self.assertIn('ejecutar_secuencias.py', lineas[1])

    def test_unidades_systemd(self):
        with tempfile.TemporaryDirectory() as carpeta:
            Path(carpeta, 'despedida.service').write_text(
                '[Service]\nExecStart=/venv/bin/python /repo/cron_jobs/enviar_mensaje_despedida.py\n')
            Path(carpeta, 'despedida.timer').write_text('[Timer]\nOnUnitActiveSec=10min\n')
            Path(carpeta, 'flujos.service').write_text('[Service]\nExecStart=/venv/bin/python /repo/cron_jobs/reanudar_flujos.py\n')
            Path(carpeta, 'web.service').write_text('[Service]\nExecStart=/venv/bin/gunicorn app\n')
            unidades = cron.unidades_systemd([carpeta])
        self.assertEqual([(u['script'], u['horario']) for u in unidades], [
            ('enviar_mensaje_despedida.py', 'cada 10 minutos (temporizador de systemd)'),
            ('reanudar_flujos.py', 'servicio continuo (systemd)')])

    def test_claves_de_log_solo_con_modulos_propios(self):
        with tempfile.TemporaryDirectory() as carpeta:
            Path(carpeta, 'a.py').write_text("PROCESO = 'Proceso A'\nfrom whatsapp.solo_a import x\n"
                                              "from whatsapp.services import y\nfrom datetime import datetime\n"
                                              "from core.funciones import logCron\n")
            Path(carpeta, 'b.py').write_text("from whatsapp.services import y\nfrom whatsapp import solo_b\n")
            claves = cron.claves_de_log(['a.py', 'b.py'], carpeta, apps={'whatsapp', 'core'})
        self.assertEqual(claves['a.py'], ['a', 'Proceso A', ' whatsapp.solo_a '])
        self.assertEqual(claves['b.py'], ['b', ' whatsapp.solo_b '])


class DocumentosTest(unittest.TestCase):
    def test_markdown_escapa_html_y_quita_enlaces_peligrosos(self):
        html, _ = docs.dibujar('<script>alert(1)</script>\n\n[x](javascript:alert(1)) <img src=x onerror=1>',
                               '.ai/docs/prueba.md')
        self.assertNotIn('<script', html)
        self.assertNotIn('<img', html)
        self.assertNotIn('href="javascript', html)
        self.assertIn('&lt;script&gt;', html)

    def test_enlaces_a_otro_md_quedan_dentro_de_la_pantalla(self):
        html, _ = docs.dibujar('[a](conversaciones.md#Algo) [b](../../whatsapp/views.py) [c](https://meta.com)',
                               '.ai/docs/prueba.md')
        self.assertIn('href="/seguridad/documentacion/?pagina=doc-conversaciones#algo"', html)
        self.assertIn('<a rel="noopener noreferrer nofollow">b</a>', html)
        self.assertIn('href="https://meta.com"', html)

    def test_titulos_con_id_indice_y_tablas(self):
        html, indice = docs.dibujar('# Título\n\n## Uso y costos\n\n### Detalle\n\n## Uso y costos\n\n'
                                    '| a | b |\n|---|---|\n| 1 | 2 |\n')
        self.assertNotIn('<h1', html)
        self.assertEqual([e['id'] for e in indice], ['uso-y-costos', 'detalle', 'uso-y-costos-2'])
        self.assertIn('<div class="table-responsive docs-md-tabla"><table class="table table-sm">', html)

    def test_catalogo_lee_los_documentos_vivos(self):
        fichas = docs.catalogo()
        por_slug = {f['slug']: f for f in fichas}
        self.assertEqual(fichas[0]['slug'], 'funcionalidades')
        self.assertIn('cron_jobs-readme', por_slug)
        self.assertEqual(por_slug['cron_jobs-readme']['grupo'], docs.GRUPO_MODULOS)
        self.assertEqual(por_slug['estudio_gohighlevel']['grupo'], docs.GRUPO_ESTUDIOS)

    def test_novedades_de_hoy_en_el_mapa(self):
        docs.catalogo()
        novedades = docs.seccion_markdown(docs._memoria['textos']['funcionalidades'], 'Novedades')
        for tema in ('Generar con IA', 'Carrusel', 'Reel', 'Pauta (opcional)', 'Ampliar', 'Mis posts', 'borradores',
                     'solo los ve el superusuario', 'Uso y costos', 'costo real', 'rango de fechas', 'Hoy en vivo',
                     'por uso', 'trazas', 'Respuestas automáticas por publicación', 'Acuses de lectura',
                     'Árbol de URLs', 'Árbol de grupos', 'Tarifas Meta automáticas', 'trámites de Meta'):
            with self.subTest(tema=tema):
                self.assertIn(tema, novedades)

    def test_buscar_sin_tildes_ni_mayusculas(self):
        resultados = docs.buscar('TARIFAS meta')
        self.assertTrue(resultados)
        self.assertTrue(any(marcado for f in resultados[0]['fragmentos'] for _t, marcado in f))
        self.assertEqual(docs.buscar('a'), [])

    def test_cambios_de_git_simulados_y_enmascarados(self):
        salida = 'abc1234\x1f2026-12-10\x1fTarifas con token=SECRETO1\ndef5678\x1f2026-12-09\x1fOtra cosa\n'
        datos = docs.cambios_recientes(ejecutar=mock.Mock(return_value=respuesta(0, salida)), usar_cache=False)
        self.assertEqual(datos['total'], 2)
        self.assertEqual(datos['dias'][0]['fecha'], '2026-12-10')
        self.assertNotIn('SECRETO1', datos['dias'][0]['cambios'][0]['texto'])
        fallo = docs.cambios_recientes(ejecutar=mock.Mock(return_value=respuesta(128)), usar_cache=False)
        self.assertTrue(fallo['motivo'])


class VistaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from django.contrib.auth.models import Group
        from seguridad.models import GroupModulo, Modulo
        estado = EstadoEnMemoria()
        for nombre in ('get', 'set', 'add', 'delete'):
            parche = mock.patch.object(estado_compartido, nombre, getattr(estado, nombre))
            parche.start()
            self.addCleanup(parche.stop)
        cache.delete(cron.CLAVE_CACHE)
        cache.delete(docs.CLAVE_CACHE_CAMBIOS)
        for objetivo, valor in ((cron, 'leer_cola_log'), (cron, 'unidades_systemd')):
            parche = mock.patch.object(objetivo, valor, return_value=[])
            parche.start()
            self.addCleanup(parche.stop)
        self.llamadas = []

        def ejecutar(comando, **opciones):
            self.llamadas.append(comando[0])
            if comando[0] == 'crontab':
                return respuesta(0, CRONTAB)
            return respuesta(0, 'abc1234\x1f2026-12-10\x1fUn cambio')

        parche = mock.patch('subprocess.run', side_effect=ejecutar)
        parche.start()
        self.addCleanup(parche.stop)
        self.super = Usuario.objects.create(username='raiz', is_staff=True, is_superuser=True)
        self.admin = Usuario.objects.create(username='admin', is_staff=True)
        grupo = Group.objects.create(name='Administrador')
        self.admin.groups.add(grupo)
        modulo = Modulo.objects.create(nombre='Documentación', url='/seguridad/documentacion/', orden=1,
                                       perfil='administrativo')
        rol, _ = GroupModulo.objects.get_or_create(group=grupo)
        rol.modulos.add(modulo)

    def abrir(self, usuario, consulta=''):
        cliente = Client()
        cliente.force_login(usuario)
        return cliente.get('/seguridad/documentacion/' + consulta)

    def test_inicio_documento_busqueda_y_cambios(self):
        for consulta, texto in (('', 'Todo lo que hace fastchat hoy'), ('?pagina=plataforma', 'Novedades'),
                                ('?pagina=doc-cron_jobs-readme', 'En esta página'),
                                ('?pagina=buscar&q=tarifas', 'Resultados para'),
                                ('?pagina=cambios', 'Un cambio'), ('?pagina=webhooks', 'Webhooks'),
                                ('?pagina=doc-no-existe', 'ya no existe')):
            with self.subTest(consulta=consulta):
                res = self.abrir(self.admin, consulta)
                self.assertEqual(res.status_code, 200)
                self.assertContains(res, texto)

    def test_cron_solo_superusuario(self):
        res = self.abrir(self.admin, '?pagina=cron')
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'solo las ve el superusuario')
        self.assertNotContains(res, 'certbot')
        self.assertNotContains(res, 'href="/seguridad/documentacion/?pagina=cron"')
        self.assertNotIn('crontab', self.llamadas)

    def test_cron_del_superusuario(self):
        res = self.abrir(self.super, '?pagina=cron')
        self.assertEqual(res.status_code, 200)
        self.assertIn('crontab', self.llamadas)
        self.assertContains(res, 'href="/seguridad/documentacion/?pagina=cron"')
        self.assertContains(res, 'cada minuto')
        self.assertContains(res, 'ejecutar_campanas.py')
        self.assertContains(res, 'El script no existe')
        self.assertContains(res, 'API_TOKEN=••••••')
        self.assertNotContains(res, 'EAAGabc123XYZ')
        self.assertNotContains(res, 's3creta')
