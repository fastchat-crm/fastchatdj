"""Reglas del registro público (/register/): contraseña propia, correo por confirmar y freno a las altas en masa.

- Registro simple (2026-12-09): la cuenta nace activa, con sesión, `username` = correo, `is_staff` y el rol
  GRUPO_REGISTRO; queda `correo_pendiente=True` hasta abrir el enlace del correo. Mientras tanto
  `correo_sin_confirmar` frena invitar personas y el Constructor con IA (conectar redes no, decisión del dueño del 2026-12-09). Las cuentas del flujo anterior (inactivas
  hasta confirmar) siguen activándose con su enlace.
- El token (`TokenVerificacion`) vence a las VIGENCIA_HORAS y sirve una sola vez: su firma incluye `is_active` y
  `correo_pendiente`, que cambian al confirmar. Su sal es otra que la de recuperar clave y la de las
  invitaciones, así que un token no sirve en otro flujo.
- Límites contados en `whatsapp.estado_compartido` (valen entre procesos): ALTAS_POR_IP_DIA envíos válidos por
  IP y día, y REENVIOS_POR_CORREO_HORA / REENVIOS_POR_IP_HORA reenvíos del enlace. El correo va como hash.
- Si el correo ya tiene cuenta, se responde que ya existe (con sesión inmediata no hay respuesta neutra posible)
  y se avisa por correo al dueño de esa cuenta, con el tope AVISOS_POR_CORREO_HORA.
- Interruptor de la plataforma: fila `registro_publico_abierto` de `ParametroSistema` (grupo `general`,
  `editable=False`, para que el editor genérico de parámetros no la toque). Sin fila, el registro está abierto.
"""
import hashlib
import ipaddress
import logging
import time

from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import signing
from django.core.exceptions import ValidationError
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode

logger = logging.getLogger(__name__)

VIGENCIA_HORAS = 48
ALTAS_POR_IP_DIA = 5
REENVIOS_POR_CORREO_HORA = 3
REENVIOS_POR_IP_HORA = 10
AVISOS_POR_CORREO_HORA = 3
INTENTOS_CLAVE_ACTUAL = 5
VENTANA_CLAVE_ACTUAL_SEG = 15 * 60
SEGUNDOS_MINIMOS = 3
SEGUNDOS_MAXIMOS_FORMULARIO = 24 * 3600
LARGO_MINIMO_CLAVE = 8
CLAVE_PARAMETRO = 'registro_publico_abierto'
SAL_TIEMPO = 'public.registro_seguro.tiempo'
CAMPO_TRAMPA = 'sitio_web'
CAMPO_TIEMPO = 'marca_tiempo'
URL_VERIFICAR = '/register/verificar/{uid}/{token}/'
URL_REVISA_CORREO = '/register/revisa-tu-correo/'
SESION_CORREO = 'registro_correo'
SESION_CLAVE_DOCUMENTO = 'clave_es_documento'
SESION_CAMBIO_SIN_ACTUAL = 'cambio_clave_sin_actual'
URL_REENVIAR = '/register/reenviar-confirmacion/'
URL_NO_FUI_YO = '/autenticacion/recuperar/'
GRUPO_REGISTRO = 'Cliente'
ALTAS_POR_DIA_GLOBAL = 100
DIAS_CUENTA_NUEVA = 7
PARA_INVITAR = 'invitar a tu equipo'
PARA_CONSTRUCTOR = 'usar el Constructor con IA'
TEXTO_PIDE_OTRO = 'Abre el enlace que te enviamos o pide otro con «Reenviar enlace» en el aviso amarillo del panel.'


class SinGrupoRegistro(RuntimeError):
    pass


class TokenVerificacion(PasswordResetTokenGenerator):
    key_salt = 'public.registro_seguro.TokenVerificacion'

    def _make_hash_value(self, user, timestamp):
        """Como el de Django pero sin la hora del último ingreso: la cuenta nueva inicia sesión al registrarse y
        cada ingreso gastaría el enlace. Si la cuenta nunca entró da el mismo valor que antes del registro simple,
        así que los enlaces ya enviados a cuentas inactivas siguen sirviendo."""
        correo = getattr(user, user.get_email_field_name(), '') or ''
        return f'{user.pk}{user.password}{timestamp}{correo}{user.is_active}{user.correo_pendiente}'

    def check_token(self, user, token):
        try:
            emitido = base36_to_int(str(token).split('-')[0])
        except ValueError:
            return False
        if self._num_seconds(self._now()) - emitido > VIGENCIA_HORAS * 3600:
            return False
        return super().check_token(user, token)


