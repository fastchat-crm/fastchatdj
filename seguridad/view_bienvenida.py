"""Pantallas de la bienvenida del primer ingreso (seguridad/bienvenida.py dice quién la ve y qué pasos).

GET /bienvenida/<paso>/ muestra el paso y POST lo guarda y pasa al siguiente; el último marca la
bienvenida como vista y lleva a /bienvenida/listo/. POST /bienvenida/saltar/ la marca vista y vuelve
al inicio. /bienvenida/invitacion/<uid>/<token>/ es donde una persona invitada crea su clave.
"""
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import password_validation
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.funciones import addData
from public.registro_seguro import PARA_INVITAR, aviso_confirmar, correo_sin_confirmar
from seguridad.bienvenida import (
    CLAVE_INVITADOS, CLAVE_VOLVER, LISTO, URL_AGENTE_IA, URL_BANDEJA, URL_FLUJOS, URL_PANEL, URL_SALTAR,
    en_lista, marcar_vista, pasos_disponibles, pasos_para_plantilla, siguiente, tarjetas_de_redes, url_paso,
)
from seguridad.funciones_inicio import urls_permitidas
from seguridad.invitaciones import (
    CREADA, LIMITE_POR_HORA, MAXIMO_POR_ENVIO, enviar, invitar, pedidas, reservar_cupo, usuario_de_invitacion,
)
from seguridad.redes import puede_abrir

logger = logging.getLogger(__name__)

PLANTILLA = 'seguridad/bienvenida/pagina.html'
LOGO_MAXIMO = 2 * 1024 * 1024
LOGO_EXTENSIONES = ('.png', '.jpg', '.jpeg')
TEXTO_ROL = {
    'asesor': 'Atiende las conversaciones que le asignan.',
    'supervisor': 'Ve todas las conversaciones de sus cuentas y reparte el trabajo.',
}
ASISTENTES = (
    {'url': URL_AGENTE_IA, 'icono': 'fa fa-robot', 'titulo': 'Agente de IA',
     'texto': 'Responde al instante con la voz de tu marca y pasa la conversación a tu equipo cuando hace falta.',
     'puntos': ('Responde a cualquier hora', 'Aprende de tu marca y tus productos',
                'Pasa a una persona cuando hace falta'),
     'boton': 'Crear mi agente'},
    {'url': URL_FLUJOS, 'icono': 'fa fa-diagram-project', 'titulo': 'Flujo de mensajes',
     'texto': 'Menús y respuestas guiadas para las preguntas de siempre, sin IA.',
     'puntos': ('Menús con opciones', 'Respuestas que tú escribes', 'Pasa a tu equipo cuando lo piden'),
     'boton': 'Crear un flujo'},
)
PAGINAS = {
    'redes': {'titulo_paso': 'Elige tus redes', 'texto_siguiente': 'Continuar',
              'subtitulo_paso': 'Conecta las redes donde está tu público: cada una suma su bandeja, sus comentarios '
                                'y sus publicaciones.'},
    'marca': {'titulo_paso': 'Tu marca', 'texto_siguiente': 'Guardar y continuar',
              'subtitulo_paso': 'Con tu nombre, tu logo y tus colores, el panel y la IA hablan como tu marca.'},
    'equipo': {'titulo_paso': 'Tu equipo', 'texto_siguiente': 'Invitar y continuar',
               'subtitulo_paso': 'Invita a quienes atenderán contigo. Puedes sumar más personas cuando quieras.'},
    'asistente': {'titulo_paso': 'Tu asistente', 'texto_siguiente': 'Continuar', 'opcional': True,
                  'subtitulo_paso': 'Opcional: deja que un agente de IA o un flujo responda mientras tu equipo '
                                    'descansa.'},
    LISTO: {'titulo_paso': '¡Listo!', 'final': True,
            'subtitulo_paso': 'Tu espacio está preparado para recibir, responder y difundir.'},
}


def _primer_nombre(usuario):
    nombre = (usuario.first_name or '').split()
    return nombre[0].capitalize() if nombre else ''


def _empresa(usuario):
    from seguridad.models import Empresa
    return Empresa.objects.filter(responsables=usuario, status=True).order_by('pk').first()


def _perfil(usuario):
    from crm.models import PerfilNegocioIA
    return PerfilNegocioIA.objects.filter(usuario=usuario).first()


def _marca(usuario):
    from core.tema_plantilla import PALETAS, paleta_de
    from crm.tema_resolucion import colores_efectivos

    perfil, empresa = _perfil(usuario), _empresa(usuario)
    colores = colores_efectivos(usuario)
    return {'nombre': (perfil.nombre_empresa if perfil else '') or '',
            'descripcion': (perfil.descripcion_empresa if perfil else '') or '',
            'paleta': paleta_de(*colores) if colores else PALETAS[0]['id'],
            'logo': empresa.logo if empresa and empresa.logo else None}


