# LinkedIn y YouTube: cuentas por OAuth, publicaciones y comentarios

Pedido del dueño (2026-11-27): "ya haz la integración de LinkedIn y YouTube una sola vez, solo dejando para
conectar". Todo queda construido y probado; se activa sin tocar código cuando el administrador carga las
credenciales de la app de cada red en **Conexiones de la plataforma** (`/seguridad/conexiones/`, pestañas
LinkedIn y YouTube, `ParametroSistema` `conexion_<red>_client_id` y `conexion_<red>_client_secret`). Desde
2026-11-27 ambas están habilitadas aunque no haya credenciales: el administrador de la plataforma ve "Falta configurar" y los demás usuarios con permiso ven "Conectar" (si pulsan sin credenciales, se les muestra el error y vuelven).

## 1. Qué hace cada red

| | YouTube | LinkedIn |
|---|---|---|
| Cuenta | Un canal por inicio de sesión de Google (el usuario lo elige en la pantalla de Google) | Una página de empresa que el usuario administra (si administra varias, elige una) |
| Publicaciones | Videos del canal: Shorts en **Reels** y el resto en **Videos** (`/publicaciones/youtube/`) | Publicaciones de la página: texto, imagen, artículo y documento en **Publicaciones**, video en **Videos** |
| Publicar | Subir un video (reanudable, hasta 100 MB por el límite de nginx) con privacidad, "hecho para niños", contenido sintético y promoción pagada obligatorios | Texto, texto + imagen (JPG, PNG, GIF, 8 MB) o texto + video (MP4, 100 MB, por partes) |
| Comentarios | Hilos del canal o de un video, en vivo; respuesta pública como el canal | Comentarios de una publicación, en vivo; respuesta pública como la página |
| Mensajes privados | **No existen** en la API de YouTube | **No existen** en la API pública de LinkedIn para páginas (Messages API es solo entre miembros y para socios aprobados) |
| Reels / historias | Shorts = Reels; historias no existen | No existen |

Los comentarios no se guardan: se leen de la API al abrir la pantalla (YouTube pide refrescar o borrar a los 30
días el texto que se guarde; así no hay nada que borrar) y no entran en `ComentarioSocial` (sus `canal` no
cambian: la migración autorizada no los incluye).

## 2. Archivos

| Archivo | Qué es |
|---|---|
| `whatsapp/models.py` | `PROVEEDORES_SESION` con `youtube` y `linkedin`; `ConfigOAuthRed` (una por sesión): red, cuenta externa, tokens cifrados (`EncryptedTextField`), vencimientos, permisos, `datos` públicos (lista de subidas, imagen) y último error. |
| `whatsapp/migrations/0072_linkedin_youtube.py` | La única migración: `AlterField` de `SesionWhatsApp.proveedor` y `ConversacionWhatsApp.proveedor_atencion` (solo choices, sin SQL) y `CreateModel` de `ConfigOAuthRed`. |
| `whatsapp/cuentas_oauth.py` | Lo común: `state` y PKCE, vuelta, huella del code, guardado con la regla de equipo, token vigente con renovación, desconexión con revocación, botón de conexión y `pedir` (hosts fijos). |
| `whatsapp/view_cuentas_oauth.py` | Vistas comunes: cuentas, inicio y vuelta de OAuth, comentarios. |
| `youtube/` | `oauth.py` (Google), `servicio.py` (Data API v3), `cuota.py` (guarda de cuota), `views.py`, `urls.py`, `tests.py`. Ver `youtube/README.md`. |
| `linkedin/` | `oauth.py`, `servicio.py` (API REST versionada), `views.py` (con elección de página), `urls.py`, `tests.py`. Ver `linkedin/README.md`. |
| `whatsapp/templates/whatsapp/cuentas_oauth/` | `cuentas.html`, `comentarios.html`, `_conectar.html`. |
| `templates/youtube/publicar.html`, `templates/linkedin/publicar.html`, `templates/linkedin/elegir_pagina.html` | Formularios de cada red (las dos apps no están en `INSTALLED_APPS`: no tienen modelos ni plantillas propias en su carpeta). |
| `static/css/whatsapp/cuentas_oauth.css`, `static/js/whatsapp/cuentas_oauth.js` | Estilos (componentes de la plantilla original, colores de marca como variables) y JS mínimo (barra de cuota, confirmar desconexión, botón "Enviando…", campo de archivo de LinkedIn). |
| `scripts/agregar_menu_linkedin_youtube.py` | Alta de los módulos en el menú y los roles (§8). |

