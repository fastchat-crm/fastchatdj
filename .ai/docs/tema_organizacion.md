# Colores de la app: plataforma y organización (primario y secundario)

## 0. Paleta base de PostIA (2026-12-10, vigente)

Pedido del dueño: «la paleta de colores de PostIA me agrada más; el blanco y negro que tenemos es medio muerto»,
con «Base de toda la app ya». Desde ese día **la interfaz usa siempre una sola paleta** y los colores de cada
organización ya no la cambian: son los de su marca y solo pintan sus publicaciones (arte de Crear con IA y del
Planificador, `crm/equipos_marca_identidad.colores_de`). Esto reemplaza lo que dicen §2 y §8 sobre la
organización.

| Uso | Color | Dónde |
| --- | --- | --- |
| Fondo de página | `#f3f5f7` | `--k-lienzo`, `--bs-body-bg` |
| Tarjetas | `#ffffff`, borde `#e5e7eb` | `--k-superficie`, `--k-borde` |
| Panel interior | `#e9edf2` | `--k-panel` |
| Botón principal, enlaces, casillas, `.text-primary`, `.bg-primary`, `--bs-primary` | `#2e55e4` (hover `#2546c4`, activo `#1f3aa6`), texto blanco 5,94:1 | `--k-azul*`, `--fc-btn-primario*` |
| Suave azul (menú activo, alertas info) | `#eaf0fe` | `--k-azul-suave` |
| Pestaña, píldora o chip activo, paginación activa, títulos | `#15161a` (texto blanco encima) | `--k-navy` (el nombre quedó por compatibilidad: ya no es azul marino), `--fc-chip-activo` |
| Opción elegida, foco de botones | borde `#2e55e4` | `--fc-elegido-borde` |
| Texto | `#111827`; secundario `#6b7280` | `--k-texto`, `--k-texto-suave` |
| Estado ok, «conectado» | fondo `#e7f4ec`, texto `#1e7b45` | `--k-verde-suave`, `--k-verde-texto` |

- **Dónde vive:** `static/css/core/tema_kuntur.css?v1.1` (variables de Bootstrap y de la plantilla Rizz, sin tocar el
  vendor) y los valores por defecto de `static/css/core/componentes.css?v1.5`. `--k-turquesa*` ahora apuntan al azul
  (los usan 13 hojas de pantallas como acento). `.k-btn-crear` («Crear publicación») es el azul principal; antes era
  verde.
- **Pestañas:** `.nav-tabs` activa con texto `#15161a` y subrayado azul (como la barra de PostIA); `.nav-pills`,
  `.btn-check:checked + .btn` y `.pl-pildora-activa` en negro con texto blanco.
- **Marca (22-dic-2026):** los colores de la marca viven en `crm.Marca.colores` (misma forma); `PerfilNegocioIA.tema`
  queda como copia de la marca por defecto (`crm/marcas.py`, `.ai/docs/equipos_marca.md` § lote 2).
- **Organización:** `tema_resolucion.colores_efectivos` ya no mira la organización. `PerfilNegocioIA.tema` sigue
  guardando el principal y el secundario de la marca (Mi marca y la bienvenida, `guardar_colores_marca`), pero no
  genera hoja. Se quitó la pestaña «Colores de la app» de Mi marca y sus acciones (`guardar_tema`,
  `restablecer_tema`, `derivar_tema`). Los datos no se borraron (en producción ningún perfil tenía colores propios
  el 2026-12-10). `crm/templates/crm/perfil/tema.html`, `static/css/crm/tema_organizacion.css` y
  `static/js/crm/tema_organizacion.js` ya no se usan: se borran después del reinicio que publique este cambio (los
  procesos vivos tienen la plantilla vieja en caché, ver el incidente del 2026-12-10 en memoria).
