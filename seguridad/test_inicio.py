"""Tests del inicio vivo (seguridad/funciones_inicio_v2.py): redes, guía de puesta en marcha,
urgentes, bloques por etapa y datos del perfil administrador.

No tocan la base de datos (SimpleTestCase): sesiones, configuración y señales son objetos en memoria.
"""
import sys
from types import SimpleNamespace
from unittest import mock

import django

django.setup()

from django.test import SimpleTestCase  # noqa: E402

from seguridad import funciones_inicio_v2 as inicio  # noqa: E402

YO = 7
OTRO = 99
PANTALLAS = {
    '/whatsapp/sesiones/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/', '/whatsapp/sesiones/tiktok/',
    '/crm/perfil_empresa/', '/crm/centro-ia/', '/crm/entrenamiento/wizard/', '/crm/entrenamiento/',
    '/crm/departamentos_chatbots/', '/automatizacion/', '/whatsapp/contacto/', '/whatsapp/etiquetas/',
    '/whatsapp/campanas/', '/whatsapp/secuencias/', '/whatsapp/plantillas/', '/instagram/publicaciones/',
    '/conversaciones/', '/whatsapp/conversaciones/',
}
SENALES_COMPLETAS = {
    'marca_nombre': True, 'marca_descripcion': True, 'marca_publico': True, 'etiquetas': True, 'secuencias': True,
    'agentes': True, 'automatizaciones': False, 'flujos': False, 'contactos': True, 'campanas': True,
    'miembros': True,
}


def usuario(pk=YO):
    return SimpleNamespace(pk=pk, id=pk)


def confi(**cambios):
    base = {'canal_whatsapp_qr_activo': True, 'canal_whatsapp_api_activo': True, 'canal_instagram_activo': True,
            'canal_messenger_activo': True, 'canal_tiktok_activo': False}
    base.update(cambios)
    return SimpleNamespace(**base)


def sesion(pk=1, proveedor='baileys', estado='conectado', activo=True, dueno=YO, nombre='Canal demo', modo='tradicional',
           agente=None, reparto=False):
    return SimpleNamespace(
        pk=pk, proveedor=proveedor, estado=estado, activo=activo, usuario_id=dueno, nombre=nombre, numero='',
        ultima_conexion=None, modo_bot=modo, agente_ia=agente, agente_ia_id=1 if agente else None,
        auto_asignar_round_robin=reparto,
    )


def pendientes(abiertas=0, sin_asignar=0, tuyas=0, por_vencer=None, por_canal=()):
    return {'abiertas': abiertas, 'sin_asignar': sin_asignar, 'tuyas': tuyas, 'por_vencer': por_vencer,
            'url_por_vencer': '/whatsapp/conversaciones/?por_caducar=1', 'por_canal': list(por_canal)}


def etapa(clave, items=(), enlaces=4):
    nombres = {'planificacion': 'Planificación', 'publicacion': 'Publicación', 'seguimiento': 'Seguimiento'}
    return {'clave': clave, 'nombre': nombres[clave], 'descripcion': 'Descripción', 'items': list(items),
            'accion': {'texto': f'Acción de {clave}', 'url': f'/{clave}/'},
            'enlaces': [{'texto': f'Enlace {n}', 'url': f'/{clave}/{n}/'} for n in range(enlaces)]}


def por_clave(lista):
    return {item['clave']: item for item in lista}


