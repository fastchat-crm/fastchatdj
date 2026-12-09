"""Crea el rol (grupo) "Cliente" con una lista blanca de pantallas revisada y le agrega los usuarios indicados. Por
defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv y /etc/fastchatdj.env cargado):
  python scripts/crear_grupo_cliente.py --usuario prueba                                  plan, no escribe
  python scripts/crear_grupo_cliente.py --usuario prueba --quitar-de-asesores             plan, no escribe
  python scripts/crear_grupo_cliente.py --usuario prueba [--quitar-de-asesores] --aplicar respalda a JSON y aplica
  python scripts/crear_grupo_cliente.py --revertir RESPALDO                               deja todo como estaba

Pantallas: solo las de PANTALLAS_SEGURAS_CLIENTE, la lista blanca que comprobó la revisión de seguridad (filtran los
datos por el equipo del usuario). Las redes de conversaciones, comentarios y publicaciones van con su llave integrada
(regla B1 de `whatsapp/bandeja.py`, lote integrar_permisos_red del 2026-12-08: `/conversaciones/<red>/<estado>/`,
`/comentarios/<red>/`, `/publicaciones/<red>/`), las mismas redes y estados que antes daban las URLs por red, que ya
no existen como módulo, más `/publicaciones/tiktok/`, que el rol Cliente ya tenía (lo agregó
`scripts/agregar_permiso_publicaciones_tiktok.py`): así el script no le quita ninguna red. Varias pantallas del menú Normal (automatización, agenda, perfil de empresa, flujos,
agentes, crear agente, horarios) todavía no filtran por cliente y quedan fuera hasta corregirlas. Cada URL tiene que
existir como `Modulo` activo y no puede ser administrativa (`perfiles.es_ruta_administrativa`); si no, se avisa y no se
aplica.

Qué toca, y nada más:
- `Group` "Cliente" y su `GroupModulo`: los crea si no existen; su lista de módulos queda exactamente en la lista
  blanca (si alguien le había puesto otra, se quita).
- Usuarios de `--usuario` (se puede repetir): se agregan al grupo. Se niega con un superusuario o un miembro del grupo
  Administrador. Avisa si el usuario está en Asesores; con `--quitar-de-asesores` lo saca de Asesores (y `--revertir`
  lo devuelve). No toca `is_staff` ni otros grupos.
No cambia los módulos de Asesores, Administrador ni de ningún otro grupo. El respaldo va a DIRECTORIO_RESPALDO (se crea
si no existe); se escribe antes de tocar nada y solo se marca aplicado si la transacción terminó. Si todo ya está como
debe, `--aplicar` avisa y no escribe nada (ni un respaldo nuevo). `--revertir` borra el grupo si lo creó el script (un
`GroupModulo` con status=False seguiría dando acceso: `secure_module` no mira ese estado); si no, le devuelve sus
módulos y su estado y saca a los usuarios que agregó. Solo toca filas del grupo "Cliente" del respaldo: un respaldo
manipulado no puede cambiar los permisos de otro grupo. Ver .ai/docs/perfiles.md §1, §3 y §8.
"""
import json
import os
import sys
from datetime import datetime

NOMBRE_GRUPO = 'Cliente'
GRUPO_ASESORES = 'Asesores'
DIRECTORIO_RESPALDO = '/home/fastchat/respaldos/menu'
PANTALLAS_SEGURAS_CLIENTE = (
    '/whatsapp/sesiones/', '/instagram/sesiones/', '/facebook/sesiones/', '/tiktok/sesiones/', '/youtube/sesiones/',
    '/linkedin/sesiones/',
    '/whatsapp/centro/', '/instagram/centro/', '/facebook/centro/', '/tiktok/centro/',
    '/conversaciones/',
    '/conversaciones/whatsapp/abiertas/', '/conversaciones/instagram/abiertas/', '/conversaciones/facebook/abiertas/',
    '/conversaciones/tiktok/abiertas/',
    '/conversaciones/whatsapp/cerradas/', '/conversaciones/instagram/cerradas/', '/conversaciones/facebook/cerradas/',
    '/conversaciones/tiktok/cerradas/',
    '/conversaciones/whatsapp/caducadas/',
    '/conversaciones/whatsapp/por-reconectar/', '/conversaciones/instagram/por-reconectar/',
    '/comentarios/', '/comentarios/instagram/', '/comentarios/facebook/', '/comentarios/tiktok/', '/comentarios/youtube/',
    '/comentarios/linkedin/',
    '/publicaciones/', '/publicaciones/planificador/', '/publicaciones/resultados/',
    '/publicaciones/instagram/', '/publicaciones/facebook/', '/publicaciones/tiktok/', '/publicaciones/youtube/',
    '/publicaciones/linkedin/',
    '/crm/constructor/',
)


