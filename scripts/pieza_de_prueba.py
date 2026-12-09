"""Pieza de prueba del Planificador de contenido con las cuentas reales de un usuario. Sin --aplicar ni --revertir solo
mira: no escribe nada (salvo el consumo de IA de --generar-texto, que la plataforma siempre registra).

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/pieza_de_prueba.py --usuario U
      Lista las cuentas de Facebook e Instagram que el Planificador puede usar (id, red, nombre y estado) y comprueba
      cada una contra Graph en solo lectura (`obtener_perfil` y `debug_token`, el mismo código y la misma versión que
      la plataforma): "lista" o el motivo (código de Graph o permiso que falta). Nunca muestra tokens.
  python scripts/pieza_de_prueba.py --usuario U --generar-texto [--guardar-texto ARCHIVO [--sobrescribir]]
      Pide un texto corto con la key GLOBAL de IA (proveedor 7, Huawei MaaS) por `get_provider`, como la plataforma,
      con el Perfil de empresa del usuario, y registra el consumo (`log_consumo`, origen "otro").
  python scripts/pieza_de_prueba.py --usuario U --imagen RUTA
      Valida la imagen con las reglas del Planificador: tipo, tamaño, legible y proporción del feed de Instagram.
  python scripts/pieza_de_prueba.py --usuario U --cuentas 3,7 --texto-archivo ARCHIVO --imagen RUTA [--minutos 15] --aplicar
      Crea UNA pieza en BORRADOR con `whatsapp.planificador` (sus validaciones), título "Prueba del Planificador",
      programada para ahora + n minutos. Nunca la aprueba ni la publica: eso se hace en la pantalla. Si ya existe la
      misma pieza de prueba en borrador, no crea otra. Deja un JSON con los ids en DIRECTORIO_RESPALDO.
  python scripts/pieza_de_prueba.py --revertir JSON
      Descarta esa pieza y borra su imagen si sigue en borrador o ya estaba descartada, y solo si es la pieza de prueba
      del respaldo (mismo título y mismo creador). Si salió o se está publicando, no toca nada y lo dice.

Historia con IA (`--tipo historia`; sin él todo es una publicación del feed, como siempre):
  python scripts/pieza_de_prueba.py --usuario U --tipo historia --generar-texto [--guardar-texto FRASE.txt] [--guardar-pedido PEDIDO.txt]
      La IA propone dos cosas: una FRASE corta (va dentro de la imagen: el texto de una historia no se publica) y el
      PEDIDO de una imagen vertical 9:16 para `scripts/imagen_de_prueba_minimax.py --proporcion 9:16`. No crea nada.
  python scripts/pieza_de_prueba.py --usuario U --tipo historia --imagen RUTA
      Valida que la imagen sea vertical 9:16 (1080 × 1920 recomendado) y dice lo que pasará al aplicar.
  python scripts/pieza_de_prueba.py --usuario U --tipo historia --cuentas 3,7 --imagen RUTA [--texto-archivo FRASE.txt] --aplicar
      Crea UNA historia en BORRADOR (exige imagen vertical 9:16). La frase queda como nota de la pieza; de la historia
      solo sale la imagen. Nunca la aprueba ni la publica. Las cuentas de Facebook piden además `pages_show_list`.
Ver .ai/docs/planificador_contenido.md.
"""
import argparse
import json
import mimetypes
import os
import sys
from datetime import datetime, timedelta

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/planificador'
TITULO = 'Prueba del Planificador'
PROVEEDOR_GLOBAL = 7
MODELO_GLOBAL = 'deepseek-v4.1-flash'
ORIGEN_CONSUMO = 'otro'
PERMISOS_PUBLICAR = {
    'facebook': ('pages_manage_posts', 'pages_read_engagement'),
    'instagram': ('instagram_basic', 'instagram_content_publish'),
}
PERMISOS_HISTORIA = {
    'facebook': ('pages_manage_posts', 'pages_read_engagement', 'pages_show_list'),
    'instagram': ('instagram_basic', 'instagram_content_publish'),
}
TIPOS = ('publicacion', 'historia')
ETIQUETA_FRASE = 'FRASE:'
ETIQUETA_PEDIDO = 'IMAGEN:'
ESTADOS_PUBLICADOS = ('publicando', 'publicada')


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def _limpio(texto, sesion=None, *secretos):
    """Texto sin tokens, claves ni secretos: lo único que se imprime."""
    from whatsapp.planificador_publicar import limpio
    texto = str(texto or '')
    for secreto in secretos:
        if secreto:
            texto = texto.replace(secreto, '***')
    return limpio(texto, sesion)


