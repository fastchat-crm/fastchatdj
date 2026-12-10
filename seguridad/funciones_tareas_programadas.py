"""Tareas programadas (cron) de fastchat para la pestaña «Tareas programadas» de Documentación.

Solo lectura y solo para el superusuario (lo decide la vista):
- el crontab real del usuario que corre la app (`crontab -l`, con tope de tiempo); si no se puede leer, las líneas
  documentadas en `cron_jobs/README.md` («Cómo conectarlos») con un aviso;
- las unidades de systemd que ejecutan un script de `cron_jobs/` (en `/etc/systemd/system/`, o las versionadas en la
  raíz del repo si esa carpeta no existe);
- por cada script: horario en palabras, descripción de la tabla de `cron_jobs/README.md`, archivo de bloqueo, log y
  las últimas líneas suyas del log (como mucho los últimos 2 MB; el log de los crons es compartido y se filtra por el
  nombre del script, su `PROCESO` y los módulos que solo él importa);
- scripts de `cron_jobs/` sin programar y líneas programadas cuyo script ya no existe.
Todo lo que parece un secreto en una línea de comando o de log se enmascara. El resultado se guarda 60 s en caché.
"""
import re
import shlex
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

BASE = Path(settings.BASE_DIR)
CARPETA_CRONS = BASE / 'cron_jobs'
README_CRONS = CARPETA_CRONS / 'README.md'
CARPETA_SYSTEMD = Path('/etc/systemd/system')
CLAVE_CACHE = 'documentacion_tareas_programadas_v1'
SEGUNDOS_CACHE = 60
TOPE_LOG = 2 * 1024 * 1024
LINEAS_POR_TAREA = 5
LARGO_LINEA = 300
MASCARA = '••••••'

DIAS_SEMANA = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
MESES = ['', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre']
NOMBRES_DIA = {'sun': 0, 'mon': 1, 'tue': 2, 'wed': 3, 'thu': 4, 'fri': 5, 'sat': 6}
NOMBRES_MES = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10,
               'nov': 11, 'dec': 12}
ESPECIALES = {
    '@reboot': 'al encender el servidor',
    '@yearly': 'el 1 de enero a las 00:00',
    '@annually': 'el 1 de enero a las 00:00',
    '@monthly': 'el día 1 de cada mes a las 00:00',
    '@weekly': 'cada domingo a las 00:00',
    '@daily': 'cada día a las 00:00',
    '@midnight': 'cada día a las 00:00',
    '@hourly': 'cada hora en punto',
}