- **Chat (arreglo del 2026-12-10, `tema_kuntur.css?v1.5`):** `chat_marca.css` trae por defecto
  `--chat-sobre-primario: #1f2937` y `--chat-acento-texto: #007b99`, pensados para el cian `#00cdff` del vendor. Hasta
  este cambio la hoja de la organización «Código Base» (`PerfilNegocioIA.tema` = `#013580` / `#3bb4ef`) los pisaba con
  blanco; al dejar de cargarse, el chat quedó con texto e íconos gris oscuro sobre el azul `#2e55e4` (botón Enviar,
  ícono de la bandeja, contadores sin leer, aviso de mensaje nuevo, `btn-success` del chat, 2,47:1; ahora blanco, 5,94:1). Toda hoja que cambie
  `--bs-primary` debe dar también esas dos variables: `tema_kuntur.css` define `--chat-sobre-primario: #ffffff` y
  `--chat-acento-texto: var(--k-azul-hover)` en su `:root`; una hoja de plataforma, si existe, las vuelve a pisar.
- **Plataforma:** Configuración del sitio → Colores sigue siendo un ajuste explícito del superusuario. Sin fila
  `colores_plataforma` (así está producción) no se carga hoja y se ve esta paleta. Si un superusuario elige otros
  colores, su hoja se carga después de `tema_kuntur.css` y los aplica a toda la app. «Original» en esa pantalla
  significa «sin ajuste»: se ve la paleta de esta sección.

> Fecha: 2026-11-26 (revisado el mismo día: colores de la plataforma sobre la plantilla original).
> El superusuario elige el primario y el secundario de toda la plataforma en Configuración del
> sitio → Colores, y el dueño de una organización puede elegir los suyos en Perfil de empresa →
> Colores. Una hoja generada redefine las variables de Bootstrap de la plantilla original (Rizz,
> `static/assets_riz/`) sin tocar el vendor. **Con los colores por defecto no se carga ninguna hoja
> y todo se ve exactamente como antes** (verificado píxel a píxel en panel, chat y clientes).

## 1. Piezas

| Pieza | Archivo | Qué hace |
| --- | --- | --- |
| Hoja de la plantilla (puro) | `core/tema_plantilla.py` | Deriva, de dos colores, la hoja de la plantilla original: variables de Bootstrap, colores fijos del armazón, `--fc-*` de compatibilidad y `--chat-sobre-primario`, con textos AA. Huella y paletas. Sin Django. |
| Cálculo de color (puro) | `core/tema_organizacion.py` | Validación `#RRGGBB`, contraste WCAG, mezcla y oscurecido; `tema_plantilla` lo reutiliza. Su derivación v1 de 8 `--fc-*` ya no alimenta la hoja (§11). |
| Resolución | `crm/tema_resolucion.py` | Precedencia organización → plataforma → plantilla, dueño de la organización, guardado de los dos orígenes, caché compartida y datos de las dos pantallas. |
| Vistas | `crm/view_tema_organizacion.py` | `/crm/tema/<huella>.css` (hoja de quien la pide), `/crm/tema/muestra/` (página de muestra para la vista previa) y `/crm/tema/muestra/hoja.css`. |
| Procesador de contexto | `crm.tema_resolucion.contexto_tema`, llamado desde `whatsapp/context_processors.py::selector_sesion` | Expone `tema_css_url` solo si hay colores distintos de los de la plantilla. |
| Enlace | `templates/base.html` y `base_lite.html` (después de `tokens_compat.css`), `templates/base_chat.html` (antes de `{% block head %}`) | `{% if tema_css_url %}<link rel="stylesheet" href="{{ tema_css_url }}">{% endif %}` |
| Pantalla de la plataforma | Configuración del sitio → pestaña Colores | Ver `.ai/docs/configuracion_sitio.md` §1b. |
| Colores de la marca | Mi marca (`/crm/perfil_empresa/`): «Tu marca» (principal, secundario y acento) y la bienvenida | Solo publicaciones desde el 2026-12-10 (§0). |
| Pruebas | `core/test_tema_plantilla.py`, `core/test_tema_organizacion.py`, `crm/test_tema_resolucion.py`, `seguridad/test_colores_plataforma.py` | Ver §10. |

`base_formulario_modal.html` no lleva enlace: es un parcial de scripts que se incluye dentro de páginas que ya extienden `base.html`.

## 2. Precedencia

`colores_efectivos(usuario)` decide qué par de colores ve cada persona:

1. Los de su organización, si el dueño los eligió (`PerfilNegocioIA.tema` del dueño, §6).
2. Si no, los de la plataforma (`ParametroSistema` `colores_plataforma`).
3. Si no, los de la plantilla: no se carga hoja.