def usuario_de(nombre):
    from autenticacion.models import Usuario
    usuario = Usuario.objects.filter(username=nombre).first()
    if usuario is None:
        raise SystemExit(f'No existe el usuario "{nombre}".')
    return usuario


def cuentas(usuario):
    from whatsapp import planificador
    return list(planificador.cuentas_destino(usuario))


def servicios_reales():
    from meta.instagram import InstagramService, MessengerService
    return {'instagram': InstagramService(), 'facebook': MessengerService()}


def comprobar(sesion, servicios=None, tipo='publicacion'):
    """(lista, detalle) de una cuenta: token vivo (`obtener_perfil`) y permisos de publicación (`debug_token`; los de
    una historia si `tipo` es 'historia'). Solo lectura. El detalle nunca lleva tokens."""
    from whatsapp import planificador
    from whatsapp.diagnostico_social import _causa_graph, scopes_del_token
    problema = planificador.cuenta_lista(sesion)
    if problema in ('cuenta_eliminada', 'sin_acceso'):
        return False, {'cuenta_eliminada': 'la cuenta está eliminada',
                       'sin_acceso': 'no tiene token guardado: hay que reconectarla'}[problema]
    red = planificador.PROVEEDOR_RED[sesion.proveedor]
    servicio = (servicios or servicios_reales())[red]
    respuesta = servicio.obtener_perfil(sesion.session_id) or {}
    if not respuesta.get('success'):
        error = respuesta.get('error')
        codigo = error.get('code') if isinstance(error, dict) else None
        causa, _solucion = _causa_graph(error)
        return False, _limpio(f'{causa}' + (f' (código {codigo})' if codigo else ''), sesion)
    config = getattr(sesion, 'config_instagram' if red == 'instagram' else 'config_messenger', None)
    scopes, error = scopes_del_token(getattr(config, 'access_token', '') or '')
    if error:
        return False, 'token vivo, pero no se pudieron leer sus permisos: ' + _limpio(error, sesion)
    permisos = PERMISOS_HISTORIA if tipo == 'historia' else PERMISOS_PUBLICAR
    faltan = [permiso for permiso in permisos[red] if permiso not in scopes]
    if faltan:
        return False, 'token vivo, pero falta el permiso ' + ', '.join(faltan)
    if problema:
        return False, 'token y permisos bien, pero la cuenta figura como no conectada en la plataforma'
    return True, 'lista'


def vista_previa(usuario, servicios=None, salida=print, tipo='publicacion'):
    lista = cuentas(usuario)
    if not lista:
        salida('El usuario no tiene cuentas de Facebook ni de Instagram que el Planificador pueda usar.')
        return []
    from whatsapp.planificador import NOMBRE_RED, PROVEEDOR_RED, nombre_cuenta
    resultado = []
    for sesion in lista:
        try:
            lista_ok, detalle = comprobar(sesion, servicios, tipo)
        except Exception as ex:
            lista_ok, detalle = False, f'no se pudo comprobar ({type(ex).__name__})'
        red = NOMBRE_RED[PROVEEDOR_RED[sesion.proveedor]]
        salida(f'{sesion.pk}\t{red}\t{nombre_cuenta(sesion)}\t{sesion.estado}{"" if sesion.activo else " (pausada)"}'
               f'\t{"lista" if lista_ok else "no lista: " + detalle}')
        resultado.append((sesion.pk, lista_ok, detalle))
    return resultado


