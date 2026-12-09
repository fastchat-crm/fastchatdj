"""Quién usa el Constructor con IA y qué paquete puede tocar. Solo lectura: no crea nada.

- Dueño de la cuenta o supervisor: prepara, aplica y deshace (`equipos_marca.puede_ajustar`, la regla de quien aprueba
  en el Planificador y ajusta los agentes de contenido).
- Asesor: solo ve.
- El paquete siempre es el del cliente del usuario (`puntaje.dueno_de_marca`, la regla de
  `equipos_marca.marca_del_usuario`); el de otro cliente responde igual que uno inexistente.
"""
from crm.constructor.puntaje import dueno_de_marca

TEXTO_SIN_PERMISO = 'Solo el dueño de la cuenta o un supervisor puede preparar, aplicar o deshacer la configuración.'
TEXTO_NO_ENCONTRADO = 'No encontramos ese borrador.'


class ErrorConstructor(Exception):
    """Aviso para la persona, en español y sin datos técnicos. `plantilla=True`: se puede seguir con "Usar solo la
    plantilla". `admin`: la versión para el administrador de la plataforma (`crm.ia_disponible.mensaje`)."""

    def __init__(self, mensaje, plantilla=False, admin=''):
        super().__init__(mensaje)
        self.plantilla, self.admin = plantilla, admin


class SinPermiso(ErrorConstructor):
    pass


class PaqueteNoEncontrado(ErrorConstructor):
    pass


def acceso(usuario):
    """{'dueno_id', 'perfil', 'rol', 'puede_ver', 'puede_cambiar'} del usuario. `perfil` es None si el dueño aún no
    tiene perfil de empresa. Rol: dueno, supervisor o asesor."""
    from crm.equipos_marca import puede_ajustar
    from crm.models import PerfilNegocioIA
    dueno_id = dueno_de_marca(usuario)
    perfil = PerfilNegocioIA.objects.filter(usuario_id=dueno_id, status=True).first()
    if dueno_id == usuario.pk:
        rol, puede = 'dueno', True
    else:
        puede = puede_ajustar(usuario, perfil)
        rol = 'supervisor' if puede else 'asesor'
    return {'dueno_id': dueno_id, 'perfil': perfil, 'rol': rol, 'puede_ver': True, 'puede_cambiar': puede}


def puede_cambiar(usuario, perfil):
    from crm.equipos_marca import puede_ajustar
    return puede_ajustar(usuario, perfil)


def exigir_cambiar(usuario, perfil):
    if not puede_cambiar(usuario, perfil):
        raise SinPermiso(TEXTO_SIN_PERMISO)


def paquete_de(usuario, pk):
    """El paquete `pk` del cliente del usuario. Lanza `PaqueteNoEncontrado` si no existe o es de otro cliente."""
    from crm.models import PaqueteConstructor
    texto = str(pk or '').strip()
    if not (texto.isascii() and texto.isdigit()) or len(texto) > 18:
        raise PaqueteNoEncontrado(TEXTO_NO_ENCONTRADO)
    paquete = (PaqueteConstructor.objects.select_related('perfil')
               .filter(pk=int(texto), status=True, perfil__usuario_id=dueno_de_marca(usuario)).first())
    if paquete is None:
        raise PaqueteNoEncontrado(TEXTO_NO_ENCONTRADO)
    return paquete