token_verificacion = TokenVerificacion()


def _validadores():
    """Explícitos: no dependen de AUTH_PASSWORD_VALIDATORS."""
    return password_validation.get_password_validators([
        {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
         'OPTIONS': {'user_attributes': ('username', 'first_name', 'last_name', 'email', 'documento')}},
        {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
         'OPTIONS': {'min_length': LARGO_MINIMO_CLAVE}},
        {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
        {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
    ])


def error_de_clave(clave, usuario):
    """Texto del primer problema de `clave` para `usuario`, o '' si sirve."""
    documento = (getattr(usuario, 'documento', '') or '').strip()
    correo = (getattr(usuario, 'email', '') or '').strip().lower()
    if documento and documento in clave:
        return 'No uses tu número de documento en la contraseña.'
    if correo and clave.strip().lower() == correo:
        return 'No uses tu correo como contraseña.'
    try:
        password_validation.validate_password(clave, usuario, password_validators=_validadores())
    except ValidationError as error:
        return ' '.join(error.messages)
    return ''


def correo_disponible():
    """False si la configuración del correo está incompleta (`core.email_config._configuracion_incompleta`): entonces
    ningún texto dice «te enviamos»."""
    try:
        from core.email_config import _configuracion_incompleta
        return not _configuracion_incompleta()
    except Exception:
        logger.exception('No se pudo revisar la configuración del correo')
        return False


def contacto_soporte():
    """Correo de contacto de la plataforma (pestaña Contacto de Configuración del sitio), o ''."""
    try:
        from seguridad.models import Configuracion
        return (getattr(Configuracion.get_instancia(), 'email', '') or '').strip()
    except Exception:
        return ''


def aviso_sin_correo():
    contacto = contacto_soporte()
    if contacto:
        return f'Ahora no podemos enviar correos. Escríbenos a {contacto} y confirmamos tu correo.'
    return 'Ahora no podemos enviar correos. Pide a la administración de la plataforma que confirme tu correo.'


def aviso_confirmar(para):
    """Texto del bloqueo de una acción sensible mientras el correo no está confirmado."""
    siguiente = TEXTO_PIDE_OTRO if correo_disponible() else aviso_sin_correo()
    return f'Confirma tu correo para {para}. {siguiente}'


def correo_sin_confirmar(usuario):
    """True si `usuario` entró por el registro simple y aún no confirma su correo (el superusuario nunca)."""
    if not getattr(usuario, 'is_authenticated', False) or getattr(usuario, 'is_superuser', False):
        return False
    return bool(getattr(usuario, 'is_active', False) and getattr(usuario, 'correo_pendiente', False))


def grupo_registro():
    """Rol de las cuentas del registro público, por nombre (`settings.GRUPO_REGISTRO_PUBLICO` o GRUPO_REGISTRO),
    nunca por id. Sin él, o si fuera el grupo de administración, lanza SinGrupoRegistro y no se crea nada."""
    from django.contrib.auth.models import Group
    from seguridad.perfiles import GRUPO_ADMINISTRACION
    nombre = getattr(settings, 'GRUPO_REGISTRO_PUBLICO', '') or GRUPO_REGISTRO
    grupo = Group.objects.filter(name=nombre).first()
    if grupo is None or grupo.name == GRUPO_ADMINISTRACION:
        logger.error('Registro público sin rol: no existe el grupo «%s» (créalo con scripts/crear_grupo_cliente.py) '
                     'o es el de administración. No se creó la cuenta.', nombre)
        raise SinGrupoRegistro(nombre)
    return grupo


def registro_abierto():
    """Lee la fila en cada petición (la caché de Django es por proceso). Ante cualquier fallo, abierto."""
    from seguridad.models import ParametroSistema
    try:
        fila = ParametroSistema.objects.filter(clave=CLAVE_PARAMETRO, status=True).first()
    except Exception:
        logger.exception('No se pudo leer el interruptor del registro público')
        return True
    if fila is None:
        return True
    valor = fila.valor_actual()
    return True if valor is None else bool(valor)


def guardar_registro_abierto(abierto):
    from seguridad.models import ParametroSistema
    fila = ParametroSistema.objects.filter(clave=CLAVE_PARAMETRO).first() or ParametroSistema(
        clave=CLAVE_PARAMETRO, etiqueta='Registro público abierto', grupo='general', tipo='booleano',
        valor_default='1', editable=False,
        descripcion='Se edita en Configuración del sitio → pestaña Acceso. No editar a mano.')
    fila.valor = '1' if abierto else '0'
    fila.status = True
    fila.save()
    return abierto


def marca_tiempo():
    return signing.dumps(int(time.time()), salt=SAL_TIEMPO)


def segundos_desde(marca):
    """Segundos desde que se pintó el formulario, o None si la marca falta, está alterada o es de otro día."""
    try:
        emitida = int(signing.loads(marca or '', salt=SAL_TIEMPO, max_age=SEGUNDOS_MAXIMOS_FORMULARIO))
    except (signing.BadSignature, TypeError, ValueError):
        return None
    segundos = int(time.time()) - emitida
    return segundos if 0 <= segundos <= SEGUNDOS_MAXIMOS_FORMULARIO else None


def _huella(texto):
    return hashlib.sha256((texto or '').strip().lower().encode('utf-8')).hexdigest()


def ip_agrupada(ip):
    """La IP tal cual si es IPv4; si es IPv6, su red /64 (un mismo cliente suele tener toda la /64)."""
    try:
        direccion = ipaddress.ip_address((ip or '').strip())
    except ValueError:
        return ip or ''
    if direccion.version == 4:
        return str(direccion)
    if direccion.ipv4_mapped:
        return str(direccion.ipv4_mapped)
    return str(ipaddress.ip_network(f'{direccion}/64', strict=False))


def supera_altas_ip(ip):
    from whatsapp import estado_compartido
    return estado_compartido.incr(f'registro:altas:ip:{ip_agrupada(ip)}', ttl=24 * 3600) > ALTAS_POR_IP_DIA


def altas_por_dia_global():
    return int(getattr(settings, 'REGISTRO_ALTAS_POR_DIA', ALTAS_POR_DIA_GLOBAL) or ALTAS_POR_DIA_GLOBAL)


def supera_altas_globales():
    """Tope de cuentas nuevas por día en toda la plataforma (`settings.REGISTRO_ALTAS_POR_DIA`, 100 por defecto).
    Se cuenta justo antes de crear, así los correos repetidos y los errores no lo gastan."""
    from whatsapp import estado_compartido
    hoy = time.strftime('%Y-%m-%d', time.gmtime())
    return estado_compartido.incr(f'registro:altas:dia:{hoy}', ttl=2 * 24 * 3600) > altas_por_dia_global()


def supera_reenvios(ip, correo):
    """Cuenta primero la IP; si ya pasó el límite no toca el contador del correo."""
    from whatsapp import estado_compartido
    if estado_compartido.incr(f'registro:reenvio:ip:{ip_agrupada(ip)}', ttl=3600) > REENVIOS_POR_IP_HORA:
        return True
    return estado_compartido.incr(f'registro:reenvio:correo:{_huella(correo)}', ttl=3600) > REENVIOS_POR_CORREO_HORA


def supera_avisos_correo(correo):
    """Tope de correos (aviso de cuenta existente o reenvío) a un mismo destinatario desde el registro, aunque
    lleguen desde IP distintas."""
    from whatsapp import estado_compartido
    return estado_compartido.incr(f'registro:aviso:correo:{_huella(correo)}', ttl=3600) > AVISOS_POR_CORREO_HORA


def supera_intentos_clave_actual(ip, usuario_id):
    """/changepass/: 5 intentos con la clave actual cada 15 min por IP y por cuenta (cuenta primero la IP)."""
    from whatsapp import estado_compartido
    if estado_compartido.incr(f'changepass:ip:{ip or ""}', ttl=VENTANA_CLAVE_ACTUAL_SEG) > INTENTOS_CLAVE_ACTUAL:
        return True
    return estado_compartido.incr(f'changepass:usuario:{usuario_id}', ttl=VENTANA_CLAVE_ACTUAL_SEG) > INTENTOS_CLAVE_ACTUAL


def enlace_clave_inicial(usuario):
    """Enlace de un solo uso de «Recuperar clave» (`default_token_generator`, vence con PASSWORD_RESET_TIMEOUT):
    al fijar la clave cambia el hash con que se firmó."""
    from django.contrib.auth.tokens import default_token_generator
    from django.urls import reverse
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    return _base() + reverse('auth_reset_confirmar', kwargs={'uidb64': uid, 'token': default_token_generator.make_token(usuario)})


def enviar_clave_inicial(usuario):
    """Correo con el enlace para que la persona cree su contraseña. Devuelve el enlace (el Administrador puede
    copiarlo) y si el correo salió."""
    from core.email_config import send_html_mail
    enlace = enlace_clave_inicial(usuario)
    if not usuario.email:
        return enlace, False
    datos = {'sucursal': _empresa(), 'instancia': usuario, 'enlace': enlace, 'url': _base(),
             'correo': str(getattr(settings, 'EMAIL_HOST_USER', ''))}
    try:
        send_html_mail('Crea tu contraseña para entrar', 'email/clave_inicial.html', datos, [usuario.email], [])
    except Exception as ex:
        logger.error('No se pudo enviar el enlace de clave inicial del usuario %s (%s)', usuario.pk, type(ex).__name__)
        return enlace, False
    return enlace, True


def enlace_verificacion(usuario):
    """Dirección base configurada, no la del pedido: un Host falso no se lleva el token a otro dominio."""
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    ruta = URL_VERIFICAR.format(uid=uid, token=token_verificacion.make_token(usuario))
    return settings.BASE_URL_PRODUCCION.rstrip('/') + ruta


def _base():
    return settings.BASE_URL_PRODUCCION.rstrip('/')


def _empresa():
    from seguridad.models import Configuracion
    confi = Configuracion.get_instancia()
    return getattr(confi, 'nombre_empresa', '') or 'MensajerIA'


def enviar_verificacion(usuario):
    from core.email_config import send_html_mail
    datos = {'sucursal': _empresa(), 'instancia': usuario, 'enlace': enlace_verificacion(usuario),
             'vigencia_horas': VIGENCIA_HORAS, 'url': _base(), 'correo': str(getattr(settings, 'EMAIL_HOST_USER', ''))}
    asunto = 'Confirma tu correo' if usuario.is_active else 'Confirma tu correo para activar tu cuenta'
    try:
        send_html_mail(asunto, 'email/registro_usuario.html', datos, [usuario.email], [])
    except Exception as ex:
        logger.error('No se pudo enviar la confirmación de correo del usuario %s (%s)', usuario.pk, type(ex).__name__)


def avisar_cuenta_existente(usuario):
    from core.email_config import send_html_mail
    datos = {'sucursal': _empresa(), 'instancia': usuario, 'url': _base(),
             'recuperar': _base() + '/autenticacion/recuperar/', 'correo': str(getattr(settings, 'EMAIL_HOST_USER', ''))}
    try:
        send_html_mail('Alguien intentó crear una cuenta con tus datos', 'email/registro_cuenta_existente.html', datos,
                       [usuario.email], [])
    except Exception as ex:
        logger.error('No se pudo avisar al usuario %s de un registro repetido (%s)', usuario.pk, type(ex).__name__)


def usuario_de_enlace(uidb64, token):
    """El usuario pendiente de un enlace válido (sin vencer ni usado), o None. Sirve a la cuenta activa del registro
    simple y a la inactiva del flujo anterior que nunca entró; una cuenta que ya entró y luego desactivó el
    administrador no se reactiva con un enlace."""
    from autenticacion.models import Usuario
    try:
        usuario = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, Usuario.DoesNotExist):
        return None
    if not usuario.correo_pendiente or not token_verificacion.check_token(usuario, token):
        return None
    if not usuario.is_active and usuario.last_login is not None:
        return None
    return usuario
