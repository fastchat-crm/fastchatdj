"""Pauta con IA, lote P2a (`whatsapp/pauta_monitor.py`, `whatsapp/view_pauta_ia.py`): reglas con datos inventados,
validación de los números de la IA, guardado sin duplicados, lectura con IA (motor simulado, sin red), tope de lecturas,
alcance y permisos (IDOR, asesores, Administrador) y el paso del colector. Ninguna llamada a Meta ni a la IA real; el
estado compartido es un Redis falso. SQLite en memoria:
  DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
      /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_pauta_monitor
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from whatsapp import pauta_monitor as pm
from whatsapp import resultados as res
from whatsapp import view_pauta_ia as vista
from whatsapp.test_colector_metricas import cargar_modulo
from whatsapp.test_cuentas_oauth import base_en_memoria, estado_en_memoria

HOY = date(2026, 12, 2)
U = dict(pm.UMBRALES_POR_DEFECTO)
COMPLETA = {'estado': 'completo', 'motivo': ''}


def dia(n):
    return HOY - timedelta(days=n)


def fila(ad, n, gasto, impresiones=None, clics=None, frecuencia=None, chats_meta=None, nombre=None):
    return {'anuncio_id': ad, 'anuncio_nombre': nombre or f'Anuncio {ad}', 'campana_id': 'c1', 'campana_nombre': 'Campaña 1',
            'conjunto_id': 's1', 'conjunto_nombre': 'Conjunto 1', 'fecha': dia(n), 'gasto': Decimal(str(gasto)),
            'impresiones': impresiones, 'clics': clics, 'frecuencia': None if frecuencia is None else Decimal(str(frecuencia)),
            'chats_meta': chats_meta, 'moneda': 'USD'}


def semana_costo_sube(ad='A'):
    """Semana anterior: 21,00 y 20 chats (1,05). Semana actual: 23,30 y 15 chats (1,55): sube 47,6 %."""
    filas = [fila(ad, n, '3.00', frecuencia='1.8', impresiones=1000) for n in range(8, 15)]
    filas += [fila(ad, n, '3.00', frecuencia='3.6', impresiones=1000) for n in range(2, 8)]
    filas.append(fila(ad, 1, '5.30', frecuencia='3.6', impresiones=1000))
    chats = {(ad, dia(10)): 20, (ad, dia(3)): 15}
    return filas, chats


class ReglasTest(SimpleTestCase):
    def tipos(self, hallazgos):
        return [h['tipo'] for h in hallazgos]

    def test_costo_por_chat_sube_mas_de_30(self):
        filas, chats = semana_costo_sube()
        hallazgos = [h for h in pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA) if h['tipo'] == 'costo_chat_sube']
        self.assertEqual(len(hallazgos), 1)
        ev = hallazgos[0]['evidencia']
        self.assertEqual((ev['semana_anterior']['gasto'], ev['semana_anterior']['chats'], ev['semana_anterior']['costo_chat']),
                         (21.0, 20, 1.05))
        self.assertEqual((ev['semana_actual']['gasto'], ev['semana_actual']['chats'], ev['semana_actual']['costo_chat']),
                         (23.3, 15, 1.55))
        self.assertEqual(ev['subida_pct'], 47.6)
        self.assertEqual((hallazgos[0]['desde'], hallazgos[0]['hasta']), (dia(14), dia(1)))
        self.assertEqual(hallazgos[0]['nivel'], 'alerta')
        texto = pm.describir('costo_chat_sube', 'Pan masa madre', ev)
        self.assertEqual(texto['titulo'], 'El costo por chat de "Pan masa madre" subió 48 %.')
        self.assertIn('1,05 por chat', texto['evidencia'][0])

    def test_costo_por_chat_justo_en_el_umbral_o_con_pocos_datos_no_alerta(self):
        filas = [fila('B', n, '10.00' if n == 10 else '0') for n in range(8, 15)]
        filas += [fila('B', n, '13.00' if n == 3 else '0') for n in range(1, 8)]
        self.assertEqual(pm.regla_costo_chat_sube(pm._por_anuncio(filas), {('B', dia(10)): 10, ('B', dia(3)): 10}, U, HOY, 'USD'), [])
        filas, chats = semana_costo_sube()
        chats[('A', dia(3))] = 4
        self.assertEqual(pm.regla_costo_chat_sube(pm._por_anuncio(filas), chats, U, HOY, 'USD'), [])

    def test_gasta_sin_chats_solo_en_anuncios_que_abren_chat(self):
        filas = [fila('B', 10, '20.00')]
        filas += [fila('C', n, '1.50') for n in (1, 2, 3)]
        filas += [fila('D', n, '1.50', nombre='Visita la web') for n in (1, 2, 3)]
        filas += [fila('E', n, '0.50') for n in (1, 2, 3)]
        chats = {('B', dia(10)): 20}
        hallazgos = pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA, abren_chat={'B', 'C', 'E'})
        sin_chats = [h for h in hallazgos if h['tipo'] == 'gasta_sin_chats']
        self.assertEqual([h['anuncio_id'] for h in sin_chats], ['C'])
        ev = sin_chats[0]['evidencia']
        self.assertEqual((ev['gasto'], ev['chats'], ev['costo_chat_promedio_cuenta'], ev['limite']), (4.5, 0, 1.0, 2.0))
        self.assertEqual([d['fecha'] for d in ev['dias']], [dia(3).isoformat(), dia(2).isoformat(), dia(1).isoformat()])
        self.assertEqual(pm.anuncios_sin_chat(filas, {'B', 'C', 'E'}, HOY), ['Visita la web'])
        filas_meta = filas + [fila('D', 5, '0.10', chats_meta=0)]
        con_meta = pm.hallazgos_de_cuenta(filas_meta, chats, U, HOY, COMPLETA, abren_chat={'B', 'C'})
        self.assertIn('D', [h['anuncio_id'] for h in con_meta if h['tipo'] == 'gasta_sin_chats'])

    def test_gasta_sin_chats_sin_promedio_de_la_cuenta_no_alerta(self):
        filas = [fila('C', n, '9.00') for n in (1, 2, 3)]
        self.assertEqual(pm.hallazgos_de_cuenta(filas, {}, U, HOY, COMPLETA, abren_chat={'C'}), [])

    def test_promedio_cero_no_divide(self):
        filas = [fila('B', 10, '0'), fila('J', 5, '0'), fila('C', 1, '1.50'), fila('C', 2, '1.50')]
        chats = {('B', dia(10)): 20, ('J', dia(5)): 12}
        self.assertEqual(pm.costo_promedio_cuenta(pm._por_anuncio(filas), chats, dia(28), dia(1)), Decimal('0.00'))
        self.assertEqual(pm.regla_gasta_sin_chats(pm._por_anuncio(filas), chats, U, HOY, 'USD', {'B', 'C', 'J'}), [])
        self.assertEqual(pm.regla_mejor_creativo(pm._por_anuncio(filas), chats, U, HOY, 'USD'), [])
        self.assertEqual(pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA, abren_chat={'B', 'C', 'J'}), [])

    def test_cansancio(self):
        filas = [fila('F', n, '2.00', impresiones=1000, clics=10, frecuencia='2.0') for n in range(8, 15)]
        filas += [fila('F', n, '2.00', impresiones=1000, clics=5, frecuencia='4.0') for n in range(1, 8)]
        filas += [fila('G', n, '2.00', impresiones=1000, clics=10, frecuencia='2.0') for n in range(8, 15)]
        filas += [fila('G', n, '2.00', impresiones=1000, clics=5, frecuencia='3.0') for n in range(1, 8)]
        filas += [fila('H', n, '2.00', impresiones=100, clics=10, frecuencia='5.0') for n in range(8, 15)]
        filas += [fila('H', n, '2.00', impresiones=100, clics=1, frecuencia='5.0') for n in range(1, 8)]
        cansados = [h for h in pm.hallazgos_de_cuenta(filas, {}, U, HOY, COMPLETA) if h['tipo'] == 'cansancio']
        self.assertEqual([h['anuncio_id'] for h in cansados], ['F'])
        ev = cansados[0]['evidencia']
        self.assertEqual((ev['semana_anterior']['ctr'], ev['semana_actual']['ctr'], ev['baja_ctr_pct']), (1.0, 0.5, 50.0))
        self.assertEqual(ev['semana_actual']['frecuencia'], 4.0)
        self.assertTrue(ev['frecuencia_aproximada'])
        self.assertIn('aproximada', pm.describir('cansancio', 'F', ev)['nota'])

    def test_frecuencia_ponderada_por_impresiones(self):
        filas = [fila('F', 1, '1', impresiones=3000, frecuencia='4.0'), fila('F', 2, '1', impresiones=1000, frecuencia='2.0')]
        self.assertEqual(pm._periodo(filas, {}, dia(7), dia(1))['frecuencia'], Decimal('3.5'))

    def test_mejor_creativo(self):
        filas = [fila('J', 5, '10.00'), fila('K', 6, '30.00'), fila('L', 4, '4.50')]
        chats = {('J', dia(5)): 12, ('K', dia(6)): 15, ('L', dia(4)): 9}
        mejores = [h for h in pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA) if h['tipo'] == 'mejor_creativo']
        self.assertEqual([h['anuncio_id'] for h in mejores], ['J'])
        ev = mejores[0]['evidencia']
        self.assertEqual((ev['costo_chat'], ev['chats'], ev['promedio_cuenta'], ev['bajo_pct']), (0.83, 12, 1.24, 33.1))
        self.assertEqual(mejores[0]['nivel'], 'oportunidad')
        filas = [fila('J', 5, '10.00'), fila('K', 6, '11.00')]
        self.assertEqual(pm.regla_mejor_creativo(pm._por_anuncio(filas), {('J', dia(5)): 12, ('K', dia(6)): 12}, U, HOY, 'USD'), [])

    def test_datos_incompletos_frena_las_demas_reglas(self):
        filas, chats = semana_costo_sube()
        for estado in ({'estado': 'parcial', 'motivo': 'Meta cortó por límite.'}, {'estado': 'sin_permiso', 'motivo': ''}, None):
            hallazgos = pm.hallazgos_de_cuenta(filas, chats, U, HOY, estado)
            self.assertEqual(self.tipos(hallazgos), ['datos_incompletos'])
            self.assertEqual(hallazgos[0]['nivel'], 'aviso')
        self.assertEqual(hallazgos[0]['evidencia']['estado'], 'sin_datos')
        self.assertIn('no se calculan', ' '.join(pm.describir('datos_incompletos', '', hallazgos[0]['evidencia'])['evidencia']))
        self.assertIn('costo_chat_sube', self.tipos(pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA)))

    def test_hoy_no_entra(self):
        filas, chats = semana_costo_sube()
        filas.append(fila('A', 0, '999.00'))
        ev = [h for h in pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA) if h['tipo'] == 'costo_chat_sube'][0]['evidencia']
        self.assertEqual(ev['semana_actual']['gasto'], 23.3)


class NumerosIaTest(SimpleTestCase):
    def evidencia(self):
        filas, chats = semana_costo_sube()
        return [h for h in pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA) if h['tipo'] == 'costo_chat_sube'][0]['evidencia']

    def test_texto_con_numeros_de_la_evidencia_pasa(self):
        ev = self.evidencia()
        texto = ('Del 18 al 24 de nov gastaste $21,00 y recibiste 20 chats ($1,05 por chat); la última semana, $23,30 y 15 '
                 'chats ($1,55). Subió 48 %. La frecuencia pasó de 1,8 a 3,6. Prueba cambiar la imagen del anuncio 2.')
        self.assertTrue(pm.numeros_coinciden(texto, ev, 'Pan masa madre 2'))
        self.assertTrue(pm.numeros_coinciden('Subió 47,6 % (de 1.05 a 1.55).', ev))
        self.assertTrue(pm.numeros_coinciden('Sin números, solo una idea.', ev))

    def test_numero_inventado_descarta(self):
        ev = self.evidencia()
        for inventado in ('Subió 60 %.', 'Ahora cuesta $2,10 por chat.', 'Recibiste 1.500 chats.', 'Gasta 7 veces más.'):
            self.assertFalse(pm.numeros_coinciden(inventado, ev), inventado)

    def test_lecturas_del_numero(self):
        self.assertEqual(pm._candidatos('1.234,50'), {Decimal('1234.50')})
        self.assertEqual(pm._candidatos('1,05'), {Decimal('1.05')})
        self.assertEqual(pm._candidatos('1.500'), {Decimal('1.500'), Decimal('1500')})
        self.assertEqual(pm.numeros_de_texto('act_123 y 48 %'), ['48'])


class BaseDeDatosTest(TestCase):
    @classmethod
    def setUpClass(cls):
        base_en_memoria()
        super().setUpClass()

    def setUp(self):
        from autenticacion.models import Usuario
        from whatsapp.models import ConfigMeta, PerfilSesionWhatsApp, SesionWhatsApp
        self.estado = estado_en_memoria(self)
        mock.patch('core.funciones.log').start()
        mock.patch.object(vista, 'addData').start()
        mock.patch.object(vista, 'messages').start()
        mock.patch.object(res, 'hoy_local', return_value=HOY).start()
        self.addCleanup(mock.patch.stopall)
        self.fabrica = RequestFactory()
        self.dueno = Usuario.objects.create_user(username='dueno', password='x', is_staff=True, is_superuser=True, first_name='Ana')
        self.otro = Usuario.objects.create_user(username='otro', password='x', is_staff=True, first_name='Beto')
        self.asesor = Usuario.objects.create_user(username='asesor', password='x', is_staff=True)
        self.supervisor = Usuario.objects.create_user(username='super', password='x', is_staff=True)
        crear = lambda nombre, usuario: SesionWhatsApp.objects.create(
            nombre=nombre, numero=nombre, session_id=f'{nombre}-s', usuario=usuario, proveedor='meta', estado='conectado')
        self.wa = crear('WA Aurora', self.dueno)
        self.wa_ajena = crear('WA Ajena', self.otro)
        ConfigMeta.objects.create(sesion=self.wa, waba_id='w1', phone_number_id='1', access_token='T1', ad_account_id='111')
        ConfigMeta.objects.create(sesion=self.wa_ajena, waba_id='w2', phone_number_id='2', access_token='T2', ad_account_id='222')
        PerfilSesionWhatsApp.objects.create(sesion=self.wa, usuario=self.asesor, rol='asesor')
        PerfilSesionWhatsApp.objects.create(sesion=self.wa, usuario=self.supervisor, rol='supervisor')

    def cargar(self, sesion=None, act='act_111', ad='9001', nombre='Pan masa madre', estado='completo'):
        from whatsapp.models import Contacto, MetricaAnuncioDia, MetricaCuentaDia, ToqueCampana
        sesion = sesion or self.wa
        filas, chats = semana_costo_sube(ad)
        for f in filas:
            MetricaAnuncioDia.objects.create(sesion=sesion, cuenta_publicitaria=act, anuncio_id=ad, anuncio_nombre=nombre,
                                             fecha=f['fecha'], gasto=f['gasto'], moneda='USD', impresiones=f['impresiones'],
                                             frecuencia=f['frecuencia'], campana_id='c1', campana_nombre='Campaña pan')
        contacto = Contacto.objects.create(sesion=sesion, contacto_numero=f'5939800{sesion.pk}', from_number=f'5939800{sesion.pk}',
                                           contacto_nombre='C')
        for (anuncio, fecha), cantidad in chats.items():
            for n in range(cantidad):
                ToqueCampana.objects.create(contacto=contacto, sesion=sesion, red='whatsapp', tipo='anuncio', anuncio_id=anuncio,
                                            fecha=datetime.combine(fecha, datetime.min.time()) + timedelta(minutes=n))
        MetricaCuentaDia.objects.create(sesion=sesion, fuente='pauta', red='meta', fecha=dia(1), gasto=Decimal('5.30'),
                                        estado=estado, capturado_en=timezone.now())

    def hallazgo(self, sesion=None, act='act_111', nombre='Pan masa madre', tipo='costo_chat_sube', texto_ia=''):
        from whatsapp.models import HallazgoPauta
        filas, chats = semana_costo_sube()
        ev = [h for h in pm.hallazgos_de_cuenta(filas, chats, U, HOY, COMPLETA) if h['tipo'] == 'costo_chat_sube'][0]['evidencia']
        return HallazgoPauta.objects.create(sesion=sesion or self.wa, cuenta_publicitaria=act, tipo=tipo, nivel=pm.NIVEL_DE_TIPO[tipo],
                                            anuncio_id='9001', anuncio_nombre=nombre, desde=dia(14), hasta=dia(1), evidencia=ev,
                                            texto_ia=texto_ia)

    def peticion(self, usuario, perfil='cliente', metodo='get', ruta=vista.URL_CLIENTE, **datos):
        request = getattr(self.fabrica, metodo)(ruta, data=datos)
        request.user = usuario
        request.session = {'perfil_activo': perfil}
        return request

    def html(self, respuesta):
        return respuesta.content.decode()

    def test_revisar_cuenta_guarda_sin_duplicar(self):
        from whatsapp.models import HallazgoPauta
        self.cargar()
        resumen = pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        self.assertEqual([(f['cuenta_publicitaria'], f['creados'], f['error']) for f in resumen], [('act_111', 1, '')])
        hallazgo = HallazgoPauta.objects.get()
        self.assertEqual((hallazgo.tipo, hallazgo.sesion_id, hallazgo.evidencia['subida_pct']), ('costo_chat_sube', self.wa.pk, 47.6))
        hallazgo.estado, hallazgo.texto_ia = 'descartado', 'Texto viejo'
        hallazgo.save()
        pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        self.assertEqual(HallazgoPauta.objects.count(), 1)
        self.assertEqual(HallazgoPauta.objects.get().texto_ia, 'Texto viejo')
        resumen = pm.revisar_cuentas([self.wa.pk], hoy=HOY + timedelta(days=1))
        self.assertEqual(resumen[0]['actualizados'] + resumen[0]['creados'], resumen[0]['hallazgos'])
        self.assertEqual(HallazgoPauta.objects.filter(tipo='costo_chat_sube').count(), 1)
        pm.revisar_cuentas(hoy=HOY)
        self.assertEqual(list(HallazgoPauta.objects.filter(cuenta_publicitaria='act_222').values_list('tipo', flat=True)),
                         ['datos_incompletos'])
        self.assertEqual(self.estado.get(pm.clave_revision('act_111'))['cuenta_publicitaria'], 'act_111')

    def test_revision_retira_los_nuevos_que_no_volvieron_a_salir(self):
        from whatsapp.models import HallazgoPauta, MetricaCuentaDia
        self.cargar()
        viejo = self.hallazgo(tipo='cansancio')
        decidido = self.hallazgo(tipo='mejor_creativo')
        decidido.estado = 'lo_hare'
        decidido.save()
        ajeno = self.hallazgo(sesion=self.wa_ajena, act='act_222', tipo='cansancio')
        MetricaCuentaDia.objects.update(estado='parcial', capturado_en=timezone.now())
        pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        viejo.refresh_from_db()
        self.assertTrue(viejo.status)
        MetricaCuentaDia.objects.update(estado='completo', capturado_en=timezone.now())
        resumen = pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        self.assertEqual(resumen[0]['retirados'], 2)
        for objeto, activo in ((viejo, False), (decidido, True), (ajeno, True)):
            objeto.refresh_from_db()
            self.assertEqual(objeto.status, activo)
        self.assertEqual(list(HallazgoPauta.objects.filter(status=True, cuenta_publicitaria='act_111', estado='nuevo')
                              .values_list('tipo', flat=True)), ['costo_chat_sube'])

    def test_revision_con_colecta_parcial_solo_avisa_y_se_retira(self):
        from whatsapp.models import HallazgoPauta, MetricaCuentaDia
        self.cargar(estado='parcial')
        pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        self.assertEqual(list(HallazgoPauta.objects.filter(status=True).values_list('tipo', flat=True)), ['datos_incompletos'])
        MetricaCuentaDia.objects.update(estado='completo', capturado_en=timezone.now())
        pm.revisar_cuentas([self.wa.pk], hoy=HOY)
        self.assertEqual(list(HallazgoPauta.objects.filter(status=True).values_list('tipo', flat=True)), ['costo_chat_sube'])

    def test_un_error_en_una_cuenta_no_frena_las_otras(self):
        with mock.patch.object(pm, 'revisar_cuenta', side_effect=ValueError('secreto')), \
                mock.patch('whatsapp.colector_metricas.cuentas_de_pauta', return_value=[('act_1', self.wa), ('act_2', self.wa_ajena)]):
            resumen = pm.revisar_cuentas(hoy=HOY)
        self.assertEqual([f['error'] for f in resumen], ['ValueError', 'ValueError'])
        self.assertNotIn('secreto', str(self.estado.get(pm.clave_revision('act_1'))))

    def test_el_colector_calcula_las_alertas_al_final_de_la_pauta(self):
        from whatsapp import colector_metricas as colector
        cron = cargar_modulo('cron_jobs/recolectar_metricas.py', 'recolectar_metricas_pauta_ia')
        registros = []
        with mock.patch.object(colector.Corrida, 'pauta') as pauta, \
                mock.patch.object(pm, 'revisar_cuentas', return_value=[{'hallazgos': 2, 'error': ''}]) as revisar:
            salida = cron.ejecutar(cron.leer_argumentos(['--pauta', '--cuenta', '42']), registrar=lambda t, e: registros.append((t, e)))
        self.assertEqual(salida, 0)
        pauta.assert_called_once_with([42])
        self.assertEqual(revisar.call_args[0][0], [42])
        self.assertIn('2 hallazgo(s)', ' '.join(t for t, _ in registros))
        registros = []
        with mock.patch.object(colector.Corrida, 'pauta'), mock.patch.object(pm, 'revisar_cuentas', side_effect=RuntimeError('x')):
            salida = cron.ejecutar(cron.leer_argumentos(['--pauta']), registrar=lambda t, e: registros.append((t, e)))
        self.assertEqual(salida, 0)
        self.assertIn(('pauta: no se pudieron calcular las alertas de Pauta con IA (RuntimeError)', False), registros)
        with mock.patch.object(colector.Corrida, 'pauta'), mock.patch.object(pm, 'revisar_cuentas') as revisar:
            cron.ejecutar(cron.leer_argumentos(['--pauta', '--vista-previa']), registrar=lambda t, e: None)
        revisar.assert_not_called()

    def preparar_ia(self, respuesta):
        from crm import equipos_marca as eq
        from crm import equipos_marca_motor as motor
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.get_or_create(usuario=self.dueno)
        analista = {'rol': 'analista', 'activo': True, 'base': SimpleNamespace(nombre='Lucía')}
        mock.patch.object(eq, 'equipo_de', return_value=(None, SimpleNamespace(pk=1))).start()
        mock.patch.object(eq, 'especialistas_de', return_value=[analista]).start()
        mock.patch.object(motor, 'datos_de_marca', return_value=motor.MARCA_DE_EJEMPLO).start()
        mock.patch.object(motor, 'etiqueta_clave', return_value='Clave general DeepSeek').start()
        resultado = motor.Resultado(respuesta, 'deepseek-chat', SimpleNamespace(pk=7), 900, 300)
        return mock.patch.object(motor, 'pedir', return_value=resultado).start()

    def test_leer_con_ia_guarda_solo_textos_con_numeros_de_la_evidencia(self):
        bueno, malo = self.hallazgo(), self.hallazgo(tipo='cansancio')
        pedir = self.preparar_ia({'hallazgos': [
            {'id': bueno.pk, 'explicacion': 'El costo por chat subió 48 %: de $1,05 a $1,55.', 'recomendacion': 'Cambia la imagen.'},
            {'id': malo.pk, 'explicacion': 'Los clics bajaron 75 %.', 'recomendacion': 'Pausa el anuncio.'},
            {'id': 999999, 'explicacion': 'Ajeno', 'recomendacion': ''}],
            'mejores_piezas': [], 'recomendaciones': [], 'proxima_prueba': ''})
        resultado = pm.leer_con_ia([bueno, malo], 'act_111', HOY)
        self.assertEqual(resultado, {'explicados': 1, 'descartados': 1})
        bueno.refresh_from_db()
        malo.refresh_from_db()
        self.assertIn('48 %', bueno.texto_ia)
        self.assertIsNotNone(bueno.ia_leido_en)
        self.assertEqual(malo.texto_ia, '')
        pedido = pedir.call_args[0][3]
        self.assertLessEqual(len(pedido), pm.MAX_PEDIDO_IA)
        self.assertIn(str(bueno.pk), pedido)
        self.assertNotIn('contacto', pedido)
        self.assertEqual(pedir.call_args[1]['perfil'].usuario_id, self.dueno.pk)
        self.assertEqual(self.estado.get(pm.clave_ultima_lectura('act_111'))['modelo'], 'deepseek-chat')

    def test_tope_de_tres_lecturas_por_cuenta_al_dia(self):
        h = self.hallazgo()
        pedir = self.preparar_ia({'hallazgos': [{'id': h.pk, 'explicacion': 'Cambia la imagen.', 'recomendacion': ''}],
                                  'mejores_piezas': [], 'recomendaciones': [], 'proxima_prueba': ''})
        for _ in range(3):
            pm.leer_con_ia([h], 'act_111', HOY)
        with self.assertRaises(pm.ErrorLectura) as error:
            pm.leer_con_ia([h], 'act_111', HOY)
        self.assertEqual(str(error.exception), pm.TEXTO_LIMITE_LECTURAS)
        self.assertEqual(pedir.call_count, 3)
        pm.leer_con_ia([h], 'act_222', HOY)
        pm.leer_con_ia([h], 'act_111', HOY + timedelta(days=1))
        self.assertEqual(pedir.call_count, 5)

    def test_ia_sin_clave_da_un_texto_sin_detalles(self):
        from crm import equipos_marca_motor as motor
        h = self.hallazgo()
        self.preparar_ia({})
        with mock.patch.object(motor, 'pedir', side_effect=motor.ErrorMotor('Tu cuenta llegó a su límite de uso de IA.')):
            with self.assertRaises(pm.ErrorLectura) as error:
                pm.leer_con_ia([h], 'act_111', HOY)
        self.assertEqual(str(error.exception), pm.TEXTO_IA_NO_DISPONIBLE)
        self.assertEqual(pm.lecturas_de_hoy('act_111', HOY), 0)

    def camino_real(self, respuesta):
        """Corre el `motor.pedir` real (armar_mensaje, extraer_json, validar_salida) con un proveedor falso que devuelve
        `respuesta`; sin red, sin claves reales y sin registrar consumo."""
        from crm import equipos_marca as eq
        from crm import equipos_marca_base as base_inicial
        from crm import equipos_marca_claves as claves
        from crm import equipos_marca_motor as motor
        from crm import topes_ia
        from crm.models import PerfilNegocioIA
        PerfilNegocioIA.objects.get_or_create(usuario=self.dueno)
        datos = next(dict(e) for e in base_inicial.EXPERTOS if e['rol'] == 'analista')
        experto = SimpleNamespace(activo=True, **datos)
        analista = {'rol': 'analista', 'activo': True, 'base': experto, 'nivel_detalle': 'detallado', 'extras': {},
                    'instrucciones_extra': ''}
        base = SimpleNamespace(pk=1, instrucciones=base_inicial.INSTRUCCIONES_BASE)
        mock.patch.object(eq, 'equipo_de', return_value=(None, base)).start()
        mock.patch.object(eq, 'especialistas_de', return_value=[analista]).start()
        mock.patch.object(motor, 'datos_de_marca', return_value=motor.MARCA_DE_EJEMPLO).start()
        mock.patch.object(topes_ia, 'evaluar_topes', return_value=SimpleNamespace(cortar=False)).start()
        mock.patch.object(claves, 'clave_para', return_value=SimpleNamespace(pk=7, proveedor=1, descripcion='x', modelo='')).start()
        from crm import ia_disponible
        mock.patch.object(ia_disponible, 'estado', return_value=ia_disponible.Estado('', 'general')).start()
        mock.patch.object(motor, 'modelo_para', return_value='deepseek-chat').start()
        mock.patch.object(motor, 'etiqueta_clave', return_value='Clave general').start()
        mock.patch.object(motor, '_registrar').start()
        llamar = mock.patch.object(motor, '_llamar', return_value=(respuesta, 900, 300)).start()
        return experto, llamar

    def test_camino_real_con_objetos_por_id(self):
        import json
        h = self.hallazgo()
        respuesta = json.dumps({'hallazgos': [{'id': h.pk, 'explicacion': 'El costo por chat subió 48 %: de $1,05 a $1,55.',
                                               'recomendacion': 'Cambia la imagen.'}],
                                'mejores_piezas': [], 'recomendaciones': ['Cambia la imagen'], 'proxima_prueba': 'Otra foto'})
        experto, llamar = self.camino_real(respuesta)
        self.assertEqual(pm.leer_con_ia([h], 'act_111', HOY), {'explicados': 1, 'descartados': 0})
        _clave, _modelo, usado, sistema, usuario = llamar.call_args[0]
        self.assertEqual(usado.estructura_salida, pm.ESTRUCTURA_LECTURA)
        self.assertIn(pm.ESTRUCTURA_LECTURA, sistema)
        self.assertIn('hallazgos[{id, explicacion, recomendacion}]', usuario)
        self.assertNotEqual(experto.estructura_salida, pm.ESTRUCTURA_LECTURA)
        h.refresh_from_db()
        self.assertIn('48 %', h.texto_ia)
        self.assertEqual(pm.lecturas_de_hoy('act_111', HOY), 1)

    def test_camino_real_con_lista_de_textos_devuelve_la_lectura(self):
        import json
        h = self.hallazgo(texto_ia='Texto anterior.')
        respuesta = json.dumps({'hallazgos': ['El costo por chat subió 48 %'], 'mejores_piezas': [],
                                'recomendaciones': ['Cambia la imagen'], 'proxima_prueba': 'Otra foto'})
        _experto, llamar = self.camino_real(respuesta)
        with self.assertRaises(pm.ErrorLectura) as error:
            pm.leer_con_ia([h], 'act_111', HOY)
        self.assertEqual(str(error.exception), pm.TEXTO_IA_NO_DISPONIBLE)
        self.assertEqual(llamar.call_count, 1)
        self.assertEqual(pm.lecturas_de_hoy('act_111', HOY), 0)
        h.refresh_from_db()
        self.assertEqual(h.texto_ia, 'Texto anterior.')
        llamar.return_value = ('{"hallazgos": [{"id": 999999, "explicacion": "x"}], "mejores_piezas": [], '
                               '"recomendaciones": [], "proxima_prueba": ""}', 1, 1)
        with self.assertRaises(pm.ErrorLectura):
            pm.leer_con_ia([h], 'act_111', HOY)
        self.assertEqual(pm.lecturas_de_hoy('act_111', HOY), 0)

    def test_cliente_ve_solo_lo_suyo_y_sin_claves_ni_costos(self):
        self.hallazgo(texto_ia='Explicación de la IA.\n\nCambia la imagen.')
        self.hallazgo(sesion=self.wa_ajena, act='act_222', nombre='SECRETO-DE-OTRO')
        self.estado.set(pm.clave_ultima_lectura('act_111'), {'en': 'x', 'clave': 'Clave general DeepSeek', 'modelo': 'deepseek-chat'})
        respuesta = vista.pauta_ia(self.peticion(self.dueno))
        texto = self.html(respuesta)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('El costo por chat de &quot;Pan masa madre&quot; subió 48 %.', texto)
        self.assertIn('Esto es lo que pasará si aceptas', texto)
        self.assertIn('Cambia la imagen.', texto)
        self.assertIn('Lo haré', texto)
        self.assertNotIn('SECRETO-DE-OTRO', texto)
        for prohibido in ('DeepSeek', 'deepseek', 'Uso y costos', 'api_key', 'access_token', 'tokens de IA', 'Costo de IA', 'Estado</button>'):
            self.assertNotIn(prohibido, texto)
        texto = self.html(vista.pauta_ia(self.peticion(self.dueno, cuenta_publicitaria='act_222')))
        self.assertNotIn('SECRETO-DE-OTRO', texto)
        self.assertNotIn('act_222', texto)
        self.assertIn('SECRETO-DE-OTRO', self.html(vista.pauta_ia(self.peticion(self.otro))))

    def test_diseno_de_plantillas_meta_sin_titulo_repetido(self):
        self.hallazgo()
        with mock.patch.object(vista, 'render', wraps=vista.render) as pintar:
            texto = self.html(vista.pauta_ia(self.peticion(self.dueno)))
        datos = pintar.call_args[0][2]
        self.assertEqual((datos['titulo'], datos['descripcion']), ('Pauta con IA', vista.DESCRIPCION))
        self.assertNotIn('<h2 class="h4 fw-bold mb-1">Pauta con IA</h2>', texto)
        self.assertNotIn('pp-page', texto)
        for pieza in ('alert alert-info', 'card-header-tabs', 'pia-lista', '/static/css/whatsapp/pauta.css?v'):
            self.assertIn(pieza, texto)
        self.assertNotIn('btn-outline', texto)
        vacio = self.html(vista.pauta_ia(self.peticion(self.dueno, estado='descartado')))
        self.assertIn('pauta-vacio', vacio)
        self.assertIn('No hay recomendaciones en este estado.', vacio)

    def test_decidir_y_idor(self):
        propio = self.hallazgo()
        ajeno = self.hallazgo(sesion=self.wa_ajena, act='act_222', nombre='Ajeno')
        respuesta = vista.pauta_ia(self.peticion(self.dueno, metodo='post', action='decidir', decision='lo_hare',
                                                 hallazgo=ajeno.pk, cuenta_publicitaria='act_222'))
        self.assertEqual(respuesta.status_code, 302)
        vista.pauta_ia(self.peticion(self.dueno, metodo='post', action='decidir', decision='lo_hare', hallazgo=ajeno.pk,
                                     cuenta_publicitaria='act_111'))
        ajeno.refresh_from_db()
        self.assertEqual(ajeno.estado, 'nuevo')
        vista.pauta_ia(self.peticion(self.supervisor, metodo='post', action='decidir', decision='lo_hare', hallazgo=propio.pk,
                                     cuenta_publicitaria='act_111'))
        propio.refresh_from_db()
        self.assertEqual((propio.estado, propio.decidido_por_id), ('lo_hare', self.supervisor.pk))
        vista.pauta_ia(self.peticion(self.dueno, metodo='post', action='decidir', decision='descartar', hallazgo=propio.pk,
                                     cuenta_publicitaria='act_111'))
        propio.refresh_from_db()
        self.assertEqual(propio.estado, 'descartado')
        texto = self.html(vista.pauta_ia(self.peticion(self.dueno, estado='descartado')))
        self.assertIn('Pan masa madre', texto)

    def test_asesor_fuera_y_administrador_solo_mira(self):
        h = self.hallazgo()
        self.assertEqual(vista.pauta_ia(self.peticion(self.asesor)).status_code, 403)
        respuesta = vista.pauta_ia(self.peticion(self.asesor, metodo='post', action='decidir', decision='lo_hare', hallazgo=h.pk,
                                                 cuenta_publicitaria='act_111'))
        self.assertEqual(respuesta.status_code, 403)
        vista.pauta_ia(self.peticion(self.dueno, perfil='administrativo', metodo='post', ruta=vista.URL_ADMIN, action='decidir',
                                     decision='lo_hare', hallazgo=h.pk, cuenta_publicitaria='act_111'))
        with mock.patch.object(pm, 'leer_con_ia') as leer:
            vista.pauta_ia(self.peticion(self.dueno, perfil='administrativo', metodo='post', ruta=vista.URL_ADMIN, action='leer_ia',
                                         cuenta_publicitaria='act_111'))
        leer.assert_not_called()
        h.refresh_from_db()
        self.assertEqual(h.estado, 'nuevo')
        self.estado.set(pm.clave_ultima_lectura('act_111'), {'en': '2026-12-02T08:00', 'clave': 'Clave general DeepSeek',
                                                             'modelo': 'deepseek-chat', 'explicados': 1, 'descartados': 0})
        texto = self.html(vista.pauta_ia(self.peticion(self.dueno, perfil='administrativo', ruta=vista.URL_ADMIN)))
        self.assertIn('Elige un cliente', texto)
        self.assertNotIn('Pan masa madre', texto)
        texto = self.html(vista.pauta_ia(self.peticion(self.dueno, perfil='administrativo', ruta=vista.URL_ADMIN, cliente=self.dueno.pk)))
        self.assertIn('Pan masa madre', texto)
        self.assertIn('Clave general DeepSeek', texto)
        self.assertIn('deepseek-chat', texto)
        self.assertNotIn('Lo haré</button>', texto)

    def test_leer_con_ia_desde_la_pantalla_solo_con_hallazgos_del_alcance(self):
        propio = self.hallazgo()
        self.hallazgo(sesion=self.wa_ajena, act='act_222', nombre='Ajeno')
        with mock.patch.object(pm, 'leer_con_ia', return_value={'explicados': 1, 'descartados': 0}) as leer:
            respuesta = vista.pauta_ia(self.peticion(self.dueno, metodo='post', action='leer_ia', cuenta_publicitaria='act_111'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual([h.pk for h in leer.call_args[0][0]], [propio.pk])
        with mock.patch.object(pm, 'leer_con_ia') as leer:
            vista.pauta_ia(self.peticion(self.dueno, metodo='post', action='leer_ia', cuenta_publicitaria='act_222'))
        leer.assert_not_called()

    def test_aviso_en_resultados_de_pauta(self):
        from whatsapp import view_resultados
        self.hallazgo()
        with mock.patch.object(view_resultados, 'addData'):
            texto = self.html(view_resultados.resultados_pauta(self.peticion(self.dueno, ruta=view_resultados.URL_PAUTA)))
        self.assertIn('Tienes 1 alerta nueva de act_111.', texto)
        self.assertIn(f'href="{vista.URL_CLIENTE}?cuenta_publicitaria=act_111"', texto)

    def test_rutas_y_menu(self):
        from django.urls import resolve
        from seguridad import etapas
        from seguridad.perfiles import es_ruta_administrativa
        for ruta in (vista.URL_CLIENTE, vista.URL_ADMIN):
            self.assertIs(resolve(ruta).func, vista.pautaIaView)
        self.assertEqual(etapas.seccion_de_url(vista.URL_CLIENTE), etapas.CAMPANAS)
        self.assertTrue(es_ruta_administrativa(vista.URL_ADMIN, etapas.PANTALLAS_SOLO_ADMINISTRATIVAS))
        self.assertFalse(es_ruta_administrativa(vista.URL_CLIENTE, etapas.PANTALLAS_SOLO_ADMINISTRATIVAS))
        from seguridad.management.commands.seed_modulos import seccion_de_semilla
        self.assertEqual(seccion_de_semilla(vista.URL_ADMIN)['nombre'], 'Resultados de clientes')
