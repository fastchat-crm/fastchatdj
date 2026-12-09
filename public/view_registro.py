import logging
import re
import sys
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.hashers import make_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods, require_POST

from area_geografica.models import Pais
from autenticacion.models import PerfilAdministrativo, PerfilPersona, Usuario
from core.funciones import addData, get_decrypt, get_client_ip
from public import registro_seguro as rs
from seguridad.models import Empresa
from seguridad.perfiles import INICIO, destino_seguro

logger = logging.getLogger(__name__)

MENSAJE_ERROR = 'No pudimos crear tu cuenta. Inténtalo de nuevo en unos minutos.'
MENSAJE_RECARGA = 'Recarga la página e inténtalo de nuevo.'
AVISO_REENVIO = ('Si hay una cuenta esperando confirmación con ese correo, te enviamos un enlace nuevo. '
                 'Revisa también la carpeta de spam.')
CUENTA_EXISTENTE = ('Ya hay una cuenta con ese correo. Inicia sesión con él o recupera tu contraseña desde '
                    '«¿Olvidaste tu contraseña?».')
TOPE_GLOBAL = 'Hoy ya abrimos todas las cuentas nuevas que podemos. Inténtalo mañana.'
SOLO_DIGITOS = re.compile(r'^\d+$')
PREFIJO = re.compile(r'^\d{1,5}$')
LARGO_MAXIMO_CORREO = Usuario._meta.get_field('username').max_length


class ErrorCampo(ValueError):
    def __init__(self, mensaje, campo=''):
        super().__init__(mensaje)
        self.campo = campo


def _respuesta(datos):
    return HttpResponse(JsonResponse(datos).content)


def _limpio(request, campo, maximo):
    return (request.POST.get(campo) or '').strip()[:maximo + 1]


def prefijos_disponibles():
    """[(prefijo, país)] de los países activos con código de teléfono, para el selector del registro."""
    vistos, lista = set(), []
    for nombre, codigo in Pais.objects.filter(status=True).order_by('nombre').values_list('nombre', 'codigotelefono'):
        prefijo = re.sub(r'\D', '', codigo or '')
        if prefijo and len(prefijo) <= 5 and (prefijo, nombre) not in vistos:
            vistos.add((prefijo, nombre))
            lista.append((prefijo, nombre.title()))
    return lista


