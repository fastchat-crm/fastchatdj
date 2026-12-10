"""Documentación de la plataforma (/seguridad/documentacion/) armada con los documentos vivos del repositorio.

Fuentes: `.ai/docs/*.md` (y `propuestas/`), el `README.md` de cada app, `docs/*.md` y los `README.md`, `AGENTS.md` y
`CLAUDE.md` de la raíz. Lo que cambia en esos archivos aparece aquí sin tocar plantillas: el índice, los grupos, el
título (primer `# `), el resumen (primer párrafo) y la fecha salen del propio archivo.

El Markdown se dibuja con `markdown-it-py` sin HTML crudo (todo `<...>` del archivo sale escapado) y el resultado pasa
por `nh3` con una lista blanca. Los enlaces a otro `.md` conocido se vuelven enlaces de esta pantalla y los relativos a
archivos del repo se quitan. Lo dibujado se guarda en memoria por archivo y fecha de modificación.

Páginas (`?pagina=`): `inicio`, `doc-<slug>`, `buscar` (`q`), `cambios` (git log), `cron` (solo superusuario, en
`seguridad/funciones_tareas_programadas.py`) y las guías escritas a mano de `GUIAS`.
"""
import re
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

BASE = Path(settings.BASE_DIR)
RUTA = '/seguridad/documentacion/'
PAGINA_INICIO = 'inicio'
CLAVE_CACHE_CAMBIOS = 'documentacion_cambios_v1'
SEGUNDOS_CACHE = 60
MAX_RESULTADOS = 40
MAX_FRAGMENTOS = 3

GRUPO_FUNCIONES = 'Funcionalidades'
GRUPO_MODULOS = 'Módulos del código'
GRUPO_GUIAS_TECNICAS = 'Guías técnicas'
GRUPO_ESTUDIOS = 'Estudios y planes'
GRUPO_DESARROLLO = 'Para desarrolladores'
GRUPO_GUIAS = 'Guías paso a paso'
ORDEN_GRUPOS = [GRUPO_FUNCIONES, GRUPO_MODULOS, GRUPO_GUIAS_TECNICAS, GRUPO_ESTUDIOS, GRUPO_DESARROLLO]
PREFIJOS_ESTUDIO = ('estudio', 'megaestudio', 'diseno_', 'repos_', 'diagramacion_', 'plan_', 'evaluacion_')
DOC_FUNCIONALIDADES = 'funcionalidades'

GUIAS = {
    'conectar-whatsapp-business': ('Conectar WhatsApp Business API', 'whatsapp/docs/conectar_whatsapp_business.html'),
    'conectar-instagram-tiktok': ('Instagram, Facebook y TikTok: conexión y tokens', 'docs/conexion_instagram_tiktok.html'),
    'sesiones-whatsapp': ('Sesiones WhatsApp: guía del número', 'docs/sesiones_whatsapp.html'),
    'mensajeria-instantanea': ('Mensajería instantánea: crear y operar un flujo', 'docs/mensajeria_instantanea.html'),
    'webhooks': ('Webhooks', 'docs/webhooks.html'),
    'novedades': ('Novedades anteriores', 'docs/novedades.html'),
}
ALIAS = {'plataforma': PAGINA_INICIO}

ETIQUETAS = {
    'a', 'b', 'blockquote', 'br', 'code', 'del', 'div', 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'li',
    'ol', 'p', 'pre', 's', 'span', 'strong', 'sub', 'sup', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul',
}
ATRIBUTOS = {
    'a': {'href', 'title'}, 'code': {'class'}, 'ol': {'start'},
    'h1': {'id'}, 'h2': {'id'}, 'h3': {'id'}, 'h4': {'id'}, 'h5': {'id'}, 'h6': {'id'},
}

_memoria = {'firma': None, 'catalogo': None, 'textos': {}, 'normales': {}, 'html': {}}


def normalizar(texto):
    """Minúsculas y sin tildes, letra por letra (mismo largo que el original, para resaltar coincidencias)."""
    salida = []
    for letra in texto or '':
        base = unicodedata.normalize('NFD', letra)[0].lower()
        salida.append(base[0] if base else letra)
    return ''.join(salida)


def ancla(texto):
    """Id de un título: «Uso y costos (2026-12-10)» → `uso-y-costos-2026-12-10`."""
    return re.sub(r'[^a-z0-9]+', '-', normalizar(texto)).strip('-') or 'seccion'


