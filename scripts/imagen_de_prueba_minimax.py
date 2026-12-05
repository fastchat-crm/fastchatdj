"""Imagen de prueba con MiniMax `image-01` para la pieza de prueba del Planificador. No usa Django ni la base de datos.

Uso:
  python scripts/imagen_de_prueba_minimax.py --archivo-clave /ruta/clave_minimax.txt \\
      --prompt "Taza de café sobre una mesa de madera, luz de mañana, sin texto" --proporcion 4:5 --salida /tmp/pieza.jpg
  python scripts/imagen_de_prueba_minimax.py --archivo-clave /ruta/clave_minimax.txt \\
      --prompt "$(cat /tmp/pedido_historia.txt)" --proporcion 9:16 --salida /tmp/historia.jpg

- La clave se lee de `--archivo-clave` como en `scripts/registrar_clave_ia.py`: archivo regular, sin enlaces,
  permisos 600 y hasta 4 KB. Nunca se imprime ni va al log.
- `--salida` no se pisa si ya existe (ni se sigue un enlace); para reemplazarla, `--sobrescribir`.
- `POST https://api.minimax.io/v1/image_generation` con `model=image-01`, `response_format=base64` y `n=1`
  (`staging_diseno/propuestas/proveedor_minimax.md`). No descarga URLs.
- `image-01` no ofrece 4:5: para `--proporcion 4:5` pide 3:4 y recorta al centro a 4:5 (lo que acepta el feed de
  Instagram); `1:1` va tal cual. `9:16` es la vertical de una historia de Instagram o Facebook: `image-01` la ofrece
  y va tal cual (720 × 1280). Guarda JPEG, o PNG si `--salida` termina en .png.
- Un solo intento con tiempo de espera (10 s para conectar y 120 s para responder): no reintenta.
- Imprime solo `OK <ancho>x<alto> <salida>` o `ERROR <tipo> <código>`; sale con 0 o 1.
"""
import argparse
import base64
import binascii
import errno
import io
import os
import stat
import sys

import requests

URL = 'https://api.minimax.io/v1/image_generation'
MODELO = 'image-01'
TIEMPO = (10, 120)
MAXIMO_BYTES = 20 * 1024 * 1024
TAMANO_MAXIMO_CLAVE = 4096
PEDIDO = {'4:5': '3:4', '1:1': '1:1', '9:16': '9:16'}
RELACION = {'4:5': (4, 5), '1:1': (1, 1), '9:16': (9, 16)}
ERRORES = {1002: 'cuota', 1004: 'autenticacion', 1008: 'saldo', 1026: 'contenido', 2013: 'parametros',
           2049: 'autenticacion'}


class ErrorImagen(Exception):
    def __init__(self, tipo, codigo=''):
        super().__init__(f'{tipo} {codigo}'.strip())
        self.tipo, self.codigo = tipo, codigo


