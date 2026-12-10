"""«Pauta (opcional)» al enviar desde «Generar con IA» (`/publicaciones/generar-con-ia/`). Decisión del dueño: el anuncio
SIEMPRE se crea en PAUSA y lo activa una persona con un clic desde el Planificador.

1. Al enviar, `guardar_eleccion` guarda en `datos_ia['pauta']` de la pieza (sin migración) lo que se eligió por cada
   cuenta de Facebook o Instagram que tiene cuenta publicitaria: agregar a una campaña y conjunto que ya existen o crear
   una campaña nueva (objetivo, presupuesto diario en USD, fecha de fin y público básico). La ubicación sale del tipo de
   la pieza (publicación y carrusel → feed, historia → historias, reel → reels). Nada llama a Meta todavía.
2. La tarea de publicar (`planificador_publicar.publicar_pendientes`, al final de cada corrida y aparte de la
   publicación: nunca la frena ni la hace fallar) llama a `crear_pendientes`: por cada red que ya salió con su id, crea
   en pausa la campaña (si es nueva) → el conjunto (si es nuevo) → el creativo con el post publicado (Facebook:
   `object_story_id`; Instagram: `source_instagram_media_id` con la página y la cuenta de Instagram) → el anuncio. Cada
   id se guarda en el acto: un reintento sigue desde el paso que faltó. Un error queda con su motivo en español.
3. `activar` (acción `activar_anuncio` del Planificador; el dueño o un supervisor de esa cuenta, o el superusuario)
   pone en ACTIVE lo que se creó aquí.

La cuenta publicitaria es la de «Conectar con Facebook» (`ConfigMeta` de una cuenta de WhatsApp API del dueño de la
página, `cuentas_publicitarias.cuentas_whatsapp`). Toda escritura va por `MetaAdsService.escribir`, con los textos de
`services_ads.motivo_de_escritura`: con el token de solo lectura (`ads_read`) Meta responde un error de permiso y queda
«Falta el permiso ads_management: pídelo en App Review». Un `act_` inválido no llama a Meta.
Ver .ai/docs/planificador_contenido.md § Pauta (opcional) en Generar con IA.
"""
import json
import logging
import re
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from . import estado_compartido
from .services_ads import (MOTIVO_ID_INVALIDO, MOTIVO_VENCIDA, MetaAdsService, _normalizar_account_id,
                           motivo_de_error)

logger = logging.getLogger(__name__)

REDES = ('facebook', 'instagram')
PROVEEDORES = {'messenger': 'facebook', 'instagram': 'instagram'}
OBJETIVOS = {
    'interaccion': ('interacción', 'OUTCOME_ENGAGEMENT', 'POST_ENGAGEMENT'),
    'mensajes': ('mensajes', 'OUTCOME_ENGAGEMENT', 'CONVERSATIONS'),
    'trafico': ('tráfico', 'OUTCOME_TRAFFIC', 'LINK_CLICKS'),
}
PAISES = (('EC', 'Ecuador'), ('CO', 'Colombia'), ('PE', 'Perú'), ('MX', 'México'), ('CL', 'Chile'),
          ('AR', 'Argentina'), ('US', 'Estados Unidos'), ('ES', 'España'))
UBICACION_DE_TIPO = {'publicacion': 'feed', 'carrusel': 'feed', 'historia': 'stories', 'reel': 'reels'}
NOMBRE_UBICACION = {'feed': 'el feed', 'stories': 'las historias', 'reels': 'los reels'}
POSICIONES = {
    'facebook': {'feed': ('facebook_positions', ['feed']), 'stories': ('facebook_positions', ['story']),
                 'reels': ('facebook_positions', ['facebook_reels'])},
    'instagram': {'feed': ('instagram_positions', ['stream']), 'stories': ('instagram_positions', ['story']),
                  'reels': ('instagram_positions', ['reels'])},
}
DESTINO_MENSAJES = {'facebook': 'MESSENGER', 'instagram': 'INSTAGRAM_DIRECT'}
PRESUPUESTO_MINIMO, PRESUPUESTO_MAXIMO = Decimal('1'), Decimal('1000')
EDAD_MINIMA, EDAD_MAXIMA = 18, 65
DIAS_FIN_DEFECTO, DIAS_FIN_MAXIMO = 7, 90
MAX_INTERESES = 8
MAX_NOMBRE = 200
ESPERANDO, CREANDO, PAUSADO, ACTIVO, ERROR = 'esperando', 'creando', 'pausado', 'activo', 'error'
PENDIENTES = (ESPERANDO, CREANDO)
MAX_INTENTOS = 3
ESPERA_REINTENTO = timedelta(minutes=15)
CREANDO_VENCE = timedelta(minutes=15)
LIMITE_POR_CORRIDA = 5
LIMITE_PIEZAS = 50
CLAVE_CAMPANAS = 'pauta_crear:campanas'
VIGENCIA_CAMPANAS = 300
CODIGOS_TRANSITORIOS = (1, 2)
ESTADOS_OCULTOS = ('DELETED', 'ARCHIVED')
ID_META = re.compile(r'\d{1,30}')

TEXTO_SIN_CUENTA_ADS = ('Esta cuenta no tiene una cuenta publicitaria conectada: conéctala en Campañas › Cuentas '
                        'publicitarias.')
