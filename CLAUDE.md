# CLAUDE.md — fastchat

## Project Overview

**fastchat** is a Django 4.2 monolithic SaaS for WhatsApp messaging. PostgreSQL 15 + Redis. Realtime chat runs over Django Channels (ASGI/Daphne); WhatsApp connectivity is dual-provider — a Node.js Baileys service for unofficial sessions, and Meta Cloud API for official ones.

## Tech Stack

- **Backend:** Python 3.9, Django 4.2.15, PostgreSQL 15, Redis (channel layer + cache), Daphne ASGI, Channels 4
- **Frontend:** Bootstrap 5 (`data-bs-*` API), jQuery, DataTables, SweetAlert2 (legacy syntax)
- **Auth:** Django session-based authentication; custom `AUTH_USER_MODEL = "autenticacion.Usuario"`
- **Environment:** virtualenv (activated via PyCharm), development server via PyCharm debug runner

## Apps

- `core/` — shared utilities: `ModeloBase` (soft-delete + auditing in `core/custom_models.py`), `ConsultasAjax` dispatcher (`core/ajax.py`), current-request middleware, validators (`core/validadores.py`)
- `autenticacion/` — `Usuario` (custom `AUTH_USER_MODEL`), login, profile, password recovery
- `seguridad/` — modules, groups, permissions, configuration, database backups, notifications
- `whatsapp/` — sessions, contacts, conversations, messages, campaigns, templates, tariffs, pipelines, analytics, traces; webhooks for Baileys + Meta; WebSocket consumers
- `crm/` — chatbot flow engine, AI endpoints, agent wizard, departments, training, Centro de IA (`/crm/centro-ia/`)
- `objetos/` — objetos y campos personalizados definidos en runtime (metadata + JSONB). Una sola vista atiende todas las entidades; ver `objetos/README.md`
- `automatizacion/` — motor de reglas transversal (evento → condiciones → acciones con espera persistida). Distinto del motor de flujos del chat; ver `automatizacion/README.md`
- `agents_ai/` — AI agents (consultor/resumidor/auditor), tool builder, vector store, providers
- `voz/` — voice AI (Piper TTS demo lives in `scripts/`)
- `meta/` — Meta-specific integration helpers
- `public/` — public-facing portal pages (uses `baseweb.html`)
- `area_geografica/` — country / state / city catalog

## Module Documentation

Deep-dive technical references for specific modules live under `.ai/docs/`. **Always read the relevant doc before touching the corresponding module** — they capture views, templates, JS, WebSocket flows, and business rules that aren't obvious from the code alone.

