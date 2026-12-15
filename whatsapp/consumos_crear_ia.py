"""Costo de IA de cada post de «Generar con IA» (pedido del dueño 2026-12-10), sin tabla nueva.

- `empezar()` / `terminar()`: la vista abre una captura al atender un POST. Mientras está abierta, cada fila nueva de
  `crm.ConsumoTokenIA` creada en esa petición (textos, variantes, horizontal, cambio de un elemento, clip) se anota por
  su id (receptor `post_save`, conectado una sola vez al importar este módulo). La respuesta JSON devuelve esos ids en
  `consumos`; la pantalla los junta y los manda con el borrador (`datos['consumos']`) y al enviar.
- `validos(usuario, crudo)`: de los ids que manda el navegador solo quedan los que existen, son de la marca de
  `usuario` (o sin marca, como el consumo de video) y tienen menos de DIAS_VALIDOS días. El costo nunca viene del
  navegador: se lee de la tabla.
- `resumen(ids)`: total en USD y desglose por tipo y modelo («Textos · modelo · 2.400 tokens · $0,002»). La música con IA
  se cuenta por segundos como el video, pero su línea dice «Música».

La pieza guarda los ids en `datos_ia['consumos']`; un duplicado empieza sin ninguno. Ver
.ai/docs/planificador_contenido.md § Mis posts: miniatura, duplicar y costo de IA.
"""
import contextvars
import json
import logging
from datetime import timedelta
from decimal import Decimal

from django.db.models.signals import post_save
from django.utils import timezone

logger = logging.getLogger(__name__)

MAX_CONSUMOS = 200
DIAS_VALIDOS = 30
NOMBRE_TIPO = {'imagen': 'Imágenes', 'segundo': 'Video', 'tokens': 'Textos'}
NOMBRE_MUSICA = 'Música'
ORDEN_TIPO = ('tokens', 'imagen', 'segundo')

_captura = contextvars.ContextVar('consumos_crear_ia', default=None)


def empezar():
    """Abre la captura de consumos de esta petición; devuelve la ficha para `terminar` y `ids`."""
    lista = []
    return lista, _captura.set(lista)


def terminar(ficha):
    _lista, marca = ficha
    _captura.reset(marca)


def ids(ficha):
    return list(ficha[0])


def actuales():
    """Copia de los ids anotados en la captura abierta, o [] si no hay ninguna (un cron sin petición)."""
    return list(_captura.get() or [])


def _anotar(sender, instance, created, **kwargs):
    lista = _captura.get()
    if created and lista is not None and instance.pk not in lista:
        lista.append(instance.pk)


def _conectar():
    from crm.models import ConsumoTokenIA
    post_save.connect(_anotar, sender=ConsumoTokenIA, dispatch_uid='consumos_crear_ia_anotar')


_conectar()


def leer_ids(crudo):
    """Ids enteros y únicos de una lista o de un JSON con una lista; lo demás se descarta."""
    if isinstance(crudo, str):
        try:
            crudo = json.loads(crudo or '[]')
        except ValueError:
            return []
    salida = []
    for valor in crudo if isinstance(crudo, list) else []:
        try:
            numero = int(valor)
        except (TypeError, ValueError):
            continue
        if numero > 0 and numero not in salida:
            salida.append(numero)
    return salida[:MAX_CONSUMOS]


def validos(usuario, crudo, ahora=None):
    """Los ids de `crudo` que son consumos reales de la marca de `usuario` (o sin marca) de los últimos DIAS_VALIDOS."""
    from django.db.models import Q
    from crm import equipos_marca as eq
    from crm.models import ConsumoTokenIA
    pedidos = leer_ids(crudo)
    if not pedidos:
        return []
    ahora = ahora or timezone.now()
    try:
        perfil, _rol = eq.marca_del_usuario(usuario)
    except Exception:
        perfil = None
    alcance = Q(perfil__isnull=True) | (Q(perfil_id=perfil.pk) if perfil is not None else Q(pk__in=[]))
    encontrados = set(ConsumoTokenIA.objects.filter(alcance, pk__in=pedidos, fecha__gte=ahora - timedelta(days=DIAS_VALIDOS))
                      .values_list('pk', flat=True))
    return [i for i in pedidos if i in encontrados]