class RedesDelEquipoTest(SimpleTestCase):
    def redes(self, sesiones=(), permitidas=PANTALLAS, configuracion=None, quien=YO):
        return inicio.redes_del_equipo(usuario(quien), list(sesiones), permitidas, configuracion or confi())

    def test_siempre_salen_las_cuatro_redes_en_orden_y_sin_proximas(self):
        claves = [red['clave'] for red in self.redes()]
        self.assertEqual(claves, ['whatsapp', 'instagram', 'facebook', 'tiktok'])

    def test_sin_cuentas_ofrece_conectar_si_el_tablero_esta_en_el_menu(self):
        whatsapp = por_clave(self.redes())['whatsapp']
        self.assertEqual(whatsapp['estado'], 'sin_conectar')
        self.assertEqual(whatsapp['accion'], {'texto': 'Conectar WhatsApp', 'url': '/whatsapp/sesiones/',
                                              'principal': False})

    def test_sin_el_tablero_en_el_menu_no_hay_boton(self):
        whatsapp = por_clave(self.redes(permitidas={'/conversaciones/'}))['whatsapp']
        self.assertEqual(whatsapp['estado'], 'sin_conectar')
        self.assertIsNone(whatsapp['accion'])
        self.assertIn('responsable', whatsapp['nota'])

    def test_red_apagada_en_la_plataforma_no_se_ofrece(self):
        tiktok = por_clave(self.redes())['tiktok']
        self.assertEqual(tiktok['estado'], 'no_disponible')
        self.assertIsNone(tiktok['accion'])
        self.assertEqual(tiktok['nota'], '')

    def test_red_apagada_pero_con_cuentas_del_equipo_muestra_su_estado(self):
        tiktok = por_clave(self.redes([sesion(proveedor='tiktok')]))['tiktok']
        self.assertEqual(tiktok['estado'], 'conectada')

    def test_proximas_no_tienen_accion(self):
        ejemplo = ({'clave': 'ejemplo', 'nombre': 'Ejemplo', 'icono': 'fab fa-ejemplo', 'uso': ''},)
        with mock.patch.object(inicio, 'REDES_PROXIMAS', ejemplo):
            redes = por_clave(self.redes())
        self.assertEqual(redes['ejemplo']['estado'], 'proximamente')
        self.assertEqual(redes['ejemplo']['estado_texto'], 'Próximamente')
        self.assertIsNone(redes['ejemplo']['accion'])
        self.assertNotIn('linkedin', por_clave(self.redes()))

    def test_conectada_cuenta_las_cuentas_de_los_dos_proveedores(self):
        whatsapp = por_clave(self.redes([sesion(1, 'baileys'), sesion(2, 'meta')]))['whatsapp']
        self.assertEqual((whatsapp['estado'], whatsapp['tono']), ('conectada', 'ok'))
        self.assertEqual(whatsapp['detalle'], '2 cuentas conectadas')
        self.assertEqual(whatsapp['accion'], {'texto': 'Ver cuentas', 'url': '/whatsapp/sesiones/', 'principal': False})
        self.assertEqual(whatsapp['atencion'], [])

    def test_una_sola_cuenta_va_en_singular(self):
        instagram = por_clave(self.redes([sesion(proveedor='instagram')]))['instagram']
        self.assertEqual(instagram['detalle'], '1 cuenta conectada')

    def test_con_problemas_el_responsable_puede_reconectar(self):
        sesiones = [sesion(1, nombre='Ventas'), sesion(2, estado='desconectado', nombre='Soporte')]
        whatsapp = por_clave(self.redes(sesiones))['whatsapp']
        self.assertEqual((whatsapp['estado'], whatsapp['tono']), ('problema', 'error'))
        self.assertEqual(whatsapp['detalle'], '1 de 2 cuentas conectadas')
        self.assertEqual(whatsapp['caidas'], 1)
        self.assertEqual(whatsapp['accion']['texto'], 'Reconectar')
        self.assertTrue(whatsapp['accion']['url'].startswith('/whatsapp/sesiones/?criterio='))
        self.assertTrue(whatsapp['accion']['principal'])
        self.assertEqual([fila['nombre'] for fila in whatsapp['atencion']], ['Soporte'])

    def test_con_problemas_un_miembro_solo_puede_avisar(self):
        sesiones = [sesion(2, estado='error', dueno=OTRO)]
        whatsapp = por_clave(self.redes(sesiones))['whatsapp']
        self.assertEqual(whatsapp['estado'], 'problema')
        self.assertEqual(whatsapp['accion'], {'texto': 'Ver cuentas', 'url': '/whatsapp/sesiones/', 'principal': False})
        self.assertEqual(whatsapp['nota'], 'Avisa al responsable de la cuenta.')

    def test_miembro_sin_tablero_no_recibe_enlaces(self):
        sesiones = [sesion(2, estado='desconectado', dueno=OTRO)]
        whatsapp = por_clave(self.redes(sesiones, permitidas={'/conversaciones/'}))['whatsapp']
        self.assertIsNone(whatsapp['accion'])
        self.assertEqual(whatsapp['nota'], 'Avisa al responsable de la cuenta.')

    def test_sin_terminar_y_en_pausa(self):
        redes = por_clave(self.redes([sesion(1, 'instagram', estado='pendiente'),
                                      sesion(2, 'messenger', activo=False)]))
        self.assertEqual(redes['instagram']['estado'], 'pendiente')
        self.assertEqual(redes['instagram']['accion']['texto'], 'Terminar de conectar')
        self.assertEqual(redes['facebook']['estado'], 'pausada')
        self.assertEqual(redes['facebook']['accion']['texto'], 'Reactivar')
        self.assertEqual(redes['facebook']['detalle'], '0 de 1 cuenta conectada')

    def test_una_pausada_no_convierte_en_problema_a_una_red_conectada(self):
        whatsapp = por_clave(self.redes([sesion(1), sesion(2, activo=False)]))['whatsapp']
        self.assertEqual(whatsapp['estado'], 'conectada')
        self.assertEqual(whatsapp['caidas'], 0)
        self.assertEqual(whatsapp['detalle'], '1 de 2 cuentas conectadas')


