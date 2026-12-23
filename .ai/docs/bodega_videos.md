# Bodega de videos

> Pedido del dueño (2026-12-06): "un módulo de bodega/documental donde guardes esos videos y poder copiar link o
> descargarlo, con la descripción para saber para qué sirve cada cosa, las autorizaciones."

Pantalla `/seguridad/bodega-videos/` del perfil Administrador: los videos demo y evidencias que piden Meta, TikTok,
LinkedIn y Google (YouTube) para aprobar la app, uno por permiso, con su descripción, guion, estado y el enlace listo
para pegar en la consola de la red o mandar a un revisor.

## 1. Archivos

| Archivo | Qué hace |
|---|---|
| `seguridad/models.py` → `VideoAutorizacion`, `ruta_video_autorizacion` | Modelo (hereda de `ModeloBase`, borrado lógico) y carpeta de subida |
| `seguridad/migrations/0012_videoautorizacion.py` | Crea la tabla (escrita a mano) |
| `seguridad/bodega_videos.py` | Lógica: filtros, sugerencias de permisos, enlace público, nombre de descarga, duración con ffprobe, formularios, marcas de ensayo y lectura de metadatos (§10) |
| `seguridad/funciones_bodega_videos.py` | `registrar_rechazo` y `registrar_reemplazo` (§10) |
| `seguridad/view_bodega_videos.py` | Vista por `action`, respuestas JSON |
| `templates/seguridad/bodega_videos/panel.html`, `_formulario.html` | Lista, ventana "Ver" y ventana del formulario (`modal-lg`) |
| `static/css/seguridad/bodega_videos.css`, `static/js/seguridad/bodega_videos.js` | Estilos (variables `--k-*` del tema Kuntur) y acciones |
| `scripts/agregar_menu_bodega_videos.py` | Entrada del menú (vista previa / `--aplicar` / `--revertir`) |
| `scripts/registrar_videos_existentes.py` | Carga inicial de los cuatro videos de `media/videos_meta/` (vista previa / `--aplicar`) |
| `seguridad/test_bodega_videos.py`, `seguridad/test_bodega_envio.py` | Pruebas (la segunda, las reglas de §10) |

## 2. Quién la abre

Solo un superusuario activo en el perfil Administrador, en GET y en POST, también por AJAX. La vista lo comprueba
además de `secure_module` (`_exigir_administrador`, igual que Conexiones de la plataforma). La ruta está en
`perfiles.PANTALLAS_SOLO_ADMINISTRATIVAS` y en el subtítulo "Conexiones de la plataforma" de
`etapas.SUBGRUPOS_MENU`, así que en el menú del Administrador aparece debajo de Conexiones. Desde la pantalla hay un
enlace a Conexiones de la plataforma; el enlace de vuelta desde Conexiones queda para el lote que tiene esos archivos.

## 3. Modelo `VideoAutorizacion`

`titulo`, `red` (meta, tiktok, linkedin, youtube, otro), `permisos` (texto libre separado por comas; se normaliza y
deduplica), `descripcion` (para qué sirve / qué muestra), `estado` (Ensayo, Listo para enviar, Enviado, Aprobado,
Rechazado, Reemplazado), `donde_se_usa` (p. ej. "TikTok › App review › Demo video"), `guion`, `notas_revisor`,
`archivo`, `nombre_original`, `peso_bytes`, `duracion_seg`. Quién lo subió es `usuario_creacion` (vacío en los que
registró el script: la lista dice "Script de carga").

`archivo`: `FileExtensionValidator(['mp4', 'mov', 'webm'])` + `FileMaxSizeInMbValidator(80)` (core/validadores.py; 80
"MB" de la casa = 80 000 KiB ≈ 81,9 MB). Además, la subida y el reemplazo comprueban los primeros bytes (caja `ftyp`
y similares de MP4/MOV, o la firma EBML de WebM), para que un HTML con extensión .mp4 no entre.

## 4. Archivo y enlace público