_SECRETO_NOMBRE = r'[A-Za-z0-9_.-]*(?:token|secret|secreto|passw|password|clave|pwd|apikey|api_key|api-key|auth|key)[A-Za-z0-9_.-]*'
_PATRONES_SECRETO = [
    (re.compile(r'(?i)\b(' + _SECRETO_NOMBRE + r')=("[^"]*"|\'[^\']*\'|\S+)'), lambda m: f'{m.group(1)}={MASCARA}'),
    (re.compile(r'(?i)(--?' + _SECRETO_NOMBRE + r')(\s+)(?!-)("[^"]*"|\'[^\']*\'|\S+)'),
     lambda m: f'{m.group(1)}{m.group(2)}{MASCARA}'),
    (re.compile(r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}'), lambda m: f'{m.group(1)} {MASCARA}'),
    (re.compile(r'(?i)([a-z][a-z0-9+.-]*://[^/\s:@]+:)[^@\s/]+@'), lambda m: f'{m.group(1)}{MASCARA}@'),
    (re.compile(r'\b(?:EAA[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}'
                r'|AIza[0-9A-Za-z_-]{30,})'), lambda m: MASCARA),
]
_PALABRA_LARGA = re.compile(r'[A-Za-z0-9_+=-]{28,}')


def _ocultar_palabra_larga(coincidencia):
    palabra = coincidencia.group(0)
    if re.search(r'\d', palabra) and re.search(r'[A-Z]', palabra) and re.search(r'[a-z]', palabra):
        return MASCARA
    return palabra


def enmascarar(texto):
    """El texto con lo que parece un secreto cambiado por `••••••`: variables o banderas con token, secret, password,
    clave, key o auth en el nombre; Bearer/Basic; usuario:clave@ en una URL; tokens con prefijo conocido (EAA…, sk-…,
    ghp_…, xox…, AIza…) y palabras largas que mezclan mayúsculas, minúsculas y números."""
    if not texto:
        return ''
    salida = str(texto)
    for patron, reemplazo in _PATRONES_SECRETO:
        salida = patron.sub(reemplazo, salida)
    return _PALABRA_LARGA.sub(_ocultar_palabra_larga, salida)


def _valor(texto, nombres, maximo):
    texto = texto.lower()
    if texto in nombres:
        return nombres[texto]
    numero = int(texto)
    if numero < 0 or numero > maximo:
        raise ValueError(texto)
    return numero


def _campo(texto, minimo, maximo, nombres=None):
    """Un campo de cron como {'todos': bool, 'paso': int|None, 'valores': [..]} o None si no se entiende."""
    nombres = nombres or {}
    try:
        if texto == '*':
            return {'todos': True, 'paso': None, 'valores': []}
        if re.fullmatch(r'\*/\d+', texto):
            return {'todos': True, 'paso': int(texto[2:]), 'valores': []}
        valores, rangos = [], []
        for parte in texto.split(','):
            paso = None
            if '/' in parte:
                parte, paso_txt = parte.split('/', 1)
                paso = int(paso_txt)
            if '-' in parte:
                desde, hasta = (_valor(x, nombres, maximo) for x in parte.split('-', 1))
                rangos.append((desde, hasta, paso))
                valores.extend(range(desde, hasta + 1, paso or 1))
            else:
                valores.append(_valor(parte, nombres, maximo))
        if any(v < minimo for v in valores):
            return None
        return {'todos': False, 'paso': None, 'valores': valores, 'rangos': rangos, 'texto': texto}
    except (ValueError, TypeError):
        return None


def _lista(palabras):
    palabras = list(palabras)
    if len(palabras) == 1:
        return palabras[0]
    return ', '.join(palabras[:-1]) + ' y ' + palabras[-1]


def _hora(h, m):
    return f'{h:02d}:{m:02d}'


def _dias(dom, mes, dow):
    """La parte de los días: '' si es todos los días."""
    partes = []
    if not dow['todos']:
        dias = sorted({d % 7 for d in dow['valores']})
        rangos = dow.get('rangos') or []
        if len(rangos) == 1 and not rangos[0][2] and ',' not in dow['texto']:
            partes.append(f'de {DIAS_SEMANA[rangos[0][0]]} a {DIAS_SEMANA[rangos[0][1]]}')
        elif len(dias) == 1:
            partes.append(f'cada {DIAS_SEMANA[dias[0]]}')
        else:
            partes.append('los ' + _lista(DIAS_SEMANA[d] if DIAS_SEMANA[d].endswith('s') else DIAS_SEMANA[d] + 's'
                                          for d in dias))
    elif dow['paso']:
        partes.append(f'cada {dow["paso"]} días de la semana')
    if not dom['todos']:
        dias = sorted(set(dom['valores']))
        if len(dias) == 1:
            partes.append(f'el día {dias[0]} de cada mes')
        else:
            partes.append(f'los días {_lista(str(d) for d in dias)} de cada mes')
    elif dom['paso']:
        partes.append(f'cada {dom["paso"]} días')
    texto = ' y '.join(partes)
    if not mes['todos']:
        meses = 'en ' + _lista(MESES[m] for m in sorted(set(mes['valores'])))
        texto = f'{texto or "cada día"} {meses}'
    return texto


def humanizar(expresion):
    """Horario de cron en palabras: «cada minuto», «cada 5 minutos», «cada día a las 06:10», «cada domingo a las
    03:00», «de lunes a viernes a las 08:00», «el día 1 de cada mes a las 09:00»… Si no se entiende, la expresión."""
    expresion = ' '.join((expresion or '').split())
    if expresion.startswith('@'):
        return ESPECIALES.get(expresion.lower(), f'expresión cron «{expresion}»')
    partes = expresion.split(' ')
    if len(partes) != 5:
        return f'expresión cron «{expresion}»'
    minuto = _campo(partes[0], 0, 59)
    hora = _campo(partes[1], 0, 23)
    dom = _campo(partes[2], 1, 31)
    mes = _campo(partes[3], 1, 12, NOMBRES_MES)
    dow = _campo(partes[4], 0, 7, NOMBRES_DIA)
    if None in (minuto, hora, dom, mes, dow):
        return f'expresión cron «{expresion}»'
    dias = _dias(dom, mes, dow)
    fijos_min = not minuto['todos']
    fijos_hora = not hora['todos']
    if fijos_min and fijos_hora and len(minuto['valores']) == 1:
        horas = _lista(_hora(h, minuto['valores'][0]) for h in sorted(set(hora['valores'])))
        sufijo = 'a la' if hora['valores'] == [1] else 'a las'
        return f'{dias or "cada día"} {sufijo} {horas}'
    if fijos_min and fijos_hora:
        horas = sorted(set(hora['valores']))
        minutos = sorted(set(minuto['valores']))
        texto = f'a las {_lista(_hora(h, m) for h in horas for m in minutos)}'
        return f'{dias or "cada día"} {texto}'
    if minuto['todos'] and not minuto['paso']:
        frecuencia = 'cada minuto'
    elif minuto['todos']:
        frecuencia = f'cada {minuto["paso"]} minutos'
    elif len(minuto['valores']) == 1:
        m = minuto['valores'][0]
        frecuencia = 'en punto' if m == 0 else f'a los {m} minutos'
    else:
        frecuencia = f'a los minutos {_lista(str(m) for m in sorted(set(minuto["valores"])))}'
    if fijos_min:
        if hora['todos'] and hora['paso']:
            texto = f'cada {hora["paso"]} horas, {frecuencia}'
        elif hora['todos']:
            texto = 'cada hora en punto' if frecuencia == 'en punto' else f'cada hora, {frecuencia}'
        else:
            texto = f'cada hora, {frecuencia}'
    else:
        texto = frecuencia
        if hora['todos'] and hora['paso']:
            texto += f', cada {hora["paso"]} horas'
        elif fijos_hora:
            valores = sorted(set(hora['valores']))
            if valores == list(range(valores[0], valores[-1] + 1)) and len(valores) > 1:
                texto += f', entre las {_hora(valores[0], 0)} y las {_hora(valores[-1], 59)}'
            else:
                texto += f', durante la hora de las {_lista(_hora(h, 0) for h in valores)}'
    return f'{texto}, {dias}' if dias else texto


def leer_crontab(ejecutar=None):
    """(texto, None) con el crontab del usuario que corre la app, o (None, motivo) si no se pudo leer."""
    ejecutar = ejecutar or subprocess.run
    try:
        res = ejecutar(['crontab', '-l'], capture_output=True, text=True, timeout=5)
    except FileNotFoundError:
        return None, 'El servidor no tiene el comando crontab.'
    except subprocess.TimeoutExpired:
        return None, 'El crontab no respondió a tiempo.'
    except OSError:
        return None, 'No se pudo leer el crontab.'
    if res.returncode != 0:
        if 'no crontab' in (res.stderr or '').lower():
            return '', None
        return None, 'El usuario que corre la app no puede leer su crontab.'
    return res.stdout or '', None


def parsear_crontab(texto):
    """Cada línea programada: expresión, comando y el comentario que la precede. Salta variables y líneas vacías."""
    entradas, comentario = [], []
    for numero, cruda in enumerate((texto or '').splitlines(), start=1):
        linea = cruda.strip()
        if not linea:
            comentario = []
            continue
        if linea.startswith('#'):
            texto_com = linea.lstrip('#').strip()
            if texto_com:
                comentario.append(texto_com)
            continue
        if re.match(r'^[A-Za-z_][A-Za-z0-9_]*\s*=', linea):
            comentario = []
            continue
        if linea.startswith('@'):
            partes = linea.split(None, 1)
            expresion, comando = partes[0], (partes[1] if len(partes) > 1 else '')
        else:
            partes = linea.split(None, 5)
            if len(partes) < 6:
                comentario = []
                continue
            expresion, comando = ' '.join(partes[:5]), partes[5]
        entradas.append({'numero': numero, 'expresion': expresion, 'comando': comando,
                         'comentario': ' '.join(comentario)})
        comentario = []
    return entradas


def _palabras(comando):
    try:
        return shlex.split(comando)
    except ValueError:
        return comando.split()


def detalles_comando(comando):
    """Script de `cron_jobs/` (o None), argumentos, archivo de bloqueo (`flock`) y log (`>>`/`>`) de un comando."""
    script = None
    argumentos = []
    palabras = _palabras(comando)
    for i, palabra in enumerate(palabras):
        coincidencia = re.search(r'(?:^|/)cron_jobs/([A-Za-z0-9_]+\.py)$', palabra)
        if coincidencia:
            script = coincidencia.group(1)
            for resto in palabras[i + 1:]:
                if resto in ('>>', '>', '2>&1', '|', '&&', ';') or resto.startswith(('>', '2>')):
                    break
                argumentos.append(resto)
            break
    lock = None
    for i, palabra in enumerate(palabras):
        if palabra.endswith('flock'):
            for resto in palabras[i + 1:]:
                if not resto.startswith('-'):
                    lock = resto
                    break
            break
    log = None
    coincidencia = re.search(r'(?:^|\s)\d?>>?\s*([^\s;&|]+)', comando)
    if coincidencia and not coincidencia.group(1).startswith('&'):
        log = coincidencia.group(1)
    return {'script': script, 'argumentos': ' '.join(argumentos), 'lock': lock, 'log': log}


def _sin_markdown(texto):
    texto = re.sub(r'`([^`]*)`', r'\1', texto)
    texto = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', texto)
    texto = re.sub(r'(\*\*|__)(.+?)\1', r'\2', texto)
    return ' '.join(texto.split())


def descripciones_readme(texto):
    """{script: {'frase', 'si_no', 'frecuencia'}} desde la tabla «Resumen» de `cron_jobs/README.md`."""
    salida = {}
    for linea in (texto or '').splitlines():
        coincidencia = re.match(r'^\|\s*`([A-Za-z0-9_]+\.py)`\s*\|(.*)\|\s*$', linea.strip())
        if not coincidencia:
            continue
        celdas = [_sin_markdown(c) for c in coincidencia.group(2).split('|')]
        celdas += [''] * (3 - len(celdas))
        salida[coincidencia.group(1)] = {'frase': celdas[0], 'si_no': celdas[1], 'frecuencia': celdas[2]}
    return salida


def lineas_documentadas(texto):
    """Las líneas de crontab de los bloques de código de `cron_jobs/README.md` (respaldo si no se lee el real)."""
    lineas, dentro = [], False
    for linea in (texto or '').splitlines():
        if linea.strip().startswith('```'):
            dentro = not dentro
            continue
        if dentro and 'cron_jobs/' in linea and re.match(r'^\s*(@\w+|[\d*/,-]+(\s+[\w*/,-]+){4})\s', linea):
            lineas.append(linea.strip())
    return '\n'.join(lineas)


def unidades_systemd(carpetas):
    """Servicios de systemd que ejecutan un script de `cron_jobs/`: unidad, script, horario y comando."""
    salida = []
    for carpeta in carpetas:
        carpeta = Path(carpeta)
        if not carpeta.is_dir():
            continue
        for servicio in sorted(carpeta.glob('*.service')):
            try:
                texto = servicio.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            coincidencia = re.search(r'^ExecStart=(.*cron_jobs/[A-Za-z0-9_]+\.py.*)$', texto, re.MULTILINE)
            if not coincidencia:
                continue
            comando = coincidencia.group(1).strip()
            horario = 'servicio continuo (systemd)'
            temporizador = servicio.with_suffix('.timer')
            if temporizador.is_file():
                try:
                    texto_timer = temporizador.read_text(encoding='utf-8', errors='replace')
                except OSError:
                    texto_timer = ''
                intervalo = re.search(r'^OnUnitActiveSec=(\S+)', texto_timer, re.MULTILINE)
                calendario = re.search(r'^OnCalendar=(.+)$', texto_timer, re.MULTILINE)
                if intervalo:
                    horario = f'{_intervalo_systemd(intervalo.group(1))} (temporizador de systemd)'
                elif calendario:
                    horario = f'OnCalendar={calendario.group(1).strip()} (temporizador de systemd)'
                else:
                    horario = 'temporizador de systemd'
            detalles = detalles_comando(comando)
            salida.append({'unidad': servicio.name, 'script': detalles['script'], 'horario': horario,
                           'comando': enmascarar(comando)})
        if salida:
            break
    return salida


def _intervalo_systemd(valor):
    coincidencia = re.fullmatch(r'(\d+)\s*(s|sec|min|m|h|hour|d|day)?', valor.strip().lower())
    if not coincidencia:
        return f'cada {valor}'
    numero, unidad = int(coincidencia.group(1)), coincidencia.group(2) or 's'
    nombre = {'s': 'segundo', 'sec': 'segundo', 'min': 'minuto', 'm': 'minuto', 'h': 'hora', 'hour': 'hora',
              'd': 'día', 'day': 'día'}[unidad]
    if numero == 1:
        return f'cada {nombre}'
    plural = 'días' if nombre == 'día' else nombre + 's'
    return f'cada {numero} {plural}'


def apps_del_proyecto(base=BASE):
    """Nombres de los paquetes de primer nivel del repo (carpetas con `__init__.py`)."""
    return {p.parent.name for p in Path(base).glob('*/__init__.py')}


def claves_de_log(scripts, carpeta=CARPETA_CRONS, apps=None):
    """{script: [textos]} para reconocer sus líneas en el log compartido: el nombre del script, su `PROCESO` y los
    módulos del proyecto que importa y ningún otro cron importa (fuera de `core` y los `models`)."""
    apps = apps_del_proyecto() if apps is None else set(apps)
    importados = {}
    procesos = {}
    for script in scripts:
        try:
            texto = (Path(carpeta) / script).read_text(encoding='utf-8', errors='replace')
        except OSError:
            texto = ''
        modulos = set()
        for coincidencia in re.finditer(r'^\s*from\s+([a-z_]+)\.([a-z_]+)\s+import', texto, re.MULTILINE):
            modulos.add(f'{coincidencia.group(1)}.{coincidencia.group(2)}')
        for coincidencia in re.finditer(r'^\s*from\s+([a-z_]+)\s+import\s+([a-z_, ]+?)(?:\s+as\s+\w+)?\s*$', texto,
                                        re.MULTILINE):
            for nombre in coincidencia.group(2).split(','):
                if nombre.strip():
                    modulos.add(f'{coincidencia.group(1)}.{nombre.strip()}')
        importados[script] = {m for m in modulos if m.split('.')[0] in apps
                              and not m.startswith(('core.', 'cron_jobs.')) and not m.endswith('.models')}
        proceso = re.search(r'^PROCESO\s*=\s*[\'"](.+?)[\'"]', texto, re.MULTILINE)
        procesos[script] = proceso.group(1) if proceso else ''
    salida = {}
    for script in scripts:
        otros = set().union(*(importados[s] for s in scripts if s != script)) if len(scripts) > 1 else set()
        claves = [script[:-3]]
        if procesos[script]:
            claves.append(procesos[script])
        claves += sorted(f' {m} ' for m in importados[script] - otros)
        salida[script] = claves
    return salida


def leer_cola_log(ruta, tope=TOPE_LOG):
    """Las líneas de los últimos `tope` bytes de un log, o None si no se puede leer."""
    try:
        with open(ruta, 'rb') as archivo:
            archivo.seek(0, 2)
            tamano = archivo.tell()
            archivo.seek(max(0, tamano - tope))
            datos = archivo.read(tope)
    except OSError:
        return None
    lineas = datos.decode('utf-8', errors='replace').splitlines()
    if tamano > tope and lineas:
        lineas = lineas[1:]
    return lineas


def fecha_de_linea(linea):
    coincidencia = re.match(r'^\[(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)', linea or '')
    return coincidencia.group(1) if coincidencia else ''


def entradas_log(lineas):
    """Agrupa las líneas del log en entradas: una línea, o una traza completa de Python (de «Traceback» a la línea
    del error). Cada entrada: {'texto' (lo que se muestra), 'todo' (para buscar las claves), 'fecha', 'aprox'}.
    Una entrada sin fecha propia lleva la de la última línea fechada anterior, marcada como aproximada."""
    entradas, traza, ultima_fecha = [], None, ''
    for linea in lineas or []:
        if linea.startswith('Traceback'):
            traza = [linea]
            continue
        if traza is not None:
            traza.append(linea)
            if linea and not linea[0].isspace():
                ubicacion = [x for x in traza if 'cron_jobs/' in x and x.strip().startswith('File')]
                donde = ''
                if ubicacion:
                    coincidencia = re.search(r'cron_jobs/([A-Za-z0-9_]+\.py)", line (\d+)', ubicacion[-1])
                    if coincidencia:
                        donde = f' ({coincidencia.group(1)}, línea {coincidencia.group(2)})'
                entradas.append({'texto': f'Error: {linea.strip()}{donde}', 'todo': '\n'.join(traza),
                                 'fecha': ultima_fecha, 'aprox': True})
                traza = None
            continue
        if not linea.strip():
            continue
        fecha = fecha_de_linea(linea)
        if fecha:
            ultima_fecha = fecha
        entradas.append({'texto': linea.rstrip(), 'todo': linea, 'fecha': fecha or ultima_fecha, 'aprox': not fecha})
    return entradas


def lineas_de(lineas, claves, cantidad=LINEAS_POR_TAREA):
    """Las últimas `cantidad` entradas del log que mencionan alguna clave, enmascaradas y recortadas:
    [{'texto', 'fecha', 'aprox'}]."""
    elegidas = []
    for entrada in reversed(entradas_log(lineas)):
        if any(clave in entrada['todo'] for clave in claves):
            texto = enmascarar(entrada['texto'])
            elegidas.append({'texto': texto if len(texto) <= LARGO_LINEA else texto[:LARGO_LINEA] + '…',
                             'fecha': entrada['fecha'], 'aprox': entrada['aprox']})
            if len(elegidas) >= cantidad:
                break
    return list(reversed(elegidas))


def armar_tareas(texto_crontab, scripts_existentes, readme, systemd, leer_log=None, claves=None):
    """Arma lo que muestra la pestaña: tareas de fastchat, otras del servidor, scripts sin programar y faltantes."""
    descripciones = descripciones_readme(readme)
    leer_log = leer_log or leer_cola_log
    claves = claves or {}
    existentes = set(scripts_existentes)
    cache_logs = {}
    tareas, otras, faltantes = [], [], []
    for entrada in parsear_crontab(texto_crontab):
        detalles = detalles_comando(entrada['comando'])
        es_fastchat = bool(detalles['script']) or 'fastchat' in entrada['comando']
        fila = {
            'expresion': entrada['expresion'],
            'horario': humanizar(entrada['expresion']),
            'comando': enmascarar(entrada['comando']),
            'comentario': enmascarar(entrada['comentario']),
            'script': detalles['script'],
            'argumentos': enmascarar(detalles['argumentos']),
            'lock': detalles['lock'],
            'log': detalles['log'],
        }
        if not es_fastchat:
            otras.append(fila)
            continue
        script = detalles['script']
        fila['existe'] = bool(script) and script in existentes
        fila['descripcion'] = descripciones.get(script, {}).get('frase', '') if script else ''
        fila['ancla'] = re.sub(r'[^a-z0-9]+', '-', script.lower()).strip('-') if script else ''
        fila['lineas'] = []
        fila['ultima'] = None
        fila['log_legible'] = None
        if detalles['log'] and script:
            if detalles['log'] not in cache_logs:
                cache_logs[detalles['log']] = leer_log(detalles['log'])
            lineas = cache_logs[detalles['log']]
            fila['log_legible'] = lineas is not None
            if lineas is not None:
                fila['lineas'] = lineas_de(lineas, claves.get(script) or [script[:-3]])
                fila['ultima'] = fila['lineas'][-1] if fila['lineas'] else None
        if script and not fila['existe']:
            faltantes.append(fila)
        tareas.append(fila)
    programados = {t['script'] for t in tareas if t['script']} | {u['script'] for u in systemd if u['script']}
    sin_programar = [{'script': s, 'descripcion': descripciones.get(s, {}).get('frase', ''),
                      'frecuencia': descripciones.get(s, {}).get('frecuencia', ''),
                      'ancla': re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')}
                     for s in sorted(existentes - programados)]
    return {'tareas': tareas, 'otras': otras, 'sin_programar': sin_programar, 'faltantes': faltantes,
            'systemd': systemd}


def tareas_programadas(ejecutar=None, usar_cache=True):
    """Contexto completo de la pestaña, guardado 60 s en caché."""
    if usar_cache:
        guardado = cache.get(CLAVE_CACHE)
        if guardado is not None:
            return guardado
    try:
        readme = README_CRONS.read_text(encoding='utf-8', errors='replace')
    except OSError:
        readme = ''
    scripts = sorted(p.name for p in CARPETA_CRONS.glob('*.py') if p.name != '__init__.py')
    texto, motivo = leer_crontab(ejecutar)
    origen = 'crontab'
    if texto is None:
        texto, origen = lineas_documentadas(readme), 'documentado'
    systemd = unidades_systemd([CARPETA_SYSTEMD, BASE])
    datos = armar_tareas(texto, scripts, readme, systemd, claves=claves_de_log(scripts))
    datos.update({'origen': origen, 'motivo': motivo, 'total_scripts': len(scripts)})
    cache.set(CLAVE_CACHE, datos, SEGUNDOS_CACHE)
    return datos
