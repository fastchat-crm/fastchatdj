"""Reconstruye los índices FAISS de conocimiento de los agentes con la fragmentación nueva (700/100) y sin los
documentos desactivados. Por defecto solo muestra el plan; no escribe nada.

Uso (desde la raíz del proyecto, con el venv):
  python scripts/reconstruir_indices_rag.py                       vista previa de todos los agentes, no escribe
  python scripts/reconstruir_indices_rag.py --agente 12           vista previa de un agente
  python scripts/reconstruir_indices_rag.py --aplicar             respalda y reconstruye los que lo necesitan
  python scripts/reconstruir_indices_rag.py --aplicar --agente 12
  ... --respaldo-dir RUTA                                         otra carpeta de respaldos (por defecto
                                                                  /home/fastchat/respaldos/rag)

Qué revisa por agente activo:
- Conocimiento (`vectorstores/agente_<id>`): se reconstruye si algún fragmento supera 700 caracteres (fragmentación
  vieja de 2.000/200) o si contiene fragmentos de detalles desactivados o borrados. Con `--aplicar` copia antes la
  carpeta del índice (la versión publicada, sin enlaces) a `<respaldo-dir>/<fecha>/agente_<id>/` y después arma el
  índice nuevo con `DetalleAgentesAI.construir_indice` (mismas keys y el mismo orden que el guardado normal, cambio
  atómico). Los documentos del índice sin detalle (las correcciones humanas de `add_correction` y cualquier otro) se
  conservan tal cual y la vista previa los cuenta. Solo actualiza
  `vectorstore_path`; el contexto estático no se toca (puede ser un resumen del reproceso o un cambio del auditor).
  Cada reconstrucción llama al modelo de embeddings de la key del agente (costo bajo, pero
  de pago), con el permiso de la cuenta del agente (`ia_disponible.autorizar(..., CANAL_VECTORIZAR)`): con la key de
  la plataforma vale lo mismo que en el cron que vectoriza.
- Memoria (`agente_<id>_memoria`) y fuentes API (`agente_api_<id>`): solo se listan. La memoria guarda recuerdos
  sueltos que no se fragmentan; las fuentes API se rehacen solas al vencer su caché.
- Contexto estático: avisa si todavía contiene el texto de un detalle de texto desactivado (no lo cambia; se corrige
  al guardar el agente o con "Procesar").

Idempotente: un índice que ya cumple (fragmentos de 700 o menos y solo de detalles activos) se informa "al día" y no
se toca, así que correrlo dos veces no repite trabajo ni respaldos.

Salida: 0 bien; 1 error inesperado; 2 algún agente no se pudo reconstruir. Pruebas en
scripts/test_reconstruir_indices_rag.py.
"""
import argparse
import os
import shutil
import sys
from datetime import datetime

PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESPALDO_DIR = '/home/fastchat/respaldos/rag'


def preparar_django():
    sys.path.insert(0, PROYECTO)
    os.chdir(PROYECTO)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
    import django
    django.setup()


def leer_argumentos(argv):
    lector = argparse.ArgumentParser(description='Reconstruye los índices FAISS de conocimiento de los agentes.')
    lector.add_argument('--aplicar', action='store_true', help='Respaldar y reconstruir (sin esto, solo vista previa).')
    lector.add_argument('--agente', type=int, default=None, help='ID de un solo agente.')
    lector.add_argument('--respaldo-dir', default=RESPALDO_DIR, help='Carpeta de respaldos.')
    return lector.parse_args(argv)


class _EmbeddingsInertes:
    """Para leer un índice sin llamar a ningún proveedor: solo se lee el docstore, nunca se embebe."""

    def embed_documents(self, textos):
        raise RuntimeError('La vista previa no embebe.')

    def embed_query(self, texto):
        raise RuntimeError('La vista previa no embebe.')


def _ruta_media(relativa):
    from django.conf import settings
    return os.path.join(settings.MEDIA_ROOT, relativa) if relativa else ''