- Carpeta: `media/videos_autorizacion/<32 hex de secrets.token_hex(16)>/<nombre saneado>.<ext>`. El nombre pasa a
  ASCII, minúsculas y guiones bajos. Cada subida y cada reemplazo usan una carpeta nueva.
- nginx sirve `/media/` sin sesión y sin índice de carpetas: el enlace funciona para un revisor externo sin iniciar
  sesión y no se puede enumerar (128 bits al azar por carpeta).
- "Copiar enlace": `https://<dominio>/media/...`, con el dominio de `URL_GENERAL`/`BASE_URL_PRODUCCION`
  (`seguridad.conexiones.base_publica`); si no hay uno https válido, el del pedido.
- "Descargar": `<a download>` con nombre legible `<titulo-en-slug>-<red>.<ext>` (mismo origen).
- Dar de baja: `status=False`; el archivo **no** se borra y su enlace sigue funcionando.
- Reemplazar: el archivo nuevo queda en otra carpeta y el enlace cambia; el anterior se conserva en disco.
- Los videos de la carga inicial apuntan a su ruta de `media/videos_meta/<hash>/` sin moverlos.

## 5. Acciones (`action`)

| Método | `action` | Qué hace |
|---|---|---|
| GET | (ninguna) | La lista, con filtros `red`, `estado` y `q` (título, permisos, descripción, dónde se usa) |
| GET | `formulario` + `modo` (`subir`, `editar`, `reemplazar`) e `id` | HTML de la ventana en `{'html': ...}` |
| POST | `subir` | Crea el video (archivo + datos), lee peso y duración; con `reemplaza_a`, el elegido pasa a Reemplazado |
| POST | `editar` | Cambia datos (no el archivo); con `reemplaza_a`, igual que al subir |
| POST | `reemplazar` | Cambia solo el archivo (si el video está en un estado de envío, el archivo nuevo se revisa como en §10) |
| POST | `dar_de_baja` | Borrado lógico |

Errores: `{'error': True, 'message': ..., 'campos': {...}}` con 400/403/404/500. Cada cambio queda en la auditoría
(`core.funciones.log`). La duración sale de `ffprobe` (20 s de tope); si falla, queda vacía.

Sugerencias de permisos: `seguridad.permisos_meta.POR_NOMBRE`, `tiktok.oauth.PERMISOS`, `linkedin.oauth.PERMISOS` y
`youtube.oauth.PERMISOS`; la ventana muestra las de la red elegida y un `datalist` con todas.

## 6. Límites de subida

- Modelo: 80 MB (ver §3). El navegador lo comprueba antes de subir para no chocar con nginx.
- nginx: `client_max_body_size 100M` (servidor y `/media/`), por encima del límite del modelo.
- Django: `DATA_UPLOAD_MAX_MEMORY_SIZE` no cuenta los archivos; los que pasan de 2,5 MB van a un temporal en disco
  (`FILE_UPLOAD_MAX_MEMORY_SIZE` por defecto). No hace falta cambiar ajustes.

## 7. Despliegue

1. Copiar los archivos.
2. `cd /home/fastchat/fastchatdj && (set -a && . /etc/fastchatdj.env && set +a && venv/bin/python manage.py migrate seguridad 0012)`
3. Reiniciar el servicio web (lo hace el dueño).
4. `venv/bin/python scripts/agregar_menu_bodega_videos.py` (vista previa) y luego `--aplicar`.
5. `venv/bin/python scripts/registrar_videos_existentes.py` (vista previa) y luego `--aplicar`.

Ambos scripts con el entorno cargado igual que en el paso 2. El de carga inicial es idempotente: un archivo que ya tiene
fila (activa o dada de baja) no se vuelve a registrar.

## 8. Pruebas

```
DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
    /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_bodega_videos
```

Cubren acceso (solo superusuario en perfil Administrador), subida válida y rechazos por extensión, contenido y
tamaño, carpeta no adivinable, enlace absoluto, filtros, editar, reemplazar, dar de baja sin borrar el archivo, el
script idempotente con archivos simulados y que la migración coincide con el modelo.

## 9. Paginación (2026-12-10)

