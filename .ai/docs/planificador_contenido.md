# Planificador de contenido (Contenido › Planificador)

Lote 1 (27-nov-2026): piezas hechas a mano con imagen y texto para Facebook (feed y fotos) e Instagram (feed), aprobación por
pieza y una tarea cada 5 minutos que las publica solas. La IA que propone el plan, las imágenes generadas, las historias
y el video llegan en los lotes 2 a 4 (diseño: `staging_diseno/propuestas/planificador_ia.md`).

## 1. Archivos

| Archivo | Qué hace |
|---|---|
| `whatsapp/models.py` | `PlanContenido`, `PublicacionProgramada` (la pieza), `DestinoPublicacion` (una fila por red y cuenta), `TONOS_CONTENIDO` y `ruta_medio_planificador` |
| `whatsapp/migrations/0075_planificador_contenido.py` | Las cuatro tablas (con la M2M de cuentas del plan). SQL equivalente: `staging_diseno/lote_planificador_1_migracion.sql` |
| `whatsapp/migrations/0080_mediopublicacion_carrusel.py` | Tabla `MedioPublicacion` (imágenes del carrusel) y el tipo `carrusel` en `PublicacionProgramada.tipo` (§ 11) |
| `whatsapp/planificador.py` | Reglas de la pieza: alcance, cuentas destino, quién aprueba, revisión antes de publicar, huella, tolerancia, JPEG, formulario y cambios de estado |
| `whatsapp/planificador_publicar.py` | La tarea: reserva, tolerancia, Facebook, Instagram en dos fases, conciliación, reintentos, cupo, limpieza de medios |
| `whatsapp/semaforo_publicaciones.py` | Semáforo de la pieza (reglas puras, mismo `Semaforo` y clases `cs-*` de las campañas) |
| `whatsapp/view_planificador.py` | La pantalla `/publicaciones/planificador/` (GET por pestañas y POST de acciones) |
| `templates/whatsapp/planificador/` | `planificador.html` (con las ventanas modales `#pl-modal-pieza`, el formulario, y `#pl-modal-ver`, el detalle en el tablero) y los parciales `_chip`, `_panel` (solo el detalle; con `en_modal=True` sale como contenido del modal), `_medios` (imagen, carrusel, historia o video de la pieza, con Fancybox), `_form` (el contenido del modal) y `_acciones` |
| `static/css/whatsapp/planificador.css`, `static/js/whatsapp/planificador.js` | Estilos (más `campanas_semaforo.css`), la confirmación de Descartar, la ventana modal del formulario, el modal del detalle y Fancybox |
| `cron_jobs/publicar_programadas.py` | Envoltorio de la tarea para cron (ver `cron_jobs/README.md`) |
| `meta/instagram.py` | `crear_contenedor`, `estado_contenedor`, `publicar_contenedor`, `enlace_media` y `cupo_publicacion` (ver `meta/README.md`) |
| `scripts/agregar_menu_planificador.py` | Pone la entrada en el menú de producción (vista previa, `--aplicar` con respaldo, `--revertir`) |
| `whatsapp/test_planificador.py` | Pruebas (§ 9) |
| `whatsapp/test_planificador_carruseles.py` | Pruebas de los carruseles (§ 11) |
| `whatsapp/migrations/0081_reel_video.py` | Campos de video de la pieza (`video`, `duracion_seg`, `formato`, `guion`, `musica`) y la tabla `TrabajoVideo` (§ 12) |
| `whatsapp/reel.py`, `whatsapp/reel_cola.py` | Armado del reel con ffmpeg y su cola (§ 12) |
| `whatsapp/reel_clip.py` | Escena del reel en video con IA (MiniMax H3): pedir, consultar desde el cron, descargar y limpiar (§ 12b) |
| `cron_jobs/armar_reels.py` | Envoltorio de la cola de reels para cron, con la limpieza de los MP4 (§ 12) |
| `templates/whatsapp/planificador/_reel.html` | Estado del video, vista previa por fotogramas y "esto es lo que pasará al armar" (§ 12) |
| `whatsapp/test_planificador_reels.py` | Pruebas de los reels (§ 12) |
| `whatsapp/test_reel_clip.py` | Pruebas de la escena en video con IA, con un armado real de ffmpeg y un clip `testsrc` (§ 12b) |

## 2. Modelos

Los tres heredan de `ModeloBase`: Descartar es `status=False`.

- **PlanContenido**: nombre, objetivo, periodo, cuentas por defecto (M2M a `SesionWhatsApp`), piezas por semana, tipos,
  tono (`TONOS_CONTENIDO`, iguales a `AgentesIA.TONO_CHOICES`; lo verifica una prueba), imágenes (ia, propias, ideas),
  estado y datos de la IA. En el lote 1 solo existe la tabla: las piezas a mano quedan sin plan.
- **PublicacionProgramada**: tipo (publicación, historia, reel; se publican `publicacion` e `historia`, § 10), título
  (interno, no se publica), texto, enlace, imagen, idea de imagen, `datos_ia`, `generado_con_ia`, estado,
  `programada_para`, quién aprobó y cuándo, `huella_aprobada` y `motivo_error`. Índice `(estado, programada_para)`.
- **DestinoPublicacion**: pieza, cuenta (`SesionWhatsApp` de proveedor `instagram` o `messenger`), red, estado
  (pendiente, publicando, publicada, error, revisar), reintentos (`proximo_intento`, `intentos` fallidos,
  `max_intentos` = 3), reserva (`bloqueado_hasta`, `bloqueado_por` = host:pid), ids de Graph (`id_contenedor`,
  `id_externo`, `enlace_publicado`), `publicada_en`, `ultimo_intento` y el error (`error_codigo`, `error_detalle`,
  siempre sin tokens). Únicos parciales: `(publicacion, sesion)` con `status` y `(red, id_externo)` cuando hay id.
  Índice parcial `(estado, proximo_intento)` con `status` para la cola.

El video del reel (`['mp4','mov']`, validador de 100 MB), su guion y su música están en el modelo desde la migración
0081 (§ 12).

**Imagen**: `ImageField` con `FileExtensionValidator(['jpg','jpeg','png','webp'])` y `validate_file_size_20mb`. El
formulario valida con los validadores del modelo (`clean_fields` sobre el campo), rechaza las de más de 40 megapíxeles
antes de decodificarlas y la convierte a JPEG de hasta 1080 px de ancho y menos de 8 MB (`planificador.convertir_jpeg`,
corrige la orientación EXIF y aplana la transparencia). El texto se guarda con saltos de línea `\n`. Se guarda en `media/planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.jpg`: Meta la descarga por URL
pública (`BASE_URL_PRODUCCION` + `/media/...`), así que el nombre no se puede adivinar y nginx no lista la carpeta.

## 3. Estados y semáforo

| Pieza | Color | Cuándo |
|---|---|---|
| Borrador | gris | creada o editada; falta aprobar |
| Programada | verde; amarillo si una cuenta no está conectada o la tarea la pospuso sin gastar intento | aprobada; sale a su hora |
| Publicando | amarillo ("Intento 2 de 3 a las 10:15") | la tarea la tomó, alguna red ya salió o espera un reintento |
| Publicada | verde | todas sus redes salieron |
| Error | rojo, con el motivo por red ("Instagram (…): … En Facebook sí salió.") | ninguna red pendiente y alguna con error o para revisar |

Cada destino lleva su color (`semaforo_publicaciones.color_destino`). `recalcular` deja el estado de la pieza según
sus destinos después de cada pasada.

## 4. Pantalla `/publicaciones/planificador/`