- `.ai/docs/funcionalidades.md` — **mapa completo de funcionalidades del producto**: todas las features, casos de uso y puntos de entrada (URL/vista) de cada app. Leer primero cuando la tarea requiera entender qué hace el sistema, qué existe ya o dónde vive una funcionalidad.
- `.ai/docs/estudio_gohighlevel.md` — **estudio competitivo y hoja de ruta de producto**: superficie completa de GoHighLevel (269 endpoints en 19 dominios + capa de producto), análisis de brechas contra fastchat, referencia de arquitectura de EspoCRM y Twenty para objetos custom, y plan por fases. Leer antes de proponer features nuevas o discutir prioridades de producto.
- `.ai/docs/fase_empresa.md` — **diseño de multiempresa**: modelo `Empresa` + `Membresia`, qué modelos llevan columna `empresa` y cuáles la heredan, cómo se resuelve la empresa activa (web, webhooks, consumers, crons), comando `poblar_empresas` para el traspaso de datos y plan 2a–2d. Leer antes de tocar permisos, alcance de datos o cualquier modelo raíz.
- `.ai/docs/perfiles.md` — **perfiles administrativo y cliente**: quién tiene cada perfil, cómo se resuelve y recuerda el perfil activo sin esquema (sesión + cookie firmada, `seguridad/perfiles.py`), qué pantallas son administrativas (trazas y diagnóstico incluidos), el menú por tipo (Mensajes y publicaciones, Analíticas, Planificador, Contactos y ventas, Campañas, Asistente IA y Ajustes en el perfil Normal; en el Administrador, solo administración con una sección por subtítulo de Plataforma, IA · Configuración e IA · Reportes incluidas: reglas en `seguridad/etapas.py`, scripts `scripts/reagrupar_menu_por_tipo.py` y `scripts/agregar_menu_configurar_ia.py`, `seed_modulos`), el interruptor Normal | Administrador, el inicio de cada perfil, las redirecciones por perfil (`secure_module`, `addData`, página para cuentas sin staff, el Administrador que abre una pantalla de cliente), los dos inicios de `/panel/` y su "Estado de servicios", y el plan de URLs por panel. Leer antes de tocar `secure_module`, el menú, el inicio o el login.
- `.ai/docs/tema_organizacion.md` — **colores de la app (plataforma y organización)**: el superusuario elige primario y secundario en Configuración del sitio → "Colores" y el dueño de una organización puede elegir los suyos en Perfil de empresa → "Colores" (precedencia organización → plataforma → plantilla). Cubre la hoja que redefine las variables de Bootstrap de la plantilla original sin tocar el vendor (`core/tema_plantilla.py`, puro, con textos AA), la resolución con caché (`crm/tema_resolucion.py`), la hoja `/crm/tema/<huella>.css`, `tema_css_url` y la muestra de la vista previa. Con los colores por defecto no se carga hoja. Leer antes de tocar los colores de la app o `static/assets_riz/`.
- `.ai/docs/configuracion_sitio.md` — **Configuración del sitio por pestañas y landing parametrizable**: pestañas de `/seguridad/configuracion/` y guardado por pestaña sin recargar, datos del landing en `ParametroSistema` (fotos WebP en `media/landing/`, botón de demo, estado de canales, testimonios; `seguridad/landing_config.py`), contexto de `landing.html` y parcial `_imagen.html`, permisos (solo superusuario en perfil administrativo). Leer antes de tocar la configuración del sitio o los datos del landing.
- `.ai/docs/conversaciones.md` — `whatsapp/conversaciones/` and `whatsapp/conversaciones-finalizadas/`: views, helpers, GET/POST actions, listing filters, partials, JS patterns, WebSocket consumers (`ChatConsumer`, `SessionRoomConsumer`), webhook → broadcast flow, 6h reactivation window, Meta template flow, and rules for adding actions/filters/panels/message types.
- `.ai/docs/asignacion_asesores.md` — single source of truth for **who attends** a conversation (the WhatsApp session via `PerfilSesionWhatsApp`, not departments), the assignment chain (`candidatos_ordenados`), workload + availability selection, flow notifications, and the traditional chatbot motor (`motor_flujo_chatbot.py`): accent-insensitive matching, re-show on invalid input, timeout→handoff, anti-rewind. Read before touching asesor assignment or the flow engine.
- `.ai/docs/instagram_comentarios.md` — social comments inbox (`ComentarioSocial`), the `instagram/` and `tiktok/` control-layer apps, and the multichannel roadmap.
- `.ai/docs/tiktok_integracion.md` — TikTok Business Messaging API plan (beta approval, OAuth, webhook).
- `.ai/docs/bodega_videos.md` — **Bodega de videos** (`/seguridad/bodega-videos/`, perfil Administrador, solo superusuario): videos demo y evidencias para la revisión de cada red (`VideoAutorizacion`, migración `seguridad` 0012), carpeta `media/videos_autorizacion/<32 hex>/` con enlace público no enumerable, límites de subida, acciones por `action`, scripts `agregar_menu_bodega_videos.py` y `registrar_videos_existentes.py`.
- `.ai/docs/linkedin_youtube.md` — **LinkedIn y YouTube por OAuth**: `ConfigOAuthRed` (tokens cifrados), `whatsapp/cuentas_oauth.py` (state, PKCE, hosts fijos, cuenta de otro equipo, renovación, revocación), apps `youtube/` y `linkedin/`, cuota compartida de YouTube, publicaciones y comentarios en vivo, menú y activación.
- `.ai/docs/equipos_marca.md` — **Equipos de marca (lote A)**: bases de especialistas de IA que el administrador arma en `/crm/equipos-marca/` y cada marca hereda en vivo y ajusta en `/crm/mi-equipo-de-marca/` (guía de voz, ajustes por especialista); modelos `EquipoMarca`, `ExpertoMarca`, `MarcaEquipo`, `AjusteExpertoMarca`, `RevisionEquipoMarca`, quién puede ajustar (dueño o supervisor, como quien aprueba en el Planificador), historial, importar y exportar, base inicial y menú por scripts.
- `meta/README.md` — what each file in the `meta/` Graph API package is for.
- `.ai/docs/propuesta_asistente_ia.md` — **propuesta para simplificar Asistente IA** (10-dic-2026): de 7 entradas a 2 (Asistente con pestañas y Automatizaciones con «Menús del chat» y «Reglas»), uso real en producción por módulo, motor en un solo camino, modos Apagado/Sugerir/Piloto automático y plan en lotes 0–7. Leer antes de tocar agentes, RAG, endpoints, flujos de chatbot o automatizaciones.
- `.ai/docs/historial_publicaciones.md` — **historial de publicaciones**: importación en segundo plano al conectar una cuenta o con "Traer historial" (`PublicacionImportada`, `SerieCuentaDia`, `ImportacionHistorial`), qué trae cada red, cupos, cron `importar_historial.py`, barra de avance y consulta paginada para Publicaciones.
- `.ai/docs/idioma_revision_meta.md` — **Español / English para la revisión de Meta**: cookie `idioma`, decorador `con_idioma` (sin LocaleMiddleware), `/idioma/<es|en>/`, selector, catálogos `<app>/locale/en/` compilados con babel, `TEXTOS_JS`/`fcT` para JavaScript y qué pantallas lo tienen. Leer antes de tocar textos de esas pantallas.