def _texto_plano(markdown):
    texto = re.sub(r'`([^`]*)`', r'\1', markdown)
    texto = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', texto)
    texto = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', texto)
    texto = re.sub(r'(?<![A-Za-z0-9])_{1,2}([^_]+)_{1,2}(?![A-Za-z0-9])', r'\1', texto)
    return re.sub(r'\s+', ' ', texto).strip()


def _archivos():
    rutas = []
    for patron in ('.ai/docs/*.md', '.ai/docs/propuestas/*.md', '*/README.md', 'docs/*.md'):
        rutas.extend(p for p in BASE.glob(patron) if p.is_file())
    for nombre in ('README.md', 'AGENTS.md', 'CLAUDE.md'):
        ruta = BASE / nombre
        if ruta.is_file():
            rutas.append(ruta)
    vistos, salida = set(), []
    for ruta in rutas:
        relativa = ruta.relative_to(BASE).as_posix()
        if relativa in vistos or relativa.startswith(('venv/', 'node_modules/', 'static/', 'media/')):
            continue
        vistos.add(relativa)
        salida.append(ruta)
    return salida


def slug_de(relativa):
    """Slug estable de un documento a partir de su ruta en el repo."""
    if relativa.startswith('.ai/docs/propuestas/'):
        base = 'propuesta-' + relativa.rsplit('/', 1)[1][:-3]
    elif relativa.startswith('.ai/docs/'):
        base = relativa.rsplit('/', 1)[1][:-3]
    elif relativa.startswith('docs/'):
        base = 'docs-' + relativa[5:-3]
    elif relativa.endswith('/README.md'):
        base = relativa.split('/', 1)[0] + '-readme'
    else:
        base = 'raiz-' + relativa[:-3]
    return re.sub(r'[^a-z0-9_-]+', '-', base.lower()).strip('-')


def grupo_de(relativa, titulo):
    nombre = relativa.rsplit('/', 1)[-1].lower()
    if relativa.startswith('.ai/docs/propuestas/'):
        return GRUPO_ESTUDIOS
    if relativa.startswith('.ai/docs/'):
        if nombre.startswith(PREFIJOS_ESTUDIO) or normalizar(titulo).startswith('estudio'):
            return GRUPO_ESTUDIOS
        return GRUPO_FUNCIONES
    if relativa.startswith('docs/'):
        return GRUPO_GUIAS_TECNICAS
    if relativa.endswith('/README.md'):
        return GRUPO_MODULOS
    return GRUPO_DESARROLLO


def _ficha(ruta, texto, modificado):
    relativa = ruta.relative_to(BASE).as_posix()
    titulo = ''
    resumen = ''
    parrafo = []
    dentro_codigo = False
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia.startswith('```'):
            dentro_codigo = not dentro_codigo
            continue
        if dentro_codigo:
            continue
        if not titulo and limpia.startswith('# '):
            titulo = _texto_plano(limpia[2:])
            continue
        if resumen:
            break
        if not limpia:
            if parrafo:
                resumen = _texto_plano(' '.join(parrafo))
            parrafo = []
            continue
        if limpia.startswith(('#', '|', '---', '```', '<')):
            if parrafo:
                resumen = _texto_plano(' '.join(parrafo))
            parrafo = []
            continue
        parrafo.append(limpia.lstrip('> -*'))
    if not resumen and parrafo:
        resumen = _texto_plano(' '.join(parrafo))
    if not titulo:
        titulo = relativa
    app = relativa.split('/', 1)[0]
    if relativa.endswith('/README.md') and '/' in relativa and not normalizar(titulo).startswith(app.lower()):
        titulo = f'{app}/ · {titulo}'
    if len(resumen) > 220:
        resumen = resumen[:217].rsplit(' ', 1)[0] + '…'
    palabras = len(texto.split())
    return {
        'slug': slug_de(relativa),
        'ruta': relativa,
        'titulo': titulo,
        'grupo': grupo_de(relativa, titulo),
        'resumen': resumen,
        'modificado': datetime.fromtimestamp(modificado),
        'palabras': palabras,
        'minutos': max(1, round(palabras / 220)),
        'url': f'{RUTA}?pagina=doc-{slug_de(relativa)}',
    }


