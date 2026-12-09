# TikTok por OAuth (Login Kit), programado como LinkedIn y YouTube

Decisión del dueño: dejar TikTok "programado" para que funcione en cuanto TikTok apruebe la app. Sin migraciones ni modelos
nuevos: reusa `ConfigOAuthRed` y `SesionWhatsApp(proveedor='tiktok')`. Mismo patrón de `.ai/docs/linkedin_youtube.md`.

## Piezas

- `whatsapp/cuentas_oauth.py`: `tiktok` entra en `REDES`, `NOMBRE_RED` e `ICONO_RED`; `credenciales('tiktok')` traduce la
  `client_key` de Conexiones al `client_id` que usa el resto. `state` de un solo uso, `code` de un solo uso, token con
  renovación y desconexión con revocación son los de siempre. Desde el 2026-12-08 cada cuenta guarda en
  `ConfigOAuthRed.datos` el entorno (`entorno`: Producción o Sandbox) y los 4 últimos caracteres del Client key
  (`clave_app`) del par con el que se canjeó o renovó su acceso (`cuentas_oauth.marcas_de_app`): Conexiones › TikTok lo
  usa para deducir que la app de Producción cargada ahora está aprobada (`.ai/docs/conexiones_plataforma.md` §10
  quindecies).
- `tiktok/oauth.py`: Login Kit v2. Autorización en `www.tiktok.com/v2/auth/authorize/` (permisos separados por comas:
  `user.info.basic`, `video.list`, `video.publish`, `video.upload`), canje, renovación y revocación en `open.tiktokapis.com`.
  Token de acceso de 24 h y de renovación de 365 días (se renueva solo). El flujo web no usa PKCE (`USAR_PKCE = False`); el
  código ya lo soporta si el sandbox lo exigiera.
- `tiktok/api_contenido.py` (`ClienteTikTok`): Display API (perfil y lista de videos con cursor; `videos(crudos=True)` deja en None
  las cifras que TikTok no manda, para el colector de métricas; sin él quedan en 0 como siempre) y Content Posting API
  (opciones de privacidad de la cuenta, iniciar y subir un video por trozos, consultar el estado). Errores con texto propio.
- `tiktok/servicio.py`: `conectar` (vuelta del inicio de sesión), `Servicio.comprobar` (pantalla de cuentas) y
  `mensajeria_activa()`: los mensajes directos (Business Messaging, beta) siguen apagados detrás de la bandera
  `Configuracion.canal_tiktok_activo` más las credenciales "TikTok API for Business" de Conexiones.
- `tiktok/views_oauth.py` y `tiktok/urls.py`: `/tiktok/conectar/` (cuentas conectadas y botón), `/tiktok/oauth/inicio/` y
  `/tiktok/oauth/callback/`, con el permiso de `/tiktok/sesiones/`. La pantalla de sesiones de Business (`/tiktok/sesiones/`) no lista las
  cuentas OAuth; desde el 2026-12-06 su único botón es "Conectar TikTok" (directo a `/tiktok/oauth/inicio/`, con la
  regla de `estado_conexion`) y ya no tiene la ventana "Enlazar una cuenta nueva" ni el formulario de pre-registro. Desde la
  etapa 2a, `/tiktok/sesiones/` y `/tiktok/conectar/` redirigen al tablero (`/whatsapp/sesiones/?red=tiktok`); ver
  `.ai/docs/instagram_comentarios.md` § Un solo "Conectar".

## Botón y mensajes

Sin credenciales de plataforma el administrador ve "Falta configurar" (enlace a Conexiones › TikTok › Credenciales) y el
resto ve "Conectar"; al pulsarlo sin credenciales sale "La plataforma todavía no tiene configurada esta red.", sin 500.

## URI para registrar en TikTok (developers.tiktok.com)

- Redirect URI de Login Kit: `<dirección pública>/tiktok/oauth/callback/`
- Webhook (Business Messaging): `<dirección pública>/tiktok/webhook/`
- Dominio a verificar en URL properties: el de la dirección pública. Las URL exactas salen en Conexiones › TikTok › Datos.

## Qué falta del lado de TikTok

1. App en Live: revisión de la app (App review) con los productos Login Kit, Display API y Content Posting API.
2. Auditoría de Content Posting API: sin ella todo lo publicado queda privado y solo publican 5 usuarios cada 24 horas.
3. Verificación del dominio y de la Redirect URI en "URL properties".
4. Para mensajes directos: acceso al programa beta de Business Messaging en TikTok API for Business.
5. Los permisos `video.list`, `video.publish` y `video.upload` se aprueban junto con la app.