- Un par igual a los de la plantilla (`DEFECTO`: `#00cdff` / `#95a0c5`) no carga hoja, venga de donde venga. Así, una organización que eligió la paleta «Original» ve la plantilla aunque la plataforma tenga otros colores.
- Un anónimo ve los de la plataforma (la hoja responde también sin sesión). Hoy ninguna página pública la enlaza (§9).
- En Perfil de empresa, guardar los mismos colores que la organización hereda de la plataforma equivale a restablecer (`es_base`): no se guarda nada y la organización sigue a la plataforma si esta cambia.

## 3. Dónde se guardan

- **Organización:** `crm.PerfilNegocioIA.tema` del dueño (`JSONField`, migración `crm/0068_perfilnegocioia_tema`), con la forma `{"primario", "secundario", "paleta"}`. `None` y `{}` valen lo mismo: sin colores propios. Solo lo tocan `_leer_guardado`, `_escribir_guardado` y `_borrar_guardado`; las dos últimas vuelven a validar. La paleta se deduce de los colores (`tema_plantilla.paleta_de`).
- **Plataforma:** una fila de `seguridad.ParametroSistema` con clave `colores_plataforma`, grupo `general`, tipo `texto` y `editable=False` (el editor genérico de parámetros no la toca, como las filas del landing). El valor es JSON `{"primario": "#rrggbb", "secundario": "#rrggbb"}`. La fila se crea al primer guardado. Volver a los colores originales deja el valor vacío. Solo la tocan `_leer_plataforma`, `_escribir_plataforma` y `_borrar_plataforma`. Un valor que no pasa la validación se ignora, se registra con `warning` y se usa la plantilla. **Sin migraciones.**

## 4. Reglas de color (`core/tema_plantilla.py`)

- Solo pasa lo que cumple `^#[0-9a-fA-F]{6}$` con `fullmatch`. `css()` vuelve a validar cada valor antes de escribirlo. Las reglas son constantes: ningún dato del usuario entra en un selector, una propiedad ni una URL (los SVG de las casillas solo reciben el color ya validado).
- `DEFECTO` son `--bs-primary` y `--bs-secondary` del vendor (`bootstrap.min.css`); una prueba lo comprueba. El vendor de hoy es incoherente: botón principal `#0d6efd` con hover `#04c`, enlaces y `.text-primary` `#0081c1` (porque `--bs-primary-rgb` vale `0, 129, 193`), y activos del menú, casillas, paginación y barras en `#00cdff`. Por eso los colores por defecto no generan hoja: ninguna derivación reproduce esa mezcla.
- **Un color que queda en su valor de la plantilla no se toca.** Cada declaración sale solo si cambió el color que usa. Si solo cambias el primario, el secundario sigue como en el vendor.
- **Como fondo** (botones, insignias, paginación activa, casillas, barras, barra del menú lateral, subrayado de pestañas) el color va tal cual. El texto encima es blanco, `#1f2937` o negro: el primero que llegue a 4,5:1 (`texto_contraste`).
- **Hover y activo de botones:** como Bootstrap, con texto blanco el fondo se oscurece un 15 % (20 % el activo) y con texto oscuro se aclara. Si el cambio casi no se nota, se prueba el otro sentido, solo si el texto sigue en 4,5:1, y luego el doble de mezcla.
- **Como texto** (enlaces, `.text-primary`, `.text-secondary`, botones con borde, ítem activo del menú, migas, `--fc-accion`): el mismo color si llega a 4,5:1 sobre `#ffffff`, `#f7f9fb`, `#f4f6f9` y su propio tinte (6 % el primario, 10 % el secundario). Si no llega, se usa el mismo tono más oscuro (`oscurecer_hasta`).
- **Énfasis** (`--bs-*-text-emphasis`, usado por `.alert-*` y `.list-group-item-*`): 60 % hacia negro, como Bootstrap, con 4,5:1 sobre su suave. El suave (`--bs-*-bg-subtle`) es el tinte del 10 %, el borde suave el del 40 % y el borde de los campos con foco va 20 % hacia blanco (como hace el vendor con el cian).
- **Modo oscuro** (el conmutador de la barra superior no persiste): el texto es el tinte del 40 % o uno más claro, hasta llegar a 4,5:1 sobre `#0f1411`, `#202221`, `#25282d` y su suave oscuro.
- **Avisos.** `derivar()` devuelve un aviso cuando el texto se oscurece y otro cuando el texto sobre el color va oscuro. También devuelve tres contrastes, truncados con `ratio_texto`: texto del botón, enlaces sobre fondos claros y texto sobre el secundario. Las dos pantallas los muestran tal cual.

