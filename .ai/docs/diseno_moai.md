# Estudio de diseño: qué traer de MoAI a fastchat

Fecha: 2026-11-26. Alcance: la capa de UI (plantillas base, `static/css/**`, `static/stylenew/**`, landing y pantallas de acceso). Solo lectura: no se ejecutó nada en ninguno de los dos repos.

- Rutas con prefijo `MoAI:` son relativas a `/home/iamanager/moodle-assistant-ai`. El resto son de fastchat.
- Pesos: bytes en disco, sin comprimir, de los CSS/JS locales que enlaza cada plantilla. No se midió la transferencia real.
- Contraste: fórmula WCAG 2.x. AA exige 4,5:1 para texto normal.
- Complementa `.claude/skills/impecable/SKILL.md`, que propone `static/css/core/tokens.css`.

## Resumen

- Los dos repos tienen el mismo origen: misma plantilla Rizz y mismo `base.html` (sidebar `startbar`, topbar, migas con `ruta_lista`, el historial de pantallas; fastchat ya las cambió a ubicación, ver `perfiles.md` §14). También comparten idénticos `funciones.js`, `base_tablas.css` y `base_formulario_modal.html`. Lo que distingue a MoAI es una capa fina añadida encima.
- MoAI es mejor en cinco cosas:
  1. Redefine los colores de Bootstrap en `:root` sin tocar el vendor.
  2. Abre el modal al instante con un esqueleto, y si algo falla muestra un error con salida.
  3. Todas las pantallas de acceso heredan del shell público.
  4. Su landing es más accesible.
  5. Tiene una capa táctil común.
- Ninguno de los dos tiene un archivo único de tokens, modo oscuro global, ni estados vacíos o badges de estado compartidos. Los dos cargan unos 3,4 MB de CSS por página interna y moment tres veces.
- Lo que no hay que copiar de MoAI: vidrio (`backdrop-filter`), auras desenfocadas, eyebrows, degradados en botones y sidebar, y el voseo del copy. Excepción (decisión del dueño, 27-nov-2026): el botón primario de fastchat lleva un degradado sutil (`static/css/core/componentes.css`); el resto de la regla sigue vigente.
- fastchat va por delante en tokens del chat con tema por canal. Ese es justo el mecanismo que necesita el color de marca por empresa.

## Primeros 10 cambios (por impacto en el usuario final)

1. **Tokens mapeados a Bootstrap y color de acción con contraste AA.**
   - Qué: crear `static/css/core/tokens.css` con los nombres de la skill. Igual que MoAI, redefinir ahí las variables `--bs-*` en lugar de parchear el vendor. Mapear también `--chat-*` y los `--green-*` de la landing.
   - Problema actual: fastchat editó `static/assets_riz/css/bootstrap.min.css` y puso `--bs-primary` y `--bs-link-color` en `#00cdff` (:33, :106). Con eso, enlaces, paginación activa, pills y checks quedan a 1,88:1 sobre blanco. Mientras tanto, `.btn-primary` sigue en `#0d6efd` (:3633): hay dos colores primarios.
   - Evidencia en MoAI: `MoAI:static/base_adicional.css:692-743`. Ahí redefine el primario, los cuatro estados con `-text-emphasis`, `-bg-subtle` y `-border-subtle`, los enlaces, el fondo, los radios y las sombras.
   - Ojo: Bootstrap 5.3.3 compila `.btn-primary` con valores literales (`--bs-btn-bg`), así que también hay que mapear esas variables. `--bs-primary-rgb` necesita el triplete RGB, por eso se agregan `--fc-accion-rgb` y `--fc-accion-contraste` a la lista de la skill.
   - Opciones ya medidas: `#007b99` (ya existe como `--green-700`) con texto blanco da 4,89:1. Si se mantiene `#00cdff` como superficie, con texto `#1f2937` da 7,81:1.
   - Archivos: nuevo `static/css/core/tokens.css`, `templates/base.html`, `templates/base_chat.html`, `static/base_adicional.css`.
   - Esfuerzo: medio. Riesgo: medio (cambia el color visible de enlaces y botones).

2. **Acceso unificado sobre el shell público.**
   - Qué tiene MoAI: `MoAI:templates/public/seguridad/base_auth.html:1` extiende `baselanding.html`. Ofrece una tarjeta común con los bloques `au_title`, `au_sub`, `auth_body` y `au_links` (:13-45). La usan 6 pantallas y tiene su propio `static/css/public/auth.css`. El login pesa unos 0,6 MB de CSS y 0,28 MB de JS.
   - Login actual de fastchat: es `public/seguridad/sigin.html` (`public/view_login.py:29`) sobre `public/base_riz.html`. Carga `bootstrap.css`, `icons.css` y `app.css` sin minificar (sigin.html:4-6). Total: unos 4,0 MB de CSS, 0,85 MB de JS y 14 referencias a CDN.
   - Registro actual de fastchat: `public/view_registro.py:87` usa `public/base.html`. Esa plantilla trae Font Awesome Kit (:198) y, desde CDN, DataTables, pdfmake, jszip, html2canvas y bootstrap-toggle (:351-370).
   - Resultado: login y registro parecen dos productos distintos. `login.html` no se usa (vista comentada en `view_login.py:28`).
   - Archivos: nuevo `templates/public/seguridad/base_auth.html`; `sigin.html`, `registrarse.html`, `recover_pass.html`, `recover_username.html`, `recuperar_username.html`, `restaurar.html`, `cambiarclave.html`; nuevo `static/css/public/auth.css`. Ese CSS debe consumir `--fc-*`, no una paleta propia: en MoAI `--au-*` ya se desvió de `--lnd-*`.
   - Hay que mantener los campos `usuario`, `password` y `next`, y los del registro. No traer `au-eyebrow` ni las auras.
   - Esfuerzo: medio. Riesgo: medio.