class GuiaPuestaEnMarchaTest(SimpleTestCase):
    def guia(self, sesiones=(), permitidas=PANTALLAS, senales=None, configuracion=None, quien=YO):
        return inicio.guia_puesta_en_marcha(usuario(quien), list(sesiones), permitidas, configuracion or confi(),
                                            senales if senales is not None else {})

    def test_cuenta_nueva_ve_los_seis_pasos_sin_avance(self):
        guia = self.guia()
        self.assertEqual([paso['clave'] for paso in guia['pasos']],
                         ['canal', 'marca', 'asistente', 'contactos', 'difusion', 'equipo'])
        self.assertEqual([paso['numero'] for paso in guia['pasos']], [1, 2, 3, 4, 5, 6])
        self.assertEqual((guia['hechos'], guia['total'], guia['faltan'], guia['porcentaje']), (0, 6, 6, 0))
        self.assertFalse(guia['completa'])
        self.assertEqual(guia['siguiente']['clave'], 'canal')
        self.assertEqual(guia['siguiente']['accion'], {'texto': 'Conectar WhatsApp', 'url': '/whatsapp/sesiones/'})
        self.assertEqual(guia['siguiente']['alterna'], {'texto': 'Ver todas las redes', 'url': '#redes'})
        self.assertEqual([paso['es_siguiente'] for paso in guia['pasos']], [True, False, False, False, False, False])

    def test_cada_paso_trae_titulo_para_que_y_boton(self):
        for paso in self.guia()['pasos']:
            self.assertTrue(paso['titulo'] and paso['para_que'] and paso['icono'] and paso['en_frase'], paso['clave'])
            self.assertTrue(paso['accion']['texto'] and paso['accion']['url'], paso['clave'])

    def test_solo_ofrece_pasos_que_el_usuario_puede_abrir(self):
        guia = self.guia(permitidas={'/conversaciones/', '/crm/cliente/'})
        self.assertEqual(guia['pasos'], [])
        self.assertEqual((guia['total'], guia['porcentaje']), (0, 0))
        self.assertFalse(guia['completa'])
        self.assertIsNone(guia['siguiente'])

    def test_los_pasos_se_numeran_seguidos_aunque_falten_pantallas(self):
        guia = self.guia(permitidas={'/crm/perfil_empresa/', '/whatsapp/etiquetas/'})
        self.assertEqual([(paso['clave'], paso['numero']) for paso in guia['pasos']], [('marca', 1), ('contactos', 2)])
        self.assertEqual(guia['pasos'][1]['accion'], {'texto': 'Crear etiquetas', 'url': '/whatsapp/etiquetas/'})

    def test_todos_los_botones_llevan_a_pantallas_del_menu(self):
        permitidas = {'/whatsapp/sesiones/instagram/', '/crm/departamentos_chatbots/', '/whatsapp/secuencias/'}
        guia = self.guia(permitidas=permitidas)
        for paso in guia['pasos']:
            self.assertIn(paso['accion']['url'], permitidas, paso['clave'])
        self.assertEqual(por_clave(guia['pasos'])['canal']['accion']['texto'], 'Conectar Instagram')
        self.assertIsNone(por_clave(guia['pasos'])['canal']['alterna'])
        self.assertEqual(por_clave(guia['pasos'])['asistente']['accion']['texto'], 'Crear un flujo')
        self.assertEqual(por_clave(guia['pasos'])['difusion']['accion']['texto'], 'Crear una secuencia')

    def test_red_apagada_en_la_plataforma_no_se_ofrece_para_conectar(self):
        guia = self.guia(permitidas={'/whatsapp/sesiones/tiktok/'})
        self.assertEqual(guia['pasos'], [])

    def test_canal_hecho_con_una_cuenta_conectada(self):
        paso = por_clave(self.guia([sesion()])['pasos'])['canal']
        self.assertEqual(paso['estado'], 'hecho')
        self.assertEqual(paso['detalle'], 'Tienes 1 cuenta conectada.')
        self.assertEqual(paso['accion']['url'], '#redes')

    def test_canal_en_curso_si_la_cuenta_no_termino_de_conectar(self):
        paso = por_clave(self.guia([sesion(proveedor='instagram', estado='pendiente')])['pasos'])['canal']
        self.assertEqual(paso['estado'], 'en_curso')
        self.assertEqual(paso['accion'], {'texto': 'Terminar de conectar', 'url': '/whatsapp/sesiones/instagram/'})

    def test_canal_pausado_no_cuenta_como_conectado(self):
        paso = por_clave(self.guia([sesion(activo=False)])['pasos'])['canal']
        self.assertEqual(paso['estado'], 'en_curso')

    def test_marca_dice_lo_que_falta(self):
        paso = por_clave(self.guia(senales={'marca_nombre': True})['pasos'])['marca']
        self.assertEqual(paso['estado'], 'en_curso')
        self.assertEqual(paso['detalle'], 'Falta la descripción y el público objetivo.')
        self.assertEqual(paso['accion']['texto'], 'Completar el perfil')

    def test_marca_completa(self):
        senales = {'marca_nombre': True, 'marca_descripcion': True, 'marca_publico': True}
        paso = por_clave(self.guia(senales=senales)['pasos'])['marca']
        self.assertEqual(paso['estado'], 'hecho')
        self.assertEqual(paso['accion'], {'texto': 'Ver el perfil', 'url': '/crm/perfil_empresa/'})

    def test_asistente_hecho_por_agente_que_responde_en_un_canal(self):
        agente = SimpleNamespace(status=True)
        sesiones = [sesion(1, modo='ia', agente=agente), sesion(2)]
        paso = por_clave(self.guia(sesiones)['pasos'])['asistente']
        self.assertEqual(paso['estado'], 'hecho')
        self.assertEqual(paso['detalle'], 'Tu agente de IA responde en 1 de 2 cuentas.')

    def test_asistente_no_cuenta_un_agente_dado_de_baja(self):
        sesiones = [sesion(1, modo='ia', agente=SimpleNamespace(status=False))]
        self.assertEqual(por_clave(self.guia(sesiones)['pasos'])['asistente']['estado'], 'pendiente')

    def test_asistente_hecho_por_agente_flujo_o_automatizacion_creados(self):
        for senal in ('agentes', 'flujos', 'automatizaciones'):
            paso = por_clave(self.guia(senales={senal: True})['pasos'])['asistente']
            self.assertEqual(paso['estado'], 'hecho', senal)
            self.assertEqual(paso['accion']['texto'], 'Revisar el asistente', senal)

    def test_contactos_hecho_con_contactos_o_con_etiquetas(self):
        self.assertEqual(por_clave(self.guia(senales={'contactos': True})['pasos'])['contactos']['estado'], 'hecho')
        self.assertEqual(por_clave(self.guia(senales={'etiquetas': True})['pasos'])['contactos']['estado'], 'hecho')
        self.assertEqual(por_clave(self.guia()['pasos'])['contactos']['estado'], 'pendiente')

    def test_difusion_se_cumple_con_campana_o_secuencia(self):
        self.assertEqual(por_clave(self.guia(senales={'campanas': True})['pasos'])['difusion']['estado'], 'hecho')
        self.assertEqual(por_clave(self.guia(senales={'secuencias': True})['pasos'])['difusion']['estado'], 'hecho')

    def test_difusion_no_se_ofrece_solo_con_publicaciones(self):
        guia = self.guia(permitidas={'/instagram/publicaciones/', '/facebook/publicaciones/'})
        self.assertNotIn('difusion', por_clave(guia['pasos']))

    def test_equipo_necesita_un_tablero_de_sesiones(self):
        guia = self.guia(permitidas=PANTALLAS - {'/whatsapp/sesiones/', '/whatsapp/sesiones/instagram/', '/whatsapp/sesiones/facebook/',
                                                 '/whatsapp/sesiones/tiktok/'})
        self.assertNotIn('equipo', por_clave(guia['pasos']))
        self.assertNotIn('canal', por_clave(guia['pasos']))

    def test_equipo_lleva_al_tablero_de_una_red_con_cuentas(self):
        paso = por_clave(self.guia([sesion(proveedor='instagram')])['pasos'])['equipo']
        self.assertEqual(paso['accion'], {'texto': 'Sumar a mi equipo', 'url': '/whatsapp/sesiones/instagram/'})

    def test_equipo_hecho_con_miembros_y_reparto(self):
        sesiones = [sesion(1, reparto=True), sesion(2)]
        paso = por_clave(self.guia(sesiones, senales={'miembros': True})['pasos'])['equipo']
        self.assertEqual(paso['estado'], 'hecho')
        self.assertIn('reparto automático está activo en 1 cuenta', paso['detalle'])

    def test_equipo_sin_redes_explica_que_va_primero(self):
        paso = por_clave(self.guia()['pasos'])['equipo']
        self.assertEqual(paso['estado'], 'pendiente')
        self.assertIn('Primero conecta una red', paso['detalle'])

    def test_a_medio_configurar_apunta_al_primer_pendiente(self):
        senales = {'marca_nombre': True, 'marca_descripcion': True, 'marca_publico': True, 'contactos': True}
        guia = self.guia([sesion()], senales=senales)
        self.assertEqual((guia['hechos'], guia['total'], guia['porcentaje']), (3, 6, 50))
        self.assertEqual(guia['siguiente']['clave'], 'asistente')
        self.assertFalse(guia['completa'])

    def test_completa_cuando_todo_esta_hecho(self):
        guia = self.guia([sesion()], senales=SENALES_COMPLETAS)
        self.assertEqual((guia['hechos'], guia['total'], guia['faltan'], guia['porcentaje']), (6, 6, 0, 100))
        self.assertTrue(guia['completa'])
        self.assertIsNone(guia['siguiente'])
        self.assertFalse(any(paso['es_siguiente'] for paso in guia['pasos']))

    def test_con_senales_no_consulta_la_base(self):
        with mock.patch.object(inicio, '_senales_del_equipo') as consulta:
            self.guia(senales={})
        consulta.assert_not_called()

    def test_sin_senales_hace_una_sola_consulta(self):
        with mock.patch.object(inicio, '_senales_del_equipo', return_value={}) as consulta:
            inicio.guia_puesta_en_marcha(usuario(), [], PANTALLAS, confi())
        consulta.assert_called_once()