def clave_global():
    from crm.models import ApiKeyIA
    claves = ApiKeyIA.objects.filter(es_global=True, estado=True, status=True, proveedor=PROVEEDOR_GLOBAL)
    return claves.filter(modelo=MODELO_GLOBAL).order_by('-es_default', 'id').first() or claves.order_by(
        '-es_default', 'id').first()


def contexto_marca(usuario):
    """Solo lo que dice el Perfil de empresa (sin precios). El tono, del primer agente activo; si no hay, cercano."""
    from crm.models import PerfilNegocioIA
    perfil = PerfilNegocioIA.objects.filter(usuario=usuario).first()
    if perfil is None:
        raise SystemExit('El usuario no tiene Perfil de empresa: complétalo antes de generar el texto.')
    agente = perfil.get_agentes().first() if hasattr(perfil, 'get_agentes') else None
    datos = [('Empresa', perfil.nombre_empresa), ('Descripción', perfil.descripcion_empresa),
             ('Público objetivo', perfil.publico_objetivo), ('Ubicación', perfil.localidad),
             ('Industria', getattr(perfil.industria, 'nombre', '')), ('Actividad', getattr(perfil.actividad, 'nombre', '')),
             ('Productos', ', '.join(p.nombre for p in perfil.get_productos()[:10])),
             ('Servicios', ', '.join(s.nombre for s in perfil.get_servicios()[:10]))]
    lineas = [f'{nombre}: {valor}' for nombre, valor in datos if (valor or '').strip()]
    if len(lineas) < 2:
        raise SystemExit('El Perfil de empresa casi no tiene datos: complétalo antes de generar el texto.')
    tono = getattr(agente, 'tono', '') or 'cercano'
    return perfil, '\n'.join(lineas), tono


def prompt_historia(contexto, tono):
    return (
        'Propón una historia de Instagram y Facebook para esta marca. Una historia es una sola imagen vertical: no '
        'lleva texto aparte, así que la frase va dentro de la imagen.\n'
        f'Datos de la marca (usa solo esto; no inventes nada más):\n{contexto}\n\n'
        'Reglas:\n'
        '- Español neutro, sin voseo (usa "tú" o "ustedes").\n'
        f'- Tono {tono}.\n'
        '- La frase: una sola línea de hasta 8 palabras, sin hashtags ni emojis.\n'
        '- El pedido de imagen: una descripción de hasta 60 palabras para un generador de imágenes, en formato '
        'vertical 9:16, con un espacio despejado para poner la frase y sin letras, logotipos ni personas reconocibles.\n'
        '- Sin precios, descuentos, promociones ni promesas que no estén en los datos.\n'
        '- No inventes datos de la empresa (horarios, direcciones, premios, cifras).\n'
        f'Devuelve exactamente dos líneas, sin comillas ni explicaciones:\n{ETIQUETA_FRASE} la frase\n'
        f'{ETIQUETA_PEDIDO} el pedido de imagen'
    )


def propuesta_historia(texto):
    """(frase, pedido de imagen) de la respuesta del modelo. Sale con error si falta alguna de las dos."""
    partes = {}
    for linea in str(texto or '').splitlines():
        limpia = linea.strip().lstrip('-*• ').strip()
        for clave, etiqueta in (('frase', ETIQUETA_FRASE), ('pedido', ETIQUETA_PEDIDO)):
            if limpia.upper().startswith(etiqueta) and clave not in partes:
                partes[clave] = limpia[len(etiqueta):].strip().strip('"«»').strip()
    if not partes.get('frase') or not partes.get('pedido'):
        raise SystemExit('El modelo no devolvió la frase y el pedido de imagen de la historia: vuelve a intentarlo.')
    pedido = partes['pedido']
    if '9:16' not in pedido:
        pedido += ' Formato vertical 9:16.'
    return partes['frase'], pedido