def catalogo():
    """Lista de documentos (dicts) ordenada por grupo y título. Se rehace sola si un archivo cambia."""
    archivos = _archivos()
    firma = []
    for ruta in archivos:
        try:
            estado = ruta.stat()
        except OSError:
            continue
        firma.append((ruta.as_posix(), estado.st_mtime_ns, estado.st_size))
    firma = tuple(sorted(firma))
    if _memoria['firma'] == firma and _memoria['catalogo'] is not None:
        return _memoria['catalogo']
    fichas, textos = [], {}
    for ruta_txt, mtime_ns, _tamano in firma:
        ruta = Path(ruta_txt)
        try:
            texto = ruta.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        ficha = _ficha(ruta, texto, mtime_ns / 1e9)
        fichas.append(ficha)
        textos[ficha['slug']] = texto
    orden = {g: i for i, g in enumerate(ORDEN_GRUPOS)}
    fichas.sort(key=lambda f: (orden.get(f['grupo'], 99), f['slug'] != DOC_FUNCIONALIDADES, normalizar(f['titulo'])))
    _memoria.update({'firma': firma, 'catalogo': fichas, 'textos': textos, 'normales': {}, 'html': {}})
    return fichas


def documento(slug):
    """La ficha de un documento o None."""
    return next((d for d in catalogo() if d['slug'] == slug), None)


def _markdown():
    from markdown_it import MarkdownIt
    return MarkdownIt('commonmark', {'html': False, 'linkify': False}).enable(['table', 'strikethrough'])


def _destino_enlace(href, carpeta, por_ruta):
    """Href final de un enlace del documento: externo o de la app tal cual, `.md` conocido → esta pantalla, el resto
    (archivos del repo) → None."""
    if not href:
        return None
    if href.startswith('#') or href.startswith('/') or re.match(r'^(https?|mailto):', href, re.IGNORECASE):
        return href
    if re.match(r'^[a-z][a-z0-9+.-]*:', href, re.IGNORECASE):
        return None
    camino, _, fragmento = href.partition('#')
    try:
        destino = (carpeta / camino).resolve().relative_to(BASE.resolve()).as_posix()
    except (ValueError, OSError):
        return None
    slug = por_ruta.get(destino)
    if not slug:
        return None
    return f'{RUTA}?pagina=doc-{slug}' + (f'#{ancla(fragmento)}' if fragmento else '')


def dibujar(texto, relativa='', quitar_titulo=True):
    """(html seguro, índice) de un Markdown. El índice son los títulos ## y ### con su id."""
    import nh3
    md = _markdown()
    fichas = catalogo()
    por_ruta = {f['ruta']: f['slug'] for f in fichas}
    carpeta = (BASE / relativa).parent if relativa else BASE
    originales = md.parse(texto or '')
    tokens = []
    usados = {}
    indice = []
    saltar = 0
    for i, token in enumerate(originales):
        if saltar:
            saltar -= 1
            continue
        if token.type == 'heading_open':
            contenido = originales[i + 1].content if i + 1 < len(originales) else ''
            if quitar_titulo and token.tag == 'h1' and not indice and not tokens:
                saltar = 2
                continue
            base = ancla(_texto_plano(contenido))
            usados[base] = usados.get(base, 0) + 1
            identificador = base if usados[base] == 1 else f'{base}-{usados[base]}'
            token.attrSet('id', identificador)
            if token.tag in ('h2', 'h3'):
                indice.append({'id': identificador, 'texto': _texto_plano(contenido), 'nivel': int(token.tag[1])})
        if token.type == 'inline' and token.children:
            for hijo in token.children:
                if hijo.type == 'link_open':
                    destino = _destino_enlace(hijo.attrGet('href'), carpeta, por_ruta)
                    if destino:
                        hijo.attrSet('href', destino)
                    else:
                        hijo.attrs.pop('href', None)
        if token.type in ('th_open', 'td_open'):
            token.attrs.pop('style', None)
        tokens.append(token)
    html = md.renderer.render(tokens, md.options, {})
    limpio = nh3.clean(html, tags=ETIQUETAS, attributes=ATRIBUTOS, url_schemes={'http', 'https', 'mailto'},
                       link_rel='noopener noreferrer nofollow', strip_comments=True)
    limpio = limpio.replace('<table>', '<div class="table-responsive docs-md-tabla"><table class="table table-sm">')
    limpio = limpio.replace('</table>', '</table></div>')
    return limpio, indice


def dibujar_documento(ficha):
    """(html, índice) de un documento del catálogo, guardado en memoria por archivo y fecha."""
    clave = (ficha['slug'], ficha['modificado'])
    if clave in _memoria['html']:
        return _memoria['html'][clave]
    texto = _memoria['textos'].get(ficha['slug'], '')
    resultado = dibujar(texto, ficha['ruta'])
    _memoria['html'][clave] = resultado
    return resultado