## 3. Rutas

| Ruta | Vista | Permiso |
|---|---|---|
| `/whatsapp/sesiones/youtube/`, `/whatsapp/sesiones/linkedin/` (antes `/youtube/sesiones/` y `/linkedin/sesiones/`, que desde el 2026-12-09 solo redirigen; permiso del módulo único `/whatsapp/sesiones/`) | Desde el 2026-12-06 la navegación redirige a "Redes conectadas" (`/whatsapp/sesiones/?red=<red>`, `.ai/docs/instagram_comentarios.md` § Un solo "Conectar"); siguen atendiendo el POST de "Comprobar" y "Desconectar" de la tarjeta | `secure_module` (módulo propio, sección Conexiones) |
| `/youtube/oauth/inicio/`, `/linkedin/oauth/inicio/` | Arma el `state` (y PKCE en Google) y redirige a la red. Con `?ventana=<id>` (Redes conectadas) la conexión va en una ventana emergente que la vuelta cierra (`whatsapp/ventana_conectar.py`) | `bandeja.con_guardia` con el permiso de `/<red>/sesiones/` |
| `/youtube/oauth/callback/`, `/linkedin/oauth/callback/` | Vuelta: valida y guarda | Igual. Son las URL de retorno que se registran en cada consola |
| `/linkedin/oauth/pagina/` | Elegir página si el usuario administra varias | Igual |
| `/publicaciones/youtube/nueva/`, `/publicaciones/linkedin/nueva/` | Subir video / publicar (`nuevaPublicacionView`; botón en la barra de `/publicaciones/<red>/` y «Publicar» en Cuentas) | `bandeja.con_guardia` con la llave `/publicaciones/<red>/` (fuera del menú). Las URLs de antes, `/youtube/publicaciones/` y `/linkedin/publicaciones/`, solo redirigen aquí (302, con `?cuenta=` si es un número) |
| `/youtube/comentarios/`, `/linkedin/comentarios/` | Comentarios en vivo | `secure_module` (fuera del menú) |
| `/publicaciones/youtube/`, `/publicaciones/linkedin/` | Vista unificada (`whatsapp/publicaciones_unificadas.py`) | La concede la pantalla por red de publicaciones |
| `/comentarios/youtube/`, `/comentarios/linkedin/` | Bandeja única de comentarios, con su barra | La concede la pantalla por red de comentarios |

## 4. OAuth y seguridad

- **Inicio**: `state` de 32 bytes aleatorios en la sesión de Django, ligado al usuario, de un solo uso y con
  vencimiento de 10 minutos; Google con PKCE S256 (`code_verifier` en la sesión; las bibliotecas oficiales de
  Google lo usan con clientes web, pero su guía web no lo documenta: si Google lo rechazara,
  `settings.YOUTUBE_OAUTH_PKCE = False` lo apaga sin tocar código). LinkedIn no documenta PKCE para apps web: se
  usa solo el `state`. La URL de retorno sale de `seguridad.conexiones.base_publica()`
  (configuración del sitio), nunca del encabezado Host.
- **Vuelta**: un `error` (cancelar) no guarda nada. El `state` se consume aunque no coincida; un `code` ya usado
  se rechaza antes del canje por su huella SHA-256 en `estado_compartido` (nunca se guarda el code).
- **Cuenta de otro equipo**: `session_id` = `<red>-<id externo>` (único). Si ya existe activa y el usuario no
  es de su equipo (`permisos_sesion.equipo_de_sesion`), se rechaza ("ya está conectada en otro equipo") y se
  registra en la auditoría. Si estaba dada de baja, solo la recupera su propio responsable; si era de otro
  (también frente a un superusuario), `archivar_sesion` le cambia el identificador a `archivada-<id>-…` y se crea
  una sesión nueva: el historial se queda con la sesión vieja y su responsable, y el equipo nuevo no lo hereda
  (`docs/SEGURIDAD.md` §2.14; revisión de seguridad del 2026-11-27).
