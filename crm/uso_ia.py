"""Uso y costos de la IA en toda la plataforma, para el Centro de IA (solo Administrador).

Solo cantidades: tokens, costo y número de llamadas, por día, modelo, clave, cliente dueño de la clave, marca a la que se
le cuenta el consumo (`perfil`, contenido de Equipos de marca con claves de la plataforma) y especialista (`rol_experto`). Ninguna consulta trae el texto del prompt, de la
respuesta ni del mensaje del usuario. Todo sale de `ConsumoTokenIA` con consultas agregadas (una por
dimensión) y de los precios de `crm/costos_ia.py`.
Documentación: .ai/docs/centro_ia_uso_alertas.md.
"""
from datetime import datetime, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate

from crm import claves_defecto, costos_ia
from crm.equipos_marca_base import EXPERTOS

DIAS_PERMITIDOS = (7, 30, 90)
DIAS_POR_DEFECTO = 30
LIMITE_CLAVES = 20
LIMITE_CLIENTES = 50
LIMITE_MODELOS = 20
LIMITE_MARCAS = 50
LIMITE_ESPECIALISTAS = 20
CARGOS = {e['rol']: e['cargo'] for e in EXPERTOS}
SIN_CLIENTE = 'Claves globales de la plataforma'
SUMAS = {'entrada': Sum('tokens_entrada'), 'salida': Sum('tokens_salida'), 'llamadas': Count('id')}


def dias_validos(valor):
    try:
        dias = int(valor)
    except (TypeError, ValueError):
        return DIAS_POR_DEFECTO
    return dias if dias in DIAS_PERMITIDOS else DIAS_POR_DEFECTO


def _fila(entrada, salida, llamadas, modelo=''):
    entrada, salida = int(entrada or 0), int(salida or 0)
    return {'entrada': entrada, 'salida': salida, 'tokens': entrada + salida, 'llamadas': int(llamadas or 0),
            'costo': costos_ia.costo_usd(modelo, entrada, salida), 'equivalente': costos_ia.costo_referencia_usd(entrada, salida)}


def _sumar(destino, fila):
    for campo in ('entrada', 'salida', 'tokens', 'llamadas', 'costo', 'equivalente'):
        destino[campo] = destino.get(campo, 0) + fila[campo]


def _redondear(fila):
    fila['costo'] = round(fila['costo'], 4)
    fila['equivalente'] = round(fila['equivalente'], 4)
    return fila


def _ordenar(grupos, limite):
    filas = sorted((_redondear(g) for g in grupos.values()), key=lambda f: (-f['tokens'], str(f['nombre'])))
    return filas[:limite], max(len(filas) - limite, 0)


def _nombre_usuario(nombre, apellido, usuario):
    return f'{nombre or ""} {apellido or ""}'.strip() or usuario or ''