La lista se pagina en la base de a `bodega_videos.POR_PAGINA` (25) con el paginador del sistema
(`core.funciones.paginador` + `paginacion.html` arriba y abajo), conservando los filtros de red, estado y texto en `url_vars`; el total del encabezado es el del filtro.

## 10. Un ensayo nunca se manda como final (2026-12-23)

TikTok rechazó la app el 23-dic-2026: los videos enviados eran ensayos con rótulos «MANUAL CLIP GOES HERE»,
«[Rehearsal]» y «Ensayo» donde iban las grabaciones reales. Desde entonces:

**Regla en el servidor.** `ESTADOS_DE_ENVIO` = Listo para enviar, Enviado y Aprobado. Un video no entra en uno de esos
estados (al subirlo, al cambiarle el estado, al cambiarle título, descripción o guion estando ahí, o al reemplazar su
archivo estando ahí) si `motivos_de_ensayo` encuentra una marca (`MARCAS_DE_ENSAYO`: «MANUAL CLIP GOES HERE»,
«Rehearsal»/«[Rehearsal]», la palabra «Ensayo» —también `ensayo_…` en el nombre del archivo y «(ensayo)» en el
título—, «placeholder» y `modo=ensayo`) en:
- el título, la descripción, el guion o el nombre original del archivo (las notas del revisor no se revisan: cuentan
  el rechazo y el reemplazo);
- el archivo: `textos_del_archivo` lee con ffprobe las etiquetas (`title`, `comment`, `description`) y, si tiene,
  la pista de subtítulos con ffmpeg (20 s de tope cada uno; si no se puede leer, no aporta marcas).

El error va al campo Estado (o Archivo al reemplazar) con todos los motivos y «Graba el video final con los clips
reales y súbelo.». Ensayo, Rechazado y Reemplazado se pueden elegir siempre. Un video que ya estaba en un estado de
envío y no cambia de estado ni de textos se puede seguir editando (filas viejas). La regla vive en el formulario
(`_Campos.clean`, `ReemplazoForm._post_clean`); el script de registro usa la misma `motivos_de_ensayo`.

**Rechazo y reemplazo, sin migración.** No hay campo nuevo: el rechazo es `estado` = Rechazado y el reemplazo
`estado` = Reemplazado, con una nota fechada en `notas_revisor` de los dos videos:
`dd/mm/aaaa · Rechazado: <motivo>`, `dd/mm/aaaa · Reemplazado por el video n.º N «título» (antes estaba en «…»).` y
`dd/mm/aaaa · Reemplaza a el video n.º N «título», que estaba en «…».`. La lista muestra en cada fila las notas de
reemplazo. En la ventana de subir y de editar, «Reemplaza a» (opcional) ofrece los videos activos en Ensayo, Listo
para enviar, Enviado o Rechazado (no el mismo); tiene que ser de la misma red. La vista llama a
`funciones_bodega_videos.registrar_reemplazo` dentro de la misma transacción y audita con `log()` el cambio del
anterior. Un enlace con clave foránea (`reemplazado_por`) sí pediría migración; no se hizo.

**Grabadores** (fuera del repo, en `/home/fastchat/staging_diseno/`): `videos_redes/grabar_videos_redes.py` (TikTok,
LinkedIn, YouTube) y `videos_meta/grabar_videos.py` (Meta). Con `--final` (= `--real`) comprueban antes de abrir el
navegador los clips obligatorios y las cuentas (Meta: también conversación y comentarios) y, si falta algo, no graban
y lo listan en español; el final nunca lleva rótulos. El ensayo lleva la marca «ENSAYO · REHEARSAL — NOT FOR
SUBMISSION» en pantalla y `modo=ensayo` en los metadatos. Todos salen con subtítulos en inglés quemados y como pista
aparte. `videos_redes/registrar_videos_redes.py --rechazo "motivo" --aplicar` registra los finales y marca el ensayo
anterior como Rechazado y Reemplazado. Detalle en el README de cada carpeta.

Pruebas:
```
DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
    /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_bodega_envio
```