def _redes(request, data):
    from seguridad.etapas import redes_visibles
    from seguridad.models import Configuracion
    from whatsapp.view_sesiones import _redes_para_conectar, canales_activos

    datos = {'canales_activos': canales_activos(Configuracion.get_instancia()),
             'modulos_permitidos_id': data.get('modulos_permitidos_id')}
    return tarjetas_de_redes(_redes_para_conectar(request, datos), redes_visibles(request.user))


def _roles():
    from whatsapp.models import ROLES_SESION
    return [{'clave': clave, 'nombre': str(nombre), 'texto': TEXTO_ROL.get(clave, '')} for clave, nombre in ROLES_SESION]


def _asistentes(usuario, permitidas):
    return [opcion for opcion in ASISTENTES if usuario.is_superuser or puede_abrir(permitidas, opcion['url'])]


def _resumen(request, disponibles):
    from seguridad.etapas import redes_visibles
    from seguridad.redes import REDES

    salida = []
    if 'redes' in disponibles:
        visibles = redes_visibles(request.user)
        nombres = []
        for red in REDES:
            nombre = 'WhatsApp' if red['red'] == 'whatsapp' else red['nombre']
            if red['red'] in visibles and nombre not in nombres:
                nombres.append(nombre)
        salida.append({'hecho': True, 'texto': f'Conectaste {en_lista(nombres)}'} if nombres else
                      {'hecho': False, 'texto': 'Tus redes: las conectas cuando quieras desde el inicio'})
    if 'marca' in disponibles:
        perfil = _perfil(request.user)
        nombre = (perfil.nombre_empresa if perfil else '') or ''
        salida.append({'hecho': True, 'texto': f'Tu marca: {nombre}'} if nombre else
                      {'hecho': False, 'texto': 'Tu marca: la completas en Perfil de empresa'})
    if 'equipo' in disponibles:
        invitadas = request.session.get(CLAVE_INVITADOS, 0)
        salida.append({'hecho': True, 'texto': f'Invitaste a {invitadas} persona{"s" if invitadas != 1 else ""}'}
                      if invitadas else {'hecho': False, 'texto': 'Tu equipo: lo invitas cuando quieras'})
    if 'asistente' in disponibles:
        salida.append({'hecho': False, 'texto': 'Tu asistente: lo creas cuando quieras desde la guía del inicio'})
    return salida


def _contexto(request, data, disponibles, paso, permitidas):
    posicion = disponibles.index(paso) if paso in disponibles else len(disponibles)
    nombre = _primer_nombre(request.user)
    data.update(PAGINAS[paso])
    if paso == 'redes' and nombre:
        data['subtitulo_paso'] = f"Hola, {nombre}. {data['subtitulo_paso']}"
    if paso == LISTO and nombre:
        data['titulo_paso'] = f'¡Listo, {nombre}!'
    if paso in disponibles and posicion == len(disponibles) - 1:
        data['texto_siguiente'] = 'Terminar'
    data.update({
        'pasos': pasos_para_plantilla(disponibles, paso), 'paso_numero': posicion + 1, 'paso': paso,
        'plantilla_paso': f'seguridad/bienvenida/_{paso}.html', 'url_paso': url_paso(paso),
        'url_atras': url_paso(disponibles[posicion - 1]) if 0 < posicion < len(disponibles) else '',
        'url_saltar': URL_SALTAR, 'url_panel': URL_PANEL, 'url_bandeja': URL_BANDEJA,
    })
    if paso == 'redes':
        data['redes'] = _redes(request, data)
    elif paso == 'marca':
        from core.tema_plantilla import PALETAS
        data.update({'marca': _marca(request.user), 'paletas': PALETAS})
    elif paso == 'equipo':
        data.update({'roles': _roles(), 'maximo_invitaciones': MAXIMO_POR_ENVIO})
    elif paso == 'asistente':
        data['asistentes'] = _asistentes(request.user, permitidas)
    elif paso == LISTO:
        data['resumen'] = _resumen(request, disponibles)
    return data


def _logo_invalido(archivo):
    if not archivo.name.lower().endswith(LOGO_EXTENSIONES):
        return 'El logo tiene que ser PNG o JPG.'
    if archivo.size > LOGO_MAXIMO:
        return 'El logo pesa más de 2 MB.'
    try:
        from PIL import Image
        Image.open(archivo).verify()
    except ImportError:
        pass
    except Exception:
        return 'No pudimos leer esa imagen. Prueba con otro archivo PNG o JPG.'
    finally:
        archivo.seek(0)
    return ''


