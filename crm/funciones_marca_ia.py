"""«Cómo escribe la IA» y «Especialistas» dentro de Mi marca (`/crm/perfil_empresa/`). Antes vivían en la pantalla
aparte «Mi marca y mis agentes de contenido» (`/crm/mi-equipo-de-marca/`, hoy solo redirige aquí): pedido del dueño
2026-12-09, una sola Mi marca como PostIA. Mismas fuentes que lee el motor (`MarcaEquipo.preferencias` y
`AjusteExpertoMarca`), mismos guardados de `crm/equipos_marca.py`; aquí solo el armado de datos y la prueba de un
especialista. El cliente no ve modelo, clave, proveedor ni consumo.
"""
from django.http import JsonResponse

from core.funciones import log

from . import claves_defecto, ia_disponible
from . import equipos_marca as eq
from . import equipos_marca_motor as motor
from .models import ExpertoMarca, MarcaEquipo

ESTILOS_VIDEO = ('Dinámico', 'Cercano', 'Educativo', 'Inspirador', 'Humorístico')
ESTILOS_IMAGEN = ('Fotografía natural', 'Minimalista', 'Colorido', 'Elegante', 'Ilustración')
SIN_BASE = 'Todavía no hay un equipo disponible. Avisa al administrador de la plataforma.'
ACCIONES = {'guardar_publicaciones': ('Publicaciones guardadas.', 'cómo escribe sus publicaciones', 'publicaciones'),
            'guardar_video': ('Video guardado.', 'su guion de video', 'video'),
            'guardar_imagenes': ('Imágenes guardadas.', 'su estilo de imágenes', 'imagenes'),
            'guardar_ajustes': ('Ajustes de tus especialistas guardados.', 'los ajustes de sus especialistas', None),
            'entendido': ('Listo. Tus ajustes se conservan con la base nueva.', 'que vio la base nueva de sus especialistas', None)}
ETIQUETAS = {'texto_facebook': 'Texto para Facebook', 'texto_instagram': 'Texto para Instagram', 'hashtags': 'Hashtags',
             'llamada_a_la_accion': 'Llamada a la acción', 'resumen': 'Resumen', 'pilares': 'Pilares', 'piezas': 'Piezas',
             'supuestos': 'Supuestos', 'respuesta': 'Respuesta', 'accion': 'Qué hacer', 'motivo': 'Motivo', 'titulares': 'Títulos',
             'texto_principal': 'Texto principal', 'descripcion': 'Descripción', 'publico_sugerido': 'Público sugerido',
             'hallazgos': 'Hallazgos', 'recomendaciones': 'Recomendaciones', 'veredicto': 'Veredicto',
             'observaciones': 'Observaciones', 'texto_sugerido': 'Texto sugerido'}


def datos_pantalla(perfil, request):
    """Contexto de las pestañas «Cómo escribe la IA» y «Especialistas». Sin base publicada, `ia_base` es None y la
    pantalla lo explica."""
    marca_equipo, base = eq.equipo_de(perfil)
    datos = {'ia_base': base, 'detalles': ExpertoMarca.DETALLES, 'limite_extra': eq.LIMITE_EXTRA_MARCA,
             'estilos_video': ESTILOS_VIDEO, 'estilos_imagen': ESTILOS_IMAGEN, 'largos': eq.LARGOS,
             'duraciones': eq.DURACIONES, 'max_pedido': motor.MAX_PEDIDO,
             'ia_aviso': ia_disponible.texto(ia_disponible.estado(perfil.pk, claves_defecto.GENERAL),
                                             ia_disponible.es_admin(request.user, request))}
    if base is None:
        return datos
    redes = eq.preferencias_de(marca_equipo, 'publicaciones').get('redes') or {}
    datos.update({
        'especialistas': eq.especialistas_de(base, marca_equipo),
        'base_nueva': bool(marca_equipo and base.version > marca_equipo.version_vista),
        'pub': eq.preferencias_de(marca_equipo, 'publicaciones'),
        'redes': [{'clave': c, 'nombre': n, 'largo': (redes.get(c) or {}).get('largo', ''),
                   'hashtags': (redes.get(c) or {}).get('hashtags', '')} for c, n in eq.REDES_TEXTO],
        'video': eq.preferencias_de(marca_equipo, 'video'), 'imagenes': eq.preferencias_de(marca_equipo, 'imagenes'),
        'voz_ia': marca_equipo or MarcaEquipo(),
    })
    return datos


def guardar(accion, perfil, request):
    """Guarda una de las ACCIONES con los guardados de `equipos_marca`; devuelve el mensaje para la persona."""
    _marca_equipo, base = eq.equipo_de(perfil)
    if base is None:
        raise eq.ErrorEquipo(SIN_BASE)
    mensaje, que, seccion = ACCIONES[accion]
    if accion == 'guardar_ajustes':
        eq.guardar_ajustes(perfil, base, request.POST, request.user)
    elif accion == 'entendido':
        eq.marcar_vista(perfil, request.user)
    else:
        eq.guardar_preferencias(perfil, base, seccion, request.POST, request.user)
    log(f'Guardó {que} en Mi marca', request, 'change', obj=perfil.pk)
    return mensaje


def _texto(valor):
    if isinstance(valor, list):
        return '\n'.join(f'- {_texto(v)}' for v in valor)
    if isinstance(valor, dict):
        return '; '.join(f'{ETIQUETAS.get(k, str(k).replace("_", " ").capitalize())}: {_texto(v)}' for k, v in valor.items())
    return str(valor)


def legible(datos):
    """El resultado del motor como borrador para una persona: etiquetas en español y listas como texto."""
    return [{'etiqueta': ETIQUETAS.get(k, str(k).replace('_', ' ').capitalize()), 'texto': _texto(v)} for k, v in datos.items()]


def probar(request, perfil):
    """Un pedido corto a un especialista de texto: devuelve un borrador que solo se ve en pantalla, no crea nada."""
    try:
        eq.exigir_ajustar(request.user, perfil)
        marca_equipo, base = eq.equipo_de(perfil)
        if base is None:
            raise eq.ErrorEquipo(SIN_BASE)
        especialista = next((e for e in eq.especialistas_de(base, marca_equipo) if e['rol'] == request.POST.get('experto')), None)
        if especialista is None:
            raise eq.ErrorEquipo('No se encontró ese especialista.')
        if especialista['base'].tipo_modelo != 'texto':
            raise motor.ErrorMotor('Este especialista todavía no se puede probar desde aquí.')
        motor.exigir_largo_pedido(request.POST.get('pedido'))
        motor.limite_de_pruebas(perfil)
        resultado = motor.pedir(especialista, base, motor.datos_de_marca(perfil, marca_equipo), request.POST.get('pedido'),
                                perfil=perfil)
        log(f'Probó a {especialista["base"].nombre} desde Mi marca', request, 'change', obj=perfil.pk)
        return JsonResponse({'error': False, 'borrador': legible(resultado.datos)})
    except eq.SinPermisoEquipo as ex:
        return JsonResponse({'error': True, 'message': str(ex)}, status=403)
    except (eq.ErrorEquipo, motor.ErrorMotor) as ex:
        return JsonResponse({'error': True, 'message': ia_disponible.mensaje(ex, request)})