def preparar_django():
    proyecto = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, proyecto)
    os.chdir(proyecto)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def es_administrador(usuario):
    from seguridad.perfiles import GRUPO_ADMINISTRACION
    return usuario.is_superuser or usuario.groups.filter(name=GRUPO_ADMINISTRACION).exists()


def plan(usuarios=(), quitar_de_asesores=False):
    """Estado actual y destino, sin escribir."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    from seguridad.models import GroupModulo, Modulo
    from seguridad.perfiles import es_ruta_administrativa, rutas_administrativas
    grupo = Group.objects.filter(name=NOMBRE_GRUPO).first()
    rol = GroupModulo.objects.filter(group=grupo).first() if grupo else None
    rutas = rutas_administrativas()
    modulos, faltan, administrativas = [], [], []
    for url in PANTALLAS_SEGURAS_CLIENTE:
        if es_ruta_administrativa(url, rutas):
            administrativas.append(url)
        modulo = Modulo.objects.filter(url=url, status=True).order_by('id').first()
        if modulo is None:
            faltan.append(url)
        else:
            modulos.append(modulo)
    encontrados = {u.username: u for u in get_user_model().objects.filter(username__in=list(usuarios))}
    return {
        'grupo': grupo, 'rol': rol, 'modulos': modulos, 'faltan': faltan, 'administrativas': administrativas,
        'usuarios': [(nombre, encontrados.get(nombre)) for nombre in dict.fromkeys(usuarios)],
        'quitar_de_asesores': quitar_de_asesores,
    }


def ids_destino(destino):
    return sorted({modulo.id for modulo in destino['modulos']})


def problemas(destino):
    """Motivos por los que no se aplica (lista vacía si se puede)."""
    motivos = []
    if destino['faltan']:
        motivos.append('no existen como módulo activo: ' + ', '.join(destino['faltan']))
    if destino['administrativas']:
        motivos.append('son administrativas: ' + ', '.join(destino['administrativas']))
    for nombre, usuario in destino['usuarios']:
        if usuario is None:
            motivos.append(f'no existe el usuario {nombre}')
        elif es_administrador(usuario):
            motivos.append(f'{nombre} es superusuario o del grupo Administrador')
    return motivos


def mostrar(destino):
    from seguridad.etapas import ORDEN, seccion_de_url
    grupo, rol = destino['grupo'], destino['rol']
    if grupo is None:
        print(f'Grupo: "{NOMBRE_GRUPO}" no existe; se crea con su fila de permisos.')
    else:
        actuales = sorted(rol.modulos.values_list('id', flat=True)) if rol else []
        print(f'Grupo: "{NOMBRE_GRUPO}" existe (id {grupo.id}); '
              + (f'tiene {len(actuales)} módulos.' if rol else 'sin fila de permisos: se crea.'))
        sobran = sorted(set(actuales) - set(ids_destino(destino)))
        if sobran:
            from seguridad.models import Modulo
            print('  Se le quitan: ' + ', '.join(Modulo.objects.filter(pk__in=sobran).values_list('url', flat=True)))
    print(f"\nPantallas de la lista blanca ({len(destino['modulos'])} de {len(PANTALLAS_SEGURAS_CLIENTE)}):")
    por_seccion = {}
    for modulo in destino['modulos']:
        por_seccion.setdefault(seccion_de_url(modulo.url) or 'Sin sección', []).append(modulo)
    for seccion in (*ORDEN, 'Sin sección'):
        if seccion not in por_seccion:
            continue
        print(f'  {seccion}:')
        for modulo in por_seccion[seccion]:
            print(f'    {modulo.url}  {modulo.nombre} (id {modulo.id})')
    for url in destino['faltan']:
        print(f'  FALTA: {url} no existe como módulo activo.')
    for url in destino['administrativas']:
        print(f'  ADMINISTRATIVA: {url} es una ruta administrativa.')
    print('\nUsuarios:')
    for nombre, usuario in destino['usuarios']:
        if usuario is None:
            print(f'  {nombre}: NO EXISTE.')
            continue
        grupos = sorted(usuario.groups.values_list('name', flat=True))
        estado = 'ya está en el grupo' if NOMBRE_GRUPO in grupos else 'se agrega al grupo'
        print(f"  {nombre} (id {usuario.id}): {estado}; grupos actuales: {', '.join(grupos) or 'ninguno'}; "
              f"superusuario: {'sí' if usuario.is_superuser else 'no'}; staff: {'sí' if usuario.is_staff else 'no'}.")
        if es_administrador(usuario):
            print('    RECHAZADO: es superusuario o del grupo Administrador.')
        if not usuario.is_staff:
            print('    AVISO: sin staff, no entra al panel aunque tenga el grupo.')
        if GRUPO_ASESORES in grupos:
            if destino['quitar_de_asesores']:
                print(f'    Se saca de {GRUPO_ASESORES} (--quitar-de-asesores).')
            else:
                print(f'    AVISO: sigue en {GRUPO_ASESORES}; su acceso es la suma de los dos grupos. '
                      'Use --quitar-de-asesores para sacarlo.')
    if not destino['usuarios']:
        print('  ninguno (use --usuario <username>)')
    motivos = problemas(destino)
    if motivos:
        print('\nNO SE PUEDE APLICAR: ' + '; '.join(motivos) + '.')


def ya_aplicado(destino):
    if destino['grupo'] is None or destino['rol'] is None or not destino['rol'].status:
        return False
    if sorted(destino['rol'].modulos.values_list('id', flat=True)) != ids_destino(destino):
        return False
    for _nombre, usuario in destino['usuarios']:
        if not usuario.groups.filter(pk=destino['grupo'].pk).exists():
            return False
        if destino['quitar_de_asesores'] and usuario.groups.filter(name=GRUPO_ASESORES).exists():
            return False
    return True


def _escribir(ruta, respaldo):
    with open(ruta, 'w', encoding='utf-8') as archivo:
        json.dump(respaldo, archivo, ensure_ascii=False, indent=1)


def ruta_respaldo(directorio=None):
    directorio = directorio or DIRECTORIO_RESPALDO
    os.makedirs(directorio, exist_ok=True)
    return os.path.join(directorio, f'grupo_cliente_respaldo_{datetime.now():%Y%m%d_%H%M%S_%f}.json')


def aplicar(destino, directorio=None):
    """Respalda a JSON y aplica en una transacción. Devuelve la ruta del respaldo, o None si ya estaba aplicado."""
    from django.contrib.auth.models import Group
    from django.db import transaction
    from seguridad.models import GroupModulo
    motivos = problemas(destino)
    if motivos:
        raise SystemExit('No se aplicó: ' + '; '.join(motivos) + '.')
    if ya_aplicado(destino):
        return None
    grupo, rol = destino['grupo'], destino['rol']
    asesores = Group.objects.filter(name=GRUPO_ASESORES).first()
    respaldo = {
        'fecha': datetime.now().isoformat(timespec='seconds'),
        'grupo_creado': None,
        'grupo_id': grupo.id if grupo else None,
        'rol_creado': None,
        'rol_anterior': ({'id': rol.id, 'status': rol.status, 'modulos': sorted(rol.modulos.values_list('id', flat=True))}
                         if rol else None),
        'usuarios_agregados': [],
        'asesores_id': asesores.id if asesores else None,
        'usuarios_quitados_de_asesores': [],
        'aplicado': False,
    }
    ruta = ruta_respaldo(directorio)
    _escribir(ruta, respaldo)
    with transaction.atomic():
        if grupo is None:
            grupo = Group.objects.create(name=NOMBRE_GRUPO)
            respaldo['grupo_creado'] = respaldo['grupo_id'] = grupo.id
        rol, creado = GroupModulo.objects.get_or_create(group=grupo)
        respaldo['rol_creado'] = rol.id if creado else None
        if not rol.status:
            rol.status = True
            rol.save()
        rol.modulos.set(ids_destino(destino))
        for _nombre, usuario in destino['usuarios']:
            if not usuario.groups.filter(pk=grupo.pk).exists():
                usuario.groups.add(grupo)
                respaldo['usuarios_agregados'].append(usuario.id)
            if destino['quitar_de_asesores'] and asesores and usuario.groups.filter(pk=asesores.pk).exists():
                usuario.groups.remove(asesores)
                respaldo['usuarios_quitados_de_asesores'].append(usuario.id)
    respaldo['aplicado'] = True
    _escribir(ruta, respaldo)
    return ruta


def revertir(ruta):
    """Deja el grupo y los usuarios como estaban antes de `aplicar` según el respaldo. Solo toca filas del grupo
    "Cliente" del respaldo y el grupo Asesores."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    from django.db import transaction
    from seguridad.models import GroupModulo
    with open(ruta, encoding='utf-8') as archivo:
        respaldo = json.load(archivo)
    if not respaldo.get('aplicado'):
        print('Ese respaldo no llegó a aplicarse: no hay nada que revertir.')
        return False
    Usuario = get_user_model()
    with transaction.atomic():
        grupo = Group.objects.filter(pk=respaldo.get('grupo_id'), name=NOMBRE_GRUPO).first()
        if grupo is None:
            print(f'El grupo "{NOMBRE_GRUPO}" (id {respaldo.get("grupo_id")}) no existe: no hay nada que revertir.')
            return False
        anterior = respaldo.get('rol_anterior')
        rol_previo = None
        if not respaldo.get('grupo_creado') and not respaldo.get('rol_creado'):
            rol_previo = GroupModulo.objects.filter(pk=(anterior or {}).get('id'), group=grupo).first()
            if rol_previo is None:
                raise SystemExit('No se revirtió: el respaldo no corresponde a la fila de permisos del grupo '
                                 f'"{NOMBRE_GRUPO}". No se cambió nada.')
        asesores = Group.objects.filter(pk=respaldo.get('asesores_id'), name=GRUPO_ASESORES).first()
        if asesores:
            for usuario in Usuario.objects.filter(pk__in=respaldo.get('usuarios_quitados_de_asesores') or []):
                usuario.groups.add(asesores)
        if respaldo.get('grupo_creado'):
            GroupModulo.objects.filter(group=grupo).delete()
            grupo.delete()
            return True
        for usuario in Usuario.objects.filter(pk__in=respaldo.get('usuarios_agregados') or []):
            usuario.groups.remove(grupo)
        if respaldo.get('rol_creado'):
            GroupModulo.objects.filter(pk=respaldo['rol_creado'], group=grupo).delete()
        else:
            rol_previo.modulos.set(anterior['modulos'])
            if rol_previo.status != anterior['status']:
                rol_previo.status = anterior['status']
                rol_previo.save()
    return True


