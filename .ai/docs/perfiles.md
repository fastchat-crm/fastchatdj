# Perfiles administrativo y cliente

> **Cambio del 2026-12-09 (manda sobre todo lo que sigue):** el control de menú y acceso se portó de Softar y ahora
> solo mandan las tablas. Acceso a una pantalla: los módulos de los roles del usuario (`secure_module`,
> `core/funciones_menu.py`); el perfil activo no bloquea nada. Menú: secciones (`ModuloGrupo.perfil`) y módulos
> (`Modulo.perfil`, campo nuevo: Cliente, Administrador o Ambos) del perfil activo, con el nombre y el orden guardados.
> Ya no existen la lista fija `PANTALLAS_SOLO_ADMINISTRATIVAS`, el cambio automático de perfil al abrir una pantalla,
> la pantalla «Cambia de perfil», el menú armado por `seguridad/etapas.py` (renombres, entradas ocultas, agrupar por
> red) ni la confirmación 409 al guardar una sección. El perfil solo cambia con el interruptor. Las secciones de este
> documento que describen esas reglas quedan como historia. Requiere `makemigrations seguridad` + `migrate` por el
> campo `Modulo.perfil`.

> Fecha: 2026-11-26. Estado: implementado en la copia de trabajo, sin cambios de esquema.
> Pedidos del dueño: "dos perfiles administrativo y cliente", "separar bien las URLs como los
> paneles", "perfil cliente sencillo, redireccionamientos, estados de servicios on", "aplicar perfil
> cliente para el usuario admin"; luego, "separar los módulos de traza y configuraciones generales,
> porque al cliente no le interesa mucho eso" y "son como 3 etapas: planificación, publicación y
> seguimiento/chat" (el menú pasó después a ir por tipo, §8). Modelo de referencia: MoAI (`core/funciones.obtener_perfil_activo`,
> `seguridad/view_index_cli.py`), adaptado sin el campo `Modulo.perfil` que allí exige migración.

## 1. Quién tiene cada perfil

| Perfil | Quién | Qué ve |
| --- | --- | --- |
| Cliente | Todo usuario autenticado con staff | Su equipo: el inicio en tres etapas (Planificación, Publicación, Seguimiento) y el menú por tipo (Mensajes y publicaciones, Analíticas, Planificador, Contactos y ventas, Campañas, Asistente IA y Ajustes, §8). Sin la sección "Plataforma" ni las pantallas administrativas (§3). |
| Administrativo | Superusuarios y miembros del grupo `Administrador` (`GRUPO_ADMINISTRACION`, el mismo nombre que crea `seed_modulos`) | Un menú solo de administración, con el resumen de la plataforma como inicio (§15). Las pantallas de cliente le siguen abiertas: al abrir una, el perfil pasa a Normal. |