3. **Modal con esqueleto y error que dice qué hacer.**
   - Qué tiene MoAI: abre el modal en el acto con un esqueleto. Si falla, explica qué pasó y qué hacer (`MoAI:templates/base.html:1500-1585` y `MoAI:static/css/core/interaccion.css:11-60`).
   - fastchat hoy: `pantallaespera()` bloquea toda la pantalla. Si la respuesta no es correcta, sale sin decir nada (`templates/base.html:1637` y `:1658`). Ante una excepción muestra `e.toString()` crudo (:1643).
   - Archivos: `templates/base.html:1618-1672` y nuevo `static/css/core/interaccion.css`. El copy pasa a tuteo ("Cierra y vuelve a intentarlo").
   - Esfuerzo: bajo. Riesgo: bajo. Después se puede llevar el patrón a las 117 llamadas a `pantallaespera()` (esfuerzo medio).

4. **Modales altos usables en pantallas chicas.**
   - Qué tiene MoAI: `MoAI:static/base_adicional.css:636-646` limita el alto de `.modal-dialog` y da scroll a `.modal-body`, así el botón Guardar siempre queda alcanzable.
   - Archivo: `static/base_adicional.css` o `static/css/core/interaccion.css`.
   - Esfuerzo: bajo. Riesgo: bajo. Hay que probar select2 con `dropdownParent` dentro del modal.

5. **CTA de la landing legible.**
   - fastchat hoy: "Solicitar demo" usa `.btn-primary` con texto blanco sobre `#00cdff`, que da 1,88:1 (`static/css/public/landing.css:187-191`).
   - Qué tiene MoAI: separa la acción principal (dorado con texto navy, 8,15:1) de la institucional. Los colores están en `--lnd-gold` y `--lnd-navy` del `:root` de `MoAI:static/css/public/landing.css`; la lógica, en `MoAI:.ai/docs/brief_diseno_grafico.md` §8.
   - Archivos: `static/css/public/landing.css`, consumiendo `--fc-accion` y `--fc-accion-contraste`. Subir la versión en `baselanding.html` de `?v1.9` a `?v2.0`.
   - Esfuerzo: bajo. Riesgo: medio (afecta a la marca).

6. **Menú móvil de la landing accesible y que tenga en cuenta la sesión.**
   - Qué tiene MoAI: un botón real con `aria-controls` y `aria-expanded`, que se cierra con Esc y al tocar un enlace (`MoAI:templates/public/landing/baselanding.html:68` y `:89-121`). Las CTAs cambian según la sesión: "Ir al panel" o "Acceso / Empezar" (:54-67).
   - fastchat hoy: el menú es un checkbox oculto con `display:none` (`landing.css:128-130`, `baselanding.html:25` y `:38`). No se puede abrir con teclado ni anuncia su estado. Además siempre muestra "Iniciar sesión / Solicitar demo".
   - Archivos: `templates/public/landing/baselanding.html` y `landing.css`.
   - Esfuerzo: bajo. Riesgo: bajo.

7. **Capa común de tacto y movimiento.**
   - Qué tiene MoAI: `MoAI:static/css/core/interaccion.css:62-118` aplica `touch-action: manipulation` y un `:active` con escala corta, todo anulado con `prefers-reduced-motion`. En la landing, los `:hover` que mueven tarjetas solo aplican dentro de `@media (hover: hover) and (pointer: fine)` (`landing.css:1097`), y no hay bucles decorativos infinitos (`MoAI:.ai/docs/landing_publico.md:126-145`).
   - fastchat hoy: la landing tiene 4 animaciones (`landing.css:690`, `:884`, `:922`, `:1516`) y ningún `prefers-reduced-motion`.
   - Archivos: nuevo `static/css/core/interaccion.css` y `static/css/public/landing.css`.
   - Esfuerzo: bajo. Riesgo: bajo.

8. **Metadatos para compartir el enlace.**
   - Qué tiene MoAI: `canonical`, Open Graph y Twitter, con descripción y logo tomados de la configuración (`MoAI:templates/public/landing/baselanding.html:8-22`).
   - fastchat hoy: solo `description` (`baselanding.html:8`). Al pegar el enlace en WhatsApp no sale una vista previa decente.
   - Archivo: `templates/public/landing/baselanding.html`.
   - Esfuerzo: bajo. Riesgo: bajo.