def prompt_para(contexto, tono, tipo='publicacion'):
    if tipo == 'historia':
        return prompt_historia(contexto, tono)
    return (
        'Escribe el texto de una publicación para Facebook e Instagram de esta marca.\n'
        f'Datos de la marca (usa solo esto; no inventes nada más):\n{contexto}\n\n'
        'Reglas:\n'
        '- Español neutro, sin voseo (usa "tú" o "ustedes").\n'
        f'- Tono {tono}.\n'
        '- 2 o 3 frases y una llamada a la acción clara.\n'
        '- Al final, exactamente 3 hashtags.\n'
        '- Sin precios, descuentos, promociones ni promesas que no estén en los datos.\n'
        '- No inventes datos de la empresa (horarios, direcciones, premios, cifras).\n'
        'Devuelve solo el texto de la publicación, sin comillas ni explicaciones.'
    )


def generar_texto(usuario, tipo='publicacion'):
    """(texto, tokens, modelo) con la key global por `get_provider`, registrando el consumo como la plataforma. Para
    una historia el texto trae la frase y el pedido de imagen (`propuesta_historia` los separa)."""
    from agents_ai.ai_actions.base import build_llm, log_consumo
    from crm import topes_ia
    clave = clave_global()
    if clave is None:
        raise SystemExit('No hay una key global activa del proveedor 7 (Huawei MaaS).')
    perfil, contexto, tono = contexto_marca(usuario)
    corte = topes_ia.evaluar_topes(claves=[clave], perfil_id=perfil.id)
    if corte.cortar:
        raise SystemExit(f'La IA está cortada por un tope: {corte.motivo}')
    prompt = prompt_para(contexto, tono, tipo)
    from crm import ia_disponible
    with ia_disponible.autorizar(perfil.id, canal=ia_disponible.CANAL_CONTENIDO):
        llm, modelo, _proveedor = build_llm(clave, force_json=False, max_tokens=400, temperature=0.6)
    try:
        mensaje = llm.invoke(prompt)
    except Exception as ex:
        raise SystemExit('El modelo no respondió: ' + _limpio(f'{type(ex).__name__}: {ex}', None, clave.descripcion))
    tokens = log_consumo(mensaje, apikey_obj=clave, modelo=modelo, origen=ORIGEN_CONSUMO,
                         prompt_preview=f'{"Historia" if tipo == "historia" else "Pieza"} de prueba del Planificador · '
                                        f'{perfil.nombre_empresa or usuario.username}')
    texto = (getattr(mensaje, 'content', None) or str(mensaje) or '').strip().strip('"').strip()
    if not texto:
        raise SystemExit('El modelo devolvió un texto vacío.')
    if clave.descripcion:
        texto = texto.replace(clave.descripcion, '***')
    return texto, tokens, modelo


def escribir_texto(ruta, texto, sobrescribir=False):
    """Guarda el texto sin pisar un archivo que ya exista (salvo `sobrescribir`) y sin seguir enlaces."""
    try:
        if sobrescribir:
            descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), 0o644)
            archivo = os.fdopen(descriptor, 'w', encoding='utf-8')
        else:
            archivo = open(ruta, 'x', encoding='utf-8')
    except FileExistsError:
        raise SystemExit(f'Ya existe {ruta}: elige otro archivo o agrega --sobrescribir.')
    except OSError as ex:
        raise SystemExit(f'No se pudo escribir {ruta}: {ex.strerror or type(ex).__name__}.')
    with archivo:
        archivo.write(texto + '\n')


def archivo_subido(ruta):
    from django.core.files.uploadedfile import SimpleUploadedFile
    if not os.path.isfile(ruta):
        raise SystemExit(f'No existe la imagen {ruta}.')
    with open(ruta, 'rb') as archivo:
        contenido = archivo.read()
    return SimpleUploadedFile(os.path.basename(ruta), contenido,
                              content_type=mimetypes.guess_type(ruta)[0] or 'application/octet-stream')


