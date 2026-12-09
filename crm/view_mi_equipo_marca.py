"""Mi marca y mis agentes de contenido: `/crm/mi-equipo-de-marca/` (Asistente IA › Mi marca y mis agentes).

Pestañas Marca (descripción, público, voz), Publicaciones, Video, Imágenes y Especialistas. El cliente no ve nada de la
IA de infraestructura: ni modelo, ni clave, ni proveedor, ni consumo (eso es del administrador). La marca es siempre la
del usuario que entra (`equipos_marca.marca_del_usuario`): no se recibe ningún id de marca, así no hay forma de pedir la
de otro. Guardan solo el dueño o un supervisor de sus cuentas (los asesores solo ven; un POST suyo responde 403). GET:
`pestana` (marca|publicaciones|video|imagenes|expertos). POST (`action`): guardar_marca, guardar_publicaciones,
guardar_video, guardar_imagenes, guardar_ajustes y entendido; todos con CSRF y de vuelta con un mensaje. Ver
.ai/docs/equipos_marca.md y propuestas/modelo_perfiles.md.
"""
import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render

from core.funciones import addData, log, secure_module

from . import equipos_marca as eq
from . import equipos_marca_identidad as identidad
from . import claves_defecto, ia_disponible
from . import equipos_marca_motor as motor
from .models import ExpertoMarca, MarcaEquipo

URL = '/crm/mi-equipo-de-marca/'
PESTANAS = ('marca', 'publicaciones', 'video', 'imagenes', 'expertos')
TONOS_SUGERIDOS = ('Cercano y profesional', 'Cercano', 'Formal', 'Divertido', 'Inspirador', 'Técnico')
ESTILOS_VIDEO = ('Dinámico', 'Cercano', 'Educativo', 'Inspirador', 'Humorístico')
ESTILOS_IMAGEN = ('Fotografía natural', 'Minimalista', 'Colorido', 'Elegante', 'Ilustración')
SIN_BASE = 'Todavía no hay un equipo disponible. Avisa al administrador de la plataforma.'
SIN_PERFIL = 'Tu marca aún no tiene perfil de empresa. Pide al dueño de la cuenta que lo complete.'
ACCIONES = {'guardar_marca': ('Marca guardada: todos tus agentes la usan.', 'su marca'),
            'guardar_publicaciones': ('Publicaciones guardadas.', 'cómo escribe sus publicaciones'),
            'guardar_video': ('Video guardado.', 'su guion de video'),
            'guardar_imagenes': ('Imágenes guardadas.', 'su estilo de imágenes'),
            'guardar_ajustes': ('Ajustes de tus agentes guardados.', 'los ajustes de sus agentes')}
SECCION_DE = {'guardar_publicaciones': 'publicaciones', 'guardar_video': 'video', 'guardar_imagenes': 'imagenes'}


def _volver(request):
    pestana = request.POST.get('pestana')
    return HttpResponseRedirect(f'{URL}?{urlencode({"pestana": pestana})}' if pestana in PESTANAS else URL)


@login_required
@secure_module
def mi_equipo_view(request):
    perfil, rol = eq.marca_del_usuario(request.user)
    if request.method == 'POST':
        return _post(request, perfil)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    marca_equipo, base = eq.equipo_de(perfil) if perfil is not None else (None, None)
    pestana = request.GET.get('pestana') if request.GET.get('pestana') in PESTANAS else 'marca'
    data = {'titulo': 'Mi marca y mis agentes de contenido',
            'descripcion': 'Cómo es tu marca y cómo trabajan tus agentes de contenido',
            'ruta': request.path, 'perfil': perfil, 'rol_marca': rol, 'base': base, 'pestana': pestana,
            'puede_ajustar': eq.puede_ajustar(request.user, perfil), 'sin_perfil': perfil is None,
            'tonos': TONOS_SUGERIDOS, 'detalles': ExpertoMarca.DETALLES, 'limite_extra': eq.LIMITE_EXTRA_MARCA,
            'estilos_video': ESTILOS_VIDEO, 'estilos_imagen': ESTILOS_IMAGEN, 'largos': eq.LARGOS,
            'duraciones': eq.DURACIONES, 'max_pedido': motor.MAX_PEDIDO,
            'ia_aviso': ia_disponible.texto(ia_disponible.estado(perfil.pk, claves_defecto.GENERAL),
                                            ia_disponible.es_admin(request.user, request)) if perfil is not None else ''}
    if base is not None:
        voz = marca_equipo or MarcaEquipo()
        redes = eq.preferencias_de(marca_equipo, 'publicaciones').get('redes') or {}
        data.update({
            'marca_equipo': marca_equipo, 'especialistas': eq.especialistas_de(base, marca_equipo), 'voz': voz,
            'base_nueva': bool(marca_equipo and base.version > marca_equipo.version_vista),
            'pub': eq.preferencias_de(marca_equipo, 'publicaciones'),
            'redes': [{'clave': c, 'nombre': n, 'largo': (redes.get(c) or {}).get('largo', ''),
                       'hashtags': (redes.get(c) or {}).get('hashtags', '')} for c, n in eq.REDES_TEXTO],
            'video': eq.preferencias_de(marca_equipo, 'video'), 'imagenes': eq.preferencias_de(marca_equipo, 'imagenes'),
        })
    if base is not None:
        colores = identidad.colores_de(perfil, marca_equipo)
        data.update({'puede_colores': identidad.puede_colores(request.user, perfil), 'colores': colores, 'logo_marca': identidad.logo_de(perfil),
                     'apoyo_filas': (colores['apoyo'] + [''] * identidad.MAX_APOYO)[:identidad.MAX_APOYO]})
    addData(request, data)
    return render(request, 'crm/equipos_marca/marca.html', data)


