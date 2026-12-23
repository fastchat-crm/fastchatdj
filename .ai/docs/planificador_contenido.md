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
| `whatsapp/planificador_redes.py`, `whatsapp/planificador_ia_texto.py` | «Nueva pieza»: cómo sale la pieza en cada red (nombre, medida, límites) y «Proponer con IA» de título, texto y hashtags (§ «Nueva pieza»: cómo sale en cada red, 2026-12-15) |
| `whatsapp/planificador_publicar.py` | La tarea: reserva, tolerancia, Facebook, Instagram en dos fases, conciliación, reintentos, cupo, limpieza de medios |
| `whatsapp/semaforo_publicaciones.py` | Semáforo de la pieza (reglas puras, mismo `Semaforo` y clases `cs-*` de las campañas) |
| `whatsapp/view_planificador.py` | La pantalla `/publicaciones/planificador/` (GET por pestañas y POST de acciones) |
| `whatsapp/view_crear_con_ia.py`, `whatsapp/funciones_crear_ia.py` | «Crear con IA» a pantalla completa `/publicaciones/planificador/crear/` (§ Crear con IA a pantalla completa) |
| `templates/whatsapp/planificador/crear_con_ia.html`, `static/js/whatsapp/crear_con_ia.js`, `static/css/whatsapp/crear_con_ia.css` | Esa pantalla: Crear post, editor de imagen o de video, Elige redes y Mis posts |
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
| `whatsapp/migrations/0088_video_tiktok.py` | `video_subido` y `opciones_red` de la pieza, tipo `video`, red `tiktok` en los destinos y en `ConfigOAuthRed` (§ Video propio en TikTok) |
| `templates/whatsapp/planificador/_video_tiktok.html` | Campo del video propio, vista previa y las opciones de TikTok del paso Contenido (§ Video propio en TikTok) |
| `whatsapp/test_planificador_tiktok.py` | Pruebas del video propio en TikTok (§ Video propio en TikTok) |
| `templates/whatsapp/planificador/_fallo_red.html`, `_acciones_red.html` | Un destino que falló: cuándo, intentos, a quién le toca y qué hacer, y sus tres acciones con la ventana «Editar y reintentar» (§ Fallo parcial por red) |
| `whatsapp/test_planificador_por_red.py` | Pruebas del fallo parcial por red (§ Fallo parcial por red) |
| `whatsapp/pauta_publicacion.py`, `templates/whatsapp/planificador/_pauta_crear.html`, `_pauta_panel.html`, `static/js/whatsapp/pauta_crear.js`, `static/css/whatsapp/pauta_crear.css`, `whatsapp/test_pauta_publicacion.py` | «Pauta (opcional)» de Generar con IA: el anuncio en pausa después de publicar y «Activar» (§ Pauta (opcional) en Generar con IA) |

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

Desde el 5-dic-2026 la vista de entrada es la agenda «Lista» y la nueva pieza va por pasos: ver «Lista con agenda y nueva
pieza por pasos» al final. Lo que sigue describe cómo se llegó ahí; las pestañas del tablero pasaron a ser las píldoras
de la agenda.

