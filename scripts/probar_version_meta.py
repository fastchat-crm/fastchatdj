"""Prueba de SOLO LECTURA de una versión de Graph API contra las cuentas conectadas. No escribe nada en la base ni en Meta.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/probar_version_meta.py                       usa la versión configurada en el servidor
  python scripts/probar_version_meta.py --version v26.0       prueba otra versión sin cambiar la configuración
  python scripts/probar_version_meta.py --solo instagram      solo whatsapp, instagram o facebook
  python scripts/probar_version_meta.py --limite 5            máximo de cuentas por red

Por cada cuenta activa hace UN GET mínimo con su propio token (siempre por el encabezado Authorization, nunca en la URL):
  WhatsApp oficial  GET /{phone_number_id}?fields=id
  Instagram         GET /{ig_user_id}?fields=id
  Facebook (página) GET /{page_id}?fields=id
Imprime "OK" o el código de error de Meta con una causa corta en español. Nunca imprime tokens ni el texto crudo del error.
Termina con código 0 si todas respondieron OK y 1 si alguna falló. Ver meta/README.md.
"""
import argparse
import os
import re
import sys
import time

PAUSA_SEG = 0.3
TIMEOUT_SEG = 12
REDES = ('whatsapp', 'instagram', 'facebook')
CAUSAS = {
    190: 'Token inválido o vencido: reconectar la cuenta',
    10: 'Falta un permiso o la app no tiene acceso',
    200: 'Falta un permiso o la app no tiene acceso',
    100: 'Identificador o campo no válido en esta versión',
    4: 'Límite de solicitudes de Meta: reintentar en unos minutos',
    17: 'Límite de solicitudes de Meta: reintentar en unos minutos',
    613: 'Límite de solicitudes de Meta: reintentar en unos minutos',
    368: 'Cuenta o página restringida por Meta',
}
VERSION_VALIDA = re.compile(r'^v\d+\.\d+$')


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def cuentas(solo=None, limite=None):
    """[(red, nombre de la cuenta, id en Meta, token)] de las cuentas activas conectadas. Solo lee."""
    from whatsapp.models import ConfigInstagram, ConfigMessenger, ConfigMeta
    origenes = (
        ('whatsapp', ConfigMeta, 'phone_number_id', 'sesion__nombre'),
        ('instagram', ConfigInstagram, 'ig_user_id', 'sesion__nombre'),
        ('facebook', ConfigMessenger, 'page_id', 'sesion__nombre'),
    )
    filas = []
    for red, modelo, campo_id, campo_nombre in origenes:
        if solo and red != solo:
            continue
        consulta = (modelo.objects.filter(sesion__status=True, sesion__activo=True)
                    .exclude(**{campo_id: ''}).select_related('sesion').order_by('sesion_id'))
        for config in (consulta[:limite] if limite else consulta):
            token = getattr(config, 'access_token', '') or ''
            identificador = str(getattr(config, campo_id, '') or '')
            if token and identificador:
                filas.append((red, config.sesion.nombre or f'cuenta {config.sesion_id}', identificador, token))
    return filas


def probar(identificador, token, version, obtener=None):
    """GET mínimo. Devuelve (ok, texto corto). El token va solo en el encabezado."""
    if obtener is None:
        import requests
        obtener = requests.get
    url = f'https://graph.facebook.com/{version}/{identificador}'
    try:
        respuesta = obtener(url, params={'fields': 'id'}, headers={'Authorization': f'Bearer {token}'}, timeout=TIMEOUT_SEG)
    except Exception as ex:
        return False, f'sin respuesta ({type(ex).__name__})'
    try:
        datos = respuesta.json()
    except ValueError:
        return False, f'respuesta que no es JSON (HTTP {respuesta.status_code})'
    error = datos.get('error') if isinstance(datos, dict) else None
    if respuesta.status_code < 400 and not error and isinstance(datos, dict) and datos.get('id'):
        return True, 'OK'
    codigo = error.get('code') if isinstance(error, dict) else None
    sub = error.get('error_subcode') if isinstance(error, dict) else None
    causa = CAUSAS.get(codigo, 'Error de Meta')
    return False, f'código {codigo if codigo is not None else respuesta.status_code}' + (f'/{sub}' if sub else '') + f': {causa}'


def ejecutar(version, solo=None, limite=None, salida=print, obtener=None, pausa=PAUSA_SEG):
    """Prueba cada cuenta y devuelve (correctas, fallidas)."""
    filas = cuentas(solo, limite)
    salida(f'Versión de Graph API probada: {version}')
    if not filas:
        salida('No hay cuentas conectadas que probar.')
        return 0, 0
    correctas = fallidas = 0
    for indice, (red, nombre, identificador, token) in enumerate(filas):
        ok, texto = probar(identificador, token, version, obtener)
        correctas += ok
        fallidas += not ok
        salida(f'[{"OK" if ok else "ERROR"}] {red:<9} {nombre}: {texto}')
        if pausa and indice < len(filas) - 1:
            time.sleep(pausa)
    salida(f'Resultado: {correctas} OK, {fallidas} con error.')
    return correctas, fallidas


def main(argv):
    analizador = argparse.ArgumentParser(description='Prueba de solo lectura de una versión de Graph API.')
    analizador.add_argument('--version', default='')
    analizador.add_argument('--solo', choices=REDES, default=None)
    analizador.add_argument('--limite', type=int, default=None)
    args = analizador.parse_args(argv)
    if args.version and not VERSION_VALIDA.match(args.version):
        print('La versión debe verse como v26.0.')
        return 2
    preparar_django()
    from meta.urls import GRAPH_API_VERSION
    _correctas, fallidas = ejecutar(args.version or GRAPH_API_VERSION, args.solo, args.limite)
    return 1 if fallidas else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