- Quien tiene el administrativo tiene también el cliente ("aplicar perfil cliente para el usuario
  admin") y cambia entre ambos con el selector "Perfil activo" del menú del avatar (§7).
- `PerfilAdministrativo` **no** define el perfil: en producción lo tienen 15 usuarios, casi todos
  asesores del grupo `Asesores`. Sigue decidiendo, como antes, si `addData` arma el menú.
- Datos de producción al 2026-11-26 (solo conteos): grupo `Administrador` 2 usuarios (ambos
  superusuarios), `Asesores` 17 (es `ID_GRUPO_CLIENTE`, el que recibe el registro público), 3
  superusuarios en total. Tienen perfil administrativo 3 usuarios.
- Cuentas sin staff (las crea así el registro público): no tienen panel; ven la página "sin acceso"
  (§4).

## 2. Perfil activo (`seguridad/perfiles.py`)

- `perfiles_de(usuario)` → `('cliente',)` o `('cliente', 'administrativo')`.
- `perfil_activo(request)` → el valor de `request.session['perfil_activo']`; si falta o ya no es
  válido, la última elección guardada en la cookie; si tampoco, **cliente**. Todo valor se valida
  contra `perfiles_de`, así que un cliente no activa el administrativo ni con una cookie firmada
  válida, ni editando la sesión, ni por POST. Se memoriza en el request.
- Cookie `fc_perfil`: firmada (`set_signed_cookie`, sal `seguridad.perfiles`), valor
  `<id_usuario>:<perfil>`, 180 días, HttpOnly, SameSite=Lax, Secure bajo HTTPS. El id evita que otro
  usuario del mismo navegador herede la elección. Sobrevive al cierre de sesión a propósito.
- Cambio: `POST /seguridad/perfil-activo/` (`seguridad/view_perfil_activo.py`) con `perfil` y `next`.
  Valida el perfil, escribe la cookie, deja rastro en `LogEntry`
  ("Cambió al perfil …") y redirige a `next` solo si es una ruta local (`destino_seguro`); al pasar a
  cliente nunca vuelve a una pantalla administrativa. GET responde 405.
- Suplantación (`/seguridad/cambiar-sesion/`): el usuario suplantado resuelve su propio perfil (la
  cookie del administrador lleva otro id y se ignora).

## 3. Qué pantallas son administrativas

`es_ruta_administrativa(ruta)` compara por prefijo contra la unión de:

1. Las URLs de los módulos activos de las secciones activas con **perfil Administrador**
   (`ModuloGrupo.perfil = 'administrativo'`, desde el lote secciones_admin_1 del 2026-12-08; antes, por el nombre
   "Plataforma"), leídas de `Modulo`/`ModuloGrupo` y cacheadas 60 s (`CLAVE_CACHE_RUTAS`). Poner un módulo en una de
   esas secciones lo vuelve administrativo sin tocar código. La migración `seguridad/0015_modulogrupo_perfil` agrega el
   campo (por defecto `cliente`) y marca Plataforma como `administrativo`, así que las rutas no cambiaron.
2. `PANTALLAS_SOLO_ADMINISTRATIVAS`, el **piso de seguridad** (decisión del dueño, 2026-12-08): no arma ningún menú,
   solo dice qué rutas nunca son de cliente. Las secciones de Administrador pueden sumar rutas, nunca quitar una del
   piso. Con su motivo:
   - Muestran u operan datos de **toda** la plataforma: configuración del sitio, credenciales de la
     app de Meta, términos, roles y menú, auditoría, empresas, respaldos de la base, correos masivos,
     push a todos, usuarios y clientes (`/autenticacion/usuario|personas/`), catálogos geográficos,
     tarifas Meta, industrias, actividades económicas y el registro crudo de webhooks de Meta
     (`/whatsapp/meta/webhook-hits/`, que además exige superusuario en sus tres vistas).
   - Trazas y diagnóstico técnico (pedido del dueño): trazas de mensajes e IA (`/whatsapp/trazas/`),
     trazas del cotizador (`/cotizador/traza/`, `/cotizador/api/traza/`) y monitoreo de webhooks de
     cada red (`/whatsapp|instagram|facebook|tiktok/monitoreo/`).
   - (Hasta el 2026-12-06 también `/crm/endpoints_api/`. Desde entonces es del cliente: Asistente IA ›
     Conexiones con otros sistemas (API), con dueño por organización y secretos cifrados;
     ver `crm/view_endpoint_api.py` y `crm/permisos_departamento.endpoints_visibles`.)

`/seguridad/documentacion/` está en el piso desde el 2026-12-08 (antes era administrativa solo por estar en
"Plataforma"): toda pantalla de las secciones de Administrador queda cubierta por el piso. El diagnóstico
por sesión (registro de webhooks y diagnóstico Meta, dentro de `/whatsapp/sesiones/`) sigue en el
perfil cliente: está limitado a la sesión propia.

## 4. Menú y redirecciones

- **Menú** (`core/funciones.addData`): en perfil cliente `modulos_visibles` quita de `modulos_id` las
  pantallas administrativas y se excluye la sección "Plataforma". Los permisos por grupo
  (`GroupModulo`) no cambian. `addData` deja en el contexto `perfil_activo`, `perfiles_usuario` y
  `seccion_administrativa` (el nombre de Plataforma en el perfil administrativo, `''` en el cliente: el menú pinta
  el rótulo "Administración" antes de esa sección, §8.2).
- **Cuentas sin staff** (las crea así el registro público, `public/view_registro.py`): `secure_module`
  les muestra `seguridad/sin_acceso.html` (403, sobre `base_lite.html`, sin menú): "Tu cuenta todavía no
  tiene acceso al panel", cómo pedirlo (correo y teléfono de la configuración del sitio) y "Cerrar
  sesión". Vale para `/`, `/panel/` y cualquier pantalla protegida; POST y AJAX reciben 403 JSON. Antes
  entraban en un bucle `/` → `/` (ERR_TOO_MANY_REDIRECTS). Decisión del dueño: no se les abre el panel;
  él decide después a quién habilitar.
- **`secure_module`** llama después a `respuesta_por_perfil(request)`, incluso para superusuarios:
  - perfil cliente + ruta administrativa + usuario con los dos perfiles, en un GET de página completa
    (`es_pagina_completa`) → `pasar_a_administrativo`: el perfil pasa a Administrador solo en la sesión, la pantalla
    se abre y sale el aviso "Cambiaste al perfil Administrador para abrir «Pantalla»" (pedido del dueño, 2026-12-05);
    en otro GET (sin las cabeceras Sec-Fetch) → pantalla `seguridad/perfil_requerido.html` (403) con el botón
    "Cambiar a administrativo y abrir";
  - lo mismo sin perfil administrativo → vuelve a `/panel/` y el inicio muestra el aviso
    "«Pantalla» es de la administración de la plataforma…" (clave de sesión `perfil_aviso`);
  - POST o AJAX → `403 {"error": true, "result": false, "message": …, "to": "/panel/"}`.
- **Inicio**: `/` y `/panel/` abren el inicio del perfil activo. Antes, un usuario staff que entraba
  por `/` veía "No tienes acceso.". El inicio se ejecuta fuera del `try` de `secure_module`: si falla,
  da error 500 en vez de redirigir a `/` en bucle.
- **Regreso de una suplantación** (`/seguridad/regresar-sesion/`): el destino también pasa por
  `destino_seguro`.
- **Login** (`public/view_login.py`) y registro (`public/view_registro.py`): `next` solo se respeta si
  es una ruta local (antes se aceptaba cualquier URL). Sin `next`, el JS del login va a `/`, que es el
  inicio del perfil activo; la primera vez, cliente.

## 5. Inicio cliente (`seguridad/index_cli.html`)

Datos en `seguridad/funciones_inicio.py`. Alcance: **solo** las sesiones del equipo del usuario
(`permisos_sesion.sesiones_del_usuario`: dueño o miembro, pausadas incluidas), también para el
superusuario en perfil cliente.

- **Aviso arriba** si algún canal está desconectado, con error o sin terminar de conectar, o si la
  conexión por QR que usa el equipo no tiene señal: enlaza a "Estado de tus servicios". Un canal
  pausado no cuenta (es intencional).
- **Tres etapas** (`etapas_del_cliente`, definición en `seguridad/etapas.py` → `ETAPAS_INICIO`). Solo
  aparece una etapa si el usuario tiene en su menú al menos una de sus pantallas: un asesor ve solo
  Seguimiento. Cada etapa trae lo pendiente, una acción principal y hasta cuatro enlaces más.
  - **Planificación**: perfil de la marca (el propio, el mismo que abre "Perfil de empresa":
    completo, o qué falta entre nombre, descripción y público objetivo) y plantillas de Meta de las
    sesiones Meta del equipo (rechazadas, en revisión, aprobadas). Acción: completar el perfil si
    falta algo, revisar plantillas rechazadas, o "Definir tu público".
  - **Publicación**: campañas del equipo programadas (con la próxima), enviándose, pausadas o con
    errores, y borradores. Acción: "Revisar campañas con problemas" o "Crear una campaña".
  - **Seguimiento**: conversaciones abiertas (`sin_expirar`, sesiones activas), sin asignar y
    asignadas a ti, con el mismo alcance por rol que el inbox (dueño o supervisor: todas; asesor: las
    suyas y las sin asignar), en una sola consulta agrupada por canal, más la bandeja de cada red.
    "Por vencer la ventana de 24 h" reutiliza `conversaciones_por_caducar_por_sesion` y solo aparece
    con sesiones Meta (2-3 consultas por sesión Meta). Acción: "Responder conversaciones", en la bandeja
    unificada `/conversaciones/` si el usuario la tiene, si no en la de WhatsApp.
  - El módulo de contenido con IA todavía no existe: Planificación queda corta a propósito.
- **Estado de tus servicios**: por canal (WhatsApp, Instagram, Facebook, TikTok), cada cuenta con su
  estado (conectado, sin terminar, desconectado, con error, pausado), última conexión y calidad baja de
  Meta. "Reconectar"/"Reactivar"/"Terminar de conectar" solo para el dueño de la sesión y si el
  tablero de sesiones está en su menú (WhatsApp enlaza con `?criterio=` para mostrar esa tarjeta); un
  miembro ve "Avisa al responsable del canal". Un canal sin cuentas aparece solo si está activo en la
  configuración y el usuario puede conectarlo. Asistente de IA: canales activos con `modo_bot` ia o
  híbrido y agente activo. Conexión por QR: `node_esta_vivo()` (caché 30 s), visible si el equipo usa
  Baileys o puede conectar por QR.
- Costo medido contra la base de producción, sin contar `addData`: 2-3 consultas para servicios y
  Seguimiento (12-20 ms sin sesiones; 130 ms la primera llamada con 5 sesiones); Planificación y
  Publicación suman 1-2 consultas cada una, solo si el usuario tiene esas pantallas.

`whatsapp/capacidades.py` no se usa en el inicio: ante un fallo de caché consulta a Node con 3 s de
espera, demasiado para una portada.

## 6. Inicio administrativo (`seguridad/index_adm.html`)

- **Estado de servicios**: base de datos (`SELECT 1`, siempre en vivo), Redis (ping, si
  `CACHES_REDIS`), pasarela Node (`GET /health` + latido), Apache Tika (`/version`, si está activo en
  la configuración), Weaviate (`/v1/.well-known/ready`) y la API de Meta (alcance HTTP). Cada chequeo de
  red tiene 1,5 s de espera, corre en paralelo (`ThreadPoolExecutor`, sin tocar el ORM en los hilos) y
  queda 60 s en caché; "Comprobar de nuevo" (`/panel/?revalidar=1`) la limpia. Sin `systemctl` ni
  comandos del sistema. Medido: 110 ms sin caché, 8 ms con caché. De Tika solo se muestra "Responde":
  su URL es editable en la configuración y la respuesta no debe servir para leer URLs internas.
- **Resumen de la plataforma** (caché 60 s): usuarios activos, administradores y nuevos de la semana;
  canales conectados, con problema, sin terminar y pausados; equipos con canales; conversaciones
  abiertas y sin asignar; mensajes de 24 h. Procesos programados con fallos desde ayer
  (`CronLogEjecucion`, 1,9 millones de filas sin índice por fecha: ~120 ms, caché 5 min).
- **Administración**: `ACCESOS_ADMINISTRATIVO` filtrados por el menú.

## 7. Selector de perfil (2026-11-27, en el menú del avatar desde el 2026-11-28)

- Pedido del dueño (2026-11-28, con el lote ya publicado): "eso va en el dropdown, no ahí". El selector salió de la
  barra superior y volvió al menú desplegable del avatar, donde estaba antes: en `templates/base.html` debajo de
  "Perfil" (sección Cuenta) y en `templates/base_chat.html` debajo de "Dashboard". En la barra superior no queda nada
  del perfil (tampoco un punto en el avatar).
- `seguridad/_selector_perfil.html` con `static/css/seguridad/selector_perfil.css`: sección "Perfil activo" con dos
  ítems de menú, "Normal" y "Administrador". El activo lleva `active`, `aria-current="true"`, un check y resaltado
  azul (texto `--fc-btn-primario` sobre `#eff6ff`; en modo oscuro `#60a5fa` sobre `#212c41`; los dos pasan 4,5:1), sin
  el celeste de la plantilla ni bordes. Cada ítem manda su `perfil` por POST con CSRF a `/seguridad/perfil-activo/`
  con `next` = la pantalla actual (`request.get_full_path`): si se puede abrir en el perfil elegido se queda en ella;
  si no, va al inicio de ese perfil (`perfiles.inicio_de`) con un aviso. El activo también envía (en una
  pestaña vieja vuelve a fijar ese perfil). Sale solo si el usuario tiene los dos perfiles. En celular los ítems miden
  44 px de alto.
- `base_lite.html` no tiene barra superior (pantallas sin menú: "sin acceso", editor de flujos), así que no lo lleva.
- `seguridad/_cambio_perfil.html` sigue en `index_adm.html` e `index_cli.html`, que hoy no usa ninguna vista.

## 8. Menú por tipo (2026-11-27)

Pedido del dueño: ordenar el menú "por lo que son las cosas y no por etapas" ("en un grupo poder identificar
conversaciones, publicaciones, reels, historias… y otro para las conexiones") y "lo de administrador va aparte".
Reemplaza al menú por etapas (Planificación, Publicación, Seguimiento, Ajustes y Plataforma, 2026-11-26). El inicio
del cliente sigue por etapas (`etapas.ETAPAS_INICIO`, iconos en `etapas.ICONOS_ETAPAS`).

### 8.1 Reglas (`seguridad/etapas.py`)

`seccion_de_url(url)`: primero, si la URL es administrativa (§3) va a **Plataforma**; si no, gana la primera
sección de `SECCIONES_MENU` con un fragmento contenido en la URL. Orden del menú (`etapas.ORDEN`): Panel (enlace
fijo de `base.html`), las siete secciones de cliente y, solo en el perfil Administrador, el rótulo
"Administración" y Plataforma. El orden de `SECCIONES_MENU` solo decide qué regla gana: Analíticas y Planificador van
antes que Mensajes y publicaciones para que `/publicaciones/resultados/` y `/publicaciones/planificador/` no los tome
`/publicaciones/`. Menú del 2026-12-05 (decisión del dueño): reemplaza a Mensajes, Contenido y Conexiones.

| Sección | Icono | Entradas (en este orden) | Fragmentos |
| --- | --- | --- | --- |
| Mensajes y publicaciones | `fa-comments` | Conversaciones (0), Reglas de comentarios de Instagram y Facebook (2 y 3), Respuestas automáticas (3, la pone `scripts/unificar_menu_respuestas_automaticas.py`), Publicaciones (4), Reels, Videos, Historias (5 a 7, ocultas: pestañas de Publicaciones), Comentarios (8; `scripts/mover_menu_comentarios.py`) | `/conversaciones`, `/respuestas-automaticas/`, `/reglas-comentarios/`, `/publicaciones/`, `/comentarios/` |
| Analíticas | `fa-chart-line` | Resultados por red (0), Analítica de mensajes (1; en la base, "Analytics"), Supervisión (2) | `/whatsapp/analytics/`, `/whatsapp/supervision/`, `/publicaciones/resultados/` |
| Planificador | `fa-calendar-days` | Planificación de contenido (0), Generar con IA (0, después del Planificador; módulo propio `/publicaciones/generar-con-ia/` desde el 2026-12-10, `scripts/agregar_menu_generar_con_ia.py`), Conexión de redes sociales (1; las cuentas por red, 2, no se listan), Guías de uso (las cinco guías, 3 a 7, §8 más abajo), Horarios de atención (7, oculta) | `/publicaciones/planificador/`, `/sesiones/`, `/whatsapp/centro/`, `/instagram/centro/`, `/facebook/centro/`, `/tiktok/centro/`, `/crm/centro/`, `/whatsapp/horarios/` |
| Contactos y ventas | `fa-address-book` | Pipeline de ventas, Contactos, Citas (desde el 2026-12-06; Clientes, Segmentos y Etiquetas, pestañas de Contactos hasta el 2026-12-10, ahora solo en el menú) | `/contactos/`, `/whatsapp/contacto/`, `/crm/cliente/`, `/pipeline/`, `/agenda/citas/`, `/whatsapp/segmentos/`, `/whatsapp/etiquetas/`, `/cotizador/` |
| Campañas | `fa-bullhorn` | Campañas masivas, Secuencias, Enlaces a WhatsApp, Plantillas de WhatsApp, Resultados de pauta, Pauta con IA | `/whatsapp/campanas/`, `/whatsapp/secuencias/`, `/whatsapp/enlaces/`, `/whatsapp/plantillas/` |
| Asistente IA | `fa-robot` | Constructor con IA, Entrenamiento IA, Crear agente (rápido), Conocimiento RAG, Flujos chatbot, Automatizaciones | `/crm/constructor/`, `/crm/entrenamiento`, `/crm/rag/`, `/crm/departamentos_chatbots/`, `/automatizacion/` |
| Ajustes | `fa-sliders` | Perfil de empresa, Configuración de agenda, Objetos personalizados | `/crm/perfil_empresa/`, `/agenda/configuracion/`, `/objetos/` |
| Plataforma | `fa-server` | administrativo (§3), con los subtítulos de §13 | `PANTALLAS_SOLO_ADMINISTRATIVAS` y lo que ya esté en "Plataforma" |

Una URL que ninguna regla cubre queda sin sección: el script se niega a aplicar hasta agregarla aquí. Los nombres de
las entradas no cambian (en el perfil Normal se les quita la red: "Reglas de comentarios Instagram" se lee
"Reglas de comentarios" bajo el subtítulo Instagram).

- **Reels, Videos e Historias** (`etapas.ENTRADAS_CONTENIDO`): `Modulo` propios con URL
  `/publicaciones/todas/reels|videos|historias/` (la regex de `fastchatdj/urls.py` acepta `todas` y el tipo; con
  una sola red, la vista redirige a la de esa red). No dan acceso nuevo: `secure_module` compara por prefijo y
  `/publicaciones/` ya cubre esas rutas, la vista unificada no usa `secure_module` sino la pantalla por red de cada
  red (`bandeja.con_guardia`), y el script los da solo a los roles que tienen `/publicaciones/`. En el perfil
  Normal son entradas multirred con las redes que entregan ese tipo (`ENTRADAS_MULTIRED`, igual a
  `whatsapp.publicaciones_unificadas.SEGMENTOS_DE_RED`): Reels con Instagram, Facebook o YouTube; Videos, además
  con LinkedIn; Historias, con Instagram o Facebook.
- **Planificación de contenido** (`etapas.ENTRADA_PLANIFICADOR`, 2026-11-27): `/publicaciones/planificador/`, orden 0,
  primera entrada de la sección Planificador desde el 2026-12-05 (antes "Planificador", orden 4 en Contenido). El rótulo
  lo pone `RENOMBRES_MENU` aunque la base diga "Planificador", y `ENTRADAS_PRIMERAS` la pinta antes que "Conexión de
  redes sociales". No es un tipo de la vista unificada (por eso no va en `ENTRADAS_CONTENIDO`) ni da acceso nuevo
  (`secure_module` y el prefijo `/publicaciones/`). Multirred con Instagram o Facebook. En producción lo agrega
  `scripts/agregar_menu_planificador.py` (vista previa, `--aplicar` con respaldo, `--revertir`); `seed_modulos` lo
  crea en instalaciones nuevas. Ver `.ai/docs/planificador_contenido.md`.
- **Menú del 2026-12-05** (decisión del dueño): Mensajes y Contenido se juntan en Mensajes y publicaciones; Analytics
  («Analítica de mensajes», `RENOMBRES_MENU`) y Supervisión salen de Mensajes y Resultados por red
  (`etapas.ENTRADAS_RESULTADOS`) de Contenido hacia Analíticas; Planificador reemplaza a Conexiones y suma la
  Planificación de contenido. Resultados de pauta sigue en Campañas y Plataforma no cambia. Ningún permiso cambia. En
  producción lo aplica una corrida de `scripts/reagrupar_menu_por_tipo.py` (§8.3): crea las tres secciones, mueve las
  entradas, pone el orden de `seed_modulos` y desactiva (sin borrar) Mensajes, Contenido y Conexiones, que quedan vacías;
  `--revertir` las devuelve. `scripts/agregar_menu_resultados.py` y `scripts/agregar_menu_planificador.py` ponen su
  entrada en la sección que dice `seccion_de_url` si existe (si no, junto a `/publicaciones/`).
- **Equipos de marca** (`etapas.ENTRADA_EQUIPO_MARCA` y `ENTRADA_EQUIPOS_ADMIN`, 2026-11-27): `/crm/mi-equipo-de-marca/` ("Mi marca y mis agentes de contenido") en Asistente IA y
  `/crm/equipos-marca/` en Plataforma › IA de la plataforma (administrativa). A diferencia del Planificador, ninguna cuelga de un
  permiso existente: las agrega `scripts/agregar_menu_equipos_marca.py`. Ver `.ai/docs/equipos_marca.md`.
- **Constructor con IA** (`etapas.ENTRADA_CONSTRUCTOR`, 2026-12-02): `/crm/constructor/` ("Constructor con IA"), orden 0,
  primera entrada de Asistente IA. No cuelga de ningún permiso existente: la agrega `scripts/agregar_menu_constructor.py`
  (vista previa, `--aplicar` con respaldo, `--revertir`) a los roles que ya tienen `/crm/entrenamiento/`. Su consola
  es la pestaña "Constructor con IA" de Configurar IA › Parámetros y límites (solo el Administrador). Ver
  `.ai/docs/constructor_ia.md`.
- **Contactos y ventas** (pedido del dueño, 2026-12-06: "está como que mucho, y prioriza el pipeline de ventas"): solo
  código, sin tocar la base. `ENTRADAS_PRIMERAS` suma Pipeline de ventas, Contactos y Citas (el orden vale dentro de cada
  sección: Planificador sigue igual). Clientes, Segmentos y Etiquetas (`etapas.PESTANAS_FUERA_DEL_MENU`) no se pintan
  cuando el usuario ve "Contactos" (como las cuentas por red con "Conexión de redes sociales"); sin ella siguen en el
  menú para no quedar fuera de alcance. Conservan permiso, URL y miga de pan. El árbol de módulos las muestra como
  "Pestaña de Contactos". Pruebas: `seguridad/test_menu_contactos_ventas.py`.
  **2026-12-10** (pedido del dueño: "unos tabs que nada que ver, ya está en el menú lateral"): desde el 2026-12-09 el menú
  sale de las tablas (`core/funciones_menu.py`) y las cuatro pantallas están en él, así que se quitó la barra de pestañas
  común (parcial `whatsapp/contactos/_pestanas.html`, hoja `contactos_pestanas.css` y etiqueta `pestanas_contactos`) de
  Contactos, Clientes, Segmentos y Etiquetas. El título queda solo en la barra superior (`titulo`/`descripcion` de la
  vista): Segmentos, Etiquetas y Citas ya no repiten su nombre en un H4, solo el conteo. Citas conserva sus pestañas
  propias Listado y Calendario, ahora como `card-header-tabs` dentro de la tarjeta, como en la plantilla original.
- **Entrada activa**: `presentar_entradas_menu(..., ruta)` marca `activo_menu` solo en la entrada visible de URL
  más larga que cubre la ruta, y `ruta_del_menu` cuenta `/publicaciones/<red>/<tipo>/` como la entrada de ese tipo.
  En `/publicaciones/instagram/reels/` se marca Reels y no también Publicaciones; en `/crm/entrenamiento/wizard/`,
  solo "Crear agente". `base.html` usa `modulo.activo_menu` en vez de `ruta_val|startswith:modulo.url`.
- **Bandeja**: la fila de la bandeja única que enlaza Conversaciones y Comentarios se rotula "Mensajes", como la
  sección (`whatsapp/bandeja.py`, `AREA`).
- **Guías de uso** (`etapas.GUIAS_USO`, pedido del dueño del 2026-11-28: "debería salir todas las guías de uso; solo
  sale WhatsApp"): una sola entrada de Conexiones, sin subtítulo de red y visible con cualquier red conectada
  (`red_de_url` devuelve None para las cinco). Abre una pantalla con una pestaña por guía (WhatsApp, Instagram, Facebook,
  TikTok y CRM e IA; `whatsapp/view_centro.py`, `PESTANAS` y `guias_disponibles`): solo las guías que el rol puede abrir,
  con la misma regla de `secure_module`. Cada guía conserva su `Modulo`, su permiso y su URL
  (`/whatsapp/centro/`, `/instagram/centro/`, `/facebook/centro/`, `/tiktok/centro/`, `/crm/centro/`), que abre su
  pestaña; al cambiar de pestaña la barra de direcciones pasa a esa URL (`static/js/whatsapp/centro.js`). El menú pinta
  como "Guías de uso" la primera guía de red que el usuario ve (`GUIAS_DE_RED`, en ese orden) y no lista las demás; la
  del CRM e IA nunca es la entrada (`ENTRADAS_OCULTAS`), así que un rol que solo tenga esa no ve la entrada. En las
  cinco, el menú marca esa entrada y el título y la miga dicen "Guías de uso": los pone la vista (`_render_centro`), no
  `NOMBRES_MENU`, porque `addData` cambia con ese diccionario el título de lo que se pinte en la ruta y el aviso 403
  de quien no tiene la guía debe seguir titulándose "Sección fuera de tu perfil". En celular las pestañas se parten en
  filas (dos desde 360 px de ancho) en vez de deslizarse, para que las cinco queden a la vista. En la base, los nombres de
  `RENOMBRES_GUIAS` (pantallas de permisos, solo módulos activos) y el paso de `/crm/centro/` de Asistente IA a
  Conexiones los hace `scripts/unificar_menu_guias.py` (vista previa, `--aplicar` con respaldo en
  `/home/fastchat/respaldos/menu/`, `--revertir`); la vista previa avisa de los roles que tienen la guía del CRM e IA y
  ninguna entrada visible de Conexiones, que después del traslado verían esa sección vacía. Sin correrlo el menú ya
  queda bien y solo la pestaña CRM e IA, abierta por su URL, deja el menú en Asistente IA. Pruebas:
  `whatsapp/test_guias_unificadas.py` y `scripts/test_unificar_menu_guias.py`.

### 8.2 Rótulo "Administración" (`templates/base.html`)

Desde el 2026-11-27 (§15) el perfil Administrador ya no recibe Plataforma como una sección: el menú entero es de
administración y el rótulo "Administración" reemplaza a "Menu" arriba. `addData` deja `seccion_administrativa` vacío en
los dos perfiles; la plantilla conserva la regla para cualquier contexto que la pida. Antes: `addData` dejaba
`seccion_administrativa = SECCION_ADMINISTRATIVA` en el perfil Administrador y `''` en el Normal
(donde además se excluye la sección). El bucle del menú pinta, antes de esa sección,
`<li class="menu-label border-top mt-2" data-menu-titulo><span>Administración</span></li>`: clase de la plantilla
original (la del rótulo "Menu", en mayúsculas por CSS) y utilidades de Bootstrap, sin CSS nuevo. El buscador del
menú (`static/js/base-admin.js`, `?v=4`) oculta el rótulo cuando no queda ninguna sección visible debajo.

Plataforma sigue siendo **una sola sección** con sus subtítulos: la regla de seguridad "todo lo de Plataforma es
administrativo" (`perfiles.rutas_administrativas`, §3) depende de ese nombre. Repartirla en varias secciones
obligaría a que el código y la base conozcan todos los nombres a la vez; si el script corriera antes de desplegar
el código, pantallas que son administrativas solo por estar en Plataforma (como `/seguridad/documentacion/`) se
abrirían en el perfil Normal.

### 8.3 Script `scripts/reagrupar_menu_por_tipo.py`

Sin argumentos muestra el menú actual, el propuesto (con el lugar del rótulo), cada entrada que cambia de sección
("Conversaciones (/conversaciones/): Seguimiento -> Mensajes"), cuántas se quedan, los cambios de orden, las
entradas nuevas con los roles que las reciben y las secciones que se desactivan o se crean; no escribe. `--aplicar`
recalcula el plan dentro de una transacción, escribe el respaldo en
`/home/fastchat/respaldos/menu/menu_por_tipo_respaldo_<fecha>.json` (lo crea si no existe; marcado `aplicado` al
terminar) y:

1. mueve cada entrada activa de una sección activa a su sección (las inactivas siguen donde estaban), reutiliza
   las secciones por nombre (Ajustes y Plataforma) o crea las nuevas, con icono y prioridad de `etapas.ORDEN`, y
   desactiva (no borra) Planificación, Publicación y Seguimiento;
2. da a las entradas de cliente el `orden` de `seed_modulos` (la estructura aprobada);
3. crea (o reactiva) Reels, Videos e Historias en Contenido y los da a cada rol con `/publicaciones/` activo; sin
   `/publicaciones/` activo en el menú no los crea.

Se niega si hay entradas sin regla o si Reels, Videos e Historias no resuelven a la vista unificada. Correrlo dos
veces no cambia nada la segunda. `--revertir <respaldo>` restaura todas las secciones del respaldo, devuelve el
orden de antes, saca las entradas nuevas de los roles y las desactiva (o les devuelve su estado), y avisa de las
entradas que alguien puso en el menú después y que quedarían fuera. Orden: después de
`scripts/unificar_menu_bandeja.py`, `unificar_menu_publicaciones.py` y `unificar_menu_contactos.py` (buscan las
secciones por etapa) y con el código ya desplegado y el servicio reiniciado. Reemplaza a
`scripts/reagrupar_menu_etapas.py` (no se toca; si se corriera, reagruparía con estas reglas pero sin Reels,
Videos ni Historias). Pruebas: `scripts/test_reagrupar_menu_por_tipo.py` (SQLite en memoria, parten del menú por
etapas de producción armado con las entradas de `seed_modulos`).

`seed_modulos` tiene la misma estructura (ocho secciones más `FUERA_DEL_MENU` para las bandejas, publicaciones y
contactos por red, que conservan su permiso); `seguridad/tests.py` y `seguridad/test_menu_por_tipo.py` verifican
que coincide con estas reglas y con el orden aprobado.

### 8.4 Menú corto, Fase A (2026-11-27)

Aprobado por el dueño ("Fase A ya, Fase B después"). Normal baja de 35 a 26 entradas (con WhatsApp, Facebook e Instagram) y Administrador de 67 a 55. Diseño y capturas en `propuestas/menu_corto.md`.

- **Secciones** (`SECCIONES_MENU`): Reglas de comentarios, Analytics y Supervisión van a Mensajes; Objetos personalizados, a Ajustes. `seed_modulos` lleva el mismo orden. Desde el 2026-12-05 Analytics (rótulo «Analítica de mensajes») y Supervisión están en Analíticas (§8.1).
- **Ocultas por código** (`etapas.ENTRADAS_OCULTAS`, aplicada en `presentar_entradas_menu` a los dos perfiles): Reels, Videos e Historias (son pestañas de Publicaciones), Configuración de agenda (botón en Citas), Horarios de atención (en la tarjeta de cada cuenta), la guía del CRM e IA (pestaña de Guías de uso; las de Instagram, Facebook y TikTok tampoco se listan, por `GUIAS_DE_RED`), Crear agente (rápido) (botón "Crear agente guiado" en Agentes de IA), los dos árboles de Plataforma, el Centro de IA completo (§15.3) , Objetos personalizados (oculto hasta conectarlo a la ficha del contacto y a la IA, decisión del dueño del 2026-11-28) y Secuencias (oculta hasta unificarla con los flujos, decisión del dueño del 2026-11-28; se abre desde Segmentos, Enlaces de captación y la guía de WhatsApp, y en Campañas quedan "Campañas masivas", "Enlaces a WhatsApp" y "Plantillas de WhatsApp"). Ocultar no quita el permiso, la URL ni la miga de pan.
- **Campañas sin subtítulo WhatsApp** (pedido del dueño del 2026-12-04: "no entiendo porque whatsapp"): `RENOMBRES_MENU` pinta «Enlaces a WhatsApp» y «Plantillas de WhatsApp», y `SIN_SUBTITULO_RED` les quita el subtítulo de red, porque con una sola red el subtítulo parecía un apartado aparte. La red queda en el nombre.
- **Nombres:** `RENOMBRES_MENU` se pinta en el menú; `RENOMBRES_CUENTAS` (pantallas de cuentas por red) y `RENOMBRES_GUIAS` (las cinco guías) solo se guardan en `Modulo.nombre`; `RENOMBRES_BASE` es la unión. Los guarda `scripts/menu_corto.py`.
- **Script `scripts/menu_corto.py`:** vista previa por defecto; `--aplicar` respalda en `/home/fastchat/respaldos/menu/menu_corto_respaldo_<fecha>.json` y escribe en una transacción; `--revertir <respaldo>` vuelve atrás. Si ya está aplicado, avisa y no escribe. Reutiliza el plan de `reagrupar_menu_por_tipo.py` y no toca `GroupModulo`. Pruebas: `scripts/test_menu_corto.py`, `seguridad/test_menu_corto.py`.
- **Vocabulario** (primera tanda): "red" es WhatsApp, Instagram, Facebook, TikTok, LinkedIn o YouTube; "cuenta", cada número, página o perfil conectado; "Conectar", el verbo. En los textos de acceso del usuario se dice "tu usuario". No cambian "Iniciar sesión", "Cerrar sesión" ni "Sesiones activas".

## 9. Plan de URLs por panel (no se renombra nada en esta entrega)

Renombrar ahora rompería marcadores, `Notificacion.url` guardadas, correos y push ya enviados.

| Grupo | Rutas actuales | Propuesta |
| --- | --- | --- |
| Público | `/` (sin sesión), `/login/`, `/register/`, `/restorepass/`, `/restoreusername/`, `/changepass/`, `/privacidad/`, `/terminosycondiciones/`, `/quienes-somos/`, `/acercade/`, `/chat/<clave>/`, `/r/<código>/` | Sin cambios. |
| Integraciones (sin sesión) | webhooks de Baileys, Meta, Instagram, Messenger y TikTok, `/whatsapp/heartbeat/`, `/whatsapp/api/v1/…`, `/api/enviar-mensaje/`, `/api/ia/consultar/`, `/chat-widget/…`, `/voz/twilio/webhook/`, `/health/` | **Nunca** se mueven: están configuradas en Meta, Node, TikTok y sistemas de clientes. |
| Común a ambos perfiles | `/panel/`, `/perfilpanel/`, `/notificaciones/`, `/seguridad/perfil-activo/`, `/seguridad/cambiar-sesion/`, `/seguridad/regresar-sesion/`, `/ajaxrequest/…`, `/select2/`, `/webpush/` | Sin cambios. |
| Panel cliente | `/whatsapp/…` (salvo tarifas, trazas, monitoreo y webhook-hits), `/instagram/…`, `/facebook/…`, `/tiktok/…` (salvo monitoreo), `/crm/…` (salvo industria, actividad económica y endpoints API), `/agenda/…`, `/automatizacion/…`, `/objetos/…`, `/conversaciones/`, `/comentarios/` | Se quedan como están: el prefijo por canal ya es claro y es el que usan las notificaciones. |
| Panel administrativo | `/seguridad/…` (pantallas de módulo), `/autenticacion/usuario/`, `/autenticacion/personas/`, `/area-geografica/…`, `/whatsapp/tarifas/`, `/whatsapp/trazas/`, `/whatsapp/meta/webhook-hits/`, `/…/monitoreo/`, `/crm/industria/`, `/crm/actividad_economica/`, `/crm/endpoints_api/`, `/cotizador/traza/`, `/admin/` | Todo bajo `/plataforma/` (la "consola de plataforma" de `fase_empresa.md` §3): `configuracion/`, `usuarios/`, `clientes/`, `roles/`, `menu/`, `auditoria/`, `respaldos/`, `correos/`, `push/`, `documentacion/`, `trazas/`, `monitoreo/<red>/`, `meta/credenciales/`, `meta/tarifas/`, `catalogos/{paises,provincias,ciudades,industrias,actividades}/`. |

Pasos cuando se haga: (1) rutas nuevas como alias de las mismas vistas y `Modulo` con la URL nueva;
(2) 301 desde las viejas conservando la query string, al menos un ciclo de versiones; (3) reasignar
`GroupModulo`/`ModuloGrupo`; (4) `PANTALLAS_SOLO_ADMINISTRATIVAS` pasa a ser el prefijo
`/plataforma/`.

## 10. Pruebas

`seguridad/tests.py` (49 pruebas, `SimpleTestCase`, sin base de datos): perfiles por tipo de usuario,
perfil activo por sesión y cookie (sin firma, de otro usuario, firmada pero sin el rol), cambio de
perfil por POST (cliente no escala, GET da 405), clasificación de rutas, menú en perfil cliente,
bloqueo por perfil (redirect con aviso, pantalla de cambio, 403 en POST/AJAX), `destino_seguro`
(rutas externas, `//`, `/\`, `javascript:`), `secure_module` (cuenta sin staff: página sin acceso y
nunca un redirect; staff abre el inicio; un error en el inicio no se vuelve redirect), reglas de
del menú (trazas y diagnóstico administrativos, entradas de cliente por sección, `seed_modulos` coherente
con las reglas y sin URLs repetidas) y etapas del inicio (solo las que el usuario tiene, bandeja
unificada primero, acción por defecto). Como no necesitan base de datos, `manage.py test seguridad` no
crea una de prueba.

`seguridad/test_menu_por_tipo.py` (menú por tipo, §8): orden y contenido de las secciones, cada entrada en su
sección, `seed_modulos` con la estructura y el orden aprobados, Plataforma con sus nueve subtítulos y las secciones
de cliente sin ninguno, Reels, Videos e Historias solo con las redes que los entregan, la entrada activa más
específica, el menú de `base.html` (rótulo "Administración" justo antes de Plataforma solo en el perfil
administrativo, subtítulos de red dentro de Campañas y Conexiones en el Normal) y `addData` real sobre la SQLite en
memoria (el perfil Normal no recibe Plataforma ni el rótulo). `scripts/test_reagrupar_menu_por_tipo.py`: el script
(vista previa sin escribir, estructura final igual a `seed_modulos`, permisos copiados sin acceso nuevo, reactivar,
idempotencia, revertir y sus avisos, entradas sin regla, rutas sin desplegar).

## 11. Decisiones pendientes del dueño

1. Pendiente (congelado): en perfil cliente el superusuario aún ve todos los equipos en bandejas y listados;
   solo el inicio se limita. Plan: un ayudante en `whatsapp/permisos_sesion.py` que lo trate como dueño si la
   petición en curso es suya y su perfil es cliente; pruebas; luego las vistas con `is_superuser` directo.
   Hecho (2026-11-27): `RequestMiddleware` limpia el hilo local en un `finally` al terminar cada petición
   (`core/test_request_middleware.py`). El riesgo real era gunicorn gthread, que reutiliza hilos: el hilo
   conservaba la petición anterior. Bajo ASGI cada petición tiene su propio hilo y los consumidores usan otro,
   donde `get_current_request()` devuelve `None`.
2. Cuentas sin staff (registro público; 4 activas en producción): ven la página "sin acceso". Falta
   decidir a quién se habilita y si el registro debería darlo.
3. El grupo administrativo se reconoce por el nombre `Administrador`. Si se renombra, sus miembros que
   no son superusuarios quedan solo con el perfil cliente (falla hacia lo seguro).
4. Para clasificar pantallas desde la interfaz haría falta un campo `perfil` en `Modulo` y
   `ModuloGrupo` (como MoAI): requiere migración.
5. `/seguridad/documentacion/` (guías de conexión y de flujos) queda en Plataforma; si se quiere que la
   lean los clientes, moverla a Ajustes.
6. Quedan sin uso `templates/seguridad/index.html` y `static/css/seguridad/panel_canales.css` (el
   inicio anterior y su bienvenida de primer ingreso); borrarlos al aprobar el nuevo inicio.
7. Fuera de este cambio y reportados al coordinador para el lote urgente: `whatsapp/view_trazas.py`
   (trazas y teléfonos de otros equipos por AJAX) y `cotizador/views.py` (`traza_view`, `api_traza`,
   `api_traza_detalle` sin ningún decorador: consumos de IA con prompts y respuestas de todos los
   equipos, sin iniciar sesión).

## 12. Menú del perfil normal: agrupado por red, sin ocultar por redes conectadas

Pedido del dueño (2026-11-26): "segmentar por redes … depende de qué redes yo decidí conectar".

> **Decisión del dueño, 2026-12-09 (reemplaza la del 2026-11-26/27 «menú por redes»): el menú depende solo del rol.**
> "Eso depende del rol, no de configuraciones o validaciones extra; desde ya que vea, por algo le asignamos el rol
> Cliente a esas URLs". El perfil Normal muestra exactamente las pantallas que el rol da (menos las administrativas, que
> siguen fuera del perfil Normal), con o sin redes conectadas: un cliente sin cuentas ve desde el primer día Publicaciones,
> Comentarios, Resultados, Reels, Videos, Historias, Planificador, las pantallas de cada red y las guías; dentro, cada red
> sin conectar sale «Sin conectar» con su botón para conectarla. Lote `menu_redes_siempre`: `perfiles.modulos_del_menu`
> ya no recibe `redes` y devuelve los mismos ids en `permitidos` y `del_menu`; `core.funciones.addData` ya no llama a
> `redes_visibles`. Lo que sigue vigente de este apartado es la agrupación por red (subtítulos, orden, nombres), el
> «Conexión de redes sociales» y el orden; **lo que dicen los puntos «Qué redes cuentan» y «Entradas multirred» sobre
> ocultar entradas ya no se aplica al menú**. `etapas.entrada_visible`/`ENTRADAS_MULTIRED` quedan como funciones puras
> sin uso en el menú (las pruebas las siguen fijando; `ENTRADAS_MULTIRED` además se verifica contra
> `SEGMENTOS_DE_RED`); `etapas.redes_visibles` lo siguen usando el panel de inicio y la bienvenida (tarjetas «Conectar»,
> píldoras de redes), que no ocultan entradas del menú. Los permisos (`GroupModulo`) y las rutas no cambian.

- **Mapa** (`seguridad/etapas.py`, `REDES_MENU`): son de Instagram, Facebook y TikTok todas las
  entradas bajo `/instagram/`, `/facebook/` y `/tiktok/`. De WhatsApp, solo las que no tienen sentido sin
  WhatsApp: `/whatsapp/centro/`, `/whatsapp/conversaciones*` (abiertas, cerradas, pendientes de
  reconexión, caducadas), `/whatsapp/contacto/` (solo contactos de WhatsApp), `/whatsapp/plantillas/`
  (plantillas de Meta), `/whatsapp/secuencias/` (el cron solo envía por baileys/meta) y
  `/whatsapp/enlaces/` (enlaces wa.me). Lo demás es genérico y se ve siempre: etiquetas, segmentos,
  campañas (multicanal), analíticas, supervisión, horarios (aplican a cualquier sesión), clientes,
  embudo, agenda, automatizaciones, IA, la bandeja unificada (`/conversaciones/`, `/comentarios/`) y
  las publicaciones unificadas (`/publicaciones/`).
- **Conexión de redes sociales** (antes "Conectar redes"; 2026-12-05): `/whatsapp/sesiones/` es el tablero con los
  botones para conectar WhatsApp, Instagram, Facebook y TikTok. Es genérico, va en su sección justo después de la
  Planificación de contenido (`ENTRADAS_PRIMERAS`) y en el perfil normal el menú, el título de la pantalla y las migas
  lo llaman "Conexión de redes sociales" (`NOMBRES_MENU`; en la base sigue "Sesiones · WhatsApp").
- **Qué redes cuentan** (ya no decide el menú; ver la decisión del 2026-12-09; lo usan el inicio y la bienvenida): `redes_visibles(usuario)`, una consulta agregada sobre
  `permisos_sesion.sesiones_del_usuario` (cuentas donde es dueño o miembro, **pausadas incluidas**:
  pausar una cuenta no la saca del menú). No se calcula en peticiones AJAX.
- **Entradas multirred** (`ENTRADAS_MULTIRED`; **histórico: ya no se ocultan**, decisión del 2026-12-09; antes, decisión del dueño, 2026-11-27: un equipo que solo tiene
  WhatsApp no ve "Comentarios" ni "Publicaciones" vacías): son genéricas (sin subtítulo de red), pero en
  el perfil normal `/comentarios/` solo se pinta si el equipo tiene Instagram, Facebook o TikTok, y
  `/publicaciones/`, si tiene Instagram o Facebook; `/conversaciones/` se ve siempre. Es la excepción a
  "lo genérico se ve siempre" del mapa. Lo decide `etapas.entrada_visible` con las mismas redes de
  `redes_visibles`, sin consultas nuevas; ocultar no quita el permiso ni la URL y el perfil administrador
  no cambia.
- **Permisos aparte del menú**: `perfiles.modulos_del_menu` devuelve, con una sola consulta,
  `modulos_permitidos_id` (lo que el perfil deja abrir) y `modulos_id` (lo que se
  pinta en el menú; desde el 2026-12-09 son la misma lista). El inicio actual (`seguridad/view_index.py`, plantilla `seguridad/index.html`) no
  usa ninguna de las dos. Un inicio que dependa de los permisos (p. ej. `seguridad/funciones_inicio_v2.py`)
  debe usar `urls_permitidas(data['modulos_permitidos_id'])`, para que ocultar una red del menú no quite
  las tarjetas para conectarla ni el botón para reactivarla. Ocultar no quita el permiso ni bloquea la URL.
  En perfil administrador no cambia nada.
- **Agrupado**: la etiqueta `{% entradas_menu grupo.modulos_activos as entradas %}`
  (`templatefunctions.py` → `etapas.presentar_entradas_menu`) ordena cada sección: las de `ENTRADAS_PRIMERAS`
  (Planificación de contenido y "Conexión de redes sociales"), lo genérico y después WhatsApp, Instagram, Facebook y TikTok, conservando el orden de siempre dentro de
  cada grupo. Pone un subtítulo con el ícono de la red (con la clase `menu-label` de la plantilla, la misma
  del rótulo "Menu"; sin CSS nuevo) y quita su nombre del rótulo ("Sesiones · Instagram"
  → "Sesiones"; también un "de", "en" o "para" final). Si falta `agrupar_menu_por_red` en el contexto pinta
  el menú como siempre (además `addData` lo inicia en False). Con el menú por tipo (§8) vale igual dentro de cada
  sección: en Planificador, "Planificación de contenido", "Conexión de redes sociales" y "Guías de uso" (genéricos) van
  antes que lo de cada red;
  en Campañas, "Campañas masivas", "Enlaces a WhatsApp" y "Plantillas de WhatsApp" sin subtítulo (2026-12-04), luego Instagram y Facebook.
- **Buscador y accesibilidad**: cada entrada lleva `aria-label` con el nombre completo
  ("Conversaciones · Instagram") y `data-buscar` con ese nombre más el de la base; `static/js/base-admin.js`
  busca en `data-buscar` y muestra el subtítulo de una red cuando alguna de sus entradas coincide.
  "Conexión de redes sociales" responde también a "sesiones".
- Cambios en `templates/base.html`: el bucle de entradas del menú lateral y la versión de
  `base-admin.js`. `base_chat.html` también carga `base-admin.js` (`?v=2`) pero no tiene ese menú: allí
  el cambio no hace nada y su versión no se toca.
- Convive con la bandeja única: cuando las 14 entradas de conversaciones y comentarios por red salgan del
  menú, simplemente no se pintan; `/conversaciones/` y `/comentarios/` son genéricas (`/comentarios/`,
  con la regla multirred).
- Pruebas: `seguridad/test_menu_redes.py` (sin base de datos): redes por cuentas del equipo, el menú sin ocultar por red
  (un cliente sin redes ve todo lo de su rol), consultas constantes, mapa, rótulos, y el menú de `base.html` renderizado con
  y sin agrupar.

YouTube y LinkedIn (2026-11-27) están en `REDES_MENU` con sus prefijos `/youtube/` y `/linkedin/` (proveedores
`youtube` y `linkedin`) y cuentan para las entradas multirred: "Publicaciones" y "Comentarios" también se ven si el
equipo tiene una de esas cuentas. Sus pantallas de sesiones van a Conexiones; las de publicaciones y comentarios por
red, fuera del menú (`seed_modulos.FUERA_DEL_MENU`, `scripts/agregar_menu_linkedin_youtube.py`). Ver
`.ai/docs/linkedin_youtube.md`.

## 13. Subtítulos de Plataforma (2026-11-27)

Pedido del dueño: "separar Ajustes por grupo" y ver qué es de cada perfil. `etapas.presentar_entradas_menu` ordena Plataforma por los subtítulos de `etapas.SUBGRUPOS_MENU`: gana el primer subtítulo con un prefijo de la URL. Los tres subtítulos que tenía Ajustes (Mis redes, Asistente IA y Atención) pasaron a ser secciones propias con el menú por tipo (§8): Conexiones, Asistente IA y Ajustes.

- **Plataforma** (solo Administrador): Resumen, Clientes y usuarios, Conexiones de la plataforma, IA · Configuración, IA · Reportes (con la trazabilidad: Trazas IA; las dos reemplazan a Configurar IA desde el 2026-12-05, §15.3), Monitoreo, Sitio, Catálogos, Técnico (con la auditoría) y Resultados de clientes (resultados por red y de pauta de un cliente elegido, 2026-12-02; Costos por cliente, 2026-12-07). Es la consola de `propuestas/modelo_perfiles.md` (27-nov-2026), que reemplazó a Usuarios, Conexiones y claves, Uso y trazabilidad e IA de la plataforma. En el perfil Administrador cada subtítulo es una sección del menú (§15).

Los subtítulos usan el campo `red_menu`, el mismo de los subtítulos de red, con la clave `grupo-N` (`grupo-0` es Resumen, `grupo-1` Usuarios). Así `templates/base.html` los pinta sin cambios y el buscador del menú (`static/js/base-admin.js`) los oculta cuando no queda ninguna entrada debajo.

Cuando la sección tiene "Conexión de redes sociales" (`URL_CONECTAR_REDES`; antes "Conectar redes"), las sesiones de las demás redes (`SESIONES_POR_RED`) no se listan aparte: se llega a ellas desde esa pantalla. Se llama así en los dos perfiles y en Planificador va después de la Planificación de contenido. Esto solo cambia el menú; los permisos no cambian. Desde el 2026-12-06 esas pantallas redirigen al tablero filtrado por su red (`?red=<red>`) para quien puede abrirlo (`.ai/docs/instagram_comentarios.md` § Un solo "Conectar"); un rol que solo tenga la pantalla de una red sin el tablero sigue viéndola en el menú y en su URL. No hace falta script de menú.

El Centro de IA (`/crm/centro-ia/`: claves y parámetros de IA de toda la plataforma) entra en `PANTALLAS_SOLO_ADMINISTRATIVAS`, así que va a Plataforma. `scripts/reagrupar_menu_por_tipo.py` lo mueve en la base junto con el resto (§8.3). Desde el 2026-11-27 se reparte en las cuatro entradas de Configurar IA y la entrada completa sale del menú (§15).

## 14. Ruta de migas: ubicación, no historial (`seguridad/migas.py`)

La ruta de arriba muestra dónde está el usuario: Inicio › sección del menú (el `ModuloGrupo` del módulo actual) › módulo
actual; en una subpantalla (detalle, ficha, alta) el módulo padre lleva enlace y el título de la página va al final sin
enlace; en el panel solo "Inicio". `addData` arma `data['migas']` con los módulos cuya URL es prefijo de la ruta (una
consulta que ya hacía) y la sección visible; las vistas que conocen el título después (detalle de una campaña) usan
`migas.con_titulo`. Ya no existe `request.session['ruta_lista']` (el historial de pantallas visitadas).
Pruebas: `seguridad/test_migas.py`.

## 15. Perfil Administrador con menú propio y Configurar IA (2026-11-27)

Pedido del dueño: "usuario perfil normal y perfil administrador tienen los mismos módulos, está mal eso" y "los módulos
siguen siendo los mismos, tanto cliente como administrador". Antes, el Administrador veía las siete secciones de cliente
más Plataforma; el Normal, las mismas siete. La fuente única es `propuestas/modelo_perfiles.md` (dictado por el dueño el
27-nov-2026): si algo de aquí choca con ese documento, gana el documento.

### 15.1 Menú de cada perfil

- **Administrador** (consola): solo administración. Arriba el rótulo "Administración" (en lugar de "Menu"), sin el
  enlace fijo "Panel", y una sección por subtítulo de Plataforma en el orden de `etapas.SUBGRUPOS_MENU`: Resumen (enlace
  directo al inicio del perfil, como "Panel" en el Normal) · Clientes y usuarios · Conexiones de la plataforma (la
  pantalla tiene una pestaña por red) · IA · Configuración (Claves y proveedores, Modelos y precios, Parámetros y
  límites, Equipos de marca, Fichas técnicas por red) · IA · Reportes (Uso y costos, Consumo por usuario, Alertas de
  consumo y, con la trazabilidad, Trazas IA; desde el 2026-12-05 reemplazan a Configurar IA, §15.3) · Monitoreo · Sitio · Catálogos · Técnico (con la auditoría). Dentro
  de cada sección las entradas siguen el orden de los prefijos del subtítulo (a igual prefijo, su `orden`). Sin
  Mensajes y publicaciones, Analíticas, Planificador, Contactos y ventas, Campañas, Asistente IA ni Ajustes.
- **Normal**: igual que antes (las siete secciones de cliente, sin Plataforma).
- **Cómo** (desde el lote secciones_admin_2, 2026-12-08; ver §19): `etapas.secciones_administrativas(modulos_id)`,
  llamado desde `core/funciones.addData`, lee las secciones activas con perfil Administrador por `prioridad` e `id` y
  sus módulos activos por `orden` e `id` (una consulta y un prefetch), y `armar_secciones_administrativas` (pura) deja
  en cada una los módulos del usuario en secciones en memoria (`SimpleNamespace` con `nombre`, `icono`,
  `modulos_activos` y `enlace`). Una sección sin entradas visibles no sale; las ocultas (`ENTRADAS_OCULTAS`) quedan en
  su sección para la miga. Una sección con una sola pantalla visible lleva `enlace` y se pinta como enlace directo
  (decisión del dueño, 2026-12-08; antes solo Resumen). Ya no existen `SUBGRUPOS_MENU`, `subgrupo_de_url` ni "Otras
  pantallas". `addData` deja `menu_administrativo = True` y `base.html` cambia el rótulo y quita "Panel".
- **Permisos sin cambio**: `modulos_del_menu` devuelve lo mismo que antes (`modulos_permitidos_id` sin reducir); ocultar
  del menú no quita acceso. `GroupModulo` no se toca.
- **Buscador** (`static/js/base-admin.js`, sin cambios): las secciones son `li.nav-item` de primer nivel y cada entrada
  lleva `data-buscar`, igual que antes; ya no hay subtítulos de red ni de Plataforma en el perfil Administrador.
- **Opción activa en azul** (pedido del dueño, 2026-11-28; los dos perfiles, menú expandido y colapsado):
  `static/css/core/menu_lateral.css` pinta el texto, el ícono y la barrita de la opción activa (y al pasar el mouse) con
  `var(--fc-btn-primario, #2563eb)`, el azul de los botones primarios, en vez del celeste `#00cdff` de la plantilla, y
  el fondo de la sección abierta con `#eff6ff`; en modo oscuro, `#60a5fa` sobre `#212c41`. Todos pasan 4,5:1. Usa los
  mismos selectores que la plantilla y `core/tema_plantilla.py`, y `base.html` la carga antes de la hoja del tema de la
  organización: si una organización eligió sus colores, su menú sigue con ellos. `base_chat.html` no tiene menú lateral
  (solo la barra superior con "Volver al panel").

### 15.2 Inicio, miga y regla "el Administrador abre una pantalla de cliente"

- **Inicio** (`perfiles.inicio_de`): desde el 2026-12-07 es `/panel/` en los dos perfiles (`INICIO_ADMINISTRATIVO =
  INICIO`) y `view_index.index` pinta el panel del perfil activo: el del cliente (§17) o el del Administrador (§18). Del
  2026-11-27 a esa fecha el inicio del Administrador era `/seguridad/resumen-plataforma/` y `/` y `/panel/` redirigían
  ahí a los superusuarios; esa redirección se quitó (`_en_perfil_administrativo` ya no mira las rutas de inicio) y el
  resumen sigue en el menú, sección Resumen, como enlace directo (`etapas.secciones_administrativas` compara con
  `perfiles.RESUMEN_PLATAFORMA`). El login, el logo y "Atrás" llevan a `/panel/` (`inicio_perfil` de `addData`) y el
  interruptor de perfil también; al cambiar, el mismo `/panel/` muestra el otro panel.
- **Miga** (`migas.construir(..., inicio=)`): "Inicio" enlaza al inicio del perfil; en `/panel/` la miga es solo
  "Inicio" y en el resumen de la plataforma es "Inicio › Resumen › …". La sección sale de las secciones del Administrador (`migas.seccion_del_modulo` acepta la
  lista).
- **Administrador abre una URL de cliente** (`perfiles._en_perfil_administrativo`): la pantalla se abre y el perfil pasa
  a Normal, para que menú, miga e inicio coincidan con lo que se ve (marcadores, notificaciones, enlaces). Solo en un
  GET de página completa (`es_pagina_completa`: `Sec-Fetch-Dest: document` y `Sec-Fetch-Mode: navigate`, que mandan los
  navegadores actuales en HTTPS; sin esas cabeceras, con `X-Requested-With` o con una precarga `Sec-Purpose`/`Purpose:
  prefetch` no cambia nada, así un `fetch` de los modales o un iframe tampoco). POST y AJAX se atienden sin cambiar de
  perfil. Un enlace desde otro sitio (un correo) también cuenta, a propósito: es el caso de las notificaciones. No es
  una escalada: es pasar al perfil con menos pantallas, y una petición de otro sitio no lleva la sesión (cookie
  `SameSite=Lax`, salvo navegaciones de primer nivel, que son justo el caso). El cambio queda solo en la sesión
  (`pasar_a_cliente`): no escribe la cookie `fc_perfil`, así el próximo inicio de sesión vuelve a la última elección del
  interruptor y "Entrar como" no cambia. `/perfilpanel/` y las pantallas administrativas no cambian el perfil. El cambio
  ocurre antes de que responda la vista: si esa pantalla de cliente da 404 o no está entre los módulos del rol, igual
  queda en Normal. El perfil es de la sesión, no de la pestaña: si el Administrador tiene una pantalla administrativa
  abierta y abre una de cliente en otra pestaña (o vuelve atrás a una página guardada), los POST y AJAX de la pestaña
  administrativa reciben el 403 de siempre ("Esta acción es del perfil administrativo. Cambia de perfil y vuelve a
  intentarlo."; el Centro de IA ya lo muestra en vez de "No se pudo contactar al servidor"). Cualquier botón del
  interruptor cambia el perfil, también el resaltado, que lleva al inicio de ese perfil. Si el dueño prefiere que a
  quien tiene los dos perfiles no se le rechacen esos POST y AJAX en el Normal, es un cambio de una línea en
  `respuesta_por_perfil`, pero hoy el Normal también rechaza las acciones administrativas del superusuario (§4).
- **Normal en una pantalla administrativa**: sin cambios (§4).
- **Cambio de perfil** (`view_perfil_activo`): sin `next` lleva al inicio del perfil elegido. `destino_seguro` acepta un
  `next` del Administrador solo si es administrativo (uno de cliente lo devolvería al Normal) y uno del Normal solo si
  no lo es. Los dos interruptores (`_selector_perfil.html` del avatar y `_cambio_perfil.html` de los inicios) mandan la
  pantalla actual; si no vale en el perfil elegido, el inicio de ese perfil con el aviso "Esa pantalla es solo del
  perfil Administrador…" / "…es del perfil Normal…" (sin aviso si `next` era un inicio). Así no hay ciclo: nunca se
  llega a una pantalla que `respuesta_por_perfil` cambie de vuelta al otro perfil (`seguridad/test_interruptor_perfil.py`
  lo recorre con todas las URLs del menú).

### 15.3 Configurar IA

El Centro de IA (`/crm/centro-ia/`) se ve como en MoAI: una entrada por pantalla, solo para el Administrador. Desde el
2026-12-05 (decisión del dueño) Configurar IA se parte en dos secciones del Administrador (`etapas.SUBGRUPOS_MENU`;
`subgrupo_de_url` elige el prefijo más largo, así `/crm/centro-ia/uso/` va a Reportes):

| Sección | Entrada | Ruta | Pestañas |
| --- | --- | --- | --- |
| IA · Configuración | Claves y proveedores | `/crm/centro-ia/claves/` | Claves y tokens (con su respaldo), Vectorización |
| IA · Configuración | Modelos y precios | `/crm/centro-ia/modelos/` | Solo el catálogo de precios (`PrecioModeloIA`) |
| IA · Configuración | Parámetros y límites | `/crm/centro-ia/parametros/` | Parámetros (con «Claves por defecto»: tope mensual por defecto e «IA de la plataforma por cliente»), Límites de gasto (topes globales y, de solo lectura, los topes por clave, que se editan en la clave), Topes por cliente y agente, Constructor con IA |
| IA · Configuración | Equipos de marca, Fichas técnicas por red | `/crm/equipos-marca/`, `/crm/equipos-marca/fichas/` | (pantallas propias) |
| IA · Reportes | Uso y costos | `/crm/centro-ia/uso/` | Uso y costos, Alertas de consumo, Optimización (y Consumo por usuario cuando llegue el lote de consumo) |
| IA · Reportes | Consumo por usuario, Alertas de consumo | `/crm/centro-ia/uso/?tab=por_usuario`, `?tab=alertas` | la misma pantalla, abierta en esa pestaña |
| IA · Reportes | Trazas IA | `/whatsapp/trazas/` | (pantalla propia) |

Las entradas `?tab=` son `Modulo` propios que no dan acceso nuevo: `secure_module` compara la ruta pedida por prefijo
y una URL con `?` nunca es prefijo de una ruta; abrirlas depende de `/crm/centro-ia/`, como siempre. En la pantalla
Uso y costos el menú marca la entrada "Uso y costos" (la ruta no lleva la consulta). `scripts/agregar_menu_configurar_ia.py`
las agrega (vista previa, `--aplicar` con respaldo, `--revertir`); Consumo por usuario solo cuando
`crm.view_centro_ia.SECCIONES` ya tenga la pestaña `por_usuario`, y las Fichas solo a los roles que ya abren
`/crm/equipos-marca/`.

- Las cuatro rutas están en `crm_urls` (`crm/urls.py`) con la misma vista; `fastchatdj/urls.py` no cambia (incluye
  `crm.urls`). `crm/view_centro_ia.SECCIONES` da título, descripción y pestañas; `contexto_pestanas` arma las pestañas
  (la activa: `?tab=` si es de la sección, si no la primera) y la plantilla pinta solo esas. El JS recuerda la pestaña
  por ruta y solo al recargar (las acciones recargan la página).
- **Sin banner** (pedido del dueño, 2026-11-28): las cinco pantallas (las cuatro y el Centro completo) ya no llevan el
  bloque violeta con el título repetido; el título está en la barra superior y en la miga, y la frase de cada sección
  queda como una línea pequeña sobre las pestañas. Trazas IA tiene su propia pantalla, sin ese bloque.
- **Clave por función** (pendiente, fuera de este lote: campos nuevos y una migración por autorizar): el dueño quiere
  marcar una clave por defecto para chats, otra para resumir y planificar y otra para imágenes. Esa columna "Usar
  para…" va en la tabla de "Claves y proveedores" (`crm/centro_ia/index.html`, panel `ciaClaves`), en la columna
  Marcas, donde hoy están "Por defecto" y la clave que vectoriza; la acción irá por el mismo despachador `action=...`
  de la pantalla.
- "Precios y topes" se partió en `crm/centro_ia/_precios.html` y `_topes.html`; `precios_topes` acepta `parte`
  (`precios` o `topes`; sin ella, las dos con sus pestañas, como en el Centro completo). `centro_ia_precios.js` manda la
  parte del contenedor (`data-parte`) y carga cuando se muestra su panel.
- Las acciones POST no cambian: cada pantalla se envía a sí misma (`request.path`) con CSRF y el despachador
  `action=...` es el mismo, con `es_administrador_plataforma` en las de uso, alertas, precios y topes.
- Rutas en `PANTALLAS_SOLO_ADMINISTRATIVAS` (ya las cubría `/crm/centro-ia/`). `/crm/centro-ia/` sigue funcionando con
  todas las pestañas, pero sale del menú (`ENTRADAS_OCULTAS`).
- **Orden y "Equipos de marca"**: `etapas.ENTRADAS_CONFIGURAR_IA` (url, nombre, orden 1 a 4). Para sumar "Equipos de
  marca" (`/crm/equipos-marca/`): agregar `('/crm/equipos-marca/', 'Equipos de marca', 5)` al final de esa tupla y su
  prefijo al subtítulo `CONFIGURAR_IA` de `SUBGRUPOS_MENU`.
- **Script** `scripts/agregar_menu_configurar_ia.py`: vista previa por defecto; `--aplicar` respalda en
  `/home/fastchat/respaldos/menu/menu_configurar_ia_respaldo_<fecha>.json` y en una transacción crea (o reactiva,
  renombra y mueve) las cuatro entradas en la sección Plataforma (si no hay, la del Centro de IA) y las da al rol
  Administrador y a los roles que ya tienen el Centro de IA; si ya está todo, avisa y no escribe nada. `--revertir
  <respaldo>` deja secciones, rol, nombre, orden y estado como estaban y desactiva las que creó. `seed_modulos` las crea
  en instalaciones nuevas. **Orden de despliegue**: código, reinicio y enseguida el script (sin el script, el
  Administrador no ve Configurar IA porque el Centro de IA completo ya está oculto; la URL sigue abriendo).

### 15.4 Ficha de cliente, perfil Normal sin IA de infraestructura y redes habilitadas

- **Ficha de cliente** (Clientes y usuarios › Clientes de la plataforma › "Ver ficha",
  `/autenticacion/personas/?action=ficha&pk=<id>`, plantilla `autenticacion/personas/ficha.html`): solo lectura y sin
  tablas nuevas (`resumen_plataforma.ficha_cliente`: `SesionWhatsApp` de las que es dueño y `PerfilSesionWhatsApp` de
  esas cuentas, dos consultas). Muestra sus cuentas por red con su estado (conectada, pausada, caída) y su última
  conexión, cuántos usuarios de su equipo atiende cada red y en total (sin contar al dueño) y, para el superusuario, el
  botón "Entrar como" de siempre. No muestra mensajes, publicaciones, conversaciones ni contactos: para eso está "Entrar
  como". Es pantalla administrativa por estar en `/autenticacion/personas/`. Para el administrador de la plataforma
  trae además "IA de la plataforma" (estado: «Encendida (por defecto)», «Encendida» o «Apagada por el administrador»;
  selector apagada, solo texto o completa; y el tope mensual que se le aplica, propio o por defecto). Desde el
  2026-12-07 (decisión del dueño) la IA de la plataforma está **encendida por defecto** para todos los clientes; el
  administrador la apaga cliente por cliente aquí (`.ai/docs/claves_por_defecto.md` § IA de la plataforma por cliente).
  La lista de todos los clientes con su estado, su tope y lo que gastaron este mes está en IA · Configuración ›
  Parámetros y límites, con el tope mensual por defecto (editable, con «esto es lo que pasará»).
- **Perfil Normal sin IA de infraestructura** ("No ve claves, modelos, precios, costos ni consumo de IA"): en Agentes de
  IA se ocultan, fuera del perfil Administrador, el botón "Optimizar agentes" (parámetros de tokens), el aviso de
  claves, las insignias de clave y modelo y el punto "API" de cada agente, y en el formulario del agente el selector de
  claves y el de modelo; el punto de estado ya no habla de claves. `crm/view_mientrenamiento._sin_selector_de_clave`: si
  el POST no trae `apikey`, el campo sale del formulario y el agente conserva sus claves (no se tocó `crm/forms.py`). En
  Conocimiento se oculta la clave de embeddings y `change_coleccion` conserva la que tenía si no viene. En Flujos, la
  explicación del diagrama ya no habla de tokens.
- **Pendiente** (necesita la "clave por función", con campos nuevos y una migración por autorizar): un agente responde
  con las claves que tiene ligadas (`topes_ia.claves_para`), así que uno nuevo queda sin clave hasta que se le asigne.
  No se cambió: el asistente "Crear agente guiado" sigue pidiendo una clave y "Generar agente con IA" de Flujos sigue
  con su selector, porque sin clave el agente no responde. Tampoco los parámetros de tokens del agente (pestañas
  avanzadas).
- **Conectar redes**: quien no es superusuario solo ve las redes habilitadas y configuradas por el administrador
  (`redes.habilitadas_por_el_administrador` con `conexiones.redes_configuradas`; ver
  `.ai/docs/conexiones_plataforma.md`). El superusuario ve todas con su estado. El servidor exige lo mismo
  (`conexiones.aviso_red_no_habilitada`) en cada vista que inicia una conexión: el inicio de OAuth de WhatsApp API,
  TikTok, LinkedIn y YouTube, el alta manual de WhatsApp API, el QR de WhatsApp y el alta por token de Facebook e
  Instagram. Responde con el aviso de siempre de esa pantalla ("<red> no está activa en la plataforma.") y no inicia
  nada.

### 15.5 Pruebas

`seguridad/test_perfil_administrador.py` (menú de cada perfil con `secciones_administrativas` y `base.html`, selector
en el menú del avatar de las dos bases y nada del perfil en la barra superior, POST con y sin CSRF, `next` seguro, inicio y miga por perfil, la regla de las pantallas de cliente
con GET, POST, AJAX, fetch, iframe y precarga, permisos sin reducir con `addData` real, las cuatro rutas con su título y
sus pestañas, solo Administrador, CSRF y acciones) y `scripts/test_agregar_menu_configurar_ia.py` (vista previa,
aplicar, idempotencia, revertir, reactivar y mover, sección alternativa, sin rol o sin sección). También la ficha de
cliente (datos por red, sin contenido, solo Administrador), el perfil Normal sin claves ni modelos (editar un agente sin
el selector conserva sus claves; Conocimiento conserva su clave), Conectar redes por perfil y en el servidor (una prueba
por red), la opción activa del menú en azul con su contraste y Configurar IA sin el banner. Se ajustaron a la nueva
regla `seguridad/test_menu_por_tipo.py` (subtítulos y menú del Administrador), `test_menu_redes.py` y
`test_menu_corto.py` (Configurar IA y las entradas ocultas), `tiktok/test_oauth.py` (el inicio con credenciales supone
la red habilitada), `test_resumen_plataforma.py` (posición del subtítulo de conexiones), `test_redes.py` (la vista pide
las redes configuradas), `crm/test_uso_alertas.py` (las pestañas salen de `contexto_pestanas`) y
`scripts/test_reagrupar_menu_por_tipo.py` (Plataforma tiene cuatro entradas más).

## 16. Puntaje de configuración en el inicio (Constructor con IA, C0, 2-dic-2026)

En el inicio del perfil Normal (`/panel/`, `templates/seguridad/index.html`), dentro del desplegable de "Primeros
pasos" (desde el panel del 6-dic-2026, §17; la franja muestra "Tu configuración N de 100" y, si la guía ya está
completa, la franja queda solo con el puntaje), la tarjeta
"Tu configuración: N de 100" (`templates/seguridad/_puntaje_inicio.html`) con una barra por parte y hasta tres
próximos pasos, cada uno con el enlace a la pantalla donde se arregla y solo si el usuario la tiene en su menú (sin
repetir el "Siguiente" de la guía). Sin IA, sin migración, sin menú nuevo; solo conteos del cliente, en caché 60 s y
recalculados al guardar lo contado. Reglas, alcance y pruebas en
`.ai/docs/constructor_ia.md`.

## Panel: actividad en Instagram y Facebook (2026-12-05)

Pedido del dueño: "en el panel del cliente poder ver respuestas y comentarios nuevos en X horas, también reacciones
de las publicaciones de la última semana". `seguridad/actividad_redes.py` (`actividad(usuario, rutas, horas)`) arma
la tarjeta `templates/seguridad/_actividad_redes.html` (estilos `static/css/seguridad/actividad_redes.css`), que el
inicio con perfil pinta antes de la guía. Solo lee datos guardados, de las cuentas que el usuario ve completas
(`sesiones_vista_completa`), Instagram y Messenger:

- En las últimas 6, 24 o 48 horas (`?horas=`, 24 por defecto): comentarios nuevos y sin responder
  (`ComentarioSocial`), respuestas y menciones de historias (`InteraccionHistoria`), mensajes directos entrantes y en
  cuántos chats, y los cinco comentarios más recientes.
- Publicaciones de los últimos 7 días con su última foto de `MetricaPublicacionDia` (me gusta, comentarios,
  compartidos, alcance) y la suma; se actualizan una vez al día.
- Los enlaces a `/comentarios/todas/` (y `?estado=nuevo`) y a `/conversaciones/todas/abiertas/` salen solo si el rol
  abre esas bandejas. Sin cuentas de Instagram ni Facebook, o si la lectura falla, la tarjeta no sale.

Pruebas: `seguridad/test_actividad_redes.py`.
- Desde el panel del 6-dic-2026 (§17) el inicio ya no pinta esta tarjeta: lo urgente va en la franja «Ahora en tus
  redes», las publicaciones en el mosaico y los mensajes en «Te escribieron». `imagenes_propias` y
  `actividad_redes.js` se siguen usando; `actividad()` y su plantilla quedan sin uso en el inicio (decisión pendiente
  del dueño: volver a ofrecer la vista por 6, 24 o 48 horas o borrarlas).
- Imágenes (2026-12-05, "no salen imágenes"): la miniatura de Meta guardada en la foto diaria caduca. La tarjeta usa la
  imagen de la pieza del Planificador cuando la publicación salió desde él (`imagenes_propias`, por el `id_externo` del
  destino) y, si la de Meta ya no carga, `static/js/seguridad/actividad_redes.js` muestra el ícono de la red.

## 17. Panel del cliente «A arriba + mosaico de B» (6-dic-2026)

Pedido del dueño: "el panel feísimo, no lo hiciste llamativo, somos un CRM social de redes". Eligió, de las maquetas
(`staging_diseno/propuestas/maquetas_panel/`), la franja de A arriba y el mosaico de B. El inicio vivo del perfil
Normal sigue siendo `seguridad/view_index.py` → `templates/seguridad/index.html` (la plantilla `inicio/normal.html` y
sus parciales son el inicio v2 rechazado el 26-nov y nadie los pinta). Datos en `seguridad/panel_social.py`
(`panel(usuario, inicio, rutas, confi, ...)`), parciales en `templates/seguridad/panel/`, estilos en
`static/css/seguridad/panel_social.css` (variables `--k-*` del tema Kuntur; colores de marca solo en íconos e
insignias de red). De arriba abajo:

1. **Saludo** ("Buenos días/tardes/noches", fecha) con «Planificador» (gris) y «Crear publicación» (verde,
   `k-btn-crear`, abre el modal de pieza nueva), solo si el rol abre el Planificador.
2. **Franja «Ahora en tus redes»** (navy): cuadros solo con lo que tiene algo (nunca en cero): ventana de 24 h por
   vencer (`conversaciones_por_caducar_por_sesion`, naranja), mensajes sin responder con desglose por red, comentarios
   sin responder por red y publicaciones por aprobar (con cuándo sale la primera). La frase principal sale de lo más
   urgente en ese orden; si solo hay redes caídas, las nombra. Avisos dentro de la franja: red desconectada o sin
   terminar (con «Reconectar» para su responsable), publicaciones que necesitan arreglo (`para_atender`), calidad
   amarilla o roja de Meta y citas de las próximas 24 h. Sin nada urgente: «Todo al día» y qué hacer ahora (crear
   una publicación si la semana está vacía, si no el siguiente paso de la guía o el Planificador).
3. **«La IA te propone»**: solo si hay borradores hechos con IA (`generado_con_ia`) por aprobar; enlaza a «Para
   revisar» y repite que nada se publica sin aprobación.
4. **«Primeros pasos»** (`_guia_inicio.html`) plegable, con el puntaje y los puntos por parte dentro.
5. **Mosaico «Tus últimas publicaciones»** (CSS Grid: es un mosaico, no la rejilla de la página) con **«Te
   escribieron»** al lado (`row`/`col-xl-8`/`col-xl-4`).
6. **«Tus redes»**: fila compacta con las seis redes (conectada, desconectada con «Reconectar», en pausa, sin
   conectar con «Conectar», no disponible si la plataforma no la tiene activa). Lleva el ancla `#redes` de la guía.
7. **«Próximos 7 días en el Planificador»** (calendario; en el celular se desplaza en horizontal).

Cuenta nueva (sin cuentas en el equipo): la franja invita a conectar la primera red (WhatsApp recomendada), la guía y
«Así se verá tu panel» con tarjetas de ejemplo vacías; nada más.

**«Tu marca» y «Generar con IA» (10-dic-2026).** Pedido del dueño: "en panel cliente poner la marca configurada y si
no, poner mensaje grande llamativo: ir a modificar marca" y "hazlo más llamativo al generar con IA". `panel_social.marca`
lee `funciones_crear_ia.resumen_marca` (el resumen de Generar con IA) y marca qué falta: logo, colores propios (los
heredados de la plataforma o de la plantilla cuentan como faltantes), nombre y a qué se dedica. Con todo, una tarjeta
compacta tras la franja (`_marca.html`: logo, nombre, descripción, colores, letra y tono, «Editar mi marca» y «Crear un
post con mi marca»); si falta algo, un aviso grande violeta arriba de la franja (también en cuenta nueva) con la lista
de lo que falta y «Configurar mi marca» (`/crm/perfil_empresa/`; sin acceso, pide al responsable). No se puede cerrar:
sale hasta que la marca esté completa. En el saludo, «Generar con IA» (`/publicaciones/generar-con-ia/`, píldora
violeta con latido, sin animación con movimiento reducido) es la acción principal y «Crear publicación» pasa a gris.
Cada enlace sale solo si el rol abre la pantalla (`bandeja.puede_abrir`). Costo: unas 10 consultas fijas.

**Definiciones.** Mensajes sin responder: conversaciones abiertas (`estado_conversacion=0`) con algún mensaje del
contacto sin leer, en las cuentas activas del equipo: todas donde el usuario es dueño o supervisor, y en las demás
solo las asignadas a él (la regla de `bandeja.no_leidas_por_red`). Comentarios sin responder: `ComentarioSocial`
en estado `nuevo` de las cuentas con vista completa. **Por aprobar**: piezas visibles del Planificador
(`planificador.piezas_visibles`) en `borrador` con la hora por delante, la pestaña «Para revisar»; un borrador cuya
hora ya pasó va a «Necesitan arreglo» y sale como aviso. Te escribieron: las 12 conversaciones más recientes con
mensajes sin leer (hasta 3 por red), cada una abre `/conversaciones/?conv=<token>`.

**Imágenes del mosaico** (nunca se llama a las redes): primero la imagen de la pieza del Planificador
(`actividad_redes.imagenes_propias`), luego la que la pantalla Publicaciones dejó en caché hace poco
(`publicaciones_unificadas.clave_cache`, la entrega de Graph), luego la miniatura de la foto diaria
(`MetricaPublicacionDia.miniatura`, https, caduca). Sin imagen, o si no carga (`actividad_redes.js` pone
`ar-sin-imagen`), queda el marcador: fondo del color de la red (AA con texto blanco), su ícono y el texto. La grande
es la de más interacciones del último mes ("Tu mejor publicación"); alrededor, las 7 más recientes y «+N
publicaciones más este mes».

**Alcance y enlaces.** Todo sale de las cuentas del equipo (`inicio['sesiones']`), también para el superusuario en
perfil cliente (la vista completa se cruza con el equipo). Cada enlace va a una pantalla unificada que el rol abre:
`/conversaciones/…`, `/comentarios/…?estado=nuevo`, `/publicaciones/…`, `/publicaciones/planificador/…`,
`/whatsapp/sesiones/?conectar=<red>` y `/whatsapp/sesiones/?criterio=<cuenta>` para reconectar. Sin el permiso, el
bloque no sale (Planificador, «Te escribieron») o sale sin botón.

**Costo.** Consultas fijas, sin una por elemento: 1 (vista completa) + 2 (mensajes: conteo y últimas) + 1
(comentarios) + 3 o 4 (Planificador: resumen, semana, destinos y miniaturas de la IA) + 2 a 4 (mosaico: grupos, fotos,
imágenes propias y sus carruseles), cada grupo en su punto de guardado: si uno falla, su bloque no sale y el resto sí.
El inicio dejó de calcular los indicadores viejos (contactos, conversaciones del mes, mensajes de 24 h y 7 días, la
serie de 7 días con una consulta por día, plantillas de Meta, los resúmenes por red y la tarjeta de actividad).

Pruebas: `seguridad/test_panel_social.py` (composición con datos y orden de los bloques, todo al día sin cuadros en
cero, cuenta nueva con y sin permiso de conectar, aislamiento entre clientes y del superusuario, publicación sin
miniatura, imagen fresca de la caché, sin enlaces a pantallas por red, bloques sin permiso, un bloque que falla, y el
mismo número de consultas con 1 o 6 veces los datos).

## 18. Panel del Administrador (7-dic-2026)

Pedido del dueño: "debes tener 2 panel, uno para perfil administrador y otro para perfil cliente, ya que nuestras
prioridades son diferentes". Con el perfil Administrador activo (`perfil_activo(request) == ADMINISTRATIVO`, que ya
validó `perfiles_de`), `view_index.index` pinta `templates/seguridad/panel_admin/inicio.html` con los datos de
`seguridad/panel_admin.py`; en el perfil Normal sigue el panel social (§17) sin cambios, también para el superusuario.
Un cliente que fuerce el perfil en la sesión o la cookie vuelve a Normal y nunca llega a `panel_admin.panel`.
Contenido, fuentes de datos, caché, consultas y pruebas: `.ai/docs/panel_administrador.md`.

## 19. Secciones del Administrador en la base (lote secciones_admin, 2026-12-08)

Decisión del dueño: "secciones reales en la BD". Diseño completo en `staging_diseno/propuestas/secciones_admin_bd.md`.

- **Campo** `ModuloGrupo.perfil` (`cliente` | `administrativo`, por defecto `cliente`; migración `seguridad` 0015, que
  marca Plataforma). Las secciones de Administrador arman el menú de ese perfil (§15.1) y suman sus URL a
  `rutas_administrativas` (§3). El perfil Cliente excluye las secciones por perfil, no por nombre.
- **Piso de seguridad**: `PANTALLAS_SOLO_ADMINISTRATIVAS` (+ `/seguridad/documentacion/`) nunca deja de ser
  administrativo, pase lo que pase en Administrar Sidebar.
- **Datos**: `scripts/separar_plataforma.py` (vista previa por defecto, `--aplicar [--foto FOTO]`, `--revertir
  RESPALDO`, respaldo en `/home/fastchat/respaldos/menu/`) crea las diez secciones de la semilla (Resumen, Clientes y
  usuarios, Conexiones de la plataforma, IA · Configuración, IA · Reportes, Monitoreo, Sitio, Catálogos, Técnico y
  Resultados de clientes; prioridad 81-90), les pasa las 42 pantallas de Plataforma, cambia el `orden` de nueve para
  que el menú quede igual y desactiva Plataforma. Dentro de la transacción compara con la foto del lote 1
  (`scripts/foto_menu_admin.py`, solo lectura: menú del Administrador de cada usuario, perfil Cliente de cada usuario
  y rutas administrativas) y la deshace si algo no coincide. El plan se vuelve a calcular dentro de la transacción con
  las secciones bloqueadas, el respaldo queda marcado `aplicado` antes de confirmar y `--revertir` compara con la foto
  tomada justo antes de aplicar.
- **Semilla**: `seed_modulos.SECCIONES` trae las diez secciones con `perfil` y `seccion_de_semilla(url)` dice en cuál
  va una URL (prefijo más largo). `/seguridad/credencial-meta/` pasa a `FUERA_DEL_MENU`.
- **Administrar Sidebar** (`seguridad/view_modulogrupo.py`): el formulario de sección trae el campo Perfil. Ordenar,
  renombrar, cambiar el icono y mover pantallas entre secciones del mismo perfil se guardan siempre. Si el guardado
  (alta, edición o borrado) cambia las pantallas que un rol que no es Administrador abre o ve en su menú del perfil
  Cliente (`arbol_modulos.impacto_de_cambio`), responde 409 con el rol y las pantallas, y la pantalla pide "Sí,
  cambiar": solo se guarda si el POST trae `confirmar_cambio=1`. Desde el 2026-12-09 (pedido del dueño: "quita esa
  regla; las ediciones de secciones dependen de mí como administrador") ya no se rechaza poner una pantalla del piso en
  una sección de cliente ni sacarla de las secciones de Administrador: el piso sigue decidiendo el acceso en
  `perfiles.rutas_administrativas`, pero no frena el editor. Todo se calcula dentro de la transacción del
  guardado y se deshace si no pasa. Al guardar se limpia la caché de `rutas_administrativas`. Las pantallas de la
  sección que el árbol del formulario no puede marcar (las de `?tab=`, `/conversaciones/`, etc.) se conservan, y el
  `orden` del árbol solo se usa al crear una pantalla nueva: las que ya existen conservan el suyo (antes se reescribía
  con la posición en la lista de URL de su app y desordenaba el menú).
- **Pendiente (lotes 3 y 4)**: borrar las 27 secciones inactivas y Plataforma vacía; apuntar los scripts viejos de
  `scripts/agregar_menu_*.py`, `reagrupar_menu_por_tipo.py` y `crear_grupo_cliente.py` a `seccion_de_semilla` (hasta
  entonces no se deben volver a correr: buscan Plataforma por nombre); guardas iguales en el árbol y en Mantenimiento
  URLs; filtro Perfil del listado por `ModuloGrupo.perfil`. `etapas.seccion_de_url` sigue devolviendo "Plataforma"
  como marcador de "va en una sección de Administrador".
- **Pruebas**: `seguridad/test_secciones_admin.py`.

## 20. Llaves de red y editor de roles (lote integrar_permisos_red, 8-dic-2026)

**Llaves de red.** Qué redes ve cada rol en Conversaciones (por estado), Comentarios, Publicaciones y Respuestas
automáticas lo dan `Modulo` fuera de las secciones del menú cuya URL es la pantalla integrada de esa red
(`/conversaciones/<red>/<estado>/`, `/comentarios/<red>/`, `/publicaciones/<red>/`, `/respuestas-automaticas/<red>/`).
Reemplazan a las URLs por red de antes (`/<red>/conversaciones/`, `/<red>/comentarios/`, `/<red>/publicaciones/`,
`/<red>/reglas-comentarios/`), que solo redirigen. La entrada del menú de cada raíz no concede ninguna red. Catálogo y
reglas: `whatsapp/bandeja.py` (`llaves_de_red`, `puede_abrir`, `con_guardia`, `con_equivalentes`) y
`.ai/docs/conversaciones.md` § Llaves de red integradas. Contactos sigue con sus URLs por red como llave. Datos:
`scripts/integrar_permisos_red.py` (vista previa; `--aplicar` con respaldo en `/home/fastchat/respaldos/menu/`),
después de desplegar el código. `migas.modulo_mas_especifico` no toma una llave como módulo actual: manda la entrada de
su raíz.

**Editor de roles** (`/seguridad/grupo/urls/<pk>/<slug>/?action=change`, `seguridad/view_grupourls.py`,
`templates/seguridad/grupourls/form.html`, `static/css/seguridad/grupourls.css`). Tres pestañas:
- «Menú»: las secciones activas del menú, como siempre.
- «Redes que ve este rol»: las llaves por tipo (Conversaciones por estado, Comentarios, Publicaciones, Respuestas
  automáticas, Contactos) y red (`bandeja.llaves_por_tipo`). Una llave sin `Modulo` todavía sale como «sin módulo».
- «Otras pantallas sin sección»: cualquier `Modulo` activo que no esté en las dos anteriores, para que nada dé
  permiso sin verse.

Guardar (`modulos_al_guardar`, sobre `lote_proteger_roles`): los módulos de las secciones activas y los que el
formulario devuelve en `pintados` (las casillas de las dos últimas pestañas) quedan como vienen marcados; lo que el
formulario no mostró (un formulario abierto antes de este lote, un módulo inactivo fuera de las secciones) se conserva.
Guardar sin tocar nada deja exactamente los mismos módulos. Pruebas: `seguridad/test_grupourls_conservar.py` y
`whatsapp/test_integrar_permisos_red.py`.

## 21. Cada inicio de sesión entra en «Todas las cuentas» (lote login_todas_las_cuentas, 2026-12-09)

Pedido del dueño: "cuando inicio sesión por defecto aparece que me marca una red/cuenta en la sesión; cada login debe ser
Todas las cuentas".

- **Causa**: la cuenta del selector del encabezado vive en `request.session['wa_sesion_id']`
  (`core.funciones.WA_SESION_ACTIVA_KEY`; la leen `whatsapp/context_processors.py`, `whatsapp/bandeja.py` y
  `leer_sesion_id`). `login()` de Django conserva los datos de sesión (`cycle_key`) cuando se vuelve a entrar con el
  mismo usuario, así que la cuenta elegida la última vez reaparecía.
- **Arreglo**: receptor de la señal `user_logged_in` (`seguridad/signals.todas_las_cuentas_al_iniciar_sesion`),
  conectado en `SeguridadConfig.ready()` (`seguridad/apps.py`). Pone `wa_sesion_id = 0` en cada `login()`: login normal
  (`public/view_login.py`), login del panel (`autenticacion/view_login.py`), «Entrar como» y volver de «Entrar como»
  (`seguridad/cambiar_sesion_view.py`, que usan `login()`), cambio de clave que reabre la sesión
  (`public/view_changepass.py`) y `client.login`/`force_login` en pruebas. Ninguna vista cambió.
- **Deep-link**: un `?sesion=` posterior (o en el `next` del login, que se abre después de iniciar sesión) sigue fijando la
  cuenta con `leer_sesion_id`; el reinicio solo ocurre en el momento del login.
- **Otras claves revisadas** (no se reinician): `contactoId` (paso puntual de una pantalla a otra), `oauth_red_*`,
  `meta_oauth_*`, claves de `facebook/login_meta.py` y `crm/view_centro_ia_*` (estado de un flujo en curso, no una cuenta
  elegida). Publicaciones, planificador y comentarios no guardan cuenta en la sesión: filtran por querystring o leen
  `wa_sesion_id`. El selector de canales de `selector_sesion_global.js` vive en `localStorage` del navegador y es solo de
  presentación.
- **Pruebas**: `seguridad/test_login_todas_las_cuentas.py`.

## 22. Árbol de URLs y Árbol de grupos con filtros por perfil y rol (10-dic-2026)

Pedido del dueño: "poner perfil, roles … filtros por eso" en `/seguridad/arbol-de-url/` y "filtros por roles y perfiles"
en `/seguridad/arbol-de-grupos-url/`; además, "antes servía y podíamos mover un módulo a otro grupo desde aquí, ya no sirve".

- **Causa de "mover ya no sirve"**: el commit `cd16c692` (menú desde tablas, 9-dic) devolvió `listado_arbol.html` a la
  versión jstree que cargaba `/static/js/urlsymodulos/listado_arbol.js`, archivo borrado el 4-dic al pasar a
  `static/js/seguridad/arbol_modulos.js`. nginx respondía 404 al script, jstree no arrancaba y no había ni arrastre ni
  envío. La acción POST `cambiar_lugar_grupo` seguía bien, pero nadie la llamaba, y no escribía `log()`.
- **Arreglo**: la pantalla vuelve al diseño de tarjetas (`arbol_modulos.css`/`.js`, «Mover a…» con "Esto es lo que
  pasará" y arrastre en computadora), ahora pintada solo desde las tablas: secciones `ModuloGrupo` activas por prioridad
  y sus `Modulo` activos por orden, con el nombre guardado. Cada movimiento queda en `log()` dentro de la misma
  transacción; un JSON roto rechaza el lote entero.
- **Lógica** en `seguridad/funciones_arbol_url.py`: `leer_filtros` (querystring `perfil`, `rol`, `criterio`, `app`,
  `modulo_grupo`), `roles_por_modulo` (los `GroupModulo` activos que tienen cada módulo, los mismos que dan acceso en
  `core.funciones_menu.modulos_del_rol`; una consulta), `arbol_urls` (cada entrada del diccionario `urls_sistema` con su
  módulo, perfil y roles, sin modificar el diccionario), `arbol_grupos` (tres consultas fijas), `leer_cambios` y
  `mover_modulos` (no toca roles).
- **Filtros** (parcial `templates/seguridad/modulo/_filtros_arbol.html`): Buscar, Aplicación (solo Árbol de URLs), Perfil
  (Todos, Cliente, Administrador, Ambos; coincidencia exacta) y Rol. En Árbol de URLs, Perfil mira `Modulo.perfil`; en
  Árbol de grupos, el perfil de la sección. Con filtro de rol o perfil, las URL sin módulo no salen.
- **Pruebas**: `seguridad/test_arbol_url.py` y `seguridad/test_arbol_modulos.py`.

## 23. El perfil Normal ve solo lo de su usuario, también el superusuario (10-dic-2026)

Pedido del dueño: "el perfil cliente solo debe ver lo de su usuario — revisa todas las URLs de usuario". El superusuario
`admin`, en el perfil Normal, veía en `/publicaciones/todas/` las publicaciones de las cuentas de otro cliente porque
`permisos_sesion.sesiones_vista_completa` devolvía todas las cuentas a cualquier superusuario, y casi todas las pantallas
de datos (publicaciones, comentarios, cifras, calendario, analíticas, bandeja, supervisión, panel, actividad,
planificador, CRM) se apoyan en ese y otros atajos `is_superuser`.

- **Regla única** en `whatsapp/permisos_sesion.py`: `ve_todo(usuario)` = superusuario **y** perfil activo distinto del
  Normal. Reemplaza el atajo `is_superuser` en todos los helpers de alcance (`sesiones_vista_completa`, `rol_en_sesion`,
  `puede_asignar_masivo`, `puede_ver_conversacion`, `filtro_conversaciones_*`, `sesiones_legibles_vista_completa`,
  `pipelines_visibles`, `conversaciones_del_equipo`, `cards_pipeline_visibles`, etiquetas, secuencias, segmentos,
  respuestas rápidas y `sesion_propia`) y en los alcances de datos que tenían su propio atajo: `planificador.ids_vista_completa`,
  `cuentas_oauth.puede_administrar`, monitoreo social, trazas, carga de asesores y logs de notificaciones de
  `view_sesiones`, agente IA de una cuenta, cuentas de Facebook, Instagram y TikTok (listado, acciones por pk y
  reactivar una cuenta borrada), `/voz/demo/` y su socket, buscador de personas (`core/funciones_api.filtro_persona_select`),
  `core/ajax._puede_ver_dato_de`, `crm/permisos_cliente`, `crm/permisos_departamento` (flujos, endpoints, credenciales),
  claves asignables a un agente, alertas de consumo, endpoints API, probar flujo, automatizaciones, objetos personalizados
  y las citas del inicio. Para lo que abre todo Administrador de la plataforma (superusuario o grupo Administrador):
  `alcance_de_plataforma(usuario)` en agenda (grupos, contactos para una cita, responsables) y en las personas que se
  pueden sumar a una cuenta (`view_sesiones.usuarios_asignables`).
- **De dónde sale el perfil** sin recibir `request`: `perfil_de_usuario(usuario)` lee la marca de `marcar_perfil` o,
  si no hay, la petición en curso de `core.custom_middleware.get_current_request()` cuando es del mismo usuario (vale
  también para otra copia del usuario leída de la base) y aplica `seguridad.perfiles.perfil_activo`. Los sockets
  (`whatsapp/consumers.py`, `voz/consumers.py`) marcan al usuario con el perfil guardado en la sesión web
  (`marcar_perfil_de_sesion`); sin perfil guardado, Normal, como `perfil_activo`.
- **Sin petición ni marca** (crons, consola, pruebas sin petición) el perfil es None y `ve_todo` conserva el
  comportamiento anterior: los procesos de fondo no tienen perfil y procesan todas las cuentas.
- **No cambia**: el acceso a pantallas (`secure_module`, `tiene_acceso`, `bandeja.rutas_del_usuario`,
  `redes.urls_permitidas`), lo que solo el superusuario puede hacer en la plataforma (costos de IA, claves y modelos,
  tarifas, conexiones de la plataforma, Django admin, suplantar, detalle técnico de errores, catálogos) ni el perfil
  Administrador, donde el superusuario sigue viendo todo. Los clientes del CRM creados a mano por un superusuario siguen
  fuera de su equipo (`permisos_cliente._sin_superusuarios`); ve los que tienen origen en sus cuentas.
- **Pruebas**: `whatsapp/test_alcance_perfil_cliente.py`.

## 24. Línea Exducere: menú por secciones, barra baja, menú de cuenta y «Resumen» (17-dic-2026)

Pedido del dueño: que MensajerIA se vea de la misma familia que Qawana (maqueta `qw_maqueta.html`). Sobre la plantilla
original (Rizz), con las capas `tema_kuntur.css` (v1.6), `menu_lateral.css` (v1.3) y `panel_social.css` (v1.7).

- **Menú lateral** (`templates/base.html`): ya no es un acordeón. Cada sección (`ModuloGrupo`) es un rótulo en
  mayúsculas (`li.menu-label[data-menu-seccion]`) y sus módulos van debajo como entradas con el ícono de la sección
  (`Modulo` no tiene ícono propio). La entrada activa va rellena con `--k-activo` y texto blanco. Arriba, «General» con
  el enlace fijo a `/panel/` («Resumen» en el perfil Normal, «Panel» en el Administrador). Al pie, avatar con
  iniciales, nombre, «organización · rol» y el botón para salir; con el menú colapsado solo queda el avatar y cada
  rótulo se vuelve una raya. El buscador del menú (`static/js/base-admin.js` v5) esconde el rótulo de una sección sin
  entradas visibles. Todo sale de `arbol_menu`: ninguna lista de rutas o secciones en el código.
- **Barra superior** de 56 px (`--bs-topbar-height`): menú, buscador y, a la derecha, cuentas, idioma (solo donde ya
  salía), modo claro u oscuro, notificaciones y la píldora oscura del usuario. El título y la descripción de la vista
  (`titulo`, `descripcion`) bajan al contenido como `h1` y subtítulo en el bloque `{% block encabezado %}`. Las
  pantallas con su propio título lo dejan vacío: inicio (pone «Resumen»), panel del Administrador, Crear post,
  perfil requerido, sección fuera del perfil, documentación, cuentas de Facebook, Instagram y TikTok, Redes conectadas,
  Resultados por red, Costos por cliente y Cuentas publicitarias.
- **Menú de la cuenta**: nombre y correo, «Tu perfil», la organización con el rol en una insignia, los atajos que el
  rol abre, el selector de perfil, «Regresar a mi sesión», «Administración» (superusuario) y «Cerrar sesión». Datos en
  `seguridad/funciones_inicio.cuenta_del_usuario` (perezoso en `addData`: `cuenta_usuario`):
  - `organizacion_y_rol`: la `Empresa` del dueño de la cuenta (`tema_resolucion.dueno_del_tema`) o, sin `Empresa`, el
    nombre de su marca (`PerfilNegocioIA.nombre_empresa`); rol «Dueño» para el dueño, si no su rol más alto en las
    cuentas de ese dueño (`ROLES_SESION`: Agente o Supervisor) o su grupo de Seguridad. Caché de 120 s por usuario.
  - `atajos_de_cuenta`: Usuarios, Roles de usuario, Mi marca y Uso de IA, solo si son `Modulo` de los roles del
    usuario en el perfil activo o en ambos, con el nombre de la tabla. Hoy el cliente no tiene una pantalla propia de
    personas y roles (su equipo se arma en «Conexión de redes sociales») ni de consumo de IA.
- **Inicio «Resumen»** del perfil Normal (`templates/seguridad/index.html`): `h1` «Resumen» y «Esto es lo que
  necesita tu atención hoy.», con Planificador, Crear publicación y Generar con IA a la derecha; fila de cifras
  (conversaciones y comentarios sin responder, publicaciones programadas en 7 días y piezas por aprobar, cada una con
  su enlace y solo si el rol abre su pantalla); «Pendientes» (lo urgente y los avisos de la franja anterior, cada uno
  con su botón, o «Todo al día» con qué hacer ahora) y «Próximas publicaciones» (hasta 5 de los próximos 7 días, con
  su estado y «Ver todas»). Siguen la marca, «La IA te propone», «Primeros pasos», el mosaico con «Te escribieron» y
  «Tus redes». La franja `_ahora.html` y el calendario `_calendario.html` dejan de pintarse en el inicio (sus datos
  pasan a Pendientes y Próximas publicaciones). Datos en `funciones_inicio.resumen_del_inicio(panel)`: arma todo con lo
  que ya calculó `panel_social.panel`, sin consultas nuevas. No hay serie diaria de mensajes ni cifra de IA usada: el
  cliente no ve consumo de IA (solo el aviso del 80 % y 100 %, que sale en Pendientes).
- **Pruebas**: `seguridad/test_resumen_cuenta.py`.