| Primario | Botón (fondo / texto) | Enlaces | Aviso |
| --- | --- | --- | --- |
| `#7e22ce` (Ciruela) | `#7e22ce` / blanco 6,98:1 | `#7e22ce` 6,45:1 | ninguno |
| `#f59e0b` | `#f59e0b` / `#1f2937` 6,83:1 | `#9d6507` 4,51:1 | texto oscurecido y texto oscuro sobre el botón |
| `#ffffff` | `#ffffff` / `#1f2937` | `#717171` | los dos |

Garantías cubiertas por pruebas para un barrido de 216 colores y extremos, como primario y como secundario: texto sobre el color, sobre el hover y sobre el activo; texto del color sobre los tres fondos claros y su tinte; hover del texto; énfasis sobre suave; compatibilidad `--fc-*`; y modo oscuro sobre sus cuatro fondos. Todo ≥ 4,5:1, y el hover siempre se distingue (≥ 1,1:1 frente al color).

## 5. Qué redefine la hoja

- **`:root`:** `--bs-primary`, `--bs-primary-rgb`, `--bs-primary-text-emphasis`, `--bs-primary-bg-subtle`, `--bs-primary-border-subtle`, `--bs-link-color(-rgb)`, `--bs-link-hover-color(-rgb)`, `--bs-focus-ring-color`, `--bs-secondary(-rgb)`, `--bs-secondary-text-emphasis`, `--bs-secondary-bg-subtle`, `--bs-secondary-border-subtle`, `--bs-border-secondary` (del armazón), `--fc-marca`, `--fc-marca-contraste`, las `--fc-accion*` de compatibilidad (§5b: `--fc-accion` es la superficie, el color tal cual con `--fc-accion-contraste` encima, y `--fc-accion-texto` el texto de acento con la regla de texto), las `--fc-secundario*` (con la regla de texto), `--fc-foco`, y las dos del chat: `--chat-sobre-primario` (texto sobre el primario sólido) y `--chat-acento-texto` (texto e íconos de acento, y fondo con texto blanco: el primario como texto, con 4,5:1 sobre blanco y sobre el tinte de 6 % del primario, igual que `--fc-accion-texto`).
- **Componentes de Bootstrap con valores fijos en el vendor:** `.btn-primary`, `.btn-secondary`, `.btn-outline-primary`, `.btn-outline-secondary`, `.badge.bg-primary` y `.badge.bg-secondary` (texto), `.text-primary` y `.text-secondary` (variante de texto), `.nav-pills`, `.pagination`, `.list-group`, `.progress`, `.breadcrumb`, casillas, radios, interruptores (también el color de la marca de verificación), campos con foco y `.form-range`.
- **Armazón Rizz (`app.min.css`):** sombra y hover de `.btn-primary`, ítem activo o con el puntero del menú lateral (texto y barra), grupo desplegado (fondo, ícono, flecha y barra) y subrayado de `.nav-tabs`.
- **Modo oscuro:** `[data-bs-theme=dark]` redefine enlaces, énfasis, suaves, bordes y `--fc-*`. También ajusta `.text-primary`, `.text-secondary`, los botones con borde, las migas y el menú activo.
- **No toca, a propósito:**
  - **«Éxito» del vendor.** `--bs-success-rgb` y `--bs-green` valen el cian de marca en el vendor. `.text-success`, `.bg-success` y `--bs-green` siguen en cian con colores propios, porque significan «éxito». Un caso visible: «Haz clic aquí para reiniciar» de `templates/paginacion.html`.
  - **Inicio del panel.** `static/stylenew/panel_principal.css` tiene su propio verde `#25d366`: `.pp-btn-primary`, «Ver todas», tarjeta de bienvenida y gráfico.
  - **Chat.** `static/css/whatsapp/chat_layout.css` (`--chat-primary` `#22C55E`) queda igual hasta que entre el lote de bandeja v4.1 del flujo F (`static/css/whatsapp/chat_marca.css`). Ese lote lee `--bs-primary`, `--bs-primary-rgb`, `--chat-acento-texto` y `--chat-sobre-primario`, con sus propios valores por defecto (los del panel), y la hoja los pisa solo con colores propios. Los dos parches entran juntos sin conflicto, en cualquier orden (comprobado). Las insignias `badge bg-primary` del chat ya siguen el texto automático (`.badge.bg-primary`).
  - **Otros.** FullCalendar, SweetAlert2, noUiSlider, cintas de demo, `selector_sesion_global.css` (`#0d6efd`) y los `.badge-primary` de Bootstrap 4 de `static/base_adicional.css` (`#22c45e`).