def leer_clave(ruta):
    """Clave del archivo `ruta` con la misma lógica de `scripts/registrar_clave_ia.py`: abre sin seguir enlaces y
    revisa el archivo ya abierto (regular, permisos 600, hasta 4 KB, una línea sin espacios)."""
    try:
        descriptor = os.open(ruta, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ErrorImagen('clave', 'enlace')
        raise ErrorImagen('clave', 'no_existe' if exc.errno == errno.ENOENT else 'no_se_abre')
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ErrorImagen('clave', 'no_regular')
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise ErrorImagen('clave', 'permisos_no_600')
        if info.st_size > TAMANO_MAXIMO_CLAVE:
            raise ErrorImagen('clave', 'demasiado_grande')
        datos = os.read(descriptor, TAMANO_MAXIMO_CLAVE + 1)
    finally:
        os.close(descriptor)
    if len(datos) > TAMANO_MAXIMO_CLAVE:
        raise ErrorImagen('clave', 'demasiado_grande')
    try:
        clave = datos.decode('utf-8').strip()
    except UnicodeDecodeError:
        raise ErrorImagen('clave', 'no_utf8')
    if not clave:
        raise ErrorImagen('clave', 'vacia')
    if any(caracter.isspace() or not caracter.isprintable() for caracter in clave):
        raise ErrorImagen('clave', 'formato')
    return clave


def pedir(clave, prompt, proporcion, cliente=requests):
    """Bytes de la imagen que devuelve MiniMax (base64 decodificado) o ErrorImagen."""
    cuerpo = {'model': MODELO, 'prompt': (prompt or '')[:1500], 'aspect_ratio': PEDIDO[proporcion],
              'response_format': 'base64', 'n': 1}
    try:
        respuesta = cliente.post(URL, headers={'Authorization': f'Bearer {clave}', 'Content-Type': 'application/json'},
                                 json=cuerpo, timeout=TIEMPO, allow_redirects=False)
    except requests.Timeout:
        raise ErrorImagen('tiempo')
    except requests.RequestException:
        raise ErrorImagen('red')
    if respuesta.status_code != 200:
        raise ErrorImagen('http', respuesta.status_code)
    try:
        datos = respuesta.json() or {}
    except ValueError:
        raise ErrorImagen('respuesta', 'no_json')
    codigo = (datos.get('base_resp') or {}).get('status_code')
    if codigo not in (0, None):
        raise ErrorImagen(ERRORES.get(codigo, 'minimax'), codigo)
    imagenes = (datos.get('data') or {}).get('image_base64') or []
    if not imagenes:
        fallidas = (datos.get('metadata') or {}).get('failed_count')
        raise ErrorImagen('contenido' if fallidas else 'respuesta', 'bloqueada' if fallidas else 'sin_imagen')
    if len(imagenes[0]) > MAXIMO_BYTES * 4 // 3 + 4:
        raise ErrorImagen('respuesta', 'demasiado_grande')
    try:
        return base64.b64decode(imagenes[0])
    except (binascii.Error, ValueError):
        raise ErrorImagen('respuesta', 'base64')


def recortar(imagen, relacion):
    """Recorte al centro a la relación pedida, redondeando hacia el lado que Instagram acepta (ancho/alto >= 4/5)."""
    ancho_rel, alto_rel = relacion
    ancho, alto = imagen.size
    if ancho * alto_rel > alto * ancho_rel:
        nuevo = -(-alto * ancho_rel // alto_rel)
        x = (ancho - nuevo) // 2
        return imagen.crop((x, 0, x + nuevo, alto))
    nuevo = ancho * alto_rel // ancho_rel
    y = (alto - nuevo) // 2
    return imagen.crop((0, y, ancho, y + nuevo))


def guardar(contenido, proporcion, salida, sobrescribir=False):
    """Recorta, codifica y escribe la imagen. Nunca sigue un enlace en `salida` y, sin `sobrescribir`, no pisa un
    archivo que ya exista."""
    from PIL import Image
    try:
        imagen = Image.open(io.BytesIO(contenido))
        imagen.load()
    except Exception:
        raise ErrorImagen('respuesta', 'imagen_ilegible')
    imagen = recortar(imagen.convert('RGB'), RELACION[proporcion])
    datos = io.BytesIO()
    if salida.lower().endswith('.png'):
        imagen.save(datos, 'PNG')
    else:
        imagen.save(datos, 'JPEG', quality=92, optimize=True)
    try:
        if sobrescribir:
            descriptor = os.open(salida, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), 0o644)
            archivo = os.fdopen(descriptor, 'wb')
        else:
            archivo = open(salida, 'xb')
    except FileExistsError:
        raise ErrorImagen('archivo', 'ya_existe')
    except OSError as exc:
        raise ErrorImagen('archivo', 'enlace' if exc.errno == errno.ELOOP else 'no_se_escribe')
    with archivo:
        archivo.write(datos.getvalue())
    return imagen.size


def main(argumentos=None, cliente=requests, salida_texto=print):
    parser = argparse.ArgumentParser(description='Imagen de prueba con MiniMax image-01 (sin base de datos).')
    parser.add_argument('--archivo-clave', required=True)
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--proporcion', choices=sorted(PEDIDO), default='4:5')
    parser.add_argument('--salida', required=True)
    parser.add_argument('--sobrescribir', action='store_true')
    opciones = parser.parse_args(argumentos)
    try:
        clave = leer_clave(opciones.archivo_clave)
        if not opciones.sobrescribir and os.path.lexists(opciones.salida):
            raise ErrorImagen('archivo', 'ya_existe')
        ancho, alto = guardar(pedir(clave, opciones.prompt, opciones.proporcion, cliente), opciones.proporcion,
                              opciones.salida, opciones.sobrescribir)
    except ErrorImagen as error:
        salida_texto(f'ERROR {error.tipo} {error.codigo}'.strip())
        return 1
    except OSError as error:
        salida_texto(f'ERROR archivo {type(error).__name__}')
        return 1
    salida_texto(f'OK {ancho}x{alto} {opciones.salida}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