def seccion_markdown(texto, prefijo):
    """El bloque `## <prefijo>…` de un Markdown hasta el siguiente `## `, o ''."""
    lineas = (texto or '').splitlines()
    inicio = next((i for i, l in enumerate(lineas) if l.startswith('## ') and normalizar(l[3:]).startswith(
        normalizar(prefijo))), None)
    if inicio is None:
        return ''
    fin = next((i for i in range(inicio + 1, len(lineas)) if lineas[i].startswith('## ')), len(lineas))
    return '\n'.join(lineas[inicio + 1:fin]).strip()


def _fragmentos(texto, terminos):
    """Hasta `MAX_FRAGMENTOS` líneas del texto con el primer término, partidas en [(texto, resaltado)]."""
    salida = []
    for linea in texto.splitlines():
        plano = _texto_plano(linea.lstrip('#>|- '))
        normal = normalizar(plano)
        if not plano or terminos[0] not in normal:
            continue
        posicion = normal.find(terminos[0])
        inicio = max(0, posicion - 90)
        fin = min(len(plano), posicion + 160)
        recorte, recorte_normal = plano[inicio:fin], normal[inicio:fin]
        partes, cursor = [], 0
        patron = re.compile('|'.join(re.escape(t) for t in sorted(terminos, key=len, reverse=True)))
        for coincidencia in patron.finditer(recorte_normal):
            if coincidencia.start() > cursor:
                partes.append((recorte[cursor:coincidencia.start()], False))
            partes.append((recorte[coincidencia.start():coincidencia.end()], True))
            cursor = coincidencia.end()
        if cursor < len(recorte):
            partes.append((recorte[cursor:], False))
        if inicio > 0:
            partes.insert(0, ('…', False))
        if fin < len(plano):
            partes.append(('…', False))
        salida.append(partes)
        if len(salida) >= MAX_FRAGMENTOS:
            break
    return salida


def buscar(consulta):
    """Documentos que tienen todas las palabras de la consulta (sin tildes ni mayúsculas), los de título primero."""
    terminos = [t for t in normalizar(consulta).split() if len(t) >= 2][:8]
    if not terminos:
        return []
    resultados = []
    for ficha in catalogo():
        texto = _memoria['textos'].get(ficha['slug'], '')
        if ficha['slug'] not in _memoria['normales']:
            _memoria['normales'][ficha['slug']] = normalizar(texto)
        normal = _memoria['normales'][ficha['slug']]
        titulo = normalizar(ficha['titulo'])
        if not all(t in normal or t in titulo for t in terminos):
            continue
        veces = sum(normal.count(t) for t in terminos)
        en_titulo = sum(1 for t in terminos if t in titulo)
        resultados.append({'doc': ficha, 'veces': veces, 'puntaje': en_titulo * 1000 + veces,
                           'fragmentos': _fragmentos(texto, terminos)})
    resultados.sort(key=lambda r: (-r['puntaje'], normalizar(r['doc']['titulo'])))
    return resultados[:MAX_RESULTADOS]


