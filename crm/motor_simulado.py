"""Turno de prueba del flujo tradicional sin efectos reales.

Lo usa "Probar" (`view_prueba_chatbot.py`). Corre el mismo `MotorFlujo` que atiende a los clientes, con estas garantías:

- Nada sale a WhatsApp ni a otra red: `ServicioSimulado` reemplaza al servicio y solo anota lo que se habría enviado.
- No quedan contactos, conversaciones, mensajes, trazas, turnos de agenda ni ejecuciones de automatizaciones: el turno
  corre dentro de una transacción que se revierte siempre. El contacto, la conversación y el estado de prueba se crean
  con `bulk_create`, que no dispara señales.
- No se asigna ni se avisa a ningún asesor: `_auto_asignar` solo consulta a quién le tocaría (`candidatos_ordenados`,
  de solo lectura).
- No hay llamadas HTTP ni funciones internas: se simulan y la traza lo dice. Tampoco se envían correos (`skip_side_effects`
  y `_avisar_excepcion`). Desde el editor, una llamada HTTP puede ser real solo si la persona la confirma para ese paso
  y ese mensaje (`http_reales`); cada llamada simulada queda en `http_pendientes` para ofrecer esa confirmación.
- Desde el editor se puede forzar el departamento (la copia de borrador o el real) y la salida del paso Horario.

El estado entre mensajes (departamento, paso actual, variables e intentos) lo guarda quien llama, en la sesión de Django
del usuario, y vuelve en el siguiente turno.
"""
import logging
import time
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from crm.models import EstadoFlujoChatbot, OpcionDepartamentoChatBot
from crm.motor_flujo_chatbot import MotorFlujo

logger = logging.getLogger(__name__)

HTTP_REAL_TIMEOUT_MAX_SEG = 10
CAMPOS_ESTADO = ('departamento_id', 'nodo_actual_id', 'variables', 'intentos', 'finalizado', 'en_handoff')


class ServicioSimulado:
    """Reemplazo del servicio de WhatsApp: anota cada envío y responde como si hubiera salido."""

    def __init__(self):
        self.enviados = []

    def _anotar(self, tipo, **datos):
        self.enviados.append({'tipo': tipo, **datos})
        return {'success': True, 'message_id': f'prueba_{len(self.enviados)}'}

    def send_text_message(self, session_id, to, texto, conversacion_id=None, *args, **kwargs):
        return self._anotar('texto', texto=texto)

    def send_interactive_buttons(self, *args, **kwargs):
        return self._anotar('botones', botones=_titulos(kwargs.get('buttons') or _buscar_lista(args)))

    def send_interactive_list(self, *args, **kwargs):
        return self._anotar('lista', botones=_titulos(kwargs.get('rows') or kwargs.get('sections') or _buscar_lista(args)))

    def send_interactive_cta_url(self, *args, **kwargs):
        return self._anotar('enlace', url=kwargs.get('url', ''))


def _buscar_lista(args):
    return next((a for a in args if isinstance(a, list)), [])


def _titulos(opciones):
    titulos = []
    for o in opciones or []:
        if isinstance(o, dict):
            for fila in (o.get('rows') or [o]):
                titulos.append(str(fila.get('title') or (fila.get('reply') or {}).get('title') or ''))
    return [t for t in titulos if t]