9. **Tipografía de la landing: una familia, `rem` y `clamp()`.**
   - Qué tiene MoAI: una sola familia, cargada con `preconnect` (`baselanding.html:25-27`). Sus 71 `font-size` están en `rem` y ninguno en px. Los títulos usan `clamp()` (`landing.css:417`, `:457`, `:1552`, `:1652`); la escala está en `MoAI:.ai/docs/landing_publico.md:37-52`.
   - fastchat hoy: 4 familias (Inter, Poppins, Plus Jakarta Sans y JetBrains Mono; `baselanding.html:13`). Tiene 109 `font-size` en px, y su `clamp()` también usa px (`landing.css:299`, `:1016`, `:2640`).
   - La skill marca Inter como fuente por defecto: se trae el método, no la fuente.
   - Esfuerzo: medio. Riesgo: bajo.

10. **Un solo layout base con variantes por clase.**
    - Qué tiene MoAI: resuelve el modo "sin sidebar" con una bandera y una clase en el `body` (`MoAI:templates/base.html:42` y `:191`, `MoAI:static/css/core/sin_sidebar.css:1-26`), sin crear otro base.
    - fastchat hoy: 6 shells independientes y además `baseold.html` (1.452 líneas, sin uso).
    - Camino: variantes `body.layout-chat` y `body.layout-lite` sobre `base.html`. Borrar `baseold.html` si el dueño lo confirma.
    - Esfuerzo: alto. Riesgo: alto (los WebSocket y el JS del chat dependen de `base_chat.html`).

## 1. Layouts base y navegación

| | MoAI | fastchat |
|---|---|---|
| Shells con `<!DOCTYPE>` propio | 3: `base.html` (98 hijas), `public/landing/baselanding.html` (8), `agents_ai/notebook/base.html` (2) | 6: `base.html` (103), `base_chat.html` (3), `base_lite.html` (2), `public/base.html` (7), `public/base_riz.html` (3), `public/landing/baselanding.html` (4) |
| Sub-layouts | `databuilder/base.html` (extiende base), `public/seguridad/base_auth.html` (extiende baselanding) | `ajaxformmodal.html` (7) |
| Sin uso | ninguno | `baseold.html` |

- **Sidebar y topbar:** iguales en los dos (Rizz `startbar` + `topbar`, colapso con `startbar-overlay` y `sidebar-storage.js`). Las migas eran iguales, con `ruta_lista` (en fastchat ahora muestran la ubicación, `perfiles.md` §14) y botón Atrás (`MoAI:templates/base.html:256-275`, `templates/base.html:310`).
- **Subtítulo de página:** MoAI agrega `descripcion` bajo el título en la topbar (`MoAI:templates/base.html:55-57`). Traerlo es esfuerzo bajo y riesgo bajo; archivo: `templates/base.html`.
- **Logo del cliente:** MoAI define `.topbar-logo-cliente` en `MoAI:static/css/core/sin_sidebar.css:28-39`, pero no se encontró su uso en plantillas.
- **Móvil:** los dos usan `#togglemenu` sin `aria-label` (`MoAI:templates/base.html:49`, `templates/base.html:55`). Está pendiente en ambos.
- **Exclusivo de fastchat:** la topbar tiene el selector global de sesión de WhatsApp (bloque `wa_selector_sesiones` en `templates/base.html`).

## 2. Tokens, tema y contraste

- **Archivo único:** no existe en ninguno de los dos.
  - MoAI: remapea `--bs-*` y luego usa un prefijo por superficie: `--lnd-*` (landing), `--au-*` (`auth.css:1-13`), `--nb-*` (`notebook.css:3-28`) y `--mo-*` (monitoreo). Hay deriva entre ellos: la tinta es `#101828` en `--au-*` y `#1a1b1f` en `--lnd-ink`.
  - fastchat: `--chat-*` (`static/css/whatsapp/chat_layout.css:1-27`) y, en la landing, `--green-*` y `--purple-*` que en realidad valen cian. El primario está parcheado en el vendor: en `bootstrap.min.css` hay 16 apariciones de `#00cdff` y 23 de `#0d6efd`, y en `app.min.css` 51 de `#00cdff`. Hasta `--bs-green` vale `#00cdff` (`bootstrap.min.css:17`).
- **Dispersión de color:** hay 587 hex distintos en el CSS propio de fastchat y 766 en el de MoAI. Ninguno lo tiene resuelto.
- **Modo oscuro:** solo existe en el cuaderno de MoAI. Combina `prefers-color-scheme` con `[data-tema]` (`MoAI:static/css/agents_ai/notebook.css:2568` y `:2586`) y guarda la elección en `MoAI:templates/agents_ai/notebook/index.html:1311-1331`. No entra en la dirección decidida. Si algún día llega, el patrón es ese: redefinir tokens, nunca reglas por componente.
- **Marca por empresa:** ninguno tiene color por empresa.
  - MoAI toma el logo y el nombre de la configuración en la landing y en el acceso (`baselanding.html:43-46`, `base_auth.html:19-31`).
  - fastchat los tiene fijos (`templates/public/landing/baselanding.html:21-24`). Sin embargo, ya tiene el mecanismo correcto en el chat: `body.canal-instagram` redefine `--chat-primary*` (`static/css/whatsapp/chat_tema_canal.css:6-14`).