- **Tokens**: cifrados en la base (`EncryptedTextField`, Fernet de `core/crypto.py`). Nunca van a plantillas,
  respuestas, registros ni mensajes: los errores son textos propios (`ErrorRed.mensaje`) y lo que se registra
  pasa por `enmascarar`. Las vistas que los manejan llevan `sensitive_variables`. En la elección de página de
  LinkedIn esperan cifrados en Redis 10 minutos (clave aleatoria en la sesión), nunca en la sesión.
- **Red**: `cuentas_oauth.pedir` solo habla https con hosts fijos por red (Google: `oauth2.googleapis.com`,
  `www.googleapis.com`; LinkedIn: `www.linkedin.com`, `api.linkedin.com`; las direcciones de subida de
  LinkedIn solo bajo `linkedin.com`), con tiempo máximo y sin seguir redirecciones. Las redirecciones propias
  van siempre a rutas fijas internas: no hay parámetro `next`.
- **Renovación**: `token_vigente` renueva si faltan menos de 5 minutos, con candado entre procesos; si la red
  responde `invalid_grant`, la cuenta queda "Hay que reconectarla".
- **Fechas de YouTube para Conexiones** (2026-12-08): `guardar_cuenta` guarda en `ConfigOAuthRed.datos` la fecha del
  consentimiento (`MARCA_CONSENTIMIENTO`, cada conexión) y `token_vigente` la de cada renovación correcta
  (`MARCA_RENOVACION`; se une con lo último guardado en la base, como `historial_publicaciones`, y un fallo al anotarla
  nunca impide guardar el token renovado). Con ellas «Comprobar» de Conexiones › YouTube deduce que la app no está en «Testing»: ahí Google
  vence la autorización a los 7 días del consentimiento (`.ai/docs/conexiones_plataforma.md` §10 quaterdecies). Solo
  fechas, sin tokens; LinkedIn no las guarda.
- **Entorno de TikTok para Conexiones** (2026-12-08, lote tiktok_meta_comprobaciones_v2): `credenciales('tiktok')`
  devuelve también el entorno del par (`credenciales_tiktok_oauth`, que lee el par y el entorno de la misma lectura de las
  filas y lanza si falla: nunca un entorno por defecto). La vuelta (`view_cuentas_oauth._oauth_callback`) suma a los
  tokens `marcas_de_app(credenciales)` y `guardar_cuenta` las guarda en `ConfigOAuthRed.datos`: `MARCA_ENTORNO`
  (`produccion` o `sandbox`) y `MARCA_CLAVE` (los 4 últimos caracteres del Client key, que no son secretos). `token_vigente`
  las vuelve a anotar con el par de esa renovación (un token de renovación solo lo acepta el cliente al que se emitió,
  RFC 6749 § 6); si no se saben, las quita. Con eso «Comprobar» de Conexiones › TikTok deduce que la app de Producción
  cargada ahora está aprobada (`.ai/docs/conexiones_plataforma.md` §10 quindecies).
- **Lectura de `datos` al renovar en su punto de guardado** (hallazgo N-1 del lote anterior): `_anotar_renovacion` lee lo
  guardado (`_datos_guardados`) dentro de `transaction.atomic()`. En PostgreSQL un `DatabaseError` en ese SELECT deja
  abortada la transacción de la petición (`ATOMIC_REQUESTS=True`) y el `config.save()` del token renovado fallaría; con el
  punto de guardado se deshace solo esa lectura, no se anota la fecha y el token renovado se guarda igual. Prueba:
  `whatsapp/test_cuentas_oauth.py` (`test_un_error_de_la_base_al_leer_datos_no_impide_guardar_el_token`).
- **Desconexión**: revoca ante Google (`oauth2.googleapis.com/revoke`); LinkedIn no documenta revocación, así que
  no se llama a nada y se avisa dónde quitar el permiso (Configuración > Privacidad de datos > Servicios
  permitidos). En las dos se borran tokens y datos y se da de baja la sesión (`status=False`). En YouTube además se
  borra al momento todo lo guardado del canal (ver § Cumplimiento para la revisión). La pueden hacer el
  responsable, un supervisor de la cuenta o un superusuario.
- **Vencimiento en LinkedIn**: el acceso dura 60 días y el token de renovación solo lo reciben los socios de
  Marketing Developer Platform. Sin renovación, la tarjeta de la página muestra "LinkedIn da este acceso hasta el
  …" (en rojo a 7 días) y el botón "Reconectar"; al vencer, la cuenta queda "Hay que reconectarla".