def resumen_uso(dias=DIAS_POR_DEFECTO, ahora=None):
    from crm.models import PROVEEDOR_CHOICES, ConsumoTokenIA
    dias = dias_validos(dias)
    ahora = ahora or datetime.now()
    inicio = (ahora - timedelta(days=dias - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    base = ConsumoTokenIA.objects.filter(fecha__gte=inicio)

    total, por_dia, por_modelo = {}, {}, {}
    for fila in base.annotate(dia=TruncDate('fecha')).values('dia', 'modelo').annotate(**SUMAS):
        datos = _fila(fila['entrada'], fila['salida'], fila['llamadas'], fila['modelo'])
        _sumar(total, datos)
        _sumar(por_dia.setdefault(fila['dia'], {}), datos)
        nombre = fila['modelo'] or 'Sin modelo'
        _sumar(por_modelo.setdefault(nombre, {'nombre': nombre}), datos)

    por_clave = {}
    proveedores = dict(PROVEEDOR_CHOICES)
    for fila in base.values('apikey_id', 'apikey__alias', 'apikey__descripcion', 'apikey__proveedor', 'apikey__modelo',
                            'modelo').annotate(**SUMAS):
        datos = _fila(fila['entrada'], fila['salida'], fila['llamadas'], fila['modelo'])
        nombre = (f"Clave {fila['apikey_id']}" if fila['apikey_id'] is None else claves_defecto.nombre_seguro(
            fila['apikey__alias'], proveedores.get(fila['apikey__proveedor'], ''), fila['apikey__modelo'],
            fila['apikey__descripcion']))
        _sumar(por_clave.setdefault(fila['apikey_id'], {'nombre': nombre}), datos)

    por_cliente = {}
    for fila in base.values('apikey__perfil__usuario_id', 'apikey__perfil__usuario__first_name',
                            'apikey__perfil__usuario__last_name', 'apikey__perfil__usuario__username',
                            'modelo').annotate(**SUMAS):
        datos = _fila(fila['entrada'], fila['salida'], fila['llamadas'], fila['modelo'])
        pk = fila['apikey__perfil__usuario_id']
        nombre = SIN_CLIENTE if pk is None else _nombre_usuario(
            fila['apikey__perfil__usuario__first_name'], fila['apikey__perfil__usuario__last_name'],
            fila['apikey__perfil__usuario__username'])
        _sumar(por_cliente.setdefault(pk, {'nombre': nombre}), datos)

    por_marca = {}
    for fila in base.filter(perfil__isnull=False).values(
            'perfil_id', 'perfil__nombre_empresa', 'perfil__usuario__first_name', 'perfil__usuario__last_name',
            'perfil__usuario__username', 'modelo').annotate(**SUMAS):
        datos = _fila(fila['entrada'], fila['salida'], fila['llamadas'], fila['modelo'])
        nombre = (fila['perfil__nombre_empresa'] or '').strip() or _nombre_usuario(
            fila['perfil__usuario__first_name'], fila['perfil__usuario__last_name'], fila['perfil__usuario__username'])
        _sumar(por_marca.setdefault(fila['perfil_id'], {'nombre': nombre or f"Marca {fila['perfil_id']}"}), datos)

    por_especialista = {}
    for fila in base.exclude(rol_experto='').values('rol_experto', 'modelo').annotate(**SUMAS):
        datos = _fila(fila['entrada'], fila['salida'], fila['llamadas'], fila['modelo'])
        rol = fila['rol_experto']
        _sumar(por_especialista.setdefault(rol, {'nombre': CARGOS.get(rol, rol.replace('_', ' ').capitalize())}), datos)

    serie = []
    for offset in range(dias):
        dia = (inicio + timedelta(days=offset)).date()
        datos = por_dia.get(dia, {})
        serie.append({'fecha': dia.isoformat(), 'tokens': datos.get('tokens', 0), 'costo': round(datos.get('costo', 0), 4)})
    modelos, modelos_mas = _ordenar(por_modelo, LIMITE_MODELOS)
    claves, claves_mas = _ordenar(por_clave, LIMITE_CLAVES)
    clientes, clientes_mas = _ordenar(por_cliente, LIMITE_CLIENTES)
    marcas, marcas_mas = _ordenar(por_marca, LIMITE_MARCAS)
    especialistas, especialistas_mas = _ordenar(por_especialista, LIMITE_ESPECIALISTAS)
    total.setdefault('tokens', 0)
    return {
        'dias': dias, 'dias_permitidos': DIAS_PERMITIDOS, 'total': _redondear({**{c: 0 for c in (
            'entrada', 'salida', 'tokens', 'llamadas', 'costo', 'equivalente')}, **total}),
        'serie': serie, 'por_modelo': modelos, 'modelos_mas': modelos_mas, 'por_clave': claves, 'claves_mas': claves_mas,
        'por_cliente': clientes, 'clientes_mas': clientes_mas, 'por_marca': marcas, 'marcas_mas': marcas_mas,
        'por_especialista': especialistas, 'especialistas_mas': especialistas_mas, 'desde': inicio.date(), 'hasta': ahora.date(),
        'suscripcion_usd': costos_ia.SUSCRIPCION_MENSUAL_USD,
    }