class MotorSimulado(MotorFlujo):
    def __init__(self, *args, departamento=None, horario=None, http_reales=(), **kwargs):
        kwargs['skip_side_effects'] = True
        super().__init__(*args, **kwargs)
        self.departamento_forzado = departamento
        self.horario_forzado = horario if horario in ('dentro', 'fuera') else None
        self.http_reales = set(http_reales or ())
        self.http_pendientes = []

    def _elegir_departamento(self):
        if self.departamento_forzado is not None:
            return self.departamento_forzado
        return super()._elegir_departamento()

    def _salida_horario(self, nodo):
        if not self.horario_forzado:
            return super()._salida_horario(nodo)
        etiqueta = 'en_horario' if self.horario_forzado == 'dentro' else 'fuera_horario'
        self._trace('horario', ('En horario' if etiqueta == 'en_horario' else 'Fuera de horario') + ' (hora simulada)',
                    True, {'nodo_id': nodo.id, 'salida': etiqueta})
        return etiqueta

    def _persistir_mensaje_saliente(self, texto, response=None):
        return None

    def _traza_db(self, etapa_db, label, ok, detalle=None, latencia_ms=None):
        self._trace('traza', label, ok, {'etapa': etapa_db})

    def _programar_espera(self, siguiente, segundos):
        self._trace('espera', f'Espera de {segundos} s antes de "{siguiente.nombre}" (en la prueba no se espera)',
                    True, {'segundos': segundos, 'siguiente_id': siguiente.id})
        return False

    def _llamar_http(self, nodo, contexto, traza_extra):
        if nodo.id in self.http_reales:
            self._trace('http_real', f'Llamada HTTP REAL en "{nodo.nombre}" (confirmada por quien prueba)', True,
                        {'nodo_id': nodo.id})
            cfg = dict(nodo.config or {})
            endpoint = getattr(nodo, 'endpoint', None)
            try:
                actual = int(cfg.get('timeout_seg') or getattr(endpoint, 'timeout_seg', 0) or 15)
            except (TypeError, ValueError):
                actual = 15
            cfg['timeout_seg'] = max(1, min(actual, HTTP_REAL_TIMEOUT_MAX_SEG))
            nodo.config = cfg
            return super()._llamar_http(nodo, contexto, traza_extra)
        endpoint = getattr(nodo, 'endpoint', None)
        self.http_pendientes.append({'nodo_id': nodo.id, 'nombre': nodo.nombre,
                                     'destino': getattr(endpoint, 'base_url', '') or ''})
        self._trace('http_simulado', f'Llamada HTTP simulada en "{nodo.nombre}": no se llamó a la API', True,
                    {'nodo_id': nodo.id})
        return 'ok', {}, 0, ''

    def _llamar_funcion(self, fn, nodo, cfg):
        self._trace('funcion_simulada', f'Función interna simulada en "{nodo.nombre}": no se ejecutó', True,
                    {'nodo_id': nodo.id, 'funcion': cfg.get('funcion_codigo', '')})
        return {'etiqueta': 'ok', 'body': {}, 'status': 0}

    def _auto_asignar(self, conversacion, **kwargs):
        candidato = None
        try:
            from crm.helpers_asignacion import candidatos_ordenados
            candidatos = candidatos_ordenados(conversacion, solo_usuarios=kwargs.get('solo_usuarios'))
            candidato = candidatos[0][0] if candidatos else None
        except Exception:
            logger.exception('No se pudo calcular el asesor de la prueba')
        nombre = (candidato.get_full_name() or candidato.username) if candidato else ''
        self._trace('asignacion_simulada',
                    f'Se asignaría a {nombre} (prueba: no se asignó ni se avisó)' if candidato
                    else 'No hay asesor disponible (prueba: no se asignó ni se avisó)',
                    bool(candidato), {'motivo': kwargs.get('motivo', '')})
        return candidato

    def _avisar_excepcion(self, *args, **kwargs):
        self._trace('excepcion_simulada', 'Error en el paso (prueba: no se envió correo)', False,
                    {'etapa': kwargs.get('etapa', '')})


class _Revertir(Exception):
    pass


def _estado_limpio(estado_guardado, departamentos_ids):
    datos = dict(estado_guardado or {})
    if datos.get('departamento_id') not in departamentos_ids:
        return {}
    nodo_id = datos.get('nodo_actual_id')
    if nodo_id and not OpcionDepartamentoChatBot.objects.filter(
            pk=nodo_id, status=True, departamento_id=datos['departamento_id']).exists():
        datos['nodo_actual_id'] = None
    return {k: datos.get(k) for k in CAMPOS_ESTADO}