TEXTO_SIN_PAGINA = 'Faltan los datos de la página de esta cuenta: vuelve a conectarla en Conexión de redes sociales.'
TEXTO_CUENTA_ADS_NO = 'Esa cuenta publicitaria no está disponible para ti.'
TEXTO_CUENTA_CAMBIO = 'La cuenta publicitaria de esta cuenta cambió desde que elegiste la pauta: vuelve a elegirla.'
TEXTO_TIPO_SIN_PAUTA = 'Este tipo de pieza no se puede pautar en Facebook ni Instagram.'
TEXTO_ELIGE_CAMPANA = 'elige la campaña y el conjunto donde va el anuncio.'
TEXTO_OBJETIVO = 'elige el objetivo de la campaña.'
TEXTO_PRESUPUESTO = f'el presupuesto diario va de ${PRESUPUESTO_MINIMO} a ${PRESUPUESTO_MAXIMO}.'
TEXTO_FIN = f'la fecha de fin va desde mañana hasta {DIAS_FIN_MAXIMO} días.'
TEXTO_PAIS = 'elige el país del público.'
TEXTO_EDAD = f'la edad va de {EDAD_MINIMA} a {EDAD_MAXIMA} años y la mínima no pasa a la máxima.'
TEXTO_FIN_PASO = 'La fecha de fin de la pauta ya pasó cuando salió la publicación: no se creó el anuncio.'
TEXTO_RED_QUITADA = 'Esta red ya no está en la pieza: no se crea el anuncio.'
TEXTO_NO_PAUSADO = 'Este anuncio no está en pausa: no hay nada que activar.'
TEXTO_SIN_ELECCION = 'No encontramos esa pauta en la pieza.'
TEXTO_SOLO_QUIEN_APRUEBA = 'Lo activa el dueño o un supervisor de la cuenta de esa red.'
TEXTO_SIN_COPY = 'Escribe el copy del post para que la IA sugiera intereses.'
TEXTO_ACTIVADO = 'Listo: el anuncio en {red} quedó activo y empieza a gastar según su presupuesto.'
PEDIDO_INTERESES = (
    'Además de los campos de tu estructura, agrega «intereses»: una lista de 3 a 6 intereses de público para un anuncio '
    'de Meta (Facebook e Instagram) que vende lo de este copy. Cada interés es un tema corto de 1 a 3 palabras, en '
    'español, como aparecen en el buscador de intereses de Meta (por ejemplo «Café», «Cafeterías», «Comida '
    'saludable»). Sin marcas de la competencia ni datos sensibles (salud, religión, política, orientación).')


def hoy_local():
    """La fecha de hoy en la zona del sitio, con o sin `USE_TZ`."""
    ahora = timezone.now()
    return timezone.localdate(ahora) if timezone.is_aware(ahora) else ahora.date()


def _dinero(valor):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return ''
    if numero == numero.to_integral_value():
        return f'${int(numero)}'
    return '$' + f'{numero:.2f}'.replace('.', ',')


def _fecha_corta(texto):
    try:
        return datetime.strptime(str(texto), '%Y-%m-%d').strftime('%d/%m')
    except ValueError:
        return ''


def _red_de(sesion):
    return PROVEEDORES.get(getattr(sesion, 'proveedor', ''), '')


def _pagina(sesion):
    """(page_id, ig_user_id) de la cuenta de Facebook o Instagram; '' si no los tiene."""
    if sesion.proveedor == 'instagram':
        config = getattr(sesion, 'config_instagram', None)
        return (str(getattr(config, 'page_id', '') or ''), str(getattr(config, 'ig_user_id', '') or '')) if config else ('', '')
    config = getattr(sesion, 'config_messenger', None)
    return (str(getattr(config, 'page_id', '') or ''), '') if config else ('', '')


def _cuentas_ads_de(dueno):
    """Cuentas publicitarias (en las `ConfigMeta` de las cuentas de WhatsApp API de `dueno`), sin el token."""
    from .cuentas_publicitarias import cuentas_whatsapp
    filas = []
    if dueno is None:
        return filas
    for sesion in cuentas_whatsapp(dueno):
        act = _normalizar_account_id(sesion.config_meta.ad_account_id)
        if not act:
            continue
        servicio = MetaAdsService(sesion.config_meta)
        motivo = '' if servicio.id_valido and servicio.configurado else (
            MOTIVO_ID_INVALIDO if not servicio.id_valido else MOTIVO_VENCIDA)
        filas.append({'id': sesion.pk, 'act': act, 'nombre': f'{act} · {sesion.nombre or "WhatsApp"}'[:150],
                      'valido': not motivo, 'motivo': motivo})
    return filas


def cuentas_pauta(usuario, pieza=None):
    """{id de la cuenta de Facebook o Instagram: {red, nombre, motivo, cuentas: [cuentas publicitarias]}} de las
    cuentas donde el usuario puede publicar. `motivo` dice por qué no se puede pautar en esa cuenta (sin cuenta
    publicitaria, sin datos de la página o con un `act_` inválido); vacío si se puede."""
    from . import planificador
    salida, por_dueno = {}, {}
    for sesion in planificador.cuentas_para(usuario, pieza).filter(proveedor__in=list(PROVEEDORES)):
        red = _red_de(sesion)
        if sesion.usuario_id not in por_dueno:
            por_dueno[sesion.usuario_id] = _cuentas_ads_de(sesion.usuario)
        cuentas = por_dueno[sesion.usuario_id]
        pagina, ig = _pagina(sesion)
        motivo = ''
        if not cuentas:
            motivo = TEXTO_SIN_CUENTA_ADS
        elif not pagina or (red == 'instagram' and not ig):
            motivo = TEXTO_SIN_PAGINA
        elif not any(c['valido'] for c in cuentas):
            motivo = cuentas[0]['motivo']
        salida[str(sesion.pk)] = {'red': red, 'nombre': planificador.nombre_cuenta(sesion), 'motivo': motivo,
                                  'cuentas': cuentas}
    return salida


