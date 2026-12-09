def create_authgroup(sender, instance, created, **kwargs):
    from seguridad.models import GroupModulo
    if not GroupModulo.objects.filter(group_id=instance.pk).exists():
        GroupModulo.objects.create(group_id=instance.pk)


def todas_las_cuentas_al_iniciar_sesion(sender, request=None, user=None, **kwargs):
    """Cada inicio de sesión (login normal, «Entrar como», volver de «Entrar como», cambio de clave) deja el selector del
    encabezado en «Todas las cuentas». Django conserva los datos de sesión al volver a entrar con el mismo usuario, y la
    cuenta elegida la última vez no debe heredarse. Un `?sesion=` posterior sigue fijando la cuenta (`leer_sesion_id`)."""
    sesion = getattr(request, 'session', None)
    if sesion is not None:
        from core.funciones import WA_SESION_ACTIVA_KEY
        sesion[WA_SESION_ACTIVA_KEY] = 0
