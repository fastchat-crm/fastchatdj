"""Deja una regla de respuesta automática de prueba por cuenta de Instagram y Facebook de un usuario. Por defecto solo muestra el plan.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/reglas_de_prueba.py --usuario NOMBRE                       vista previa: cuentas, comprobaciones y reglas; no escribe
  python scripts/reglas_de_prueba.py --usuario NOMBRE --aplicar             crea las reglas (con respaldo JSON)
  python scripts/reglas_de_prueba.py --usuario NOMBRE --cuenta 12 --cuenta 15   solo esas cuentas (id de la sesión)
  python scripts/reglas_de_prueba.py --revertir RESPALDO.json               pausa y da de baja solo las reglas de ese respaldo

La vista previa solo LEE de Meta: comprueba, por cuenta, el token, los permisos de comentarios y mensajería y la suscripción del
webhook, sin imprimir nunca un token ni el texto crudo de un error. `--aplicar` crea UNA regla por cuenta con las mismas validaciones del
asistente (`whatsapp/asistente_reglas.py` y `view_reglas_comentarios._validar`): activa, para todas las publicaciones, con respuesta
pública que rota y mensaje privado sin botón. Es idempotente (no repite una regla de la misma cuenta con el mismo nombre) y va en una
transacción. El respaldo se escribe antes de confirmar. Nunca usa la etiqueta de agente humano de Meta.
"""
import argparse
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/reglas_prueba'
NOMBRE_REGLA = 'Prueba · interés en software'
PALABRAS = 'info, información, precio, precios, cotización, software, sistema, quiero'
RESPUESTA_PUBLICA = '¡Gracias por tu interés, {usuario}! Te escribimos por mensaje privado.'
VARIANTES = '\n'.join((
    '¡Hola {usuario}! Ya te escribimos por mensaje privado 📩',
    'Gracias por comentar, {usuario}. Revisa tus mensajes privados.',
    '{usuario}, te enviamos la información por mensaje privado.',
))
MENSAJE_PRIVADO = ('Hola {usuario}, gracias por comentar. En Código Base desarrollamos software a medida y administramos '
                   'servidores para empresas. Cuéntanos qué necesita tu empresa y te ayudamos.')
CANAL_POR_PROVEEDOR = {'instagram': 'instagram', 'messenger': 'facebook'}
RED_TEXTO = {'instagram': 'Instagram', 'facebook': 'Facebook'}
PERMISOS = {
    'instagram': (
        ('Leer y responder comentarios', ('instagram_manage_comments',)),
        ('Enviar el mensaje privado desde un comentario', ('instagram_manage_comments', 'instagram_manage_messages', 'pages_messaging')),
    ),
    'facebook': (
        ('Leer comentarios', ('pages_read_user_content',)),
        ('Responder en público', ('pages_manage_engagement',)),
        ('Enviar el mensaje privado desde un comentario', ('pages_messaging',)),
    ),
}
CAMPOS_WEBHOOK = {
    'instagram': ('comments', 'messages', 'messaging_postbacks'),
    'facebook': ('feed', 'messages', 'messaging_postbacks'),
}
OBJETO_WEBHOOK = {'instagram': 'instagram', 'facebook': 'page'}


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def cuentas_del_usuario(usuario, solo=None):
    """[(sesion, canal)] de Instagram y Facebook activas del usuario. Solo lee."""
    from whatsapp.models import SesionWhatsApp
    filas = SesionWhatsApp.objects.filter(usuario=usuario, status=True, proveedor__in=list(CANAL_POR_PROVEEDOR)).order_by('pk')
    return [(s, CANAL_POR_PROVEEDOR[s.proveedor]) for s in filas if not solo or s.pk in solo]


def _config(sesion, canal):
    return getattr(sesion, 'config_instagram' if canal == 'instagram' else 'config_messenger', None)


def _get(url, token, params=None, obtener=None):
    """GET de solo lectura con el token en el encabezado. Devuelve (datos, texto de error sin secretos)."""
    if obtener is None:
        import requests
        obtener = requests.get
    try:
        respuesta = obtener(url, params=params or {}, headers={'Authorization': f'Bearer {token}'}, timeout=20)
        datos = respuesta.json()
    except Exception as ex:
        return None, f'sin respuesta ({type(ex).__name__})'
    error = datos.get('error') if isinstance(datos, dict) else None
    if respuesta.status_code >= 400 or error:
        codigo = error.get('code') if isinstance(error, dict) else respuesta.status_code
        return None, f'Meta respondió con el código {codigo}'
    return datos, ''