## 5b. Texto de acento y enlaces con la paleta por defecto

Pedido del dueño (2026-11-27): «contraste de los enlaces». Sin hoja de tema, `tokens_compat.css` definía
`--fc-accion` como `var(--bs-primary)` (#00cdff), y el inicio lo usaba como color de texto («Ver todas →»,
ícono de «Enlazar primera sesión»): 1,88:1 sobre blanco.

- **Regla:** `--fc-accion` es fondo, borde o barra (el cian sigue igual). El texto y los íconos de acento
  sobre fondos claros usan `--fc-accion-texto`. `TextoDeAccionTest` revisa `panel_principal.css`,
  `configuracion.css` e `inicio.css`: ningún `color:` ni `fill:` puede usar `--fc-accion` ni
  `--fc-accion-hover`.
- **Paleta por defecto (`tokens_compat.css?v1.1`):**
  - `--fc-accion-texto` vale `#007a98`, el tono más claro del cian que llega a 4,5:1 en todos los fondos
    donde va texto: blanco 4,96, `#f7f9fb` 4,70, `#f4f6f9` 4,58, `#f3f4f6` 4,50 y el suave cian
    `#e0f9ff` 4,52. `#007b99` se queda en 4,46 sobre el suave.
  - En oscuro vale `#66e1ff`, ≥ 9,7:1.
  - Los enlaces de Bootstrap en claro pasan de `#0081c1` (4,28:1) a `#007a98`. Su hover pasa del verde
    `#1b9e4b` del vendor (3,3:1) a `#006982` (6,28:1).
  - En oscuro siguen los del vendor: la regla es solo `[data-bs-theme=light]`.
- **Con hoja de tema:** `--fc-accion` es el primario tal cual, con `--fc-accion-contraste` (texto
  automático) y `--fc-accion-hover` (hover de fondo). `--fc-accion-texto` es el primario como texto
  (§4). En modo oscuro solo cambian `--fc-accion-texto` y `--fc-accion-suave`. Esto subió
  `tema_plantilla.VERSION` a 2.
- **Hojas que cambiaron:**
  - `static/stylenew/panel_principal.css?v1.2`: `.pp-section-link` y el ícono de `.pp-cta-empty .pp-btn`.
  - `static/css/seguridad/configuracion.css?v1.1`: texto de la pestaña activa, foto vacía y avatar.
  - `static/css/seguridad/inicio.css?v1.4`: enlaces de etapa con su hover, ícono de acceso, ícono del
    círculo suave y enlaces de perfil. Las usan `sin_acceso.html` y `perfil_requerido.html`.
- **Sin tocar:** `selector_perfil.css` e `inicio_v2.css` no los carga ninguna plantilla. `.text-primary`
  con la paleta por defecto sigue en `#0081c1` (4,28:1), porque comparte variable con `.bg-primary`;
  queda pendiente (§11).

## 6. Organización y dueño

Mientras no exista el modelo Empresa (`.ai/docs/fase_empresa.md`), la organización es el dueño de las sesiones más los miembros de su equipo, con el mismo criterio que `whatsapp/permisos_sesion.py`. `calcular_dueno(usuario_id)` decide así:

1. Si el usuario tiene sesiones propias (`SesionWhatsApp.usuario`, `status=True`, aunque estén pausadas), es el dueño.
2. Si no, y tiene una membresía activa en la sesión de otro (`PerfilSesionWhatsApp`, `status=True`, sesión `status=True`), el dueño es el de esa sesión. Si tiene varias, gana la membresía de `pk` más bajo (la más antigua), así que el resultado es determinista.
3. Si no tiene ni sesiones ni membresías (cuenta nueva), es su propio dueño y puede preparar sus colores antes de conectar canales.

Solo puede guardar o restablecer el dueño (paso 1 o 3) o un superusuario. El superusuario edita la organización que le resuelve `calcular_dueno`. El permiso se calcula sin caché. Los colores de la plataforma los guarda solo el superusuario en perfil administrativo (`seguridad.view_configuracion.puede_editar_configuracion`).

La caché va en Redis, compartida entre procesos, a través de `whatsapp/estado_compartido.py`, con el prefijo `tema_org:v1:`. No se usa la caché de Django porque es LocMemCache, una por proceso: con varios workers, invalidar solo en el que atendió el guardado dejaría a los demás con el valor viejo.
- `dueno:<usuario_id>` → id del dueño, 120 s. Cuando cambian las membresías, el cambio se nota al vencer ese plazo.
- `version:<dueno_id>` y `version:plataforma` → una ficha aleatoria, 7 días.
- `tema:<dueno_id>:<version>` y `tema:plataforma:<version>` → `[primario, secundario]` o `sin_tema`, 300 s.
- Al guardar o restablecer, `transaction.on_commit(..., robust=True)` escribe una versión nueva. Así todos los procesos vuelven a leer la base en su siguiente página. Una petición que leyó la base antes del commit escribe el valor viejo bajo la versión anterior, que ya nadie consulta. Con `robust`, si Redis falla después del commit, se registra el error y el usuario igual ve «guardado».
- Si Redis no responde, `estado_compartido` usa la caché local del proceso y lo avisa una vez en el log. En ese caso vuelve el desfase de hasta 300 s entre procesos.
- Las pantallas leen la base sin caché, para que quien edita vea siempre lo guardado. Justo después de guardar en Configuración también se lee sin caché (`colores_efectivos_sin_cache`), para devolver la hoja que debe ver quien guardó.

## 7. Entrega al navegador

- Sin `<style>` en plantillas: las plantillas base cargan una hoja con la huella del tema en la URL (§1).
- `tema_css_url` = `/crm/tema/<huella>.css`. La huella son 16 caracteres hexadecimales de `sha256("plantilla:VERSION:primario:secundario")`: cambia con los colores y con `tema_plantilla.VERSION`. Si cambias la derivación o las reglas, sube `VERSION`; `HuellaYVersionTest` fija el sha256 de la hoja de tres parejas y falla si cambia sin subirla. La huella es distinta de la del algoritmo v1, así que ningún navegador reutiliza una hoja vieja. `VERSION` vale 2 desde el 2026-11-27 (§5b).
- `tema_css_view` arma la hoja siempre desde `request.user`, nunca desde la URL: su organización o, si no eligió, la plataforma; un anónimo, la plataforma. El texto de la hoja sale de `tema_plantilla.hoja(primario, secundario)`, con `lru_cache` por proceso (64 parejas): es una función pura y se pide en cada página, también sin sesión. Respuestas:
  - Huella vigente: `Cache-Control: private, max-age=31536000, immutable`.
  - Huella vieja (página cacheada): el tema vigente con `private, no-store`.
  - Colores de la plantilla o error: hoja vacía con `private, no-store`.
  - Siempre lleva `X-Content-Type-Options: nosniff`. Solo acepta GET.