**Doc-sync rule:** whenever you create or modify a file inside `agents_ai/`, `whatsapp/`, `meta/`, `instagram/`, `tiktok/`, `cron_jobs/` or (future) `facebook/`, update the module's `.md` in the same change — the folder's `README.md` and/or the matching doc under `.ai/docs/`. If none exists yet, create it. A code change in those folders is not complete until its doc reflects it. **One `.md` per folder/module** — never one per `.py` file; document each script as a section inside the folder's single `README.md`.

## Forma de programar y guardias automáticas

Traídas de Softar el 2026-12-09. Antes de crear o cambiar un modelo, vista, URL o pantalla se leen las skills
`fastchat-forma-de-programar` (qué va en cada archivo, patrón `if action`, respuesta JSON única, `log()` en toda
escritura) y `fastchat-urls-y-menu` (diccionario de URLs; acceso y menú deciden **solo las tablas**: prohibido escribir
en el código listas de rutas, roles, renombres o entradas ocultas).

Las reglas se comprueban solas; si una guardia te frena, corrige el código, no la rodees:

- **`scripts/validar_estructura.py`** corre al editar (hook `PostToolUse`), en cada commit (`.githooks/pre-commit`) y
  en `core/test_estructura.py`. Revisa: más de una función en un `view_*.py`, `.delete()`, choices dentro de la clase,
  `FloatField`, `print`, `except: pass`, `accion` por `action`, modelos sin `ModeloBase`, acción POST que guarda sin
  `log()`, clave `mensaje`, `{% static %}`, `<style>`, estilos en línea, `btn-outline-*`, comentarios en
  plantillas/CSS/JS, CSS sin `?v`, degradados, migraciones o secretos en git.
- **`scripts/estructura_base.json`** es la deuda que existía al activarlo: una cuenta por regla y archivo; un archivo
  solo falla si supera su cuenta. Un asistente nunca la edita ni corre `--actualizar-base`; la regenera el dueño.