| Par de colores | Ratio | AA |
|---|---|---|
| fastchat: enlaces y primario `#00cdff` sobre blanco | 1,88 | falla |
| fastchat: `.btn-primary` de la landing, blanco sobre `#00cdff` | 1,88 | falla |
| fastchat: primario del chat, blanco sobre `#22C55E` | 2,28 | falla |
| fastchat: `--chat-text-muted` y `--ink-300` (`#9ca3af`) sobre blanco | 2,54 | falla |
| MoAI: CTA navy sobre dorado | 8,15 | pasa |
| MoAI: `--bs-primary #0d6efd` con texto blanco | 4,50 | justo |
| MoAI: `--bs-success`, `--bs-warning` y `--bs-info` con texto blanco | 2,20 / 2,15 / 2,43 | falla |
| MoAI: `--lnd-muted` sobre `--lnd-bg` | 4,25 | falla |

## 3. Tipografía e iconos

- **Panel:** los dos cargan Be Vietnam Pro con un `@import` de Google Fonts dentro de `app.min.css` y otro dentro de `bootstrap.min.css`, que bloquea el render y está duplicado. El cuerpo de texto mide `0.812rem` (13 px), por debajo del piso de la skill.
- **Familias en total:** fastchat suma DM Sans en el chat (`base_chat.html:15`) y 4 familias en la landing, 6 en total. MoAI usa 3: Be Vietnam Pro, Inter y Plus Jakarta Sans.
- **Sets de iconos:** Font Awesome domina en ambos (1.761 usos en MoAI, 2.800 en fastchat), mezclado con Bootstrap Icons (259 / 51), iconoir (19 / 19) y Line Awesome (17 / 13). El archivo `icons.min.css` (2,9 MB: FA5, Line Awesome e IcoFont) es idéntico en los dos.
- **Font Awesome triplicado:** el chat de fastchat lo carga tres veces: `icons.min.css`, `fontawesome-6.6.0/css/all.css` y `fontawesome-6.6.0/js/all.js`, que pesa 1,6 MB (`base_chat.html:13-14` y `:213`).
- **Iconos de la landing:**
  - MoAI usa un sprite SVG en línea con 16 `<symbol>`, `stroke: currentColor` y tamaño 1em (`MoAI:templates/public/landing/landing.html:4`, `landing.css:134-150`).
  - fastchat usa 28 "✓" como icono y no carga ningún set.
  - Propuesta alineada con la skill: un sprite con los SVG de Font Awesome Free. Esfuerzo bajo, riesgo bajo; lo decide el dueño.

## 4. Componentes

Ninguno de los dos tiene template tags ni parciales de componente (botón, badge, estado vacío). Los únicos parciales compartidos son `paginacion.html` (33 usos en MoAI, 39 en fastchat) y `base_formulario_modal.html` (4 y 19).

| Componente | MoAI | fastchat | Veredicto |
|---|---|---|---|
| Carga de modal | Esqueleto y error (`base.html:1500-1585`) | `pantallaespera()` y salida muda (`base.html:1637`) | Traer (cambio 3) |
| Bloqueo global | `pantallaespera()` (blockUI) | Igual, con 117 llamadas, y definida dos veces (`base.html:976`, `base_chat.html:260`) | Migrar por fases |
| Esqueletos | 6 archivos (`io-esqueleto`, `nb-esqueleto`, `aw-skel`) | Ninguno | Traer `io-esqueleto` |
| Feedback táctil | `interaccion.css:62-118` | No tiene | Traer (cambio 7) |
| Modal en móvil | `base_adicional.css:636-646` | No tiene | Traer (cambio 4) |
| Paginación | CSS en `static/css/core/paginacion.css` | `<style>` dentro de `templates/paginacion.html` | Moverlo a `static/css/core/paginacion.css` (esfuerzo bajo, riesgo bajo) |
| Tour | `static/js/core/tour_guiado.js` (187 líneas, sin dependencias, Esc en :43, almacenamiento elegible en :170). Pasos enviados desde el servidor con `json_script` (`seguridad/index_cli.html:458`) y botón para repetir (:33) | intro.js con `data-tour-auto` y `data-tour-iniciar` (`static/js/whatsapp/tour_guiado.js:274-297`) y "visto" guardado en localStorage (:222-230), solo en 4 pantallas de conexión | fastchat es mejor en los disparadores. Si se hace onboarding del panel, tomar de MoAI `json_script` y el botón "Ver recorrido" (esfuerzo medio, riesgo bajo) |
| Tablas y formularios | `base_tablas.css`, `funciones.js` y `base_formulario_modal.html` | Idénticos | Empate |
| Toasts y alertas | SweetAlert2, Snackbar y CSS de Gritter | Igual | Empate (sobra una librería) |
| Estados vacíos y badges de estado | Uno por feature (8 archivos) | Uno por feature (8 archivos) | Ninguno compartido |
| Tarjetas y botones | Sombra desde token (`base_adicional.css:745-752`), pero con degradados en `.btn-primary`, `.btn-success` y el sidebar activo (:758-774, :786-790) | | No traer los degradados |

El arreglo de Switchery en modales de MoAI (`static/js/base-admin.js:95-118`) no hace falta: fastchat no tiene `.js-switch` en sus plantillas.