def validar_imagen(usuario, ruta, tipo='publicacion'):
    """(ok, mensajes, medidas) con las mismas reglas del Planificador: tipo y tamaño del modelo, imagen legible de
    hasta 40 MP, JPEG de 1080 px y proporción del feed de Instagram, o vertical 9:16 si es una historia."""
    from whatsapp import planificador
    form = planificador.PiezaForm(data={}, files={'imagen': archivo_subido(ruta)}, usuario=usuario)
    form.is_valid()
    errores = list(form.errors.get('imagen') or [])
    if errores or not form.jpeg:
        return False, errores or ['No se pudo leer la imagen.'], None
    medidas = form.jpeg[1]
    if tipo == 'historia':
        if not planificador.es_vertical_historia(*medidas):
            return False, [f'{medidas[0]} × {medidas[1]}: no es vertical 9:16 (recomendado 1080 × 1920); la red la '
                           f'recortaría o le dejaría espacio en blanco.'], medidas
        return True, [f'{medidas[0]} × {medidas[1]}: vertical 9:16, válida para una historia de Instagram o de '
                      f'Facebook.'], medidas
    if not planificador.proporcion_valida_ig(*medidas):
        return False, [f'{medidas[0]} × {medidas[1]}: el feed de Instagram acepta de 4:5 a 1.91:1 (sirve solo para '
                       f'Facebook).'], medidas
    return True, [f'{medidas[0]} × {medidas[1]}: válida para Facebook y el feed de Instagram.'], medidas


def ids_de(texto):
    try:
        ids = sorted({int(parte) for parte in str(texto or '').split(',') if parte.strip()})
    except ValueError:
        raise SystemExit('--cuentas lleva ids numéricos separados por comas, por ejemplo 3,7.')
    if not ids:
        raise SystemExit('Falta --cuentas.')
    return ids


def pieza_existente(usuario, texto, ids, tipo='publicacion'):
    from whatsapp.models import PublicacionProgramada
    from whatsapp.planificador import destinos_de
    for pieza in PublicacionProgramada.objects.filter(status=True, usuario_creacion=usuario, titulo=TITULO,
                                                      estado='borrador', texto=texto, tipo=tipo):
        if sorted(d.sesion_id for d in destinos_de(pieza)) == ids:
            return pieza
    return None


def ruta_respaldo(directorio=None):
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'pieza_de_prueba_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(usuario, ids, texto, ruta_imagen, minutos, directorio=None, ahora=None, tipo='publicacion'):
    """Crea la pieza en borrador con el formulario y `guardar` del Planificador. Devuelve (pieza, ruta del JSON o None
    si ya existía). Una historia exige imagen vertical 9:16."""
    from django.db import transaction
    from django.utils import timezone
    from whatsapp import planificador
    if minutos < 1:
        raise SystemExit('--minutos tiene que ser 1 o más.')
    texto = (texto or '').replace('\r\n', '\n').strip()
    existente = pieza_existente(usuario, texto, ids, tipo)
    if existente is not None:
        return existente, None
    if tipo == 'historia':
        if not ruta_imagen:
            raise SystemExit('No se creó la historia: falta --imagen (una historia es una imagen vertical 9:16).')
        vertical, mensajes, _medidas = validar_imagen(usuario, ruta_imagen, tipo)
        if not vertical:
            raise SystemExit('No se creó la historia: ' + ' '.join(str(m) for m in mensajes))
    ahora = ahora or timezone.now()
    datos = {'titulo': TITULO, 'texto': texto, 'enlace': '', 'tipo': tipo, 'cuentas': [str(i) for i in ids],
             'programada_para': (ahora + timedelta(minutes=minutos)).strftime(planificador.FORMATO_FECHA)}
    archivos = {'imagen': archivo_subido(ruta_imagen)} if ruta_imagen else {}
    form = planificador.PiezaForm(datos, archivos, usuario=usuario, ahora=ahora)
    if not form.is_valid():
        errores = '; '.join(f'{campo}: {" ".join(mensajes)}' for campo, mensajes in form.errors.items())
        raise SystemExit('No se creó la pieza: ' + errores)
    with transaction.atomic():
        pieza = planificador.guardar(form, usuario, None)
    respaldo = {'fecha': datetime.now().isoformat(timespec='seconds'), 'usuario_id': usuario.pk, 'pieza_id': pieza.pk,
                'tipo': pieza.tipo, 'destinos': sorted(d.pk for d in planificador.destinos_de(pieza)), 'cuentas': ids,
                'imagen': pieza.imagen.name if pieza.imagen else '',
                'programada_para': pieza.programada_para.isoformat(timespec='minutes')}
    ruta = ruta_respaldo(directorio)
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)
    return pieza, ruta