- **`scripts/guardia_ia.py`** (hook `PreToolUse`) niega leer o tocar secretos, editar o escribir migraciones, `git push`
  forzado, `reset --hard`, `--no-verify`, cambiar `core.hooksPath` y `runserver`/`makemigrations`/`migrate`/`flush`;
  pide aprobación humana para tocar las propias guardias.
- Cada clon activa los hooks de git una vez: `git config core.hooksPath .githooks`.

## Server & Background Jobs

- **Do not run the server yourself.** The developer uses PyCharm, or `restart_daphne.bat <port>` (Windows) / `restart_daphne.sh <port>` (Bash). Default port 8000.
- WebSocket routing lives in each app's `routing.py` (e.g. `whatsapp/routing.py`, `voz/routing.py`); ASGI entry is `fastchatdj/asgi.py`.
- Background scripts live in `cron_jobs/` (campaigns, scheduled messages, reconnect sessions, etc.) and one-off seeders / demos in `scripts/`. Treat them as cron-driven; do not invoke them.

## Ajax Dispatch Convention

`core.ajax.ConsultasAjax` (`/ajaxrequest/<accion>`) atiende solo consultas compartidas entre pantallas. El CRUD de una pantalla va en su vista, por `action` (skill `fastchat-forma-de-programar`), no en un endpoint aparte.

## How to Verify Your Changes

1. `python scripts/validar_estructura.py` — sintaxis y reglas de estructura; debe terminar sin violaciones nuevas
2. The developer runs the server manually via PyCharm and reviews results
3. If corrections are needed, the developer will communicate them explicitly

**Do not run the server or any Django management commands yourself.**

## Template Conventions

Templates follow a strict inheritance and naming structure:

```
templates/
├── base.html        # Authenticated layout (Bootstrap 5) — use for internal views
├── base_chat.html   # Chat workspace layout (DM Sans, shadcn-inspired CSS vars)
├── baseweb.html     # Public portal layout — use for public-facing views
└── <app>/
    ├── *_listado.html   # DataTables listing views
    ├── *_form.html      # Create/edit forms (modal or full-page)
    └── *_detalle.html   # Read-only detail views
```

**Static files:** Always reference assets with absolute paths (`/static/...`, `/media/...`). Never use the `{% static '...' %}` URL helper. Templates may still `{% load %}` other tag libraries (e.g. `templatefunctions`) — that's not the same thing.

```html
<!-- Correct -->
<link rel="stylesheet" href="/static/css/file.css">

<!-- Never do this -->
{% load static %}
<link rel="stylesheet" href="{% static 'css/file.css' %}">
```

**CSS — no inline styles in templates:** Never use `<style>` blocks inside templates. Instead, create a dedicated `.css` file under `static/css/<django-app>/` (where `<django-app>` is the Django app name the template belongs to, e.g. `regulated`, `seguridad`, `sitio`) and link it with an absolute path.

```html
<!-- Correct — template in the "estudiante" app -->
<link rel="stylesheet" href="/static/css/estudiante/mi_vista.css">

<!-- Never do this -->
<style>
    .mi-clase { ... }
</style>
```

Name the file after the template or feature it belongs to (e.g. `navbar.css`, `listado_servicio.css`). Run `git add static/css/<django-app>/<file>.css` immediately after creating it.

**CSS cache busting:** Every time you modify an existing `.css` file, increment the `?v` query string on its `<link>` tag in the template. Use a simple incremental version (`?v1.1`, `?v1.2`, `?v1.3`, …). If no version exists yet, add `?v1.0`.

```html
<link rel="stylesheet" href="/static/css/regulated/listado_servicio.css?v1.2">
```

Always check the current version in the template before incrementing.

**No comments in templates, CSS, or JS:** Never write comments in any file you create or modify. This applies to all comment syntaxes:

- HTML: `<!-- comment -->`
- Django templates: `{# comment #}`
- CSS: `/* comment */`
- JS: `// comment` and `/* comment */`