def ejecutar_turno_prueba(sesion, usuario, texto, estado_guardado=None, boton_id='', departamento=None, horario=None,
                          http_reales=()):
    """Corre un mensaje de prueba y devuelve lo que habría pasado. No deja nada escrito en la base.

    `departamento` fuerza el flujo a probar (desde el editor, la copia de borrador; hay que llamar dentro de
    `con_borradores()`). `horario` ('dentro' | 'fuera') fuerza la salida del paso Horario. `http_reales` son los id de
    pasos HTTP cuya llamada real confirmó la persona para este mensaje."""
    from whatsapp.models import Contacto, ConversacionWhatsApp

    if departamento is not None:
        departamentos_ids = {departamento.id}
    else:
        departamentos_ids = set(sesion.departamentos.filter(status=True).values_list('id', flat=True))
        if sesion.departamento_default_id:
            departamentos_ids.add(sesion.departamento_default_id)
    previo = _estado_limpio(estado_guardado, departamentos_ids)
    numero = f'__prueba_usuario{usuario.id}_cuenta{sesion.id}'
    resultado = {}
    t0 = time.time()
    try:
        with transaction.atomic():
            contacto = Contacto(sesion=sesion, from_number=numero, contacto_numero=numero, numero_telefono='',
                                contacto_nombre=(usuario.get_full_name() or usuario.username or 'Prueba'),
                                estado='activo')
            Contacto.objects.bulk_create([contacto])
            conversacion = ConversacionWhatsApp(contacto=contacto, ai_activo=True, fromMe=False,
                                                fecha_hora_expira=timezone.now() + timedelta(hours=2),
                                                proveedor_atencion=getattr(sesion, 'proveedor', '') or '')
            ConversacionWhatsApp.objects.bulk_create([conversacion])
            estado = EstadoFlujoChatbot(conversacion=conversacion, variables=previo.get('variables') or {},
                                        departamento_id=previo.get('departamento_id') or getattr(departamento, 'id', None),
                                        nodo_actual_id=previo.get('nodo_actual_id'),
                                        intentos=previo.get('intentos') or 0,
                                        finalizado=bool(previo.get('finalizado')),
                                        en_handoff=bool(previo.get('en_handoff')))
            EstadoFlujoChatbot.objects.bulk_create([estado])
            estado = EstadoFlujoChatbot.objects.get(conversacion=conversacion)
            servicio = ServicioSimulado()
            motor = MotorSimulado(sesion, conversacion, contacto, texto, estado, servicio, boton_id=boton_id,
                                  departamento=departamento, horario=horario, http_reales=http_reales)
            error = ''
            if estado.en_handoff:
                motor._trace('handoff', 'La conversación ya pasó a un asesor: reinicia la prueba para seguir', True)
            else:
                if estado.finalizado:
                    estado.reset()
                    estado.save()
                try:
                    motor.ejecutar()
                except Exception as exc:
                    logger.exception('Motor de prueba falló cuenta=%s', sesion.id)
                    error = str(exc)[:400]
                    motor._trace('excepcion', f'Excepción no controlada: {exc.__class__.__name__}', False,
                                 {'error': error})
            estado.refresh_from_db()
            resultado = {
                'respuestas': list(motor.respuestas),
                'enviados': servicio.enviados,
                'handoff': bool(motor.handoff or estado.en_handoff),
                'finalizado': bool(motor.finalizado),
                'error_motor': error,
                'timeline': motor.trace,
                'http_pendientes': motor.http_pendientes,
                'ruta': [t['detalle'].get('nodo_id') for t in motor.trace
                         if t['etapa'] in ('nodo_procesar', 'nodo_pide_input') and t['detalle'].get('nodo_id')],
                'estado': {k: getattr(estado, k) for k in CAMPOS_ESTADO},
                'nodo_actual': ({'id': estado.nodo_actual.id, 'nombre': estado.nodo_actual.nombre,
                                 'tipo': estado.nodo_actual.tipo_nodo} if estado.nodo_actual_id else None),
            }
            raise _Revertir
    except _Revertir:
        pass
    resultado['latencia_ms'] = int((time.time() - t0) * 1000)
    return resultado