def _guardar_marca(request):
    from core.tema_plantilla import PALETAS
    from crm.models import PerfilNegocioIA
    from crm.tema_resolucion import guardar_tema
    from seguridad.models import Empresa

    archivo = request.FILES.get('logo')
    error = _logo_invalido(archivo) if archivo else ''
    if error:
        messages.error(request, error)
        return False
    nombre = (request.POST.get('nombre_empresa') or '').strip()[:200]
    perfil, _creado = PerfilNegocioIA.objects.get_or_create(usuario=request.user)
    perfil.nombre_empresa = nombre
    perfil.descripcion_empresa = (request.POST.get('descripcion_empresa') or '').strip()[:2000]
    perfil.save(update_fields=['nombre_empresa', 'descripcion_empresa'])
    paleta = next((p for p in PALETAS if p['id'] == request.POST.get('paleta')), None)
    if paleta:
        guardar_tema(request, paleta['primario'], paleta['secundario'])
    if archivo:
        empresa = _empresa(request.user)
        if empresa is None:
            empresa = Empresa(nombre=(nombre or request.user.get_full_name() or request.user.username)[:100])
            empresa.save()
            empresa.responsables.add(request.user)
        empresa.logo = archivo
        empresa.save()
    return True


def _guardar_equipo(request):
    from whatsapp.models import ROLES_SESION

    perfil = _perfil(request.user)
    marca = (perfil.nombre_empresa if perfil else '') or getattr(settings, 'NOMBRE_SISTEMA', '') or 'MensajerIA'
    pedido = pedidas(request.POST.getlist('correo'), request.POST.getlist('rol'), dict(ROLES_SESION))
    if pedido and correo_sin_confirmar(request.user):
        messages.error(request, aviso_confirmar(PARA_INVITAR))
        return False
    lista = pedido[:reservar_cupo(request.user.pk, len(pedido))]
    if len(lista) < len(pedido):
        messages.warning(request, f'Puedes invitar hasta {LIMITE_POR_HORA} personas por hora: las que faltan, '
                                  'invítalas más tarde.')
    for correo, rol in lista:
        estado, usuario = invitar(request.user, correo, rol)
        if estado == CREADA:
            enviar(usuario, request.user, marca)
    if lista:
        request.session[CLAVE_INVITADOS] = request.session.get(CLAVE_INVITADOS, 0) + len(lista)
        messages.success(request, 'Enviamos las invitaciones. Si un correo ya tenía cuenta, no le llega nada: '
                                  'súmalo desde Sesiones › Equipo.')
    return True


@login_required
def bienvenida_view(request, paso=''):
    data = {'titulo': 'Bienvenida'}
    addData(request, data)
    permitidas = urls_permitidas(data.get('modulos_permitidos_id'))
    disponibles = pasos_disponibles(request.user, permitidas)
    if not disponibles:
        return redirect(URL_PANEL)
    if not paso:
        return redirect(url_paso(disponibles[0]))
    if paso != LISTO and paso not in disponibles:
        raise Http404
    if request.method == 'POST' and paso != LISTO:
        if paso == 'marca' and not _guardar_marca(request):
            return redirect(url_paso(paso))
        if paso == 'equipo' and not _guardar_equipo(request):
            return redirect(url_paso(paso))
        destino = siguiente(disponibles, paso)
        if destino == LISTO:
            marcar_vista(request.user)
        return redirect(url_paso(destino))
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])
    request.session.pop(CLAVE_VOLVER, None)
    return render(request, PLANTILLA, _contexto(request, data, disponibles, paso, permitidas))


@login_required
@require_POST
def saltar_view(request):
    marcar_vista(request.user)
    request.session.pop(CLAVE_VOLVER, None)
    return redirect(URL_PANEL)


def aceptar_invitacion_view(request, uidb64, token):
    usuario = usuario_de_invitacion(uidb64, token)
    data = {'titulo': 'Únete a tu equipo', 'token_valido': bool(usuario), 'usuario_invitado': usuario.username if usuario else ''}
    addData(request, data)
    if usuario and request.method == 'POST':
        clave = request.POST.get('password1') or ''
        if clave != (request.POST.get('password2') or ''):
            messages.error(request, 'Las contraseñas no coinciden.')
            return render(request, 'seguridad/bienvenida/aceptar_invitacion.html', data)
        try:
            password_validation.validate_password(clave, usuario)
        except ValidationError as error:
            messages.error(request, ' '.join(error.messages))
            return render(request, 'seguridad/bienvenida/aceptar_invitacion.html', data)
        usuario.set_password(clave)
        usuario.save()
        messages.success(request, 'Tu contraseña quedó lista. Ya puedes iniciar sesión.')
        return redirect(settings.LOGIN_URL)
    return render(request, 'seguridad/bienvenida/aceptar_invitacion.html', data)