def cambios_recientes(dias=60, maximo=300, ejecutar=None, usar_cache=True):
    """{'dias': [{'fecha', 'cambios': [{'sha', 'texto'}]}], 'motivo'} con el git log del repo, 60 s en caché."""
    from seguridad.funciones_tareas_programadas import enmascarar
    if usar_cache:
        guardado = cache.get(CLAVE_CACHE_CAMBIOS)
        if guardado is not None:
            return guardado
    ejecutar = ejecutar or subprocess.run
    try:
        res = ejecutar(['git', '-C', str(BASE), 'log', f'--since={int(dias)}.days', '--date=short',
                        '--format=%h%x1f%ad%x1f%s', '-n', str(int(maximo))],
                       capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        res = None
    if res is None or res.returncode != 0:
        datos = {'dias': [], 'total': 0, 'motivo': 'No se pudo leer el historial de git del servidor.'}
    else:
        por_dia = {}
        total = 0
        for linea in (res.stdout or '').splitlines():
            partes = linea.split('\x1f')
            if len(partes) != 3:
                continue
            por_dia.setdefault(partes[1], []).append({'sha': partes[0], 'texto': enmascarar(partes[2])})
            total += 1
        datos = {'dias': [{'fecha': f, 'cambios': c} for f, c in por_dia.items()], 'total': total, 'motivo': ''}
    cache.set(CLAVE_CACHE_CAMBIOS, datos, SEGUNDOS_CACHE)
    return datos


def indice_lateral(es_superusuario):
    """Grupos del índice lateral: [{'titulo', 'items': [{'nombre', 'slug', 'url'}]}]."""
    fichas = catalogo()
    inicio = [{'nombre': 'Inicio', 'slug': PAGINA_INICIO, 'url': f'{RUTA}?pagina={PAGINA_INICIO}'}]
    principal = documento(DOC_FUNCIONALIDADES)
    if principal:
        inicio.append({'nombre': 'Mapa de funcionalidades', 'slug': f'doc-{principal["slug"]}', 'url': principal['url']})
    inicio.append({'nombre': 'Historial de cambios', 'slug': 'cambios', 'url': f'{RUTA}?pagina=cambios'})
    if es_superusuario:
        inicio.append({'nombre': 'Tareas programadas (cron)', 'slug': 'cron', 'url': f'{RUTA}?pagina=cron'})
    grupos = [{'titulo': 'Inicio', 'items': inicio}]
    for nombre in ORDEN_GRUPOS:
        items = [{'nombre': f['titulo'], 'slug': f'doc-{f["slug"]}', 'url': f['url']} for f in fichas
                 if f['grupo'] == nombre and f['slug'] != DOC_FUNCIONALIDADES]
        if items:
            grupos.append({'titulo': nombre, 'items': items})
    grupos.append({'titulo': GRUPO_GUIAS, 'items': [{'nombre': titulo, 'slug': slug, 'url': f'{RUTA}?pagina={slug}'}
                                                   for slug, (titulo, _p) in GUIAS.items()]})
    return grupos


def contexto_pagina(pagina, consulta, es_superusuario, refrescar=False):
    """(plantilla, contexto) de la página pedida. La pestaña de cron solo la ve el superusuario."""
    pagina = ALIAS.get(pagina or '', pagina or PAGINA_INICIO)
    datos = {
        'sidebar': indice_lateral(es_superusuario),
        'slug_actual': pagina,
        'es_superusuario': es_superusuario,
        'consulta': (consulta or '')[:120],
        'url_docs': RUTA,
    }
    if pagina == 'cron':
        if not es_superusuario:
            datos['aviso'] = 'Las tareas programadas solo las ve el superusuario.'
            pagina = PAGINA_INICIO
            datos['slug_actual'] = pagina
        else:
            from seguridad.funciones_tareas_programadas import tareas_programadas
            datos.update(tareas_programadas(usar_cache=not refrescar))
            datos['titulo'] = 'Tareas programadas (cron)'
            datos['doc_crons'] = documento('cron_jobs-readme')
            return 'docs/tareas_programadas.html', datos
    if pagina in GUIAS:
        titulo, plantilla = GUIAS[pagina]
        datos['titulo'] = titulo
        datos['breadcrumb'] = [{'nombre': 'Documentación', 'url': RUTA}, {'nombre': titulo, 'url': None}]
        return plantilla, datos
    if pagina == 'buscar' and datos['consulta'].strip():
        datos['resultados'] = buscar(datos['consulta'])
        datos['titulo'] = 'Buscar en la documentación'
        return 'docs/buscar.html', datos
    if pagina == 'cambios':
        datos.update(cambios_recientes(usar_cache=not refrescar))
        datos['titulo'] = 'Historial de cambios'
        return 'docs/cambios.html', datos
    if pagina.startswith('doc-'):
        ficha = documento(pagina[4:])
        if ficha:
            html, indice = dibujar_documento(ficha)
            datos.update({'doc': ficha, 'html': html, 'indice': indice, 'titulo': ficha['titulo']})
            return 'docs/documento.html', datos
        datos['aviso'] = 'Ese documento ya no existe; puede que lo hayan renombrado.'
    fichas = catalogo()
    principal = documento(DOC_FUNCIONALIDADES)
    novedades = seccion_markdown(_memoria['textos'].get(DOC_FUNCIONALIDADES, ''), 'Novedades')
    datos.update({
        'titulo': 'Documentación',
        'slug_actual': PAGINA_INICIO,
        'principal': principal,
        'novedades_html': dibujar(novedades, principal['ruta'] if principal else '', quitar_titulo=False)[0]
        if novedades else '',
        'grupos': [{'titulo': g, 'docs': [f for f in fichas if f['grupo'] == g]} for g in ORDEN_GRUPOS
                   if any(f['grupo'] == g for f in fichas)],
        'total_docs': len(fichas),
        'cambios': cambios_recientes()['dias'][:3],
    })
    return 'docs/inicio.html', datos