## 5. Landing y acceso

- **Estructura:**
  - MoAI tiene 8 secciones: hero, manifiesto, una sin ancla, ecosistema, equipo, planes, socio y CTA. La FAQ y la suite van en páginas aparte.
  - fastchat tiene 10 secciones en una sola página: canales, funciones, flujos, pipeline, panel, comparativa, sectores, precios, FAQ y CTA.
  - Es una diferencia de contenido, no de diseño, así que no se compara.
- **Más en MoAI (aparte de los cambios 5, 6, 8 y 9):**
  - Anillo de foco visible para todo lo interactivo (`landing.css:105`). En fastchat solo lo tiene `.btn-primary` (`static/css/public/landing.css:199`).
  - `-webkit-tap-highlight-color` apagado y `:active` obligatorio en cada control (`landing.css:37`).
- **No copiar:**
  - 29 `backdrop-filter` en `landing.css` y vidrio en `auth.css` (:67, :90).
  - Auras con `blur(130px)` (`landing.css:160`) y `blur(140px)` (`auth.css:30`).
  - 6 eyebrows en `landing.html` y `au-eyebrow` (`base_auth.html:34`).
  - Degradados en `auth.css` (:110, :132).
  - 14 etiquetas en mayúsculas con tracking.
- **Acceso:** ver el cambio 2. En MoAI las 6 pantallas comparten tarjeta y CSS. En fastchat se reparten entre dos shells con aspecto distinto.
- **Deuda propia de fastchat que ya señala la skill:** 12 `eyebrow` y 28 "✓" en `landing.html`, y 12 degradados en `landing.css`.

## 6. Rendimiento e higiene

| Página (CSS / JS locales) | MoAI | fastchat |
|---|---|---|
| Interna (`base.html`) | 3,4 MB / 2,1 MB | 3,4 MB / 2,1 MB |
| Chat (`base_chat.html`) | no existe | 3,5 MB / 2,8 MB |
| Landing | 42 KB + Inter | 45 KB + 4 familias |
| Login | ~0,6 MB / 0,28 MB | ~4,0 MB / 0,85 MB + 14 CDN |

| Higiene en plantillas | MoAI (186) | fastchat (264) |
|---|---|---|
| Con bloque `<style>` | 16 | 34 |
| Con `{% static %}` | 0 | 27 |
| Atributos `style=""` | 220 | 946 |
| `!important` | 37 | 133 |
| Referencias a CDN | 28 | 69 |

- **Deuda compartida (no viene de MoAI):**
  - moment se carga tres veces (`templates/base.html:21`, `:514`, `:1556`; en MoAI, `:20`, `:474`, `:1443`).
  - ApexCharts, jsvectormap, `world.js` y los datos de demo `stock-prices.js` van en todas las páginas (`templates/base.html:502-505`; en MoAI, `:462-465`).
  - `icons.min.css` pesa 2,9 MB.
  - Las fuentes se cargan con `@import` dentro del CSS.
- **Error que MoAI ya corrigió y fastchat todavía tiene:** `templates/base.html:22` enlaza un `.js` como hoja de estilos. Esfuerzo bajo, riesgo nulo.
- **Cache busting:** MoAI usa `?v={{ version_css }}` en el CSS de core (`MoAI:templates/base.html:30-34`). Eso choca con la regla de fastchat (`?vX.Y` por archivo), así que no conviene adoptarlo sin cambiar antes la regla.
- **Restos de `<style>` en la plantilla base:** quedan en los dos (`templates/base.html:42-46` y `MoAI:templates/base.html:1588-1593`).

## Dónde fastchat ya está mejor

- **Tokens del chat:** son semánticos (primario, superficie, borde, texto, radio, sombra; `chat_layout.css:1-27`), y el tema por canal funciona redefiniendo variables (`chat_tema_canal.css:6-14`). El panel de MoAI no tiene nada equivalente. Es la base natural para `--fc-*` y para el color por empresa.
- **Espacio de trabajo de chat a medida** (`base_chat.html`). MoAI no tiene tiempo real.
- **Tours declarativos** por atributos (`data-tour-auto`, `data-tour-iniciar`), con progreso y estado "visto" guardado.
- **Landing sin vidrio ni blur:** 0 `backdrop-filter` frente a 29 en MoAI. Está más cerca de la dirección decidida, aunque le sobran los 12 degradados.
- **Copy en tuteo neutro.** MoAI usa voseo ("Cerrá", "volvé", "avisá"), que no hay que copiar.
- **Selector global de sesión** en la topbar.

## Pendiente de verificar

- No se renderizó nada, porque la regla prohíbe levantar servidores. Falta la revisión visual a 390 y 1440 px.
- Los pesos son sin compresión ni caché HTTP. La transferencia real será menor.
- El origen de `version_css` y de `ocultar_sidebar` en MoAI está en Python, fuera del alcance de lectura.
- No se sabe si MoAI usa `.topbar-logo-cliente` desde Python o JS.
- No se comprobó si sigue disponible `gitcdn.github.io`, que usa `templates/public/base.html:362`.

## Tokens aplicados