def comprobar(sesion, canal, obtener=None):
    """[(estado, texto)] con estado OK, FALTA o ?. Solo lectura contra Graph. Nunca incluye tokens."""
    from meta.credenciales import get_meta_app_credentials
    from meta.urls import GRAPH_API_VERSION
    base = f'https://graph.facebook.com/{GRAPH_API_VERSION}'
    config = _config(sesion, canal)
    token = (getattr(config, 'access_token', '') or '').strip() if config else ''
    identificador = str(getattr(config, 'ig_user_id' if canal == 'instagram' else 'page_id', '') or '') if config else ''
    if not (config and token and identificador):
        return [('FALTA', 'La cuenta no tiene token o identificador guardado.')]
    resultados = []
    datos, error = _get(f'{base}/{identificador}', token, {'fields': 'id'}, obtener)
    resultados.append(('OK', 'Token vivo: Meta lo acepta.') if datos else ('FALTA', f'Token: {error}. Hay que reconectar la cuenta.'))
    app_id, app_secreto = get_meta_app_credentials()
    app_token = f'{app_id}|{app_secreto}' if app_id and app_secreto else ''
    if app_token and datos:
        info, error = _get(f'{base}/debug_token', app_token, {'input_token': token}, obtener)
        scopes = set(((info or {}).get('data') or {}).get('scopes') or [])
        if not scopes:
            resultados.append(('?', f'Permisos: no se pudieron leer ({error or "Meta no devolvió permisos"}).'))
        for etiqueta, requeridos in PERMISOS[canal] if scopes else ():
            faltan = [p for p in requeridos if p not in scopes]
            resultados.append(('OK', f'{etiqueta}: permiso concedido.') if not faltan else ('FALTA', f'{etiqueta}: falta {", ".join(faltan)}.'))
    elif datos:
        resultados.append(('?', 'Permisos: faltan App ID y App Secret en las credenciales de Meta.'))
    verificado = bool(getattr(config, 'webhook_verificado_en', None))
    resultados.append(('OK', 'Webhook verificado por Meta.') if verificado else ('FALTA', 'El webhook no figura como verificado.'))
    if app_token:
        info, error = _get(f'{base}/{app_id}/subscriptions', app_token, None, obtener)
        if info is None:
            resultados.append(('?', f'Suscripción del webhook: no se pudo comprobar ({error}).'))
        else:
            campos = set()
            for suscripcion in info.get('data') or []:
                if suscripcion.get('object') == OBJETO_WEBHOOK[canal]:
                    campos |= {c.get('name') if isinstance(c, dict) else c for c in suscripcion.get('fields') or []}
            faltan = [c for c in CAMPOS_WEBHOOK[canal] if c not in campos]
            resultados.append(('OK', f'Webhook suscrito a: {", ".join(CAMPOS_WEBHOOK[canal])}.') if not faltan
                              else ('FALTA', f'Webhook sin suscribir a: {", ".join(faltan)}.'))
    return resultados


def construir(sesion, canal, usuario):
    """Regla sin guardar, con los textos de la prueba."""
    from whatsapp import asistente_reglas as asistente
    from whatsapp.models import ReglaComentario
    regla = ReglaComentario(
        sesion=sesion, canal=canal, nombre=NOMBRE_REGLA, keywords=PALABRAS, media_id='',
        respuesta_publica=RESPUESTA_PUBLICA, respuestas_publicas_extra=VARIANTES, mensaje_dm=MENSAJE_PRIVADO,
        activa=True, orden=asistente.ORDEN_TODAS,
    )
    regla.usuario_creacion = usuario
    return regla


def error_de_validacion(regla):
    from whatsapp import asistente_reglas as asistente
    from whatsapp.view_reglas_comentarios import _validar
    return asistente.validar(regla, [], frozenset()) or _validar(regla, [], frozenset())


def plan(usuario, solo=None):
    """[(sesion, canal, regla sin guardar, ya existe, error de validación)]. No escribe."""
    from whatsapp.models import ReglaComentario
    filas = []
    for sesion, canal in cuentas_del_usuario(usuario, solo):
        existe = ReglaComentario.objects.filter(sesion=sesion, canal=canal, nombre=NOMBRE_REGLA, status=True).exists()
        regla = construir(sesion, canal, usuario)
        filas.append((sesion, canal, regla, existe, error_de_validacion(regla)))
    return filas