class SenalesDelEquipoTest(SimpleTestCase):
    def test_la_consulta_es_una_sola_y_se_limita_al_equipo(self):
        consulta = inicio._consulta_de_senales(YO, [11, 12])
        sql = str(consulta.query)
        self.assertEqual(sql.count('EXISTS'), len(inicio.SENALES))
        self.assertEqual(sorted(consulta.query.annotations), sorted(f'tiene_{clave}' for clave in inicio.SENALES))
        self.assertIn('IN (11, 12)', sql)

    def test_sin_sesiones_no_mira_tablas_del_equipo(self):
        consulta = inicio._consulta_de_senales(YO, [])
        sql = str(consulta.query)
        for clave in inicio.SENALES_DE_SESION:
            self.assertNotIn(f'tiene_{clave}', consulta.query.annotations)
        self.assertNotIn('whatsapp_contacto', sql)
        self.assertNotIn('whatsapp_campana', sql)

    def test_sin_sesiones_las_senales_del_equipo_quedan_en_falso(self):
        fila = {f'tiene_{clave}': True for clave in inicio.SENALES if clave not in inicio.SENALES_DE_SESION}
        consulta = mock.Mock()
        consulta.first.return_value = fila
        with mock.patch.object(inicio, '_consulta_de_senales', return_value=consulta):
            senales = inicio._senales_del_equipo(usuario(), [])
        self.assertEqual(set(senales), set(inicio.SENALES))
        self.assertFalse(any(senales[clave] for clave in inicio.SENALES_DE_SESION))
        self.assertTrue(senales['etiquetas'])

    def test_usuario_sin_fila_da_todo_en_falso(self):
        consulta = mock.Mock()
        consulta.first.return_value = None
        with mock.patch.object(inicio, '_consulta_de_senales', return_value=consulta):
            senales = inicio._senales_del_equipo(usuario(), [sesion()])
        self.assertEqual(senales, {clave: False for clave in inicio.SENALES})


