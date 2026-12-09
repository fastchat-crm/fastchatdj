"""Asigna dueño (la organización) a los endpoints y credenciales de API de los flujos que no lo tienen.

    python manage.py asignar_duenos_endpoints            vista previa: lista lo que haría, no escribe
    python manage.py asignar_duenos_endpoints --aplicar  escribe, en una transacción

Reglas (solo filas con `usuario` vacío; no cambia las que ya tienen dueño):
- Dueño de un departamento: el `usuario` de cada sesión activa ligada a él (M2M `departamentos` o
  `departamento_default`; un borrador cuenta como su flujo real). Sin sesión ligada: el dueño
  (`calcular_dueno`) de quien lo creó, si no es superusuario.
- Endpoint: el único dueño de los departamentos cuyos pasos activos lo usan. Sin usos: el dueño de quien lo
  creó, si no es superusuario. Si no, o si hay más de un dueño: queda de plataforma y se lista.
- Credencial: el único dueño de sus endpoints (contando "plataforma" como un dueño más). Sin endpoints: el dueño
  de quien la creó, si no es superusuario. Si no, o si hay más de uno: plataforma, y se lista.
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

PLATAFORMA = None


def _dueno_del_creador(creador):
    from crm.tema_resolucion import calcular_dueno
    if creador is None or creador.is_superuser:
        return PLATAFORMA
    return calcular_dueno(creador.pk)


def duenos_de_departamento(depto, memo):
    real = depto.borrador_de if depto.borrador_de_id else depto
    if real.pk not in memo:
        from whatsapp.models import SesionWhatsApp
        duenos = set(
            SesionWhatsApp.objects.filter(status=True, usuario__isnull=False)
            .filter(Q(departamentos=real) | Q(departamento_default=real))
            .values_list('usuario_id', flat=True).distinct()
        )
        if not duenos:
            dueno = _dueno_del_creador(real.usuario_creacion)
            duenos = {dueno} if dueno is not None else set()
        memo[real.pk] = duenos
    return memo[real.pk]


def plan():
    """Lista de (tipo, objeto, dueño_id o None, motivo). No escribe."""
    from crm.models import CredencialApiChatbot, EndpointApiChatbot, OpcionDepartamentoChatBot
    memo = {}
    filas = []
    dueno_endpoint = {}
    for ep in EndpointApiChatbot.objects.select_related('usuario_creacion').order_by('id'):
        if ep.usuario_id is not None:
            dueno_endpoint[ep.pk] = ep.usuario_id
            continue
        nodos = (OpcionDepartamentoChatBot.todos.filter(endpoint=ep, status=True)
                 .select_related('departamento', 'departamento__borrador_de', 'departamento__usuario_creacion',
                                 'departamento__borrador_de__usuario_creacion'))
        duenos = set()
        for nodo in nodos:
            duenos |= duenos_de_departamento(nodo.departamento, memo)
        if len(duenos) == 1:
            dueno, motivo = next(iter(duenos)), 'usado en flujos de una sola organización'
        elif len(duenos) > 1:
            dueno, motivo = PLATAFORMA, f'usado en flujos de {len(duenos)} organizaciones'
        else:
            dueno = _dueno_del_creador(ep.usuario_creacion)
            motivo = 'sin usos: organización de quien lo creó' if dueno else \
                'sin usos y creado por un superusuario o sin creador'
        dueno_endpoint[ep.pk] = dueno
        filas.append(('endpoint', ep, dueno, motivo))
    for cred in CredencialApiChatbot.objects.select_related('usuario_creacion').order_by('id'):
        if cred.usuario_id is not None:
            continue
        ids = list(cred.endpoints.values_list('pk', flat=True))
        duenos = {dueno_endpoint.get(pk) for pk in ids}
        if len(duenos) == 1:
            dueno = next(iter(duenos))
            motivo = 'sus endpoints son de una sola organización' if dueno else 'sus endpoints son de plataforma'
        elif len(duenos) > 1:
            dueno, motivo = PLATAFORMA, f'sus endpoints son de {len(duenos)} dueños distintos'
        else:
            dueno = _dueno_del_creador(cred.usuario_creacion)
            motivo = 'sin endpoints: organización de quien la creó' if dueno else \
                'sin endpoints y creada por un superusuario o sin creador'
        filas.append(('credencial', cred, dueno, motivo))
    return filas


class Command(BaseCommand):
    help = 'Asigna dueño a endpoints y credenciales de API sin dueño. Vista previa salvo --aplicar.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Escribe los dueños (sin esto, solo muestra).')

    def handle(self, *args, **opciones):
        from autenticacion.models import Usuario
        filas = plan()
        nombres = dict(Usuario.objects.filter(pk__in={d for _t, _o, d, _m in filas if d}).values_list('pk', 'username'))
        for tipo, obj, dueno, motivo in filas:
            destino = f'{nombres.get(dueno, "?")} (id {dueno})' if dueno else 'PLATAFORMA'
            self.stdout.write(f'{tipo} #{obj.pk} "{obj.nombre}" → {destino}: {motivo}')
        de_plataforma = [(t, o, m) for t, o, d, m in filas if d is None]
        self.stdout.write(f'\nQuedan de plataforma ({len(de_plataforma)}):')
        for tipo, obj, motivo in de_plataforma:
            self.stdout.write(f'  - {tipo} #{obj.pk} "{obj.nombre}": {motivo}')
        if not opciones['aplicar']:
            self.stdout.write('\nVista previa: no se escribió nada. Para aplicar: --aplicar')
            return
        from crm.models import CredencialApiChatbot, EndpointApiChatbot
        modelos = {'endpoint': EndpointApiChatbot, 'credencial': CredencialApiChatbot}
        with transaction.atomic():
            cambiados = 0
            for tipo, obj, dueno, _motivo in filas:
                if dueno is not None:
                    cambiados += modelos[tipo].objects.filter(pk=obj.pk, usuario__isnull=True).update(usuario_id=dueno)
        self.stdout.write(f'\nAPLICADO: {cambiados} fila(s) con dueño.')
