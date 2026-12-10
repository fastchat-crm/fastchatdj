"""Colores y logotipo de la marca dentro de "Mi marca y mis agentes de contenido".

Una sola fuente de verdad: el color principal y el secundario son los del tema de la organización (`PerfilNegocioIA.tema`
del dueño, el mismo de Perfil de empresa › Colores; ver `crm/tema_resolucion.py` y `.ai/docs/tema_organizacion.md`), y el
logotipo es el `Empresa.logo` del dueño (el de la bienvenida). Aquí solo se suman hasta 3 colores de apoyo, que van en
`MarcaEquipo.preferencias['colores']`. Los guarda solo el dueño de la organización (o un superusuario), la misma regla de Perfil de empresa; un supervisor y un asesor los ven. Ver
.ai/docs/equipos_marca.md § Colores y logotipo.
"""
from core import tema_organizacion as colores
from core import tema_plantilla as plantilla
from crm import equipos_marca as eq
from crm import tema_resolucion as tema

MAX_APOYO = 3
TEXTO_SOLO_DUENO = 'Solo el dueño de la marca puede cambiar los colores y el logotipo.'
AVISO_CONTRASTE = ('El color principal con texto blanco tiene poco contraste ({razon}): los botones y los textos sobre ese '
                   'color pueden costar leer. Prueba uno más oscuro.')


def _apoyo_valido(valores):
    salida = []
    for valor in valores or []:
        color = colores.normalizar_hex(valor)
        if color and color not in salida:
            salida.append(color)
    return salida[:MAX_APOYO]


def colores_de(perfil, marca_equipo):
    """{'primario', 'secundario', 'apoyo', 'propio'}: los del tema de la organización (o los que hereda) y los de apoyo."""
    guardado = tema._leer_guardado(perfil.usuario_id)
    primario, secundario = guardado or tema._base_de_organizacion()
    guardados = eq.preferencias_de(marca_equipo, 'colores').get('apoyo')
    apoyo = _apoyo_valido(guardados if isinstance(guardados, list) else [])
    return {'primario': primario, 'secundario': secundario, 'propio': bool(guardado), 'apoyo': apoyo,
            'principales': [primario, secundario, *apoyo]}


def lista_para_motor(perfil, marca_equipo):
    """Colores de la marca como lista de #rrggbb ya validados (para las instrucciones de la Directora de arte)."""
    return colores_de(perfil, marca_equipo)['principales']


def logo_de(perfil):
    """El archivo del logotipo de la marca (el `Empresa.logo` del dueño) o None."""
    from seguridad.models import Empresa
    empresa = Empresa.objects.filter(responsables=perfil.usuario_id, status=True).order_by('pk').first()
    return empresa.logo if empresa is not None and empresa.logo else None


def puede_colores(usuario, perfil):
    return perfil is not None and tema._puede_editar(usuario, perfil.usuario_id)


def _color(post, campo, nombre):
    valor = colores.normalizar_hex((post.get(campo) or '').strip())
    if valor is None:
        raise eq.ErrorEquipo(f'{nombre}: usa un color con el formato #RRGGBB.')
    return valor


def guardar_colores(perfil, base, request, logo=None):
    """Guarda principal y secundario en el tema de la organización, los de apoyo en la marca y, si llega, el logotipo.
    `logo` reemplaza al archivo del formulario (Mi marca lo pasa ya sin fondo, `crm/funciones_marca.py`).
    Devuelve el aviso de contraste ('' si el principal se lee bien con texto blanco)."""
    from django.db import transaction
    from seguridad.models import Empresa
    from seguridad.view_bienvenida import _logo_invalido
    post = request.POST
    if not tema._puede_editar(request.user, perfil.usuario_id):
        raise eq.SinPermisoEquipo(TEXTO_SOLO_DUENO)
    if base is None:
        raise eq.ErrorEquipo('Todavía no hay una base de equipo publicada. Avisa al administrador de la plataforma.')
    principal = _color(post, 'color_principal', 'Color principal')
    secundario = _color(post, 'color_secundario', 'Color secundario')
    apoyo = []
    for n in range(MAX_APOYO):
        texto = (post.get(f'color_apoyo_{n}') or '').strip()
        if texto:
            apoyo.append(_color(post, f'color_apoyo_{n}', f'Color de apoyo {n + 1}'))
    archivo = logo if logo is not None else request.FILES.get('logo')
    if archivo:
        error = _logo_invalido(archivo)
        if error:
            raise eq.ErrorEquipo(error)
    with transaction.atomic():
        derivado = plantilla.derivar(principal, secundario)
        if (derivado['primario'], derivado['secundario']) == tema._base_de_organizacion():
            tema._borrar_guardado(perfil.usuario_id, request)
        else:
            tema._escribir_guardado(perfil.usuario_id, derivado['primario'], derivado['secundario'], request)
        tema._invalidar_al_confirmar(perfil.usuario_id)
        marca_equipo = eq.marca_equipo_para_guardar(perfil, base)
        preferencias = dict(marca_equipo.preferencias) if isinstance(marca_equipo.preferencias, dict) else {}
        preferencias['colores'] = {'apoyo': _apoyo_valido(apoyo)}
        marca_equipo.preferencias = preferencias
        marca_equipo.save(usuario_id=request.user.id)
        if archivo:
            empresa = Empresa.objects.filter(responsables=perfil.usuario_id, status=True).order_by('pk').first()
            if empresa is None:
                empresa = Empresa(nombre=(perfil.nombre_empresa or perfil.usuario.get_full_name() or perfil.usuario.username)[:100])
                empresa.save()
                empresa.responsables.add(perfil.usuario)
            empresa.logo = archivo
            empresa.save()
    razon = colores.contraste(principal, colores.BLANCO)
    return '' if razon >= colores.AA_TEXTO else AVISO_CONTRASTE.format(razon=colores.ratio_texto(razon))
