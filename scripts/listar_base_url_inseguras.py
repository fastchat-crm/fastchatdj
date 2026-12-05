"""SOLO LECTURA: claves de IA cuya base_url hoy no pasaría el control de destino (http sin https, o que resuelve a una
dirección interna). Imprime solo conteos e ids, nunca la URL. No escribe nada.

  cd /home/fastchat/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && \\
      venv/bin/python scripts/listar_base_url_inseguras.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fastchatdj.settings')
import django  # noqa: E402

django.setup()

from agents_ai.providers.base import _ollama_local_del_administrador  # noqa: E402
from core.red_segura import DestinoBloqueado, resolver_destino_seguro  # noqa: E402
from crm.models import ApiKeyIA  # noqa: E402


def revisar():
    grupos = {'sin_https': [], 'interna': [], 'no_resuelve': [], 'ollama_admin_exceptuada': []}
    for clave in ApiKeyIA.objects.filter(status=True).exclude(base_url='').exclude(base_url__isnull=True).only(
            'id', 'base_url', 'proveedor').order_by('id'):
        if clave.proveedor == 8 and _ollama_local_del_administrador(clave.base_url):
            grupos['ollama_admin_exceptuada'].append(clave.id)
            continue
        if not clave.base_url.lower().startswith('https://'):
            grupos['sin_https'].append(clave.id)
        try:
            resolver_destino_seguro(clave.base_url)
        except DestinoBloqueado as ex:
            grupos['no_resuelve' if 'No se pudo resolver' in str(ex) else 'interna'].append(clave.id)
    return grupos


if __name__ == '__main__':
    for nombre, ids in revisar().items():
        print(f'{nombre}: {len(ids)} ids={ids}')