def revisar_indice(ruta, ids_activos):
    """Estado del índice: {'existe', 'fragmentos', 'max_chars', 'inactivos', 'correcciones', 'otros_sin_detalle',
    'conservar', 'necesita', 'motivo'}.

    Los documentos sin detalle_id (correcciones de feedback humano y cualquier otro) van en `conservar`: se
    agregan tal cual al reconstruir, nada se pierde en silencio.
    """
    from agents_ai.consultor.retrieval import _ruta_vectorstore_permitida
    from agents_ai.rag.indice_atomico import cargar_faiss
    from agents_ai.rag.vectorstore import TAMANO_FRAGMENTO
    from langchain_core.documents import Document

    estado = {'existe': False, 'fragmentos': 0, 'max_chars': 0, 'inactivos': 0, 'correcciones': 0,
              'otros_sin_detalle': 0, 'conservar': [], 'necesita': False, 'motivo': ''}
    if not ruta or not os.path.exists(os.path.join(ruta, 'index.faiss')):
        estado['motivo'] = 'sin índice'
        return estado
    if not _ruta_vectorstore_permitida(ruta):
        estado['motivo'] = 'ruta fuera del área permitida, no se lee'
        return estado
    vs, _ = cargar_faiss(ruta, _EmbeddingsInertes())
    if vs is None:
        estado['motivo'] = 'índice incompleto'
        return estado
    docs = list(vs.docstore._dict.values())
    estado['existe'] = True
    estado['fragmentos'] = len(docs)
    detalle_ids = [(d.metadata or {}).get('detalle_id') for d in docs]
    # Solo cuentan los fragmentos de documentos: las correcciones se conservan tal cual al reconstruir.
    estado['max_chars'] = max((len(d.page_content or '') for d, i in zip(docs, detalle_ids) if i is not None),
                              default=0)
    estado['inactivos'] = sum(1 for i in detalle_ids if i is not None and i not in ids_activos)
    sin_detalle = [d for d, i in zip(docs, detalle_ids) if i is None]
    estado['correcciones'] = sum(1 for d in sin_detalle if (d.metadata or {}).get('tipo') == 'correccion')
    estado['otros_sin_detalle'] = len(sin_detalle) - estado['correcciones']
    # Copias sin `id`: FAISS rechaza mezclar documentos con id y sin id ("Duplicate ids").
    estado['conservar'] = [Document(page_content=d.page_content, metadata=dict(d.metadata or {}))
                           for d in sin_detalle]
    motivos = []
    if estado['max_chars'] > TAMANO_FRAGMENTO:
        motivos.append(f'fragmentación vieja (máx. {estado["max_chars"]} caracteres)')
    if estado['inactivos']:
        motivos.append(f'{estado["inactivos"]} fragmento(s) de detalles desactivados')
    estado['necesita'] = bool(motivos)
    estado['motivo'] = '; '.join(motivos) if motivos else 'al día'
    return estado


def _contexto_con_bajas(agente):
    texto = agente.contexto_estatico or ''
    if not texto:
        return 0
    bajas = agente.detalleagentesai_set.filter(status=False, tipo=3).exclude(descripcion__isnull=True)
    return sum(1 for d in bajas if (d.descripcion or '').strip() and d.descripcion.strip() in texto)


def respaldar(ruta, destino_base, sello, agente_id):
    """Copia la versión publicada del índice (siguiendo el enlace) a <destino_base>/<sello>/agente_<id>/."""
    destino = os.path.join(destino_base, sello, f'agente_{agente_id}')
    if os.path.exists(destino):
        return destino
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    shutil.copytree(os.path.realpath(ruta), destino)
    return destino