def contexto(usuario, hoy=None):
    """Lo que pinta el bloque «Pauta (opcional)» de Generar con IA."""
    hoy = hoy or hoy_local()
    cuentas = cuentas_pauta(usuario)
    return {
        'json': json.dumps(cuentas), 'hay': bool(cuentas),
        'objetivos': [(clave, nombre.capitalize()) for clave, (nombre, _o, _g) in OBJETIVOS.items()],
        'paises': PAISES, 'edad_minima': EDAD_MINIMA, 'edad_maxima': EDAD_MAXIMA,
        'fin_defecto': (hoy + timedelta(days=DIAS_FIN_DEFECTO)).isoformat(),
        'fin_minimo': (hoy + timedelta(days=1)).isoformat(),
        'fin_maximo': (hoy + timedelta(days=DIAS_FIN_MAXIMO)).isoformat(),
    }


def _servicio_permitido(usuario, cuenta_id):
    permitidas = {c['id'] for d in cuentas_pauta(usuario).values() for c in d['cuentas']}
    texto = str(cuenta_id or '').strip()
    if not texto.isdigit() or int(texto) not in permitidas:
        raise ValueError(TEXTO_CUENTA_ADS_NO)
    from .models import SesionWhatsApp
    sesion = SesionWhatsApp.objects.select_related('config_meta').get(pk=int(texto))
    return sesion, MetaAdsService(sesion.config_meta)


def campanas(usuario, cuenta_id, refrescar=False):
    """Campañas de la cuenta publicitaria con sus conjuntos (sin borradas ni archivadas), para «Agregar a una campaña
    existente». Quedan `VIGENCIA_CAMPANAS` segundos en `estado_compartido`. Lanza `ValueError` con un texto fijo."""
    sesion, servicio = _servicio_permitido(usuario, cuenta_id)
    if not servicio.id_valido:
        raise ValueError(MOTIVO_ID_INVALIDO)
    if not servicio.configurado:
        raise ValueError(MOTIVO_VENCIDA)
    clave = f'{CLAVE_CAMPANAS}:{sesion.pk}:{servicio.ad_account_id}'
    if not refrescar:
        guardadas = estado_compartido.get(clave)
        if isinstance(guardadas, list):
            return guardadas
    filas = servicio.listar_campanas()
    if filas.get('error'):
        raise ValueError(filas.get('motivo') or motivo_de_error(filas))
    conjuntos = servicio.listar_conjuntos()
    if conjuntos.get('error'):
        raise ValueError(conjuntos.get('motivo') or motivo_de_error(conjuntos))
    por_campana = {}
    for fila in conjuntos.get('rows') or []:
        if not isinstance(fila, dict) or fila.get('effective_status') in ESTADOS_OCULTOS:
            continue
        diario = fila.get('daily_budget')
        presupuesto = str((Decimal(str(diario)) / 100).quantize(Decimal('0.01'))) if str(diario or '').isdigit() else ''
        por_campana.setdefault(str(fila.get('campaign_id') or ''), []).append({
            'id': str(fila.get('id') or ''), 'nombre': str(fila.get('name') or fila.get('id') or '')[:MAX_NOMBRE],
            'estado': str(fila.get('effective_status') or fila.get('status') or ''), 'presupuesto': presupuesto})
    salida = []
    for fila in filas.get('rows') or []:
        if not isinstance(fila, dict) or fila.get('effective_status') in ESTADOS_OCULTOS:
            continue
        ident = str(fila.get('id') or '')
        salida.append({'id': ident, 'nombre': str(fila.get('name') or ident)[:MAX_NOMBRE],
                       'objetivo': str(fila.get('objective') or ''),
                       'estado': str(fila.get('effective_status') or fila.get('status') or ''),
                       'conjuntos': por_campana.get(ident, [])})
    estado_compartido.set(clave, salida, VIGENCIA_CAMPANAS)
    return salida


def sugerir_intereses(usuario, texto):
    """El copy del post → de 3 a 6 intereses sugeridos por la IA de textos (clave de uso general, el Redactor de la
    marca, con sus topes). Solo propone: la persona los edita. Lanza `ErrorIA` o `ErrorMotor`."""
    from crm import equipos_marca_motor as motor
    from . import crear_ia_carrusel_reel
    from .crear_con_ia import ErrorIA
    texto = motor.limpiar_dato(texto, 3000)
    if not texto.strip():
        raise ErrorIA(TEXTO_SIN_COPY)
    perfil, base, marca, redactor = crear_ia_carrusel_reel._redactor(usuario)
    datos = motor.pedir(redactor, base, marca, f'Copy del post: {texto}\n{PEDIDO_INTERESES}', perfil=perfil).datos
    return _intereses(datos.get('intereses'))


def _intereses(crudo):
    if isinstance(crudo, str):
        crudo = crudo.split(',')
    salida = []
    for valor in crudo if isinstance(crudo, list) else []:
        limpio = re.sub(r'\s+', ' ', str(valor or '')).strip(' #·.,')[:60]
        if limpio and limpio.lower() not in {s.lower() for s in salida}:
            salida.append(limpio)
    return salida[:MAX_INTERESES]