def unir(*listas):
    salida = []
    for lista in listas:
        for valor in leer_ids(lista):
            if valor not in salida:
                salida.append(valor)
    return salida[:MAX_CONSUMOS]


def dinero(valor):
    """«$0,10», o «$0,002» por debajo de un centavo, con coma decimal."""
    valor = float(valor or 0)
    texto = f'{valor:.3f}' if 0 < valor < 0.01 else f'{valor:.2f}'
    return '$' + texto.replace('.', ',')


def _cantidad(unidad, cantidad):
    if unidad == 'imagen':
        return f'{cantidad} imagen' if cantidad == 1 else f'{cantidad} imágenes'
    if unidad == 'segundo':
        return f'{cantidad} s'
    return f'{cantidad:,} tokens'.replace(',', '.')


def resumen(lista_ids):
    """{total, total_texto, lineas: [{tipo, modelo, cantidad, costo, texto}]} de esos consumos, o vacío si no hay."""
    from crm.models import ConsumoTokenIA
    lista_ids = leer_ids(lista_ids)
    if not lista_ids:
        return {'total': 0.0, 'total_texto': dinero(0), 'lineas': []}
    grupos = {}
    for fila in ConsumoTokenIA.objects.filter(pk__in=lista_ids).values('unidad', 'modelo', 'tokens_total', 'unidades',
                                                                       'costo_usd'):
        unidad = fila['unidad'] if fila['unidad'] in ('imagen', 'segundo') else 'tokens'
        clave = (unidad, fila['modelo'] or '')
        grupo = grupos.setdefault(clave, {'cantidad': 0, 'costo': Decimal('0')})
        if unidad == 'tokens':
            grupo['cantidad'] += int(fila['tokens_total'] or 0)
        else:
            grupo['cantidad'] += int(fila['unidades'] or 0)
        grupo['costo'] += fila['costo_usd'] or Decimal('0')
    from agents_ai.providers.magnific import MODELO_EFECTO, MODELO_MUSICA, MODELO_VFX, MODELO_VOZ
    nombres = {MODELO_VFX: 'Efecto de video', MODELO_MUSICA: NOMBRE_MUSICA, MODELO_EFECTO: 'Efecto de sonido', MODELO_VOZ: 'Voz en off'}
    lineas = []
    for (unidad, modelo), grupo in sorted(grupos.items(), key=lambda par: (ORDEN_TIPO.index(par[0][0]), par[0][1])):
        cantidad = _cantidad(unidad, grupo['cantidad'])
        costo = float(grupo['costo'])
        tipo = nombres.get(modelo) or NOMBRE_TIPO[unidad]
        if modelo == MODELO_VOZ:
            cantidad = f'{grupo["cantidad"]} bloques de 10 caracteres'
        lineas.append({'tipo': tipo, 'modelo': modelo, 'cantidad': cantidad, 'costo': costo,
                       'texto': f'{tipo} · {modelo} · {cantidad} · {dinero(costo)}'})
    total = sum(linea['costo'] for linea in lineas)
    return {'total': total, 'total_texto': dinero(total), 'lineas': lineas}


def totales(listas):
    """{clave: total_texto} para varias tarjetas en una sola consulta: `listas` = {clave: ids}."""
    from crm.models import ConsumoTokenIA
    todos = unir(*listas.values()) if listas else []
    costos = dict(ConsumoTokenIA.objects.filter(pk__in=todos).values_list('pk', 'costo_usd')) if todos else {}
    return {clave: dinero(sum(float(costos.get(i) or 0) for i in leer_ids(valor))) for clave, valor in listas.items()}


def puede_ver(usuario, request=None):
    """El costo de IA solo lo ve el superusuario (dueño de la plataforma). Se guarda siempre, para la traza del
    administrador, pero el cliente, el supervisor y el asesor no lo ven (decisión del dueño, 10-dic-2026)."""
    return bool(getattr(usuario, 'is_superuser', False))