- **Alcance**: las pantallas de cada red muestran y operan solo cuentas del equipo del usuario
  (`permisos_sesion.sesiones_del_usuario`), también para el superusuario en el perfil normal. Una cuenta ajena
  responde igual que una inexistente. El perfil Administrador no cambia.

## 5. Cuota de YouTube (`youtube/cuota.py`)

10.000 unidades diarias y 100 subidas para TODOS los clientes (una sola app). Contador en Redis por cubo y día del
Pacífico. Cada llamada reserva su costo antes de salir (leer 1, responder 50, subir 1 en su cubo); si con eso se
pasaría del 95 % del límite, no llama y avisa. Topes por cuenta y día: 10 subidas y 40 respuestas. Un
`quotaExceeded` de YouTube cierra el cubo hasta el día siguiente. Ajustes sin código: `YOUTUBE_CUOTA_DIARIA`,
`YOUTUBE_SUBIDAS_DIARIAS`, `YOUTUBE_SUBIDAS_POR_CUENTA`, `YOUTUBE_RESPUESTAS_POR_CUENTA` en settings. La pantalla de
canales muestra el uso del día. `estado_compartido.incr` acepta `cantidad` (negativa para devolver).

## 6. Integración en la app

- **Menú** (`seguridad/etapas.py`): YouTube y LinkedIn en `REDES_MENU` (prefijos `/youtube/` y `/linkedin/`, se ven
  si el equipo tiene cuentas de esa red) y en `ENTRADAS_MULTIRED`: "Publicaciones" y "Comentarios" también aparecen
  con YouTube o LinkedIn.
- **Publicaciones unificadas**: dos redes más con su insignia: YouTube icono `#ff0000` e insignia `#cc0000` (blanco
  5,9:1), LinkedIn `#0a66c2` (blanco 5,7:1). YouTube entra por Videos; las pestañas que una red no tiene ni tendrá
  (Historias en YouTube y LinkedIn, Reels en LinkedIn) no se muestran. El token se renueva antes de los hilos.
- **Comentarios**: chips de YouTube y LinkedIn en la barra de la bandeja de comentarios; no entran en "Todas" porque
  se leen en vivo. Sin redes de Meta/TikTok y con alguna de estas, `/comentarios/` lleva directo a la suya.
- **Inicio** (`seguridad/view_index.py`, `seguridad/redes_inicio.py`): YouTube y LinkedIn tienen su tarjeta en la fila
  de redes cuando el equipo tiene cuentas (enlaces a sus publicaciones y a sus cuentas); en "Conectar otra red" y en
  "Aún no has enlazado ninguna red" salen siempre como conectables, tengan o no credenciales la plataforma
  (`_redes_de_la_plataforma`; `redes_proximas()` queda vacío). "Mis cuentas" lista sus cuentas con "Ingresar" a sus
  publicaciones. El botón "Conectar" / "Falta configurar" (`cuentas_oauth.estado_conexion`) está en
  las pantallas de cada red y en la ventana "Conectar una red".
- **Capacidades** (`whatsapp/capacidades.py`): solo `comentarios`.
- **Ventana "Conectar una red"** y lista única de redes (`seguridad/redes.py`): las integra el lote
  `lote_conectar_redes.patch` con `red_disponible` y las rutas de arriba.

## 6 bis. Si se pauta: origen de la campaña

| | Qué da hoy, con los permisos pedidos | Fase siguiente (otra aprobación; no implementada) |
|---|---|---|
| YouTube | Nada por persona: Data API no dice si un video tuvo anuncios ni de qué campaña vino alguien. | Conversiones offline de Google Ads: desde el 15-jun-2026 las implementaciones nuevas van por la **Data Manager API** (ya no por la carga de clics de Google Ads API). Se sube cada conversión con el identificador del clic: `gclid` (o `wbraid`/`gbraid` en apps de iOS), que el autoetiquetado de Google Ads agrega a la URL de destino del anuncio, o con correo y teléfono en hash (conversiones mejoradas). Exige guardar ese parámetro cuando llega el lead y acceso de desarrollador de Google Ads por proyecto de Google Cloud (Explorer con revisión automática, unas 2.880 operaciones al día; Standard con revisión manual). YouTube Analytics da el tráfico ADVERTISING solo agregado por video, no por persona, y pide otro permiso. |
| LinkedIn | Nada por persona: la Posts API marca los posts patrocinados sin publicar en el feed (`adContext`: `isDsc`, `dscAdAccount` = cuenta publicitaria), pero no la campaña ni quién llegó por él. | **Lead Sync API**: programa aparte con su propia solicitud (el acceso a la Advertising API no lo incluye) y permiso `r_marketing_leadgen_automation`. Cada lead trae `leadType` (SPONSORED, EVENT, COMPANY, ORGANIZATION_PRODUCT), `owner`, `versionedLeadGenFormUrn`, `associatedEntity` (por ejemplo el anuncio) y, si viene de pauta, la campaña en `leadMetadata.sponsoredLeadMetadata.campaign`. LinkedIn ya no deja crear formularios nuevos en páginas y Showcase (los existentes siguen). |