class UrgentesDelEquipoTest(SimpleTestCase):
    def urgentes(self, sesiones=(), servicios=None, etapas=(), datos=None, permitidas=PANTALLAS, quien=YO):
        redes = inicio.redes_del_equipo(usuario(quien), list(sesiones), permitidas, confi())
        return inicio.urgentes_del_equipo(redes, servicios or {'pasarela': None}, list(etapas), datos, permitidas)

    def test_sin_nada_urgente_la_lista_queda_vacia(self):
        self.assertEqual(self.urgentes([sesion()], datos=pendientes(abiertas=4, tuyas=4, por_vencer=0)), [])

    def test_red_caida_para_el_responsable(self):
        urgente = self.urgentes([sesion(1), sesion(2, estado='desconectado')])[0]
        self.assertEqual((urgente['clave'], urgente['cifra']), ('red_whatsapp', 1))
        self.assertEqual(urgente['texto'], 'cuenta de WhatsApp sin conexión')
        self.assertEqual(urgente['accion']['texto'], 'Reconectar')

    def test_red_caida_para_un_miembro_no_ofrece_reconectar(self):
        urgente = self.urgentes([sesion(2, estado='error', dueno=OTRO), sesion(3, estado='error', dueno=OTRO)])[0]
        self.assertEqual(urgente['cifra'], 2)
        self.assertEqual(urgente['texto'], 'cuentas de WhatsApp sin conexión')
        self.assertIsNone(urgente['accion'])
        self.assertEqual(urgente['nota'], 'Avisa al responsable de la cuenta.')

    def test_conexion_por_qr_sin_senal_solo_si_esta_en_uso(self):
        en_uso = self.urgentes(servicios={'pasarela': {'viva': False, 'en_uso': True}})
        self.assertEqual([u['clave'] for u in en_uso], ['pasarela'])
        self.assertEqual(self.urgentes(servicios={'pasarela': {'viva': False, 'en_uso': False}}), [])
        self.assertEqual(self.urgentes(servicios={'pasarela': {'viva': True, 'en_uso': True}}), [])

    def test_conversaciones_sin_asignar_y_por_vencer(self):
        claves = por_clave(self.urgentes(datos=pendientes(abiertas=9, sin_asignar=3, por_vencer=1)))
        self.assertEqual(claves['sin_asignar']['cifra'], 3)
        self.assertEqual(claves['sin_asignar']['texto'], 'conversaciones sin asignar')
        self.assertEqual(claves['sin_asignar']['accion'], {'texto': 'Abrir la bandeja', 'url': '/conversaciones/'})
        self.assertEqual(claves['por_vencer']['texto'], 'conversación por vencer la ventana de 24 h')
        self.assertEqual(claves['por_vencer']['accion']['url'], '/whatsapp/conversaciones/?por_caducar=1')

    def test_sin_asignar_usa_la_bandeja_de_la_red_si_no_hay_otra(self):
        datos = pendientes(sin_asignar=2, por_canal=[
            {'nombre': 'WhatsApp', 'sin_asignar': 0, 'url': '/whatsapp/conversaciones/'},
            {'nombre': 'Instagram', 'sin_asignar': 2, 'url': '/instagram/conversaciones/'},
        ])
        urgente = por_clave(self.urgentes(datos=datos, permitidas={'/instagram/conversaciones/'}))['sin_asignar']
        self.assertEqual(urgente['accion']['url'], '/instagram/conversaciones/')

    def test_sin_asignar_sin_bandeja_en_el_menu_no_enlaza(self):
        urgente = por_clave(self.urgentes(datos=pendientes(sin_asignar=1), permitidas=set()))['sin_asignar']
        self.assertIsNone(urgente['accion'])
        self.assertEqual(urgente['texto'], 'conversación sin asignar')

    def test_campanas_con_error_son_urgentes_y_las_plantillas_rechazadas_no(self):
        etapas = [
            etapa('planificacion', [{'etiqueta': 'Plantillas de Meta', 'valor': '1 rechazada', 'tono': 'error',
                                     'detalle': ''}]),
            etapa('publicacion', [{'etiqueta': 'Campañas programadas', 'valor': '4', 'tono': 'ok', 'detalle': ''},
                                  {'etiqueta': 'Pausadas o con errores', 'valor': '2', 'tono': 'error',
                                   'detalle': ''}]),
        ]
        urgentes = self.urgentes(etapas=etapas)
        self.assertEqual([u['clave'] for u in urgentes], ['campanas'])
        self.assertEqual((urgentes[0]['cifra'], urgentes[0]['texto']), (2, 'campañas pausadas o con errores'))
        self.assertEqual(urgentes[0]['accion'], {'texto': 'Revisar campañas', 'url': '/whatsapp/campanas/'})

    def test_campana_con_error_sin_la_pantalla_no_enlaza(self):
        etapas = [etapa('publicacion', [{'etiqueta': 'Pausadas o con errores', 'valor': '1', 'tono': 'error',
                                         'detalle': ''}])]
        urgente = self.urgentes(etapas=etapas, permitidas={'/conversaciones/'})[0]
        self.assertEqual(urgente['texto'], 'campaña pausada o con errores')
        self.assertIsNone(urgente['accion'])

    def test_un_aviso_que_no_es_error_no_es_urgente(self):
        etapas = [etapa('planificacion', [{'etiqueta': 'Perfil de tu marca', 'valor': 'Incompleto', 'tono': 'aviso',
                                           'detalle': ''}])]
        self.assertEqual(self.urgentes(etapas=etapas), [])

    def test_lo_que_impide_trabajar_va_primero(self):
        urgentes = self.urgentes(
            [sesion(2, estado='desconectado')], servicios={'pasarela': {'viva': False, 'en_uso': True}},
            etapas=[etapa('publicacion', [{'etiqueta': 'Pausadas o con errores', 'valor': '1', 'tono': 'error',
                                           'detalle': ''}])],
            datos=pendientes(sin_asignar=1, por_vencer=2),
        )
        self.assertEqual([u['clave'] for u in urgentes],
                         ['red_whatsapp', 'pasarela', 'por_vencer', 'sin_asignar', 'campanas'])


