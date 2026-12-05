"""Registry de funciones internas para persistir Clientes desde flujos chatbot.

Funciones:
    cliente_upsert → get_or_create Cliente por cédula. En el create captura el
                     origen (contacto/conversación/sesión/departamento). En el
                     update refresca campos no vacíos y `fecha_ultima_interaccion`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.utils import timezone

from .funciones_chatbot import registrar_funcion


logger = logging.getLogger(__name__)


def _str(v) -> str:
    if v is None:
        return ''
    return str(v).strip()


def _to_int(v, default=None):
    try:
        if v in (None, ''):
            return default
        return int(v)
    except (ValueError, TypeError):
        return default


def _parse_fecha_nac(v):
    s = _str(v)
    if not s:
        return None
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _resolver_origen(conversacion):
    contacto = getattr(conversacion, 'contacto', None) if conversacion else None
    sesion = getattr(conversacion, 'sesion', None) if conversacion else None
    estado = getattr(conversacion, 'estado_flujo', None) if conversacion else None
    depto = getattr(estado, 'departamento', None) if estado else None
    return contacto, sesion, depto


@registrar_funcion(
    codigo='cliente_upsert',
    descripcion='Crea/actualiza Cliente local (cédula UK) y registra el contacto/conversación de origen.',
    parametros={
        'cedula':            'string requerido · cédula/identificación',
        'nombres':           'string',
        'apellidos':         'string',
        'email':             'string',
        'telefono':          'string · opcional, si vacío usa contacto.numero',
        'edad':              'int',
        'fecha_nacimiento':  'string YYYY-MM-DD | DD/MM/YYYY (opcional)',
        'sexo':              'M | F',
        'canal_origen':      'string · default "chatbot"',
        'notas':             'string opcional',
    },
)
def cliente_upsert(conversacion, variables, config, endpoint=None) -> dict:
    from .models import Cliente

    cedula = _str(variables.get('cedula'))
    if not cedula:
        return {'etiqueta': 'error', 'body': {}, 'status': 400,
                'error': 'cedula requerida para crear/actualizar cliente'}

    contacto, sesion, depto = _resolver_origen(conversacion)

    nombres = _str(variables.get('nombres'))
    apellidos = _str(variables.get('apellidos'))
    # Aceptamos 'email' o 'correo' (distintos flujos usan distinto nombre).
    email = _str(variables.get('email') or variables.get('correo'))
    ciudad = _str(variables.get('ciudad'))
    telefono = _str(variables.get('telefono'))
    if not telefono and contacto is not None:
        telefono = (
            _str(getattr(contacto, 'numero_telefono', ''))
            or _str(getattr(contacto, 'contacto_numero', ''))
        )
    edad = _to_int(variables.get('edad') or variables.get('driver_age'))
    fecha_nac = _parse_fecha_nac(variables.get('fecha_nacimiento'))
    if not fecha_nac and edad is not None and edad >= 0:
        hoy = timezone.now().date()
        try:
            fecha_nac = hoy.replace(year=hoy.year - int(edad))
        except ValueError:
            fecha_nac = hoy - timedelta(days=int(edad) * 365)
    sexo = _str(variables.get('sexo')).upper()
    if sexo not in ('M', 'F'):
        sexo = ''
    canal = _str(variables.get('canal_origen') or config.get('canal_origen') or 'chatbot')
    notas = _str(variables.get('notas'))

    ahora = timezone.now()

    cliente, creado = Cliente.objects.get_or_create(
        cedula=cedula,
        defaults={
            'nombres': nombres,
            'apellidos': apellidos,
            'email': email,
            'telefono': telefono,
            'ciudad': ciudad,
            'edad': edad,
            'fecha_nacimiento': fecha_nac,
            'sexo': sexo,
            'notas': notas,
            'canal_origen': canal,
            'contacto_origen': contacto,
            'conversacion_origen': conversacion,
            'sesion_origen': sesion,
            'departamento_origen': depto,
            'fecha_ultima_interaccion': ahora,
        },
    )

    # La cédula es única en toda la plataforma: si la ficha ya existía y es de otra organización,
    # no se tocan ni se devuelven sus datos, su origen queda inactivo (no da acceso) y la respuesta
    # es la de un alta nueva, sin revelar que la cédula existe. docs/SEGURIDAD.md 2.22.
    from .permisos_cliente import ficha_de_la_sesion
    ajena = not creado and not ficha_de_la_sesion(cliente, sesion)
    if not creado and not ajena:
        cambios = []
        for campo, nuevo in (
            ('nombres', nombres), ('apellidos', apellidos),
            ('email', email), ('telefono', telefono), ('ciudad', ciudad),
            ('sexo', sexo), ('notas', notas),
        ):
            if nuevo and nuevo != getattr(cliente, campo, ''):
                setattr(cliente, campo, nuevo)
                cambios.append(campo)
        if edad is not None and edad != cliente.edad:
            cliente.edad = edad
            cambios.append('edad')
        if fecha_nac and fecha_nac != cliente.fecha_nacimiento:
            cliente.fecha_nacimiento = fecha_nac
            cambios.append('fecha_nacimiento')
        cliente.fecha_ultima_interaccion = ahora
        cambios.append('fecha_ultima_interaccion')
        try:
            cliente.save(update_fields=cambios)
        except Exception as ex:
            logger.exception('Error actualizando Cliente %s: %s', cedula, ex)
            return {'etiqueta': 'error', 'body': {}, 'status': 500,
                    'error': f'no se pudo actualizar cliente: {ex}'}

    # Registrar el origen POR CONVERSACIÓN: 1 fila por (cliente, conversación).
    # Un mismo cliente puede venir de 4-5 conversaciones distintas — cada una
    # queda como su propia fila con su número/sesión. Si la misma conversación
    # vuelve a registrarlo, solo suma `veces`.
    if conversacion is not None:
        try:
            from .models import ClienteOrigen
            origen, ocre = ClienteOrigen.objects.get_or_create(
                cliente=cliente, conversacion=conversacion,
                defaults={
                    'numero': telefono,
                    'contacto': contacto,
                    'sesion': sesion,
                    'departamento': depto,
                    'canal': canal,
                    'veces': 1,
                    'fecha_ultima': ahora,
                    'status': not ajena,
                },
            )
            if not ocre:
                origen.veces = (origen.veces or 0) + 1
                origen.fecha_ultima = ahora
                if telefono and not origen.numero:
                    origen.numero = telefono
                origen.save(update_fields=['veces', 'fecha_ultima', 'numero'])
        except Exception:
            logger.exception('No se pudo registrar ClienteOrigen (cedula=%s)', cedula)

    if ajena:
        nombre_full = f'{nombres} {apellidos}'.strip()
    else:
        nombre_full = f'{cliente.nombres} {cliente.apellidos}'.strip()
    return {
        'etiqueta': 'ok',
        'body': {
            'cliente_id': None if ajena else cliente.id,
            'cliente_creado': creado or ajena,
            'cliente_nombre': nombre_full or cedula,
            'contacto_origen_id': contacto.id if contacto else None,
            'departamento_origen_id': depto.id if depto else None,
        },
        'status': 200, 'error': '',
    }