- Muestra para las vistas previas: `/crm/tema/muestra/?p=rrggbb&s=rrggbb` es una página sin `base.html`, con el CSS del vendor, `tokens_compat.css`, `static/css/crm/tema_muestra.css` y la hoja de esos colores. Exige sesión y responde 400 si un color no es válido. Va con `X-Frame-Options: SAMEORIGIN` para abrirse en un iframe del mismo sitio y se pinta sin `request` (`render_to_string`), así que no corren los procesadores de contexto en cada cambio de color. Sus componentes son reales de la plantilla (menú lateral, pestañas, botones, insignias, casillas, paginación, barra, alerta) y quedan inertes (`inert`). Con los colores de la plantilla no carga hoja, así que muestra exactamente lo de hoy. Su hoja, `/crm/tema/muestra/hoja.css?p=&s=&v=<VERSION>`, se cachea un año.
- Las tres rutas van fuera de `crm_urls` (`crm/urls.py`): no son módulos del menú y las necesitan también los miembros.
- `contexto_tema` nunca rompe una página: ante cualquier error registra la excepción y devuelve `{}`, y se ve la plantilla. Lo llama `selector_sesion`, que ya está registrado y solo corre con sesión iniciada (no se toca `settings.py`).

## 8. Pantalla de la organización (retirada el 2026-12-10, ver §0)

Desde el 2026-12-09 «Mi marca» (antes Perfil de empresa) guarda principal y secundario en este mismo tema con `crm/equipos_marca_identidad.guardar_colores`, y el «acento» como primer color de apoyo de `MarcaEquipo.preferencias['colores']` (no toca la hoja de la app). Pestaña "Colores de la app" en Mi marca → Material de la empresa (`crm/view_perfilempresa.py`, `crm/templates/crm/perfil/view.html` y `tema.html`, `static/css/crm/tema_organizacion.css?v1.1`, `static/js/crm/tema_organizacion.js?v1.1`).

| `action` | Método | Qué hace |
| --- | --- | --- |
| (ninguna) | GET | `data['tema'] = tema_resolucion.datos_pantalla(request.user)`. Lee la base sin caché. Sin colores propios, muestra los que hereda de la plataforma. Si falla, la pestaña no aparece. |
| `derivar_tema` | GET | JSON de la vista previa: `muestra_url`, avisos, contrastes y `es_defecto`. No guarda nada. |
| `guardar_tema` | POST | Campos `primario` y `secundario` (`#rrggbb`). Un miembro recibe "Solo el dueño de la organización puede cambiar los colores."; un color inválido, el mensaje de formato. Si son los que ya hereda: «Listo: tu organización usa los colores de la plataforma.» |
| `restablecer_tema` | POST | Borra los colores propios; la organización vuelve a los de la plataforma. |

- Paletas: `tema_plantilla.PALETAS`. «Original» son los colores de la plantilla y las otras siete son las de antes, que se leen tal cual (sin avisos).
- La vista previa es un iframe de la muestra (§7), igual que en Configuración. `tema_organizacion.js` la cambia 150 ms después de cada cambio con `contentWindow.location.replace` (sin sumar entradas al historial: «Atrás» sigue siendo de la página) y ajusta su alto al contenido, borde incluido. Los avisos y los contrastes vienen de `derivar_tema`.
- La nota dice si la organización usa colores propios, los de la plataforma o los originales.

## 9. Landing y acceso: propuesta, no hecho

El landing (`templates/public/landing/baselanding.html` con `static/css/public/marca_original.css`) y las pantallas de acceso (`base_auth.html` lo extiende) usan la escala cian `--green-50` a `--green-700` y los `--l-*` sobre `.landing-body`, y no Bootstrap. Llevarles los colores de la plataforma de forma limpia exige tres cosas:

1. Una variante de la hoja para `.landing-body`: `--green-500` = primario; `--green-700` = el primario como texto (§4); `--green-50`/`100`/`200` = tintes del 10, 20 y 40 %; `--green-400` y `600` = 20 % hacia blanco y hacia negro; `--l-marca-texto` = el texto sobre el primario.
2. Que `marca_original.css` deje de fijar el cian en 11 sombras y degradados: `rgba(0, 164, 204, …)` en `--shadow-md`/`--shadow-lg` y en las líneas 120, 142, 154, 243, 251, 442, 470, 517 y 542, más `#33d7ff` (802) y `rgba(0, 205, 255, .35)` (812). Pasarían a `rgba(var(--l-marca-rgb, 0, 164, 204), …)`.
3. Enlazar la hoja en `baselanding.html` después de `marca_original.css`, con su URL en `contexto_landing()`, porque las páginas públicas no tienen sesión ni procesador.