class BloquesDeEtapasTest(SimpleTestCase):
    def test_seguimiento_toma_sus_cifras_de_los_pendientes(self):
        datos = pendientes(abiertas=14, sin_asignar=3, tuyas=5, por_vencer=2, por_canal=[{'nombre': 'WhatsApp'}])
        bloque = inicio.bloques_de_etapas([etapa('seguimiento')], datos)[0]
        self.assertEqual([(c['valor'], c['etiqueta'], c['tono']) for c in bloque['cifras']], [
            (14, 'Conversaciones abiertas', 'neutro'), (3, 'Sin asignar', 'aviso'), (5, 'Asignadas a ti', 'neutro'),
            (2, 'Por vencer la ventana de 24 h', 'aviso'),
        ])
        self.assertEqual(bloque['cifras'][3]['url'], '/whatsapp/conversaciones/?por_caducar=1')
        self.assertEqual(bloque['bandejas'], [{'nombre': 'WhatsApp'}])
        self.assertEqual(bloque['icono'], 'fa fa-comments')

    def test_sin_sesiones_meta_no_hay_cifra_de_ventana(self):
        bloque = inicio.bloques_de_etapas([etapa('seguimiento')], pendientes(abiertas=2, tuyas=2))[0]
        self.assertEqual(len(bloque['cifras']), 3)
        self.assertTrue(all(c['tono'] == 'neutro' and c['url'] == '' for c in bloque['cifras']))

    def test_sin_conversaciones_abiertas_no_se_pintan_ceros(self):
        bloque = inicio.bloques_de_etapas([etapa('seguimiento')], pendientes(por_vencer=0))[0]
        self.assertEqual(bloque['cifras'], [])
        self.assertEqual(bloque['bandejas'], [])

    def test_los_items_se_parten_en_cifra_y_unidad(self):
        items = [{'etiqueta': 'Perfil de tu marca', 'valor': 'Incompleto', 'tono': 'aviso', 'detalle': 'Falta el nombre'},
                 {'etiqueta': 'Plantillas de Meta', 'valor': '2 aprobadas', 'tono': 'ok', 'detalle': ''},
                 {'etiqueta': 'Plantillas de Meta', 'valor': 'Ninguna todavía', 'tono': 'neutro', 'detalle': ''}]
        cifras = inicio.bloques_de_etapas([etapa('planificacion', items)], None)[0]['cifras']
        self.assertEqual([(c['valor'], c['unidad'], c['es_palabra']) for c in cifras],
                         [('Incompleto', '', True), (2, 'aprobadas', False), ('Ninguna todavía', '', True)])
        self.assertEqual(cifras[0]['detalle'], 'Falta el nombre')

    def test_cada_etapa_lleva_su_icono_y_tres_accesos(self):
        bloques = inicio.bloques_de_etapas([etapa('planificacion'), etapa('publicacion'), etapa('seguimiento')], None)
        self.assertEqual([b['icono'] for b in bloques], ['fa fa-lightbulb', 'fa fa-paper-plane', 'fa fa-comments'])
        self.assertTrue(all(len(b['enlaces']) == 3 for b in bloques))
        self.assertEqual(bloques[2]['cifras'], [])

    def test_sin_etapas_no_hay_bloques(self):
        self.assertEqual(inicio.bloques_de_etapas([], None), [])