Fecha: 2026-11-26 (flujo A). Implementa los cambios 1, 3, 4 y 7 en los tres layouts internos. Verificado en `https://127.0.0.1:8444` a 390, 768 y 1440 px; capturas en `/home/fastchat/staging_diseno/capturas/flujo_a/{antes,despues}/`.

### Archivos y orden de carga

| Archivo | Dónde se carga | Qué contiene |
|---|---|---|
| `static/css/core/tokens.css?v1.0` | Los tres layouts, justo después del CSS de proveedor y antes del gancho `{% if tema_css_url %}` | Paleta `--fc-*`, mapeo a `--bs-*` y `--bs-btn-*`, colores del proveedor que estaban fijos (menú lateral, `.nav-tabs-custom`, select2) y `--chat-*` neutros |
| `static/css/core/interaccion.css?v1.0` | Los tres layouts | Esqueleto y error de modales, cabecera y pie de modal fijos, `touch-action` y respuesta `:active`, foco visible, `prefers-reduced-motion` |
| `static/css/core/armazon.css?v1.0` | `base.html` | Topbar, selector de sesión, menú y migas en celular y tablet; tamaños táctiles de 44 px y campos de 16 px |
| `static/css/core/base_lite.css?v1.0` | `base_lite.html`, en el mismo lugar del antiguo `<style>` | Las mismas reglas, sin comentarios; el fondo sale de `--fc-superficie-alterna` |
| `static/base_adicional.css?1.7` | `base.html` y `base_lite.html` | Badges heredados con tokens, paginación de `templates/paginacion.html`, tablas en celular, X blanca en las cabeceras oscuras de Rizz y las reglas que estaban en `<style>` de `base.html` |

### Variables que sobrescribe cada organización

Todas van en `:root` (la hoja del flujo D lo hace así). Los valores base coinciden con lo que deriva `core/tema_organizacion.py` para `#007b99` / `#5d6480`.

| Variable | Base | La consume |
|---|---|---|
| `--fc-accion` | `#007b99` | `--bs-primary`, `--bs-link-color`, `.btn-primary`, `.btn-outline-primary`, paginación activa, pills, checks, rango, progreso, lista activa, foco, menú lateral activo, opción resaltada de select2 |
| `--fc-accion-rgb` | `0, 123, 153` | `--bs-primary-rgb`, `--bs-link-color-rgb`, anillos de foco y sombras |
| `--fc-accion-hover` | `#006982` | hover y active de botones, hover de enlaces y de paginación |
| `--fc-accion-contraste` | `#ffffff` | texto sobre la acción |
| `--fc-accion-suave` | `#f0f7f9` | `--bs-primary-bg-subtle`, pestaña activa de `.nav-tabs-custom` |
| `--fc-secundario` | `#5d6480` | `--bs-secondary`, `.btn-secondary`, `.btn-outline-secondary` |
| `--fc-secundario-rgb` | `93, 100, 128` | `--bs-secondary-rgb` |
| `--fc-secundario-contraste` | `#ffffff` | texto sobre el secundario |

- Derivados con `color-mix()`: `--bs-primary-text-emphasis` (55 % acción + negro), `--bs-primary-border-subtle` (35 % + blanco), lo mismo para el secundario (su `-bg-subtle` es el tinte al 6 %), el hover del secundario (dentro de `@supports`; sin soporte queda igual al base) y los tintes claros del modo oscuro.
- Fijos, no van por organización: estados `--fc-exito`, `--fc-info`, `--fc-aviso`, `--fc-error` (cada uno con `-rgb`, `-hover`, `-texto`, `-suave`, `-borde`), neutros `--fc-texto`, `--fc-texto-suave`, `--fc-texto-tenue`, `--fc-superficie`, `--fc-superficie-alterna`, `--fc-lienzo`, `--fc-borde`, `--fc-borde-control`, `--fc-foco`, `--fc-sobre-estado`, radios, sombras, escala de espacio base 4 (`--fc-esp-1` a `--fc-esp-8`) y `--fc-tactil: 44px`.
- `--fc-marca: #00cdff` / `--fc-marca-contraste: #1f2937` quedan disponibles; en el panel solo se usan como acento sin texto (subrayado de `.nav-tabs`, que el proveedor fija con `!important`) y para el foco dentro de la cabecera oscura del modal. La opción activa del menú lateral (texto, ícono, barrita y fondo de la sección abierta) va desde el 2026-11-28 en el azul de los botones primarios (`static/css/core/menu_lateral.css`, ver `.ai/docs/perfiles.md` §15.1).

### Contraste de los pares definidos (WCAG 2.x)

