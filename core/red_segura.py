"""Llamadas HTTP a URLs que configura el usuario, con protección contra SSRF.

`peticion_segura(metodo, url, **kwargs)` reemplaza a `requests.request` en todos los lugares donde la URL la escribe
un usuario: el paso HTTP del flujo (y su "Probar"), las herramientas HTTP de los agentes, los webhooks de las
automatizaciones, los webhooks salientes y los webhooks de fin de conversación.

- Solo http y https, con nombre de host.
- Resuelve el DNS ANTES de llamar y rechaza el destino si alguna de sus IP es privada, de loopback, link-local
  (incluida la de metadatos 169.254.169.254), del espacio compartido 100.64.0.0/10, reservada, multicast o sin
  especificar, también si es una IPv4 mapeada en IPv6.
- Fija la IP resuelta: la conexión va a esa IP (el `Host` y el SNI/certificado siguen siendo los del nombre), así que un
  DNS que cambie entre la validación y la conexión (DNS rebinding) no lleva a otra IP.
- `allow_redirects=False` siempre: una redirección no puede llevar a una dirección interna.
- No usa proxies del entorno (`trust_env=False`), para que la IP fijada sea la que realmente se conecta.
"""
import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter

HOSTS_BLOQUEADOS = {'localhost', 'localhost.localdomain', 'metadata.google.internal', 'metadata'}
IP_METADATOS = {ipaddress.ip_address('169.254.169.254'), ipaddress.ip_address('fd00:ec2::254')}
REDES_INTERNAS_EXTRA = (ipaddress.ip_network('100.64.0.0/10'),)


class DestinoBloqueado(requests.exceptions.InvalidURL):
    """La URL apunta a una dirección interna o no es válida. Es un `requests.RequestException` (y un `ValueError`), así
    que lo atrapan los mismos `except` que ya manejaban los errores de red."""


def ip_prohibida(ip) -> bool:
    ip = ipaddress.ip_address(ip)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip in IP_METADATOS or any(ip in red for red in REDES_INTERNAS_EXTRA if red.version == ip.version)
            or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified)


def resolver_destino_seguro(url, permitir_sin_resolver=False):
    """Devuelve (host, ip) con la IP a la que hay que conectarse, o lanza DestinoBloqueado.

    `permitir_sin_resolver=True` (validación al guardar un formulario) acepta un host que hoy no resuelve y devuelve
    (host, None): no se puede decir que sea interno. La llamada real vuelve a validar."""
    partes = urlsplit(url or '')
    if partes.scheme not in ('http', 'https'):
        raise DestinoBloqueado('Solo se permiten URLs http o https.')
    host = (partes.hostname or '').strip().lower().rstrip('.')
    if not host:
        raise DestinoBloqueado('La URL no tiene un nombre de host válido.')
    if host in HOSTS_BLOQUEADOS:
        raise DestinoBloqueado(f'Destino bloqueado por seguridad: {host}')
    try:
        puerto = partes.port or (443 if partes.scheme == 'https' else 80)
    except ValueError:
        raise DestinoBloqueado('El puerto de la URL no es válido.')
    try:
        infos = socket.getaddrinfo(host, puerto, proto=socket.IPPROTO_TCP)
    except Exception:
        if permitir_sin_resolver:
            return host, None
        raise DestinoBloqueado(f'No se pudo resolver el host: {host}')
    ips = []
    for info in infos:
        direccion = info[4][0].split('%', 1)[0]
        try:
            ipaddress.ip_address(direccion)
        except ValueError:
            continue
        if ip_prohibida(direccion):
            raise DestinoBloqueado(f'Destino bloqueado por seguridad (dirección interna): {host}')
        ips.append(direccion)
    if not ips:
        raise DestinoBloqueado(f'No se pudo resolver el host: {host}')
    return host, ips[0]


class _AdaptadorIpFija(HTTPAdapter):
    """Conecta a la IP ya validada conservando el nombre en `Host` y en el SNI/verificación del certificado."""

    def __init__(self, host, ip, **kwargs):
        self._host = host
        self._ip = ip
        super().__init__(**kwargs)

    def init_poolmanager(self, *args, **kwargs):
        kwargs['server_hostname'] = self._host
        kwargs['assert_hostname'] = self._host
        return super().init_poolmanager(*args, **kwargs)

    def send(self, request, **kwargs):
        partes = urlsplit(request.url)
        destino = f'[{self._ip}]' if ':' in self._ip else self._ip
        if partes.port:
            destino += f':{partes.port}'
        request.headers['Host'] = partes.netloc.rsplit('@', 1)[-1]
        request.url = urlunsplit((partes.scheme, destino, partes.path, partes.query, partes.fragment))
        return super().send(request, **kwargs)


def peticion_segura(metodo, url, **kwargs):
    host, ip = resolver_destino_seguro(url)
    kwargs['allow_redirects'] = False
    kwargs.setdefault('timeout', (5, 15))
    with requests.Session() as sesion:
        sesion.trust_env = False
        adaptador = _AdaptadorIpFija(host, ip)
        sesion.mount('http://', adaptador)
        sesion.mount('https://', adaptador)
        return sesion.request(metodo, url, **kwargs)