class InicioDelEquipoTest(SimpleTestCase):
    def datos(self, sesiones=(), permitidas=PANTALLAS, senales=None, etapas=None, datos=None, servicios=None):
        etapas = [etapa('planificacion'), etapa('publicacion'), etapa('seguimiento')] if etapas is None else etapas
        return inicio.inicio_del_equipo(usuario(), list(sesiones), permitidas, confi(),
                                        servicios or {'pasarela': None}, etapas, datos, senales or {})

    def test_cuenta_nueva_invita_a_seguir_la_guia(self):
        datos = self.datos(datos=pendientes())
        self.assertIn('Sigue la guía', datos['frase'])
        self.assertEqual(datos['accion'], {'texto': 'Conectar WhatsApp', 'url': '/whatsapp/sesiones/'})
        self.assertEqual(datos['secundaria'], {'texto': 'Ver la guía', 'url': '#guia'})
        self.assertIn('Conecta las redes', datos['redes_frase'])
        self.assertEqual(datos['urgentes'], [])

    def test_a_medio_configurar_dice_el_avance_y_lo_siguiente(self):
        senales = {'marca_nombre': True, 'marca_descripcion': True, 'marca_publico': True}
        datos = self.datos([sesion()], senales=senales, datos=pendientes())
        self.assertEqual(datos['frase'],
                         'Llevas 2 de 6 pasos de tu puesta en marcha. Lo siguiente es activar un agente de IA o un flujo.')
        self.assertEqual(datos['accion']['texto'], 'Crear un agente de IA')

    def test_equipo_completo_pasa_al_trabajo_del_dia(self):
        datos = self.datos([sesion()], senales=SENALES_COMPLETAS, datos=pendientes(abiertas=14, tuyas=5))
        self.assertTrue(datos['guia']['completa'])
        self.assertEqual(datos['frase'],
                         'Tu espacio está en marcha: 14 conversaciones abiertas te esperan, 5 asignadas a ti.')
        self.assertEqual(datos['accion'], {'texto': 'Acción de seguimiento', 'url': '/seguimiento/'})
        self.assertEqual(datos['secundaria'], {'texto': 'Acción de planificacion', 'url': '/planificacion/'})
        self.assertEqual(datos['redes_frase'], 'Tu equipo usa 1 red y está en línea.')

    def test_una_sola_conversacion_va_en_singular(self):
        datos = self.datos([sesion()], senales=SENALES_COMPLETAS, datos=pendientes(abiertas=1, tuyas=1))
        self.assertEqual(datos['frase'], 'Tu espacio está en marcha: 1 conversación abierta te espera, 1 asignada a ti.')

    def test_sin_conversaciones_abiertas(self):
        datos = self.datos([sesion()], senales=SENALES_COMPLETAS, datos=pendientes())
        self.assertIn('no hay conversaciones abiertas', datos['frase'])

    def test_lo_urgente_manda_en_la_frase(self):
        datos = self.datos([sesion(estado='desconectado')], datos=pendientes(sin_asignar=2))
        self.assertEqual(len(datos['urgentes']), 2)
        self.assertEqual(datos['redes_frase'], 'Tu equipo usa 1 red y 1 necesita atención.')
        self.assertEqual(datos['frase'], 'Hoy hay 2 asuntos que no pueden esperar. Empieza por ahí.')

    def test_un_solo_urgente_va_en_singular(self):
        datos = self.datos([sesion()], senales=SENALES_COMPLETAS, datos=pendientes(sin_asignar=2))
        self.assertEqual(datos['frase'], 'Hoy hay 1 asunto que no puede esperar. Empieza por ahí.')

    def test_asesor_sin_pasos_ni_seguimiento_no_rompe(self):
        datos = self.datos(permitidas={'/crm/cliente/'}, etapas=[])
        self.assertEqual(datos['guia']['total'], 0)
        self.assertIsNone(datos['accion'])
        self.assertIsNone(datos['secundaria'])
        self.assertEqual(datos['frase'], 'Este es tu trabajo de hoy, de la planificación al seguimiento.')