ETIQUETAS = {'texto_facebook': 'Texto para Facebook', 'texto_instagram': 'Texto para Instagram', 'hashtags': 'Hashtags',
             'llamada_a_la_accion': 'Llamada a la acción', 'resumen': 'Resumen', 'pilares': 'Pilares', 'piezas': 'Piezas',
             'supuestos': 'Supuestos', 'respuesta': 'Respuesta', 'accion': 'Qué hacer', 'motivo': 'Motivo', 'titulares': 'Títulos',
             'texto_principal': 'Texto principal', 'descripcion': 'Descripción', 'publico_sugerido': 'Público sugerido',
             'hallazgos': 'Hallazgos', 'recomendaciones': 'Recomendaciones', 'veredicto': 'Veredicto',
             'observaciones': 'Observaciones', 'texto_sugerido': 'Texto sugerido'}


def _texto(valor):
    if isinstance(valor, list):
        return '\n'.join(f'- {_texto(v)}' for v in valor)
    if isinstance(valor, dict):
        return '; '.join(f'{ETIQUETAS.get(k, str(k).replace("_", " ").capitalize())}: {_texto(v)}' for k, v in valor.items())
    return str(valor)


def legible(datos):
    """El resultado del motor como borrador para una persona: etiquetas en español y listas como texto, sin llaves ni nombres internos."""
    return [{'etiqueta': ETIQUETAS.get(k, str(k).replace('_', ' ').capitalize()), 'texto': _texto(v)} for k, v in datos.items()]


def _probar(request, perfil, marca_equipo, base):
    eq.exigir_ajustar(request.user, perfil)
    if base is None:
        raise eq.ErrorEquipo(SIN_BASE)
    especialista = next((e for e in eq.especialistas_de(base, marca_equipo) if e['rol'] == request.POST.get('experto')), None)
    if especialista is None:
        raise eq.ErrorEquipo('No se encontró ese agente.')
    if especialista['base'].tipo_modelo != 'texto':
        raise motor.ErrorMotor('Este agente todavía no se puede probar desde aquí.')
    motor.exigir_largo_pedido(request.POST.get('pedido'))
    motor.limite_de_pruebas(perfil)
    resultado = motor.pedir(especialista, base, motor.datos_de_marca(perfil, marca_equipo), request.POST.get('pedido'), perfil=perfil)
    log(f'Probó a {especialista["base"].nombre} en su equipo de contenido', request, 'change', obj=perfil.pk)
    return JsonResponse({'error': False, 'borrador': legible(resultado.datos)})


def _post(request, perfil):
    accion = request.POST.get('action')
    if accion == 'probar':
        try:
            if perfil is None:
                raise eq.ErrorEquipo(SIN_PERFIL)
            marca_equipo, base = eq.equipo_de(perfil)
            return _probar(request, perfil, marca_equipo, base)
        except eq.SinPermisoEquipo as ex:
            return JsonResponse({'error': True, 'message': str(ex)}, status=403)
        except (eq.ErrorEquipo, motor.ErrorMotor) as ex:
            return JsonResponse({'error': True, 'message': ia_disponible.mensaje(ex, request)})
    try:
        if perfil is None:
            raise eq.ErrorEquipo(SIN_PERFIL)
        _marca_equipo, base = eq.equipo_de(perfil)
        if accion == 'guardar_colores':
            aviso = identidad.guardar_colores(perfil, base, request)
            log('Guardó los colores y el logotipo de su marca', request, 'change', obj=perfil.pk)
            messages.success(request, 'Colores y logotipo guardados.')
            if aviso:
                messages.warning(request, aviso)
        elif accion in ACCIONES:
            if accion == 'guardar_marca':
                eq.guardar_marca(perfil, base, request.POST, request.user)
            elif accion == 'guardar_ajustes':
                eq.guardar_ajustes(perfil, base, request.POST, request.user)
            else:
                eq.guardar_preferencias(perfil, base, SECCION_DE[accion], request.POST, request.user)
            mensaje, que = ACCIONES[accion]
            log(f'Guardó {que} en el equipo de contenido', request, 'change', obj=perfil.pk)
            messages.success(request, mensaje)
        elif accion == 'entendido':
            eq.marcar_vista(perfil, request.user)
            messages.success(request, 'Listo. Tus ajustes se conservan con la base nueva.')
        else:
            raise eq.ErrorEquipo('Acción no válida.')
    except eq.SinPermisoEquipo as ex:
        return JsonResponse({'error': True, 'message': str(ex)}, status=403)
    except eq.ErrorEquipo as ex:
        messages.error(request, str(ex))
    return _volver(request)