def _decimal(valor):
    try:
        return Decimal(str(valor).replace(',', '.').strip()).quantize(Decimal('0.01'), ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def _entero(valor, defecto):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return defecto


def _nombre_red(red):
    return {'facebook': 'Facebook', 'instagram': 'Instagram'}.get(red, red)


def _limpiar(eleccion, red, info, tipo, hoy):
    """Una elección del navegador, validada en el servidor. Lanza `ValueError` con lo que hay que corregir."""
    nombre = _nombre_red(red)
    if info['motivo']:
        raise ValueError(f'Pauta en {nombre}: {info["motivo"]}')
    ubicacion = UBICACION_DE_TIPO.get(tipo)
    if not ubicacion:
        raise ValueError(TEXTO_TIPO_SIN_PAUTA)
    cuentas = {c['id']: c for c in info['cuentas']}
    cuenta_id = _entero(eleccion.get('cuenta'), None)
    if cuenta_id is None and len(cuentas) == 1:
        cuenta_id = next(iter(cuentas))
    cuenta = cuentas.get(cuenta_id)
    if cuenta is None:
        raise ValueError(f'Pauta en {nombre}: {TEXTO_CUENTA_ADS_NO}')
    if not cuenta['valido']:
        raise ValueError(f'Pauta en {nombre}: {cuenta["motivo"]}')
    limpia = {'red': red, 'modo': eleccion.get('modo'), 'cuenta': cuenta_id, 'act': cuenta['act'],
              'ubicacion': ubicacion, 'estado': ESPERANDO, 'creado': {}, 'motivo': '', 'intentos': 0}
    if limpia['modo'] == 'existente':
        campana = eleccion.get('campana') if isinstance(eleccion.get('campana'), dict) else {}
        conjunto = eleccion.get('conjunto') if isinstance(eleccion.get('conjunto'), dict) else {}
        if not (ID_META.fullmatch(str(campana.get('id') or '')) and ID_META.fullmatch(str(conjunto.get('id') or ''))):
            raise ValueError(f'Pauta en {nombre}: {TEXTO_ELIGE_CAMPANA}')
        presupuesto = _decimal(conjunto.get('presupuesto')) if conjunto.get('presupuesto') else None
        limpia['campana'] = {'id': str(campana['id']), 'nombre': str(campana.get('nombre') or campana['id'])[:MAX_NOMBRE]}
        limpia['conjunto'] = {'id': str(conjunto['id']), 'nombre': str(conjunto.get('nombre') or conjunto['id'])[:MAX_NOMBRE],
                              'presupuesto': str(presupuesto) if presupuesto else ''}
        return limpia
    if limpia['modo'] != 'nueva':
        raise ValueError(f'Pauta en {nombre}: elige «No pautar», una campaña existente o una nueva.')
    if eleccion.get('objetivo') not in OBJETIVOS:
        raise ValueError(f'Pauta en {nombre}: {TEXTO_OBJETIVO}')
    presupuesto = _decimal(eleccion.get('presupuesto'))
    if presupuesto is None or not PRESUPUESTO_MINIMO <= presupuesto <= PRESUPUESTO_MAXIMO:
        raise ValueError(f'Pauta en {nombre}: {TEXTO_PRESUPUESTO}')
    try:
        fin = date.fromisoformat(str(eleccion.get('fin') or ''))
    except ValueError:
        fin = None
    if fin is None or not hoy < fin <= hoy + timedelta(days=DIAS_FIN_MAXIMO):
        raise ValueError(f'Pauta en {nombre}: {TEXTO_FIN}')
    if eleccion.get('pais') not in dict(PAISES):
        raise ValueError(f'Pauta en {nombre}: {TEXTO_PAIS}')
    minima, maxima = _entero(eleccion.get('edad_min'), -1), _entero(eleccion.get('edad_max'), -1)
    if not EDAD_MINIMA <= minima <= maxima <= EDAD_MAXIMA:
        raise ValueError(f'Pauta en {nombre}: {TEXTO_EDAD}')
    limpia.update({'objetivo': eleccion['objetivo'], 'presupuesto': str(presupuesto), 'fin': fin.isoformat(),
                   'pais': eleccion['pais'], 'edad_min': minima, 'edad_max': maxima,
                   'intereses': _intereses(eleccion.get('intereses'))})
    return limpia


def texto_pasara(eleccion):
    """«Esto es lo que pasará» de una elección guardada."""
    red = _nombre_red(eleccion.get('red'))
    inicio = f'Cuando salga en {red} se crea un anuncio PAUSADO con esta publicación'
    cierre = 'Lo activas tú desde el Planificador.'
    if eleccion.get('modo') == 'existente':
        conjunto = eleccion.get('conjunto') or {}
        gasto = f', {_dinero(conjunto["presupuesto"])}/día' if conjunto.get('presupuesto') else ''
        return (f'{inicio} en la campaña «{(eleccion.get("campana") or {}).get("nombre", "")}», conjunto '
                f'«{conjunto.get("nombre", "")}»{gasto}. {cierre}')
    objetivo = OBJETIVOS.get(eleccion.get('objetivo'), ('',))[0]
    publico = (f'para personas de {eleccion.get("edad_min")} a {eleccion.get("edad_max")} años en '
               f'{dict(PAISES).get(eleccion.get("pais"), eleccion.get("pais"))}')
    intereses = eleccion.get('intereses') or []
    if intereses:
        publico += ' con interés en ' + ', '.join(intereses)
    return (f'{inicio} en una campaña nueva de {objetivo}, {_dinero(eleccion.get("presupuesto"))}/día hasta el '
            f'{_fecha_corta(eleccion.get("fin"))}, {publico}, en {NOMBRE_UBICACION.get(eleccion.get("ubicacion"), "")}. '
            f'{cierre}')


def _leer_json(crudo):
    try:
        datos = json.loads(crudo or '{}')
    except (TypeError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _validas(usuario, pedido, redes, tipo, hoy, pieza=None, conservar=()):
    """{clave: elección limpia} de lo pedido para las cuentas `redes` ({id de cuenta: red}), sin las de `conservar`."""
    elegidas = {c: pedido[c] for c in redes if c not in conservar and isinstance(pedido.get(c), dict)
                and pedido[c].get('modo') in ('existente', 'nueva')}
    if not elegidas:
        return {}
    info = cuentas_pauta(usuario, pieza)
    salida = {}
    for clave, eleccion in elegidas.items():
        if clave not in info:
            raise ValueError(f'Pauta en {_nombre_red(redes[clave])}: {TEXTO_SIN_CUENTA_ADS}')
        salida[clave] = _limpiar(eleccion, redes[clave], info[clave], tipo, hoy)
    return salida


def revisar_eleccion(usuario, crudo, tipo, cuentas, hoy=None):
    """Antes de guardar la pieza: valida la pauta pedida para las cuentas marcadas (`cuentas`, ids) y lanza
    `ValueError` con lo que hay que corregir, así un error de la pauta no deja una pieza a medias."""
    from .models import SesionWhatsApp
    if crudo is None:
        return {}
    ids = [int(c) for c in cuentas if str(c).isdigit()]
    redes = {str(s.pk): _red_de(s) for s in SesionWhatsApp.objects.filter(pk__in=ids, proveedor__in=list(PROVEEDORES))}
    return _validas(usuario, _leer_json(crudo), redes, tipo, hoy or hoy_local())


def guardar_eleccion(usuario, pieza, crudo, hoy=None):
    """Guarda en `datos_ia['pauta']` la pauta elegida al enviar (`crudo`, el JSON del navegador; None si la pantalla no
    lo mandó, y entonces no toca nada). Lo que ya se está creando o ya se creó en Meta se conserva tal cual. Devuelve las
    líneas de «Esto es lo que pasará». Lanza `ValueError` con lo que hay que corregir."""
    from . import planificador
    from .models import PublicacionProgramada
    if crudo is None:
        return []
    hoy = hoy or hoy_local()
    redes = {str(d.sesion_id): d.red for d in planificador.destinos_de(pieza) if d.red in REDES}
    previas = (((pieza.datos_ia or {}).get('pauta') or {}).get('destinos') or {})
    conservar = {c for c, e in previas.items() if isinstance(e, dict) and e.get('estado') != ESPERANDO}
    limpias = _validas(usuario, _leer_json(crudo), redes, pieza.tipo, hoy, pieza, conservar)
    with transaction.atomic():
        fila = PublicacionProgramada.objects.select_for_update().get(pk=pieza.pk)
        datos_ia = dict(fila.datos_ia or {})
        previas = ((datos_ia.get('pauta') or {}).get('destinos') or {})
        nuevas = {c: e for c, e in previas.items() if isinstance(e, dict) and e.get('estado') != ESPERANDO}
        nuevas.update({c: e for c, e in limpias.items() if c not in nuevas})
        if nuevas:
            datos_ia['pauta'] = {'destinos': nuevas, 'pendiente': _pendiente(nuevas)}
        else:
            datos_ia.pop('pauta', None)
        PublicacionProgramada.objects.filter(pk=pieza.pk).update(datos_ia=datos_ia)
    pieza.datos_ia = datos_ia
    return [texto_pasara(e) for e in nuevas.values() if e.get('estado') == ESPERANDO]


def _pendiente(destinos):
    return any(isinstance(e, dict) and e.get('estado') in PENDIENTES for e in destinos.values())


def _anotar(pieza_id, clave, creado=None, **campos):
    """Cambia la elección `clave` de la pieza (bloqueándola, sobre lo último guardado) y recalcula `pendiente`."""
    from .models import PublicacionProgramada
    with transaction.atomic():
        fila = PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id).first()
        if fila is None:
            return None
        datos_ia = dict(fila.datos_ia or {})
        pauta = dict(datos_ia.get('pauta') or {})
        destinos = dict(pauta.get('destinos') or {})
        if not isinstance(destinos.get(clave), dict):
            return None
        eleccion = {**destinos[clave], **campos}
        if creado:
            eleccion['creado'] = {**(eleccion.get('creado') or {}), **creado}
        destinos[clave] = eleccion
        pauta.update({'destinos': destinos, 'pendiente': _pendiente(destinos)})
        datos_ia['pauta'] = pauta
        PublicacionProgramada.objects.filter(pk=pieza_id).update(datos_ia=datos_ia)
    return eleccion


def _toca(eleccion, ahora):
    if not isinstance(eleccion, dict):
        return False
    if eleccion.get('estado') == ESPERANDO:
        proximo = eleccion.get('proximo')
        return not proximo or datetime.fromisoformat(proximo) <= ahora
    if eleccion.get('estado') == CREANDO:
        desde = eleccion.get('desde')
        return not desde or datetime.fromisoformat(desde) <= ahora - CREANDO_VENCE
    return False


def _tomar(pieza_id, clave, ahora):
    """Reserva la elección para crearla (esperando → creando) si nadie la tomó; devuelve la elección o None."""
    from .models import PublicacionProgramada
    with transaction.atomic():
        fila = PublicacionProgramada.objects.select_for_update().filter(pk=pieza_id, status=True).first()
        eleccion = (((fila.datos_ia or {}).get('pauta') or {}).get('destinos') or {}).get(clave) if fila else None
        if not _toca(eleccion, ahora):
            return None
    return _anotar(pieza_id, clave, estado=CREANDO, desde=ahora.isoformat())


def crear_pendientes(ahora=None, limite=LIMITE_POR_CORRIDA):
    """Crea en pausa los anuncios de las redes que ya salieron (lo llama la tarea de publicar al final de cada corrida).
    Nunca lanza por un anuncio: cada fallo queda guardado con su motivo. Devuelve cuántos intentó."""
    from .models import DestinoPublicacion, PublicacionProgramada
    ahora = ahora or timezone.now()
    hechos = 0
    piezas = (PublicacionProgramada.objects.filter(status=True, datos_ia__pauta__pendiente=True)
              .order_by('id').values_list('pk', 'datos_ia')[:LIMITE_PIEZAS])
    for pieza_id, datos_ia in piezas:
        destinos = {str(d.sesion_id): d for d in DestinoPublicacion.objects.filter(publicacion_id=pieza_id, status=True)
                    .select_related('sesion', 'publicacion')}
        for clave, eleccion in (((datos_ia or {}).get('pauta') or {}).get('destinos') or {}).items():
            if hechos >= limite:
                return hechos
            if not _toca(eleccion, ahora):
                continue
            destino = destinos.get(clave)
            if destino is None:
                _anotar(pieza_id, clave, estado=ERROR, motivo=TEXTO_RED_QUITADA)
                continue
            if destino.estado != 'publicada' or not destino.id_externo:
                continue
            hechos += 1
            try:
                crear_anuncio(destino, clave, ahora)
            except Exception as ex:
                logger.error('Pauta: no se pudo crear el anuncio de la pieza %s (cuenta %s): %s', pieza_id, clave,
                             type(ex).__name__)
                _anotar(pieza_id, clave, estado=ERROR, motivo='No se pudo crear el anuncio. Revisa la pauta en Meta.')
    return hechos


def _auditar(pieza, texto):
    from core.funciones import log
    usuario = pieza.aprobada_por or pieza.usuario_creacion
    if usuario is not None:
        log(texto, None, 'add', user=usuario, obj=pieza.pk)


def _fallo(destino, clave, eleccion, respuesta, ahora):
    codigo = respuesta.get('codigo')
    motivo = respuesta.get('motivo') or motivo_de_error(respuesta)
    intentos = int(eleccion.get('intentos') or 0) + 1
    transitorio = respuesta.get('limite') or codigo is None or codigo in CODIGOS_TRANSITORIOS
    if transitorio and intentos < MAX_INTENTOS and motivo not in (MOTIVO_ID_INVALIDO, MOTIVO_VENCIDA):
        _anotar(destino.publicacion_id, clave, estado=ESPERANDO, motivo=motivo, intentos=intentos,
                proximo=(ahora + ESPERA_REINTENTO * intentos).isoformat(), desde='')
    else:
        _anotar(destino.publicacion_id, clave, estado=ERROR, motivo=motivo, intentos=intentos, desde='')
    logger.warning('Pauta: pieza %s → %s (cuenta %s): %s (Meta %s)', destino.publicacion_id, eleccion.get('red'),
                   clave, 'reintento' if transitorio and intentos < MAX_INTENTOS else 'error', codigo)


def _fin(eleccion, como=None):
    """Las 23:59 del día de fin: con zona si `como` (la hora de la corrida) la tiene, sin zona si no."""
    fin = datetime.combine(date.fromisoformat(eleccion['fin']), time(23, 59))
    return timezone.make_aware(fin) if como is None or timezone.is_aware(como) else fin


def _datos_conjunto(eleccion, campana_id, intereses, pagina):
    red = eleccion['red']
    nombre, _objetivo, optimizacion = OBJETIVOS[eleccion['objetivo']]
    campo, posiciones = POSICIONES[red][eleccion['ubicacion']]
    publico = {'geo_locations': {'countries': [eleccion['pais']]}, 'age_min': eleccion['edad_min'],
               'age_max': eleccion['edad_max'], 'publisher_platforms': [red], campo: posiciones,
               'targeting_automation': {'advantage_audience': 0}}
    if intereses:
        publico['flexible_spec'] = [{'interests': intereses}]
    datos = {'name': f'Pauta fastchat · {nombre}'[:100], 'campaign_id': campana_id, 'status': 'PAUSED',
             'billing_event': 'IMPRESSIONS', 'optimization_goal': optimizacion, 'targeting': json.dumps(publico),
             'end_time': _fin(eleccion).isoformat()}
    if eleccion['objetivo'] == 'mensajes':
        datos['destination_type'] = DESTINO_MENSAJES[red]
        datos['promoted_object'] = json.dumps({'page_id': pagina})
    elif eleccion['objetivo'] == 'interaccion':
        datos['destination_type'] = 'ON_POST'
    return datos


def _datos_creativo(eleccion, destino, pagina, ig):
    nombre = f'Pauta fastchat · pieza {destino.publicacion_id}'
    if eleccion['red'] == 'facebook':
        historia = destino.id_externo if '_' in destino.id_externo else f'{pagina}_{destino.id_externo}'
        return {'name': nombre, 'object_story_id': historia}
    return {'name': nombre, 'object_id': pagina, 'instagram_user_id': ig, 'source_instagram_media_id': destino.id_externo}


def crear_anuncio(destino, clave, ahora):
    """Crea en pausa, paso por paso, lo que falte del anuncio de `destino` (ya publicado con su id)."""
    from .models import SesionWhatsApp
    eleccion = _tomar(destino.publicacion_id, clave, ahora)
    if eleccion is None:
        return None
    pieza = destino.publicacion
    sesion_ads = SesionWhatsApp.objects.filter(pk=eleccion.get('cuenta')).select_related('config_meta').first()
    config = getattr(sesion_ads, 'config_meta', None) if sesion_ads is not None else None
    if config is None:
        return _anotar(pieza.pk, clave, estado=ERROR, motivo=TEXTO_SIN_CUENTA_ADS, desde='')
    servicio = MetaAdsService(config)
    if not servicio.id_valido:
        return _anotar(pieza.pk, clave, estado=ERROR, motivo=MOTIVO_ID_INVALIDO, desde='')
    if servicio.ad_account_id != eleccion.get('act'):
        return _anotar(pieza.pk, clave, estado=ERROR, motivo=TEXTO_CUENTA_CAMBIO, desde='')
    pagina, ig = _pagina(destino.sesion)
    if not pagina or (eleccion['red'] == 'instagram' and not ig):
        return _anotar(pieza.pk, clave, estado=ERROR, motivo=TEXTO_SIN_PAGINA, desde='')
    act = servicio.ad_account_id
    creado = dict(eleccion.get('creado') or {})
    if eleccion['modo'] == 'nueva':
        if _fin(eleccion, ahora) <= ahora + timedelta(hours=1):
            return _anotar(pieza.pk, clave, estado=ERROR, motivo=TEXTO_FIN_PASO, desde='')
        nombre, objetivo, _g = OBJETIVOS[eleccion['objetivo']]
        if not creado.get('campana_id'):
            centavos = int((Decimal(eleccion['presupuesto']) * 100).to_integral_value(ROUND_HALF_UP))
            respuesta = servicio.escribir(f'{act}/campaigns', {
                'name': f'{pieza.titulo} · fastchat'[:100], 'objective': objetivo, 'status': 'PAUSED',
                'special_ad_categories': '[]', 'daily_budget': centavos, 'bid_strategy': 'LOWEST_COST_WITHOUT_CAP'})
            if respuesta.get('error') or not respuesta.get('id'):
                return _fallo(destino, clave, eleccion, respuesta, ahora)
            creado['campana_id'] = str(respuesta['id'])
            _anotar(pieza.pk, clave, creado={'campana_id': creado['campana_id']})
            _auditar(pieza, f'Creó en pausa la campaña {creado["campana_id"]} de {nombre} en {act} para la pieza '
                            f'{pieza.pk}')
        if not creado.get('conjunto_id'):
            intereses = [i for i in (servicio.buscar_interes(t) for t in eleccion.get('intereses') or []) if i]
            respuesta = servicio.escribir(f'{act}/adsets', _datos_conjunto(eleccion, creado['campana_id'], intereses,
                                                                           pagina))
            if respuesta.get('error') or not respuesta.get('id'):
                return _fallo(destino, clave, eleccion, respuesta, ahora)
            creado['conjunto_id'] = str(respuesta['id'])
            _anotar(pieza.pk, clave, creado={'conjunto_id': creado['conjunto_id']})
            _auditar(pieza, f'Creó en pausa el conjunto {creado["conjunto_id"]} en {act} para la pieza {pieza.pk}')
        conjunto_id = creado['conjunto_id']
    else:
        conjunto_id = eleccion['conjunto']['id']
    if not creado.get('creativo_id'):
        respuesta = servicio.escribir(f'{act}/adcreatives', _datos_creativo(eleccion, destino, pagina, ig))
        if respuesta.get('error') or not respuesta.get('id'):
            return _fallo(destino, clave, eleccion, respuesta, ahora)
        creado['creativo_id'] = str(respuesta['id'])
        _anotar(pieza.pk, clave, creado={'creativo_id': creado['creativo_id']})
        _auditar(pieza, f'Creó el creativo {creado["creativo_id"]} en {act} con el post {destino.id_externo}')
    respuesta = servicio.escribir(f'{act}/ads', {
        'name': f'{pieza.titulo} · {_nombre_red(eleccion["red"])}'[:100], 'adset_id': conjunto_id,
        'creative': json.dumps({'creative_id': creado['creativo_id']}), 'status': 'PAUSED'})
    if respuesta.get('error') or not respuesta.get('id'):
        return _fallo(destino, clave, eleccion, respuesta, ahora)
    creado['anuncio_id'] = str(respuesta['id'])
    _auditar(pieza, f'Creó en pausa el anuncio {creado["anuncio_id"]} en {act} para la pieza {pieza.pk}')
    logger.warning('Pauta: pieza %s → %s (cuenta %s): anuncio creado en pausa', pieza.pk, eleccion['red'], clave)
    return _anotar(pieza.pk, clave, creado={'anuncio_id': creado['anuncio_id']}, estado=PAUSADO, motivo='', desde='',
                   creado_en=ahora.isoformat())


def _gasto(eleccion):
    if eleccion.get('modo') == 'existente':
        conjunto = eleccion.get('conjunto') or {}
        if conjunto.get('presupuesto'):
            return (f'el anuncio empieza a gastar en el conjunto «{conjunto.get("nombre")}», hasta '
                    f'{_dinero(conjunto["presupuesto"])}/día. Si la campaña o el conjunto están en pausa, actívalos en '
                    f'el Administrador de anuncios de Meta.')
        return (f'el anuncio empieza a gastar con el presupuesto del conjunto «{conjunto.get("nombre")}». Si la campaña '
                f'o el conjunto están en pausa, actívalos en el Administrador de anuncios de Meta.')
    return (f'empieza a gastar hasta {_dinero(eleccion.get("presupuesto"))}/día hasta el '
            f'{_fecha_corta(eleccion.get("fin"))}.')


def para_panel(usuario, pieza_id):
    """Filas de «Pauta» para el detalle de la pieza en el Planificador, o [] si no tiene pauta."""
    from . import planificador
    from .models import DestinoPublicacion, PublicacionProgramada
    from .permisos_sesion import es_vista_completa
    datos_ia = PublicacionProgramada.objects.filter(pk=pieza_id).values_list('datos_ia', flat=True).first() or {}
    elecciones = ((datos_ia.get('pauta') or {}).get('destinos') or {})
    if not elecciones:
        return []
    destinos = {str(d.sesion_id): d for d in DestinoPublicacion.objects.filter(publicacion_id=pieza_id, status=True)
                .select_related('sesion')}
    filas = []
    for clave, eleccion in elecciones.items():
        if not isinstance(eleccion, dict):
            continue
        destino = destinos.get(clave)
        red = eleccion.get('red')
        estado = eleccion.get('estado')
        creado = eleccion.get('creado') or {}
        fila = {'clave': clave, 'red': red, 'red_nombre': _nombre_red(red), 'icono': planificador.ICONO_RED.get(red, ''),
                'cuenta': planificador.nombre_cuenta(destino.sesion) if destino else '', 'estado': estado,
                'motivo': eleccion.get('motivo') or '', 'puede_activar': False, 'anuncio': creado.get('anuncio_id', '')}
        if estado == ESPERANDO:
            fila.update(color='gris', titulo='Anuncio en espera', texto=texto_pasara(eleccion))
        elif estado == CREANDO:
            fila.update(color='amarillo', titulo='Creando el anuncio en pausa', texto='')
        elif estado == PAUSADO:
            fila.update(color='amarillo', titulo='Anuncio creado en pausa',
                        texto=f'Nadie lo ve ni gasta hasta que lo actives. Anuncio {creado.get("anuncio_id", "")} en '
                              f'{eleccion.get("act", "")}.',
                        puede_activar=destino is not None and es_vista_completa(usuario, destino.sesion),
                        confirmar=f'¿Activar el anuncio en {_nombre_red(red)}?',
                        pasara=f'Esto es lo que pasará: {_gasto(eleccion)}')
        elif estado == ACTIVO:
            fila.update(color='verde', titulo='Anuncio activo', texto=f'Anuncio {creado.get("anuncio_id", "")} en '
                                                                      f'{eleccion.get("act", "")}.')
        else:
            fila.update(color='rojo', titulo='No se creó el anuncio', texto='')
        filas.append(fila)
    return filas


def activar(usuario, pieza_id, clave):
    """«Activar»: pone en ACTIVE la campaña y el conjunto creados aquí (si los hay) y el anuncio. Solo el dueño o un
    supervisor de la cuenta de esa red (o el superusuario). Devuelve el mensaje; lanza `SinPermiso` o
    `CambioNoPermitido`."""
    from .models import DestinoPublicacion, PublicacionProgramada, SesionWhatsApp
    from .permisos_sesion import es_vista_completa
    from .planificador import CambioNoPermitido, SinPermiso
    datos_ia = PublicacionProgramada.objects.filter(pk=pieza_id).values_list('datos_ia', flat=True).first() or {}
    eleccion = (((datos_ia.get('pauta') or {}).get('destinos') or {})).get(str(clave or ''))
    if not isinstance(eleccion, dict):
        raise CambioNoPermitido(TEXTO_SIN_ELECCION)
    destino = (DestinoPublicacion.objects.filter(publicacion_id=pieza_id, sesion_id=_entero(clave, 0), status=True)
               .select_related('sesion').first())
    if destino is None or not es_vista_completa(usuario, destino.sesion):
        raise SinPermiso(TEXTO_SOLO_QUIEN_APRUEBA)
    if eleccion.get('estado') != PAUSADO:
        raise CambioNoPermitido(TEXTO_NO_PAUSADO)
    sesion_ads = SesionWhatsApp.objects.filter(pk=eleccion.get('cuenta')).select_related('config_meta').first()
    config = getattr(sesion_ads, 'config_meta', None) if sesion_ads is not None else None
    if config is None:
        raise CambioNoPermitido(TEXTO_SIN_CUENTA_ADS)
    servicio = MetaAdsService(config)
    if not servicio.id_valido:
        raise CambioNoPermitido(MOTIVO_ID_INVALIDO)
    creado = eleccion.get('creado') or {}
    pasos = ('campana_id', 'conjunto_id', 'anuncio_id') if eleccion.get('modo') == 'nueva' else ('anuncio_id',)
    for paso in pasos:
        if not creado.get(paso):
            continue
        respuesta = servicio.escribir(creado[paso], {'status': 'ACTIVE'})
        if respuesta.get('error'):
            _anotar(pieza_id, str(clave), motivo=respuesta.get('motivo') or motivo_de_error(respuesta))
            raise CambioNoPermitido(f'No se pudo activar: {respuesta.get("motivo") or motivo_de_error(respuesta)}')
    _anotar(pieza_id, str(clave), estado=ACTIVO, motivo='', activado_por=usuario.pk,
            activado_en=timezone.now().isoformat())
    return TEXTO_ACTIVADO.format(red=_nombre_red(eleccion.get('red')))