**Lo que ya queda listo sin permisos nuevos**: al subir un video o publicar en LinkedIn se puede elegir un
**enlace de captación** de WhatsApp (`EnlaceCrecimiento`, `/whatsapp/enlaces/`): su URL `wa.me` va al final de la
descripción o del texto (en LinkedIn con `_` y `~` codificados, `servicio.url_en_texto`) y cada persona que escribe
desde ahí queda contada como lead de esa publicación (`UsoEnlaceCrecimiento`). Con un enlace distinto por
campaña o anuncio, el CRM sabe de qué pauta vino cada conversación. En los Shorts los enlaces no se pueden pulsar.
`cuentas_oauth.enlaces_de_captacion` usa el alcance de la pantalla de enlaces (cuentas de las que el usuario es
responsable) y `enlace_elegido` rechaza un enlace ajeno. Fuentes (consultadas el 2026-11-27): Lead Sync
(learn.microsoft.com/linkedin/marketing/lead-sync/leadsync), conversiones de clics de Google Ads
(developers.google.com/google-ads/api/docs/conversions/upload-clicks), GCLID (support.google.com/google-ads/answer/9744275)
y dimensiones de YouTube Analytics (developers.google.com/youtube/analytics/dimensions);
resumen en `/home/fastchat/staging_diseno/investigacion/atribucion_pauta_20261127.md`.

## 7. Qué hace falta para activarlas (lo hace el dueño)

La Guía de cada red en Conexiones de la plataforma (`templates/seguridad/conexiones/_guia_<red>.html`) tiene el
paso a paso completo, con las URLs del sitio para copiar, el guion del video de revisión y el texto de uso en
inglés; la pestaña Estado marca lo que falta (`.ai/docs/conexiones_plataforma.md` §10 bis).

**YouTube** (Google Cloud): proyecto de producción con YouTube Data API v3 habilitada; Google Auth Platform con
marca (nombre sin "YouTube"), página de inicio y política de privacidad en el dominio verificado; cliente OAuth
"Web application" con la URI de redirección `https://<dominio>/youtube/oauth/callback/`; permiso
`https://www.googleapis.com/auth/youtube.force-ssl` en Data Access; app "In production" y verificación de Google
(sin ella: advertencia y tope de 100 usuarios). Pegar Client ID y secreto en Conexiones de la plataforma. Más de
100 subidas diarias exige la auditoría de cumplimiento de YouTube.

**LinkedIn** (LinkedIn Developers): app asociada a la página de la empresa y verificada por ella; producto
Community Management API (Development y luego Standard); en Auth, la URL `https://<dominio>/linkedin/oauth/callback/`
y los permisos `rw_organization_admin`, `r_organization_social`, `w_organization_social`,
`r_organization_social_feed` y `w_organization_social_feed`. Pegar Client ID y secreto en Conexiones de la plataforma.

Después de publicar el código: aplicar la migración, reiniciar y correr `scripts/agregar_menu_linkedin_youtube.py
--aplicar` (§8).

## 8. Menú y roles

> **2026-12-09 («Conexión y guía únicas»):** las cuentas de YouTube y LinkedIn cuelgan de `/whatsapp/sesiones/<red>/` y su guía de `/whatsapp/centro/<red>/` (pestañas nuevas de la Guía de redes, `GUIAS_CANAL['youtube']` y `['linkedin']`). Los módulos `/youtube/sesiones/` y `/linkedin/sesiones/` se desactivan con `scripts/quitar_modulos_por_red.py`; lo que sigue describe cómo se crearon.