## Publicar un video y ver los videos (6-dic-2026)

Lo que pide el video demo de la revisión de TikTok (Login Kit + Content Posting API Direct Post; permisos
`user.info.basic`, `video.list`, `video.publish`, `video.upload`):

- **Publicar** (`video.upload` + `video.publish`): Planificador › Nueva pieza › tipo **Video** › una cuenta de TikTok.
  Detalle en `.ai/docs/planificador_contenido.md` § «Video propio en TikTok». El cliente (`ClienteTikTok`):
  `opciones_de_publicacion()` devuelve todo `creator_info` (privacidad, comentarios/dúo/stitch apagados, duración
  máxima, apodo, usuario y foto); `publicar_video(titulo, archivo, tamaño, privacidad, opciones, tipo, al_iniciar)` no
  elige la privacidad por la persona (si la cuenta ya no la permite o no viene, `ErrorRed` y no publica; antes bajaba
  sola a la primera), manda `disable_comment/duet/stitch` y `brand_content_toggle/brand_organic_toggle`, guarda el
  `publish_id` con `al_iniciar` antes de subir, sube por trozos leyendo del archivo (hasta 64 MB entero; más, trozos de
  64 MB y el último con el resto, `total = tamaño // trozo`) con el `Content-Type` de la extensión; `estado_publicacion`
  devuelve también `id_post` (`publicaly_available_post_id`, solo si es público y pasó la moderación). Textos propios
  para `reached_active_user_cap`, `privacy_level_option_mismatch` y los `fail_reason` (`FALLOS`).
- **Videos** (`video.list`): Publicaciones › TikTok › Videos (`/publicaciones/tiktok/videos/`), con portada, texto,
  fecha, vistas, me gusta, comentarios y compartidos en vivo (`ServicioTikTokOAuth.listar_publicaciones`, 20 por
  cuenta). La red la concede la llave `/publicaciones/tiktok/` (desde el 2026-12-08; `/tiktok/publicaciones/`,
  `tiktok/view_publicaciones.py`, solo redirige allí), igual que `/publicaciones/instagram/` concede Instagram; sin ventana de comentarios. Para
  darlo a los roles que ya ven Instagram o Facebook: `python scripts/agregar_permiso_publicaciones_tiktok.py` (vista
  previa) y `--aplicar` (con respaldo; `--revertir RESPALDO`). Si TikTok no entrega videos (en modo de prueba son
  privados), la lista lo explica en vez de parecer un error.
- **Perfil** (`user.info.basic`): `/tiktok/conectar/` muestra el nombre y la foto (`datos['imagen']`; las cuentas
  conectadas antes guardaron `avatar` y se leen igual; «Comprobar» refresca la foto, que TikTok entrega con vencimiento),
  «Publicaciones» (a la lista de videos), «Publicar video» (al Planificador con el tipo Video) y **Desconectar**, que
  revoca el token en `/v2/oauth/revoke/` y borra los tokens. Si TikTok no confirma, dice dónde quitar el permiso en la
  app (Perfil › Configuración y privacidad › Seguridad › Apps y servicios).
- `ConfigOAuthRed.red` ya tiene `tiktok` en sus opciones (migración `whatsapp 0088_video_tiktok`).
- **Auditoría**: mientras TikTok no apruebe la auditoría de Content Posting, todo sale privado (Solo yo), hasta 5
  cuentas por día y todas privadas. La pantalla lo avisa (no es un error). Cuando la aprueben, el administrador pone el
  `ParametroSistema` `tiktok_publicacion_auditada` = `1` y el aviso se va.

- **Enviar como borrador** (`video.upload` por separado de `video.publish`): `enviar_video_borrador` (inbox) y
  `publicar_fotos(..., borrador=True)` (`MEDIA_UPLOAD`); fotos y carrusel de fotos con `publicar_fotos` (`PULL_FROM_URL`
  desde `/media/`, dominio verificado). Detalle en `.ai/docs/planificador_contenido.md` § «Dos formas de enviar y fotos».
- La tarjeta de Redes conectadas (`whatsapp/templates/whatsapp/sesiones/_card.html`) muestra el nombre visible de la
  cuenta OAuth (`user.info.basic` no entrega el @usuario) en vez de «Pendiente de username».

Pendiente: la bandeja de comentarios de TikTok por OAuth (no hay permiso de comentarios en Login Kit).

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py tiktok.test_oauth
    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_planificador_tiktok