def revertir(ruta, salida=print):
    """Descarta la pieza del JSON y borra su imagen si sigue en borrador o ya estaba descartada. Devuelve True si quedó
    descartada y sin imagen."""
    from autenticacion.models import Usuario
    from django.db import transaction
    from whatsapp import planificador
    from whatsapp.models import DestinoPublicacion, PublicacionProgramada
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    pieza = PublicacionProgramada.objects.filter(pk=respaldo['pieza_id']).first()
    if pieza is None:
        salida('La pieza ya no existe: no hay nada que revertir.')
        return False
    if pieza.titulo != TITULO or pieza.usuario_creacion_id != respaldo.get('usuario_id'):
        salida(f'La pieza {pieza.pk} no es la pieza de prueba de este respaldo (título o creador distintos): no se toca.')
        return False
    salio = DestinoPublicacion.objects.filter(publicacion=pieza, estado__in=ESTADOS_PUBLICADOS).exists()
    if salio or pieza.estado in ESTADOS_PUBLICADOS:
        salida(f'La pieza {pieza.pk} ya salió o se está publicando: no se borra nada. Si hace falta, bórrala de la red.')
        return False
    if pieza.status and pieza.estado != 'borrador':
        salida(f'La pieza {pieza.pk} está "{pieza.get_estado_display()}" (alguien la aprobó): no se toca. '
               f'Descártala desde el Planificador.')
        return False
    if pieza.status:
        usuario = Usuario.objects.get(pk=respaldo['usuario_id'])
        try:
            with transaction.atomic():
                planificador.descartar(usuario, pieza.pk)
        except planificador.CambioNoPermitido as ex:
            salida(f'No se descartó la pieza {pieza.pk}: {ex}')
            return False
        pieza.refresh_from_db()
    if pieza.imagen:
        nombre = pieza.imagen.name
        with transaction.atomic():
            PublicacionProgramada.objects.filter(pk=pieza.pk, imagen=nombre).update(imagen='')
            transaction.on_commit(lambda: planificador.almacen_de_imagenes().delete(nombre))
    salida(f'Pieza {pieza.pk} descartada y sin imagen.')
    return True