`scripts/agregar_menu_linkedin_youtube.py` (plan, `--aplicar`, `--revertir RESPALDO`, respaldo en
`/home/fastchat/respaldos/menu/`): crea o reactiva los módulos `/youtube/sesiones/` y `/linkedin/sesiones/` (en la
sección donde está "Sesiones · TikTok") y `/<red>/publicaciones/` y `/<red>/comentarios/` (fuera del menú), y los da
a los roles que ya tienen sesiones, publicaciones o comentarios de otra red. `seed_modulos` los lista igual.

## 9. Pruebas

Sin red (HTTP simulado), sin Redis (`whatsapp.estado_compartido` en memoria en las de base) y, las de base, solo con
SQLite en memoria: con otra base se omiten. Los ajustes `fastchatdj/ajustes_prueba_memoria.py` (en el repositorio)
las corren de verdad:

```bash
cd /home/fastchat/fastchatdj && PYTHONDONTWRITEBYTECODE=1 DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria \
venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_cuentas_oauth youtube.tests \
linkedin.tests whatsapp.test_publicaciones_unificadas whatsapp.test_bandeja seguridad.tests seguridad.test_redes_inicio \
seguridad.test_conexiones seguridad.test_redes
```

Cubren: `state` inválido, vencido, de otro usuario o de otra red; code reutilizado; cuenta de otro equipo (en el
guardado y en la vuelta completa) y cuenta dada de baja de otro responsable (se archiva y no se hereda); tokens cifrados en la base y ausentes del HTML y del registro; renovación y
`invalid_grant`; desconexión con revocación; permisos (staff sin módulo, cuentas de otro equipo); clasificación
de Shorts; cuota (tope, devolución, topes por cuenta, `quotaExceeded`, día del Pacífico); subida reanudable con
las decisiones explícitas; LinkedIn (páginas, publicaciones, imagen, video por partes, comentarios, escape del
texto, direcciones de subida ajenas); menú, catálogo, inicio y reglas de plantillas/CSS/JS.

## 10. Por confirmar con las apps aprobadas

- LinkedIn: forma de `socialMetadata` (si falla, las cifras quedan sin dato); límite real de
  tamaño de video (la documentación dice 500 MB y 5 GB; aquí manda el límite de nginx, 100 MB).
- YouTube: plazo de la verificación de `youtube.force-ssl`; si `fileDetails` llega en todos los videos del dueño
  (si no, la orientación sale del reproductor).

- 2026-12-02 (colector de métricas): `ServicioLinkedIn.listar_publicaciones` agrega `reconectar` y `motivo` del `ErrorRed` a su respuesta de error, así el colector distingue una conexión vencida (401 → `sin_conexion`) de otro fallo. La pantalla sigue usando solo `error`.

## En el modal «Enlazar una cuenta nueva» (2026-12-04)

Pedido del dueño: "falta YouTube y LinkedIn, al menos para próximamente". Las pantallas de cuentas de Instagram,
Facebook y TikTok (`<app>/view_cuentas.py`, `<app>/templates/<app>/cuentas/listado.html`) pintan, debajo de TikTok,
YouTube y LinkedIn con `seguridad.conexiones.redes_oauth_modal()`: si `red_disponible(clave)` (la plataforma tiene sus
credenciales), el botón lleva a `/youtube/sesiones/` o `/linkedin/sesiones/`; si no, sale deshabilitado con
«Próximamente». Estilos `.ic-youtube`, `.ic-linkedin`, `.conex-canal-pronto` y `.conex-pronto` en el
`cuentas_listado.css` de cada app.

**2026-12-06 (historial de publicaciones):** al final de `cuentas_oauth.guardar_cuenta` se llama a
`historial_publicaciones.cuenta_conectada(sesion)`, que encola (al confirmar la transacción) la importación del último año
de la cuenta de TikTok, LinkedIn o YouTube. Ver `.ai/docs/historial_publicaciones.md`.

## Cumplimiento para la revisión de LinkedIn y Google (2026-12-07, lote `cumplimiento_redes`)

Análisis: `/home/fastchat/staging_diseno/propuestas/revision_tiktok_linkedin_youtube.md` §7 y §8.