class ConexionesDePlataformaTest(SimpleTestCase):
    def setUp(self):
        parche = mock.patch.object(inicio, '_ruta_existe', return_value=True)
        parche.start()
        self.addCleanup(parche.stop)

    def test_sin_el_modulo_invita_a_configurar(self):
        with mock.patch.dict(sys.modules, {'seguridad.conexiones': None}):
            datos = inicio.conexiones_de_plataforma()
        self.assertFalse(datos['disponible'])
        self.assertEqual(datos['lista'], [])
        self.assertEqual(datos['url'], '/seguridad/conexiones/')

    def test_sin_la_ruta_no_ofrece_un_enlace_roto(self):
        with mock.patch.dict(sys.modules, {'seguridad.conexiones': None}), \
                mock.patch.object(inicio, '_ruta_existe', return_value=False):
            self.assertEqual(inicio.conexiones_de_plataforma()['url'], '')

    def _con_modulo(self, resumen):
        modulo = SimpleNamespace(resumen_conexiones=resumen)
        return mock.patch.dict(sys.modules, {'seguridad.conexiones': modulo})

    def test_con_el_modulo_resume_que_hay_y_que_falta(self):
        crudas = [
            {'clave': 'whatsapp', 'nombre': 'WhatsApp', 'estado': 'lista', 'detalle': 'App y secreto cargados',
             'url': '/seguridad/conexiones/?red=whatsapp'},
            {'clave': 'tiktok', 'nombre': 'TikTok', 'estado': 'incompleta', 'detalle': 'Falta el secreto', 'url': ''},
            {'clave': 'linkedin', 'nombre': 'LinkedIn', 'estado': 'sin_configurar', 'detalle': '', 'url': ''},
            {'clave': 'nueva', 'nombre': 'Red nueva', 'estado': 'algo_raro'},
        ]
        with self._con_modulo(lambda: crudas):
            datos = inicio.conexiones_de_plataforma()
        self.assertTrue(datos['disponible'])
        self.assertEqual((datos['listas'], datos['incompletas'], datos['faltan'], datos['total']), (1, 1, 2, 4))
        claves = por_clave(datos['lista'])
        self.assertEqual((claves['whatsapp']['estado_texto'], claves['whatsapp']['tono']), ('Lista', 'ok'))
        self.assertEqual(claves['whatsapp']['icono'], 'fab fa-whatsapp')
        self.assertEqual(claves['nueva']['estado'], 'sin_configurar')
        self.assertEqual(claves['nueva']['icono'], 'fa fa-plug')
        self.assertEqual(claves['nueva']['url'], '')

    def test_si_el_modulo_falla_no_rompe_el_inicio(self):
        def falla():
            raise RuntimeError('sin base')
        with self._con_modulo(falla), self.assertLogs('seguridad.funciones_inicio_v2', level='ERROR'):
            datos = inicio.conexiones_de_plataforma()
        self.assertFalse(datos['disponible'])

    def test_lista_vacia_se_trata_como_sin_configurar(self):
        with self._con_modulo(lambda: []):
            self.assertFalse(inicio.conexiones_de_plataforma()['disponible'])


class InicioDePlataformaTest(SimpleTestCase):
    SERVICIOS = [
        {'clave': 'bd', 'nombre': 'Base de datos', 'ok': True, 'detalle': 'Responde'},
        {'clave': 'pasarela', 'nombre': 'Pasarela', 'ok': False, 'detalle': 'No responde'},
        {'clave': 'tika', 'nombre': 'Tika', 'ok': None, 'detalle': 'Desactivado'},
    ]
    ACTIVIDAD = {'redes': [], 'en_espera': 4}

    def datos(self, servicios=None, conexiones=None, permitidas=frozenset()):
        conexiones = conexiones or {'disponible': False, 'lista': [], 'listas': 0, 'incompletas': 0, 'faltan': 0,
                                    'total': 0, 'url': ''}
        with mock.patch.object(inicio, 'conexiones_de_plataforma', return_value=conexiones), \
                mock.patch.object(inicio, 'actividad_de_plataforma', return_value=self.ACTIVIDAD):
            return inicio.inicio_de_plataforma(servicios or self.SERVICIOS, {}, {'total': 12}, permitidas)

    def test_cuenta_servicios_por_estado(self):
        datos = self.datos()
        self.assertEqual((datos['en_linea'], datos['caidos'], datos['sin_configurar'], datos['total']), (1, 1, 1, 3))
        self.assertEqual([s['icono'] for s in datos['servicios']], ['fa fa-database', 'fa fa-qrcode', 'fa fa-file-lines'])
        self.assertEqual(datos['frase'], '1 servicio no responde. Revísalo antes de seguir.')
        self.assertEqual(datos['fallos'], 12)

    def test_con_todo_en_linea_avisa_de_las_conexiones_que_faltan(self):
        en_linea = [{'clave': 'bd', 'nombre': 'Base de datos', 'ok': True, 'detalle': ''}]
        conexiones = {'disponible': True, 'lista': [{}], 'listas': 1, 'incompletas': 1, 'faltan': 1, 'total': 3, 'url': ''}
        datos = self.datos(en_linea, conexiones)
        self.assertEqual(datos['frase'], 'Los servicios responden. Faltan 2 conexiones por dejar listas.')

    def test_enlace_a_cuentas_en_espera_solo_con_la_pantalla_en_el_menu(self):
        self.assertEqual(self.datos()['url_en_espera'], '')
        self.assertEqual(self.datos(permitidas={'/autenticacion/personas/'})['url_en_espera'],
                         '/autenticacion/personas/')