Dos vistas con un conmutador "Tablero | Calendario" (28-nov-2026, pedido del dueño: "esos tabs muestran lo mismo,
solo es cambio de estados"; reemplazó las pestañas Plan, Piezas, Aprobación y Publicadas). El 3-dic-2026 el dueño dijo
del tablero de columnas "terrible esta UX, no se entiende": la alerta azul, el resumen y las columnas repetían los
mismos números, los borradores vencidos salían como "por aprobar" y los errores no decían qué hacer. Se rehízo así:

- **Cabecera**: los tres pasos (Crea con IA o a mano → Revisa y aprueba → Sale sola a su hora) y, a la derecha,
  "Crear con IA" en azul (desde 2026-12-09 lleva a la pantalla `/publicaciones/planificador/crear/`) y "Nueva pieza"
  en gris (el modal de carga directa). Quien no tiene vista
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
- **Calendario** (`pestana=plan`): desde el 6-dic-2026, semana (la de entrada) o mes con el calendario de la maqueta del
  landing; ver «Calendario por semana igual a la maqueta» al final. El detalle abre en el modal `#pl-modal-ver`.
  Mantiene el panel lateral (no usa el modal); sus imágenes también se abren en Fancybox.
- URL de antes: `pestana=piezas`, `aprobacion` y `publicadas` abren el tablero sin filtro, con Por aprobar o con
  Publicadas; sin `pestana`, `pieza`, `editar`, `nueva`, `vista`, `mes` o `semana` (y un POST a la URL sola) siguen en
  el calendario.
- GET: `pestana`, `vista` (mes|semana), `mes` (AAAA-MM), `semana` (AAAA-MM-DD), `pieza`, `nueva=1`, `editar=<id>`,
  `estado`, `red`, `tipo`, `q`, `pagina`. El formulario (nueva o editar) va en la ventana modal `#pl-modal-pieza`; el detalle
  de la pieza (vista previa, redes, revisión, Aprobar, Editar, Descartar) va en el modal `#pl-modal-ver` en el tablero
  y en el panel lateral en el calendario.
- POST (`action`): `guardar` (multipart), `aprobar`, `volver_borrador`, `descartar`, `reintentar` y, por destino,
  `reintentar_red`, `editar_red` (multipart) y `descartar_red` (§ Fallo parcial por red). Todos con CSRF;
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

Planificador › Planificación de contenido (`seguridad/etapas.ENTRADA_PLANIFICADOR`, orden 0: primera entrada de la sección
Planificador desde el 2026-12-05; antes, Contenido › Planificador, orden 4). Es multirred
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
  de `photo_stories`, el destino sigue `publicando` y se vuelve a buscar a 1, 2 y 5 min; **no se vuelve a publicar
  antes de 10 min desde el intento** (`REPUBLICAR_HISTORIA_FB`, decisión del dueño 15-dic-2026: «no aparece» no es «no
  salió» y Meta tarda en listarla; con esperas cortas salía duplicada). La última espera se ajusta para caer justo a los
  10 min; si entonces no aparece, vuelve a la cola y se publica con la misma foto (no se sube otra). Un fallo al subir la foto se reintenta sin riesgo: una foto sin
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

## Crear con IA por pasos (lote 1 estilo PostIA, 2026-12-09)

Decisión del dueño tras revisar PostIA, el proyecto del CM (`.ai/docs/estudio_posteos_ia_cm.md`, lote P1). En una pieza
**nueva** de tipo **publicación** o **historia**, el paso «Contenido» del modal muestra dos pasos en lugar de la
conversación (`templates/whatsapp/planificador/_form.html`, bloque `data-pc-crear`; JS
`static/js/whatsapp/planificador_crear.js`, CSS `static/css/whatsapp/planificador_crear.css`). En carrusel, reel, video y
al **editar** una pieza sigue la conversación de siempre («Editar con IA»).

1. **Describe tu post** (`action=ia_textos` → `crear_con_ia.proponer_piezas`, clave de **uso general**): la idea, con
   chips de ejemplo (`IDEAS_DE_EJEMPLO`), va al Redactor del equipo de la marca, que devuelve por separado `titulo_arte`
   (2 a 6 palabras; `titulo_arte()` corta a 6 y pasa a tipo oración lo que venga todo en mayúsculas), `subtitulo`,
   `boton` (de 1 a 3 palabras), `precio` (solo si la idea trae un número; nunca se inventa), `posicion` (arriba, abajo,
   izquierda, derecha, centro o sin_texto; lo desconocido vuelve a `arriba`), el copy y los hashtags. Después la
   Directora de arte escribe la **escena en inglés**, sin texto en la imagen y con el espacio libre de esa posición
   (`PEDIDO_ESCENA`, `POSICIONES`); si falla o está apagada, la escena es la idea. Todo queda editable: el copy y los
   hashtags van al campo «Texto» de la pieza; el título, el subtítulo, el botón y el precio, en sus casillas, con contador
   «n de 6 palabras».
2. **Imagen** (`action=ia_variantes` → `crear_con_ia.generar_variantes`, clave de **imágenes**): «Generar imagen con IA»
   o «Subir mi foto» (el selector de archivo de siempre); estilo (`ESTILOS`: fotografía, ilustración 2D o 3D), «¿Qué debe
   mostrar la imagen?» (prellenado con la escena), «¿Dónde irá el texto?» (6 opciones, se agrega al prompt como espacio
   libre; cada opción muestra el % de artes que la usan, `USO_POSICION`, del estudio del CM
   `.ai/docs/diagramacion_redes_ecuador_2026.md`: Arriba 37, Abajo 20, Izquierda 14, Centro 13, Sin texto 11,
   Derecha 5) y **variantes de 1 a 4** (2 por defecto) en **una sola llamada** al proveedor
   (`generacion_imagen.generar_imagenes(..., n)`). El prompt (`prompt_variante`) siempre termina con `SIN_LETRAS`: la IA
   no escribe texto; el título lo pondrá el compositor (lote 2). Proporción por tipo (`PROPORCION_TIPO`: publicación
   4:5, historia 9:16). En una **historia** la posición sugerida queda dentro de la zona segura
   (`posicion_sugerida`, `POSICIONES_HISTORIA`: arriba, centro, izquierda o sin texto; abajo y derecha las tapan los
   botones de la app, según el mismo estudio) y el prompt agrega `ZONA_SEGURA_HISTORIA`. El estilo «Montaje con mi
   producto» (`ESTILO_MONTAJE`) se ve apagado con su aviso hasta que existan productos con foto (Material de la empresa,
   lote 6). Los esquemas y el logo por red del estudio son del lote 2. Antes de generar se ve «Esto es lo que pasará»
   con la cantidad de imágenes. Mismos permisos (dueño
   o supervisor), candado por marca, topes por pieza, por hora y del mes que la imagen de la conversación.

Cada variante espera en el estado compartido con su propia llave (`planificador:ia_imagen:<usuario>:<token>`, vence en
`TTL_IMAGEN`); `imagen_pendiente` busca primero ahí y luego en la imagen única de la conversación. La persona elige una
(queda en `imagen_ia`, como siempre) y nada se guarda hasta «Guardar borrador». Al guardar, `datos_arte` (JSON validado
por `crear_con_ia.datos_arte`) va a `PublicacionProgramada.datos_ia['arte']` (titulo_arte, subtitulo, boton, precio,
posicion, estilo, escena) y la escena a `idea_imagen`; sin migración. Esos datos son la entrada del compositor («Ajusta
tu arte», lote 2) y de la adaptación a redes (lote 3). La pieza queda en borrador y se aprueba como siempre.

Hoy la generación espera dentro de la petición (como la imagen de la conversación). Pasarla a segundo plano es parte del
lote de Magnific.

**Acceso rápido a la marca:** la cabecera del Planificador y el paso 1 muestran un solo enlace, «Editar mi marca»
(`/crm/perfil_empresa/`, que desde 2026-12-09 incluye la voz, «Cómo escribe la IA» y los especialistas), solo si el rol abre esa URL
(`bandeja.puede_abrir` sobre `rutas_del_usuario`, la regla de `secure_module`; `ENLACES_MARCA` en
`whatsapp/view_planificador.py`). El perfil de empresa todavía no acepta volver al Planificador al guardar (no usa
`destino_seguro`): por ahora es solo el enlace.

Pruebas: `whatsapp/test_crear_pasos.py`.

## «Ajusta tu arte» (lote 2 estilo PostIA, 2026-12-09)

Paso 3 del nuevo Crear con IA (publicación e historia): la IA propone y la persona termina el arte antes de guardar.
La IA de imagen nunca escribe letras; el texto lo pone el código.

- **Compositor** `whatsapp/arte_compositor.py` (Pillow, funciones puras, sin `request`): título, subtítulo, botón
  (píldora), precio (globo) y logo sobre la imagen. 6 posiciones de texto (`POSICIONES`), 7 del logo (`LOGOS`, «Auto»
  usa la más común por posición; TikTok/reel sin logo fijo; `LOGO_POR_RED` para el lote 3), 3 fondos del texto
  (automático, franja de color, sin velo), 8 letras (`LETRAS`, fuentes OFL en `static/fonts/arte/` con `OFL.txt` y
  `LICENCIAS.md`; la pantalla arranca con la letra de Mi marca, `PerfilNegocioIA.tipografia`, vía
  `funciones_crear_ia.letra_de_marca`, y si no hay o el compositor no la conoce, con la primera) y los 8 esquemas de `.ai/docs/diagramacion_redes_ecuador_2026.md` (`ESQUEMAS`; «Grilla de
  productos» queda apagada hasta tener productos con foto). Márgenes del 6,5 %, zonas seguras de historia y TikTok,
  contraste mínimo 4,5:1 con velo automático, el texto nunca se corta (el título baja hasta un mínimo; si no cabe, sale
  el subtítulo y luego el botón, y en último caso las palabras del título que sobran van en `info['sobra']`), logo
  blanco cuando contrasta más que el original, imagen recortada al centro (sin costados difuminados). `componer_jpeg`
  recibe el tipo (lienzo 1080×1350 o 1080×1920) y una escala para la vista previa.
- **Acciones** en `view_planificador._post`: `arte_componer` devuelve el JPEG de la vista previa a media escala (con
  la imagen elegida por `imagen_ia` o la base guardada de una `pieza`; cabeceras `X-Arte-Quitados` y `X-Arte-Sobra`
  para el aviso) y `arte_subir` («Subir mi foto»: pasa por `planificador.convertir_jpeg` y espera como una variante
  más). No llaman a la IA. Al **guardar**, si llega `arte_diseno`, el servidor compone el arte a escala completa y ese
  JPEG es la imagen de la pieza; la imagen original sin texto se guarda en `planificador/arte_base/` y su ruta y el
  diseño van en `datos_ia['arte']` (`base`, `diseno`) para re-componer después. Sin migración.
- **Pantalla** (`_form.html`, `static/js/whatsapp/planificador_arte.js`, `static/css/whatsapp/planificador_arte.css`),
  como PostIA: controles a la izquierda (esquema, posición con el % del estudio, logo, color de la marca, letra, fondo,
  otra versión, subir mía, acercar, márgenes y zonas seguras), vista previa grande al centro que se recompone en vivo
  (300 ms después del último cambio, también al editar título, subtítulo, botón o precio del paso 1), miniaturas de las
  variantes abajo, el copy del post a la derecha (sincronizado con «Texto», «Copiar» y «Otro copy», que solo cambia el
  copy) y «Me gusta, usar este arte». Colores de la marca: `crear_con_ia.colores_para_pantalla` (los de Mi marca; el
  acento es el primer color de apoyo). Pruebas: `whatsapp/test_arte_compositor.py`.
- **Pendiente (lote 3)**: elegir redes y adaptar el arte a cada formato (la función ya recibe el tamaño), reabrir el
  editor al editar una pieza guardada (el servidor ya re-compone desde `datos_ia['arte']['base']` con `pieza`), pasar
  lo que no cupo al copy automáticamente y la grilla de productos.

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

**Dos orígenes (10-dic-2026, pedido del dueño: Reel y Video siguen siendo tipos distintos, «hasta en la
resolución»).** En el paso Contenido, con Reel elegido, el formulario pregunta «¿Cómo haces el reel?» (`origen_reel`,
`ORIGENES_REEL`): **Subir mi video vertical** (primera opción, la marcada en una pieza nueva) o **Armar con imágenes**
(lo de siempre). Sin migración: el video propio va en `video_subido` (el campo del tipo Video) con sus medidas en
`opciones_red['video']`, y `duracion_seg`/`formato` se llenan al guardar; en la pieza el origen se deduce
(`reel_subido(pieza)`: reel con `video_subido`). Un envío sin `origen_reel` (pantalla abierta antes del cambio) es
armado salvo que traiga un video o la pieza ya sea un reel con video propio (`PiezaForm._origen_reel`).
- Reglas del video propio (`errores_reel_subido`, las de Meta para Reels): MP4 o MOV, vertical 9:16 (±1 %) de al menos
  540 × 960 (mejor 1080 × 1920), de 3 a 90 s y hasta 100 MB (en la práctica 90 MB, el tope de subida del sitio,
  `validar_video`). Error claro: «Un reel es vertical 9:16 (1080 × 1920). Tu video es W × H.». `reel.sondear_video` lee
  la rotación del stream (`rotate` o `side_data_list[].rotation`) y da el ancho y alto que se ven: el video del celular
  grabado de pie (guardado acostado con 90°) cuenta como vertical. El navegador avisa lo mismo antes de guardar.
- Guardar con video propio quita las imágenes, la música, el video armado y los clips; volver a «Armar con imágenes» borra
  el video propio. Solo Instagram y Facebook (`REDES_REEL`).
- `video_de_reel(pieza)` (= `video` o `video_subido`) es la única fuente del video del reel: huella (el nombre del
  archivo, igual que antes para los armados), revisión, «esto es lo que pasará», `url_video` del publicador y los
  chequeos «sin video» de Instagram y Facebook, tarjeta y panel.
- No se arma ni gasta cupo: `encolar_reel` lo rechaza (`TEXTO_REEL_NO_SE_ARMA`), el cupo del mes cuenta solo
  `TrabajoVideo` y la cola solo pone un video armado en una pieza sin `video` ni `video_subido`. Tampoco lleva clips con
  IA (`reel_clip._exigir_editable`). El panel muestra el video tal cual, sin fotogramas, armado ni clips.
- La limpieza a los 30 días (`reel_cola.limpiar_videos`) ya borraba `video_subido`.
- JS (`planificador.js?v3.3`): `[data-pl-video-caja]` (el video propio) se ve con Video o con Reel subido;
  `[data-pl-reel-armado]` (textos y música) y la lista de imágenes, solo con Reel armado; `problemaReel` revisa extensión,
  9:16, tamaño mínimo y duración con los metadatos del `<video>`. Pruebas: `whatsapp/test_planificador_reel_subido.py`.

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

### Tarjeta con línea de estado compacta y error completo (5-dic-2026)

Pedido del dueño: "no me gustaba este diseño" (el bloque de color con «PUBLICAR · día · hora · hace…» a la izquierda) y
"no tengo opción para ver el error". El bloque `pl-pieza-cuando` en columna se quitó: encima del título va
`pl-pieza-estado`, con un chip (`linea_estado` de `_linea_estado`: Para revisar, Necesita arreglo, Programada,
Publicando…, Publicada o «Con error · salió en Facebook, falló Instagram») y la fecha en texto (`sáb 5 dic, 14:00 ·
en 4 h`; en publicadas, la hora real de `salio_en`). La lista pasa a tres columnas (miniatura de 56 px, cuerpo y
acciones). En cada fallo, si el detalle de Meta pasa de 110 caracteres, «Ver el error completo» lo despliega
(`<details>` sin JavaScript). `planificador.css?v3.3`.

### Comentarios de todas las redes en un botón y error 9007 de Instagram (5-dic-2026)

- "Comentarios ver todo, no separado": si la pieza salió en varias redes, la tarjeta trae un solo «Comentarios» que
  abre `/comentarios/todas/?medios=<id1>,<id2>` (`url_comentarios_todos`, ids ordenados). La bandeja de comentarios
  acepta `medios` (hasta 10 ids de Graph, solo letras, números y `_`) y avisa «Solo los comentarios de una
  publicación, en todas sus redes» con el enlace para ver todos. Los enlaces por red siguen en «Ver todo».
- Instagram responde 9007 (subcódigo 2207027, «Media ID is not available») cuando la imagen aún no está lista para
  publicarse: es temporal. `clasificar` lo trata como `transitorio` (`CODIGOS_TRANSITORIOS`,
  `SUBCODIGOS_TRANSITORIOS`) y se reintenta con el mismo contenedor, en vez de cerrarlo como «formato rechazado».

### Fichas técnicas por red y tipo, y cifras de las publicadas (5-dic-2026)

Lote 1 del equipo orquestado (`staging_diseno/propuestas/orquestador_contenido.md`). `FichaTecnica` (migración
`0086_fichas_tecnicas`, carga 8 fichas: Instagram y Facebook × publicación, historia, carrusel y reel) guarda medidas,
proporción, peso, formatos, límites de texto y hashtags, si el texto o los enlaces se publican, cantidad de imágenes,
duración y buenas prácticas. `whatsapp/fichas_tecnicas.py`: `ficha(red, tipo)` (caché 5 min, `olvidar()` al editar;
si no hay tabla o ficha, `PREDETERMINADAS`, los mismos números de antes) y `texto_para_ia(red, tipo)` para los
especialistas (lote 2). La revisión y el formulario leen de la ficha: `limites_ig()`, `proporcion_valida_ig(…, tipo)`
y `cantidad_carrusel()` en `planificador.py`. Las edita solo el administrador en `/crm/equipos-marca/fichas/`
(`crm/view_fichas_tecnicas.py`, botón «Fichas técnicas por red» en Equipos de marca).

Pedido del dueño: "falta poner núm. comentarios, likes y visualizaciones": `con_metricas` suma, entre las redes de cada
publicada, la última foto diaria de `MetricaPublicacionDia` (me gusta, comentarios y vistas, o alcance si no hay
vistas); la tarjeta lo muestra bajo el título o «Las cifras llegan con la próxima foto diaria».
`planificador.css?v3.4`. Pruebas: `whatsapp/test_fichas_tecnicas.py`.

### Lista con agenda y nueva pieza por pasos (5-dic-2026)

El dueño eligió las maquetas «C · Lista con agenda» (pantalla principal) y «A · por pasos» (nueva pieza). Solo se
cambió la presentación: los formularios, las validaciones, los POST y las reglas de permiso son los de siempre.

- **Lista (agenda)**: `pestana=tablero` sigue siendo la vista de entrada, ahora como agenda (el conmutador dice
  «Lista | Calendario»). Arriba, píldoras por estado que filtran (`estado`): Todas, Necesitan arreglo, Para revisar,
  Programadas, Publicándose (solo si hay) y Publicadas, con su número (`condicion_pestana`); la de entrada es Todas
  (antes se entraba en la primera pestaña con piezas). Debajo, una sola línea de filtros que se aplica al cambiar
  (`form[data-pl-auto]`): buscar, red, cuenta, estado y tipo, y «Quitar filtros». La cuenta (`cuenta=<id>` o
  `cuenta=todas`) arranca con la del selector del encabezado (`bandeja.cuenta_del_encabezado` sobre
  `planificador.cuentas_destino`) cuando la URL no trae `cuenta`; «Todas las cuentas» manda `cuenta=todas` para que
  el encabezado no vuelva a mandar.
- **Grupos** (`GRUPOS_AGENDA`, `condicion_grupo` en SQL y `grupo_de` en Python, con la misma regla): «Atrasadas y con
  error» (Necesitan arreglo: con error o borrador con la hora vencida; la más reciente primero) → «Hoy» (antes de
  mañana a las 00:00, incluidas las que esperan desde antes) → «Mañana» → «Esta semana» (de pasado mañana a hoy + 6
  días) → «Más adelante» → «Publicadas» (en Todas, las de los últimos `DIAS_PUBLICADAS` = 7 días; con el filtro
  Publicadas, todas). Cada grupo dice su fecha o rango y cuántas piezas tiene. La paginación (24 filas) recorre los
  grupos en ese orden: un conteo para las píldoras y los grupos, y una consulta por grupo que entra en la página.
- **Fila** (`_tarjeta.html`, `_acciones_fila`): hora y día («Hoy», «Mañana», «Ayer» o «Sáb 5»; en las publicadas, la
  hora real), miniatura, título (con «IA» si se hizo con IA), texto en una línea, cuentas y medio, el chip de
  `_linea_estado` con cuánto falta o hace cuánto y quién aprobó o creó, «Ver el error completo» en los fallos, las
  cifras de `con_metricas` en las publicadas, una acción principal por estado (Revisar y aprobar, Corregir, Cambiar
  fecha y hora, Reintentar, respuestas o comentarios de la publicada, Ver) y el menú ⋯ (dropdown de Bootstrap) con el
  resto: Ver o Ver todo, Cambiar fecha y hora, Publicar ahora (con su confirmación), Editar y Editar con IA. Aprobar,
  Descartar y Volver a borrador siguen en el detalle (`#pl-modal-ver`). El modal de fecha y hora se incluye con
  `solo_modal=True` (el botón lo pone la fila o el menú).
- **URL de otras pantallas**: `?pestana=tablero&estado=<arreglar|revisar|programada|publicada>` (Publicaciones y el
  Panel) abre la agenda con ese estado; `estado=borrador|error` y `pestana=piezas|aprobacion|publicadas` siguen
  mapeados como antes. El calendario (`pestana=plan`) no cambió.
- **Nueva pieza por pasos** (`_form.html`, `planificador.js`): los mismos campos en cuatro paneles dentro de
  `#pl-modal-pieza` con la barra de pasos (Qué, Dónde, Contenido, Cuándo, con un resumen de lo elegido) y
  Atrás/Siguiente. 1 Qué: el tipo es ahora un grupo de radios (`name="tipo"`, tarjetas con medidas). 2 Dónde: las
  cuentas como botones con su red; cada una lleva `data-pl-tipos` (los tipos que su red admite según `REDES_*`) y se
  apaga con «no admite este tipo» si no admite el elegido. 3 Contenido: Crear con IA (Solo texto, Solo imagen, Texto
  e imagen y Video) y, debajo, «o escríbelo tú» con los campos de siempre. 4 Cuándo: «Ahora» (solo quien aprueba: al
  enviar pone la hora del servidor + 2 minutos, corrigiendo el reloj del navegador con `data-pl-ahora`, y solo deja
  «Guardar y aprobar») o «Programar» con la fecha y hora, «Esto es lo que pasará», y «Guardar para revisar» /
  «Guardar y aprobar» con las reglas de aprobación de siempre. Sin JavaScript se ven los cuatro pasos a la vez. Abre en
  el primer paso con un error (`_paso_inicial`), en Contenido al editar y en Qué en una pieza nueva; `?nueva=1&tipo=`
  sigue eligiendo el tipo.
- **Video** (estado al 5-dic-2026): el único video que el planificador publica es el del reel, que el servidor arma con
  3 a 5 imágenes y los textos (`reel_cola`); la IA puede convertir hasta 2 escenas en clips con MiniMax
  (`reel_clip`, clave `claves_defecto` «video») desde el detalle, después de guardar. No existe subir un video propio
  (no hay campo en `PiezaForm`), ni video en publicación, historia o carrusel (`MedioPublicacion` solo guarda
  imágenes; `planificador_publicar` solo manda video con `media_type=REELS` en Instagram y `/video_reels` en
  Facebook). Por eso el botón «Video» de Crear con IA (`_video_ia`) está activo solo con el tipo Reel y la clave de
  video asignada («Esto es lo que pasará»: los clips se piden en el detalle); sin clave dice «Para generar videos
  asigna una clave en Configurar IA › Claves por defecto › Video» con el enlace a `/crm/centro-ia/claves/` si el rol
  lo abre; con publicación o historia, que todavía no se publica video; con carrusel, que solo lleva imágenes. «Subir
  mi video» sale apagado con el motivo. Desde el 6-dic-2026 el video propio existe (tipo Video, hoy solo TikTok: ver
  «Video propio en TikTok»). Queda pendiente (backend): ese mismo video en Instagram (REELS con `share_to_feed`),
  historias de video (Instagram `STORIES` con `video_url`, Facebook `video_stories`) y video de página en Facebook
  (`/videos`).
- `planificador.css?v3.5`, `planificador_ia.css?v1.4`, `planificador.js?v3.0`. Pruebas: `whatsapp/test_planificador_agenda.py`.

### Video propio en TikTok (6-dic-2026)

Para la revisión de la app en TikTok for Developers (Login Kit + Content Posting API «Direct Post»): una pieza de tipo
**Video** con un archivo que sube la persona, publicada en una cuenta de TikTok conectada por OAuth
(`.ai/docs/tiktok_oauth.md`). Nada sale sin aprobación: se guarda en borrador, se revisa con «Esto es lo que pasará» y
la aprueba el dueño o un supervisor de la cuenta; después la tarea de siempre (`publicar_pendientes`) la publica.

**Modelo** (`0088_video_tiktok`, a mano, sin ejecutar): `PublicacionProgramada.video_subido` (`ruta_video_subido`:
`planificador/u<id>/<aaaa>/<mm>/<uuid4>.<mp4|mov|webm>`, `FileExtensionValidator(['mp4','mov','webm'])`,
`validate_file_size_100mb`) y `opciones_red` (JSON por red: `video` con segundos, ancho, alto, extensión, bytes y nombre;
`tiktok` con cuenta, privacidad, comentarios, dúo, stitch, divulgar, marca propia, contenido de marca, apodo y usuario).
El video subido es distinto de `video` (el MP4 que arma la cola de reels): el campo y las opciones no dependen del tipo,
así que después pueden servir para publicación, historia o reel en Instagram y Facebook. Tipo `video` en
`TIPO_CHOICES` y red `tiktok` en `DestinoPublicacion.RED_CHOICES`.

**Reglas** (`planificador.py`): `PROVEEDOR_RED`/`ICONO_RED` con `tiktok`; `cuentas_destino` y `cuentas_para` ofrecen solo
las cuentas de TikTok con `config_oauth` (las de mensajes directos no publican); `REDES_VIDEO = ('tiktok',)` y
`REDES_PUBLICACION = ('instagram','facebook')`: el paso «Dónde» apaga TikTok en los demás tipos y apaga Instagram y
Facebook en Video. `cuenta_lista` mira el token de `config_oauth`. La huella de un video suma el archivo y las opciones
de TikTok. Tolerancia de 3 h como una publicación.

**Formulario** (`PiezaForm._limpiar_video`, en el servidor): una sola cuenta de TikTok y ninguna otra red; video nuevo
(`validar_video`: extensión, hasta `MAXIMO_VIDEO_SUBIDO_MB` = 90 MB, cabecera `ftyp` o EBML, `reel.sondear_video`
con ffprobe y de 3 s a 10 min) o el que ya tiene la pieza; texto hasta 2.200 caracteres (descripción en TikTok);
`creator_info` en vivo (`creador_tiktok`): privacidad elegida entre las que devuelve (sin valor por defecto), dúo,
comentarios o stitch encendidos solo si la cuenta los permite, contenido comercial con al menos una opción, contenido de
marca nunca privado y la duración máxima de la cuenta. Un video nuevo reemplaza al anterior; si la pieza deja de ser
video, se borran su video y sus opciones. Mientras TikTok tiene el video (destino con `publish_id`), la pieza no se
edita, no vuelve a borrador ni se descarta (`en_tiktok`, `TEXTO_EN_TIKTOK`).

**Pantalla** (paso 1 «Video»; paso 3 `_video_tiktok.html`; JavaScript al final de `planificador.js`):

| Lo que pide TikTok (Content Sharing Guidelines) | Cómo se cumple |
|---|---|
| Mostrar quién publica (`creator_info`) | GET `?tiktok_creador=<cuenta>` (`_tiktok_creador_json`, solo cuentas del usuario; ajena = 404) al elegir la cuenta: foto, apodo y @usuario |
| Si la cuenta no puede publicar ahora, avisar | «TikTok no deja publicar a esta cuenta en este momento…» y no se puede guardar |
| Duración contra `max_video_post_duration_sec` | En el navegador (duración del video elegido) y en el servidor |
| Título editable | El campo Texto es la descripción (hashtags y menciones) |
| Privacidad: solo las opciones de `creator_info`, sin valor por defecto | `<select>` con solo «Elige una opción» hasta que llegan las opciones; nunca se marca una sola; obligatoria |
| Comentarios, dúo y stitch: apagados por defecto, deshabilitados si la cuenta no los permite | Tres interruptores apagados; deshabilitados con «(tu cuenta no lo permite)» |
| Contenido comercial: apagado; «Tu marca» / «Contenido de marca»; al menos uno; etiqueta | Interruptor «Revelar contenido comercial», dos casillas, «Indica si tu contenido te promociona a ti, a un tercero o a ambos.», «Tu video se etiquetará como «Contenido promocional» / «Colaboración pagada»» |
| Contenido de marca no puede ser privado | «Solo yo» se deshabilita con «El contenido de marca no puede ser privado.» |
| Declaración antes de publicar | «Al publicar, aceptas la Política de Confirmación de Uso de Música de TikTok» (y «la Política de Contenido de Marca y» si es de marca), con sus enlaces, en el paso Contenido y junto a Aprobar |
| Vista previa | `<video>` del archivo elegido (o del guardado) en el formulario, en el detalle y en la fila |
| Consentimiento expreso | Nada sale sin «Guardar y aprobar» o «Aprobar»; «Esto es lo que pasará al aprobar» lista cuenta, privacidad, interacciones, etiqueta, hora y que TikTok tarda unos minutos |
| Avisar que tarda en procesarse | «Después de publicar, TikTok puede tardar unos minutos…» |

Sin la auditoría de TikTok, la revisión, el formulario y «Esto es lo que pasará» avisan (amarillo, no impide aprobar)
que el video sale privado; con `ParametroSistema` `tiktok_publicacion_auditada` = 1 el aviso se va. Los botones de
guardar se apagan con «Para guardar el video falta: …» mientras falte algo.

**Publicador** (`planificador_publicar._publicar_tiktok`): cliente con el token renovado (`token_vigente`);
`publicar_video` con la privacidad y las opciones guardadas (vuelve a consultar `creator_info`; si la privacidad ya no
está, error sin publicar); el `publish_id` va a `id_contenedor` en cuanto TikTok acepta, antes de subir; después
`/v2/post/publish/status/fetch/` hasta 6 veces cada 10 s dentro del plazo de la corrida. `PUBLISH_COMPLETE` → publicada
(id público y enlace `https://www.tiktok.com/@<usuario>/video/<id>` si es público; si es privado o está en moderación,
sin id: el detalle dice «Salió en TikTok. Si es privado o TikTok todavía lo revisa…»); `FAILED` → error con el motivo
en español (`api_contenido.FALLOS`; `internal` se reintenta con una subida nueva); en proceso → se revisa en 5 minutos
sin gastar intento y sin volver a subir (la tolerancia ya no aplica: TikTok tiene el video; 6 h después de la hora
pasa a revisar). Errores: acceso vencido espera la reconexión sin gastar intento; red, tiempo, límite de tasa, subida
cortada o 5xx se reintentan (+5 y +15 min); el resto, error con el texto de `api_contenido.MENSAJES`. La conciliación
de un destino colgado sin `publish_id` lo devuelve a la cola (TikTok no recibió nada); con él, consulta el estado.
`reel_cola.limpiar_videos` borra el video subido 30 días después de publicado o 24 horas después de descartado.

**Dos formas de enviar y fotos** (pedido del dueño, 6-dic-2026: «¿cómo haríamos con la música que usa TikTok?»). En
el paso Contenido, con una cuenta de TikTok, se elige (`tiktok_modo`, `opciones_red['tiktok']['modo']`):

- **Publicar directo** (Direct Post, `video.publish`): lo de arriba. El video sale con el audio que trae el archivo: por
  API no se puede elegir un sonido de la biblioteca de TikTok (ninguna página de Content Posting lo ofrece).
- **Enviar a TikTok como borrador** (Upload, `video.upload`;
  https://developers.tiktok.com/doc/content-posting-api-reference-upload-video): `/v2/post/publish/inbox/video/init/`
  solo con `source_info` (sin texto ni privacidad) y la misma subida por trozos. El video llega a la bandeja de la app
  de TikTok de la cuenta; la persona toca la notificación, le pone música de TikTok y lo publica ahí. Con
  `SEND_TO_USER_INBOX` el destino queda en el estado nuevo **`enviada`** («Enviado a TikTok como borrador»; cuenta como
  terminado para la pieza, que queda publicada con el chip «Enviado a TikTok como borrador» o «Publicada · TikTok:
  borrador en la app» si otras redes sí salieron). TikTok acepta como mucho 5 envíos pendientes cada 24 h
  (`spam_risk_too_many_pending_share`). La pantalla dice: «¿Quieres ponerle música de TikTok? Envíalo como borrador y
  termínalo en la app…».

**Foto y carrusel de fotos en TikTok** (https://developers.tiktok.com/doc/content-posting-api-reference-photo-post):
los tipos Publicación (1 imagen) y Carrusel (2 a 10) aceptan una cuenta de TikTok junto a Instagram y Facebook.
`/v2/post/publish/content/init/` con `media_type=PHOTO`, `post_mode` `DIRECT_POST` (`video.publish`) o `MEDIA_UPLOAD`
(`video.upload`, a la bandeja; exige la app de TikTok 31.8 o más nueva) y `source_info` `PULL_FROM_URL` (el único que
admite) con `photo_images` (hasta 35 URL) y `photo_cover_index` 0. TikTok descarga cada JPEG de
`BASE_URL_PRODUCCION` + `/media/planificador/...` (los mismos que ya descarga Meta: https, sin redirección, `/media/`
público sin listado); la URL debe estar en un dominio o prefijo verificado en URL properties
(https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide): el prefijo `https://mensajeria.broktech.com.ec/`
cubre todo `/media/`, siempre que `BASE_URL_PRODUCCION` sea esa dirección. Formatos JPEG o WebP, hasta 1080p y 20 MB por
foto: `convertir_jpeg` ya entrega JPEG de 1080 px de ancho y menos de 8 MB. En directo: privacidad, comentarios (dúo y
stitch no aplican a fotos), contenido comercial y **«Añadir música automáticamente»** (`auto_add_music`: TikTok pone una
canción recomendada que la persona puede cambiar en la app); en borrador, solo la descripción. El texto va como
`description` (hasta 4.000 caracteres). Historias y reels armados no van a TikTok (`TIPOS_TIKTOK`); el paso «Dónde» lo
dice («Qué acepta cada red…») y apaga la cuenta. Riesgo conocido: entre la respuesta de `content/init` y guardar el
`publish_id` no hay subida que cortar; si el proceso muere justo ahí, la conciliación vuelve a la cola y podría
publicar dos veces (ventana de milisegundos).

**Límites de tamaño**: nginx del sitio deja pasar 100 MB por petición (`client_max_body_size 100M` en
`sites-enabled/fastchatdj.conf`); por eso el video se limita a 90 MB (deja lugar al resto del formulario) y el
navegador lo revisa antes de subir. TikTok acepta hasta 4 GB y `api_contenido.MAXIMO_VIDEO` es 500 MB: para subir más
hay que ampliar nginx y `MAXIMO_VIDEO_SUBIDO_MB` (y el validador del modelo, hoy de 100 MB).

`planificador.css?v3.6`, `planificador.js?v3.1`. Pruebas: `whatsapp/test_planificador_tiktok.py`.

### «Publicar ahora en <redes que faltaron>» (6-dic-2026)

Caso real (pieza 2, 4-dic-2026): salió en Facebook, falló Instagram (9007, hoy transitorio) y 42 h después quedó sin
salida: «Reintentar» exige la tolerancia y editar o cambiar la hora no se permite porque una red ya salió. Ahora una pieza
en `error` con al menos un destino publicado (o enviado a TikTok como borrador) y otros en `error`/`revisar`, con la
tolerancia vencida, trae **«Publicar ahora en <redes>»** (acción principal de la fila, lleva al detalle). El detalle
muestra «Esto es lo que pasará al publicar ahora en …» (`que_pasara_faltantes`: en qué cuentas sale, que donde ya salió
no se vuelve a publicar, que sale con el texto y la imagen aprobados y que antes se revisa si ya había salido) y el botón,
con confirmación. POST `publicar_faltantes` (`planificador.publicar_faltantes`): solo quien aprueba en las cuentas que
faltan (`puede_aprobar` sobre esos destinos; un asesor recibe 403), la huella aprobada debe coincidir, pone en la cola
solo esos destinos con `_reiniciar(conservar_contenedor=True)` (la conciliación del contenedor de Instagram evita
duplicar), deja la pieza en `publicando` y anota en `opciones_red['publicar_faltantes']` quién, cuándo y qué destinos
(además del registro de `log`). La tarea usa `planificador.vence_destino`: para esos destinos la tolerancia se cuenta
desde el pedido. «Reintentar» fuera de tolerancia con una red ya publicada ya no dice «edítala y elige una nueva hora»
sino «usa «Reintentar ahora» en …» (desde el 7-dic-2026, ver «Fallo parcial por red»). Sin ninguna red publicada, todo sigue igual. Pruebas en
`whatsapp/test_planificador_tiktok.py` (`PublicarFaltantesTest`).

**Las otras dos salidas** (mismo caso, pedidos del dueño del 6-dic-2026), en el mismo bloque del detalle y con los
mismos permisos:

- **«No publicar en <redes>» (dejar así)** (`planificador.dejar_asi`, POST `dejar_asi`): «Esto es lo que pasará» (queda
  publicada donde salió, no se borra nada, en las demás no saldrá, sale de «Necesitan arreglo», no se deshace). Sin
  estado ni migración nuevos: los destinos que fallaron pasan al borrado lógico de siempre (`status=False`) y
  `opciones_red['no_publicado']` guarda red, cuenta, quién, cuándo y el error que tenían. La pieza queda `publicada`
  (cuenta en Publicadas, no en «arreglar»); el chip dice «Publicada · no se publicó en Instagram» y el detalle lista «No
  se publicó · Lo dejó así <persona> el <fecha>». Como ya no hay destinos con error, ninguna acción la reabre.
- **«Corregir y publicar en <red>»** (`planificador.corregir_red`, POST `corregir_red` con `red` y `texto_red`): cambia
  solo el texto de esa red en `opciones_red['texto_red']` (`texto_para` y TikTok lo usan; el texto de la pieza, el que
  salió en la otra red, no cambia), lo aprueba quien lo pide (huella nueva, que incluye los textos por red), descarta el
  contenedor y pone en la cola solo ese destino con la tolerancia desde ahora. El detalle muestra «Texto corregido para
  <red>». La imagen no se cambia por red (haría falta un campo de imagen por destino o por red); para eso:
- **«Duplicar para <red>»** (`planificador.duplicar_para`, POST `duplicar_para` con `destino`): pieza nueva en borrador
  con el texto (el corregido para esa red, si hay), copias de la imagen, de las imágenes del carrusel o del video, y
  solo esa cuenta; abre el editor. Si el fallo fue de formato, el bloque avisa que pudo ser la imagen
  (`AVISO_FORMATO`). Un reel duplicado hay que volver a armarlo.

### Fallo parcial por red: «Reintentar ahora», «Editar y reintentar» y «Descartar esta red» (7-dic-2026)

Pedido: una pieza que sale en unas redes y falla en otras quedaba a medias y se cerraba con el script manual
`staging_diseno/cerrar_pieza_parcial.py`. Ahora se arregla desde la propia pieza, red por red; **el script ya no hace
falta** (no se borró: queda como respaldo). Sin migración: todo va en `opciones_red` y en el borrado lógico del destino.

- **Dónde**: en la fila de la lista (debajo de cada red que falló), en el detalle (`#pl-modal-ver`, bloque «Publicada en
  2 de 3 · 1 con error» o «Qué falló, red por red», arriba de las acciones) y, resumido, en la tarjeta del calendario.
  Cada destino con `error` o `revisar` de una pieza `error` o `publicando` (`planificador.fallidos`) muestra la red y la
  cuenta, el motivo corto y el detalle que guardó la tarea (sin tokens), «Falló el <fecha>» (`fecha_modificacion` del
  destino) e «Intentos: N de M», y **a quién le toca y qué hacer** (`planificador.explicar_fallo`): por código
  (`QUE_HACER`: formato, contenedor, sin imagen y rechazo → «Te toca a ti… Editar y reintentar»; sin respuesta en los
  intentos automáticos → «Le toca a la red… Reintentar ahora en unos minutos»; fuera de hora, por revisar, cuenta
  eliminada, tipo). En un error de permiso decide el **traductor único** `seguridad.fallos_permisos`: al fallar, la
  tarea guarda la traducción de ESE destino (a quién le toca, permiso y código) en
  `opciones_red['permisos_red'][<id del destino>]` (`Publicador._anotar_permiso`, con la pieza bloqueada) y la pantalla
  la lee con `planificador.traduccion_permiso`, sin consultas: le toca a la plataforma (la app no tiene el permiso
  aprobado: «avisa a tu administrador») o a quien conectó la cuenta («Reconecta la cuenta en Conexiones…»), con el
  nombre del permiso. Nunca se usa el último fallo de la cuenta, que puede ser de otra pieza. Si el destino no tiene
  traducción anotada (falló antes de este lote o no se pudo anotar), se busca el `FalloPermisoRed` de ESE intento
  (misma cuenta, origen «publicar», fecha entre el último intento − 1 min y el fallo + 1 min; una consulta por página,
  `planificador.traducciones_del_intento`) y, si no aparece, un texto neutro: «Falta un permiso: revisa en Conexiones
  si hay que reconectar la cuenta o si la app aún no tiene aprobado el permiso», nunca «Te toca a ti».
  Las redes que salieron muestran «En <red> (<cuenta>) sí salió» con «Ver en <red>» (`enlace_publicado` https).
- **Estado derivado** (`view_planificador._resumen_redes`): si la pieza salió en algunas redes y no en todas, el chip de
  la fila, la cabecera del detalle y el aviso de la tarjeta del calendario dicen «Publicada en 2 de 3 · 1 con error» (y
  «· 1 publicándose»); el total cuenta solo las redes que siguen en la pieza. Una red descartada a propósito se nombra
  aparte y sin alarma: «Publicada en Facebook · Instagram descartada por Ana el 07/12», en verde (sin «con error» ni
  rojo) y sin aviso en la tarjeta del calendario; el rojo queda para lo que sigue pendiente de una persona. Sustituye a
  «Con error · salió en…, falló…» y a «Publicada · no se publicó en…». La regla del estado de la pieza vive en un solo lugar:
  `planificador_publicar.estado_de(destinos)`, que usan la tarea (`recalcular`) y las tres acciones.
- **Reintentar ahora** (POST `reintentar_red`, `planificador.reintentar_destino`): solo ese destino vuelve a la cola con
  los intentos en cero y conservando el contenedor de Instagram o la foto de la historia (la tarea concilia: no publica
  dos veces); los que ya salieron no se tocan. La tolerancia se cuenta desde el pedido (`opciones_red['publicar_faltantes']`,
  la misma marca de «Publicar ahora en…», ahora con la unión de los destinos pedidos), así que también sirve fuera de
  la hora original. La vista lanza la tarea en el acto (`lanzar_publicacion`). No se ofrece para cuenta eliminada, tipo
  no disponible ni pieza cambiada (`CODIGOS_SIN_REINTENTO`) y se niega mientras otra red de la pieza se está publicando.
  Confirmación con «Esto es lo que pasará: Sale ahora solo en Instagram (@cuenta)…; en Facebook (…), donde ya salió, no
  se vuelve a publicar.»; si ya pasó la hora original empieza con «Estaba programada para el dd/mm a las hh:mm y esa
  hora ya pasó: sale ahora…».
- **Facebook por revisar y sin texto** (`planificador.sin_texto_por_revisar`: publicación o carrusel cuyo texto para
  Facebook está vacío): la tarea no lo reconoce por el texto, así que reintentarlo podía publicarlo dos veces. Ahora
  «Reintentar ahora» primero revisa la página (`planificador_publicar.comprobar_sin_texto` →
  `Publicador.buscar_sin_texto` → `MessengerService.posts_en_ventana`: los posts de la página entre el intento anterior
  − 10 min y el intento + 15 min, con `since`/`until`, timeout de 10 s; sin texto, del tipo de la pieza según
  `attachments{type}` —photo, album o share— y no anotados en otro destino). Uno solo y la ventana completa: queda
  publicada con ese post y no se vuelve a publicar. Ninguno y la ventana completa: vuelve a la cola. Varios, más
  páginas de resultados, un tipo desconocido, timeout o error: exige la casilla «Revisé la página y no salió»
  (`revisado=1`, validada en el servidor; sin ella, `TEXTO_CONFIRMAR_REVISADO`) y, con ella, el destino vuelve a la cola
  sin el intento anterior, así que la tarea publica sin volver a buscar. La pantalla muestra la casilla (obligatoria),
  «Abrir la página en Facebook» y «Descartar esta red». La tarea usa la misma búsqueda antes de volver a publicar un
  Facebook sin texto (si hay varios posibles, pasa a revisar).
- **Editar y reintentar** (POST multipart `editar_red`, `planificador.editar_destino`; solo si el fallo es de contenido:
  `CODIGOS_CONTENIDO` = formato, contenedor, sin imagen, rechazo): ventana `.pl-modal-red` con «Qué pasó», el texto solo
  para ESE destino (`opciones_red['texto_destino'][id]`) y, en publicación o historia, una imagen nueva solo para él
  (`opciones_red['imagen_destino'][id]`; validadores del modelo, JPEG de 1080 px y la proporción del feed de
  Instagram). Otra cuenta de la misma red no cambia. `texto_para(pieza, red, destino)` y `url_publica(pieza, red,
  destino)` los usan al publicar (los `texto_red`/`imagen_red` por red de lotes anteriores se siguen leyendo); la
  huella los incluye. Quien lo pide aprueba solo ese destino (`opciones_red['aprobado_destino'][id]`: quién y cuándo;
  la aprobación de la pieza no cambia), se descarta el contenedor de ese destino y sale en el acto. En carrusel, reel y video las imágenes o el video no se cambian por red: la ventana ofrece «Duplicar para <red>».
  Una imagen por red reemplazada, la pieza descartada o la limpieza de los 30 días (`limpiar_medios`) borran el archivo.
- **Descartar esta red** (POST `descartar_red`, `planificador.descartar_red`): borrado lógico de ese destino con el
  rastro de siempre (`opciones_red['no_publicado']`: red, cuenta, quién, cuándo y el error), el estado de la pieza sale
  de las demás redes (publicada si todas salieron) y, si seguía aprobada, la huella se rehace sin esa cuenta para que la
  tarea siga con las pendientes. No se descarta la única red de la pieza (se descarta la pieza completa). Confirmación
  con «Esto es lo que pasará: No se publicará en Instagram (@cuenta); la pieza queda publicada en Facebook… Queda anotado
  quién lo decidió y cuándo, y no se puede deshacer.»
- **Permisos y candados**: los de aprobar sobre la cuenta de la red que falló (dueño o supervisor de esa cuenta,
  `puede_aprobar(usuario, pieza, [destino])`, como el antiguo «Publicar ahora en…»); a un asesor la pantalla no le
  muestra los botones y el servidor responde 403; una pieza ajena responde como inexistente.
  Todo por POST con CSRF y registrado con `core.funciones.log` («Reintentó ahora / Editó y reintentó / Descartó sin
  publicar la red del destino N en la pieza M»). Cada acción bloquea la pieza (`select_for_update`, el mismo orden que
  la tarea) y vuelve a leer el destino con candado: un doble clic o la tarea que ya lo tomó responden «Esa red ya no
  tiene error…». Reintentar, editar y descartar esperan si otra red de la pieza se está publicando en ese momento.
  `recalcular` (la tarea) bloquea la pieza antes de leer los destinos, así que no puede dejar en «error» una pieza a la
  que alguien acaba de poner un destino en la cola; y, como red de seguridad, cada corrida empieza con
  `rescatar_atascadas`: una pieza en error o publicada con algún destino pendiente, programada en los últimos 7 días
  (`DIAS_RESCATE`), vuelve a derivar su estado; la tarea solo la publica dentro de la tolerancia de su destino y, si ya
  pasó, la deja en error «No salió a tiempo» para que decida una persona. El script de aplicación muestra antes, solo
  leyendo, cuántas piezas tomaría hoy.
- **Reintentos automáticos** (ya existían; no cambian): solo los fallos pasajeros se reintentan solos —sin respuesta al
  crear el contenedor, 5xx, 429, códigos de Graph 1, 2 y 9007 (subcódigo 2207027) o `is_transient`; en TikTok red,
  tiempo, límite de tasa, subida cortada o 5xx— a los +5 y +15 minutos, con un máximo de 3 intentos
  (`ESPERAS_REINTENTO`, `max_intentos`); al tercero el destino queda con error «agotado». El cupo o la tasa de Meta (4,
  9, 17, 32, 613) y el acceso vencido posponen 60 o 15 minutos sin gastar intento. Los fallos de permiso, de contenido
  (formato) y el resto son error inmediato, sin reintento automático: esos los atiende una persona con las acciones de
  arriba. Sin respuesta al publicar (timeout) no se reintenta: se concilia.
- Se retiraron «Publicar ahora en <redes>», «Corregir y publicar en <red>» y «No publicar en <redes>» (§ anterior) con
  sus POST y funciones (`publicar_faltantes`, `corregir_red`, `dejar_asi`): lo reemplazan las tres acciones por red, y
  así no queda una segunda vía con otras reglas. `duplicar_para` sigue (lo ofrece «Editar y reintentar»). El
  «Reintentar» de la pieza entera (en el detalle, «Reintentar todas las redes con error», solo si fallaron dos o más
  redes y dentro de la tolerancia) aplica las mismas guardias: se niega si una red se está publicando o si hay un
  Facebook por revisar sin texto, y no reintenta cuenta eliminada, tipo ni pieza cambiada.
- `planificador.css?v3.8`, `planificador.js?v3.2` (confirmación con `data-pl-pasara` como texto del aviso; la ventana
  `.pl-modal-red` se mueve al `<body>` y, abierta desde el detalle, cierra el detalle y lo vuelve a abrir al cancelar).
  Pruebas: `whatsapp/test_planificador_por_red.py`.

**Prueba rota de historias (7-dic-2026)**: `whatsapp.test_planificador_historias` fallaba en producción (2 fallos) y
`whatsapp.test_planificador_agenda` (1) por la misma causa: comparaban la lista completa de tipos
(`TIPOS_HABILITADOS`, las opciones del selector y las de «Video» de Crear con IA) escrita antes del lote de TikTok, que
agregó a propósito el tipo `video` (migración 0088). El código está bien; se corrigieron las pruebas para incluir
`video`.

### LinkedIn y YouTube como destinos (7-dic-2026)

Una pieza puede ir también a una página de LinkedIn y a un canal de YouTube conectados por OAuth (`config_oauth`,
`.ai/docs/linkedin_youtube.md`). Migración `0092_destinos_linkedin_youtube` (a mano; depende de `0091_cierre_al_agradecer`):
solo amplía `DestinoPublicacion.RED_CHOICES`. Script: `staging_diseno/aplicar_planner_linkedin_youtube.sh`.

- **Tipos** (`TIPOS_POR_RED_OAUTH`): LinkedIn, publicación (texto solo o con imagen, hasta 3.000 caracteres) y video
  (solo MP4, `TEXTO_LINKEDIN_MP4`); YouTube, solo video. El video propio sale como video en TikTok, LinkedIn y
  YouTube (`REDES_VIDEO_PROPIO`) y, desde el 10-dic-2026, como reel en Instagram y Facebook (`REDES_DEL_VIDEO`; ver
  «Un video a todas las redes»); `REDES_VIDEO` sigue siendo solo TikTok para lo propio de TikTok. Las cuentas salen de
  `cuentas_destino` (`REDES_OAUTH`: sin `config_oauth` no se ofrecen) y `cuenta_lista` mira su token.
- **YouTube pide** (paso Contenido, `_youtube_opciones.html`; validado en el servidor con `youtube.views._validar`, las
  mismas reglas y textos de la pantalla de YouTube): título, privacidad elegida sin valor por defecto (público, no
  listado, privado), «¿Está hecho para niños?», «¿Tiene contenido alterado o sintético realista?» y «¿Tiene promoción
  pagada?» obligatorios, etiquetas y avisar a los suscriptores. La descripción es el texto de la pieza (o el corregido
  para ese destino). Se guarda en `opciones_red['youtube']` y entra en la huella. La revisión antes de publicar lo exige
  y avisa la cuota.
- **Cuota de YouTube**: `ServicioYouTube.subir` reserva `youtube.cuota` (100 subidas diarias de la plataforma,
  `YOUTUBE_SUBIDAS_DIARIAS`, y el tope por canal, `YOUTUBE_SUBIDAS_POR_CUENTA`; la cuota general de 10.000 unidades).
  Si se llegó al tope, el destino se pospone 60 min sin gastar intento con el mensaje de `CuotaAgotada`; si pasa la
  tolerancia, queda «No salió a tiempo». En el Planificador se suma el tope por dueño de subidas
  (`TOPES_POR_DUENO['videos.insert']`, `YOUTUBE_SUBIDAS_POR_DUENO`, 20 por defecto: todos sus canales juntos). Si
  YouTube no llegó a recibir ninguna parte (`ErrorRed.subida_empezada` falso: sin sesión de subida o rechazo al
  pedirla), `subir` devuelve la reserva de la plataforma y del canal (`cuota.devolver`) y el Planificador la del dueño;
  ese fallo se reintenta solo y sin buscar (el intento no cuenta como «anterior»). Si ya se enviaron bytes, la reserva
  queda y el destino pasa a revisar, nunca a reintento automático. La búsqueda de YouTube cuenta contra las lecturas
  del dueño (`lectura`).
- **Límites de video** (al programar, en `PiezaForm._limpiar_video`, y dichos en el formulario,
  `TEXTO_LIMITES_VIDEO`): LinkedIn, MP4 de 75 KB a 500 MB y de 3 s a 30 min (`URL_LIMITES_LINKEDIN`); YouTube, hasta
  15 min si el canal no está verificado (`URL_LIMITES_YOUTUBE`; verificado, 256 GB o 12 h). El Planificador además
  limita todo video a 3 s–10 min y 90 MB (nginx).
- **Publicar** (`Publicador._publicar_li_yt`): YouTube con `ServicioYouTube.subir` (enlace `watch?v=<id>`); LinkedIn
  con `ServicioLinkedIn.publicar` como la página (texto, imagen —la del destino si se cambió— o video; enlace
  `feed/update/<urn>`). El id que devuelve la red se guarda en el acto. Errores (`_fallo_li_yt`, con el texto seguro de
  `ErrorRed`): acceso vencido espera la reconexión; red, 429 o 5xx se reintentan (+5 y +15 min, 3 intentos); 403 es
  permiso, 400/422 formato, el resto rechazo; **subida sin confirmar o cortada por tiempo pasa a revisar** (nunca se
  repite a ciegas). El interruptor `conexion_linkedin_permisos_comentarios` no se consulta al publicar.
- **Sin duplicados** (`Publicador.buscar_li_yt`): antes de volver a publicar un destino ya intentado, y al conciliar uno
  colgado, se buscan los 10 últimos videos del canal (mismo título) o publicaciones de la página (mismo texto, tal cual
  o escapado para LinkedIn), con fecha entre el intento − 10 min y el intento + 15 min y no anotados en otro destino.
  Uno solo: queda publicado. Ninguno y la lista cubre la ventana: vuelve a la cola. DUDOSO (pasa a revisar) si hay
  varios con el mismo título o texto, otra publicación en la ventana que no coincide, la coincidencia ya anotada en
  otro destino, una fecha que falta, la lista no llega al inicio de la ventana, en YouTube la subida es de hace menos
  de 30 min (`ESPERA_LISTA_YOUTUBE`: un video nuevo tarda en aparecer), no se pudo consultar o el dueño ya usó sus
  lecturas. En LinkedIn el texto se compara tal cual, sin las barras de escape y con `%5F`/`%7E` decodificados.
- **Comentarios**: la fila y el detalle no enlazan «Comentarios» de LinkedIn ni de YouTube (su bandeja es en vivo y no
  filtra por una publicación); enlazan la publicación en la red («Ver en LinkedIn/YouTube»). «Reintentar ahora» de un LinkedIn o YouTube por revisar hace la misma comprobación y, si no se puede saber,
  exige «Revisé la página y no salió» (`sin_texto_por_revisar`), como en Facebook sin texto.
- Todo lo del fallo parcial por red aplica: tres acciones por destino, texto/imagen/aprobación por destino, resumen
  «Publicada en N de M».
- **Fuera**: `CANALES_ORIGEN` de LinkedIn y YouTube (ningún punto de entrada crea contactos con ese origen), carrusel o
  documento en LinkedIn, Shorts aparte, miniaturas, listas y `publishAt` de YouTube.

## Calendario por semana igual a la maqueta (6-dic-2026)

Pedido del dueño con la captura de la maqueta del landing (`templates/public/landing/_demo_planificador.html`, estilos
en `static/css/public/landing_esencial.css`): «así no se ve el planificador en el sistema; ¡que se vea así!».

- `?pestana=plan` sin `vista` abre la **Semana** (antes, el mes). `vista=mes` sigue. Siete columnas lun–dom (sábado y
  domingo más tenues), encabezado «Planificador · 8 al 14 de diciembre» con flechas, «Hoy» (solo fuera de la semana
  actual), el cambio Semana | Mes, «Ver lo publicado» (lleva a `/publicaciones/calendario/` en la misma semana o mes) y
  «Pedir ideas a la IA» (el «Crear con IA» de siempre: `nueva=1&ia=1`; en el calendario ya no se repite en la cabecera).
- Tarjeta (`templates/whatsapp/calendario/_tarjeta.html`): íconos de todas las redes de sus destinos (de
  `seguridad/redes.py`), hora en JetBrains Mono, título (3 líneas como máximo), miniatura si tiene imagen, píldora
  de estado y el motivo corto si un destino falló. Píldoras (`calendario_semana.ESTADOS_PIEZA`): Borrador IA (turquesa,
  borde punteado: `generado_con_ia` y aún en borrador), Por aprobar (ámbar: borrador sin aprobar), Hora vencida (rojo:
  borrador cuya hora pasó), Programada (verde, con la barra verde a la izquierda), Publicando (azul), Publicada (navy) y
  Con error (rojo). El clic lleva a `?pestana=plan&…&pieza=<id>`, que abre el detalle de siempre en `#pl-modal-ver`.
- Cada día desde hoy tiene «+» (`nueva=1&fecha=AAAA-MM-DD`: la pieza nueva queda ese día a las 10:00, o a la próxima
  hora en punto si es hoy; un día pasado se ignora) y, si el día está vacío y el usuario aprueba en alguna cuenta,
  «Sugerir con IA» (lo mismo con `ia=1`).
- Franja «La IA propone N publicaciones para el jueves. Se quedan como borrador…» con «Revisar borradores»
  (`?pestana=tablero&estado=revisar`) solo cuando en el rango hay borradores de la IA sin aprobar.
- Mes: la misma tarjeta en versión compacta (una línea de título, sin miniatura).
- Celular (< 768 px): los días se apilan, uno por bloque; entre 768 y 1199 px la semana se desliza de lado dentro de su
  recuadro. El cuerpo de la página no se desplaza de lado.
- Código: `whatsapp/calendario_semana.py` (días, tarjetas, franja; lo comparte el Calendario de publicaciones),
  `templates/whatsapp/calendario/_ventana.html`, `_tarjeta.html`, `_acciones_planificador.html` y
  `static/css/whatsapp/calendario_semana.css`. Ganchos en `view_planificador.contexto`: `vista` por defecto `semana`,
  `fecha` en la pieza nueva y la clave `cal`. Pruebas: `whatsapp/test_calendarios.py`.

## Crear con IA · paso 4 «Elige tus redes» (lote 3, 2026-12-09)

Después de «Me gusta, usar este arte» se abre el paso 4 con las redes de las cuentas marcadas en «Dónde» (no se vuelven
a elegir cuentas). Cada red ofrece los formatos de imagen de `crear_con_ia.FORMATOS_RED` para el tipo de pieza (el
primero es el recomendado según `.ai/docs/diagramacion_redes_ecuador_2026.md`): publicación → Instagram feed 4:5 o
cuadrado; Facebook feed, cuadrado o enlace 1,91:1; LinkedIn horizontal 1,91:1, cuadrado o vertical 4:5; TikTok 9:16;
historia → Instagram y Facebook 9:16. Un formato por red: el publicador saca una imagen por red.

- «Adaptar mi arte» (acción `arte_adaptar`) vuelve a componer el arte en el lienzo de cada formato
  (`arte_compositor.componer_formato` + `diseno_para_formato`): la imagen se recorta al centro (nunca costados
  difuminados), el logo «Auto» toma la posición más usada en esa red (`LOGO_POR_RED`; TikTok sin logo) y un lienzo
  horizontal pasa al esquema split 50/50. Vista previa a media escala en cuadrícula y «Descargar» a tamaño completo
  (`completo=1`). No llama a la IA.
- Copy por red en pestañas, prellenado con el texto de la pieza. Se valida con `planificador.validar_texto_red` ANTES de
  guardar la pieza (si una red se pasa de su límite no se guarda nada).
- Al guardar, `crear_con_ia.guardar_redes_del_arte` compone a escala completa solo las redes cuyo arte sale distinto del
  de la pieza (`necesita_imagen_propia`: otro lienzo u otro logo) y `planificador.guardar_arte_por_red` los deja en
  `opciones_red['imagen_red'][red]` y el copy distinto en `opciones_red['texto_red'][red]` (las mismas claves que ya
  usa el publicador y que entran en la huella de la aprobación). Los formatos quedan en `datos_ia['arte']['formatos']`.
  La pieza queda en borrador, «Por aprobar»; sale en cada red con la aprobación de siempre. Sin migración.
- Lo que no cupo en el título del arte pasa solo al texto del post al pulsar «Me gusta, usar este arte».
- Archivos: `static/js/whatsapp/planificador_redes.js?v1.0`, `static/css/whatsapp/planificador_redes.css?v1.0`,
  pruebas `whatsapp/test_arte_redes.py`.
- Límite: feed e historia de la misma cuenta son dos piezas (tipos distintos); un medio distinto por cuenta de la misma
  red no está en este paso (existe `opciones_red['imagen_destino']` para «Editar y reintentar»).

## Crear con IA, lote 4: piezas hermanas, reabrir el editor y video (2026-12-09)

- **Varios formatos por red** en «Elige tus redes» (casillas): `crear_con_ia.formatos_elegidos` devuelve
  `{red: [formatos]}` y siempre deja uno del tipo de la pieza. Un formato de otro tipo (la historia 9:16 marcada en una
  publicación, `TIPO_DE_FORMATO`) va en una **pieza hermana**: `planificador.guardar_hermana` crea (o, si sigue en
  borrador, actualiza) una pieza de ese tipo con el mismo texto, fecha y hora, solo los destinos de esas redes, su arte
  compuesto y `datos_ia['grupo_ia']` común; `planificador.hermanas_de(pieza)` las lista. Todas quedan «Por aprobar».
- **Reabrir el editor**: al editar una pieza con `datos_ia['arte']['base']`, `crear_con_ia.arte_para_reabrir` da los
  textos, el diseño y los formatos guardados; el formulario muestra los pasos (`mostrar_pasos`, `data-pc-reabrir`) y
  `planificador_arte.js` repone el diseño y compone desde la imagen base de la pieza (`pieza` en `arte_componer` y
  `arte_adaptar`), sin gastar IA. Al guardar se re-compone y se actualizan las hermanas en borrador.
- **Video** (tipo Video, `TIPOS_PASOS` incluye 'video'; lienzo 1080×1920 con la zona segura de reels y TikTok):
  «Subir mi video» (acción `video_subir`, MP4/MOV/WebM hasta 90 MB) guarda el video en `planificador/video_base/` y
  registra su primer cuadro como una variante; «Ajusta tu arte» y la vista previa en vivo trabajan sobre ese cuadro. Al
  guardar, `crear_con_ia.video_final` pone la capa del arte encima con ffmpeg (`whatsapp/arte_video.py`: `cuadro`, `capa`
  por diferencia negro/blanco, `renderizar` recorta al centro y codifica H.264 + AAC con tope de 120 s) y el MP4 va a
  `video_subido`; el cuadro compuesto queda como portada y `datos_ia['arte']['video_base']` permite re-editar. Sobre
  video el fondo «Automático» pasa a «Franja de color» (el velo depende de la imagen).
- Pendiente: video con IA (clave de video, image-to-video asíncrono), formatos de video por red (16:9 para LinkedIn y
  YouTube) y la placa final de marca de 1 s; el render corre dentro de la petición (tope de 120 s), no en segundo plano.

## Crear con IA a pantalla completa (lote 5, 2026-12-09)

Pedido del dueño: «Nueva pieza» (modal, carga directa a mano) y «Crear con IA» son opciones distintas y no comparten
formulario; Crear con IA va en su propia pantalla, igual al sistema PostIA del diseñador (`docs/posteos-ia/`).

- **Dónde**: `/publicaciones/planificador/crear/` (`path` junto a las demás de `publicaciones/` en `fastchatdj/urls.py`;
  acceso por prefijo con el módulo `/publicaciones/`, sin módulo nuevo). Vista `whatsapp/view_crear_con_ia.py` (una sola
  función, acciones por `action`); lógica sin `request` en `whatsapp/funciones_crear_ia.py`; IA, compositor y video en
  `crear_con_ia.py`, `arte_compositor.py` y `arte_video.py` (los mismos de los lotes 1–4).
- **Barra superior**: Crear post · Mis posts · Mi marca · Material de la empresa (estas dos van a `/crm/perfil_empresa/`
  si el rol la abre) y el chip del proveedor de imágenes y de textos (el de la clave elegida por función en el Centro
  de IA; nunca se muestra ni se pide una clave) más «Planificador».
- **1 · Crear post**: qué publicar (Publicación, Historia y Video activos; Carrusel y Reel por ahora desde «Nueva
  pieza»), «Describe tu post» (idea, ideas de ejemplo, «Generar textos» → título del arte con contador de palabras,
  subtítulo, botón, precio, copy y hashtags; `ia_textos`) e «Imagen» (Generar imagen con IA: estilo, qué muestra,
  dónde irá el texto con el % del estudio, variantes → `ia_variantes`; o Subir mi foto → `arte_subir`). En Video:
  Subir mi video (`video_subir`) y «Generar video con IA» (desde el 10-dic-2026, ver «Generar video con IA en el tipo
  Video»).
- **2 · Ajusta tu arte** (editor de imagen, tres columnas como PostIA): título, subtítulo, botón, precio, otra versión,
  subir mía, acercar, posición del texto, logo, color de la marca, letra, fondo del texto, márgenes y zonas seguras;
  el arte en vivo (`arte_componer`, a media escala) con la tira de variantes; a la derecha copy, hashtags, Copiar,
  Otro copy y «Me gusta, elegir redes». **Ajusta tu video**: el mismo panel sobre el video que se reproduce con el arte
  transparente encima (`video_capa`, PNG a media escala de `crear_con_ia.capa_video`) y «El texto se ve» (todo el video
  o solo los primeros 3, 5 u 8 s: `arte_video.renderizar(hasta=)`; se guarda en `datos_ia['arte']['hasta']`).
- **3 · Elige redes**: una tarjeta por red con sus cuentas y formatos (borde azul si hay una marcada; la red que no
  admite el tipo sale apagada), «Adaptar mi arte» (`arte_adaptar`, con Descargar y Descargar todo), copy por red en
  pestañas, fecha y hora, y las opciones de TikTok (modo, privacidad desde `?tiktok_creador=` del Planificador,
  comentarios) y de YouTube (título y privacidad) cuando hay cuentas de esas redes. «Enviar a publicación» (`enviar`,
  `funciones_crear_ia.enviar`): compone el arte a escala completa, arma la pieza con `PiezaForm` como si se hubiera
  subido (en video, `video_final` con el arte encima), la guarda en borrador «Por aprobar» con `datos_ia['arte']`,
  adapta el arte y el copy de cada red y crea las piezas hermanas (`guardar_redes_del_arte`). Vuelve al tablero en
  «Para revisar» con la pieza abierta.
- **Mis posts**: tarjetas de lo creado aquí (con imagen base guardada); las editables reabren el editor
  (`?pieza=<id>`, `funciones_crear_ia.reabrir`), las demás abren su detalle en el Planificador. En el Planificador,
  «Editar en Crear con IA» (`url_editar_ia` de la pieza presentada) reemplaza a «Editar» en esas piezas.
- **El modal «Nueva pieza»** quedó solo para la carga directa: sin los pasos de IA ni la caja conversacional; «Editar
  con IA» (la caja conversacional) sigue al editar una pieza hecha a mano. Se borraron `planificador_crear.js`,
  `planificador_arte.js`, `planificador_redes.js` y sus CSS; las acciones `ia_textos`, `ia_variantes`, `arte_subir`,
  `video_subir`, `arte_componer` y `arte_adaptar` y el guardado con arte salieron de `view_planificador.py`.
- Pruebas: `whatsapp.test_crear_pasos`, `test_arte_compositor`, `test_arte_redes` y `test_arte_video` (con
  `EditorDeVideoTest`) apuntan a la pantalla nueva.
- Pendiente: video con IA (image-to-video asíncrono con la clave de video desde la variante elegida), carrusel y reel
  en esta pantalla, el producto de Material de la empresa en el paso 1 (estilo «Montaje con mi producto»), el copy por
  red reabierto desde lo guardado por destino (hoy se reabre con el copy general) y pedir cambios con IA a un elemento
  del arte (lote siguiente).

## Crear con IA, lote 6: editor libre, colores por elemento, encuadre, .zip y horizontales (2026-12-10)

Pedido del dueño: «poder seleccionar yo mismo cada cosa y moverla a mi antojo», como PostIA pero mejor.

- **Editor libre** (paso 2, sobre la vista previa): una capa `data-ci-edicion` con una caja por elemento con contenido
  (Título, Subtítulo, Botón, Precio, Logo). Clic o toque elige (borde azul y asas en las esquinas), arrastrar mueve,
  las asas cambian el tamaño, las flechas mueven 1 % (Mayús 5 %), Supr oculta, Esc suelta (pointer events: ratón y
  táctil; `touch-action: none`). Barra del elemento: Tamaño (Más grande / Más pequeño, ±10 %), alinear (título,
  subtítulo y logo), Ocultar/Mostrar y **Color**; globales: Deshacer (pila de 30, guarda cajas y encuadre), «Centrar la
  imagen» y «Volver al diseño automático». Mientras se arrastra no se pide nada al servidor; al soltar, la vista previa
  real llega con la espera de siempre (300 ms). Mover algo entra al modo libre; elegir una posición del texto vuelve al
  automático; elegir una esquina del logo mueve su caja ahí y «Sin logo» lo quita.
- **Datos**: `diseno['libre'] = {elemento: {x, y, w, h (fracciones 0–1 del lienzo), alinear, oculto, color?, fondo?}}`,
  validado en `arte_compositor.libre_limpio` (solo elementos conocidos, números finitos, tamaño mínimo 3 %, dentro del
  lienzo; lo demás se descarta, nunca lanza). `componer` en modo libre (`componer_libre`) pone la imagen a sangre
  completa y cada elemento en su caja: el texto se ajusta a su caja con la letra de la marca (búsqueda binaria del
  tamaño) y el mismo contraste mínimo (placa con el color de la marca en «Franja de color», placa translúcida que sube
  hasta 4,5:1 en «Automático», nada en «Sin velo»); un elemento con contenido sin caja toma la de `LIBRE_DEFECTO`.
  `info['cajas']` trae las cajas en fracciones también en el modo automático (la vista previa las manda en
  `X-Arte-Cajas`), así el modo libre empieza donde estaba cada cosa. `info['desborda']` (texto que no entra ni con la
  letra mínima), `info['inseguros']` (caja sobre la zona que tapa la red en historia o TikTok: se avisa, no se
  bloquea) y `info['poco_contraste']` llegan en `X-Arte-Desborda`, `X-Arte-Inseguros` y `X-Arte-Poco-Contraste`.
  Los formatos de otras redes (`diseno_para_formato` no pasa a split en modo libre), la capa del video y el reabrir
  (`datos_ia['arte']['diseno']`) usan las mismas fracciones.
- **Color por elemento**: muestras con la paleta de la marca (principal, secundario, acento y apoyos 1–2,
  `crear_con_ia.colores_elemento`), blanco y negro, más «Auto». Título, subtítulo y precio cambian su texto; el botón
  tiene «Texto del botón» y «Fondo del botón». Se guarda como clave de `COLORES_ELEMENTO` (no un hex libre: así solo
  puede ser un color de la marca, blanco o negro, y sigue a la marca si cambia) en `libre[elemento]['color']` y
  `libre['boton']['fondo']`. Poco contraste (< 3:1) muestra un aviso pequeño en la barra, sin bloquear.
- **Encuadre de la imagen**: arrastrar el fondo (fuera de los elementos) corre el recorte; «Acercar» sigue siendo el
  zoom. `diseno['encuadre'] = {x, y}` de −0,5 a 0,5 sobre lo que sobra de la imagen ampliada (`encuadre_limpio`;
  `llenar(..., encuadre)` mueve el `centering` del recorte y del zoom). Vale en el automático, el libre y los formatos
  adaptados; en video no aplica (el video no se recorta).
- **Descargar todo en .zip** (paso 3): acción `descargar_zip` (`crear_con_ia.zip_de_artes`): cada red y formato a escala
  completa como `<red>_<formato>_<ancho>x<alto>.jpg` y `copy_<red>.txt` (el copy de esa red o el general). Solo la
  imagen de quien la generó o subió (mismo token o pieza que la vista previa; si no, 404), formatos válidos de cada red,
  hasta `MAX_ARCHIVOS_ZIP` (16) y `MAX_BYTES_ZIP` (40 MB); queda en el log.
- **Mejor calidad en horizontales** (casilla junto a «Adaptar mi arte», «usa créditos»): con la casilla, antes de
  adaptar se pide una imagen nueva 16:9 con IA (`ia_horizontal` → `crear_con_ia.generar_horizontal`, misma escena,
  estilo y posición, clave de imágenes y cortes de `ia_disponible` como las variantes; una sola imagen para todos los
  horizontales). «Esto es lo que pasará» dice cuántas imágenes se generan (1, o ninguna si ya existe para este arte).
  Los formatos horizontales (ancho/alto ≥ 1,3: enlace y horizontal 1,91:1) se componen sobre ella con el mismo diseño
  (respeta `libre`); va en `horizontales` (JSON {formato: token}) en adaptar, descargar, el .zip y enviar
  (`bases_horizontales` descarta lo que no es horizontal, no es de la persona o venció). Si falla, esos formatos usan la
  adaptación normal y su tarjeta lo dice.
- Pruebas: `whatsapp.test_arte_compositor` (`EditorLibreTest`: validación, cajas del automático, caja del título y
  oculto, desborde y zona insegura, color por elemento, encuadre, formatos y video; vista previa con cajas y guardar y
  reabrir con `libre`) y `whatsapp.test_arte_redes` (zip con nombres y copy, sin imágenes ajenas, topes; horizontal
  generada una vez en 16:9 y usada solo en los horizontales).

## Borradores de Crear con IA (lote 7, 2026-12-10)

Pedido del dueño: «si recargo pierdo y debo volver a gastar; que queden como borradores para editarlo y dejarlo para
luego». Antes, lo generado vivía solo en el estado compartido (`TTL_IMAGEN`, 1 h) y el estado de la pantalla se perdía
al recargar.

- **Modelo** `whatsapp.BorradorCrearIA(ModeloBase)`: `usuario`, `perfil` (marca, puede ser nulo), `tipo`
  (`TIPO_BORRADOR_IA_CHOICES`), `titulo`, `datos` (JSON con el estado de la pantalla: idea, campos del arte, posición,
  estilo, variantes, copy, hashtags, diseño con `libre` y `encuadre`, cuentas, formatos, copy por red, fecha, `hasta`,
  calidad, horizontales, vista y `elegido`), `imagenes` (JSON [{token, ruta, tipo, video}]), `miniatura` (JPG de 360 px),
  `pieza` (al enviar) y `fecha_actividad`. La migración la genera y aplica el dueño.
- **Guardado automático** (`whatsapp/funciones_borradores_ia.guardar`, acción `guardar_borrador`): la pantalla lo
  llama 1,5 s después de cada cambio (input/change, editor, paso) y en el acto después de generar textos, variantes,
  la horizontal o subir una foto o video. Las imágenes nuevas pasan del estado compartido a disco
  (`media/crear_ia/u<id>/<aaaa>/<mm>/<uuid4>.jpg`) con su mismo token; las que ya no están en pantalla se borran al
  confirmar la transacción. Máximo `MAX_IMAGENES` (24, con las fotos del producto) y `MAX_DATOS` (60 000 caracteres). No guarda mientras se reabre una
  pieza ya enviada (`?pieza=`). La URL queda con `?borrador=<id>` (`history.replaceState`) y la barra dice «Borrador
  guardado hh:mm».
- **Tokens que no vencen:** `crear_con_ia.imagen_pendiente` y `video_de_variante`, si el token ya no está en el estado
  compartido, lo buscan en los borradores activos de esa persona (`imagen_guardada` / `variante_guardada`) y lo vuelven a
  poner como variante (`crear_con_ia.recordar_variante`). Vista previa, adaptar, .zip y enviar siguen funcionando.
- **Reabrir** (`GET ?borrador=<id>`, `para_reabrir`): vuelve al mismo paso con textos, imagen elegida, tira de variantes,
  diseño, cuentas, formatos, copy por red y horizontales. Solo el dueño del borrador; otro id no abre nada.
- **Mis posts** (`funciones_crear_ia.vista_mis_posts`): todo lo hecho con IA, borradores sin enviar y piezas, con
  píldoras **Todos · Borradores · Por aprobar · Programados · Publicados · Con error** y su número; el filtro va en la URL
  (`?vista=posts&filtro=borradores|revisar|programados|publicados|error`, lo desconocido es «Todos»). Cada tarjeta lleva
  su estado como etiqueta. Acción según el estado: borrador → «Continuar» y «Eliminar» (`eliminar_borrador`: baja
  lógica, borra imágenes y miniatura al confirmar; pide confirmación); pieza por aprobar o programada con imagen base →
  «Editar en Crear con IA»; publicada, con error o sin imagen base → «Ver en el Planificador». Al enviar, `enlazar_pieza` une el borrador a
  la pieza, lo saca de la lista y borra sus imágenes (la pieza guarda su propia imagen base).
- **Limpieza:** `limpiar_vencidos` da de baja los borradores sin enviar y sin actividad en `DIAS_INACTIVO` (30) días, de
  a 50, desde `cron_jobs/armar_reels.py`. El video base subido (`planificador/video_base/`) no se borra aquí.
- **Sin migración no se rompe nada:** toda lectura de la tabla va en un savepoint y, si falta, devuelve vacío o None con
  `logger.warning`; el guardado responde «Los borradores todavía no están activos».
- Pruebas: `whatsapp.test_borradores_crear_ia`.

## «Pedir a la IA» sobre un elemento del arte (lote 1 del Plan de generación, 2026-12-10)

En el editor de Crear con IA, la barra del elemento elegido ofrece **«Pedir a la IA»** y, sin elemento elegido,
**«Pedir a la IA un cambio en la imagen»** (o **«… en el video»** en una pieza de tipo Video). Se abre un panel con
chips de ejemplo y un campo libre (Enter pide, Esc cierra). Todo cambio con IA usa **siempre la clave por defecto de
su función** (`crm/claves_defecto.py` vía `crm.ia_disponible`); el código no elige proveedor: decide la capacidad del
modelo de esa clave (`crm/claves_defecto.CAPACIDADES_MODELO`, `agents_ai/providers/capacidades.py`).

- **Textos** (título, subtítulo, botón, precio): acción `ia_elemento` → `crear_con_ia.proponer_elemento`, con el
  Redactor y la clave de uso general. Manda el texto actual, la idea, la marca y el pedido («Más corto», «Más
  llamativo», «Más formal», «Con emoji», «Otra versión» o libre) y devuelve solo ese campo con las reglas de largo de
  siempre (título ≤ 6 palabras en tipo oración; subtítulo ≤ 10; botón ≤ 3; el precio solo si las fuentes traen un
  número). **No aplica nada**: la pantalla muestra «Propuesta de la IA · todavía no se aplicó» con **Usar** /
  **Descartar**; «Usar» pone el texto, entra en Deshacer, redibuja y guarda el borrador. Tope: `MAX_PEDIDOS_ELEMENTO`
  (20) por persona y día, más el tope por hora de la marca.
- **Imagen**: acción `ia_cambiar_imagen` → `crear_con_ia.cambiar_imagen`. Si el modelo de la clave por defecto de
  IMÁGENES tiene la capacidad `edita` (hoy Magnific FLUX.2 Pro, `input_image`), se manda la imagen elegida (≤ 1440 px) y
  el pedido; si no (MiniMax image-01), se genera una imagen nueva con la escena original y el pedido, mismo estilo y
  posición. «Esto es lo que pasará» lo dice antes (`texto_pasara_cambio_imagen`). El resultado entra como una variante
  más en la tira y queda elegida; «Deshacer» vuelve a la anterior. Mismos candado, vueltas por pieza
  (`MAX_TURNOS_PIEZA`), topes y cortes que `ia_variantes`.
- **Video** (tipo Video con video base): acciones `ia_video` y `ia_video_estado` → `whatsapp/cambio_video_ia.py`, con la
  clave por defecto de VIDEO. Video a video solo si el modelo tiene `edita_video` (ninguno integrado hoy); si no, toma
  el cuadro del segundo que se ve en el editor y pide un clip desde esa imagen y el pedido (`video_desde_imagen`:
  MiniMax H3 con `first_frame`, Kling 2.6 Pro con `image`), de la duración del video o la más cercana (Kling 5 o 10 s;
  MiniMax de 4 a 10). Es asíncrono: una tarea por persona a la vez en el estado compartido; la pantalla pregunta cada
  8 s y cada pregunta consulta al proveedor a lo sumo una vez cada 5 s. Al terminar registra el consumo una vez,
  descarga el MP4 (hosts del proveedor, con tope), lo revisa con ffprobe y lo deja como variante de video. El video
  base **no cambia** hasta pulsar «Usar»; mientras tanto la variante y la tarea en curso quedan en el borrador
  (`datos.video_ia`) y la consulta se retoma al reabrirlo. El administrador ve el costo estimado de un clip.
- Pruebas: `whatsapp.test_crear_ia_elemento`.


## Sin fondo, fondo por texto, redes armadas solas y «Publicar ahora» (2026-12-10)

Pedido del dueño tras probar en producción. Código: `whatsapp/arte_compositor.py`, `whatsapp/funciones_crear_ia.py`,
`whatsapp/funciones_borradores_ia.py`, `whatsapp/view_crear_con_ia.py`, `crear_con_ia.html`, `crear_con_ia.js?v1.6` y
`crear_con_ia.css?v1.7`. Pruebas: `whatsapp/test_arte_compositor.py` (`SinFondoTest`) y `whatsapp/test_crear_pasos.py`.

- **«Sin fondo»** (antes «Sin velo»; la clave sigue siendo `sin_velo`): en cualquier posición la foto ocupa todo el
  lienzo. Arriba, Abajo, Izquierda y Derecha ya no arman la franja de color (`componer` cambia la maqueta a sangre
  completa). El texto toma color por contraste (`mejor_texto`) y lleva una sombra suave (`sombra_texto`: desenfocada y
  algo corrida, oscura bajo texto claro y clara bajo texto oscuro). El botón conserva su píldora y el logo su versión
  legible. «Automático» y «Franja de color» no cambian. Vale en todos los formatos y en la capa del video.
- **Fondo por texto (modo libre):** título, subtítulo y precio tienen en la barra «Fondo»: Auto · Sin fondo · Marca ·
  Blanco · Negro · Translúcido (`PLACAS`). Se guarda en `diseno['libre'][elemento]['placa']`; `libre_limpio` descarta
  cualquier otro valor. «Auto» respeta el «Fondo del texto» general. Las placas llevan margen y esquinas suaves
  (`_placa`). En el precio, la placa es el círculo; «Sin fondo» lo quita y deja el número con sombra.
- **Mover la foto:** al empezar a arrastrar la foto, si el zoom está por debajo de 1,15 sube a 1,15 para que haya
  margen, y la barra avisa «Acercamos un poco la foto para que puedas moverla». «Deshacer» devuelve también el zoom.
- **Paso de redes:**
  - **Vistas previas solas:** al entrar al paso y cada vez que cambian las cuentas, los formatos o la casilla de
    horizontales, se adapta con una espera de 600 ms. Nunca hay dos adaptaciones a la vez: si algo cambia durante una,
    se adapta una vez más al terminar. El botón pasa a ser «Volver a adaptar», secundario.
  - **Formatos:** por red, «Publicación en el feed» con radio (solo se publica uno; el servidor ya usaba el primero) y
    «También como historia (pieza aparte)» como casilla. Los demás formatos del feed van como «Solo para descargar».
  - **Cuentas:** en un post nuevo, la red con una sola cuenta conectada la trae marcada (`cuentas_por_red`). Al marcar
    un formato de una red sin cuenta, se marca su cuenta si es una sola; si hay varias, la tarjeta dice «Elige la
    cuenta». `enviar` rechaza una red con formatos y sin cuenta: «Marca la cuenta de Facebook o quita sus formatos»
    (`exigir_cuenta_por_formatos`). El navegador manda formatos solo de las redes con cuenta o que la persona tocó.
  - **«Esto es lo que pasará»** sobre «Enviar»: una línea por red según el tipo y el formato (por ejemplo, «Instagram:
    1 publicación 4:5 en el feed + 1 historia (24 h)», «TikTok: 1 foto vertical»; con video: «Instagram: sale como
    reel…») y qué pasa con la aprobación.
- **«Publicar ahora»** en «Cuándo y cómo»: si quien envía puede aprobar la pieza y sus hermanas
  (`planificador.puede_aprobar`), `funciones_crear_ia.publicar_ahora` usa `planificador.cambiar_hora(ya=True)`, el
  mismo camino del Planificador: queda aprobada con la hora actual y se lanza el publicador. Si no puede, queda «Por
  aprobar» con la hora más cercana permitida (5 min de margen) y el aviso de que saldrá cuando la aprueben.
- **Textos al reabrir:** `enviar` guarda idea, copy, hashtags y copy por red en `datos_ia['crear']`, y `reabrir` los
  devuelve. En piezas enviadas antes, los toma del borrador unido a la pieza (`funciones_borradores_ia.datos_de_pieza`).
  Antes, al reabrir, los hashtags quedaban dentro del copy y la idea se perdía.

## «Generar con IA»: ruta y módulo propios (2026-12-10)

Pedido del dueño: que Crear con IA no dependa del Planificador. Ahora se llama **«Generar con IA»** y vive en
`/publicaciones/generar-con-ia/` (`fastchatdj/urls.py`, vista `whatsapp/view_crear_con_ia.py`, constante
`funciones_crear_ia.URL_CREAR`). Ya no cuelga de `/publicaciones/planificador/`: `secure_module` solo la abre a quien
tenga su módulo en un rol (o un módulo padre, como `/publicaciones/`).

- **Ruta vieja** `/publicaciones/planificador/crear/` (`URL_CREAR_ANTERIOR`): `whatsapp/view_crear_con_ia_anterior.py`
  redirige el GET a la nueva con la misma consulta (`?pieza=`, `?borrador=`, `?vista=posts&filtro=`). Un POST que todavía
  llegue ahí (una página abierta antes del cambio) lo atiende la misma vista, con el permiso del Planificador.
- **Menú:** `scripts/agregar_menu_generar_con_ia.py` crea o reactiva el módulo «Generar con IA» (perfil «ambos», orden
  igual al del Planificador, así el menú —que ordena por orden e id— lo pinta justo después), lo pone en la misma
  sección activa que el Planificador (hoy «Conexión y Planificación») y en los roles activos que tienen el Planificador.
  Vista previa sin argumentos, `--aplicar` con respaldo JSON en `/home/fastchat/respaldos/menu/`, `--revertir RESPALDO`.
  Hay que aplicarlo **antes** de reiniciar con este código: sin el módulo, los clientes ven «No tienes acceso».
- **Textos:** título «Generar con IA»; los botones del Planificador y del calendario dicen «Generar con IA» y «Editar en
  Generar con IA» (traducción en `whatsapp/locale/en`). La pestaña interna sigue siendo «Crear post».
- **Pruebas:** `whatsapp/test_crear_pasos.py` `GenerarConIARutaPropiaTest` (sin su módulo no entra, con él sí; la ruta
  vieja redirige con su consulta) y `scripts/test_agregar_menu_generar_con_ia.py`.

## Mis posts: miniatura, duplicar y costo de IA (2026-12-10)

- **Miniatura del borrador** (`funciones_borradores_ia.guardar`): es el arte con sus textos (`crear_con_ia.componer_arte`
  a escala de vista) sobre la imagen elegida, o el cuadro del video. Se vuelve a armar solo si cambia la huella del arte
  (`_firma_arte`: imagen elegida, tipo, campos y diseño, guardada en `datos['firma_miniatura']`). Sin imagen, la tarjeta
  de Mis posts muestra el título del post sobre el marcador.
- **«Duplicar como nuevo»** (acción POST `duplicar` de `view_crear_con_ia.py`, `funciones_borradores_ia.duplicar`): desde
  un borrador propio o una pieza hecha con IA que la persona ve. Crea un borrador nuevo con la imagen o el video base,
  las variantes, el diseño (libre, encuadre, placas), los textos, el copy, los hashtags, el copy por red y la idea. Cada
  archivo se copia a una ruta nueva con un token nuevo (la limpieza de un borrador no toca al otro). No llama a la IA,
  empieza sin consumos y con redes, fecha y formatos vacíos. Título «<título> (copia)» en `datos['titulo_borrador']`.
- **Costo de IA por post** (`whatsapp/consumos_crear_ia.py`, sin tabla nueva): la vista abre una captura por petición
  POST (`empezar` / `terminar`) y un receptor `post_save` de `crm.ConsumoTokenIA` anota el id de cada consumo creado en
  esa petición (textos, variantes, horizontal, cambio por elemento, imagen, video). Las respuestas de IA devuelven
  `consumos`; la pantalla los junta y los manda en el borrador (`datos['consumos']`) y al enviar. El servidor los valida
  (`validos`: existen, son de la marca o sin marca, y tienen menos de 30 días); el costo siempre se lee de la tabla. Al
  enviar, `funciones_crear_ia.guardar_consumos` une los del borrador y los de la pantalla en `datos_ia['consumos']` de la
  pieza. Mis posts muestra «IA: $0,10» por tarjeta y el panel de la pieza del Planificador, «Costo de IA» con el
  desglose por tipo y modelo (`resumen`). Lo ven el dueño, el supervisor y el administrador (`puede_ver`), no un asesor.

## Carrusel y Reel en Generar con IA (2026-12-10)

Pedido del dueño («ya habilítalo»): las tarjetas «Carrusel» y «Reel» de `/publicaciones/generar-con-ia/` dejan de mandar
a «Nueva pieza». Reel y Video siguen siendo tipos distintos: el reel sale como reel en Instagram y Facebook; el video, en
TikTok, LinkedIn y YouTube.

- **Archivos.** Lógica en `whatsapp/crear_ia_carrusel_reel.py`; acciones en `whatsapp/view_crear_con_ia.py`; parcial
  `templates/whatsapp/planificador/_crear_ia_tipos.html` (incluido al final de la sección «Crear post»), JS
  `static/js/whatsapp/crear_con_ia_tipos.js` y CSS `static/css/whatsapp/crear_con_ia_tipos.css`, aparte del editor de arte.
  Al elegir Carrusel o Reel, el JS esconde la fila «Describe tu post / Imagen» y muestra su propio flujo en dos pasos:
  «Arma tu carrusel/reel» → «Elige redes y fecha». `crear_con_ia.js` no guarda ni restaura borradores de estos tipos
  (los atiende `crear_con_ia_tipos.js`).
- **Carrusel (4:5, de 2 a 10).** `carrusel_textos`: la idea y la cantidad → el Redactor (clave de uso general) propone
  título, texto (hasta 10 palabras) y escena en inglés por diapositiva, más copy, hashtags y el botón del cierre; nada se
  guarda. Tira de miniaturas para elegir, agregar, mover y quitar; editor de la diapositiva elegida (título, texto,
  botón, precio, escena) con su vista previa compuesta (`arte_componer`, tipo publicación). Imagen por diapositiva:
  `tipos_imagen` (tipo carrusel, clave por defecto de imágenes, 1 imagen sin letras, con la nota de serie para que
  combinen) o la foto propia (`arte_subir`). «Generar las imágenes que faltan» las pide una por una con pantalla de carga
  y avance. Diseño común (posición, color, letra, fondo del texto, logo) y, encima, lo propio de cada diapositiva hecho
  con el editor estilo Canva (ver «Editor estilo Canva en cada diapositiva del carrusel»).
- **Reel (9:16).** `reel_textos`: título, subtítulo y botón del arte, escena y movimiento para la IA, gancho, frases y
  cierre, copy y hashtags. Tres orígenes: «Subir mi video» (`video_subir` de siempre), «Generar con IA» (`tipos_imagen`
  tipo reel hace el cuadro 9:16, o «Usar mi imagen como primer cuadro» sube una foto con `arte_subir` sin gastar la IA de
  imágenes, y `reel_animar` lo anima con la clave por defecto de VIDEO, 5 o 10 s (`animar_imagen`, la misma del tipo
  Video); la tarea queda como un cambio de video de `cambio_video_ia` y la pantalla pregunta con `ia_video_estado`, que
  registra el consumo al terminar) y «Armar con mis fotos» (3 a 5 fotos con gancho, 2 o 3 frases y cierre). Vista previa: el video con la capa
  del arte encima (`video_capa`).
- **Topes y permisos.** Los de Generar con IA (dueño o supervisor de la marca, candado por marca, topes del cliente);
  las imágenes de carrusel y reel tienen su propio tope diario (`MAX_IMAGENES_DIA` = 40 por persona) para no gastar las
  vueltas de una publicación. Cada llamada registra su consumo como las demás y la respuesta trae los ids (`consumos`).
  El costo (chip «IA en este post» y el «Costo estimado» de cada «Esto es lo que pasará») solo lo ve el superusuario
  (`consumos_crear_ia.puede_ver`); `costo_ia` devuelve el total de esos ids validados o `null`.
- **Envío.** `carrusel_enviar` compone cada diapositiva a escala completa con la marca y arma `planificador.PiezaForm`
  tipo carrusel con las imágenes en orden (texto alternativo: título · texto); redes Instagram, Facebook y TikTok (con
  sus opciones de privacidad). `reel_enviar` con video pone el arte encima (`crear_con_ia.video_final`, «El texto se
  ve») y lo guarda como reel subido (3 a 90 s, 9:16); con fotos, queda como reel armado y el video se arma en el
  Planificador con el cupo de reels del mes. Ambos quedan «Por aprobar» (o se aprueban con «Publicar ahora» si quien
  envía puede), con idea, copy y consumos en `datos_ia`, y enlazan el borrador. Las piezas no guardan `arte['base']`:
  se editan en el Planificador, no se reabren aquí.
- **Borradores.** Se guardan con `guardar_borrador` (datos con `tipo` carrusel o reel y sus bloques `carrusel` / `reel`;
  imágenes y videos por token). `BorradorCrearIA.tipo` sigue siendo publicación (sin migración); Mis posts muestra
  «Carrusel» o «Reel» desde `datos['tipo']` y «Duplicar como nuevo» copia las imágenes y cambia los tokens de las
  diapositivas, fotos y video (`crear_ia_carrusel_reel.cambiar_tokens`).
- **Pruebas.** `whatsapp/test_crear_ia_carrusel_reel.py` (IA, imágenes, video, ffmpeg y ffprobe simulados).

## Editor de arte estilo Canva: barra contextual, clic derecho, guías, zoom y capas (2026-12-10)

Pedido del dueño: «el editor de imágenes debería verse como las personalizaciones que nos da Canva» y «con click derecho
tener opciones en el editor como quitar, como cambiar». Es un rediseño de la interfaz sobre el editor libre (lote 6):
el estado, la vista previa, el guardado automático del borrador y «Cambiar con IA» (`ia_elemento`) siguen igual.

- **Barra contextual** (`data-ci-barra`, una sola fila de botones de icono con tooltip sobre el lienzo; si no cabe se
  desliza en horizontal; en celular, controles de 44 px): una píldora con lo elegido (en escritorio se oculta al elegir
  un elemento, porque la etiqueta ya está sobre la caja). Sin nada elegido: la píldora dice el formato del lienzo (sale
  de `.ci-tipo-medida`) y hay **Letra** y **Fondo del texto** (selects espejo de los radios de la columna izquierda:
  `data-ci-espejo-radio`, al cambiar marcan el radio y disparan su `change`). Texto: tamaño (− / +, la caja escala
  ±10 % y la letra se ajusta a ella), **negrita** (título y subtítulo), alinear (un botón que alterna izquierda, centro y
  derecha), **color** (botón con la muestra actual que abre un popover `data-ci-color-pop` con Auto y la paleta; en el
  botón también «Texto/Fondo del botón»; borde ámbar y aviso si contrasta poco), **fondo** del texto como desplegable
  (Auto, Sin fondo, Marca, Blanco, Negro, Translúcido), «Con IA» (cambiar con IA) y ocultar.
  Logo: tamaño, alinear, ocultar. **Foto** (clic en el fondo del arte, elige `estado.elegido = 'foto'`): Reencuadrar
  (acerca a 1,15 si hace falta y se arrastra), alejar/acercar (±0,1 del zoom), Centrar, Subir otra (o Cambiar video) y
  «Cambiar con IA» (imagen o video). Siempre: Deshacer, «…» (abre el menú) y «Volver al diseño automático».
- **Menú de clic derecho** (`data-ci-menu`, `position: fixed`): se abre con clic derecho en **todo el escenario**
  (`contextmenu` en `data-ci-lienzo`, también sobre la imagen base, así nunca sale el menú del navegador), con mantener
  presionado 500 ms en táctil (si el dedo se mueve más de 8 px es arrastre), con «…» o con Mayús+F10 / tecla Menú sobre
  una caja. Elemento: Editar texto (editor en el lienzo, `data-ci-texto-lienzo`; también doble clic o Enter sobre la caja
  ya elegida; Enter guarda, Esc cancela, perder el foco guarda), Cambiar con IA…, fila Tamaño (− / + / negrita), fila
  Alinear, Color…, Fondo (select), Traer al frente, Enviar atrás, Ocultar/Mostrar, Restablecer posición y Deshacer.
  Foto: Cambiar foto con IA…, Reencuadrar, Subir otra, Restablecer (zoom 1 y sin encuadre) y Deshacer. Se cierra con
  Esc, clic fuera, desplazamiento o cambio de tamaño; flechas arriba/abajo recorren las opciones.
  **Duplicar** no se ofrece: el compositor tiene un juego fijo de cinco elementos (título, subtítulo, botón, precio,
  logo) y un duplicado necesitaría un elemento nuevo en `libre` y en el render.
- **Orden de capas**: `libre[elemento]['orden']` (entero 0–20, `arte_compositor.libre_limpio`); `orden_de_dibujo`
  dibuja de menor a mayor y, sin `orden`, en el de `ELEMENTOS_LIBRES`. «Traer al frente / Enviar atrás» renumera los
  elementos presentes 0..n. Las cajas del editor se apilan en el mismo orden (el de encima recibe el clic).
- **Negrita**: `libre[titulo|subtitulo]['negrita']` (booleano, solo si se tocó). `rol_de_texto`: el título es negrita
  salvo `False` (usa la letra del texto) y el subtítulo es regular salvo `True` (usa la letra del botón).
- **Restablecer posición**: vuelve a la caja del diseño automático (`estado.cajasAuto`, las cajas que mandó la última
  vista previa sin modo libre) o, si no hay, a `LIBRE_DEFECTO` (llega en `data-ci-libre-defecto`); conserva color,
  fondo, negrita y orden.
- **Guías e imán**: al arrastrar un elemento, su centro se pega al centro del lienzo y sus bordes a los bordes y a los
  márgenes seguros (6,5 % del lado menor) cuando quedan a 6 px de pantalla o menos; se dibuja la línea (`.ci-guia`,
  magenta; punteada más suave en los márgenes). Cambiar el tamaño con las asas no se imanta.
- **Teclado** (en todo el documento mientras se ve el paso del arte, fuera de campos de texto): flechas mueven 1 px de
  pantalla (Mayús: 10 px), Supr/Retroceso oculta, Ctrl+Z (Cmd+Z) deshace, Esc suelta la selección o cierra menú/popover.
- **Zoom de la vista** (bajo el lienzo): Ajustar (como antes), 50 % y 100 % del tamaño real del arte (1080 px de ancho);
  con 50/100 el lienzo se desplaza dentro de su marco (`.ci-lienzo-ampliado`). Solo cambia la vista, no el arte.
- **Capas** (botón bajo el lienzo, `data-ci-capas`): lista de arriba hacia abajo con el texto de cada elemento y la foto
  al final; clic elige, el ojo oculta o muestra.
- **Elegir varios** (2026-12-10): Ctrl+clic, Cmd+clic o Mayús+clic en una caja o en una fila de Capas suma o quita
  ese elemento (textos, botón, precio y logo; la foto no entra). En teclado, Ctrl/Mayús+Enter o Espacio sobre la caja
  enfocada; Tab no rompe un grupo ya armado. En celular, «Elegir varios» bajo el lienzo (`data-ci-varios`, solo sin
  puntero fino) hace que cada toque sume o quite. Estado: `estado.grupo` (claves, 2 o más) y `estado.elegido` sigue
  siendo el principal, así la IA, el color y el menú de un elemento no cambian; `elegir()` siempre vuelve a uno solo y
  `cargar()` (otra diapositiva) suelta el grupo. Con el grupo: arrastrar cualquiera mueve todos con el mismo
  desplazamiento, acotado al lienzo y con imán sobre el marco del grupo; flechas mueven todos; Supr oculta todos; un
  clic sin mover sobre uno del grupo lo deja solo; Esc suelta. Cada arrastre, empujón, alineación u ocultar es un solo
  paso de deshacer. La barra muestra «N elementos», «Alinear…» (izquierda, centro, derecha, arriba, medio, abajo, contra
  el marco del grupo), traer al frente, enviar atrás y ocultar; sin asas de tamaño (`.ci-edicion-grupo`). El clic
  derecho sobre uno del grupo abre el menú reducido: Alinear, frente, atrás, ocultar y deshacer.
- Pruebas: `whatsapp.test_arte_compositor` (`test_el_orden_y_la_negrita_se_validan_sin_lanzar`,
  `test_el_orden_decide_que_elemento_queda_encima`, `test_la_negrita_cambia_la_letra_del_subtitulo`).

## Pauta (opcional) en Generar con IA (2026-12-10)

Decisión del dueño (final): el anuncio **siempre se crea en PAUSA**; lo activa una persona con un clic. Sin migración:
la elección vive en `datos_ia['pauta']` de la pieza (`{'pendiente': bool, 'destinos': {<id de la cuenta>: elección}}`).

- **Pantalla.** Bloque «Pauta (opcional)» bajo «Cuándo y cómo» (`_pauta_crear.html`, incluido en el paso de redes de
  Publicación/Historia con prefijo `ci` y en el paso «Elige redes y fecha» de Carrusel/Reel con prefijo `ct`). Sale una
  tarjeta por cada cuenta de Facebook o Instagram marcada: «No pautar» (por defecto), «Campaña existente» (campaña y
  conjunto de la cuenta publicitaria por la acción JSON `pauta_campanas`, solo lectura, 5 min en `estado_compartido`)
  o «Crear campaña nueva» (objetivo interacción, mensajes o tráfico; USD por día de 1 a 1000; fecha de fin de mañana a
  90 días; país, edad 18–65 e intereses, que la IA sugiere desde el copy con `pauta_intereses`, el Redactor con la clave
  de uso general, y la persona edita). La ubicación sigue al tipo: publicación y carrusel → feed, historia →
  historias, reel → reels. Cada tarjeta tiene su «Esto es lo que pasará». Sin cuenta publicitaria, sin datos de la
  página o con un `act_` inválido, la tarjeta sale con el motivo y solo deja «No pautar». `pauta_crear.js` expone
  `PautaCrear.datos(prefijo)`; `crear_con_ia.js` y `crear_con_ia_tipos.js` la mandan en `pauta` al enviar.
- **De dónde sale la cuenta publicitaria.** La de «Conectar con Facebook» (`ConfigMeta.ad_account_id` y
  `ads_access_token` de una cuenta de WhatsApp API del dueño de la página, `cuentas_publicitarias.cuentas_whatsapp`).
  Página e Instagram: `ConfigMessenger.page_id`, `ConfigInstagram.page_id` e `ig_user_id`.
- **Al enviar.** `revisar_eleccion` valida antes de guardar la pieza (un error no deja una pieza a medias);
  `guardar_eleccion` la guarda «en espera» después. Reeditar conserva lo que ya se está creando o ya se creó.
- **Después de publicar.** `planificador_publicar.publicar_pendientes`, al final de la corrida y dentro de un
  `try` (nunca frena ni hace fallar la publicación), llama a `crear_pendientes`: hasta 5 anuncios por corrida, solo de
  destinos `publicada` con `id_externo`. Pasos, todos con `status=PAUSED` y cada id guardado al momento (un reintento
  sigue desde el que faltó): campaña (`/act_/campaigns`, `daily_budget` en centavos, `special_ad_categories=[]`) →
  conjunto (`/act_/adsets`, público con `publisher_platforms` y posiciones del tipo, intereses resueltos con
  `/search?type=adinterest`, `end_time` a las 23:59 del día de fin; mensajes con `destination_type` MESSENGER o
  INSTAGRAM_DIRECT) → creativo (Facebook: `object_story_id` `<página>_<post>`; Instagram: `object_id` de la página,
  `instagram_user_id` y `source_instagram_media_id`) → anuncio. En una campaña existente solo se crean el creativo y el
  anuncio en el conjunto elegido. Un fallo transitorio (red, límite, códigos 1 y 2) reintenta a +15 y +30 min; tres
  fallos o uno permanente dejan `error` con el motivo. Un `creando` de más de 15 min se retoma.
- **Escrituras en Meta.** Solo por `MetaAdsService.escribir` (POST, `services_ads._post`), que no llama a Meta con un
  `act_` inválido (`MOTIVO_ID_INVALIDO`) y traduce el error con `motivo_de_escritura`: un error de permiso (10, 200–299)
  es «Falta el permiso ads_management: pídelo en App Review»; el resto, los textos de `motivo_de_error` o «Meta
  rechazó el anuncio (código N)». Cada objeto creado deja `log()` a nombre de quien aprobó (o creó) la pieza.
- **Planificador.** El detalle de la pieza muestra «Pauta» por cuenta (`para_panel`, `_pauta_panel.html`): en espera
  (con su «Esto es lo que pasará»), creando, «Anuncio creado en pausa» con **Activar**, activo o el motivo del error.
  «Activar» (POST `activar_anuncio` con `destino`, confirmación «Esto es lo que pasará: empieza a gastar hasta $X/día
  hasta el dd/mm») lo puede el dueño o un supervisor de esa cuenta, o el superusuario; pone ACTIVE la campaña y el
  conjunto creados aquí y el anuncio (en una campaña existente, solo el anuncio).
- **Qué hace falta en Meta.** Hoy el token de anuncios solo tiene `ads_read`: crear y activar devuelven el motivo de
  `ads_management` hasta que la app lo tenga aprobado en App Review y la cuenta se vuelva a conectar pidiendo ese
  permiso (el alcance del login vive en `facebook/login_meta.py`, no se tocó aquí). El usuario del token también debe
  poder anunciar con la página.
- **No incluido.** La pauta no se guarda en el borrador automático (se elige al enviar); piezas hermanas (otro formato)
  no llevan pauta; un POST cuya respuesta se pierde puede dejar un objeto en pausa repetido en Meta.
- **Pruebas.** `whatsapp/test_pauta_publicacion.py` (todo HTTP simulado).


## «Ampliar» las vistas previas de Generar con IA (2026-12-10)

Pedido del dueño: ver en grande «Así se verá», como con Fancybox (ya cargado en `base.html`). Todo en
`static/js/whatsapp/crear_ia_ampliar.js` y `static/css/whatsapp/crear_ia_ampliar.css`, con `Fancybox.show` sobre lo que
la vista previa ya muestra (blob o URL; nada se vuelve a pedir al servidor):

- **Arte de Publicación/Historia (editor):** botón redondo «Ampliar» (`data-cia-ampliar="arte"`) en la esquina inferior
  derecha del lienzo (el arte se busca dentro de `[data-ci-vista="arte"]`, porque el lienzo del carrusel usa las mismas
  marcas `data-ci-*`); un clic normal en el lienzo sigue eligiendo y arrastrando. En el menú de clic derecho, «Ampliar»
  aparece con la foto elegida o sin nada elegido (`crear_con_ia.js` llama a `window.CrearIAAmpliar.arte()`). En el tipo
  Video abre el video con la capa del arte encima.
- **Vistas por red** (paso «¿Dónde lo vas a publicar?»): cada imagen de la grilla abre la galería de todas (también con
  Enter; las imágenes reciben `tabindex` y `role="button"`).
- **Carrusel:** botón en el lienzo de la diapositiva o «Ampliar» del clic derecho sobre la foto
  (`window.CrearIAAmpliar.carrusel()`): galería de todas las diapositivas con imagen, empezando por la elegida. Un clic
  sobre la diapositiva ya no amplía: elige la foto en el editor.
- **Reel:** botón o clic en «Así se verá»: contenido HTML con el video en marcha (silenciado, en bucle) y el título y el
  logo encima, 9:16 ajustado a la pantalla (`.cia-reel`).
Esc cierra y en celular se desliza entre imágenes (lo da Fancybox). El botón solo se ve cuando hay algo que ampliar.

## Editor estilo Canva en cada diapositiva del carrusel (2026-12-10)

Pedido del dueño: «en carrusel poder usarle el editor canvas así como si fuera imagen individual». La diapositiva
elegida se edita con el mismo editor de Publicación (barra contextual, clic derecho y pulsación larga, arrastrar y
cambiar tamaño con guías e imán, zoom de la vista, Capas, «Ampliar», color, fondo, negrita y orden por elemento,
reencuadre de la foto, Deshacer y «Cambiar con IA»). El código no está duplicado:

- **`static/js/whatsapp/crear_ia_editor.js`** (`window.CrearIAEditor.montar(nodo, opciones)`) es el editor con su
  propio estado (cajas, `libre`, encuadre, elegido, pila de deshacer, menú, arrastre, panel «Pedir a la IA»). Todas sus
  búsquedas quedan dentro de `nodo`; los oyentes de documento (teclado, cerrar menú) solo actúan si su editor se ve
  (`activo`). Lo que depende de la pantalla llega en `opciones`: `componer`, `zoom`/`ponerZoom`, `textoDe`/`ponerTexto`
  (el texto de cada elemento), `leerGlobal`/`ponerGlobal` (Letra y Fondo de la barra), `conMedio`, `esVideo`,
  `nombreLienzo`, `idea`, `pedirJson`, `instantanea`/`restaurar` (lo que «Deshacer» devuelve tras un cambio con IA o
  de texto), `iaImagen`, `iaVideo`/`iaUsarVideo`/`iaDescartarVideo`/`videoEnCurso` (solo Video), `subir` y `ampliar`.
  Devuelve `recibir` (cajas, poco contraste y avisos de una vista previa), `datos`, `cargar` (otro estado, p. ej. otra
  diapositiva con su propia pila de deshacer), `automatico`, `logoEnEsquina`, `guardarDeshacer`, `abrirIA`, `$` y
  `texto`. «Cambiar con IA» de un texto usa `ia_elemento`; de la foto, lo que mande la pantalla.
- **`templates/whatsapp/planificador/_editor_arte.html`**: la barra, el panel de IA, el lienzo, Capas, el color, el menú
  y el aviso del arte, incluido con `p` (prefijo de los id: `ci` en Publicación, `ct-c` en Carrusel), `video`,
  `carrusel`, `foto_id` y `ampliar`. `crear_con_ia.js` monta su editor en `.ci-editor-centro` y busca lo del lienzo con
  `editor.$`, nunca en toda la página (el carrusel va antes en el DOM con las mismas marcas).
- **Por diapositiva** (`crear_con_ia_tipos.js`): cada diapositiva lleva `diseno: {libre, encuadre, zoom}`, su pila de
  deshacer y la última respuesta de su vista previa. Al elegir otra, el editor guarda la actual y carga la nueva. La
  vista previa (`arte_componer`) va con el diseño común más el propio; la firma incluye ambos, así la tira de miniaturas
  se rehace sola después de cada cambio. Texto: editar en el lienzo (doble clic) o «Usar» la propuesta de la IA escribe
  en Título/Texto/Botón/Precio y escribir en el campo rehace el lienzo. La foto: «Cambiar foto con IA…» usa
  `ia_cambiar_imagen` (clave por defecto de imágenes, tipo publicación 4:5, con la escena de la diapositiva) y
  «Deshacer» vuelve a la imagen anterior; «Subir otra» usa el `arte_subir` de siempre.
- **«Aplicar este diseño a todas las diapositivas»** (bajo el lienzo, con su «Esto es lo que pasará»): copia a las demás
  las cajas libres de la elegida (posición, tamaño, color, fondo, negrita, orden, oculto); no copia textos, imágenes,
  encuadre ni acercamiento. Cada diapositiva guarda antes su estado en su pila, así «Deshacer» en cada una lo revierte.
  Cambiar la «Posición del texto» común vuelve todas al diseño automático y cambiar el «Logo» mueve la caja del logo de
  las que están en modo libre (igual que en Publicación).
- **Servidor**: `carrusel_enviar` lee el `diseno` de cada diapositiva (`crear_ia_carrusel_reel._diseno_propio`, validado
  con `arte_compositor.diseno_limpio`: elementos desconocidos fuera, zoom de 1 a 2,5) y compone cada una con el diseño
  común más el suyo; `arte['diapositivas'][n]['diseno']` lo guarda en la pieza (el `arte['diseno']` común sigue sin
  `libre`).
- **Borradores**: `carrusel.diapositivas[n].diseno` se guarda solo y se restaura al reabrir; el `diseno` de arriba del
  borrador es el de la primera diapositiva, así la miniatura de Mis posts se ve como el lienzo. «Duplicar» lo conserva.
- **Pruebas**: `whatsapp.test_crear_ia_carrusel_reel` (`test_cada_diapositiva_se_compone_con_su_propio_diseno`,
  `test_el_borrador_guarda_y_devuelve_el_diseno_de_cada_diapositiva`).

## Paginación de Mis posts y del tablero (2026-12-10)

- Mis posts (`?vista=posts&filtro=...&page=N`): `funciones_crear_ia.vista_mis_posts` ya no corta en 24 sin más. Los
  números de las píldoras salen de dos COUNT (borradores con `funciones_borradores_ia.cuantos` y piezas por estado) y
  solo se leen las tarjetas de la página (de a `LIMITE_MIS_POSTS`, primero los borradores y después las piezas, con
  LIMIT/OFFSET en cada tabla). El costo de IA (solo superusuario) se calcula para la página. Paginador del sistema
  (`core.funciones.paginador` sobre `range(total)` + `paginacion.html`) arriba y abajo.
- Tablero: la agenda ya paginaba en la base de a `LIMITE_PAGINA` (24) con un COUNT agregado por grupo y un LIMIT por
  grupo que entra en la página (también «Publicadas», que con el estado elegido trae todas las publicadas, no solo las
  recientes). Desde el 2026-12-10 usa el paginador del sistema (`core.funciones.paginador` sobre `range(total)` con el
  parámetro `pagina` + `paginacion.html`): abajo siempre que hay piezas y arriba solo con más de una página.
  `_paginacion.html` ya no se usa y se puede borrar tras un reinicio. El calendario mes/semana trae las piezas del
  rango y muestra 3 por día (6 en la semana) con «+N más».

## Generar video con IA en el tipo Video (2026-12-10)

Pedido del dueño: el tipo **Video** (9:16 para TikTok, LinkedIn y YouTube) decía «El video con IA desde tu imagen llega
en el próximo lote»; ahora «Generar video con IA» funciona igual que el del Reel y con su mismo código.

- **Pantalla** (`crear_con_ia.html`, panel `data-ci-panel-origen="video_ia"`, JS `crear_con_ia.js?v2.3`): «Primer cuadro
  del video» con **Generarlo con IA** o **Usar mi imagen como primer cuadro** (sube una foto con `arte_subir` tipo video;
  no se gasta la IA de imágenes), «¿Qué debe mostrar el video?» (se llena con la escena de «Generar textos» si está
  vacío), Movimiento (opcional), Estilo y Duración (5 o 10 s, `SEGUNDOS_CLIP`), y **«Esto es lo que pasará»**: imagen
  9:16 + clip de N s sin sonido, unos minutos, se abre en «Ajusta tu video», cuenta para el tope de IA del mes. El
  «Costo estimado» solo lo ve el superusuario (`consumos_crear_ia.puede_ver`, `ct.ve_costos`, precios de `ct`).
- **Generar**: pantalla de carga a pantalla completa mientras se pide el cuadro (`tipos_imagen` tipo video, clave por
  defecto de imágenes, 9:16, tope diario `MAX_IMAGENES_DIA`) y la tarea (`video_animar`); luego la franja «Generando tu
  video de N s con IA… m:ss» con los segundos que corren y la consulta a `ia_video_estado` cada 8 s, como el reel.
  «Animar de nuevo» reanima el mismo cuadro sin pedir otra imagen.
- **Código compartido** (`whatsapp/crear_ia_carrusel_reel.py`): `generar_imagen` acepta el tipo video
  (`TIPOS_IMAGEN`, `es_tipo_imagen`) y `animar_imagen` (antes `animar_reel`) atiende `reel_animar` y `video_animar`;
  `cuadro_vertical` recorta al centro a 9:16 la imagen que se anima (una foto propia horizontal también sirve). El
  consumo se registra una vez por llamada como siempre: el cuadro al generarse y el clip al terminar
  (`reel_clip._registrar_consumo` desde `cambio_video_ia.estado`); los ids vuelven en `consumos`.
- **Resultado**: el clip queda como variante de video (`cambio_video_ia._guardar_resultado`) y la pantalla lo pone como
  si se hubiera subido (`estado.token` y `estado.video`, en la tira) y abre «Ajusta tu video»: título y logo con la capa
  del arte de siempre (`video_capa`, «El texto se ve»), luego «Elige redes» con TikTok, LinkedIn y YouTube y su «Esto es
  lo que pasará»; «Enviar a publicación» usa `funciones_crear_ia.enviar` (`video_final`).
- **Borrador**: `datos['generar_video']` = {primer, escena, movimiento, estilo, segundos, cuadro, cuadro_propio, tarea};
  el cuadro va en los tokens del borrador (no sale en la tira al reabrir) y el video generado queda en `imagenes` con su
  `video`. Al reabrir con una tarea en curso, la pantalla sigue preguntando. «Duplicar como nuevo» cambia el token del
  cuadro y no copia la tarea (`cambiar_tokens`, ahora para todos los tipos; también limpia la tarea del reel).
- **Reel**: el mismo «Usar mi imagen como primer cuadro» en «Generar con IA» (`crear_con_ia_tipos.js?v1.3`;
  `reel.primer` y `reel.cuadro_propio` en el borrador).
- Pruebas: `whatsapp/test_crear_ia_video_ia.py` (proveedores simulados; base común `BaseTiposIA` en
  `test_crear_ia_carrusel_reel.py`).

## Referencias y música en Generar con IA (2026-12-10)

Pedido real de un cliente: «tomo una foto del producto (una hamburguesa), digo "mejora esta foto y promociona dos por
uno" y sale un arte bonito». Dos bloques nuevos dentro del diseño de siempre (parciales
`_crear_ia_producto.html` y `_crear_ia_musica.html`, JS `crear_ia_referencias.js` y CSS `crear_ia_referencias.css`;
`crear_con_ia.js?v2.4` y `crear_con_ia_tipos.js?v1.4` leen `window.CIReferencias`).

- **Foto de tu producto (opcional)**, en el paso 1 de Publicación/Historia/Video (`data-cp="ci"`), Carrusel (`ct-c`) y
  Reel (`ct-r`). De 1 a 4 fotos JPG, PNG o WebP de hasta 20 MB (`producto_subir` → `crear_con_ia.guardar_productos`:
  extensión, tamaño y que Pillow la lea; si una falla no queda ninguna). Cada foto espera como una variante (token,
  1 h). Elección «Que la IA la mejore» (por defecto) o «Usarla tal cual», con su «Esto es lo que pasará» por tipo
  (`PASARA_PRODUCTO`). Si la clave de imágenes de la plataforma no edita (`generacion_imagen.edita_imagen`), «mejorar»
  queda apagado con su aviso y el servidor igual devuelve la foto tal cual (`tal_cual`, `aviso`) sin gastar IA.
  - Los textos (`ia_textos`, `carrusel_textos`, `reel_textos`) reciben `productos` (cuántas fotos) y el pedido al
    Redactor suma `nota_productos` (el título y el botón hablan de ese producto y de la promo tal como viene, p. ej.
    «2x1»); la Directora de arte describe solo el entorno (`PEDIDO_ESCENA_PRODUCTO`).
  - Publicación/Historia: «Generar imagen con IA» con fotos y «mejorar» manda `productos` a `ia_variantes`; cada
    variante es una edición de FLUX.2 Pro con todas las fotos como referencia (`input_image` a `input_image_4`) y el
    prompt `prompt_producto` (producto reconocible, mejor luz y fondo, espacio libre para el texto, sin letras nuevas).
    «Tal cual» pasa las fotos al editor sin llamar al servidor.
  - Carrusel: con «mejorar», la diapositiva `indice` parte de la foto `indice` (en ronda) por `tipos_imagen`; con «tal
    cual», las primeras diapositivas toman las fotos y las demás se generan con IA.
  - Reel y Video («Generar con IA»): con «tal cual» la foto es el primer cuadro y va directo a `reel_animar` /
    `video_animar` (Kling o MiniMax, recortada a 9:16 por `cuadro_vertical`, sin costo de imagen); con «mejorar»,
    `tipos_imagen` hace el cuadro 9:16 mejorado y luego se anima.
- **Música** del Reel (`data-cm="ct-r"`, en el paso 2, para los tres orígenes) y del Video (`data-cm="ci"`, en el paso
  2 del tipo Video y de Publicación › Video): «Música: No / Sí» y, con Sí, «Subir música» (`musica_subir`:
  `planificador.validar_musica` + declaración de derechos, `TEXTO_DERECHOS`) o «Crear música con IA» (`musica_ia`:
  Google Lyria de Magnific, 30 s instrumental, con
  el ánimo elegido y la idea; ver `whatsapp/musica_crear_ia.py` y `.ai/docs/magnific.md`). Vista previa con
  `<audio controls>`, «Otra versión» y «Quitar». Tope `MAX_MUSICAS_DIA` = 10 por persona, candado por marca, topes del
  cliente; el consumo es unidad «segundo» con el modelo `magnific-google-lyria` (precio estimado sin confirmar:
  0,06 USD por pista; para los topes cuenta como 1 imagen) y en el costo del post sale como «Música». El «Esto es lo
  que pasará» suma el costo estimado solo para el superusuario. El «Esto es lo que pasará» de «Generar video con IA»
  (Video y Reel) dice «sin sonido» o «con música» según la elección (evento `ci-musica`,
  `CIReferencias.sonido`) y, con música con IA, suma el precio de la pista (`data-cm-precio`, solo superusuario).
- **Publicación › Imagen / Video** (paso 2, `name="ci_medio"`): en Publicación, «Video» usa el mismo bloque del tipo
  Video («Subir mi video» / «Generar video con IA», primer cuadro y música) y la pieza se guarda como tipo `video`
  (vertical 9:16: reel en Instagram y Facebook, video en TikTok, LinkedIn y YouTube; la nota lo dice). En Historia,
  «Video» usa el mismo bloque pero la pieza sigue siendo `historia` (`estado.medio = 'video'`, `medio=video` en el
  POST): `funciones_crear_ia.enviar` arma el MP4 9:16 con la zona segura de historias (`video_final` y `capa_video`
  con tipo `historia`), le mezcla la música y lo deja en `video_subido`; no hay arte por red ni piezas hermanas. Las
  cajas de red usan `data-ci-red-historia-seg` (3 a 60 s en Instagram y Facebook) y el resumen dice «1 historia en
  video (24 h)». La publicación de historias en video es de `planificador_publicar.py` (Instagram `STORIES` con
  `video_url`, Facebook `video_stories`).
  - Envío: el token `musica` viaja con `reel_enviar` y `enviar`. Reel con fotos: la pista va a
    `PublicacionProgramada.musica` con la declaración de derechos (el reel se arma en la cola y `reel.armar` ya la
    mezcla). Reel o Video con video: `musica_crear_ia.mezclar` pone la música en el MP4 con ffmpeg (`comando_mezcla`:
    video copiado sin recodificar, música en bucle con fundido de entrada y de salida, `-t` = duración del video; si el
    video trae audio queda de fondo al 25 %). `datos_ia['arte']['musica']` guarda nombre, origen y segundos.
  - Los archivos quedan en `media/planificador/musica_crear/<32 hex>.m4a|mp3`; el token vence a las 2 h. La música y
    las fotos del producto no se guardan en el borrador: al reabrirlo hay que volver a elegirlas.
- Pruebas: `whatsapp/test_crear_ia_referencias_musica.py` (Magnific, IA, ffmpeg y ffprobe simulados; Redis falso).

## Un video a todas las redes (2026-12-10)

Decisión del dueño: un video va a todas las redes. Una pieza de tipo **Video** (subida en el Planificador o hecha en
«Generar con IA») puede marcar también cuentas de Instagram y Facebook, y ahí sale **como reel** por el mismo camino del
tipo Reel; en TikTok, LinkedIn y YouTube sigue saliendo como video. El tipo de la pieza no cambia (`tipo='video'`).

- **Reglas** (`whatsapp/planificador.py`): `REDES_DEL_VIDEO` (las cinco redes), `TIPOS_CON_VIDEO` (`reel`, `video`),
  `sale_como_reel(pieza, red)` (reel, o video en Instagram/Facebook) y `forma_en_red(pieza, red)` ('reel' o 'video';
  '' para los demás tipos). `motivo_video_en_red(red, medidas)` da el motivo concreto, con la red delante, cuando el video
  no cabe: Instagram, MP4 o MOV de 3 s a 15 min (`INSTAGRAM_REEL_SEGUNDOS`; la API de Instagram solo publica video como
  reel); Facebook, MP4 o MOV vertical 9:16 de al menos 540 × 960, de 3 a 90 s (`REEL_SEGUNDOS`) y hasta 100 MB. Ejemplo:
  «Facebook: el reel debe durar de 3 a 90 s; tu video dura 2 min 00 s.»
- **Formulario** (`PiezaForm._limpiar_video`): valida esos topes en el servidor (error en `video_subido` con «Quita la
  cuenta o sube otro video.»), el texto de Instagram (2.200 caracteres y 30 hashtags) y ya no exige TikTok: basta una
  cuenta de cualquier red (`TEXTO_UNA_VIDEO`).
- **Paso «Dónde»** del Planificador: `_tipos_de_red` deja a Instagram y Facebook admitir «video». En `planificador.js`
  (`?v3.4`) `apagarPorVideo` lee la duración y las medidas del video elegido (`loadedmetadata`) y apaga la cuenta de
  Instagram o Facebook que no cabe, con el motivo en su nota (`data-pl-motivo-video`, que `alternarTipo` respeta); el
  aviso «Para guardar falta» ya no pide TikTok si hay otra cuenta.
- **Revisión y «Esto es lo que pasará»**: `_revision_video_subido` suma «Instagram: sale como reel» / «Facebook: sale
  como reel» o el motivo como error; `_que_pasara_video` junta las líneas de reel (`_que_pasara_reel`, con los segundos
  del video subido) y las de TikTok. En el panel y la fila del tablero, cada cuenta de una pieza de video o reel dice
  «como reel» / «como video» (`_destino(...).forma`).
- **Generar con IA** (`funciones_crear_ia.py`, `crear_con_ia.js`): `REDES_DEL_TIPO['video']` = `REDES_DEL_VIDEO`, así
  «¿Dónde lo vas a publicar?» ofrece Instagram y Facebook; cada caja trae su tope (`data-ci-red-reel-seg`, de
  `SEGUNDOS_REEL_RED`). `duracionVideo()` lee la duración del video (subido o generado) con un `<video>` de solo
  metadatos y `motivoVideo()` apaga la cuenta que no cabe con el motivo en `[data-ci-red-no]` en vez de «No admite este
  tipo de pieza». El resumen dice «Instagram: 1 reel», «Facebook: 1 reel», «TikTok: 1 video». Tarjetas: Video «video en
  TikTok, LinkedIn y YouTube; reel en Instagram y Facebook»; Reel «Solo Reels de Instagram y Facebook». El servidor
  vuelve a validar todo con `PiezaForm` al enviar.
- **Publicación** (`planificador_publicar.py`): todo lo que antes miraba `tipo == 'reel'` en Instagram y Facebook usa
  `sale_como_reel`: contenedor `REELS` en Instagram (sondeo largo, motivos `*_reel`), los tres pasos de
  `/video_reels` en Facebook con su conciliación, el cupo de 30 reels por página (cuenta reels y videos) y el permiso de
  historias de la página. Un video sin archivo falla con `video_sin_archivo`.
- **Publicación con video** (pedido del 10-dic-2026): en «Generar con IA», Publicación › Video guarda la pieza como tipo
  `video` (acuerdo con quien hace esa pantalla): reel en Instagram y Facebook, video en TikTok, LinkedIn y YouTube. En
  Facebook sale como reel porque el publicador de Facebook solo tiene `/video_reels` (no sube video de feed): si el
  video no es 9:16 de 3 a 90 s, la cuenta de Facebook se apaga con el motivo.
- **Historia en video** (mismo pedido): la pieza sigue siendo `tipo='historia'` con el MP4 en `video_subido` (la imagen,
  si llega, queda de miniatura). `historia_en_video(pieza)`; `PiezaForm._limpiar_historia_video` (llega un video, o la
  historia ya lo tiene y no llega otra imagen) valida solo Instagram y Facebook y el tope de
  `motivo_video_en_red(red, medidas, 'historia')`: las dos, MP4 o MOV de 3 a 60 s (`SEGUNDOS_HISTORIA_VIDEO`);
  Facebook, además, vertical 9:16 de al menos 540 × 960 («Facebook: la historia debe durar de 3 a 60 s; tu video dura
  1 min 15 s.»). `_guardar_video` conserva el video (`form.historia_video`), la huella incluye el video, la revisión dice
  «Instagram: sale como historia en video (24 h)» y «Esto es lo que pasará», «Instagram (cuenta): sale 1 historia en
  video de 20 s, sin texto ni enlace; se ve 24 horas». La fila del tablero dice «Historia en video · N s».
  Publicación: Instagram crea el contenedor `STORIES` con `video_url` (`crear_contenedor_historia_video`), lo sondea como
  un reel (`lleva_video`) y lo publica; la conciliación busca en `/stories` una historia `VIDEO`. Facebook
  (`_publicar_historia_video_facebook`): `video_stories` start → `subir_reel` (rupload por URL) → finish, con el
  `video_id` en `id_contenedor` en el acto y, antes de repetir, la búsqueda de la historia por ese `video_id`
  (`historia_de_foto`). Motivos propios `formato_historia_video`, `permanente_historia_video` e `historia_video`. El
  Planificador «Nueva pieza» no tiene todavía el campo de video en Historia: la historia en video se hace en «Generar
  con IA» (pantalla de referencias-musica), que usa `SEGUNDOS_HISTORIA_VIDEO` para apagar la cuenta con el motivo.
- **No hecho**: un Reel no sale todavía en TikTok, LinkedIn ni YouTube. Los publicadores podrían tomar su MP4, pero el
  formulario del reel (Planificador y `crear_ia_carrusel_reel.py`) no pide las opciones que esas redes exigen (privacidad
  y opciones de TikTok contra `creator_info`, título y declaraciones de YouTube) y el reel armado solo existe después de la
  cola, cuando ya no se puede validar la duración máxima de la cuenta de TikTok.
- Pruebas: `whatsapp.test_planificador_reel_subido.VideoATodasLasRedesTest` y `HistoriaEnVideoTest`. Commits: 605ea0ec (Planificador y
  publicador), a33ed094 (Generar con IA, servidor); el JS y la plantilla de Generar con IA entraron en 0ca4e9e0.

## Generaciones en segundo plano (2026-12-10)

Pedido del dueño: «si recargo o me voy, el video se termina pero nunca llega al borrador ni me avisan; las fotos del
producto y la música tampoco quedan». Diseño aprobado: sin Celery, con el estado compartido (Redis) y un cron por
minuto.

- **Índice de tareas:** cada clip de video con IA (cambio de video `ia_video`, `video_animar` del tipo Video y
  `reel_animar`) se registra con `cambio_video_ia.registrar`: la tarea recuerda `usuario`, `borrador`, `destino`
  (`video_ia`, `generar_video` o `reel`) y, si se pidió sobre una pieza reabierta, `pieza`; entra al conjunto
  `crear_ia:video_ia:pendientes` del estado compartido (`sumar_a_conjunto` / `quitar_de_conjunto` / `miembros`, SADD,
  SREM y SMEMBERS). Vence a las 2 h como la tarea.
- **Un borrador antes de pedir:** las tres acciones pasan por `funciones_borradores_ia.con_borrador`: usa el borrador de
  la pantalla o crea uno en el servidor (`asegurar`), pide el clip con su id y anota la tarea en `datos`
  (`anotar_tarea`: `video_ia`, `generar_video.tarea` o `reel.tarea`), todo en una transacción (si el pedido falla, el
  borrador nuevo no queda). La respuesta trae `borrador` y la pantalla lo adopta. En una pieza reabierta no hay
  borrador: va `pieza_abierta` y la tarea queda en `crear_ia:video_ia:pieza:<usuario>:<pieza>` (`de_pieza`;
  `funciones_crear_ia.reabrir` la devuelve en `video_ia` y la pantalla retoma la pregunta).
- **Quien llega primero cierra:** el navegador (`ia_video_estado` → `cambio_video_ia.estado`) y el cron
  (`cron_jobs/sondear_generaciones_ia.py` → `generaciones_ia_fondo.sondear_pendientes`) usan el mismo
  `cambio_video_ia.avanzar`: freno de una consulta cada 5 s, candado `:procesando` (5 min) y relectura de la tarea antes
  de consultar, así el consumo (`reel_clip._registrar_consumo`, además con su marca por tarea) y la descarga pasan una
  sola vez. Pasados `ESPERA_MAX_SEG` (20 min) la tarea se cierra con «El video tardó demasiado y se canceló».
- **Al cerrar** (`cambio_video_ia._cerrar`): suelta el turno de la persona, saca la tarea del índice y llama a
  `funciones_borradores_ia.unir_video`: el primer cuadro del clip pasa a disco como las demás imágenes del borrador
  (el MP4 queda en `planificador/video_base/`), el token entra en la tira (`video_ia`), además como elegido con la vista
  en «Ajusta tu arte» (`generar_video`) o como video del reel (`reel`), la tarea queda en blanco y el consumo se suma a
  `datos['consumos']`; si falló, `aviso_generacion` con el motivo (la pantalla lo muestra al reabrir). El resultado
  queda en `datos['resultados_ia']` (los últimos 10): si una pantalla vieja guarda con la tarea todavía abierta,
  `guardar` lo vuelve a aplicar y el clip no se pierde.
- **Aviso:** si el cron cerró la tarea y la pantalla no preguntó por ella en los últimos 30 s (latido
  `:latido` que deja cada `ia_video_estado`), crea una `seguridad.Notificacion` (campana) «Tu video está listo» (tipo
  3) o «No se pudo generar tu video» con el motivo (tipo 4), con enlace `/publicaciones/generar-con-ia/?borrador=<id>`
  (o `?pieza=<id>`), y manda el push (`core.notificacion_config.enviar_not_push`). Sin costos ni claves en el texto.
- **Reabrir:** con la tarea en curso, la pantalla retoma la pregunta y muestra el tiempo transcurrido (el del servidor);
  si ya terminó, muestra el clip en su lugar. En el cambio de video abre el panel «Pedir a la IA» de video.
- **Fotos del producto y música:** la pantalla manda en `datos['referencias']` (`CIReferencias.instantanea`) las fotos
  del producto por bloque (`ci`, `ct-c`, `ct-r`: tokens y modo) y la música (Sí/No, subir o IA, token, nombre,
  segundos); los tokens de las fotos van también en `tokens`, así pasan a disco como las demás imágenes (no se pintan en
  la tira). `guardar` copia en `musicas_guardadas` la ruta de cada música elegida y `musica_crear_ia.buscar`, si el token
  venció, la recupera de ahí (`musica_guardada`). Al reabrir, `para_reabrir` devuelve `musicas` con su dirección y
  `CIReferencias.restaurar` vuelve a poner fotos, modo y música. Al duplicar se copian las fotos con tokens nuevos.
- **Música con IA:** se crea en la misma petición (Lyria responde en menos de un minuto), no hay tarea que esperar.
- **Cron:** `* * * * * cd /home/fastchat/fastchatdj && /usr/bin/flock -n /run/lock/fastchat-sondear-generaciones-ia.lock
  /home/fastchat/fastchatdj/venv/bin/python cron_jobs/sondear_generaciones_ia.py >> /var/log/fastchat_crons.log 2>&1`.
  Sin él todo sigue como antes: el navegador termina la tarea si la persona está en la página o vuelve antes de 2 h.
- Pruebas: `whatsapp.test_generaciones_segundo_plano`.

## Solo generar y descargar (14-dic-2026)

Quien solo quiere generar con IA, sin publicar, baja el contenido listo para todas las redes sin volver a gastar IA.
Lógica en `whatsapp/crear_ia_descargas.py` (sin request) y, para el carrusel, `crear_ia_carrusel_reel.zip_de_diapositivas`.

- **Último paso, bloque «Solo quiero descargarlo»** (`data-ci-descarga-todas`, y `data-ct-descarga-todas` en carrusel).
  «Descargar para todas las redes» pide `descargar_zip` con `modo=todas`: no exige redes marcadas en «Dónde», ni cuentas
  conectadas ni enviar. El «Descargar todo» de las redes marcadas (`descargar_zip` sin `modo`) sigue igual. Lo generado
  queda en su borrador (autoguardado) y se vuelve a bajar desde Mis posts sin gastar IA.
- **Imágenes (publicación e historia)**: `.zip` con una carpeta por red (`<red>/<formato>_<ancho>x<alto>.jpg`) y su
  `<red>/copy.txt` (el copy de esa red o el general). Los formatos salen de `crear_con_ia.formatos_descarga_de`:
  los de publicación (`FORMATOS_RED`) más `FORMATOS_SOLO_DESCARGA`: YouTube (miniatura 16:9 1280×720 y Shorts 9:16),
  Estados de WhatsApp (9:16), Pinterest (2:3, 1000×1500) y X (16:9, 1600×900). Esas cuatro redes son **solo
  descarga**: no están en `FORMATOS_RED`, así que no aparecen en «Dónde» ni agregan publicación. Los formatos nuevos
  viven en `arte_compositor.FORMATOS`; `adaptar_arte` y `zip_de_artes` también los aceptan (una descarga suelta).
- **Video (tipo Video, o historia en video)**: cuatro formatos (`FORMATOS_VIDEO`: 9:16, 4:5, 1:1, 16:9). El video queda
  entero y centrado, el sobrante se rellena con el mismo video desenfocado (`arte_video.renderizar(desenfocar=True)`) y
  encima va la capa del arte de ese formato (`arte_video.capa`, reuso). Acciones: `video_formato` (un MP4 por formato) y
  `descargar_zip` con `modo=todas` (`video/video_<formato>_<ancho>x<alto>.mp4`, `LEEME.txt` con qué archivo va en cada
  red y `<red>/copy.txt`). Es una sola petición, con el tope de tiempo de un video de «Enviar»
  (`arte_video.TIEMPO_MAXIMO`, repartido entre los cuatro formatos): sin cola ni cron nuevos.
- **Carrusel**: acción `carrusel_zip`: todas las diapositivas compuestas con el diseño de «Enviar» en `4x5/diapositiva_01.jpg`…
  y `1x1/…`, numeradas en orden, más `copy.txt`.
- Reel con fotos y reel con IA no tienen descarga propia en este lote.
- Pruebas: `whatsapp/test_solo_descargar.py`.
- **Reel (15-dic-2026)**: en el último paso del reel con video propio o hecho con IA, «Descargar reel» (`descargar_zip` con
  `modo=todas` y `tipo=reel`, o `video_formato`) arma el video en 9:16, 4:5, 1:1 y 16:9 como el tipo Video, con la capa del
  arte. Con fotos, o sin video, avisa «Primero arma el reel» y no genera nada. En Mis posts, cada pieza reel trae un botón
  `data-ci-reel-zip` (acción `reel_armado`): baja el MP4 final ya armado (`video_subido` o el de la cola, `video`) en los
  cuatro formatos, sin capa nueva (el arte ya va puesto), con `LEEME.txt` y el texto del post; si aún no tiene MP4,
  avisa lo mismo. Sin IA y sin cola nueva (`arte_video.renderizar` acepta `capa_png=None` con `desenfocar`).

## Ángulos del producto (15-dic-2026)

Idea de la app «Gen Angles» de Canva, aprobada por el dueño el 14-dic: en Generar con IA, nueva pestaña **Ángulos del producto**
(sección `data-ci-vista="angulos"`, parcial `_crear_ia_angulos.html`, `crear_ia_angulos.js`, `crear_ia_angulos.css`). La persona
elige la foto de su producto (de «Material de la empresa», los `ProductoIA` con foto de su marca, o una que suba con
`arte_subir`) y la vista con tres controles: **giro** (círculo de 8 posiciones, 0/45/…/315°), **altura** (4: desde abajo -30,
a la altura de los ojos 0, alto 30, desde arriba 60) y **distancia** (3: detalle, medio, completo → zoom 8/5/2). La IA genera
el mismo producto visto desde ese ángulo. «Set para carrusel» pide 4 vistas (frente, 3/4, lado y detalle) con la misma semilla.

- **Motor** (`agents_ai/generacion_camara.py`): Magnific Change Camera (`POST /v1/ai/image-change-camera`, tarea asíncrona;
  `image` es una URL https pública, no base64) con la misma clave de Magnific de las imágenes. La foto espera unos minutos en
  `media/angulos_tmp/<32 hex>/foto.jpg` (BASE_URL_PRODUCCION + /media/…, nombre no adivinable) y se borra al cerrar la tarea; el
  cron borra las que queden sin cerrar (3 h). **Respaldo** si la tarea falla o la clave no es de Magnific: Gemini
  `gemini-2.5-flash-image` (la clave de respaldo de la de imágenes si es de Gemini, `providers/gemini_imagen.py`) o, con clave de
  Magnific, FLUX.2 Pro editando la foto con la frase de la pose (el vocabulario de la LoRA de 96 poses: «right side view elevated
  shot medium shot»). El respaldo es síncrono, una vista por consulta.
- **Flujo** (`whatsapp/angulos_producto.py`, acciones `angulos_pedir`, `angulos_estado`, `angulos_carrusel`): como el cambio de video
  (`cambio_video_ia`): tarea en el estado compartido con índice `LLAVE_PENDIENTES`, el navegador pregunta cada 4 s y el cron
  `sondear_generaciones_ia.py` (`generaciones_ia_fondo._sondear_angulos`) la avanza y avisa si la persona se fue. Sin Celery ni cron
  nuevo. Una tarea por persona a la vez y tope de `MAX_VISTAS_DIA` (40) vistas por marca y día.
- **Borrador**: las vistas listas pasan a disco y quedan en un borrador (`funciones_borradores_ia.unir_angulos`, `datos['angulos']`):
  sobreviven a recargar, salen en Mis posts y se bajan con «Solo descargar». «Usar en un post» abre ese borrador en Crear post;
  «Mandar al carrusel» arma otro borrador de tipo carrusel con las vistas como diapositivas, sin títulos.
- **Consumo y costo**: una fila de `ConsumoTokenIA` por vista (acción `cambiar_angulo`, unidad imagen, modelo
  `magnific-change-camera`; con respaldo, el modelo del respaldo). Precio **por confirmar**: `crm/costos_ia.PRECIOS_USD_POR_UNIDAD`
  lo estima en 0,05 USD (como FLUX.2 Pro) y `PRECIOS_POR_CONFIRMAR` lo marca; solo el administrador ve el costo. Topes, permiso del
  cliente y cortes de `ia_disponible` como las demás generaciones.
- El logo y los textos reales no los dibuja la IA: van encima con `arte_compositor` como en cualquier imagen.
- Pruebas: `whatsapp/test_angulos_producto.py` (Magnific y Gemini simulados; ninguna llamada real).

### Ángulos del producto v2 (15-dic-2026): instrucciones, guías y diseño

- **Instrucciones (opcional)**: Change Camera no acepta texto. Con instrucciones («fondo blanco de estudio, sombra suave») la vista se
  genera en **un solo paso** con Seedream 4.5 Edit de Magnific (`POST /v1/ai/text-to-image/seedream-v4-5-edit`, foto como
  `reference_images` en base64, prompt = frase de la pose + instrucciones, `aspect_ratio` el más cercano a la foto), con la misma
  clave. Sin instrucciones sigue Change Camera. Si Seedream falla, el respaldo (Gemini o FLUX.2 Pro) conserva las instrucciones.
  El consumo se registra con el modelo real (`magnific-seedream-v4-5-edit`, precio estimado de 0,04 USD por vista **por
  confirmar**, editable en Modelos y precios) y «Esto es lo que pasará» y el costo del administrador dicen cuál camino se usa.
- **Guías**: la tarjeta de la foto dice «Funciona mejor con una foto del producto real…». Al subir una foto,
  `crear_con_ia.aviso_foto_plana` avisa (sin bloquear) si parece un logo o gráfico plano: con transparencia o con 5 colores o menos
  (cubos de 8 niveles por canal con al menos 1 % de los píxeles).
- **Diseño**: columna izquierda «Tu foto» y debajo «Desde dónde»; columna derecha «Tus vistas» (apiladas en celular). La tarjeta
  «Generando…» es una miniatura de 160 px como máximo.
- **Cámara que se mueve (15-dic-2026)**: el selector de 8 posiciones fijas pasó a una cámara arrastrable alrededor de un círculo
  (pointer events: ratón y dedo; imán de 6° a las 8 posiciones; flechas del teclado mueven 15°) con la foto del producto en una
  tarjeta CSS 3D (`perspective`, `rotateY` por el giro, `rotateX` por la altura, `scale` por la distancia; sin transición con
  `prefers-reduced-motion`) y el texto «Vista aproximada: la IA dibuja el ángulo real». Altura (-30 a 90) y distancia (0 a 10) son
  deslizadores con los botones anteriores como atajos. «Esto es lo que pasará» describe la cámara en palabras. El navegador manda
  los grados exactos (`horizontal`, `vertical`, `zoom`) y, por compatibilidad, la posición del selector más cercana; el servidor
  valida rango y tipo (`generacion_camara.pose_libre`: 0 a 360, -30 a 90, 0 a 10; rechaza texto, booleanos y no finitos) y toma la
  frase de la pose más cercana para el respaldo y las instrucciones.
- **Misma vista de la foto**: la posición inicial es 3/4 por la derecha, 20° de altura y plano medio. Si la cámara queda casi donde
  la foto (giro ±20°, altura ±10°, distancia 4 a 6), la pantalla avisa y deshabilita «Generar esta vista», y el servidor rechaza el
  pedido con el mismo aviso (`generacion_camara.igual_a_la_foto`): no se gasta IA para devolver lo mismo. El set para carrusel parte
  de «frente un poco desde arriba».
- **Costo**: la etiqueta «Costo de IA de estas vistas» solo sale al superusuario (el mismo que ve `costo_ia`) y solo si el monto es
  mayor que cero.

- **Instrucciones en dos pasos (15-dic-2026, tarde)**: en la primera prueba real con instrucciones, Seedream en un solo paso
  devolvió casi la misma foto (no respeta el ángulo). Ahora, con instrucciones y la foto en URL pública, cada vista va en **dos
  pasos**: (1) Change Camera gira la cámara con los grados exactos; (2) al terminar, `_avanzar_vista` crea una tarea de Seedream
  4.5 Edit sobre ese resultado con `generacion_camara.prompt_ajuste` («misma composición, mismo ángulo; solo aplica…») y
  `vista['ajuste']`. Se registran los dos consumos (Change Camera + Seedream) y el costo del administrador suma los dos precios.
  Si el segundo paso no se puede crear, queda la vista girada. Sin URL pública, Seedream lo hace en un solo paso como antes.
- **Colores de mi marca**: el primer atajo es «Fondo con los colores de mi marca» (`FRASE_MARCA`). Si las instrucciones
  mencionan «marca», `_con_colores` agrega a lo que recibe la IA (`tarea['instrucciones_ia']`) los colores de Mi marca en #rrggbb
  (`edicion_video.colores_de_marca`), para el fondo o la escena y nunca sobre el producto. La pantalla solo ve el texto de la persona.
- **Generando y ampliar**: la tarjeta «Generando…» tiene un ícono que late, un brillo que la recorre (sin degradados) y una barra
  con los segundos que lleva (avance estimado `1 - e^(-t/35)`, tope 95 %); sin animación con `prefers-reduced-motion`. Una vista
  lista es un botón que la abre en grande con Fancybox (`Fancybox.show` con todas las vistas listas, en orden).

## Editar video (15-dic-2026)

Pestaña **Editar video** de Generar con IA (junto a Crear post, Ángulos y Mis posts, recordada en `localStorage`): una línea de
tiempo tipo Canva con ffmpeg y subtítulos automáticos con faster-whisper. **No gasta IA de pago.** Sin campos ni migraciones: la
edición vive en el JSON del borrador (`datos['edicion']`). Archivos: `whatsapp/edicion_video.py` (fuentes, validación y orden de
ffmpeg), `edicion_video_cola.py` (cola), `edicion_subtitulos.py` (whisper), `funciones_edicion_video.py` (lo que orquesta la vista,
acciones `edicion_*`), pantalla `_crear_ia_editar.html`, `crear_ia_editar.js` y `crear_ia_editar.css`.

- **Entradas**: subir clips (MP4, MOV, WebM, hasta 100 MB) e imágenes (JPG, PNG, WebP, hasta 20 MB); «Editar video» en cada post de
  Mis posts que tenga video (pieza o borrador) y en el resultado del reel (`edicion_abrir`). Un video ya hecho se **copia** a la
  carpeta de la persona y la edición va a un borrador NUEVO: el original no se pisa.
- **Fuentes**: `media/editar_video/u<id>/<32 hex>.<ext>`, con nombre del servidor (nunca el de la persona). Clips validados con ffprobe:
  un solo video de un códec normal, a lo sumo un audio, sin datos ni subtítulos ni adjuntos, contenedor conocido y menos de 30 min;
  imágenes pasadas por Pillow a JPEG (máx. 2160 px). `cola.limpiar` borra las fuentes de más de 30 días y las carpetas `edvid_*` de más de 1 h.
- **Topes**: 12 escenas, 90 s en total, 30 textos y 150 subtítulos; 20 armados y 30 trabajos de subtítulos por marca y día; un trabajo
  activo por persona. `edicion_video.limpiar` valida todo en el servidor (recortes dentro del clip, duraciones, tiempos, colores, música).
- **Línea de tiempo**: escenas que se reordenan arrastrando (o con flechas y Alt + flechas), recorte de entrada y salida, duración de
  cada imagen, duplicar, quitar y transición en cada corte: ninguna, fundido (`fade`), deslizar (`slideleft`) y zoom (`zoomin`) con
  `xfade` de 0,5 s (menos en escenas cortas; la transición solapa las escenas y la música y el audio van con `acrossfade`).
- **Textos con tiempo**: texto, inicio y fin, arriba, centro o abajo dentro de la zona segura de `whatsapp/reel.py` (`ZONA_SUPERIOR` y
  `ZONA_INFERIOR`), animación (aparecer o subir) y color de Mi marca (caja con texto de contraste). `drawtext` con el texto en archivos.
- **Música y audio**: la música propia (`musica_subir`, con la declaración de derechos) con volumen, y mantener o silenciar el audio de
  los clips (global y por clip).
- **Subtítulos automáticos**: faster-whisper `base` (copia local del modelo, sin red), CPU, int8, 2 hilos, tope de 240 s, uno a la
  vez. Transcribe el audio de cada escena ya recortada y lo coloca en el tiempo del video armado; los trozos se parten en
  subtítulos de hasta 64 caracteres (2 líneas). La lista queda **editable** (texto y tiempos) antes de armar; si no hay voz o no hay
  audio lo dice claro. Los subtítulos se queman con el color de la marca.
- **Vista previa** en el navegador (video HTML5 con el recorte y capas CSS de textos y subtítulos, sin CPU del servidor); aproximada:
  no muestra las transiciones.
- **Armado en segundo plano**: `encolar` deja la tarea en el estado compartido (`LLAVE_COLA`) y el cron `armar_reels.py` (ya
  programado cada minuto, sin entrada nueva en el crontab) corre `edicion_video_cola.procesar_cola`: candado de archivo
  `/run/lock/fastchat-editar-video.lock`, un trabajo a la vez, reserva de 12 min con recuperación (una vez y luego error), y ffmpeg
  con `timeout -k 10 300 nice -n 19 … -threads 2` en su propio grupo de procesos (se mata con `killpg`). Los errores guardados no
  llevan rutas. Al terminar, el MP4 queda como **versión** del borrador (`unir_edicion`, `datos['edicion_versiones']`), con su
  primer cuadro; la pantalla pregunta cada 4 s y la tarea sobrevive a recargar (`datos['edicion_tarea']`).
- **«Esto es lo que pasará»** (pestaña Armar) antes de armar. «Usar en un post» (`edicion_usar`) arma otro borrador de tipo video con la
  versión; «Solo descargar» saca de ahí los 4 formatos.
- Fuera de este lote: las transiciones no se ven en la vista previa; el video armado es siempre 9:16 (los otros formatos salen por
  «Solo descargar»); sin recorte de encuadre dentro de la escena (se rellena con `increase` + `crop`).
- **Miniatura en Mis posts**: antes de armar, el borrador usa de miniatura el cuadro de la primera escena (la imagen subida o el JPG
  que se sacó del clip al subirlo; `_portada_edicion`, anotado en `datos['edicion_miniatura']`) y cambia si cambia la primera
  escena. Al armar, la miniatura pasa al primer cuadro de la versión nueva y `elegido` apunta a ella, así la tarjeta abre el video
  en Fancybox y muestra «Editar video».
- Pruebas: `whatsapp/test_edicion_video.py` (clips diminutos con lavfi; el modelo de voz va simulado).

## Editar video v2: línea de tiempo real (15-dic-2026)

Línea de tiempo con cuadros, textos libres y audio propio o con IA. Todo vive en el JSON de la edición
(`datos['edicion']`): sin campos ni migraciones y las ediciones guardadas antes se abren igual (todo lo nuevo es opcional).

- **JS partido por tema** (todos en `static/js/whatsapp/`, comparten `window.CIEditar`, que arma `crear_ia_editar.js`): el núcleo
  (estado, escenas, subida, guardado, deshacer y rehacer, reproducción, armado y versiones), `crear_ia_editar_linea.js` (regla,
  pistas, cabezal, zoom, arrastre, recorte y corte), `crear_ia_editar_previa.js` (textos y subtítulos sobre la vista previa y sus
  listas) y `crear_ia_editar_audio.js` (pistas de audio y su reproducción en la vista previa). Los módulos se hablan con eventos
  (`estructura`, `ligero`, `tiempo`, `seleccion`, `reproducir`, `pausa`). CSS: `crear_ia_editar.css` y `crear_ia_editar_linea.css`.
- **Línea de tiempo**: regla con marcas, cabezal arrastrable ligado a la vista previa, pistas Video, Textos, Subtítulos y una por
  audio; cada bloque mide lo que dura. Zoom (control, botones y Ctrl + rueda), arrastrar para mover (la escena se reordena; textos,
  subtítulos y audios se desplazan con imán a bordes y cabezal), arrastrar los bordes para recortar, **Cortar** en el cabezal (tecla
  S: parte la escena, o el texto, subtítulo o audio elegido), Supr quita lo elegido y Ctrl+Z / Ctrl+Y deshacen y rehacen (hasta 60
  pasos, en el navegador). Eventos de puntero (ratón y toque); flechas, Alt + flechas y Enter siguen como alternativa por teclado.
- **Textos libres**: `x` e `y` (centro, en %) y `tam` (% del alto) por texto; si faltan, valen `arriba`, `centro` y `abajo` de siempre.
  El servidor acota `x` a 8–92 %, `y` a la zona segura y `tam` a 1,5–8 %, y ffmpeg vuelve a acotar el cuadro entero dentro de la zona
  segura (`min(max(...))` en `drawtext`). En la vista previa se arrastran, se cambian de tamaño desde la esquina y con doble clic se escriben.
  Un texto nuevo empieza en el cabezal o, si ya hay otro igual, al final del último, y no cae encima de otro.
- **Velocidad y volumen por clip**: 0,5x, 1x, 1,5x y 2x (`setpts` y `atempo`) y volumen de 0 a 200 %; la duración de la escena y los
  subtítulos automáticos cuentan la velocidad.
- **Pistas de audio** (`edicion['audios']`, hasta 8): cada una con `fuente` (audio subido, en la carpeta de la persona) o `token` (música
  de Crear con IA), `tipo`, `inicio`, tramo `entrada`/`salida`, `volumen` (0–2), `fade_in`, `fade_out` y `repetir` (bucle hasta el
  final; por defecto solo la música). El armado las mezcla con el audio de los clips con `adelay`, `volume`, `afade` y `amix`
  (`normalize=0`, la duración la manda el video). `edicion['musica']` queda por compatibilidad y se convierte en una pista al abrir.
- **Subir mi audio**: MP3, WAV o M4A de hasta 30 MB y 10 min, con la declaración de derechos, validado con ffprobe (un solo flujo de
  audio de un códec normal, se tolera la carátula) y guardado con nombre propio; el nombre original solo se muestra (saneado).
- **Música con IA**: la misma acción `musica_ia` de siempre (`musica_crear_ia.generar`, Lyria con la clave de Magnific): «Esto es lo
  que pasará», consumo con el modelo real y costo solo para el superusuario. Entra como pista en bucle con volumen bajo.
- **Cuadros reales** (`edicion_cuadros`, `edicion_video.tira_de_cuadros`): cada clip tiene una tira de hasta 24 cuadros (uno cada ~1,5 s, un
  solo JPEG de 120 px de alto, `<fuente>_t<n>_<ancho>.jpg` junto al clip, se hace una vez) sacada con ffmpeg `-ss` por cuadro (`nice`,
  15 s por cuadro y 45 s en total; se pide al subir y al abrir, así que no frena la pantalla). La línea de tiempo la pinta dentro de
  cada bloque, recortada al tramo que se usa, para elegir el cuadro exacto al arrastrar los bordes.
- **Congelar cuadro** (`edicion_congelar`, `congelar_cuadro`): el cuadro del cabezal sale a tamaño completo, pasa por la misma
  validación de imágenes y queda como una escena de 2 s entre las dos mitades del clip. **Quitar este tramo**: quitar una escena
  entre dos cortes cierra el hueco (la línea de tiempo es continua).
- **Efecto de sonido con IA** (`efecto_ia`, `musica_crear_ia.generar_efecto`): Sound Effects de Magnific con la misma clave que la
  música. API leída en la doc oficial el 2026-12-15: https://docs.magnific.com/api-reference/sound-effects/post-sound-effects.md
  (`POST /v1/ai/sound-effects`: `text` hasta 2500 caracteres, `duration_seconds` de 0,5 a 22, `loop`, `prompt_influence` de 0 a 1,
  `webhook_url`; consulta `GET /v1/ai/sound-effects/{task-id}` con `generated[]`). El precio no se publica (tampoco en
  `docs.magnific.com/pricing`): estimación de 0,01 USD por segundo, «por confirmar» y editable en Modelos y precios. «Esto es lo que
  pasará», consumo con el modelo real (`magnific-sound-effects`, unidad segundo), tope de 20 por persona al día, costo solo al
  superusuario. Como la música, se pide en la misma petición (no hay tarea que sobreviva a recargar a mitad de la espera).
- **Voz en off con IA** (`voz_ia`, `guion_ia`, `musica_crear_ia.generar_voz` y `guion_con_ia`): Voiceover de Magnific con ElevenLabs y la misma
  clave que la música. API leída el 2026-12-15: https://docs.magnific.com/api-reference/voiceover/overview.md y `.../generate.md`
  (`POST /v1/ai/voiceover`: `text` de 1 a 40000 caracteres, `voice_id` de ElevenLabs, `speed` de 0,7 a 1,2, `stability`,
  `similarity_boost`; consulta `GET /v1/ai/voiceover/{task-id}`). Se cobra por bloque de 10 caracteres y el precio no se publica:
  estimación de 0,003 USD por bloque, «por confirmar» y editable (modelo `magnific-elevenlabs-voiceover`, el consumo guarda los
  bloques como unidades). Voces en `musica_crear_ia.VOCES`: mujer = Sarah `EXAVITQu4vr4xnSDxMaL` y hombre = Adam
  `pNInz6obpgDQGcFmaJgB`, ambas «premade» en la lista pública de ElevenLabs (`GET https://api.elevenlabs.io/v1/voices`, sin clave,
  leída el 2026-12-15; Rachel, el ejemplo de la doc de Magnific, ya no sale en esa lista). Tope de 1.500 caracteres por pista y 20 voces
  por persona al día. «Pedir guion a la IA» usa el Redactor de la marca (clave de textos) y no gasta voz. «Esto es lo que pasará»
  muestra los caracteres y los bloques.
- **Arreglos de pantalla**: ya no hay desborde horizontal (1440 y 390 px), el panel derecho ya no recorta la transición «Zoom» y el
  control «Termina en» muestra su botón con clips largos.
- Pruebas: `whatsapp/test_edicion_video.py` (velocidad, volumen, textos libres, pistas de audio, subida de audio y mezcla en el armado).

## Cambio en el video con videos de referencia (16-dic-2026)

Seedance 2.5 Pro con `reference_videos`: **«Cambiar este video con IA»** y **«Copiar el movimiento de un video»**. Archivos:
`whatsapp/video_referencia.py` (todo lo nuevo), `agents_ai/providers/magnific.cuerpo_seedance` (`videos=`) y
`agents_ai/generacion_video.crear_tarea_referencias(videos=)`. Sin campos ni migraciones; el clip pasa por el camino de siempre
(`cambio_video_ia`: tarea en el estado compartido con su borrador, cron `sondear_generaciones_ia.py`, aviso, consumo con el modelo real).

**API leída en la doc oficial el 2026-12-16**: https://docs.magnific.com/api-reference/video/seedance-2-5-pro/overview.md. `reference_videos`:
hasta 10, cada uno por URL https pública o `file_id` de subida (`upl_vid_…`, sin endpoint documentado: se usa la URL); MP4 o MOV, de 2 a
30 s cada uno y 30 s en total, 24 a 60 fps, hasta 200 MB, de 409.600 a 8.295.044 píxeles y relación de aspecto de 0,4 a 2,5 (se
validan antes y un 400 no se cobra). Se citan en el prompt como `@Video1`…, se combinan con `reference_images` y con `camera_motion`
o `camera_fixed`, y no con `image`/`image_end`. «Imitan el movimiento, la acción o el estilo»: es una generación nueva, no una edición
cuadro a cuadro, y no hay forma de elegir si copia movimiento o estilo (se dirige con el prompt). Sin semilla. **Cobro**: la duración
del clip MÁS la de las referencias (redondeada, tope 30 s), a la tarifa de «reference-to-video», más barata por segundo; el precio no
se publica (ni en `docs.magnific.com/pricing`): sigue la estimación de Seedance (0,10 USD por segundo), «por confirmar» y editable, y
el consumo guarda esos segundos cobrados (`duracion_cobro`), así que la estimación puede quedar por encima de lo real.

- **Preparación**: el video de partida se valida con ffprobe (`edicion_video.sondear_clip`) y se recorta (desde un segundo y hasta 5, 10
  o 15 s) y normaliza con ffmpeg (`nice`): unos 720p de área, relación acotada a 0,45–2,2 con recorte, 30 fps, sin audio, h264. Queda
  en `media/video_ref_tmp/<32 hex>/ref.mp4`, con URL pública no enumerable (`BASE_URL_PRODUCCION`, https); se borra al cerrar la tarea
  y, si quedó huérfano, lo borra el cron a las 3 h (`limpiar_temporales`). Sin dirección pública, «Cambiar» sigue por el camino viejo y
  «Copiar» avisa.
- **Cambiar este video con IA**: `cambio_video_ia.pedir` (acción `ia_video`) con una clave de video de Magnific ya no saca un cuadro
  para Kling o MiniMax: usa Seedance con el video como `@Video1` («conserva el movimiento, la acción y la cámara; aplica este cambio») y,
  si se mandan, de 1 a 4 fotos del producto (`fotos`, `productos`). Clip de 4 a 15 s (la duración de la referencia), proporción
  de la del video. Con otra clave, o sin URL pública, sigue el camino viejo de respaldo.
- **Copiar el movimiento o el estilo**: acción `video_producto` con `modo` (`movimiento` o `estilo`), `referencia` (un video de la carpeta de
  Editar video: se sube con `edicion_subir`), `desde` y `ref_segundos`; exige de 1 a 4 fotos del producto, la cámara la decide el video
  y copia solo el movimiento o el estilo, no a las personas, textos ni logos.
- Pruebas: `whatsapp/test_video_referencia.py` (ffmpeg real sobre clips diminutos; Magnific simulado).

## Efectos con IA en Editar video (16-dic-2026)

Botón «Efecto con IA» sobre una escena (clip) o sobre una versión ya armada, con VFX de Magnific. Archivos: `whatsapp/efecto_video_ia.py`
(todo lo nuevo), `agents_ai/providers/magnific.cuerpo_vfx` y `agents_ai/generacion_video.crear_tarea_vfx`. Sin campos ni migraciones.

**API leída en la doc oficial el 2026-12-16**: https://docs.magnific.com/api-reference/video/vfx/overview.md y `.../vfx/apply-effects.md`
(la v2 de la misma herramienta, https://docs.magnific.com/api-reference/v2/video-tools/vfx.md, dice «hasta 20 segundos y 200 MB»). `POST
/v1/ai/video/vfx` con `video` (URL https pública), `filter_type` de 1 a 8 y `fps` de 1 a 60 (24 por defecto; se manda 30), más
`bloom_filter_contrast` y los parámetros de desenfoque de movimiento (no se usan); consulta `GET /v1/ai/video/vfx/{task-id}` (CREATED,
IN_PROGRESS, COMPLETED con `generated[]`, FAILED). Los 8 efectos reales y su nombre en pantalla: 1 grano de película, 2 desenfoque de
movimiento, 3 ojo de pez, 4 cinta VHS, 5 cámara temblorosa, 6 pantalla antigua (VGA), 7 brillo suave (bloom) y 8 destellos de cine (lente
anamórfica); la persona nunca ve el nombre técnico. Precio publicado: **0,017 USD por segundo** (marcado como confirmado; editable en
Modelos y precios, con el enlace a `docs.magnific.com/pricing`). La doc no dice si conserva el audio ni da resolución de salida: el audio
original del tramo se vuelve a mezclar con ffmpeg (`comando_audio`, `-map 1:a:0?`).

- **Escena**: se recorta el tramo usado (`entrada`–`salida`, de 1 a 20 s) y se normaliza con `video_referencia.preparar` (~720p, 30 fps, sin audio,
  `timeout`, `nice` y `-threads 2`; URL pública no enumerable en `media/video_ref_tmp/`, borrada al cerrar y por el cron a las 3 h). El resultado
  entra a la carpeta de Editar video como un **clip nuevo** (`edicion_video.guardar_subida`) y la pantalla lo pone como fuente de la escena con
  `entrada` 0 y `salida` la duración, conservando velocidad y volumen; el original no se borra y Ctrl+Z vuelve a él.
- **Todo el video** (pestaña Armar, hasta 90 s como la edición): el MP4 de la última versión se parte en tramos de hasta 20 s
  (`partir`: límites en segundos enteros, en el corte de escena más lejano que caiga entre la mitad y el final del tramo si coincide con la
  edición del borrador, y ninguno de menos de 2 s); se pide cada tramo con la misma preparación (recorte y URL temporal), **como máximo 2 a la vez**
  (`PARALELO`; los pendientes los pide `avanzar`); al terminar todos se unen con ffmpeg (concat sin recodificar el video, con recodificación de
  respaldo; `timeout`, `nice` y `-threads 2`) y se vuelve a poner el audio del armado, y el resultado es una versión nueva del borrador
  (`unir_edicion`). Si un tramo falla, la tarea falla entera con su aviso, no se piden más tramos y quedan anotados los consumos de los tramos que
  sí salieron (cada uno con sus segundos, a medida que termina). Un video troceado cuenta como 1 efecto del día, pero se cobran todos sus
  segundos; «Esto es lo que pasará» dice los segundos totales y en cuántas partes se hace. Los resultados parciales viven en
  `media/video_fx_tmp/<tarea>/` y se borran al cerrar y, si quedaron huérfanos, por el cron a las 3 h (`limpiar_partes`). Una escena de más de
  20 s solo pide recortarla.
- **Tarea**: estado compartido (`LLAVE_PENDIENTES`), anotada en `datos['efecto_tarea']` del borrador; `avanzar` lo comparten la pregunta del
  navegador (`efecto_video_estado`, `consumir=1` la quita del borrador al aplicarla) y el cron `sondear_generaciones_ia.py`, que avisa si la persona
  no mira. Consumo una vez con el modelo real (`magnific-vfx`, unidad segundo, acción `generar_efecto_video`), un efecto en curso por persona y 20
  por día. «Esto es lo que pasará» dice los segundos que se cobran; el costo en dinero solo lo ve el superusuario. Con otra clave de video o sin
  dirección pública el botón sale deshabilitado con su aviso.
- Pruebas: `whatsapp/test_efecto_video_ia.py` (clips diminutos con ffmpeg real; Magnific simulado).

## Video con tu producto (16-dic-2026)

Seedance 2.5 Pro de Magnific con las fotos del producto como imágenes de referencia y la cámara elegida con botones. Archivos:
`whatsapp/video_producto.py` (pedido y contexto), `agents_ai/generacion_video.crear_tarea_referencias` y
`agents_ai/providers/magnific.cuerpo_seedance` (motor), pantalla `_crear_ia_producto_video.html` con `crear_ia_producto_video.js`
y `.css`. La acción es `video_producto` y el estado se pregunta con `ia_video_estado`: el clip pasa por `cambio_video_ia`
(tarea en el estado compartido con su borrador y destino, cron `sondear_generaciones_ia.py`, aviso en la campana, consumo al
terminar, resultado en el borrador como video con «Editar video» disponible). Con una clave de video que no es de Magnific el bloque sale
deshabilitado con su aviso y Kling o MiniMax siguen como antes.

**API verificada en la doc oficial (leída el 2026-12-16)**: https://docs.magnific.com/api-reference/video/seedance-2-5-pro/overview.md
y `.../generate-720p.md`. Creación `POST /v1/ai/video/seedance-2-5-pro-{480p|720p|1080p}` (la resolución es el endpoint; aquí siempre
720p) y consulta `GET /v1/ai/video/seedance-2-5-pro-{res}/{task-id}` (estados CREATED, IN_PROGRESS, COMPLETED con `generated`, FAILED; la
URL del video vale 30 minutos). `duration` es un entero de 4 a 30 s. `aspect_ratio` admite siete valores (la pantalla usa
`social_story_9_16`, `traditional_3_4` para el 4:5, `square_1_1` y `widescreen_16_9`; se ignora si se manda `image`).
`reference_images`: hasta 30, URL pública o base64, sin tamaño publicado (aquí hasta 4, JPEG de hasta 1440 px y 10 MB); no se puede
combinar con `image`/`image_end`; en el prompt se citan como `@Image1`… `camera_motion` tiene más de 50 presets y `camera_fixed` es
un booleano; `sound_effects` (por defecto **true**: audio nativo) y `no_music`. **No hay semilla** (dos pedidos iguales dan videos
distintos) y **el precio no se publica** (ni en `docs.magnific.com/pricing`): se estima en 0,10 USD por segundo, «por confirmar» y
editable en Modelos y precios.

- **Cámara en palabras simples** (`video_producto.CAMARAS`; los nombres técnicos nunca se muestran): Fija (`camera_fixed`),
  Acercarse (`pushIn`), Alejarse (`pullOut`), Girar alrededor (`orbitRight`), Paneo a la izquierda (`panLeft`), Paneo a la derecha
  (`panRight`), Subir (`craneUp`), Seguir al producto (`headTracking`) y Cámara en mano (`handheld`). Además, una frase en el prompt.
- **Controles**: fotos de Material de la empresa, de las vistas de Ángulos del borrador («Hacer un video con estas vistas») o subidas;
  duración de 5, 10 o 15 s; proporción según la red; «Con sonido» apagado por defecto (ambiente y efectos, sin música: la
  música se agrega en «Editar video»); una descripción opcional de la escena.
- **Dónde**: origen «Video con tu producto» del tipo Video (destino `generar_video`) y panel «Generar con IA» del Reel (destino `reel`).
- **«Esto es lo que pasará»** antes de gastar; el costo solo sale al superusuario y solo si hay precio. Consumo con el modelo real
  (`magnific-seedance-2-5-pro`, unidad segundo, `cambio_video_ia.modelo_clave` conserva el de la clave).
- Pruebas: `whatsapp/test_video_producto.py` y `test_video_producto_pantalla.py` (Magnific simulado).

## «Nueva pieza»: cómo sale en cada red, «Proponer con IA» y texto por red (2026-12-15)

Pedido del dueño: ver bien qué tipo se guarda al elegir las redes, que la IA proponga título y descripción en lugar de
solo escribirlos a mano y ordenar el paso «Contenido». Sin campos nuevos ni migraciones. Pruebas:
`whatsapp/test_planificador_nueva_pieza.py` (IA simulada).

- **Paso 2 «Dónde», «Así sale en cada red»** (`whatsapp/planificador_redes.py`): por cada cuenta marcada y según el tipo
  del paso 1, cómo la muestra la red (Instagram: «Post en el feed», «Carrusel en el feed», «Historia», «Reel»;
  Facebook: «Publicación», «Carrusel de fotos», «Historia», «Reel»; TikTok: «Publicación de una foto», «Carrusel de
  fotos», «Video»; LinkedIn: «Publicación», «Video»; YouTube: «Video», con la nota de cuándo YouTube lo trata como
  Short), con medida y límites. No hay reglas nuevas: `como_sale(red, tipo)` junta las fichas técnicas de Instagram y
  Facebook (`fichas_tecnicas.ficha`), `limites_ig`, `LIMITE_TEXTO`, `LIMITE_TEXTO_LINKEDIN`, los videos de TikTok,
  LinkedIn y YouTube, `SEGUNDOS_REEL_RED` y `tiktok.api_contenido` (`LARGO_TITULO` en video, `LARGO_DESCRIPCION_FOTO`
  en fotos). Lo que el código no tiene (la medida de una foto en TikTok o LinkedIn) no se muestra. `formas_de(red)`
  trae todas las formas de la red (`opciones_cuentas[].formas`); el JS muestra la del tipo elegido
  (`.pl-como-fila`) y el contador de caracteres usa el límite más estricto de las filas visibles.
  `limites_texto(redes, tipo)` es la misma cuenta para la IA.
- **«Proponer con IA» en piezas nuevas** (paso 3, solo sin `pieza_form`; al editar sigue «Editar con IA»):
  POST `action=ia_texto` (`idea`, `titulo`, `texto`, `tipo`, `redes`, `adaptar`) a `whatsapp/planificador_ia_texto.py`.
  Mismos permisos y tope por hora que «Editar con IA» (`crear_con_ia._marca_y_permiso`, dueño o supervisor, equipo
  publicado) y el motor de equipos de marca (`motor.pedir` con el Redactor, clave de uso general; registra el consumo
  con el modelo real y respeta el tope del mes). Sin idea usa el título; sin las dos pide la idea sin llamar a la IA.
  Devuelve `titulo`, `texto` (con los hashtags al final), `hashtags`, `textos_red`, `caracteres` y `max_hashtags`; el
  texto se recorta en palabra completa al límite de la red más restrictiva y se quitan los hashtags que sobran
  (Instagram: 2.200 y 30). Nunca devuelve modelo, tokens ni costo (eso lo ve solo el superusuario en el consumo de
  IA). Es un borrador: aparece con «Esto es lo que pasará» y Antes / Propuesta, y nada llega a los campos hasta
  «Usar esta propuesta». Sin IA conectada o sin permiso, el botón sale deshabilitado con el aviso exacto
  (`ia_texto_aviso`). Esto reabre, solo para el texto, lo que el lote 5 había quitado del modal.
- **«Adaptar el texto a cada red»** (casilla en «Opcional» del paso 3): una pestaña por red elegida con su texto; una
  pestaña sin cambios sale con el texto general (y lo sigue mientras no se edite). «Proponer versiones con IA» pide
  una versión por red (más profesional en LinkedIn, más breve en TikTok...) que llega como propuesta, no escrita. Se
  guarda en `opciones_red['texto_red']` (`{red: texto}`, el mismo JSON que ya usa «Generar con IA»; entra en la
  huella de aprobación) con `PiezaForm.textos_red`: solo si el formulario envía `texto_por_red_envia` (sin ese campo, el
  formulario de antes y «Generar con IA» no tocan lo guardado), solo de redes elegidas, sin los iguales al texto
  general, validados con `validar_texto_red` y el límite de su red. La publicación real ya lee
  `texto_base_destino` / `planificador_publicar.texto_para`, así que cada destino sale con el texto de su red; sin
  texto por red todo sale como antes. Al editar, `datos_iniciales` trae esos textos a las pestañas.
- **Orden del paso 3**: Proponer con IA → título y texto → imagen, carrusel o video → «Opcional» (enlace y texto por red)
  → opciones de TikTok y YouTube al final. Los resúmenes de la barra de pasos dicen lo elegido (redes, título y
  caracteres). Estilos en `static/css/whatsapp/planificador_pieza.css`.

## Editar video: Audio por pestañas y ventanas de carga (16-dic-2026)

Solo pantalla (`_crear_ia_editar.html`, `crear_ia_editar.js` v2.3, `crear_ia_editar_audio.js` v1.3, `crear_ia_editar_efectos.js` v1.1,
`crear_ia_editar.css` v2.3); las acciones del servidor no cambian.

- **Audio con subpestañas** (`data-ed-sub` / `data-ed-subpanel`): **Tus pistas** (con el número de pistas, «Mantener el sonido
  original de los clips» y la lista; vacía, ofrece un botón a cada opción), **Música IA**, **Voz IA**, **Sonido IA** y **Subir**.
  Cada opción abre con tres pasos numerados (`ed-pasos`) y su «Esto es lo que pasará» antes del botón. Al terminar de crear o subir
  un audio la pantalla vuelve a **Tus pistas**, y elegir una pista en la línea de tiempo también la abre. La voz tiene su propio campo
  «Cuenta el tema» para «Escribir guion con IA» (ya no usa `window.prompt`). El botón del efecto de sonido dice «Crear sonido con IA».
- **Ventana de carga** (`CIEditar.carga(tarjeta, opciones)`): capa sobre la tarjeta (`data-ed-tarjeta-lado` o `data-ed-tarjeta-linea`)
  con ícono, título, detalle, barra y segundos. Con `real: true` la barra es el avance real de la subida (`pedir(datos, alSubir)` usa
  `XMLHttpRequest` con `upload.onprogress`; un 413 dice «El archivo es demasiado grande»); al llegar al 100 % pasa a «Preparando…» con
  avance estimado. Sin `real`, la barra estima `1 − e^(−t/estimado)` hasta el 95 %. Se usa al subir clips o imágenes («2 de 3»), al
  subir un audio, al crear música, voz, sonido o guion y al congelar un cuadro.
- **Trabajos en cola** (armar, subtítulos automáticos y efectos con IA): `CIEditar.progreso(selector, mensaje, segundos, estimado,
  fracción)` pinta en la línea de estado un indicador, el texto y una barra (por partes listas en los efectos de todo el video), sin
  bloquear la pantalla. `CIEditar.trabajando(pestaña, sí/no)` pone un punto que late en la pestaña que tiene algo en marcha (Armar,
  Subtítulos, Escena o Audio). La línea de «Armando tu video» quedó justo debajo del botón Armar video.
- Movimiento reducido: sin latido ni transición de la barra.

## «Ajusta tu video»: sección Sonido (17-dic-2026)

En el editor del arte de un video (Crear post) hay una sección **Sonido** debajo de «El texto se ve». Al entrar al editor,
el bloque de Música del paso 1 (`[data-cm="ci"]`, No/Sí, subir o crear con IA) se mueve a `[data-ci-sonido-arte]` y al
volver al paso 1 regresa a `[data-ci-sonido-origen]` (`crear_con_ia.js`, `moverSonido`): es el mismo bloque, así que lo
elegido se mantiene, se mezcla al enviar como antes y el video con IA lo sigue usando. Debajo, «Voz en off y efectos de
sonido» abre una copia del video en Editar video (`data-ci-editar-video` con el borrador, acción `edicion_abrir`); se
habilita cuando el borrador ya existe (`botonSonido`). Este post no cambia. `crear_con_ia.js` v3.4, `crear_con_ia.css` v2.5.

## Copia de respaldo y guardado al salir en Generar con IA (18-dic-2026)

Para no perder trabajo al recargar, cerrar la pestaña o si el servidor no responde, `static/js/whatsapp/crear_ia_respaldo.js`
(`window.CIRespaldo`, se carga antes que `crear_con_ia.js`) da a las tres pantallas que se autoguardan, Crear post
(`crear_con_ia.js`, `ci`), Carrusel y Reel (`crear_con_ia_tipos.js`, `ct`) y Editar video (`crear_ia_editar.js`, `editar`):

- **Copia local:** cada guardado anota en `localStorage` (`ci_respaldo`) la petición exacta (`guardar_borrador` o
  `edicion_guardar`) con un sello (`sello()`, milisegundos) y la persona (`data-ci-usuario`, el pk). Si el servidor
  responde bien, `confirmar` la borra; si falla (caída, 502, sin red) queda. Máximo 6 copias y 7 días.
- **Guardar al salir:** en `pagehide` y `visibilitychange` (oculta), si hay cambios esperando el autoguardado de 1,5 s
  o el último falló, se envían ya con `fetch` `keepalive`. Un post que todavía no tiene borrador solo deja la copia
  local (así no se crean borradores duplicados).
- **Recuperar:** al abrir la pantalla, las copias de esa persona pasan a `ci_respaldo_ofertas` y se muestra el aviso
  «Tienes cambios que quizá no se guardaron» (`[data-ci-respaldo]`, hasta 3) con **Recuperar** (reenvía la petición y
  abre `?borrador=<id>`; si el borrador ya no existe, se guarda como nuevo) y **Descartar**. No se ofrece si el
  borrador abierto ya tiene lo mismo o algo más nuevo: `guardar_borrador` guarda `sello_local` en `datos` y se compara;
  en Editar video se compara la edición restaurada (`CIRespaldo.verificar`). Mientras recupera, las pantallas no
  autoguardan (`ocupado()`), así nada pisa lo recuperado. Eliminar un borrador borra sus copias (`olvidar`).
- Las copias viven solo en ese navegador; no se guardan imágenes, solo los tokens que el borrador ya conoce.
  `crear_con_ia.js` v3.5, `crear_con_ia_tipos.js` v2.1, `crear_ia_editar.js` v2.4, `crear_con_ia.css` v2.6.
  Prueba: `whatsapp.test_borradores_crear_ia` (el sello vuelve al reabrir, la pantalla trae el respaldo antes que las
  demás).

## La marca se pide en una sola puerta (22-dic-2026)

Crear con IA, borradores, consumos, ángulos, el cierre del reel, los clips y la lectura de pauta ya no buscan la marca
por su lado: la piden a `crm/marcas.py` (`marca_activa`, `marca_de_cliente`, `marca_de_cuenta`). Mismo resultado que
antes; es el lote 0 de «varias marcas por cliente». Detalle en `.ai/docs/equipos_marca.md` § Una sola puerta.

Desde el lote 2 (22-dic-2026) la identidad que usan Crear con IA, el compositor y el cierre del reel sale de la marca
por defecto (`crm.Marca`), no del perfil: `resumen_marca` y `planificador._marca_de` la piden a `crm/marcas.py`.

## Generar con IA con varias marcas (lote 4 de marcas, 22-dic-2026)

- **¿Para qué marca?**: con más de una marca, la tarjeta de la marca trae un selector; al cambiarlo la pantalla se
  recarga con `?marca=N` (conserva `?borrador=`). La vista lleva `@marcas.con_marca_de_la_peticion`
  (`crm/marcas.py`): fija la marca de `?marca=` (o la del borrador o la pieza que se reabre) y el idioma para toda la
  petición, así textos, imágenes, colores, logo, letra, productos y tono salen de esa marca sin parámetros nuevos.
  `data-ci-url` lleva `?marca=N`, por eso todos los pedidos de la pantalla (y la copia de respaldo) viajan con ella.
- **Idioma**: selector (Español, English, Português, Français, Italiano, Deutsch; arranca en el de la voz de la marca).
  `static/js/whatsapp/crear_ia_marca.js` lo suma a `data-ci-url` como `?idioma=`; `datos_de_marca` lo usa en vez del de
  la voz (`marcas.idioma_elegido`).
- **Usar de mi marca** (Ajusta tu arte): productos y servicios de la marca (título y precio; primero los suyos, después
  los compartidos), slogan del manual (subtítulo) y llamada a la acción (botón), de `marcas.textos_de_la_marca`.
- **Elige tus redes**: las cuentas de otra marca dicen «· de X» y no se marcan solas en un post nuevo; si se marca una,
  aviso «Ojo: también publicas en cuentas de…» (`funciones_crear_ia._otra_marca`).
- El borrador guarda la marca en cada guardado (`funciones_borradores_ia.guardar`) y la pieza al enviarse
  (`marcas.marcar_pieza`); al reabrirlos vuelve esa marca.
- Pendiente: los trabajos en segundo plano que siguen sin la pantalla (ángulos, video en cola) usan la marca por defecto.

## Mis posts con marca, búsqueda y filtro por marca (23-dic-2026)

- Cada tarjeta lleva abajo el logo y el nombre de la marca con que se generó (`marca` de `BorradorCrearIA` y
  `PublicacionProgramada`; lo que no guardó marca muestra la marca por defecto).
- Arriba, «Buscar por nombre» (`?q=`, en el título) y, con más de una marca, el selector «Marca» (`?marca_posts=`;
  `marcas.filtrar_por_marca`: lo que no tiene marca cuenta como de la marca por defecto). Los dos se suman a las
  píldoras de estado, cuyos números cuentan solo lo filtrado, y a la paginación; «Quitar filtros» los limpia.
- `vista_mis_posts(..., marca_id, buscar)`, `funciones_borradores_ia.cuantos/lista(..., marca, buscar)` y
  `_piezas_ia(..., marca, buscar)`. crear_con_ia.css v2.8. Pruebas: `crm/test_marcas.py` (`MisPostsMarcaTest`).

## Sombra y transparencia en Ajusta tu arte (23-dic-2026)

- Menú de cada texto (título, subtítulo, precio): «Sombra» (`SOMBRAS`: automática, suave, fuerte, sin sombra; la
  automática es la de siempre) y «Transparencia del fondo» (`opacidad` 20–100 %, multiplica el alfa de la placa y del
  globo del precio). `libre_limpio` las valida; `sombra_texto(..., fuerza)`, `color_de_placa(..., opacidad)`.
- «Transparencia de la franja» (`diseno['franja_opacidad']`, 30–100 %, `diseno_limpio`): por debajo de 100 la foto va a
  sangre y la franja se pinta encima con alfa.
- crear_ia_editor.js v1.3, crear_con_ia.js v3.8. El editor del carrusel todavía no las tiene. Pruebas:
  `whatsapp/test_arte_sombra.py`.