def aplicar(usuario, solo=None, directorio=DIRECTORIO_RESPALDO):
    """Crea las reglas en una transacción y escribe el respaldo antes de confirmar. Devuelve (ruta, creadas, existentes)."""
    from django.db import transaction
    creadas, existentes = [], 0
    with transaction.atomic():
        for sesion, canal, regla, existe, error in plan(usuario, solo):
            if error:
                raise ValueError(f'La regla de la cuenta {sesion.pk} no pasa la validación: {error}')
            if existe:
                existentes += 1
                continue
            regla.save()
            creadas.append({'id': regla.pk, 'sesion_id': sesion.pk, 'canal': canal, 'nombre': regla.nombre})
        ruta = ''
        if creadas:
            os.makedirs(directorio, exist_ok=True)
            ruta = os.path.join(directorio, f'reglas_prueba_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')
            with open(ruta, 'w', encoding='utf-8') as archivo:
                json.dump({'fecha': datetime.now().isoformat(timespec='seconds'), 'usuario': usuario.username, 'reglas': creadas},
                          archivo, ensure_ascii=False, indent=1)
                archivo.flush()
                os.fsync(archivo.fileno())
    return ruta, len(creadas), existentes


def revertir(ruta):
    """Pausa y da de baja solo las reglas del respaldo que sigan teniendo ese nombre y esa cuenta. Devuelve (dadas de baja, total)."""
    from django.db import transaction
    from whatsapp.models import ReglaComentario
    with open(ruta, encoding='utf-8') as archivo:
        reglas = json.load(archivo)['reglas']
    bajas = 0
    with transaction.atomic():
        for r in reglas:
            bajas += ReglaComentario.objects.filter(pk=r['id'], sesion_id=r['sesion_id'], nombre=r['nombre'], status=True).update(
                activa=False, status=False)
    return bajas, len(reglas)


def mostrar_vista_previa(usuario, solo, salida=print, obtener=None):
    filas = plan(usuario, solo)
    salida(f'Usuario: {usuario.username}')
    if not filas:
        salida('No tiene cuentas activas de Instagram ni de Facebook.')
        return 0
    for sesion, canal, regla, existe, error in filas:
        salida(f'\n[{sesion.pk}] {RED_TEXTO[canal]} · {sesion.nombre or sesion.session_id}')
        for estado, texto in comprobar(sesion, canal, obtener):
            salida(f'    [{estado:<5}] {texto}')
        if error:
            salida(f'    La regla NO se crearía: {error}')
        elif existe:
            salida(f'    Ya existe la regla «{NOMBRE_REGLA}»: no se repite.')
        else:
            salida(f'    Crearía la regla «{regla.nombre}» (activa, todas las publicaciones, orden {regla.orden}):')
            salida(f'      palabras: {regla.keywords}')
            salida(f'      respuesta pública: {regla.respuesta_publica}')
            for variante in regla.respuestas_publicas_extra.split('\n'):
                salida(f'      variante: {variante}')
            salida(f'      mensaje privado: {regla.mensaje_dm}')
    return len(filas)


def main(argv):
    analizador = argparse.ArgumentParser(description='Reglas de respuesta automática de prueba.')
    analizador.add_argument('--usuario', default='')
    analizador.add_argument('--aplicar', action='store_true')
    analizador.add_argument('--cuenta', type=int, action='append', default=None)
    analizador.add_argument('--revertir', default='')
    analizador.add_argument('--directorio', default=DIRECTORIO_RESPALDO)
    args = analizador.parse_args(argv)
    preparar_django()
    if args.revertir:
        bajas, total = revertir(args.revertir)
        print(f'Revertido: {bajas} de {total} reglas pausadas y dadas de baja.')
        return 0
    if not args.usuario:
        print('Falta --usuario NOMBRE (o --revertir RESPALDO.json).')
        return 2
    from autenticacion.models import Usuario
    usuario = Usuario.objects.filter(username=args.usuario, status=True).first()
    if usuario is None:
        print(f'No existe el usuario «{args.usuario}».')
        return 2
    solo = set(args.cuenta) if args.cuenta else None
    if not args.aplicar:
        mostrar_vista_previa(usuario, solo)
        print('\nVista previa: no se escribió nada. Usa --aplicar para crear las reglas.')
        return 0
    ruta, creadas, existentes = aplicar(usuario, solo, args.directorio)
    print(f'Creadas: {creadas}. Ya existían: {existentes}.' + (f' Respaldo en {ruta}' if ruta else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
