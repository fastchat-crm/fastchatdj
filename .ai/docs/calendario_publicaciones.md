# Calendario de publicaciones

`/publicaciones/calendario/` (menú: Mensajes y publicaciones › Calendario de publicaciones). Pedido del dueño del
6-dic-2026: «vista calendario de publicaciones, en una URL aparte, para ver publicaciones, reels, todo eso, pero en
calendario de lo que está real».

## Qué muestra

Lo que ya salió en las cuentas del cliente, publicado desde MensajerIA o directo en la red: publicaciones, carruseles,
reels, videos e historias de Instagram, Facebook, TikTok, YouTube y LinkedIn. Semana (la de entrada) o mes, con el mismo
calendario que el Planificador (`whatsapp/calendario_semana.py`, `templates/whatsapp/calendario/`). La tarjeta lleva el
ícono de la red, la hora en que salió, el texto corto, la miniatura, las cifras guardadas (reacciones, comentarios,
vistas; las que la red no da no salen), el tipo en la píldora y la insignia «Desde MensajerIA» si salió del Planificador.

- Filtros: red (las cinco siempre a la vista; la que no tiene cuentas sale atenuada con «Sin conectar»), cuenta y tipo.
- Clic: en Instagram y Facebook (si el rol abre sus comentarios) abre la ventana «Publicación y comentarios» de
  Publicaciones (`whatsapp/comentarios/_ventana.html`, la misma, no una copia); si no, abre la publicación en la red, o
  la pantalla de publicaciones de esa red si no hay enlace.
- Enlaces cruzados: «Ver lo publicado» en el calendario del Planificador, «Ver en calendario» en la barra de
  Publicaciones y, desde aquí, «Ver en lista» y «Ir al Planificador».

## De dónde salen los datos

Nunca se llama a una red al pintar (el servidor va cargado). Todo pasa por UNA función,
`whatsapp/calendario_publicaciones.publicaciones_de_rango(usuario, desde, hasta, filtros)`, con consultas fijas:

1. `MetricaPublicacionDia` (colector nocturno, ver `metricas_diarias.md`): la última foto de cada publicación con
   `publicada_en` en el rango.
2. `PublicacionImportada` (historial importado, ver `historial_publicaciones.md`, desde 2026-12-07): lo de antes de
   esos 90 días con su fecha y hora original y su tipo (Instagram guarda `superficie:formato`, así un carrusel o un
   reel viejo salen como tales); lo que ya trajo el colector no se repite.
3. `HistoriaSocial`: historias de Instagram y Facebook (se copian cada hora).
4. `DestinoPublicacion` publicados del Planificador (`publicada_en`, `id_externo`, `enlace_publicado`).

La misma publicación en dos fuentes sale una vez: se une por red e `id_externo` y, si no, por enlace. Manda el
colector en cifras y miniatura; el Planificador pone su título, su tipo (sabe si es carrusel) y la insignia.

Datos que faltan hoy:
- Antigüedad: el colector guarda 90 días de publicaciones (`DIAS_PUBLICACION`); lo anterior sale del historial importado
  (si la cuenta ya lo trajo; ver los límites por red en `historial_publicaciones.md`).
- Tipos: Instagram entrega `media_product_type` (FEED, REELS, STORY), así que un carrusel publicado fuera de MensajerIA
  sale como «Publicación»; Facebook se guarda todo como «publicacion» (sin distinguir reels ni videos); TikTok y
  YouTube, como «video». Las historias de Instagram que no copió el servicio horario no aparecen.
- Hora: el colector guarda la fecha y hora completas (`publicada_en`). Una fila sin `publicada_en` no se puede ubicar
  y no se muestra (no se inventa la hora).
- Cifras de historias: no se guardan.
- Unión: si una red devuelve al publicar un id distinto del que entrega al listar (p. ej. id de foto contra id de
  publicación en Facebook), se intenta por enlace; si tampoco coincide, la misma publicación podría salir dos veces.

## Enchufar el historial importado

Cuando el lote «importar historial de publicaciones» publique su modelo y su consulta paginada, cambiar `_del_colector`
(o sumarle la nueva fuente antes de `unir`) dentro de `publicaciones_de_rango`. La vista y las plantillas no cambian:
solo reciben los ítems (`red`, `cuenta_id`, `id_externo`, `tipo`, `momento`, `texto`, `enlace`, `miniatura`,
`me_gusta`, `comentarios`, `vistas`, `desde_mensajeria`).

## Permisos y alcance

Mismos que Publicaciones: `bandeja.con_guardia` con `/publicaciones/` o, sin ella, la primera pantalla de publicaciones
por red que abra el rol. Cuentas: `sesiones_vista_completa` (dueño, supervisor o superusuario) de las redes cuya
pantalla abre el rol (TikTok, que no tiene pantalla de publicaciones, con `/tiktok/sesiones/`).

## Menú

`seguridad.etapas.ENTRADA_CALENDARIO_PUBLICACIONES` (orden 4, junto a Publicaciones). En producción:
`python scripts/agregar_menu_calendario_publicaciones.py` (vista previa), `--aplicar` (respalda y aplica) y
`--revertir RESPALDO`. Solo a los roles que ya tienen `/publicaciones/`; no da acceso nuevo. No necesita migración.

## Código y pruebas

`whatsapp/view_calendario_publicaciones.py`, `whatsapp/calendario_publicaciones.py`,
`whatsapp/templates/whatsapp/publicaciones/calendario.html`, `templates/whatsapp/calendario/*`,
`static/css/whatsapp/calendario_semana.css`. Pruebas: `whatsapp/test_calendarios.py`.
