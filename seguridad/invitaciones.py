"""Invitaciones del paso "Tu equipo" de la bienvenida.

El dueño escribe el correo y el rol de cada persona. La cuenta se crea como en el registro público
(`create_user` + `PerfilPersona`), pero SIN clave: queda inutilizable y nunca se guarda una clave en
claro. Su usuario es el correo, entra al grupo de asesores, nace con la bienvenida vista y se suma solo
a las sesiones del propio dueño, con ese rol (`PerfilSesionWhatsApp`, como "Equipo" en
/whatsapp/sesiones/). Un correo que ya tiene cuenta no se toca ni se dice de quién es.

El correo (`core.email_config.send_html_mail`) lleva un enlace para crear la clave con un token de
`TokenInvitacion`: vence a las VIGENCIA_HORAS (o antes, si PASSWORD_RESET_TIMEOUT es menor) y sirve una
sola vez, porque crear la clave cambia el hash con que se firmó. Su sal es otra que la de "Recuperar
clave", así que un token no sirve en el otro flujo.
"""
import logging

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode

logger = logging.getLogger(__name__)

VIGENCIA_HORAS = 72
MAXIMO_POR_ENVIO = 10
LIMITE_POR_HORA = 30
CLAVE_CUPO = 'invitaciones:dueno:{}'
GRUPO_INVITADOS = 'Asesores'
ROL_POR_DEFECTO = 'asesor'
URL_ACEPTAR = '/bienvenida/invitacion/{uid}/{token}/'
CREADA, EXISTE = 'creada', 'existe'


class TokenInvitacion(PasswordResetTokenGenerator):
    key_salt = 'seguridad.invitaciones.TokenInvitacion'

    def check_token(self, user, token):
        try:
            emitido = base36_to_int(str(token).split('-')[0])
        except ValueError:
            return False
        if self._num_seconds(self._now()) - emitido > VIGENCIA_HORAS * 3600:
            return False
        return super().check_token(user, token)


token_invitacion = TokenInvitacion()


def normalizar_correo(valor):
    correo = (valor or '').strip().lower()
    try:
        validate_email(correo)
    except ValidationError:
        return ''
    return correo


def pedidas(correos, roles, roles_validos):
    """[(correo, rol)] sin repetidos ni correos inválidos, hasta MAXIMO_POR_ENVIO. Un rol desconocido
    queda en ROL_POR_DEFECTO."""
    salida, vistos = [], set()
    roles = list(roles or [])
    for posicion, valor in enumerate(correos or []):
        correo = normalizar_correo(valor)
        if not correo or correo in vistos:
            continue
        rol = roles[posicion] if posicion < len(roles) else ''
        salida.append((correo, rol if rol in roles_validos else ROL_POR_DEFECTO))
        vistos.add(correo)
        if len(salida) == MAXIMO_POR_ENVIO:
            break
    return salida


def reservar_cupo(dueno_id, cantidad):
    """Cuántas de `cantidad` invitaciones caben en la hora del dueño: a lo sumo LIMITE_POR_HORA por dueño,
    con un contador compartido entre procesos (`whatsapp.estado_compartido`) que se abre con la primera
    invitación y dura una hora. Cuenta también los correos que ya tenían cuenta."""
    from whatsapp import estado_compartido

    if cantidad <= 0:
        return 0
    clave = CLAVE_CUPO.format(dueno_id)
    usadas = estado_compartido.incr(clave, ttl=3600, cantidad=cantidad)
    exceso = max(0, min(cantidad, usadas - LIMITE_POR_HORA))
    if exceso:
        estado_compartido.incr(clave, ttl=3600, cantidad=-exceso)
    return cantidad - exceso


def invitar(dueno, correo, rol):
    """Crea la cuenta de `correo` y la suma a las sesiones activas de `dueno`. Devuelve (estado, usuario):
    EXISTE (sin tocar nada) si el correo ya tiene cuenta."""
    from django.contrib.auth.models import Group

    from autenticacion.models import PerfilPersona, Usuario
    from whatsapp.models import PerfilSesionWhatsApp, SesionWhatsApp

    if Usuario.objects.filter(Q(email__iexact=correo) | Q(username__iexact=correo)).exists():
        return EXISTE, None
    with transaction.atomic():
        usuario = Usuario.objects.create_user(username=correo, email=correo, password=None, is_active=True,
                                              is_staff=True, bienvenida_vista=True)
        PerfilPersona.objects.create(usuario=usuario)
        grupo = Group.objects.filter(name=GRUPO_INVITADOS).first()
        if grupo:
            grupo.user_set.add(usuario)
        for sesion in SesionWhatsApp.objects.filter(usuario_id=dueno.pk, status=True):
            PerfilSesionWhatsApp.objects.create(sesion=sesion, usuario=usuario, rol=rol)
    return CREADA, usuario


def enlace(usuario):
    """Dirección base configurada, no la del pedido: un Host falso no se lleva el token a otro dominio."""
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    ruta = URL_ACEPTAR.format(uid=uid, token=token_invitacion.make_token(usuario))
    return settings.BASE_URL_PRODUCCION.rstrip('/') + ruta


def enviar(usuario, dueno, marca):
    from core.email_config import send_html_mail

    invita = dueno.get_full_name() or dueno.username
    datos = {'marca': marca, 'invita': invita, 'usuario': usuario.username, 'enlace': enlace(usuario),
             'vigencia_horas': VIGENCIA_HORAS, 'correo': str(getattr(settings, 'EMAIL_HOST_USER', ''))}
    try:
        send_html_mail(f'{invita} te invitó a {marca}', 'email/invitacion_equipo.html', datos, [usuario.email], [])
    except Exception:
        logger.exception('No se pudo enviar la invitación de %s', usuario.pk)
        return False
    return True


def usuario_de_invitacion(uidb64, token):
    """El usuario de un enlace de invitación válido (sin vencer ni usado), o None."""
    from autenticacion.models import Usuario

    try:
        usuario = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, Usuario.DoesNotExist):
        return None
    if not usuario.is_active or not token_invitacion.check_token(usuario, token):
        return None
    return usuario