Dos vistas con un conmutador "Tablero | Calendario" (28-nov-2026, pedido del dueño: "esos tabs muestran lo mismo,
solo es cambio de estados"; reemplazó las pestañas Plan, Piezas, Aprobación y Publicadas). El 3-dic-2026 el dueño dijo
del tablero de columnas "terrible esta UX, no se entiende": la alerta azul, el resumen y las columnas repetían los
mismos números, los borradores vencidos salían como "por aprobar" y los errores no decían qué hacer. Se rehízo así:

- **Cabecera**: los tres pasos (Crea con IA o a mano → Revisa y aprueba → Sale sola a su hora) y, a la derecha,
  "Crear con IA" en azul (abre `#pl-modal-pieza` con `nueva=1&ia=1`) y "Nueva pieza" en gris. Quien no tiene vista
  completa de ninguna cuenta (`ia_posible` falso) solo ve "Nueva pieza", en azul.
- **Tablero** (`pestana=tablero`, la de entrada): pestañas de la plantilla (`nav nav-tabs pl-pestanas`, enlaces, no
  JavaScript) por lo que toca hacer, cada una con su número: **Para revisar** (borradores con la hora por delante;
  número azul), **Necesitan arreglo** (piezas con error y borradores cuya hora ya pasó: `programada_para <= ahora`,
  la misma regla de la revisión; número rojo), **Programadas**, **Publicándose** (solo si hay o está elegida) y
  **Publicadas**. Las define `condicion_pestana`; el parámetro es `estado` (`revisar`, `arreglar`, `programada`,
  `publicando`, `publicada`) y los de antes siguen (`borrador` → revisar, `error` → arreglar). Sin `estado` entra en
  la primera con piezas, en ese orden. Cada pestaña es una lista en rejilla paginada de a 24 (`pagina`), con buscar,
  red y tipo dentro de la pestaña; vacía, dice qué falta ("No hay borradores esperando tu aprobación. Crea uno con IA
  o a mano."). Ya no hay alerta "N piezas esperan tu aprobación", ni resumen, ni columnas, ni franja (`_fila.html` se
  borró). Cada tarjeta trae su acción: Para revisar, "Revisar y aprobar" (abre el detalle en el modal, con la revisión
  antes de publicar y Aprobar), "Editar" y "Editar con IA"; un borrador vencido, "Falta corregir: La hora ya pasó" y
  "Corregir"; Programada, "Ver" y "Editar"; Con error, una línea por red que falló ("Instagram · @cuenta: Falta un
  permiso", el detalle que respondió Meta y, si es un permiso, "Revisar permisos", que lleva a la cuenta en
  Conexiones), "En Facebook sí salió." por la red que salió, los intentos y "Reintentar" con la regla de siempre. Por
  cada red donde ya salió (aunque la pieza siga publicando o tenga error en otra red; nunca en borradores ni
  programadas): "Ver en Instagram/Facebook" (`enlace_publicado` solo si empieza con `https://`, en otra pestaña con
  `rel="noopener noreferrer"`) y "Comentarios" (`/comentarios/<red>/?criterio=<id en la red>&sesion=<cuenta>`, solo si
  hay id, la cuenta es de su vista completa y su rol abre los comentarios de esa red; con dos redes, "Comentarios en
  <red>"); el detalle repite esos enlaces por red con la fecha en que salió y el id en la red. Un conteo por pestaña y
  una consulta para la lista (con sus destinos), sin una por tarjeta. En celular las pestañas se desplazan en
  horizontal y buscar, red y tipo quedan plegados tras "Buscar y filtrar". Los avisos globales de notificaciones e
  instalar la app (`pwa/`) siguen saliendo encima: son de todo el sitio.
- **Lista por fecha y avisos** (4-dic-2026, el dueño: "feo diseño desbalanceado", "no se ve fecha creación ni fecha
  para publicar", y que desde Publicaciones y el Panel se avise lo planificado sin publicar): cada pestaña es una
  lista, una pieza por fila, ordenada por la hora de publicar; a la izquierda "Publicar" con el día, la hora y cuánto
  falta o hace cuánto (`cuando_relativo`), en rojo si está vencida, azul si está programada y verde si salió; bajo el
  título, "Creada <día · hora> por <persona>". El formulario pide `MARGEN_APROBAR_MINUTOS` (5) de margen: al guardar,
  la pieza vuelve a borrador y hay que aprobarla antes de su hora. Guardar desde el tablero vuelve a Para revisar con
  el detalle abierto (`_volver(..., abrir=True)`) para aprobar en el acto. "Revisar permisos" abre
  `/whatsapp/sesiones/?revisar=<id>#cuenta-<id>`: `permisos_cuenta.js` marca esa tarjeta y pulsa "Verificar ahora".
  Publicaciones (`view_publicaciones_unificadas.pendientes_planificador`) avisa arriba cuántas piezas planificadas
  no han salido (para revisar, por arreglar, programadas) con "Ir al planificador" en la pestaña más urgente; el Panel
  (`seguridad/view_index._publicaciones_atender` → `view_planificador.para_atender`) muestra a los administrativos
  una franja roja y, una vez por sesión del navegador, un modal con las 5 más recientes de Necesitan arreglo y
  "Atender" en cada una.
- **Cambiar hora y comprobar permisos en la tarjeta** (4-dic-2026, el dueño: "si es solo la hora, editar cambiar hora
  rápido debería tener" y "el probar debería mostrarme aquí las cosas que me faltan"): una pieza vencida que se puede
  tocar trae "Cambiar hora" (`<details>` sin JavaScript; azul si lo único que falta es la hora) con la hora sugerida
  (dentro de una hora, al cuarto siguiente) y "Guardar y aprobar" o "Solo guardar": POST `cambiar_hora`
  (`planificador.cambiar_hora`), con el mismo margen del formulario, deja la pieza en borrador con los destinos en
  la cola (conserva el contenedor: el contenido no cambió) y, con `aprobar=1`, la aprueba con la regla de siempre. No
  sale si alguna red ya publicó. En las piezas con error de permiso, "Comprobar permisos ahora" hace POST
  `comprobar_permisos` (`planificador.comprobar_permisos`, solo lectura: `permisos_de_cuenta(forzar=True)` por
  cuenta, con el freno de siempre) y pinta en la tarjeta, por cuenta, "Listo para publicar", "Falta activar: …" o "No
  se pudo verificar"; si todo está listo, abre "Cambiar hora". "Abrir en Conexiones" queda como enlace.
- **Aprobar en el mismo paso, Publicar ahora y el medio de cada fila** (4-dic-2026, el dueño: "¿por qué le das día y
  hora si le pides aprobar?", "poder adelantar la publicación", "poder identificar si hizo video, si hizo imagen"):
  el formulario trae "Guardar y aprobar" (azul, `aprobar=1`: guarda y llama a `planificador.aprobar`; si no se
  puede aprobar, queda en borrador con el motivo y el detalle abierto) junto a "Guardar borrador"; el JS copia el
  `name`/`value` del botón pulsado a un campo oculto antes de desactivar los botones. El margen de
  `MARGEN_APROBAR_MINUTOS` solo se pide al guardar sin aprobar. "Cambiar hora" suma "Publicar ahora" (`ya=1`: hora
  actual y aprobada; desde el 4-dic-2026 la tarea se lanza en el acto, ver «Publicadas, Publicar ahora al instante y calendario con filtros»). Las programadas que se pueden
  aprobar traen "Publicar ahora" (con confirmación) y "Cambiar hora" con "Guardar nueva hora", que la deja
  aprobada. Cada fila dice qué lleva (`_medio_tarjeta`: "Imagen", "Historia · imagen", "Carrusel · N imágenes",
  "Video · N s", "Reel · falta armar el video" o "Solo texto") y la miniatura lo abre en Fancybox (grupo
  `pl-tarjeta-<id>`, el video como `html5video`).
- **Detalle en el tablero** (`#pl-modal-ver`, 30-nov-2026): "Ver", "Revisar y aprobar" y el título de una tarjeta o
  de una fila abren el detalle en un modal ancho (`modal-xl`, con desplazamiento interno y a pantalla completa en
  celular), con la imagen a la izquierda (fija al desplazarse) y el estado, la revisión, las acciones, el texto, las
  redes y el historial a la derecha. Es el mismo `_panel.html` con `en_modal=True`: las acciones, sus URL, el CSRF,
  las confirmaciones y el bloqueo de "Corrige lo marcado" no cambian. La URL `?pestana=tablero&pieza=<id>` lo abre al
  cargar (y la vuelve a abrir tras Aprobar, Volver a borrador o Reintentar). Al pulsar "Ver" se pide la página con
  `fetch`, se toma `#pl-modal-ver .pl-ver` y se escribe `pieza` en la URL; si falla, se navega a la URL. Esc o la ×
  cierran, quitan `pieza` de la URL, quitan el resaltado de la tarjeta y devuelven el foco a ella. Editar desde el
  modal lo oculta, abre `#pl-modal-pieza` y al cerrarlo el editor avisa con el evento `pl:volver` para volver al
  detalle. La confirmación de Descartar (SweetAlert2) se monta dentro del modal (`target`) y el modal no se cierra
  mientras está abierta (solo cuando el aviso está dentro del modal: el aviso corto de `base.html` tras una acción no
  lo bloquea). Sin JavaScript, `?pieza=` ya no muestra el detalle en el tablero (queda en un modal oculto);
  se acepta porque toda la pantalla depende de Bootstrap.
- **Imágenes en Fancybox** (`/static/fancyboxv4/`, el mismo v4.0.31 de `base.html`): `_medios.html` envuelve la imagen,
  cada imagen del carrusel y la primera escena del reel en un enlace `data-fancybox="pl-medios-<id>"` (el carrusel es
  una galería); la historia y el reel conservan su 9:16; el video del reel sigue en un `<video>` nativo. Dentro de
  `#pl-modal-ver` Fancybox se abre dentro del modal (`parentEl`), así que Esc cierra primero Fancybox y después el
  modal, y al cerrar el carrusel queda en la imagen vista. Textos de Fancybox en español; sin pies de foto (Fancybox
  los pinta como HTML).
- **Calendario** (`pestana=plan`): mes o semana con chips por pieza y el panel lateral; debajo de `lg`, agenda por día.
  Mantiene el panel lateral (no usa el modal); sus imágenes también se abren en Fancybox.
- URL de antes: `pestana=piezas`, `aprobacion` y `publicadas` abren el tablero sin filtro, con Por aprobar o con
  Publicadas; sin `pestana`, `pieza`, `editar`, `nueva`, `vista`, `mes` o `semana` (y un POST a la URL sola) siguen en
  el calendario.
- GET: `pestana`, `vista` (mes|semana), `mes` (AAAA-MM), `semana` (AAAA-MM-DD), `pieza`, `nueva=1`, `editar=<id>`,
  `estado`, `red`, `tipo`, `q`, `pagina`. El formulario (nueva o editar) va en la ventana modal `#pl-modal-pieza`; el detalle
  de la pieza (vista previa, redes, revisión, Aprobar, Editar, Descartar) va en el modal `#pl-modal-ver` en el tablero
  y en el panel lateral en el calendario.
- POST (`action`): `guardar` (multipart), `aprobar`, `volver_borrador`, `descartar`, `reintentar`. Todos con CSRF;
  vuelven con un mensaje (Swal del `base.html`) y redirección. Un formulario con errores se vuelve a pintar con 200.
- Botones siempre rellenos: las acciones principales (Nueva pieza, Aprobar, Reintentar, Guardar borrador y el
  "Mes"/"Semana" activo) con la clase compartida `btn btn-primary` (el primario de la plataforma, azul `#0d6efd` con
  los colores por defecto; respeta los colores de la organización), las secundarias `btn-light` y Descartar gris con
  texto rojo. La pestaña activa, la pieza elegida y las cuentas marcadas usan el mismo azul (`--fc-btn-primario` de
  `static/css/core/componentes.css`, con `#0d6efd` de respaldo; no `--bs-primary`, que en la paleta Original es el
  celeste `#00cdff`). Nunca outline ni otro celeste. La confirmación de Descartar (SweetAlert) toma el mismo color.
  Para salir antes que `componentes.css`, `planificador.css` fija `.pl-planificador .btn-primary` con esas variables y
  sus respaldos (azul también al pasar y al presionar, sin la sombra celeste del tema); cuando `componentes.css` está,
  manda su regla `.fc-botones .btn.btn-primary`, más específica.
- **Ventana modal del formulario** (28-nov-2026, pedido del dueño: "el editar en lugar de lateral sería modal").
  "Nueva pieza" y "Editar" (`a[data-pl-modal]`) abren el mismo `_form.html` en `#pl-modal-pieza`: `modal-xl` centrada
  con dos columnas (1 Contenido: título, texto con contador e imagen con vista previa, enlace | 2 ¿En qué redes?:
  cuentas como botones agrupados por red con casilla marcada; 3 ¿Cuándo?; 4 Tipo), pie fijo con "Guardar borrador" y
  "Cancelar" y pantalla completa en celular (`modal-fullscreen-sm-down`, y con menos de 500 px de alto, el teléfono
  apaisado). El servidor no cambió: la página sigue pintando el formulario con `?nueva=1` o `?editar=<id>` (y tras
  un POST con errores, con 200), ahora dentro del modal con `data-pl-abierto="1"`, y `planificador.js` lo abre al
  cargar, sin animación. Con JavaScript, el clic pide esa misma URL con `fetch` (el botón muestra un indicador de
  carga mientras tanto), toma `#pl-modal-pieza .modal-content` de la respuesta y abre el modal sin recargar; si la
  respuesta no trae formulario (sin permiso, hay que iniciar sesión de nuevo, error de red) navega al enlace como
  antes. Guardar es el POST normal del formulario (mismos mensajes, redirecciones y 403). Fondo estático (un clic
  fuera no cierra), Escape cierra, el foco entra en el texto (o en el primer campo con error) y vuelve al botón que
  abrió el modal; al cerrar se quitan `nueva` y `editar` de la URL, y si la página es la respuesta de un guardado
  con errores (`data-pl-volver`) se navega por GET a esa dirección, como hacía el enlace "Cancelar", para que
  recargar no reenvíe el formulario. La fila del formulario va sin márgenes negativos (`gx-0`) y la separación entre
  columnas es relleno de cada una: así el cuerpo del modal no desborda a lo ancho. El contador pasa de 5.000 a 2.200
  cuando hay una cuenta de Instagram marcada. El script mueve el modal al `body`; por eso lleva también la clase
  `pl-planificador` (variables `--pl-*`).
- La hora es la del servidor (`America/Guayaquil`, `USE_TZ = False`).

**Permiso**: `secure_module` por prefijo: quien tiene `/publicaciones/` abre el Planificador. **Alcance**
(`planificador.piezas_visibles`): una pieza se ve y se toca solo si todas sus cuentas destino son del usuario (dueño o
miembro activo, `planificador.sesiones_propias`, también pausadas o eliminadas: borrar una cuenta no deja la pieza sin
dueño); si no, responde igual que una inexistente (mismo redirect y mensaje). Las cuentas destino de una pieza nueva
son las de Instagram y Facebook de `sesiones_visibles(usuario)`; al editar se ofrecen además las que la pieza ya tiene
aunque estén pausadas (`cuentas_para`). Una cuenta eliminada no se ofrece, impide aprobar y su destino da error.

**Quién hace qué** (decisiones del dueño, 27-nov-2026):

| Acción | Quién |
|---|---|
| Crear una pieza (borrador) | cualquiera del equipo con el módulo |
| Editar o descartar un borrador | quien lo creó, o el dueño o un supervisor de cada cuenta destino |
| Aprobar, reintentar (solo dentro de la tolerancia) | dueño de cada cuenta destino o supervisor con vista completa (`permisos_sesion.es_vista_completa`; en pantalla, `planificador.ids_vista_completa`, que cuenta también las pausadas), o superusuario |
| Editar (vuelve a borrador), devolver a borrador ("Detener" si espera un reintento) o descartar una pieza ya aprobada (programada, publicando o con error) | solo quien aprueba: un asesor no anula lo aprobado (`planificador.puede_tocar`) |

A quien no le toca, la pantalla no le muestra esos botones (ni el formulario con `?editar=`) y el servidor responde
403 con JSON (`{'error': true, 'message': …}`), como el resto de las pantallas cuando falta permiso. Una pieza ajena
(de otra cuenta) sigue respondiendo igual que una inexistente.

**Miga de pan**: la calcula `addData` (`seguridad/migas.py`) con el módulo de URL más larga que cubre la ruta y la
sección visible del usuario. Mientras no exista la entrada del Planificador manda `/publicaciones/` ("Inicio ›
Contenido › Publicaciones › Planificador de contenido"); con la entrada creada por el script del menú, "Inicio ›
Contenido › Planificador". En las capturas de staging el gancho `menu_vista` fija la sección con `?seccion=` (por
defecto "Mensajes"), por eso hay que pasar `seccion=Contenido`.

**Revisión antes de publicar** (`planificador.revision`): texto (Instagram: 2.200 caracteres y 30 hashtags), imagen
(Instagram la exige, de 4:5 a 1.91:1), cuentas conectadas (aviso, no impide aprobar: se puede reconectar antes de la
hora), tipo disponible y hora futura. Los puntos en rojo impiden aprobar. Al aprobar se guarda la huella (sha256 de
tipo, texto, imagen, enlace, cuentas y hora); editar devuelve la pieza a borrador y limpia la aprobación.

## 5. Tarea de publicación

`whatsapp/planificador_publicar.publicar_pendientes()` (cada 5 minutos, desde `cron_jobs/publicar_programadas.py`):

1. **Conciliación** de los destinos `publicando` con la reserva vencida (el proceso murió): Instagram consulta el
   contenedor (`PUBLISHED` busca el post entre los 10 últimos por texto y hora; `FINISHED`, `IN_PROGRESS` o `EXPIRED`
   vuelven a la cola, sin el contenedor si expiró; `ERROR` es error). Facebook busca el post en la página; si no
   aparece, el destino pasa a **revisar** y decide una persona. Si Graph no responde, se vuelve a conciliar al vencer
   un lease nuevo, hasta 6 horas después del intento. Los textos se comparan sin diferencias de espacios ni saltos de
   línea; una pieza sin texto no se reconoce por texto y pasa a revisar. Nunca se reintenta a ciegas.
2. **Candidatos**: hasta 30 destinos `pendiente` de piezas `programada`/`publicando` cuya hora llegó y cuyo
   `proximo_intento` venció, en orden de hora. La corrida tiene un plazo de 4 minutos que respetan también la
   conciliación y la espera del contenedor (no se hace otra pausa si se pasaría del plazo); lo que queda se cuenta como
   pendiente y sale en la pasada siguiente. Cada destino se vuelve
   a leer antes de decidir y todo cambio que dependa de la aprobación se condiciona a que la huella y la hora sigan
   siendo las leídas: una pieza editada o reaprobada a mitad de corrida no se toca. La tolerancia y el lease se miden
   con la hora real de cada destino (hora de la corrida más lo que lleva corriendo).
3. **Tolerancia**: 3 horas para publicaciones y 1 hora para historias (`ParametroSistema`
   `planificador_tolerancia_min` y `planificador_tolerancia_historia_min`, en minutos). Fuera de ella el destino pasa a
   error `fuera_de_hora` ("No salió a tiempo… Reprográmala") y **no se publica tarde**.
4. **Huella**: si el contenido no coincide con lo aprobado, la pieza vuelve a borrador.
5. **Tipo**: publicaciones e historias con imagen (§ 10), carruseles (§ 11) y reels con su video (§ 12).
6. **Cuenta**: sin sesión activa y conectada o sin token, se pospone 15 min sin gastar intento
   (`cuenta_desconectada`, `sin_acceso`); si se reconecta dentro de la tolerancia, sale sola. Una cuenta eliminada es
   error inmediato (`cuenta_eliminada`).
7. **Cupo de Instagram**: antes del primer contenedor de cada cuenta en la corrida se lee
   `content_publishing_limit`; si `quota_usage >= quota_total`, se pospone 60 min sin gastar intento.
8. **Reserva atómica**: primero `SELECT … FOR UPDATE` de la pieza si sigue `programada`/`publicando` con la misma
   huella y hora (el mismo orden de bloqueo que la pantalla, pieza y después destino: sin interbloqueos); después
   `UPDATE … SET estado='publicando', bloqueado_hasta=ahora+10 min, bloqueado_por=host:pid WHERE id=… AND
   estado='pendiente' AND id_contenedor=<el leído> AND proximo_intento vencido`. Si no actualiza una fila, otro proceso
   la tomó o la pieza cambió. La pieza pasa a `publicando`.
9. **Facebook**: `MessengerService.publicar_post` (foto con `/{page}/photos`; sin imagen, `/{page}/feed` con el
   enlace). Con imagen y enlace, el enlace va al final del texto. Se guarda el id y `https://www.facebook.com/<id>`.
   Facebook no tiene contenedor: si el destino ya se intentó alguna vez (reintento automático, "Reintentar" o una
   nueva aprobación: `ultimo_intento` no se borra), antes de publicar se busca si el intento anterior salió igual (un
   5xx a veces crea el post); si no se puede buscar, cuenta como otro intento fallido. Una pieza sin texto no se puede
   reconocer, así que un fallo transitorio la manda a revisar.
10. **Instagram en dos fases**: `crear_contenedor` y se guarda `id_contenedor` en el acto; `estado_contenedor` hasta
    `FINISHED` (3 consultas con pausa; si sigue en proceso, se revisa en 5 min sin gastar intento); `publicar_contenedor`
    guarda `id_externo` en el acto y después el `permalink`. Si ya había contenedor, se concilia en vez de crear otro
    (buscando desde el intento anterior). Reintentar, volver a aprobar o editar sin cambiar el texto ni la imagen
    conservan el contenedor; solo un texto o una imagen nuevos lo descartan.
    Tras un timeout de `media_publish`, un contenedor `FINISHED` puede estar publicándose: el destino sigue
    `publicando` un lease más (la pieza no se puede editar) y se concilia en la pasada siguiente.
11. **Errores**: sin respuesta de Meta al publicar (timeout) es "desconocido": se concilia, no se reintenta. Al crear
    el contenedor sí se reintenta (un contenedor sin publicar no sale y caduca a las 24 h). Transitorios (5xx, 429,
    códigos 1 y 2, `is_transient`): reintento a +5 y +15 min; al 3.er intento fallido, error `agotado`. Cupo o tasa
    (4, 9, 17, 32, 613, subcódigo 2207042): pospone 60 min sin gastar intento. Acceso vencido (190): pospone 15 min sin
    gastar intento hasta que se reconecte o venza la tolerancia. Permiso (10, 200–299), formato (100, 36000–36003,
    9004, subcódigos 2207xxx) y el resto: error inmediato con el motivo en español y el detalle de Meta.
    Un error de permiso nombra el permiso: `permisos_cuenta.permisos_para` pregunta a Meta los permisos del token y
    el destino dice solo "Falta activar en Meta: pages_manage_posts" con los que faltan para publicar o subir
    historias; si Meta no lo confirma, "Falta un permiso de Meta: revisa <los que pide esa función>". El detalle de Meta
    se agrega al final de un error permanente solo si no es genérico (`DETALLE_GENERICO`: "Error de Meta", "(#10)
    Permissions error", "unknown error", "hasn't authorized the application", "Requires … permission"). El destino con
    error `permiso` muestra en el panel el botón **Abrir Conectar redes** (`/whatsapp/sesiones/#cuenta-<id>`), que
    lleva a la tarjeta de esa cuenta (`.ai/docs/redes_capacidades.md` § 3c). El bloque superior de la pieza
    (`motivo_error`, `recalcular`) lleva una línea por cuenta (`resumen_de`: el motivo sin el detalle de Meta; en
    permisos, "falta activar un permiso de Meta.") y el panel la pinta con saltos de línea.
12. **Cierre**: `recalcular` deja el estado y el motivo de cada pieza tocada.

**Sin tokens**: todo texto guardado o registrado pasa por `meta.instagram._sin_token` (con el token de la cuenta) y
`whatsapp.cuentas_oauth.enmascarar`; los logs llevan pieza, red, cuenta, resultado y código de Graph, nunca la URL ni
el mensaje crudo. `ModeloBase.save()` no tiene request en la tarea: la tarea escribe con `update()` condicionales.

**Medios**: descartar una pieza borra su imagen al confirmar. `limpiar_medios()` (la misma corrida) borra la imagen
de las piezas publicadas hace más de 30 días (la última red que salió), de las que quedaron con error y cuya hora pasó
hace más de 30 días, y de las descartadas que aún la tengan; la pieza queda sin imagen.

### Crontab (no instalado)

```
*/5 * * * * /usr/bin/flock -n /run/lock/fastchat-publicar-programadas.lock /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/publicar_programadas.py >> /var/log/fastchat_crons.log 2>&1
```

## 6. Menú

Contenido › Planificador (`seguridad/etapas.ENTRADA_PLANIFICADOR`, orden 4, después de Historias). Es multirred
(`ENTRADAS_MULTIRED`) con Instagram y Facebook: un equipo sin ninguna de las dos no lo ve. `seed_modulos` lo crea en
instalaciones nuevas. En producción se usa `scripts/agregar_menu_planificador.py` (vista previa por defecto;
`--aplicar` lo crea en la sección de Publicaciones y lo da a los roles que tienen `/publicaciones/`, con respaldo en
`/home/fastchat/respaldos/menu`; `--revertir RESPALDO`). Si la entrada ya está en su sección y en los roles,
`--aplicar` avisa y no escribe nada, tampoco un respaldo. No da acceso nuevo: el prefijo `/publicaciones/` ya lo abre.
`fastchatdj/urls.py` declara la ruta antes de la regex de la vista unificada.

## 7. Despliegue

1. Código y plantillas, `migrate whatsapp 0075` (o el SQL), reiniciar el servicio.
2. `python scripts/agregar_menu_planificador.py` y, si el plan está bien, `--aplicar`.
3. Instalar la línea de crontab de arriba.
4. Confirmar que `BASE_URL_PRODUCCION` es la URL pública del sitio y que `/media/` se sirve sin listado.

## 8. Qué queda pendiente

- **Imágenes con IA y la IA que propone el plan (lote 3)**: el lote 1 no gasta IA. `crm.topes_ia.evaluar_topes` ya
  acepta `perfil_id` para aplicar el tope del cliente sin agente; los orígenes `contenido` y `contenido_imagen`
  (migración crm 0071), el helper de `gemini-2.5-flash-image`, su precio en `PrecioModeloIA` y `google-genai` en
  `requirements.txt` van con ese lote.
- **`is_ai_generated`**: no se envía. Desde el 3-dic-2026 la pieza sí queda marcada `generado_con_ia` (etiqueta "Hecha con IA" en la tarjeta) cuando se guarda con el texto propuesto por la IA ("Usar esta versión" llena el campo oculto `texto_ia`) o con una imagen generada con IA (el `imagen_ia` vigente que se valida en el servidor); la marca no se quita al editar. Falta confirmar desde qué versión de Graph
  funciona.
- **Historias**: las de imagen ya salen (§ 10). Faltan las de video, los stickers (Meta no los publica por API) y
  poner la frase dentro de la imagen desde la pantalla.
- **Reels**: se arman, se aprueban y salen en Instagram y Facebook (§ 12); la voz con subtítulos es el lote A3.
- **Encabezados `X-App-Usage` / `X-Page-Usage`**: `_graph_request` no los devuelve; la tasa se maneja por los códigos
  de error (4, 17, 32, 613).
- **Avisos por correo o notificación** al creador y a quien aprobó cuando una pieza falla: hoy se ve en la pantalla.
- **Permisos de Meta** (`pages_manage_posts`, `instagram_content_publish`, `pages_read_engagement`): no se pueden
  verificar desde el código; su estado está en Conexiones de la plataforma › Trámites. Una página que exige
  *Page Publishing Authorization* falla con un error de permiso hasta completarla.
- **Publicar ahora** y **Duplicar**: no están en el lote 1.
- Los tokens de `ConfigInstagram` y `ConfigMessenger` siguen sin cifrar (hallazgo previo, fuera de alcance).

## 9. Pruebas

`whatsapp/test_planificador.py` (SQLite en memoria, Graph simulado, nunca red real): migración 0075 aplicada y sin
cambios pendientes en `whatsapp` ni `crm`, restricciones parciales, alcance por cuentas, aprobación por rol, revisión
que impide aprobar, edición que vuelve a borrador, reintento con tolerancia, semáforo, publicación en Facebook e
Instagram, idempotencia (dos pasadas no publican dos veces), contenedor conciliado en vez de recreado, timeout que
concilia, tolerancia (3 h y 1 h para historias), reintentos +5/+15 y máximo, cupo y token vencido sin gastar intento,
cuenta desconectada que sale al reconectar, cuenta eliminada, reglas por rol (un asesor no anula lo aprobado: 403 en
el servidor y sin botones en la pantalla; edita y descarta solo sus borradores), miga de pan en Contenido, huella,
reserva atómica, plazo de la corrida también al conciliar, reintento manual y nueva aprobación que no publican dos
veces, imagen borrada al descartar y limpieza de errores viejos, script del menú idempotente, corrida con datos viejos
(pieza
editada y reaprobada a mitad de corrida), reintento de Facebook que busca el post antes de publicar otra vez, Facebook
sin texto que no se reintenta a ciegas, timeout con contenedor listo que espera, detener una pieza que espera
reintento, errores de Graph sin tokens en logs ni motivos, limpieza a los 30 días, pantallas (permiso por prefijo,
CSRF, pieza ajena igual que inexistente, fechas fuera de rango, validación de archivos: extensión, 20 MB, imagen
dañada, más de 40 megapíxeles y proporción de Instagram; plantillas sin `btn-outline`, celeste ni comentarios; la
confirmación usa `titleText`, sin HTML; el formulario se sirve dentro del modal, con sus errores, y el panel lateral
ya no lo incluye) y el script del menú. `crm/test_precios_topes.py`
cubre `evaluar_topes(perfil_id=...)`.

```
cd /home/fastchat/staging_diseno/fastchatdj && DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria \
    /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador
```

## 10. Historias con imagen (28-nov-2026)

Pedido del dueño: "una historia de Instagram y una historia en Facebook" para su marca, "con IA también". El tipo
`historia` ya estaba en el modelo (`TIPO_CHOICES`, migración 0075): **no hay migración**. Se habilitó en
`planificador.TIPOS_HABILITADOS` y en el formulario (`TIPOS_FORMULARIO`); el reel sigue "próximamente". Solo imagen
(sin video) y solo Instagram y Facebook (`REDES_HISTORIA`). Nada sale sin aprobación: la historia se guarda en
borrador y la aprueba el dueño o un supervisor de cada cuenta, igual que una publicación.

**Qué dice la documentación oficial de Meta** (leída el 28-nov-2026; la versión de Graph sale de `meta/urls.py`):

| Red | Llamadas | Permisos | Fuente |
|---|---|---|---|
| Instagram | `POST /{ig_user_id}/media` con `media_type=STORIES` e `image_url` (contenedor), `GET /{creation_id}?fields=status_code` hasta `FINISHED` y `POST /{ig_user_id}/media_publish` con `creation_id` | `instagram_basic`, `instagram_content_publish`, `pages_read_engagement` | https://developers.facebook.com/docs/instagram-platform/content-publishing y https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media |
| Facebook | `POST /{page_id}/photos` con `url` y `published=false` (devuelve el id de la foto) y `POST /{page_id}/photo_stories` con `photo_id` (devuelve `success` y `post_id`) | `pages_manage_posts`, `pages_read_engagement`, `pages_show_list` (y `business_management` con un usuario del sistema); la persona debe poder hacer `CREATE_CONTENT` en la página | https://developers.facebook.com/docs/page-stories-api y https://developers.facebook.com/docs/graph-api/reference/page/photos/ |

- **Imagen**: Instagram pide JPEG de hasta 8 MB y dice "We recommended 9:16 to avoid cropping or blank space";
  Facebook acepta jpeg, bmp, png, gif y tiff de hasta 10 MB. `convertir_jpeg` ya entrega JPEG de hasta 1080 px de
  ancho, así que una imagen de 1080 × 1920 sale tal cual.
- **El texto y el enlace no se publican.** `photo_stories` solo recibe `photo_id`. En Instagram la referencia describe
  `caption` para imagen, video y carrusel (no para historias) y dice que no se publican stickers de enlace, encuesta ni
  ubicación; por eso el contenedor de la historia se crea sin `caption`. La pieza guarda el texto como nota (la frase
  que va dentro de la imagen) y la revisión lo dice.
- **Duración**: "Stories expire after 24 hours" (Instagram). Una historia no aparece en `/{ig_user_id}/media`: se lee
  con `/{ig_user_id}/stories`.
- **Cupo**: Instagram cuenta lo publicado por API en 24 horas (`content_publishing_limit`); la historia usa el mismo
  control que el feed.
- Una foto ya usada en otra publicación no sirve para una historia de Facebook.

**Revisión antes de publicar** (`planificador._revision_historia`): la imagen es obligatoria (rojo); si no es vertical
9:16 con un margen del 1 % avisa (amarillo, no impide aprobar: "recomendado 1080 × 1920; la red la recorta o le deja
espacio en blanco"); avisa que el texto o el enlace no se publican ("solo sale la imagen. Lo que quieras decir va
dentro de la imagen"); y marca en rojo cualquier red que no sea Instagram o Facebook. No aplica los límites del feed
(2.200 caracteres, 30 hashtags, 4:5 a 1.91:1). El formulario exige la imagen para una historia y no bloquea por
proporción. La ayuda del selector de tipo sale de `PiezaForm` (`AYUDA_TIPO`) y la de la fecha dice la tolerancia
vigente de la historia (`form.tolerancia_historia`).

**Publicador** (`planificador_publicar.py`), con la misma reserva, huella, tolerancia (1 hora), clasificación de
errores y reintentos que las publicaciones:

- *Instagram*: el mismo flujo de contenedor del feed con `InstagramService.crear_contenedor_historia`. Si
  `media_publish` no responde y el contenedor queda `PUBLISHED`, se busca en `/stories` la única historia con imagen
  publicada desde el último intento que ninguna pieza tenga anotada; si no se distingue (ninguna o varias), el destino
  queda **publicado sin id ni enlace**: el contenedor `PUBLISHED` confirma que salió y así no se publica otra vez.
- *Facebook*: `MessengerService.subir_foto_historia` y el id de la foto se guarda en `id_contenedor` en el acto;
  después `publicar_historia`. La foto es la llave de idempotencia: si el destino ya se intentó, antes de publicar se
  busca la historia hecha con esa foto (`historia_de_foto`, campo `media_id` de `/{page_id}/stories`). Sin respuesta
  de `photo_stories`, el destino sigue `publicando` un lease más y se vuelve a buscar; si no aparece, vuelve a la cola
  y se publica con la misma foto (no se sube otra). Un fallo al subir la foto se reintenta sin riesgo: una foto sin
  publicar no sale sola. Si Meta rechaza la historia, la foto se conserva; para cambiarla se edita la pieza.
- *Enlace*: una historia puede no traer enlace permanente. Se guarda el que haya (`permalink` de Instagram, `url` de
  la historia de Facebook) y, si no hay, el destino queda publicado sin enlace; nunca es un error.
- Cambiar el tipo de una pieza al editarla descarta el contenedor o la foto subida, igual que un texto o una imagen
  nuevos (`planificador.guardar`).
- En un reel, editar el guion, las imágenes o la música descarta el video (se vuelve a armar) y, desde el 3-dic-2026,
  también el contenedor de Instagram y el `video_id` de Facebook ya subidos: antes se conservaban y la tarea podía
  publicar el video viejo en vez del aprobado.
- Motivos propios: "La historia necesita una imagen.", "<Red> rechazó la imagen de la historia (código N): revisa el
  formato." y "<Red> rechazó la historia (código N).". Los códigos guardados son los de siempre (`sin_imagen`,
  `formato`, `permanente`, `tipo`).

**Historia con IA** (por ahora desde los scripts de prueba; la pantalla llega con el lote de IA): la IA propone una
frase corta y el pedido de una imagen vertical, y la imagen se genera en 9:16. Nada se crea ni se publica solo.

1. `python scripts/pieza_de_prueba.py --usuario U --tipo historia --generar-texto --guardar-texto FRASE.txt
   --guardar-pedido PEDIDO.txt`: con la key global y el Perfil de empresa, devuelve `FRASE:` (hasta 8 palabras, va
   dentro de la imagen) e `IMAGEN:` (pedido para el generador, vertical 9:16, con espacio para la frase). Registra el
   consumo. Solo muestra y guarda la propuesta.
2. `python scripts/imagen_de_prueba_minimax.py --archivo-clave CLAVE --prompt "$(cat PEDIDO.txt)" --proporcion 9:16
   --salida historia.jpg`: `image-01` acepta `aspect_ratio` 9:16 y entrega 720 × 1280.
3. `python scripts/pieza_de_prueba.py --usuario U --tipo historia --imagen historia.jpg`: valida que sea vertical 9:16
   y escribe "Esto es lo que pasará con --aplicar". Con `--cuentas … --aplicar` crea UNA historia en borrador (exige
   imagen vertical; la frase queda como nota) y deja el respaldo para `--revertir`. La aprueba una persona en la
   pantalla. En Facebook comprueba además `pages_show_list`.

El script no escribe la frase sobre la imagen: hay que pedirla en la imagen o ponerla con un editor.

**Archivos**: `whatsapp/planificador.py`, `whatsapp/planificador_publicar.py`, `meta/instagram.py`
(`crear_contenedor_historia`, `subir_foto_historia`, `publicar_historia`, `historia_de_foto`),
`templates/whatsapp/planificador/_form.html` (el selector sale de `form.tipo`), `scripts/pieza_de_prueba.py` y
`scripts/imagen_de_prueba_minimax.py`. Sin CSS ni JavaScript nuevos: el panel y el chip ya pintaban la historia
(`pl-imagen-historia`, icono del chip, filtro por tipo).

**Pruebas**: `whatsapp/test_planificador_historias.py` (SQLite en memoria; Graph, MiniMax y la IA simulados): sin
migración pendiente (`MigrationAutodetector`), `run_checks`, revisión, formulario y pantalla, las dos redes en el
publicador (una sola publicación en dos pasadas, bloqueo entre corridas, conciliación, errores, tolerancia de 60 min,
historias sin enlace, tokens fuera de lo guardado), las llamadas reales de `meta/instagram.py` con `requests`
simulado y los dos scripts.

```
DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_historias
```

## Crear con IA (B2-1, paso 1)

Al crear una pieza, el modal ofrece "Crear con IA" a quien puede (dueño o supervisor de su marca, con un equipo de contenido
publicado; `whatsapp/crear_con_ia.py`, `disponible()`). Es una conversación corta: la persona describe qué quiere, el Redactor propone
texto (y la Directora de arte, una idea de imagen la primera vez o cuando se habla de la imagen) y la persona ajusta en lenguaje natural.
Cada propuesta se muestra aparte con "Usar esta versión", que solo llena el formulario: nada se guarda ni se programa hasta "Guardar
borrador" y la aprobación de siempre. Desde el 30-nov-2026 también genera la imagen (ver "Imagen con IA" más abajo); con
"Solo texto" la idea de imagen sigue siendo texto.

- **Vista:** POST `action=ia_proponer` a la misma URL del Planificador (JSON `{error, message}` o `{titulo, texto, idea_imagen}`), con CSRF.
- **Motor y clave:** `crm.equipos_marca_motor.pedir` con la clave general (`clave_general_para_contenido`). Si la marca no tiene tope
  mensual, el aviso es "Pide a tu administrador activar la IA para tu cuenta". El consumo se registra con `perfil` y `rol_experto`.
- **Límites:** hasta 10 mensajes tuyos por pieza y 30 propuestas por hora por marca (`estado_compartido`, Redis, compartido entre
  procesos). El historial lo manda el navegador, se valida (solo roles `yo` o `ia`, 1.500 caracteres por turno) y entra al motor como
  datos delimitados, con las mismas defensas contra inyección. Sin herramientas; salida validada por el motor.
- **Pruebas:** `whatsapp/test_crear_con_ia.py` (modelo simulado).
- **Imagen con IA (30-nov-2026):** en el bloque de IA la persona elige "Solo texto", "Solo imagen" o "Texto e imagen"
  (radios `ia_modo`). Con imagen, "Continuar" muestra antes "Esto es lo que pasará": "Se generará 1 imagen con IA; cuenta
  para el tope de IA del mes", la proporción y si reemplaza la portada; solo "Generar imagen" la pide (POST `action=ia_imagen`,
  JSON con `imagen: {token, url, proporcion}`, con CSRF). `crear_con_ia.generar_imagen`:
  - mismos permisos y límites que el texto (dueño o supervisor, 30 por hora por marca; una generación cuenta como una
    vuelta); las 10 vueltas por pieza de una imagen se cuentan además en el servidor
    (`crear_ia:imagen_pieza:<marca>:<pieza>`, o `u<usuario>` en una pieza nueva, por 24 horas), porque el historial lo
    manda el navegador y aquí es un tope de costo; la vuelta se devuelve si no hubo imagen (tope por hora, tope del
    mes o fallo del proveedor); un candado por marca (`crear_ia:generando:<marca>`, 10 minutos, con un valor propio de
    cada pedido: al terminar o fallar solo lo borra quien lo tomó) no deja generar dos a la vez, así que pedidos en paralelo no pasan juntos el tope del mes;
  - clave: `claves_defecto.clave_elegida(IMAGENES)`; sin clave, o si la marca no tiene tope mensual, un aviso simple que
    pide al administrador configurarlo (también se ve antes de generar, `data-pl-ia-sin-imagen`); el cliente nunca ve la
    clave, el modelo ni el costo, y un fallo del proveedor da un mensaje genérico;
  - prompt: el `prompt_imagen` de la Directora de arte (o el pedido si no hay) más nombre, industria, descripción y
    colores de la marca;
  - proporción (`proporcion_para`): historia y reel 9:16, publicación 4:5, carrusel la de su portada (1:1 si es cuadrada,
    si no 4:5); en carrusel y reel reemplaza solo la portada (la primera imagen o escena);
  - generación: `agents_ai.generacion_imagen.generar_imagen` (tope de la clave y su respaldo, topes del cliente con
    `perfil_id`, consumo en `ConsumoTokenIA` con origen `contenido_imagen`, atribuido a la marca: sale en Consumo del
    administrador como "Imagen de un equipo de marca"; 1 imagen = 1.000 tokens del tope mensual de IA);
  - la imagen se valida con `planificador.convertir_jpeg` (la de las subidas) y espera tal como la entregó el cliente
    de MiniMax (la única conversión del planificador es la del formulario al guardar) en `estado_compartido`
    (`planificador:ia_imagen:<usuario>`, una por usuario, vence en 1 hora; una generación nueva reemplaza a la anterior):
    nada toca el disco hasta guardar.
  La actual y la nueva se ven lado a lado y se abren en Fancybox (dentro de `#pl-modal-pieza`). GET `ia_imagen=<token>`
  sirve la imagen solo a quien la generó (`private, no-store`; si no, 404). "Usar esta imagen" pone el token en el campo
  oculto `imagen_ia` (y "No usarla" lo quita; elegir un archivo también); al "Guardar borrador", `crear_con_ia.con_imagen`
  la entrega al formulario como un archivo subido (misma validación, misma ruta `planificador/u<usuario>/...` y mismo
  alcance) y se borra del estado compartido. Un token vencido o de otro usuario no guarda y avisa. Pruebas:
  `whatsapp/test_planificador_ia_imagen.py` (MiniMax y el modelo simulados).
- **Reemplazo del texto:** "Usar esta versión" pide confirmación siempre que el campo Texto no esté vacío y no sea exactamente la última propuesta que la IA aplicó en él (`debeConfirmar` en `planificador.js`, con prueba). Caso a comprobar a mano con Playwright: escribir a mano, "Proponer" dos veces y "Usar esta versión": debe preguntar antes de reemplazar.

## 11. Carruseles (29-nov-2026)

Tipo `carrusel`: de 2 a 10 imágenes JPG o PNG con el texto, en Instagram y Facebook. Nada sale sin aprobación: se
guarda en borrador y lo aprueba el dueño o un supervisor de cada cuenta, igual que una publicación. Misma tolerancia
(3 horas), reintentos, huella, cupo, permisos (`permisos_para(..., 'publicar')`, "Falta activar en Meta…") y alcance.

**Modelo** (`whatsapp/migrations/0080_mediopublicacion_carrusel.py`, autorizada por el dueño; aplicar con
`migrate whatsapp 0080`): `MedioPublicacion` (hereda de `ModeloBase`): `publicacion` (FK, CASCADE, `related_name='medios'`),
`imagen` (JPEG en `ruta_medio_planificador`, `FileExtensionValidator(['jpg','jpeg','png'])` y
`validate_file_size_20mb`), `orden` y `texto_alternativo` (opcional, 300). La misma migración agrega `('carrusel',
'Carrusel')` a `PublicacionProgramada.TIPO_CHOICES` (solo cambia las opciones; no toca filas). La pieza de un carrusel
no usa `imagen`: si una publicación pasa a carrusel, su imagen se borra; si un carrusel deja de serlo, sus imágenes
quedan con `status=False` y sin archivo.

**Formulario** (`PiezaForm._limpiar_carrusel`, en el servidor): las imágenes nuevas llegan en `imagenes` (varias) y el
orden en `orden_medios` (`m<id>` para las que ya tiene la pieza, `n<i>` para la nueva número i; sin orden, las de la
pieza y después las nuevas); el texto alternativo en `alt_<token>`. Valida redes (`REDES_CARRUSEL`), cantidad (2 a 10),
que el orden solo nombre imágenes de esa pieza o del envío, extensión y tamaño del modelo, que el archivo sea JPEG o PNG
de verdad (Pillow), lo convierte a JPEG (`convertir_jpeg`) y, si hay una cuenta de Instagram, 4:5 a 1.91:1 y la misma
proporción en todas (margen del 1 %: Instagram recorta todas a la de la primera); el texto con los límites de
Instagram. Los errores van en `form.errores_carrusel`, bajo la lista, y el aviso general "Revisa las imágenes del
carrusel.". Cambiar las imágenes o su orden descarta el contenedor de Instagram; cambiar solo el texto alternativo, no.

**Modal**: el selector de Tipo trae "Carrusel"; al elegirlo, la imagen única se cambia por la lista del carrusel
(miniatura, número, texto alternativo, flechas "Mover antes/después" y "Quitar", con `aria-label` por imagen; se puede
arrastrar), el contador "N de 10 imágenes" (`aria-live`) y el campo para subir varias. El foco vuelve al mismo
botón tras mover o quitar. En "¿En qué redes?" aparece "El carrusel sale en Instagram y Facebook. LinkedIn, YouTube y
TikTok todavía no publican carruseles desde la plataforma." y una cuenta de una red sin carrusel
(`data-pl-admite-carrusel="0"`) se deshabilita con "no disponible para carrusel". El JavaScript (`planificador.js`,
bloque del carrusel) rehace la lista de archivos con `DataTransfer` para que el orden y lo quitado coincidan; sin
`DataTransfer`, la última selección reemplaza las nuevas y lo quitado se omite del orden.

**Panel**: vista previa con el carrusel de Bootstrap (`.pl-vista-carrusel`, sin avance automático, flechas de 44 px en
celular, contador "1 / N" y puntos para ir a cada imagen; el texto alternativo es el `alt`). Las tarjetas y chips
usan la primera imagen como portada e icono `fa-clone`; el filtro de tipo trae Carrusel.

**Revisión antes de publicar** (`planificador._revision_carrusel`): redes, texto (2.200 caracteres y 30 hashtags en
Instagram), cantidad, imágenes legibles, 4:5 a 1.91:1 y la misma proporción (en rojo con Instagram; con solo Facebook,
aviso). Debajo, en los borradores, **"Esto es lo que pasará al aprobar"** (`planificador.que_pasara`): una línea por
cuenta ("Instagram (…): sale un carrusel con 4 imágenes en este orden y el texto…", "Facebook (…): sale una
publicación con 4 fotos…, con el enlace al final") y la hora con la tolerancia. La línea de la hora (y la del video
que se borra a los 30 días) es un `gettext` entero con `%(fecha)s`, `%(hora)s` y `%(tolerancia)s`, para que con la
cookie `idioma=en` no mezcle idiomas. La huella suma los archivos en orden
(solo en carruseles: la de las demás piezas no cambia).

**Publicador** (`planificador_publicar.py`):

| Red | Llamadas | Fuente |
|---|---|---|
| Instagram | `POST /{ig_user_id}/media` con `image_url` e `is_carousel_item=true` por imagen; `POST /{ig_user_id}/media` con `media_type=CAROUSEL`, `children` (ids en orden) y `caption`; `status_code` hasta `FINISHED` y `media_publish` (`InstagramService.crear_contenedor_carrusel`) | https://developers.facebook.com/docs/instagram-platform/content-publishing#carousel-posts |
| Facebook | `POST /{page_id}/photos` con `url` y `published=false` por foto; `POST /{page_id}/feed` con `message` y `attached_media=[{"media_fbid": …}]` (`MessengerService.publicar_carrusel`) | https://developers.facebook.com/docs/graph-api/reference/page/feed/ y https://developers.facebook.com/docs/graph-api/reference/page/photos/ |

- Instagram guarda el id del contenedor CAROUSEL en `id_contenedor` y sigue el flujo del feed (conciliación por texto
  en `/media`, cupo de 24 h: un carrusel cuenta como una publicación). Si falla un hijo (`fase='hijos'`), no se crea
  el carrusel: se reintenta sin riesgo.
- Facebook: si falla la subida de una foto (`fase='fotos'`), nada salió y se reintenta (+5, +15 min); si el `/feed` no
  responde, se busca el post por el texto antes de publicar otra vez, como una publicación.
- Un carrusel con menos de 2 o más de 10 imágenes al publicar es error `sin_imagen` ("Un carrusel lleva de 2 a 10
  imágenes: edítalo y vuelve a aprobarlo."); en una red fuera de `REDES_CARRUSEL`, error `tipo`.
- `limpiar_medios` borra también las imágenes de los carruseles a los 30 días (y las quitadas o de piezas
  descartadas); descartar las borra al confirmar.

**Pruebas**: `whatsapp/test_planificador_carruseles.py` (SQLite en memoria; Graph simulado y `requests` simulado para
`meta/instagram.py`).

```
DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_carruseles
```

## 12. Reels (29-nov-2026, lotes A1, A2 y A4)

Tipo `reel`: video vertical de 24 segundos (1080 × 1920, 30 fps, H.264 y AAC) armado en el servidor con 3 a 5 imágenes,
gancho, 2 o 3 frases y cierre con la marca del cliente, y la música que sube el cliente. Diseño, medidas y decisiones del
dueño: `staging_diseno/propuestas/reels_a1.md`. Se arma, se revisa y, con el video listo, se aprueba como cualquier
pieza; sale solo a su hora en Instagram y Facebook (§ 12a). Sin voz ni subtítulos (lote A3).

**Modelo** (`0081_reel_video`, autorizada; aplicar con `migrate whatsapp 0081` y respaldo antes):
`PublicacionProgramada.video` (`ruta_video_planificador`, `.mp4`/`.mov`, 100 MB), `duracion_seg`, `formato`
(`vertical`/`horizontal`), `guion` (JSON: `gancho`, `frases`, `cierre`, `musica_nombre`, `musica_seg` y `derechos`
con usuario y fecha de la declaración) y `musica` (`ruta_musica_planificador`, `.mp3`/`.m4a`, 15 MB). Tabla
`TrabajoVideo` (hereda de `ModeloBase`): `publicacion`, `cliente` (dueño de las cuentas: sobre él se cuenta el tope),
`estado` (pendiente, procesando, listo, error), `guion` (lo que se arma, tal como estaba al ponerlo en cola: imágenes,
textos, música, marca y color), `intentos`, `bloqueado_hasta`, `bloqueado_por`, `segundos_render` y `motivo_error`;
índices `(estado, fecha_registro)` parcial con `status` y `(cliente, fecha_registro)`. Las imágenes son
`MedioPublicacion`, como en el carrusel.

**Formulario** (`PiezaForm`, en el servidor): imágenes con la misma lista del carrusel (3 a 5, JPG o PNG, cualquier
proporción: la que no es vertical va entera sobre su versión desenfocada), gancho, `frase_1` a `frase_3` (al menos 2) y
cierre, de hasta 110 caracteres; redes Instagram y Facebook (`REDES_REEL`). Música opcional (`validar_musica`): extensión
MP3 o M4A, hasta 15 MB, cabecera real (ID3 o trama MPEG; `ftyp` en M4A), `ffprobe` (formato y que tenga audio) y hasta 10
minutos; si se sube, la casilla "Declaro que tengo los derechos para usar esta música en redes" es obligatoria y queda
guardada en el guion. Sin música, el reel sale sin audio; la plataforma no trae biblioteca. Cambiar imágenes, textos o
música descarta el video (se vuelve a armar); mientras el video se arma, la pieza no se edita. Si la pieza deja de ser
reel, se borran su música y su video. Los botones de archivo son propios y en español ("Elegir imagen", "Agregar
imágenes", "Elegir música", con el nombre elegido al lado).

**Panel** (`_reel.html`): estado del video (Sin video, En cola, Armando el video, Video listo o No se pudo armar con el
motivo), **vista previa por fotogramas** (un fotograma por texto con su imagen, la franja en su posición real, las
zonas que tapa Reels rayadas y los segundos de cada uno; no gasta CPU del servidor) y, en un borrador sin video,
**"Esto es lo que pasará al armar el video"**: qué se arma, la música, "Esto usará 1 de tus 10 reels del mes: llevas N y
te quedarán M", la espera, que después se aprueba y que el MP4 se borra 30 días después de publicado o 24 horas después
de descartado. "Aceptar y armar el video" (POST `armar_reel`, `planificador.encolar_reel`) pone el trabajo en cola; con
error, "Volver a armar el video". Mientras está en cola, la página consulta `?estado_video=<id>` cada 10 s y se recarga al
cambiar; la etiqueta de la pieza dice "Borrador · armando video". Al terminar, el MP4 se reproduce en el panel
(`<video controls>`) y la pieza queda "Borrador · espera aprobación", con "Esto es lo que pasará al aprobar" (una línea por
cuenta, la hora y cuándo se borra el MP4) y Aprobar habilitado si la revisión no tiene nada en rojo.

**Tope** (`cupo_reels`): 10 reels al mes por cliente (`ParametroSistema` `planificador_reels_mes` para el plan base y
`planificador_reels_mes_u<id del dueño>` para un cliente) y como máximo 1 en cola o armándose. Cuentan los armados del mes
desde el día 1 en hora local, salvo los que fallaron por el sistema (tope, interrupción, archivos que faltan, ffmpeg): uno
que el cliente descartó mientras se armaba sí cuenta. El cliente se bloquea (`select_for_update`) al encolar para que dos pedidos a la vez no pasen el tope.

**Cola** (`whatsapp/reel_cola.py`, cron cada minuto): candado de archivo propio (`flock` sin espera en
`/run/lock/fastchat-armar-reels.lock`, ajustable con `settings.REEL_CANDADO`): un solo armado a la vez en todo el
servidor. Recupera los `procesando` con lease vencido (vuelven a la cola; al segundo intento, error), toma el pendiente
más antiguo con `UPDATE … SET estado='procesando', bloqueado_hasta=ahora+10 min WHERE id=… AND estado='pendiente'`, arma
en una carpeta temporal (`whatsapp/reel.py`: `timeout -k 10 300 nice -n 19 ffmpeg … -threads 2 -filter_complex_threads 2`
en su propio grupo de procesos, así el tope de 5 minutos se cumple aunque el cron muera con SIGKILL, y si vence la espera
se mata el grupo entero; ~140 s de CPU y ~1 GB de memoria por reel), anota en `guion['salida']` el nombre del MP4, lo guarda en `media/planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.mp4` y lo
pone en la pieza solo si sigue activa, en borrador y sin video (si no, lo borra). Errores sin rutas ni detalles: tope de
5 minutos, imagen o música faltante, ffmpeg que falla. Descartar la pieza cancela lo que esperaba en cola.

**Limpieza** (en la misma corrida): `limpiar_videos` borra el MP4 y la música 30 días después de publicada la pieza (la
última red) y 24 horas después de descartada; un reel en borrador conserva su video. Al empezar, `limpiar_temporales`
borra las carpetas `reel_*` de más de 1 hora y `recuperar_vencidos` borra el MP4 anotado en `guion['salida']` que un
armado muerto no llegó a poner en la pieza.

### 12b. Escena en video con IA (30-nov-2026)

Sin migración: todo vive en `PublicacionProgramada.guion['clips']` (lista de hasta 2 clips listos por reel). Cada clip
guarda `id`, `imagen` (el nombre del `MedioPublicacion` de su escena: el clip sigue a su imagen aunque cambie el orden y se
ignora si la imagen se quita), `descripcion`, `duracion`, `estado` (`generando`, `listo`, `error`), `tarea` (id de MiniMax),
`clave` y `modelo` (solo para el servidor: nunca salen en la pantalla), `perfil`, `usuario`, `inicio`, `archivo`,
`motivo` y `consumo`.

- **Panel** (`_reel.html`, borrador sin video y sin armado en curso): "Escenas en video con IA" con la lista de clips
  (Generando, Clip listo con su `<video>`, o No se pudo con el motivo y "Entendido, dejar la imagen") y, si se puede,
  "Convertir una escena en video" (`<details>`): escena (radios con miniatura), "Qué pasa en el clip" (viene con el texto
  de la escena; la pantalla lo cambia al elegir otra escena si la persona no lo editó) y **"Esto es lo que pasará"**: qué
  escena cambia, la duración, que la franja, los fundidos y la música no cambian y el clip no trae sonido, que tarda unos
  minutos y que si no sale la escena queda con su imagen. El Administrador de la plataforma
  (`seguridad.perfiles.es_administrador_plataforma`) ve "Costo estimado: ≈N USD"; el cliente, "Usa tu saldo de IA del
  mes". Sin clave de video, sin tope mensual o con un tope alcanzado, el botón queda deshabilitado con el motivo (sin
  claves, modelos ni costos). Con un clip generándose, "Aceptar y armar el video" queda deshabilitado
  (`encolar_reel` también lo rechaza) y la página consulta `?estado_clips=<id>` cada 10 s y se recarga al terminar.
- **Pedir** (POST `clip_pedir` con `escena` y `descripcion`, `reel_clip.pedir`): exige reel en borrador, sin video ni
  armado, quien puede tocarla, guion completo, ningún clip generándose y menos de 2 escenas en video. La marca es la del
  cliente dueño de las cuentas de la pieza (`planificador.cliente_de` y su `PerfilNegocioIA`), con el permiso
  `equipos_marca.puede_ajustar(usuario, perfil)`. Pide la clave de video de la plataforma
  (`claves_defecto.clave_elegida('video')`, solo modelos H3) y el tope mensual del cliente (`claves_defecto.tope_mensual`).
  Con el cliente bloqueado (`select_for_update`), como mucho 2 clips generándose por marca, y que no corten
  `topes_ia.clave_agotada`, `topes_ia.evaluar_topes(perfil_id=…)` ni el consumo ya registrado **más los tokens de los clips
  en curso y del que se pide** (su consumo se registra al terminar) contra el tope de la clave, los del cliente y los
  globales. Un pedido por reel por minuto (freno en `estado_compartido`). Crea la tarea con `generacion_video.crear_tarea` (768P, sin
  audio, duración = la de la escena hacia arriba, entre 4 y 15 s: 9, 7 o 6 s con 3, 4 o 5 imágenes). POST `clip_quitar`
  quita un clip listo o con error y borra su MP4.
- **Consulta** (`reel_clip.procesar_clips`, desde `cron_jobs/armar_reels.py` antes de la cola, con su propio candado
  `/run/lock/fastchat-clips-reel.lock`, ajustable con `settings.REEL_CLIPS_CANDADO`): recorre con `iterator()` los reels
  con `guion__has_key='clips'`, vivos o descartados (sin corte por cantidad), y en Python solo los clips en `generando`.
  Un clip con más de `VENCE_SEG` (20 + 5 minutos) generándose ya no bloquea la pieza, se puede quitar y el cron lo cierra
  con error sin consultar y registra su consumo una sola vez (corta los reintentos sin fin, p. ej. un disco lleno al
  guardar). Descartar la pieza (`planificador.descartar`) deja con error, con la pieza bloqueada, cada clip que se
  generaba y registra su consumo al confirmar: descartar no libera cupo ni esquiva el tope. Una consulta corta por clip;
  conexión o cuota reintentan en la siguiente corrida; 20 minutos sin terminar, tarea fallida o rechazo por contenido
  dejan el clip con error y la escena con su imagen. Al terminar registra el consumo **una sola vez**
  (`ConsumoTokenIA` con origen `contenido`, atribuido al cliente, 1000 tokens por segundo como la prueba de video; marca
  `reel_clip:consumo:<tarea>` en el estado compartido) y descarga el MP4 solo desde https de `SUFIJOS_ENLACE`, sin
  redirecciones, en trozos de 8 KB, hasta 60 MB y con un plazo total real de 120 s (un `threading.Timer` cierra la
  respuesta); ffprobe (con `-f mp4`) confirma que es video. Se guarda como
  `media/planificador/u<id>/<aaaa>/<mm>/<uuid4>.mp4`, junto al video del reel.
- **Armado**: `encolar_reel` copia al guion del trabajo `clips` = {índice de escena: MP4} de los clips listos;
  `reel.comando` usa el clip en vez de la imagen (`scale` + `crop` a 1080 × 1920, 30 fps, `trim` a la duración de la
  escena, sin audio del clip; la entrada con `-f mp4`) con la misma franja y los mismos fundidos. Un clip que falta se
  omite. El intento con clips tiene un tope menor (`reel_cola.TOPE_CON_CLIPS`, 180 s) para que quepa otro dentro del
  lease; si ffmpeg falla o pasa ese tope, `reel_cola` arma de nuevo sin ellos y el clip queda con error ("la escena quedó
  con su imagen").
- **Limpieza**: los clips se conservan al editar la pieza; no se puede cambiar el tipo mientras uno se genera; se borran si
  deja de ser reel y con el MP4 del reel (`limpiar_videos`: 30 días después de publicada o 24 horas después de
  descartada). Si al limpiar un clip seguía generándose, antes se registra su consumo (una sola vez).

### Crontab (no instalado)

```
* * * * * /home/fastchat/fastchatdj/venv/bin/python /home/fastchat/fastchatdj/cron_jobs/armar_reels.py >> /var/log/fastchat_crons.log 2>&1
```

### 12a. Publicar el reel (lote A4)

**Revisión** (`planificador._revision_video`): el video dura de 3 a 90 s (90 es el tope de Facebook; Instagram acepta hasta
15 min), es vertical 9:16 (`formato='vertical'`, 1080 × 1920) y pesa hasta 100 MB (Instagram acepta 300 MB); cualquiera
fuera de eso va en rojo e impide aprobar. Además, las redes son Instagram y Facebook (`REDES_REEL`) y el texto, con los
límites de Instagram.

**URL del MP4**: Meta lo descarga por `BASE_URL_PRODUCCION` + `/media/planificador/u<usuario>/<aaaa>/<mm>/<uuid4>.mp4`
(`planificador_publicar.url_video`). nginx sirve `/media/` como archivos (`location /media/` con `root`, sin `autoindex`):
la carpeta no se lista y el nombre (uuid4, 122 bits al azar) no se adivina, igual que las imágenes. No hay ruta
`/robots.txt`, así que nada bloquea al agente de Meta. No hace falta una URL firmada; el MP4 se borra 30 días después de
publicado (`reel_cola.limpiar_videos`).

**Instagram** (https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media):
`InstagramService.crear_contenedor_reel` (`POST /{ig_user_id}/media` con `media_type=REELS`, `video_url`, `caption`,
`share_to_feed=true` para que también salga en la cuadrícula del perfil y `thumb_offset=1500`, el momento en que ya se lee
el gancho, como portada). El id va a `id_contenedor` en el acto y sigue el flujo del feed: sondeo de `status_code` (hasta
6 consultas cada 10 s, sin pasar del plazo de la corrida); si sigue IN_PROGRESS, se revisa en 5 minutos sin gastar intento
(motivo "Instagram sigue procesando el video del reel…"), con la tolerancia de 3 horas como tope (después, `fuera_de_hora`);
ERROR es "Instagram no pudo procesar el video del reel…"; FINISHED, `media_publish` y el `permalink`. Tras un timeout,
conciliación por el texto en `/media`, sin crear otro contenedor ni publicar dos veces. Cuenta en el cupo de 24 h.

**Facebook** (https://developers.facebook.com/docs/video-api/guides/reels-publishing): `MessengerService.iniciar_reel`
(`POST /{page_id}/video_reels` con `upload_phase=start`; el `video_id` va a `id_contenedor` en el acto y es la llave de
idempotencia), `subir_reel` (`POST https://rupload.facebook.com/video-upload/<versión>/<video_id>` con
`Authorization: OAuth <token>` y `file_url`: Meta descarga el MP4), `publicar_reel` (`upload_phase=finish`,
`video_state=PUBLISHED`, `description` con el enlace al final) y `estado_reel` (`GET /{video_id}?fields=status,permalink_url`:
fases de subida, proceso y publicación; Meta escribe `complete` o `completed` y se toman igual). Si el destino ya tiene
`video_id` (reintento, nueva aprobación o conciliación),
primero se lee el estado: publicado → publicada (id en la red = `video_id`, enlace `permalink_url`); con error → error
`formato` ("Facebook no pudo procesar el video del reel…"); vencido o con la subida fallida (`video_status` `expired` o
`upload_failed`) → se olvida el `video_id` y vuelve a la cola para empezar de nuevo, o `fuera_de_hora` si ya pasó la
tolerancia; subido sin publicar → solo `finish`; si no, se vuelve a subir
al mismo `video_id`. Tras `finish`, si Meta todavía procesa o no respondió, el destino sigue `publicando` y se concilia
al vencer la reserva (hasta 6 horas; después, revisar). Un video iniciado o subido y sin publicar no sale solo: un fallo
antes de `finish` se reintenta sin riesgo (+5 y +15 min). Límite de Meta: 30 reels por API cada 24 h por página; antes
de iniciar uno se cuentan los reels de esa página publicados por la plataforma en las últimas 24 h (y los que están
saliendo) y, si ya son 30, el destino espera 60 min sin gastar intento con "Facebook permite 30 reels por día en esta
página; se reintenta a las HH:MM" (código `cupo_reels`).

**Permisos**: un error de permiso dice "Falta activar en Meta: …" con `permisos_cuenta.permisos_para`: Instagram con la
función `publicar` (`instagram_basic`, `instagram_content_publish`) más `pages_read_engagement`, que Meta pide para los
reels (solo en el reel: la función `publicar` del feed no cambia), y Facebook con la de `historias`, que pide lo mismo que
Meta exige para reels (`pages_manage_posts`, `pages_read_engagement`, `pages_show_list`). Errores y logs pasan por
`limpio` (sin token ni secretos); `subir_reel` no deja el token en el error.

**Limpieza**: sin cambios. `limpiar_videos` borra el MP4 y la música 30 días después de la última red que salió.

**Pruebas**: `whatsapp/test_planificador_reels.py` (ffmpeg y ffprobe simulados) y
`whatsapp/test_planificador_reels_publicar.py` (Graph y `requests` simulados).

```
DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria /home/fastchat/fastchatdj/venv/bin/python \
    /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_reels
```

**2026-12-02 (errores de token):** con `token_vencido` (código 190) el motivo del destino suma la frase de `meta/errores_token.py` según el subcódigo (por ejemplo, perfil de Facebook sin confirmar, 464) con "(código 190/464)"; nunca el texto de Meta. El Planificador no cambia el estado de la cuenta; si la grilla de publicaciones la dejó en `desconectado`, `cuenta_lista` pospone igual que antes. Ver `.ai/docs/instagram_comentarios.md` § Errores de token de Meta.

### Cambiar fecha y hora en un modal (4-dic-2026)

Pedido del dueño: "el cambiar sea fecha y hora en modal". El `<details>` de la tarjeta pasó a un botón «Cambiar fecha
y hora» que abre `#pl-hora-modal-<id>` (`.pl-modal-hora`, dentro de `_tarjeta.html`; `planificador.js` lo mueve al
`<body>` al cargar para que el fondo del modal no quede por encima). Muestra el título de la pieza y el campo de fecha
y hora: en una programada trae su hora actual; en las demás, la hora sugerida. Los botones y la acción
`cambiar_hora` no cambian (Solo guardar, Publicar ahora, Guardar y aprobar; en programadas, Guardar nueva hora). Una
nota explica que «Publicar ahora» pone la fecha y hora actual, la aprueba y sale en el acto
(`lanzar_publicacion`). "Comprobar permisos ahora" abre este modal si todo está
listo. `planificador.css?v3.0`, `planificador.js?v2.8`.

### Programada cuya hora ya llegó: «Publicando…» (4-dic-2026)

El dueño vio una programada de las 14:41 a las 14:45 todavía en Programadas con «hace 4 min» y «Publicar ahora»: solo
esperaba la pasada de la tarea, que era cada 5 minutos. Ahora `presentar` marca `saliendo` (programada o publicando
con la hora cumplida): la tarjeta dice «publicando ahora» en el bloque de la hora y «Publicando… sale en el próximo
minuto», sin «Publicar ahora» ni «Cambiar fecha y hora». Si hay una así, `planificador.js` recarga la página al
minuto (si no hay un modal abierto). `cron_jobs/publicar_programadas.py` pasa a correr cada minuto (crontab).

### Publicadas, «Publicar ahora» al instante y calendario con filtros (4-dic-2026)

Pedidos del dueño: "el publicada para no me gusta", "poder ver todo", "si alguien me responde la historia no puedo
ver", "envía al instante" y, en el calendario, "poner filtros y a los pendientes poder cambiarles fecha y hora".

- **Publicada con su hora real:** `presentar` trae `salio_en` (la última `publicada_en` de sus redes; si falta, la hora
  programada). La tarjeta dice «Publicada» con ese día, hora y cuánto hace, en vez de «Publicada para».
- **Ver todo:** las publicadas traen «Ver todo» (gris), que abre el detalle con la imagen, el texto y cada red (enlace,
  comentarios y respuestas).
- **Historias:** no tienen comentarios, así que `_con_comentarios` no les pone «Comentarios».
  `con_respuestas_historia` cuenta las `InteraccionHistoria` de tipo respuesta cuyo `id_historia` es el `id_externo` de
  un destino que salió (misma cuenta), en una consulta para la página. La tarjeta muestra «N respuestas» (azul, al
  chat más reciente: `/conversaciones/?conv=<token>`) o «Sin respuestas todavía»; el detalle, «Ver las N respuestas a
  la historia» o la nota de que llegan como mensajes. Solo cuentan las respuestas llegadas desde el 4-dic-2026 (tabla
  0085).
- **Publicar ahora al instante:** `cambiar_hora(..., ya=True)` deja la hora actual (al minuto) y aprueba con la
  revisión de un segundo antes de esa hora (la huella incluye la hora). La vista registra con `transaction.on_commit`
  `planificador_publicar.lanzar_publicacion()`: lanza `cron_jobs/publicar_programadas.py` aparte del servidor
  (`flock -n` con el mismo candado del cron, salida al log de crons, sin esperar). Si la tarea ya corría, la toma ella o
  la del minuto siguiente. `TEXTO_PUBLICANDO_YA`; la tarjeta «Publicando…» recarga la página a los 15 s.
- **Modal de fecha y hora compartido:** `_hora_modal.html` (lo usan la tarjeta y `_acciones.html` del detalle, con
  `sufijo` para no repetir ids). En una programada trae su hora (`valor_hora`; antes salía vacío).
- **Calendario con filtros:** buscar, estado (`ver`: pendientes = borrador o error, programadas, publicadas), red y
  tipo (`_filtros_calendario`, `FuenteReal.rango(..., filtros)`); los filtros viajan en las flechas, Mes/Semana y
  `qs_nav`. Al elegir una pieza pendiente o programada, su detalle trae «Cambiar fecha y hora»; el modal manda
  `pestana=plan` y `volver` (las claves de `CLAVES_VOLVER_PLAN`) para volver al mismo mes o semana con los filtros.
- **Nueva pieza con tipo:** `?nueva=1&tipo=historia|reel|carrusel` abre el formulario con ese tipo elegido.