def separar_nombre(texto):
    """'Nombre y apellido' en un solo campo: la primera mitad de las palabras va a first_name y el resto a
    last_name (1 → nombre solo; 2 → 1 y 1; 3 → 1 y 2; 4 → 2 y 2)."""
    palabras = texto.split()
    corte = max(1, len(palabras) // 2)
    return ' '.join(palabras[:corte]), ' '.join(palabras[corte:])


def _datos_validos(request):
    """Valida en el servidor los cuatro campos y la aceptación de los términos. Devuelve el dict listo para crear
    la cuenta o lanza ErrorCampo."""
    if 'terminoscondiciones' not in request.POST:
        raise ErrorCampo('Para continuar, debe aceptar los términos y condiciones & políticas de privacidad.')
    correo = _limpio(request, 'email', 254).lower()
    try:
        validate_email(correo)
    except ValidationError:
        raise ErrorCampo('Escribe un correo válido, como nombre@empresa.com.', 'id_email')
    if len(correo) > LARGO_MAXIMO_CORREO:
        raise ErrorCampo('Usa un correo de hasta {} caracteres.'.format(LARGO_MAXIMO_CORREO), 'id_email')
    try:
        UnicodeUsernameValidator()(correo)
    except ValidationError:
        raise ErrorCampo('Usa un correo con letras, números y solo estos signos: @ . + - _', 'id_email')
    nombre_completo = ' '.join(_limpio(request, 'first_name', 150).split())
    if not nombre_completo or len(nombre_completo) > 150:
        raise ErrorCampo('Escribe tu nombre y apellido (hasta 150 caracteres).', 'id_nombres')
    nombre, apellido = separar_nombre(nombre_completo)
    prefijos = {prefijo for prefijo, _pais in prefijos_disponibles()}
    prefijo = _limpio(request, 'prefijo', 5)
    if (prefijos and prefijo not in prefijos) or (prefijo and not PREFIJO.match(prefijo)):
        raise ErrorCampo('Elige el código de tu país.', 'id_prefijo')
    telefono = _limpio(request, 'telefono', 15)
    if not SOLO_DIGITOS.match(telefono) or not 6 <= len(telefono) <= 15:
        raise ErrorCampo('Escribe tu número de WhatsApp: solo números, de 6 a 15 cifras.', 'id_telefono')
    clave = request.POST.get('password1') or ''
    if not clave:
        raise ErrorCampo('Crea tu contraseña.', 'id_password1')
    error = rs.error_de_clave(clave, Usuario(username=correo, first_name=nombre, last_name=apellido, email=correo))
    if error:
        raise ErrorCampo(error, 'id_password1')
    return {'username': correo, 'first_name': nombre, 'last_name': apellido, 'email': correo,
            'prefijo_telefono': prefijo or None, 'telefono': telefono, 'password': clave}


def _cuenta_existente(datos):
    """Cuenta vigente con ese correo, o cualquiera (aun dada de baja) que lo use como usuario."""
    vigentes = Q(email__iexact=datos['email'], status=True) & (Q(is_active=True) | Q(correo_pendiente=True))
    return Usuario.objects.filter(vigentes | Q(username__iexact=datos['username'])).order_by('-is_active', 'pk')


def _crear(datos):
    """Cuenta lista para el panel con el rol del registro (perfil Normal): `is_staff` y `PerfilAdministrativo` son lo
    que el panel pide para entrar y armar el menú, como al habilitar una cuenta a mano; no dan el perfil Administrador
    (`perfiles.es_administrador_plataforma`). Solo lo sensible espera al correo."""
    with transaction.atomic():
        grupo = rs.grupo_registro()
        usuario = Usuario.objects.create_user(sexo='NINGUNO', is_active=True, correo_pendiente=True, is_staff=True,
                                              is_superuser=False, **datos)
        PerfilPersona.objects.create(usuario=usuario)
        PerfilAdministrativo.objects.create(usuario=usuario)
        grupo.user_set.add(usuario)
    return usuario


def _destino(request):
    return destino_seguro(request, request.POST.get('next'), por_defecto=INICIO)


def _entrar(request, usuario):
    login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
    empresa = Empresa.objects.filter(status=True).order_by('-id').first()
    request.session['empresa_selected'] = empresa.id if empresa else None
    return _respuesta({'respuesta': True, 'to': _destino(request)})


def _ya_existe(existente):
    if not rs.supera_avisos_correo(existente.email):
        if existente.correo_pendiente and not existente.is_active:
            rs.enviar_verificacion(existente)
        else:
            rs.avisar_cuenta_existente(existente)
    return _respuesta({'respuesta': False, 'mensaje': CUENTA_EXISTENTE, 'campo': 'id_email', 'visible': True})


def _registrar(request):
    if request.user.is_authenticated:
        return _respuesta({'respuesta': False, 'mensaje': 'Ya se encuentra autenticado, cierre sesión para registrarse.'})
    if not rs.registro_abierto():
        return _respuesta({'respuesta': False, 'mensaje': 'El registro público está cerrado.'})
    segundos = rs.segundos_desde(request.POST.get(rs.CAMPO_TIEMPO))
    if segundos is None:
        return _respuesta({'respuesta': False, 'mensaje': MENSAJE_RECARGA, 'visible': True})
    if request.POST.get(rs.CAMPO_TRAMPA) or segundos < rs.SEGUNDOS_MINIMOS:
        return _respuesta({'respuesta': True, 'to': _destino(request)})
    try:
        datos = _datos_validos(request)
    except ErrorCampo as ex:
        return _respuesta({'respuesta': False, 'mensaje': str(ex), 'campo': ex.campo, 'visible': bool(ex.campo)})
    if rs.supera_altas_ip(get_client_ip(request)):
        return _respuesta({'respuesta': False, 'mensaje': 'Demasiadas cuentas nuevas desde esta conexión.'})
    existente = _cuenta_existente(datos).first()
    if existente is not None:
        make_password(datos['password'])
        return _ya_existe(existente)
    if rs.supera_altas_globales():
        logger.warning('Registro público: se alcanzó el tope diario de %s cuentas nuevas', rs.altas_por_dia_global())
        return _respuesta({'respuesta': False, 'mensaje': TOPE_GLOBAL, 'visible': True})
    usuario = _crear(datos)
    if rs.correo_disponible():
        rs.enviar_verificacion(usuario)
    return _entrar(request, usuario)


def registro(request):
    data = {'titulo': 'Registro', 'url_auth': True}
    addData(request, data)
    if request.method == 'POST':
        try:
            return _registrar(request)
        except Exception as ex:
            logger.error('Fallo en el registro público (%s en la línea %s)', type(ex).__name__,
                         sys.exc_info()[-1].tb_lineno)
            return _respuesta({'respuesta': False, 'mensaje': MENSAJE_ERROR})
    des, data['next'] = get_decrypt(request.GET.get('next'))
    if not des:
        data['next'] = request.GET.get('next')
    if request.user.is_authenticated:
        return redirect('/')
    data['registro_abierto'] = rs.registro_abierto()
    data['marca_tiempo'] = rs.marca_tiempo()
    data['campo_trampa'] = rs.CAMPO_TRAMPA
    data['campo_tiempo'] = rs.CAMPO_TIEMPO
    data['largo_minimo_clave'] = rs.LARGO_MINIMO_CLAVE
    data['prefijos'] = prefijos_disponibles()
    return render(request, 'public/seguridad/registrarse.html', data)


@require_http_methods(['GET', 'POST'])
def revisa_correo(request):
    data = {'titulo': 'Revisa tu correo', 'url_auth': True}
    addData(request, data)
    if request.method == 'POST':
        correo = (request.POST.get('email') or '').strip().lower()[:254]
        if not rs.correo_disponible():
            messages.warning(request, rs.aviso_sin_correo())
            return redirect(rs.URL_REVISA_CORREO)
        try:
            if correo and not rs.supera_reenvios(get_client_ip(request), correo):
                pendiente = Usuario.objects.filter(email__iexact=correo, status=True, is_active=False,
                                                   correo_pendiente=True).order_by('-pk').first()
                if pendiente is not None:
                    rs.enviar_verificacion(pendiente)
        except Exception as ex:
            logger.error('Fallo al reenviar la confirmación de correo (%s)', type(ex).__name__)
        if correo:
            request.session[rs.SESION_CORREO] = correo
        messages.success(request, AVISO_REENVIO)
        return redirect(rs.URL_REVISA_CORREO)
    data['correo'] = request.session.get(rs.SESION_CORREO, '')
    data['vigencia_horas'] = rs.VIGENCIA_HORAS
    data['sin_correo'] = '' if rs.correo_disponible() else rs.aviso_sin_correo()
    return render(request, 'public/seguridad/revisa_correo.html', data)


@require_http_methods(['GET', 'POST'])
def verificar_correo(request, uidb64, token):
    """GET solo muestra el botón: los antivirus de correo que abren los enlaces no gastan el token."""
    data = {'titulo': 'Confirma tu correo', 'url_auth': True}
    addData(request, data)
    usuario = rs.usuario_de_enlace(uidb64, token)
    data['token_valido'] = usuario is not None
    data['cuenta_activa'] = usuario is not None and usuario.is_active
    data['url_recuperar'] = rs.URL_NO_FUI_YO
    if usuario is not None and usuario.is_active and request.user.pk != usuario.pk:
        data['otra_cuenta'] = request.user.is_authenticated
        data['pide_sesion'] = not request.user.is_authenticated
        data['url_entrar'] = '/login/?' + urlencode({'next': request.path})
        return render(request, 'public/seguridad/verificar_correo.html', data)
    if usuario is not None and request.method == 'POST':
        if usuario.is_active:
            Usuario.objects.filter(pk=usuario.pk, is_active=True, correo_pendiente=True).update(correo_pendiente=False)
        else:
            Usuario.objects.filter(pk=usuario.pk, is_active=False, correo_pendiente=True,
                                   last_login__isnull=True).update(is_active=True, correo_pendiente=False)
        request.session.pop(rs.SESION_CORREO, None)
        if request.user.is_authenticated and request.user.pk == usuario.pk:
            messages.success(request, 'Tu correo quedó confirmado. Ya puedes conectar tus redes e invitar a tu equipo.')
            return redirect(INICIO)
        messages.success(request, 'Tu correo quedó confirmado. Inicia sesión con tu usuario {} y la contraseña '
                                  'que elegiste.'.format(usuario.username))
        return redirect('/login/')
    return render(request, 'public/seguridad/verificar_correo.html', data)


@require_POST
def reenviar_confirmacion(request):
    """«Reenviar enlace» del aviso del panel: solo para la cuenta con sesión y con el mismo tope que
    «Revisa tu correo» (3 por correo y 10 por IP cada hora)."""
    usuario = request.user
    if not usuario.is_authenticated:
        return redirect('/login/')
    volver = destino_seguro(request, request.POST.get('volver'), por_defecto=INICIO)
    if not rs.correo_sin_confirmar(usuario):
        messages.info(request, 'Tu correo ya está confirmado.')
        return redirect(volver)
    if not rs.correo_disponible():
        messages.warning(request, rs.aviso_sin_correo())
        return redirect(volver)
    try:
        if rs.supera_reenvios(get_client_ip(request), usuario.email):
            messages.warning(request, 'Ya pediste varios enlaces en la última hora. Revisa tu correo, también la '
                                      'carpeta de spam, o inténtalo más tarde.')
            return redirect(volver)
        rs.enviar_verificacion(usuario)
    except Exception as ex:
        logger.error('Fallo al reenviar la confirmación desde el panel (%s)', type(ex).__name__)
        messages.error(request, 'No pudimos enviar el enlace. Inténtalo de nuevo en unos minutos.')
        return redirect(volver)
    messages.success(request, 'Te enviamos un enlace nuevo a {}. Revisa también la carpeta de spam.'.format(usuario.email))
    return redirect(volver)