| Texto | Fondo | Ratio | Uso |
|---|---|---|---|
| `#ffffff` | `#007b99` acción | 4,89 | botón principal, paginación activa, pills, badge `bg-primary` |
| `#007b99` | `#ffffff` / `#f7f9fb` lienzo | 4,89 / 4,63 | enlaces, `.text-primary`, borde de botón outline |
| `#007b99` | `#f0f7f9` acción suave | 4,51 | pestaña activa, menú lateral desplegado |
| `#ffffff` | `#006982` hover | 6,28 | hover y active |
| `#006982` | `#f4f6f9` alterna | 5,80 | hover de paginación |
| `#004454` emphasis | `#f0f7f9` | 9,91 | `.alert-primary` |
| `#1f2937` | `#00cdff` marca | 7,81 | reservado (marca como superficie) |
| `#ffffff` | `#5d6480` secundario | 5,83 | `.btn-secondary`, `bg-secondary` |
| `#5d6480` | `#ffffff` | 5,83 | `.btn-outline-secondary`, `.text-secondary` |
| `#ffffff` | `#4f556d` hover secundario | 7,36 | hover |
| `#333746` | `#f5f6f7` (secundario al 6 %) | 10,93 | `.alert-secondary` |
| `#5d6480` | `#f5f6f7` | 5,39 | `.text-secondary` sobre `.bg-secondary-subtle` (el tinte va al 6 %, como el suave de la acción, para que también cumpla con los secundarios de organización) |
| `#2b2d3b` texto | `#ffffff` / `#f7f9fb` | 13,63 / 12,91 | cuerpo |
| `#4f566e` texto suave | `#ffffff` / `#f7f9fb` | 7,27 / 6,89 | etiquetas, `--chat-text-secondary` |
| `#646c87` texto tenue | `#ffffff` / `#f7f9fb` / `#f4f6f9` / `#f3f3f3` | 5,20 / 4,93 / 4,81 / 4,69 | `.text-muted`, etiquetas e iconos del menú, iconos del topbar, `--chat-text-muted` |
| `#868ea4` borde de control | `#ffffff` / `#f7f9fb` | 3,27 / 3,10 | borde de campos, select2, checks (no texto, mínimo 3:1) |
| `#007b99` foco | `#ffffff` | 4,89 | contorno de foco de 2 px |
| `#ffffff` | `#157347` / hover `#12623c` | 5,87 / 7,40 | `.btn-success`, `bg-success` |
| `#157347` | `#ffffff` / `#f7f9fb` / su tinte 10 % | 5,87 / 5,57 / 5,10 | `.text-success`, badge suave |
| `#ffffff` | `#1d4ed8` / hover `#1942b8` | 6,70 / 8,36 | info |
| `#1d4ed8` | su tinte 10 % | 5,72 | badge suave |
| `#ffffff` | `#a65000` / hover `#8d4400` | 5,57 / 7,10 | aviso (también `bg-warning text-dark`, que pasa a blanco) |
| `#a65000` | `#ffffff` / su tinte 10 % | 5,57 / 4,85 | `.text-warning`, badge suave |
| `#ffffff` | `#c81e1e` / hover `#aa1a1a` | 5,74 / 7,31 | error |
| `#c81e1e` | su tinte 10 % | 4,86 | badge suave |
| `-texto` de cada estado | su `-suave` | 10,13 a 10,98 | alertas |
| `#6e1010` | `#fae8e8` | 10,19 | caja de error del modal |
| `#ffffff` (X) | `#2b2d3b` cabecera de modal | 13,63 | botón cerrar en `base.html` y `base_lite.html` (antes `#387561`, 2,3:1); en el chat la cabecera es blanca y queda la X del proveedor |
| Modo oscuro: `#1f2937` | `#4ade80` / `#60a5fa` / `#fbbf24` / `#f87171` / `#73b7c7` | 8,42 / 5,77 / 8,79 / 5,31 / 6,52 | rellenos de estado y `bg-primary` |
| Modo oscuro: esos colores como texto | `#202221` | 9,18 / 6,29 / 9,59 / 5,79 / 7,11 | `.text-*`, botones outline |
| Modo oscuro: enlace (45 % acción + blanco) | `#202221` | 8,33 | enlaces y `.btn-outline-primary` |

Pares que no cumplen y quedan fuera de los archivos de este flujo:

| Par | Ratio | Dónde |
|---|---|---|
| `#007b99` sobre `#f3f3f3` / `#f2f4f5` | 4,41 / 4,43 | encabezado y hover de fila en `static/base_tablas.css` |
| `#ffffff` sobre `#22C55E` | 2,28 | `--chat-primary` de WhatsApp (`static/css/whatsapp/chat_layout.css`) |
| `#ffffff` sobre `#E1306C` / `#1877F2` / `#FE2C55` | 4,34 / 4,23 / 3,68 | tema por canal (`chat_tema_canal.css`), sin tocar |

### Decisiones

- Los estados se oscurecieron para que el texto blanco que ya traen badges, botones y `.text-bg-*` cumpla. `bg-warning text-dark` y `bg-info text-dark` (unas 25 plantillas) pasan a texto blanco con el único `!important` nuevo de `tokens.css`, porque `.text-dark` también lo usa. Los `.bg-*` sólidos sin `bg-opacity` toman `--fc-sobre-estado`.
- Modo oscuro (el conmutador no persiste): los estados y `.text-primary` pasan a tintes claros con texto oscuro. `.text-primary` usa ahí un triplete fijo (`115, 183, 199`), así que con tema de organización no sigue su color en oscuro. Los campos en oscuro eran blancos con texto claro (`base_adicional.css` y `.input-group > .form-control { background: white }` del proveedor); ahora toman `--bs-secondary-bg`.
- `--chat-*`: se mapean solo los neutros (`--chat-bg`, `--chat-text-primary`, `--chat-text-secondary`, `--chat-text-muted`, `--chat-radius`) sobre `.chat-app-body`; `--chat-primary*`, burbujas y superficies cálidas siguen en `chat_layout.css` y el tema por canal sigue mandando (verificado con `canal-instagram`).

