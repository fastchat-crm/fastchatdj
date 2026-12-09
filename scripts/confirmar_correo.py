"""Marca como confirmado el correo de una cuenta del registro simple (`Usuario.correo_pendiente` pasa a False), para
cuando el correo de la plataforma no sale y la persona no puede abrir su enlace. Por defecto solo muestra qué haría.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/confirmar_correo.py --id 2565                 muestra la cuenta, no escribe
  python scripts/confirmar_correo.py --correo ana@dominio.com  igual, buscando por correo (debe haber una sola)
  python scripts/confirmar_correo.py --id 2565 --aplicar       guarda un respaldo JSON y confirma
  python scripts/confirmar_correo.py --revertir RESPALDO       deja la cuenta del respaldo como estaba

Solo toca `correo_pendiente` de una cuenta activa que lo tenga en True. Nunca cambia la clave, los roles, el acceso al
panel ni el correo. Quien lo corre debe haber comprobado por otro medio que el correo es de esa persona. El respaldo va
a DIRECTORIO_RESPALDO. Ver .ai/docs/acceso_publico.md, «Registro simple».
"""
import json
import os
import sys
from datetime import datetime

DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/correo'


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def buscar(id_usuario=None, correo=None):
    from autenticacion.models import Usuario
    if id_usuario is not None:
        return Usuario.objects.filter(pk=id_usuario).first(), ''
    cuentas = list(Usuario.objects.filter(email__iexact=(correo or '').strip())[:2])
    if len(cuentas) > 1:
        return None, 'Hay más de una cuenta con ese correo: usa --id.'
    return (cuentas[0] if cuentas else None), ''


def describir(usuario):
    return (f'id {usuario.pk} · usuario {usuario.username} · correo {usuario.email} · activa {usuario.is_active} · '
            f'correo pendiente {usuario.correo_pendiente}')


def motivo_para_no_tocar(usuario):
    if usuario is None:
        return 'No encontré esa cuenta.'
    if not usuario.is_active:
        return 'La cuenta no está activa: se activa con su propio enlace, no con este script.'
    if not usuario.correo_pendiente:
        return 'Esa cuenta ya tiene el correo confirmado: no hay nada que hacer.'
    return ''


def confirmar(usuario, directorio=DIRECTORIO_RESPALDO):
    from autenticacion.models import Usuario
    os.makedirs(directorio, exist_ok=True)
    ruta = os.path.join(directorio, f'confirmar_correo_{usuario.pk}_{datetime.now():%Y%m%d_%H%M%S}.json')
    with open(ruta, 'w') as archivo:
        json.dump({'usuario': usuario.pk, 'correo': usuario.email, 'correo_pendiente': True}, archivo)
    os.chmod(ruta, 0o600)
    cambiadas = Usuario.objects.filter(pk=usuario.pk, is_active=True, correo_pendiente=True).update(
        correo_pendiente=False)
    return ruta, cambiadas


def revertir(ruta):
    from autenticacion.models import Usuario
    with open(ruta) as archivo:
        datos = json.load(archivo)
    pk = datos.get('usuario')
    if not isinstance(pk, int) or datos.get('correo_pendiente') is not True:
        raise SystemExit('El respaldo no tiene el formato esperado: no se cambió nada.')
    return Usuario.objects.filter(pk=pk, correo_pendiente=False).update(correo_pendiente=True)


def leer_argumentos(argv):
    opciones = {'id': None, 'correo': None, 'aplicar': '--aplicar' in argv, 'revertir': None}
    for nombre in ('--id', '--correo', '--revertir'):
        if nombre in argv:
            posicion = argv.index(nombre) + 1
            if posicion >= len(argv):
                raise SystemExit(f'Falta el valor de {nombre}.')
            opciones[nombre[2:]] = argv[posicion]
    if opciones['id'] is not None:
        if not (opciones['id'].isascii() and opciones['id'].isdigit()):
            raise SystemExit('--id debe ser un número.')
        opciones['id'] = int(opciones['id'])
    return opciones


def main(argv):
    opciones = leer_argumentos(argv)
    preparar_django()
    if opciones['revertir']:
        cambiadas = revertir(opciones['revertir'])
        print('Revertido.' if cambiadas else 'No había nada que revertir.')
        return 0
    if opciones['id'] is None and not opciones['correo']:
        print(__doc__)
        return 1
    usuario, error = buscar(opciones['id'], opciones['correo'])
    if error:
        print(error)
        return 1
    motivo = motivo_para_no_tocar(usuario)
    if motivo:
        print(motivo)
        return 1
    print('Cuenta:', describir(usuario))
    if not opciones['aplicar']:
        print('Vista previa: no se cambió nada. Para confirmar el correo: --aplicar')
        return 0
    ruta, cambiadas = confirmar(usuario)
    print('Correo confirmado.' if cambiadas else 'No se cambió nada (la cuenta cambió mientras tanto).')
    print('Respaldo:', ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