Esos archivos son de los flujos B y C. Con los colores por defecto no cambiaría nada.

## 10. Pruebas

```bash
cd <árbol> && python -m unittest core.test_tema_plantilla core.test_tema_organizacion crm.test_tema_resolucion -v
cd <árbol> && python /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_colores_plataforma crm.test_tema_resolucion
```

- `core.test_tema_plantilla` (sin Django) prueba:
  - validación e intentos de inyección;
  - que los colores por defecto no generen hoja y coincidan con el vendor;
  - que un color sin cambiar no se toque;
  - el barrido AA;
  - que se conserve el tono;
  - el hover;
  - los avisos;
  - una hoja con selectores conocidos y valores cerrados (solo hex, tripletes, `rgba` y SVG), con todos los colores salidos de la derivación;
  - que rechace valores alterados;
  - que los selectores existan en el vendor;
  - la huella y la `VERSION` fijada;
  - las paletas.
- `crm.test_tema_resolucion`:
  - **Precedencia.** Plataforma para todos, la organización gana solo en su equipo, «Original» sobre una plataforma con colores, la plataforma en los colores de la plantilla, caché e invalidación, lectura sin caché.
  - **Guardado.** Guardado de la plataforma contra un doble de `ParametroSistema` (fila no editable, JSON validado, reactivar, borrar), más el de la organización, dueño, permisos y caché versionada que ya existían.
  - **Vistas.** Hoja (anónimo con la plataforma) y muestra (colores validados, 400, `SAMEORIGIN`, sesión).
- `seguridad.test_colores_plataforma` (Configuración, sin base) prueba:
  - que solo guarde el superusuario en perfil administrativo (403 si no);
  - que se guarde la pestaña fresca con la hoja nueva, también para quien tiene organización con colores propios;
  - volver a los originales;
  - colores inválidos e inyección;
  - la vista previa en vivo sin armar la página;
  - el parcial: paleta marcada, avisos, solo lectura, escape y sin `style`.

## 11. Pendientes

- `.text-primary` con la paleta por defecto: `#0081c1` sobre blanco da 4,28:1. Para arreglarlo sin
  cambiar `.bg-primary`, haría falta sobrescribir solo `.text-primary` en `tokens_compat.css`, como hace
  la hoja de tema.

- Datos de producción (consulta de solo lectura, 2026-11-26): 5 perfiles tienen la columna `tema`, pero ninguno con colores válidos (todos vacíos), y no existe la fila `colores_plataforma`. Al publicar, nadie cambia de colores hasta que alguien los elija.

- La derivación v1 (`core/tema_organizacion.derivar_tema`, `css_de_tema`, `BASE`, sus `PALETAS` y `huella`) es del `tokens.css` retirado y ya no la usa la app. Se conserva con sus pruebas porque `tokens.css` sigue en disco (lo carga el landing). Retirarla es una decisión aparte.
- Cuando exista Empresa (fase 2a), `calcular_dueno` pasa a ser `request.empresa` y el guardado de la organización se muda con `PerfilNegocioIA`.
- Ver §5 «No toca» y §9 para lo que el dueño puede querer atar también al primario.

## Ventanas (modales) con un solo diseño (2026-12-05)

Decisión del dueño: "que todas las ventanas tengan los mismos diseños" (eligió «todas claras»). La plantilla pintaba
cada `.modal-header` en oscuro (`#2b2d3b`, `static/assets_riz/css/app.min.css`) y había cabeceras sueltas en azul,
amarillo, celeste o con degradado. `static/css/core/ventanas.css` (cargada en `base.html`, `base_lite.html` y
`base_chat.html`, después de la plantilla) deja todas iguales sin tocar cada plantilla: cabecera blanca con borde
inferior y título oscuro de 1 rem en negrita (gana también sobre `bg-*`, `text-white` y `btn-close-white`, por eso
usa `!important` en el fondo, el color y el filtro de la X), X de 36 px (44 px en celular), cuerpo de 18 px, pie con
separación de 8 px, bordes de 12 px y sombra suave. Se quitó el degradado de `.pipe-modal-ai`
(`pipeline.css?v1.9`). Los botones siguen siendo los de `componentes.css`. Los avisos SweetAlert no cambian.