### Comportamiento nuevo del núcleo

- Modales: `ajaxVerModal` (y `verModalPost`, `verModalGet`, `verModalPostAjax`) y los enlaces `a.formmodal` / `a.detailviewmodal` abren en el acto con un esqueleto. Si falla (HTTP, red, `result: false`, sesión vencida) la ventana dice qué pasó y ofrece "Reintentar" o "Recargar la página" y "Cerrar". Las firmas no cambian y `pantallaespera()` sigue igual para sus 119 llamadas. Si el contenido llega después de abrir, se vuelve a emitir `shown.bs.modal` (jQuery y nativo) para que corran los inicializadores de `base_formulario_modal.html`. El "Guardar" de `#modalForm` queda deshabilitado mientras carga. Antes, un error dejaba el SweetAlert debajo del bloqueo de blockUI y la página quedaba inutilizable (capturas `antes/modal_error500_*`).
- Modales altos: cabecera y pie fijos con `position: sticky` (también el pie que trae `ajaxformmodal.html` dentro del cuerpo). No se hizo scrollable `.modal-body`, porque recortaría select2 y los menús.
- select2 dentro del modal: con `dropdownParent` en `#contentForm` funciona. `templates/base_formulario_modal.html` usaba el `.modal`, y con el modal desplazado el desplegable salía fuera de pantalla (formulario real de clientes a 390: −327 px antes de este trabajo). Ahora usa `.modal-content` (o el `.modal` si no lo hay) y abre dentro de la pantalla en 390, 768 y 1440. Los formularios usan fechas nativas (`type="date"`), que no se recortan.
- Capa táctil: `touch-action: manipulation`, respuesta `:active` y foco visible en los tres layouts. Los tamaños (botones, navegación, ítems de menú, paginación, campos y select2 de 44 px, campos a 16 px) solo en `base.html`, con `(pointer: coarse), (max-width: 767.98px)`; el chat y los editores de `base_lite.html` no cambian de tamaño porque no se pudieron revisar con datos. Con mouse en escritorio no cambia nada.
- Menú lateral: por debajo de 1200 px no se guarda su estado. Con `sidebar-storage.js` (en `assets_riz`, no se edita) el menú quedaba abierto en tablet, no se cerraba tocando fuera y se volvía a abrir en cada página. Esc lo cierra. El buscador de módulos pasa al menú por debajo de 1200 px, porque arriba filtraba un menú oculto.
- Topbar en celular: 72 px de alto, título visible y selector de sesión como icono de 44 px. Antes, `.wa-sesion-li { display: none }` perdía contra `.topbar-item` y el selector desbordaba la página a 727 px. El conmutador de tema se oculta por debajo de 576 px.
- Selector de perfil (flujo E): desde el 2026-11-28 va solo dentro del menú del avatar, en `base.html` y en `base_chat.html` (`seguridad/_selector_perfil.html` y `static/css/seguridad/selector_perfil.css`; ver `.ai/docs/perfiles.md` §7). En la barra superior no queda nada del perfil. "Administración" (`/admin`) solo aparece con `is_superuser` y `perfil_activo == 'administrativo'`. Verificado con los dos selectores y el buscador a 390, 768, 1024 y 1440 px, sin desborde.
- Migas y "Atrás" comparten fila. En táctil, los enlaces de las migas amplían su zona de toque con `::after` sin agrandar la fila. Tablas sin `.table-responsive` dentro de `.card-body` o `.tab-pane` se desplazan dentro de la tarjeta por debajo de 992 px.
- La barra de instalación PWA y el aviso de push se ocultan mientras hay un modal abierto: tapaban el pie del modal en celular.

### Pendiente

- Pantallas reales verificadas con el usuario de prueba (grupo Asesores): panel, conversaciones, conversaciones cerradas, clientes (listado y formulario en modal), notificaciones y perfil, a 390, 768 y 1440 px. Ese grupo no abre sesiones, campañas, pipeline, reportes ni configuración; esas piezas se probaron en un banco con el marcado de las plantillas (botones, badges, alertas, formularios, tabla, `paginacion.html`, selectores de sesión y de perfil, ocho flujos de modal). El "antes" del panel no es comparable: el panel nuevo del flujo E ya usa `tokens.css`.
- Los formularios cuyo pie no usa `.modal-footer` (por ejemplo `templates/crm/cliente/form.html`, que usa `d-flex justify-content-end`) no tienen pie fijo; basta con añadirles esa clase.
- `templates/paginacion.html` tiene un `<style>` propio; se corrige desde `base_adicional.css` con más especificidad. Conviene moverlo a `static/css/core/paginacion.css`.
- `static/assets_riz/js/sidebar-storage.js`: con `MIN_WIDTH_PERSIST = 1200` sobra el parche de `base.html`.
- Barra superior del chat: botones de 30 a 34 px (`chat_layout.css`). `selector_sesion_global.js` muestra textos en inglés.