def main(argumentos=None, servicios=None):
    parser = argparse.ArgumentParser(description='Pieza de prueba del Planificador (vista previa por defecto).')
    parser.add_argument('--usuario')
    parser.add_argument('--tipo', choices=TIPOS, default='publicacion')
    parser.add_argument('--generar-texto', action='store_true')
    parser.add_argument('--guardar-texto')
    parser.add_argument('--guardar-pedido', help='Con --tipo historia: guarda el pedido de imagen 9:16 que propone la IA.')
    parser.add_argument('--imagen')
    parser.add_argument('--cuentas')
    parser.add_argument('--texto-archivo')
    parser.add_argument('--minutos', type=int, default=15)
    parser.add_argument('--aplicar', action='store_true')
    parser.add_argument('--revertir')
    parser.add_argument('--sobrescribir', action='store_true', help='Permite reemplazar el archivo de --guardar-texto.')
    opciones = parser.parse_args(argumentos)
    if opciones.revertir:
        revertir(opciones.revertir)
        return 0
    if not opciones.usuario:
        parser.error('Falta --usuario.')
    usuario = usuario_de(opciones.usuario)
    historia = opciones.tipo == 'historia'
    if opciones.guardar_pedido and not historia:
        parser.error('--guardar-pedido solo va con --tipo historia.')
    if opciones.aplicar:
        if not opciones.texto_archivo and not historia:
            parser.error('--aplicar necesita --texto-archivo.')
        texto = ''
        if opciones.texto_archivo:
            with open(opciones.texto_archivo, encoding='utf-8') as archivo:
                texto = archivo.read()
        pieza, ruta = aplicar(usuario, ids_de(opciones.cuentas), texto, opciones.imagen, opciones.minutos,
                              tipo=opciones.tipo)
        nombre = 'historia' if historia else 'pieza'
        if ruta is None:
            print(f'Ya existe la {nombre} de prueba {pieza.pk} en borrador con este texto y estas cuentas: no se creó otra.')
        else:
            print(f'{nombre.capitalize()} {pieza.pk} creada en BORRADOR para {pieza.programada_para:%d/%m/%Y %H:%M}. No está '
                  f'aprobada: apruébala en /publicaciones/planificador/?pieza={pieza.pk} para que salga.')
            if historia:
                print('De la historia solo sale la imagen: el texto queda como nota de la pieza y no se publica.')
            print(f'Respaldo: {ruta}')
            print(f'Revertir: python scripts/pieza_de_prueba.py --revertir {ruta}')
        return 0
    print('Cuentas que el Planificador puede usar (id, red, nombre, estado, comprobación en Graph):')
    vista_previa(usuario, servicios, tipo=opciones.tipo)
    if opciones.imagen:
        ok, mensajes, _medidas = validar_imagen(usuario, opciones.imagen, opciones.tipo)
        print(('Imagen OK: ' if ok else 'Imagen NO sirve: ') + ' '.join(mensajes))
    if opciones.generar_texto:
        for ruta in (opciones.guardar_texto, opciones.guardar_pedido):
            if ruta and not opciones.sobrescribir and os.path.lexists(ruta):
                raise SystemExit(f'Ya existe {ruta}: elige otro archivo o agrega --sobrescribir.')
        texto, tokens, modelo = generar_texto(usuario, opciones.tipo)
        pedido = ''
        if historia:
            texto, pedido = propuesta_historia(texto)
            print(f'Propuesta de historia ({modelo}, {tokens} tokens):\nFrase (va dentro de la imagen): {texto}\n'
                  f'Pedido de imagen vertical 9:16: {pedido}')
        else:
            print(f'Texto generado ({modelo}, {tokens} tokens):\n{texto}')
        if opciones.guardar_texto:
            escribir_texto(opciones.guardar_texto, texto, opciones.sobrescribir)
            print(f'Guardado en {opciones.guardar_texto}')
        if opciones.guardar_pedido:
            escribir_texto(opciones.guardar_pedido, pedido, opciones.sobrescribir)
            print(f'Pedido de imagen guardado en {opciones.guardar_pedido}')
    if historia:
        print('\nEsto es lo que pasará con --aplicar: se crea UNA historia en BORRADOR para las cuentas de --cuentas, con '
              'la imagen de --imagen (vertical 9:16). De la historia solo sale la imagen; el texto queda como nota y no '
              'se publica. No se aprueba ni se publica: eso lo decide una persona en la pantalla.')
        print('Modo vista previa: no se creó ninguna pieza. Para crearla: --tipo historia --cuentas --imagen --aplicar')
    else:
        print('\nModo vista previa: no se creó ninguna pieza. Para crearla: --cuentas --texto-archivo --imagen --aplicar')
    return 0


if __name__ == '__main__':
    preparar_django()
    sys.exit(main())