def _valores(argumentos, opcion):
    return [argumentos[i + 1] for i, valor in enumerate(argumentos[:-1]) if valor == opcion]


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    preparar_django()
    if '--revertir' in argumentos:
        posicion = argumentos.index('--revertir') + 1
        if posicion >= len(argumentos):
            print('Falta la ruta del respaldo: --revertir RESPALDO')
            return 2
        ruta = argumentos[posicion]
        if revertir(ruta):
            print(f'REVERTIDO desde {ruta}.')
        return 0
    if argumentos and argumentos[-1] == '--usuario':
        print('Falta el nombre de usuario: --usuario <username>')
        return 2
    destino = plan(_valores(argumentos, '--usuario'), '--quitar-de-asesores' in argumentos)
    mostrar(destino)
    if '--aplicar' not in argumentos:
        print('\nModo vista previa: no se escribió nada. Para aplicar: --aplicar')
        return 0
    ruta = aplicar(destino)
    if ruta is None:
        print(f'\nNada que hacer: el grupo "{NOMBRE_GRUPO}" ya tiene esas pantallas y esos usuarios. No se escribió nada.')
        return 0
    print(f'\nAPLICADO. Respaldo: {ruta}')
    print('Revertir: python scripts/crear_grupo_cliente.py --revertir ' + ruta)
    return 0


if __name__ == '__main__':
    sys.exit(main())