def ejecutar(argv, salida=print):
    from agents_ai.memoria.rag_conversaciones import ruta_memoria_agente
    from crm.models import AgentesIA, DetalleAgentesAI, _claves_para_embeddings

    argumentos = leer_argumentos(argv)
    agentes = AgentesIA.objects.filter(status=True).order_by('id')
    if argumentos.agente is not None:
        agentes = agentes.filter(pk=argumentos.agente)
        if not agentes.exists():
            salida(f'No existe un agente activo con ID {argumentos.agente}.')
            return 2

    modo = 'APLICAR' if argumentos.aplicar else 'VISTA PREVIA (no escribe nada)'
    salida(f'Reconstrucción de índices RAG — {modo}')
    sello = datetime.now().strftime('%Y%m%d_%H%M%S')
    pendientes = reconstruidos = fallidos = 0

    for agente in agentes:
        activos = agente.detalleagentesai_set.filter(status=True, tipo__in=(2, 3))
        ids_activos = set(activos.values_list('id', flat=True))
        ruta = _ruta_media(agente.vectorstore_path)
        estado = revisar_indice(ruta, ids_activos)
        claves = _claves_para_embeddings(agente)
        clave_txt = (f'key #{claves[0].id} ({claves[0].get_proveedor_display()})' if claves
                     else 'sin key con embeddings')
        salida(f'\nAgente {agente.id} — {agente.nombre}')
        salida(f'  Conocimiento: {ruta or "(modo contexto estático, sin índice)"}')
        if estado['existe']:
            salida(f'    {estado["fragmentos"]} fragmentos, máx. {estado["max_chars"]} caracteres; '
                   f'{estado["correcciones"]} corrección(es) humana(s) y {estado["otros_sin_detalle"]} otro(s) '
                   f'sin detalle (se conservan); detalles activos: {len(ids_activos)}; {clave_txt}')
        if estado['existe']:
            from agents_ai.rag.indice_atomico import leer_manifiesto
            manifiesto = leer_manifiesto(ruta)
            salida('    Embeddings del índice: ' + (
                f'proveedor {manifiesto.get("proveedor")}, dimensión {manifiesto.get("dimension")}'
                if manifiesto.get('proveedor') is not None else 'sin manifiesto (índice anterior a este cambio)'))
        salida(f'    Estado: {estado["motivo"]}')
        memoria = ruta_memoria_agente(agente.id)
        if os.path.exists(os.path.join(memoria, 'index.faiss')):
            salida(f'  Memoria: {memoria} (no requiere reconstrucción)')
        if agente.vectorstore_enlaces_path:
            salida(f'  Fuentes API: {_ruta_media(agente.vectorstore_enlaces_path)} (se rehace al vencer su caché)')
        con_bajas = _contexto_con_bajas(agente)
        if con_bajas:
            salida(f'  Aviso: el contexto estático aún contiene {con_bajas} texto(s) desactivado(s); '
                   f'se corrige al guardar el agente o con "Procesar".')

        if not estado['necesita']:
            continue
        pendientes += 1
        if not argumentos.aplicar:
            salida('    Plan: respaldar y reconstruir (usa --aplicar).')
            continue
        if not claves:
            salida('    No se reconstruye: el agente no tiene una key con embeddings.')
            fallidos += 1
            continue
        copia = respaldar(ruta, argumentos.respaldo_dir, sello, agente.id)
        salida(f'    Respaldo: {copia}')
        detalles_archivo = agente.detalleagentesai_set.filter(status=True, tipo=2, archivo__isnull=False)
        detalles_texto = (agente.detalleagentesai_set.filter(status=True, tipo=3)
                          .exclude(descripcion__isnull=True).exclude(descripcion=''))
        from crm import ia_disponible
        with ia_disponible.autorizar(agente.perfil_id, canal=ia_disponible.CANAL_VECTORIZAR):
            nueva = DetalleAgentesAI.construir_indice(agente, detalles_archivo, detalles_texto,
                                                      extras=estado['conservar'])
        if not nueva:
            salida('    ERROR: no se pudo reconstruir (ver errores de entrenamiento del agente); el índice anterior '
                   'sigue publicado.')
            fallidos += 1
            continue
        from django.conf import settings
        AgentesIA.objects.filter(pk=agente.pk).update(
            vectorstore_path=os.path.relpath(nueva, settings.MEDIA_ROOT))
        despues = revisar_indice(nueva, ids_activos)
        salida(f'    Reconstruido: {despues["fragmentos"]} fragmentos, máx. {despues["max_chars"]} caracteres.')
        reconstruidos += 1

    salida(f'\nResumen: {pendientes} índice(s) por reconstruir, {reconstruidos} reconstruido(s), '
           f'{fallidos} con error.')
    return 2 if fallidos else 0


def main(argv):
    try:
        return ejecutar(argv)
    except Exception as exc:
        print(f'ERROR inesperado ({type(exc).__name__}): {str(exc)[:300]}')
        return 1


if __name__ == '__main__':
    preparar_django()
    sys.exit(main(sys.argv[1:]))