- **LinkedIn, permisos de comentarios.** Desde junio de 2023 `socialActions` (comentarios) y `socialMetadata`
  (reacciones y cifras) exigen `r_organization_social_feed` y `w_organization_social_feed`; Posts, Images y Videos API
  siguen con `r/w_organization_social` (Comments API, Social Metadata API y guía de migración de Community Management
  API en learn.microsoft.com). Pedirlos con una app que no los tiene hace que LinkedIn rechace TODA conexión
  (`unauthorized_scope_error`), así que van detrás del interruptor de Conexiones › LinkedIn › Credenciales «Pedir a
  LinkedIn los permisos de comentarios (_feed)» (`ParametroSistema` `conexion_linkedin_permisos_comentarios`, apagado
  por defecto, con «esto es lo que pasará» antes de guardar; `seguridad.conexiones.permisos_comentarios_linkedin`).
  Apagado: se piden `rw_organization_admin`, `r_organization_social`, `w_organization_social`, como siempre, y no hay
  aviso de reconectar. Encendido: `linkedin.oauth.permisos_pedidos()` suma los dos `_feed`, y una página con el token
  viejo (`ConfigOAuthRed.scopes` sin los `_feed`; sin scopes guardados no se marca) muestra «Reconecta para aceptar los
  permisos nuevos de comentarios» en su tarjeta (con «Reconectar») y en Comentarios; su servicio no llama a
  `socialActions` ni a `socialMetadata` y publicar sigue igual. En los dos casos, `unauthorized_scope_error` en la vuelta
  muestra «La plataforma todavía no tiene aprobado ese permiso en LinkedIn; avisa al administrador» y queda en Fallos
  por permisos como «le toca a la plataforma» (`fallos_permisos.registrar_no_aprobado`).
- **YouTube, 30 días.** `youtube/retencion.py` (`DIAS_DATOS = 30`, único lugar del plazo). Lo no estadístico
  (título, descripción, miniatura, nombre del canal) se refresca cada semana (`recolectar_metricas.py --importadas`) y
  se borra si no se refrescó en 30 días; las cifras se conservan mientras el canal siga autorizado. Un canal conectado
  solo se borra entero si pasan 30 días desde lo más reciente entre su última comprobación correcta, su alta y la
  primera noche en que la retención lo vio (`ultima_fecha_valida`) Y esa misma noche `--retencion` intentó comprobarlo
  y falló; si la cuota no dejó intentarlo, se aplaza. La primera noche solo se marca. La lectura estricta (borrar
  también las cifras de más de 30 días) queda como opción apagada, `BORRAR_CIFRAS_ANTIGUAS`. El script de aplicación
  muestra `--retencion --vista-previa`. Detalle en `.ai/docs/historial_publicaciones.md` y
  `.ai/docs/metricas_diarias.md` (con la lista de métricas derivadas para decisión del dueño).
- **YouTube, desconectar o acceso revocado.** `cuentas_oauth.desconectar` revoca en Google y además borra al momento,
  en su propio punto de guardado, publicaciones, fotos, días, series, importaciones y cachés del canal y el nombre del
  canal guardado. Un `invalid_grant` de Google (acceso quitado, app en «Testing» que vence a los 7 días, tope de tokens o
  6 meses sin uso) solo deja la cuenta «Hay que reconectarla»: la retención la borra a los 30 días si el dueño no
  reconecta. Conteos en la auditoría (`LogEntry` de borrado, por canal y con los totales de cada noche), nunca
  contenido.
- **Comentarios de YouTube.** Cada hilo muestra el título del video (`ServicioYouTube.titulos`, `videos.list` de
  `snippet`, 1 unidad por página, en vivo y sin guardar) junto al nombre del canal, y el selector «Mostrar» (Publicados,
  Retenidos para revisión: `commentThreads.list?moderationStatus=heldForReview`; `likelySpam` está obsoleto) con la
  insignia del estado (también «Probable spam» si YouTube lo marca).
- **Inglés para grabar.** Pantallas de YouTube y LinkedIn traducidas (catálogo de `whatsapp`) y envueltas en
  `con_idioma`; ver `.ai/docs/idioma_revision_meta.md` § Inglés solo para quien graba.
- **Páginas legales.** `/terminosycondiciones/` enlaza los Términos de YouTube fuera del texto editable; `/privacidad/`
  con política propia agrega el bloque fijo con la Política de Privacidad de Google y la página de seguridad de Google.
- Pruebas: `whatsapp/test_cumplimiento_redes.py`, `youtube.tests`, `linkedin.tests`.