## Language & Copy

Todo texto visible para el usuario en views y templates debe estar en **español**: `titulo`, mensajes de alertas y SweetAlert, labels de botones, encabezados de columnas, mensajes de log, `messages.success/error`, strings de excepciones, copys de ayuda, badges, tooltips y `JsonResponse({'message': ...})`. Los nombres de variables backend se mantienen en español (`criterio`, `filtro`, `listado`, `usuarios`) — siempre fue la convención. Términos técnicos universales (push, URL, endpoint, service worker, API, Meta, WhatsApp) no se traducen.

Detalles y ejemplos en `.ai/docs/lenguaje.md`.

## Soft Delete

Models inherit from `ModeloBase` and use a `status` BooleanField for soft-delete. Deletions always set `filtro.status = False; filtro.save(request)` — never `.delete()`. List queries always filter by `Q(status=True)`. Never render `status` as a column, helper, or form field.

## File Uploads

Every `FileField`/`ImageField` must declare allowed extensions on the model via `FileExtensionValidator` and a size validator from `core/validadores.py` (`validate_file_size_2mb`, `validate_file_size_3mb`, `validate_file_size_20mb`, …). Validate on both `add` and `change` actions; infer allowed extensions from the model's `FileExtensionValidator`.

## Hard Rules

These apply to every task, no exceptions:

- **Never modify existing migrations** — create new ones only if explicitly instructed
- **Never run** `makemigrations`, `migrate`, `runserver`, or any management command
- **Never execute** `git commit`, `git push`, or any destructive git operation
- **Never read or modify** `credenciales.json` (the real credentials file at the repo root) or any other secrets file. `credenciales_template.json` shows the required keys.
- **Never auto-format or lint** — the developer handles code style verification
- **Run** `git add <file>` immediately after creating a new `.html`, `.css`, or `.py` file — never for existing or modified files
- **Grid** Always use the Bootstrap 5 grid system (`row` + `col-*` classes) for any multi-column layout — never use CSS Grid or custom Flexbox for structural grids, unless otherwise specified.

## Botones

Un solo sistema de botones en `static/css/core/componentes.css` (clase `fc-botones` en el `<body>` de `base.html`): primario azul, secundario gris y peligro rojo, siempre rellenos, en tamaño normal y pequeño, con densidad compacta en escritorio y 44 px táctiles en celular. Las pantallas de otros lotes se excluyen en `RUTAS_SIN_BOTONES_FC` (`core/funciones.py`). Excepción a la regla "sin degradados decorativos" (decisión del dueño, 27-nov-2026): el botón primario lleva un degradado sutil; el resto de la regla sigue vigente.

## Skills

Skills de Claude Code en `.claude/skills/<nombre>/SKILL.md` (adaptadas el 2026-11-26). Las guías de `.ai/skills/` y `.ai/agents/` siguen vigentes.

- `fastchat-forma-de-programar` y `fastchat-urls-y-menu` — cómo se programa y cómo se registran URLs, módulos y menú (ver «Forma de programar y guardias automáticas»).
- `impecable` — referencia para todo trabajo de UI (rediseño, pulido, auditoría) e incluye el checklist del restyle de la landing.
- `frontend-design` — fijar la dirección visual de una pantalla nueva antes de escribir CSS.
- `web-design-guidelines` — revisar plantillas/CSS y devolver hallazgos `archivo:línea`.
- `arquitecto-software` — diseñar cambios grandes antes de programar.
- `diseno-alta-gama` — criterio de agencia para que el landing, el acceso y las páginas públicas no se vean genéricos: diagnóstico, producto real encuadrado, ritmo y movimiento sobrio, sobre la plantilla original y con las fuentes y la escala cian del dueño.
- `diseno-apple` — método de interacción y tipografía (respuesta al presionar, resortes, interrupción, movimiento reducido, tracking y leading); sin translucidez ni vidrio en fastchat.
