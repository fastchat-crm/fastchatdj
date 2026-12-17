"""Traza de una llamada a la IA: lo que se envió y lo que respondió el modelo, guardado en `ConsumoTokenIA`
(`prompt_full`, `respuesta_full`, `mensaje_usuario`, `prompt_preview`). Sin tablas nuevas.

`limpiar` se aplica al guardar (`ConsumoTokenIA._completar_trazabilidad`) y otra vez al mostrar: quita claves de API,
cabeceras de autorización y contraseñas, cambia las imágenes en base64 por su tamaño y recorta cada texto a
`MAX_TEXTO` caracteres. Solo lo ve el administrador de la plataforma (acción `traza_consumo` de Uso y costos).
Documentación: .ai/docs/centro_ia_uso_alertas.md.
"""
import re

MAX_TEXTO = 20_000
OCULTO = '[oculto]'
PATRONES_SECRETOS = (
    re.compile(r'(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}'),
    re.compile(r'(?i)\b(authorization|x-api-key|x-goog-api-key|api[_-]?key|access[_-]?token|refresh[_-]?token|'
               r'client[_-]?secret|secret|password|contrase[ñn]a)(["\']?\s*[:=]\s*["\']?)[^\s"\',;}&]{4,}'),
    re.compile(r'\bsk-[A-Za-z0-9_\-]{12,}'),
    re.compile(r'\bAIza[0-9A-Za-z_\-]{20,}'),
    re.compile(r'\b(ghp|gho|xox[abpr])[-_][A-Za-z0-9\-]{10,}'),
    re.compile(r'\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}'),
)
DATA_URI = re.compile(r'data:([a-z]+/[a-z0-9.+\-]+);base64,[A-Za-z0-9+/=\s]{40,}', re.I)
BASE64_LARGO = re.compile(r'[A-Za-z0-9+/]{2000,}={0,2}')


def _tamano(texto):
    kb = max(1, round(len(texto) * 3 / 4 / 1024))
    return f'{kb} KB'


def _ocultar(coincidencia):
    if coincidencia.lastindex and coincidencia.lastindex >= 2:
        return f'{coincidencia.group(1)}{coincidencia.group(2)}{OCULTO}'
    if coincidencia.lastindex == 1 and coincidencia.group(1).lower() in ('bearer', 'basic'):
        return f'{coincidencia.group(1)} {OCULTO}'
    return OCULTO


def limpiar(texto, maximo=MAX_TEXTO):
    """El texto sin secretos ni imágenes en base64, recortado a `maximo` caracteres (con aviso de cuánto se quitó)."""
    if not texto:
        return ''
    texto = str(texto)
    texto = DATA_URI.sub(lambda m: f'[imagen {m.group(1)} en base64, {_tamano(m.group(0))}]', texto)
    texto = BASE64_LARGO.sub(lambda m: f'[datos en base64, {_tamano(m.group(0))}]', texto)
    for patron in PATRONES_SECRETOS:
        texto = patron.sub(_ocultar, texto)
    if len(texto) > maximo:
        sobra = len(texto) - maximo
        texto = texto[:maximo] + f'\n\n[… recortado: {sobra:,} caracteres más]'.replace(',', '.')
    return texto


def limpiar_consumo(consumo):
    """Limpia en el registro (sin guardar) los textos de la traza. Nunca lanza."""
    for campo, maximo in (('prompt_full', MAX_TEXTO), ('respuesta_full', MAX_TEXTO), ('mensaje_usuario', MAX_TEXTO),
                          ('prompt_preview', 300)):
        valor = getattr(consumo, campo, '') or ''
        if valor:
            limpio = limpiar(valor, maximo)
            setattr(consumo, campo, limpio[:maximo] if campo == 'prompt_preview' else limpio)


def detalle(pk):
    """La traza del consumo `pk` para mostrar, o None si no existe. Una consulta."""
    from crm import claves_defecto, consumo_usuarios, uso_ia
    from crm.models import PROVEEDOR_CHOICES, ConsumoTokenIA
    c = (ConsumoTokenIA.objects.select_related('apikey', 'usuario', 'perfil', 'agente')
         .filter(pk=pk).first())
    if c is None:
        return None
    enviado = limpiar(c.prompt_full) or limpiar(c.mensaje_usuario) or limpiar(c.prompt_preview, 300)
    usuario = c.usuario
    nombre = (f'{usuario.first_name or ""} {usuario.last_name or ""}'.strip() or usuario.username) if usuario else (
        'Sistema' if c.accion else 'Sin dato')
    clave = c.apikey
    proveedores = dict(PROVEEDOR_CHOICES)
    rotulos = dict(list(ConsumoTokenIA._meta.get_field('origen').choices) + list(consumo_usuarios.ACCIONES_EXTRA))
    costo = float(c.costo_usd) if c.costo_usd is not None else uso_ia.costo_fila(c)
    return {
        'id': c.pk, 'fecha': c.fecha, 'usuario': nombre, 'ventana': c.ventana or 'Sin ventana (sistema)',
        'uso': uso_ia.uso_de(c.origen, c.accion, c.unidad, c.modelo, c.ventana, c.rol_experto)[1],
        'accion': rotulos.get(c.accion or c.origen, c.accion or c.origen or 'Sin dato'),
        'especialista': uso_ia.nombre_especialista(c.rol_experto) if c.rol_experto else '',
        'modelo': c.modelo or 'Sin modelo',
        'clave': claves_defecto.nombre_seguro(clave.alias, proveedores.get(clave.proveedor, ''), clave.modelo,
                                              clave.descripcion) if clave else '',
        'marca': ((c.perfil.nombre_empresa or '').strip() if c.perfil_id else ''),
        'agente': c.agente.nombre if c.agente_id else '',
        'unidades': uso_ia.texto_unidades(uso_ia.medida_de_registro(c),
                                          uso_ia.uso_de(c.origen, c.accion, c.unidad, c.modelo, c.ventana, c.rol_experto)[1]),
        'costo': uso_ia.texto_usd(costo), 'estimado': c.costo_usd is None,
        'enviado': enviado, 'mensaje_usuario': limpiar(c.mensaje_usuario) if c.prompt_full else '',
        'recibido': limpiar(c.respuesta_full),
    }
