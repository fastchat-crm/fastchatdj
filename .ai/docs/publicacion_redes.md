# Publicación en redes — preparación del módulo de contenido con IA

Fecha de consulta: 2026-11-26. Idioma: español neutro. Documento de preparación, sin código.

Método y límites de esta investigación:
- Código local: lectura de `/home/fastchat/staging_diseno/fastchatdj` (solo lectura). No se tocó producción, no se ejecutó nada, no se leyeron `credenciales.json` ni `settings.py`.
- Documentación oficial: se consultó mediante búsqueda restringida a los dominios oficiales (developers.facebook.com, developers.tiktok.com, learn.microsoft.com/linkedin y páginas oficiales de cada proveedor). La búsqueda devolvió resúmenes de las páginas oficiales con su URL; no se descargó el texto completo de cada una. Por eso cada dato lleva su URL, y lo que no apareció o apareció contradictorio queda marcado **sin confirmar** o **conflicto**. Antes de construir, un humano debe abrir la URL citada para los datos que gobiernan el diseño (marcados con `[verificar]`).
- Segunda pasada (misma fecha): tres ayudantes leyeron páginas completas (WhatsApp, TikTok Content Posting, LinkedIn, precios de video, licencias). Donde su lectura completa difiere de mi resumen de búsqueda, prevalece la lectura completa y se indica con "(lectura completa)". Los precios de WhatsApp en Ecuador NO se pudieron leer de la tarifa oficial de Meta; solo hay cifras de terceros.

---

## 1. Qué existe hoy en fastchat

Actualización 2026-12-08 (lote integrar_permisos_red): la grilla por red de Instagram y Facebook (`publicacionesSocialView`, `whatsapp/view_publicaciones_social.py`, y sus wrappers `instagram/view_posts.py` y `facebook/view_posts.py`) se borró. `/instagram/publicaciones/` y `/facebook/publicaciones/` solo redirigen a `/publicaciones/<red>/` (`whatsapp/publicaciones_unificadas.py`), que muestra las publicaciones, sus métricas (Facebook: vistas o alcance y clics del mismo pedido) y deja la cuenta en «desconectado» con «Volver a conectar» si Meta rechaza el token. Publicar se hace en el Planificador (`/publicaciones/planificador/`); el formulario rápido de la grilla (`publicar_post`) no se portó. Lo de abajo describe el estado anterior.

| Red | Lo que ya funciona | Evidencia |
|---|---|---|
| Facebook (Página) | Listar publicaciones con métricas (shares, vistas, alcance, clics con `post_media_view`, `post_total_media_view_unique` y `post_clicks` desde 2026-12-01; reintenta sin insights si falta `read_insights`). Publicar texto, texto+link o foto por URL (`POST /{page_id}/feed` o `/photos`). Comentarios por webhook `feed`, responder, ocultar, private reply a DM, reglas comentario→DM. | `meta/instagram.py:371-400` (`MessengerService.publicar_post`), `meta/instagram.py:402` (`listar_publicaciones`), `view_publicaciones_social.py:44-62` (acción `publicar_post`), `.ai/docs/instagram_comentarios.md:12-18` |
| Instagram (cuenta profesional) | Listar publicaciones; publicar UNA imagen con pie de foto (container → `media_publish`; exige URL pública, rechaza si no hay imagen). Comentarios, responder, ocultar, private reply, reglas comentario→DM, sincronización de comentarios en vivo. | `meta/instagram.py:177-201`, `meta/instagram.py:121` (`listar_publicaciones`), `whatsapp/funciones_comentarios.py:67` (`_persistir_comentario`), `:671` (`responder_comentario`), `:688` (`ocultar_comentario`) |
| WhatsApp | Campañas masivas texto/plantilla/media con segmentación por etiquetas, throttle por minuto y tope diario por nivel Meta (`TIER_50`…`TIER_10K`). Plantillas Meta con encabezado NONE/IMAGE/VIDEO/DOCUMENT, creación y sincronización contra Meta (handle de ejemplo). Mensajes programados por contacto (solo Baileys). | `whatsapp/models.py:2525` (`Campana`), `:2635` (`EnvioCampana`), `:1917-1955` (`HEADER_TIPOS_PLANTILLA`, `PlantillaWhatsApp`), `meta/whatsapp.py:810-845` y `:933` (header media), `cron_jobs/ejecutar_campanas.py:32-36` (tiers), `whatsapp/models.py:1523` (`MensajeWhatsAppProgramado`), `.ai/docs/funcionalidades.md:43-44,64-66` |
| TikTok | Solo mensajería y comentarios: `ConfigTikTok` con tokens OAuth de Business, webhook `/tiktok/webhook/`, `TikTokService` para DMs, inbox de comentarios (`ComentarioSocial` canal tiktok). La documentación misma dice que depende de la aprobación beta de Business Messaging. NO hay nada de publicación. | `whatsapp/models.py:2775`, `tiktok/servicio.py:27`, `tiktok/README.md:1-10`, `.ai/docs/tiktok_integracion.md:1-9` |
| LinkedIn | Nada. `capacidades.py` lo declara "todavía no disponible". | `whatsapp/capacidades.py:13,41` |

Comentarios y reglas (comunes a IG/FB/TikTok): `ComentarioSocial` (`whatsapp/models.py:3014`), `ReglaComentario` (`:3079`, keywords, publicación específica, respuestas públicas rotativas, DM), motor en `whatsapp/funciones_comentarios.py`, cron `reconciliar_comentarios.py` y `enviar_seguimientos_comentarios.py`.

**Lo que NO existe en ninguna red:** programación de publicaciones propias (no hay modelo de "publicación programada"; el único programador existente es por contacto, `MensajeWhatsAppProgramado`), carrusel, video, Reels, historias, borradores, calendario, ni almacenamiento de medios con URL pública estable (Instagram y TikTok lo exigen). El estudio previo ya lo ubicó como "incremental sobre `meta/`" (`.ai/docs/estudio_gohighlevel.md:202-203`).

**Planificador de contenido (lote 1, 2026-11-27):** ya hay programación propia para Facebook (feed y fotos) e Instagram
(feed): `PublicacionProgramada` y `DestinoPublicacion` (`whatsapp/models.py`, migración 0075), borradores con
aprobación por pieza, calendario en `/publicaciones/planificador/` y la tarea `cron_jobs/publicar_programadas.py` cada
5 minutos, con reserva atómica, Instagram en dos fases (`InstagramService.crear_contenedor` / `publicar_contenedor`),
tolerancia de 3 h (historias 1 h), reintentos y cupo de 24 h. Las imágenes se suben a `media/planificador/` con nombre
uuid4 y URL pública estable (`BASE_URL_PRODUCCION`), y se borran 30 días después de publicadas. Historias, IA y video
siguen pendientes (lotes 2 a 4). Detalle: `.ai/docs/planificador_contenido.md`.

Recursos del servidor útiles para video (medido en el host de staging): ffmpeg instalado (`/usr/bin/ffmpeg`), 4 CPU, 15 GB de RAM (9 GB en uso, 6 GB disponibles); Whisper (`whatsapp/transcribe_whatsapp_audio.py:4,47-55`, usa ffmpeg en `:12`); Piper TTS (`voz/services.py:1-23`, `scripts/descargar_piper_voz.py`).

---

## 2. Lo verificado en documentación oficial

### 2.1 Facebook Páginas

- Permisos para publicar: `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`, con token de Página de alguien que pueda crear contenido. [Posts](https://developers.facebook.com/documentation/pages-api/posts), [Publish a video](https://developers.facebook.com/docs/video-api/guides/publishing/). Consulta 2026-11-26.
- Programación nativa: sí. Publicaciones de feed con `published=false` + `scheduled_publish_time`; la guía dice entre 10 minutos y 30 días, la referencia de Feed dice entre 10 minutos y 75 días (**conflicto**, usar el mínimo: 30 días). Videos en `/{page_id}/videos`: entre 10 minutos y 6 meses. Reels programados: más de 10 minutos y hasta 29 días, con `video_state=SCHEDULED`. [Feed](https://developers.facebook.com/docs/graph-api/reference/page/feed/), [Page Videos](https://developers.facebook.com/docs/graph-api/reference/page/videos/), [Reels Publishing](https://developers.facebook.com/documentation/video-api/guides/reels-publishing.md).
- Reels de Página: flujo de 3 pasos en `/{page-id}/video_reels` (iniciar sesión, subir, publicar); tope de 30 Reels publicados por API en 24 horas móviles. Mismas fuentes. `[verificar]`
- Historias de Página: sí. Foto: subir a `/page_id/photos` con `published=false` y luego `/page_id/photo_stories` (foto máx. 10 MB). Video: `/page_id/video_stories` en 3 pasos, 3 a 90 s según la página (tope 60 s si es un Reel publicado como historia). [Page Stories API](https://developers.facebook.com/documentation/video-api/page-stories-api). `[verificar]` por inconsistencia interna de los límites de duración.
- Texto, foto, link y varias fotos: texto y foto ya cubiertos por el código actual; varias fotos por la misma API de Páginas (**sin confirmar el detalle** de `attached_media`; no apareció en los resultados).

### 2.2 Instagram (cuentas profesionales)

- Formatos por API: imagen, carrusel (hasta 10 elementos entre imágenes y videos; cuenta como 1 publicación; el recorte sigue la primera imagen, 1:1 por defecto), Reels, historias. [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing). Consulta 2026-11-26.
- Imagen de feed: relación entre 4:5 y 1.91:1, ancho máx. 1440. Reels: MOV o MP4, 23–60 FPS, 9:16 recomendado, 3 s a 15 min, máx. 300 MB. Historias: 3 a 60 s, máx. 100 MB, sin stickers (enlace, encuesta, ubicación) por API; solo cuentas business. Mismas fuentes.
- URL pública: el medio debe estar en un servidor accesible públicamente en el momento de publicar (Meta lo descarga). Existe subida resumible (`upload_type=resumable`, `rupload.facebook.com`) pero solo para apps con Facebook Login for Business. [IG User Media](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media/).
- Programación nativa: la documentación no ofrece un parámetro de programación; recomienda que la app aplique el límite por su cuenta "si permite programar". Es decir, el programador es de fastchat (cron que publica a la hora). **Sin confirmar** que no exista otra vía; no se halló ninguna.
- Límite diario: **conflicto**. La guía vigente dice 100 publicaciones por API en 24 horas móviles; la referencia de `content_publishing_limit` dice cuota 50. Consultar `GET /<IG_ID>/content_publishing_limit` en vivo para el valor real de cada cuenta. [Content Publishing Limit](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit).
- Dos modos de inicio de sesión:
  - Con inicio de sesión de Instagram (Business Login for Instagram): permisos `instagram_business_*` (publicar: `instagram_business_content_publish`), token de usuario de Instagram, host `graph.instagram.com`, NO requiere Página de Facebook.
  - Con inicio de sesión de Facebook: permisos `instagram_*` (publicar: `instagram_content_publish` + `pages_read_engagement`), token de Página, host `graph.facebook.com`, requiere Página de Facebook vinculada; añade etiquetas de anuncios en colaboración y etiquetado de productos. Ambos publican fotos y videos de feed.
  - [Overview](https://developers.facebook.com/documentation/instagram-platform/overview), [Permisos](https://developers.facebook.com/docs/permissions). El código actual usa `graph.facebook.com` y `ig_user_id` (`meta/instagram.py:16,196`), es decir, el modo con Facebook.
  - La página de App Review escribe el permiso de Instagram Login como `..._content_publishing` (con "-ing") y el resto como `..._content_publish`: verificar el nombre exacto en el panel de la app.
- App Review y verificación: una app que sirve a varios negocios (Tech Provider) necesita App Review y Advanced Access; Advanced Access exige además Business Verification; adicionalmente la "Access Verification" (verificación de Tech Provider) es un control independiente que rechaza con error 100 las llamadas con permisos listados, incluido `instagram_business_content_publish`, si el negocio que reclama la app no está verificado. La revisión exige screencast con el flujo de login completo y una publicación de ejemplo. [App Review](https://developers.facebook.com/documentation/instagram-platform/app-review), [Access Verification](https://developers.facebook.com/documentation/development/release/access-verification.md).
- Plazos: Meta dice que la decisión de App Review debería llegar cerca de **una semana** tras enviar; Access Verification, cerca de **5 días** tras completar el formulario; Business Verification: **sin plazo oficial confirmado** (la guía solo dice "te avisamos por correo"; hay reportes de más de 3 semanas pendiente, anecdóticos). [App Review walkthrough](https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review/submission-guide), [Access Verification](https://developers.facebook.com/documentation/development/release/access-verification).

### 2.3 WhatsApp: qué se puede "publicar"

- No existe API oficial para publicar en Canales ni en Estados: en la documentación de la Plataforma de Negocios de WhatsApp no apareció ningún endpoint de publicación. La Cloud API cubre conversaciones uno a uno y grupos; la Meta Content Library API solo LEE actualizaciones de canales (últimos 30 días), no publica. Se marca como "sin evidencia en la documentación oficial", no como "prohibido". [About the platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform), [WhatsApp channel updates (Content Library)](https://developers.facebook.com/docs/content-library-and-api/content-library-api/guides/wa-channel-update). El único equivalente real de "publicar" es la plantilla de marketing a una lista con consentimiento (opt-in).
- Encabezados de plantilla: imagen, video o documento (el documento debe ser PDF; no hay pie de foto en plantillas multimedia). Imagen JPEG/PNG máx. 5 MB (8 bits RGB/RGBA); video MP4/3GP máx. 16 MB, H.264 + AAC, perfil Main/Baseline sin B-frames (el High con B-frames falla en Android). El archivo se sube con la Resumable Upload API para obtener el handle. [Media](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media), [Media card carousel templates](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/marketing-templates/media-card-carousel-templates/).
- (lectura completa) La página de componentes de plantilla lista los formatos de encabezado IMAGE, VIDEO, GIF y DOCUMENT (GIF: mp4 de máx. 3,5 MB, solo en Marketing Messages API). La página de plantillas no da tamaños propios; los límites generales de medios son imagen JPEG/PNG/WebP estática 5 MB y 4.096 px por lado, video MP4/3GP 16 MB, documento 100 MB. Si esos límites generales valen igual para el encabezado de plantilla: **sin confirmar**. [Componentes](https://developers.facebook.com/docs/whatsapp/business-management-api/message-templates/components), [Media](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media).
- Límites de envío: ahora por portafolio comercial (no por número). Niveles 2.000 / 10.000 / 100.000 / ilimitado por 24 horas móviles de destinatarios únicos fuera de la ventana de atención; un portafolio nuevo empieza en **250**. Para llegar a 2.000: verificar el negocio, o enviar 2.000 mensajes de marketing entregados a números únicos en 30 días con plantillas de alta calidad; luego sube un nivel si usa al menos la mitad en 7 días. Plantillas máx.: 250 por cuenta de mensajería si el portafolio no está verificado, 6.000 si lo está. [Messaging Limits](https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits). Nota para el código: `ejecutar_campanas.py:32-36` aún modela `TIER_50/250/1K/10K` por número; hay que alinearlo con el modelo por portafolio.
- (lectura completa) Niveles: 250 (inicial), 2.000, 10.000, 100.000 e ilimitado; la página ya no menciona el nivel de 1.000. Subida automática con calidad alta y uso de al menos la mitad del límite en 7 días (se aplica en hasta 6 horas). Campo de consulta `whatsapp_business_manager_messaging_limit` (`messaging_limit_tier` está deprecado). Rendimiento por defecto 80 mensajes por segundo por número. Fecha exacta del cambio a límites por portafolio: **sin confirmar**. Opt-in obligatorio antes de enviar plantillas. [Cloud API overview](https://developers.facebook.com/docs/whatsapp/cloud-api/overview), [Messaging limits](https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits).
- Precio por mensaje: Meta cobra por mensaje de plantilla (categorías marketing, utilidad, autenticación). La página oficial dice "actualizada 30-sep-2026, vigente 1-oct-2026" y lista Ecuador (código 593); en octubre 2026 hubo alzas en 7 mercados de marketing. [Pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing). **El valor oficial para Ecuador NO se pudo leer** (la tarifa está en un CSV/PDF descargable). Cifras de terceros para Ecuador, no oficiales: marketing de 0,074 a 0,085 USD, utilidad/autenticación de 0,011 a 0,017 USD (Infobip, Whautomate, otros; una fuente aislada da 0,022 y 0,003 y parece de 2025). [Infobip](https://www.infobip.com/whatsapp-business/pricing). **Tratar como orden de magnitud, no como precio.**
- (lectura completa) Solo se cobra el mensaje entregado; los mensajes del usuario al negocio no se cobran. **Desde el 1-oct-2026 se cobran los mensajes de servicio** que antes eran gratis (1.000 gratis al mes por número) y también los de utilidad dentro de la ventana de atención. Los escalones por volumen aplican solo a utilidad y autenticación, por portafolio, y se reinician cada mes. Los cambios de tarifa ocurren solo el día 1 de cada trimestre, con aviso mínimo de un mes. Ecuador (593) cae en "Rest of Latin America" (15 mercados); Argentina, Brasil, Chile, Colombia, México y Perú tienen tarifa propia. Las tarifas se publican en CSV/PDF por moneda, no en el HTML: cifras oficiales **sin confirmar**. [Pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing).
- **Retiro de los mensajes de marketing en Cloud API (impacta el código actual):** Meta anunció que Cloud API dejará de soportar mensajes de marketing el **13-oct-2027**; desde el **13-abr-2027** las cuentas de mensajería nuevas ya no podrán enviarlos por Cloud API; utilidad, autenticación y servicio siguen en Cloud API. Los de marketing pasan a la **Marketing Messages API for WhatsApp** (disponibilidad general desde el 19-nov-2025; se aplican las mismas tarifas de marketing desde el 1-jul-2025; precio máximo por mensaje en beta limitada, obligatorio en geografías elegibles con disponibilidad general prevista para el 2.º trimestre de 2027; las cuentas con modelo OBO deben transferirse al cliente). Las campañas de fastchat (`whatsapp/view_campanas.py`, `meta/whatsapp.py`) envían plantillas por Cloud API: habrá que migrar el envío de plantillas de categoría marketing a esa API antes de abril de 2027. [Marketing Messages API](https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/overview), [Max price](https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/pricing/). La API On-Premises ya está retirada (último cliente caducó el 23-oct-2025).

### 2.4 TikTok Content Posting API

Es un producto distinto de la Business Messaging API que usa fastchat hoy: Content Posting vive en developers.tiktok.com (app de desarrollador con scopes `video.publish` / `video.upload`, autorización del creador); la mensajería empresarial y los comentarios vienen del portal Business API (beta, `.ai/docs/tiktok_integracion.md:1-9`). Son aplicaciones, aprobaciones y tokens separados; los tokens de `ConfigTikTok` (`whatsapp/models.py:2775`) NO sirven para publicar. **Sin confirmar** la relación con el portal Business API (no se visitó) y si una misma app puede tener ambos productos; asumir apps separadas. [Get Started – Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-get-started). Consulta 2026-11-26.

- Modos: publicación directa (`video.publish`) y carga a bandeja/borrador (`MEDIA_UPLOAD`, el usuario termina en la app; scope `video.upload`). Video y fotos. [Direct Post](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post), [Upload](https://developers.tiktok.com/docs/en/content-posting-api-reference-upload-video), [Photo](https://developers.tiktok.com/docs/en/content-posting-api-reference-photo-post).
- Apps sin auditar: todo contenido queda en modo **privado**; hasta **5 usuarios en 24 horas** y sus cuentas deben ser privadas al publicar; publicar en cuenta pública devuelve 403 `unaudited_client_can_only_post_to_private_accounts`. Para levantarlo hay que pasar auditoría de cumplimiento. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines).
- Plazos: revisión de la app "de varios días a dos semanas" (FAQ de App Review), proceso manual y sin garantías; **plazo de la auditoría de publicación: sin confirmar**. [App Review FAQ](https://developers.tiktok.com/docs/en/getting-started-faq).
- Video (lectura completa): MP4 (recomendado), WebM y MOV; códecs H.264 (recomendado), H.265, VP8 y VP9; 23 a 60 FPS; 360 a 4096 px por lado; hasta 4 GB; todos los creadores publican 3 minutos y algunos 5 o 10; máximo por API 10 minutos; el tope real por cuenta viene en `max_video_post_duration_sec`. Subida por trozos de 5 a 64 MB (el último hasta 128 MB), de 1 a 1000 trozos; archivos menores de 5 MB en una parte. El `upload_url` vale 1 hora. [Media Transfer Guide](https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide), [Direct Post](https://developers.tiktok.com/doc/content-posting-api-reference-direct-post).
- Fotos: hasta 35 imágenes por publicación, WebP o JPEG, máx. 1080p y 20 MB cada una, solo `PULL_FROM_URL`; descripción hasta 4000 caracteres UTF-16 (el título, 90). Mismas fuentes.
- Fotos, detalle (lectura completa): endpoint `/v2/post/publish/content/init/` con `media_type=PHOTO` y `post_mode` `DIRECT_POST` o `MEDIA_UPLOAD` (este último exige la app de TikTok 31.8 o superior). Solo `PULL_FROM_URL`, desde dominio o prefijo verificado en las propiedades URL de la app (un dominio verificado cubre subdominios; un prefijo solo sus rutas exactas; las redirecciones 3xx se consideran inválidas). Qué significa exactamente "máximo 1080p" (ancho y alto): **sin confirmar**.
- Campos de video: `privacy_level` (PUBLIC_TO_EVERYONE, MUTUAL_FOLLOW_FRIENDS, FOLLOWER_OF_CREATOR, SELF_ONLY), `title` hasta 2200, `disable_duet`, `disable_stitch`, `disable_comment`, `video_cover_timestamp_ms`, `brand_content_toggle`, `brand_organic_toggle` e **`is_aigc`** (marca el contenido generado con IA; conviene activarlo en todo video que genere el módulo de IA). Scopes: `video.publish` (directa, información del creador), `video.upload` (bandeja), fotos con cualquiera de los dos. Hay que mostrar la declaración "Al publicar aceptas la Confirmación de uso de música de TikTok" (y la política de contenido de marca si aplica) y consultar el estado con `publish/status/fetch` o webhooks. Aplicación y token se obtienen con Login Kit. [Get Started](https://developers.tiktok.com/doc/content-posting-api-get-started), [Content Sharing Guidelines](https://developers.tiktok.com/doc/content-sharing-guidelines).
- `PULL_FROM_URL`: https, sin redirecciones, accesible durante toda la descarga (expira 1 hora tras iniciar); la URL debe estar bajo un dominio o prefijo **verificado** por el cliente de la API, si no, 403 `url_ownership_unverified`. Alternativa `FILE_UPLOAD` por trozos. Mismas fuentes.
- Límites de peticiones (lectura completa): 6 por minuto por token de usuario en Direct Post, Upload y Photo; 20 por minuto en la consulta de información del creador; error 429 `rate_limit_exceeded`. Tope diario orientativo de ~15 publicaciones por cuenta de creador (compartido entre todos los clientes; no es un límite fijo documentado). En cargas a bandeja, máximo 5 envíos pendientes en 24 horas (`spam_risk_too_many_pending_share`). Existe `reached_active_user_cap` (tope de usuarios activos por cliente) sin cifra publicada: **sin confirmar**.
- Requisitos de interfaz (obligatorios para pasar auditoría): consultar `creator_info` al abrir la pantalla de publicar y mostrar el apodo del creador; el nivel de privacidad lo elige el usuario manualmente de las opciones devueltas, **sin valor por defecto**; casillas de comentarios, dúo y puntada desactivadas por defecto y en gris si el creador las bloqueó (dúo y puntada no aplican a fotos); la divulgación de contenido comercial apagada por defecto, con opciones "marca propia" / "contenido de marca" y botón de publicar deshabilitado hasta elegir una si se activa; el contenido de marca no puede ser privado; mostrar vista previa, no añadir marcas de agua ni logos, enviar el medio solo tras consentimiento expreso e informar que el procesamiento puede tardar minutos. [Content Sharing Guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines). Consecuencia de diseño: la publicación **automática sin pantalla humana** (por ejemplo, programada por IA sin que la persona elija la privacidad) choca con estas reglas. Hay que diseñar un paso de confirmación por publicación o por preset aprobado. `[verificar con TikTok si se admite programar]`.

### 2.5 LinkedIn (páginas de empresa)

- Posts API: `POST /rest/posts` con cabeceras `Linkedin-Version: AAAAMM` y `X-Restli-Protocol-Version: 2.0.0`. Texto, imagen, varias imágenes (2 a 20, solo orgánicas, JPG/GIF/PNG, GIF hasta 250 cuadros), video, documento (PPT, PPTX, DOC, DOCX, PDF) y más. Publicar como organización requiere `w_organization_social` con rol de página ADMINISTRATOR, DIRECT_SPONSORED_CONTENT_POSTER o CONTENT_ADMIN. [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api), [MultiImage](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/multiimage-post-api). Consulta 2026-11-26.
- Video: subida por la Videos API (trozos de 4 MB), 3 segundos a 30 minutos, MP4; el tamaño máximo es **conflicto** en la misma página (500 MB en la tabla, 5 GB en el esquema). [Videos API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api).
- (lectura completa) Formatos orgánicos: texto, imagen (JPG, GIF, PNG; menos de 36.152.320 píxeles; GIF hasta 250 cuadros; tamaño máximo en MB: **sin confirmar**), video, documento (PPT, PPTX, DOC, DOCX, PDF, **hasta 100 MB y 300 páginas**), artículo (sin extracción de la URL: hay que enviar título, descripción y miniatura) y celebración; varias imágenes y encuesta solo orgánicas; el carrusel es solo patrocinado. Al crear solo se acepta `PUBLISHED`: no hay programación nativa (**sin confirmar** que no exista). Subtítulos de video: solo en inglés. **La versión de marketing 202601 se retira el 15-01-2027**: fijar `Linkedin-Version` a una versión vigente y planificar su renovación. [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api), [Documents API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/documents-api).
- Programación nativa: **sin confirmar** (no apareció en los resultados). Diseñar el programador del lado de fastchat.
- Producto y acceso: Community Management API, **debe ser el único producto asociado a esa app de desarrollador**, solo para organizaciones legales registradas y casos de uso comerciales. Todas las apps empiezan en nivel Development (500 llamadas/app y 100/miembro por 24 h, sin BATCH_GET ni webhooks de acciones sociales, hay que terminar el desarrollo en 12 meses); el nivel Standard se pide aparte: grabación de pantalla de cada caso de uso con el flujo OAuth completo, política de privacidad válida y cumplimiento del almacenamiento de datos. Si lo rechazan, hay que crear una app nueva. [Overview](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview), [App Review](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review), [Increasing Access](https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access).
- (lectura completa) Requisitos de la revisión: organización legal registrada y uso comercial, correo corporativo (los personales no pasan), un super admin de la Página que verifique la app; para Standard, una grabación de pantalla descargable en alta resolución que muestre un comentario de miembro y campos de perfil del comentarista; un rechazo obliga a crear otra app. Límites de Development: 500 llamadas diarias por app y 100 por miembro (antes 100 y 10); Standard no publica sus límites (se ven en Analytics del portal). Páginas permitidas en Development y plazos oficiales: **sin confirmar**. `r_member_social` no acepta solicitudes. [App Review](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review).
- Plazo: la guía de soporte de partners habla de hasta **30 días hábiles** para una subida de nivel; un caso público reporta 40 días hábiles sin respuesta (anecdótico). [Partner Support](https://learn.microsoft.com/en-us/linkedin/shared/linkedin-api-partner-support-guide).
- Límites: topes diarios por app y por miembro (reinician a medianoche UTC); los límites por endpoint no son públicos, salen en la pestaña Analytics del portal tras llamarlo. [Rate limits](https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/rate-limits).
- Lo que NO se puede: no apareció ninguna API pública de mensajes directos (mensajería directa: no consultada por lectura completa, **sin confirmar**; la mención de "solo partners aprobados" proviene de una pregunta de comunidad). Comentarios de la Página: se pueden leer, responder (con `parentComment`), editar y borrar; permisos `r_organization_social_feed` / `w_organization_social_feed`, mientras la Posts API habla de `r_/w_organization_social` (**conflicto de nombre**, verificar en el panel). Retención de datos de miembros: mis búsquedas dieron 48 horas para actividad social y 24 horas para perfil básico de quien solo comentó, y borrado inmediato si el usuario lo pide; pero la lectura completa de la página de requisitos de almacenamiento falló (404) y los Términos de la Marketing API no se leyeron, así que **trátese como sin confirmar hasta leerlo** `[verificar con abogado]`. Desactivar comentarios en una publicación borra todos sus comentarios. [Data storage](https://learn.microsoft.com/en-us/linkedin/marketing/data-storage-requirements), [Restricted uses](https://learn.microsoft.com/en-us/linkedin/marketing/restricted-use-cases), [API Terms](https://www.linkedin.com/legal/l/api-terms-of-use), [Comments API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/comments-api).

---

### 2.6 Threads (opcional)

- Es una API oficial de Meta, con permisos y app propios (caso de uso "Threads API" en el panel de Meta). **Sin confirmar** si puede compartir la misma app de Meta que Instagram/Facebook: la documentación describe un caso de uso separado dentro de la app. Se podría probar sobre la misma app; no se verificó. [Overview](https://developers.facebook.com/documentation/threads/overview), [Caso de uso Threads](https://developers.facebook.com/documentation/development/create-an-app/threads-use-case.md). Consulta 2026-11-26.
- Qué se publica: texto, imagen, video y carrusel (2 a 20 elementos; cuenta como 1 publicación). Flujo de 2 pasos (crear contenedor, publicar); carrusel en 3. Texto máx. 500 caracteres. [Posts](https://developers.facebook.com/docs/threads/posts/).
- Permisos: `threads_basic`, `threads_content_publish` (publicar), `threads_manage_replies` (responder). La referencia de permisos advierte que `threads_content_publish` está prohibido en apps de consumo. [Permisos](https://developers.facebook.com/docs/permissions).
- Límites: 250 publicaciones por API en 24 horas móviles por perfil y 1.000 respuestas en 24 horas; hay un endpoint de consulta del uso. Meta recomienda que la app aplique el límite si permite programar: la programación es del lado de fastchat. Mismas fuentes.
- Especificaciones de video e imagen (formato, duración, tamaño) y plazos de App Review de Threads: **sin confirmar** (no aparecieron en los resultados).
- Hoy en fastchat: nada (no hay canal `threads` en `CONFIG_PUBLICACIONES_CANAL`).

### 2.7 Comentario → mensaje privado automático, por red

El pedido del dueño: publicar algo y que a quien comente le llegue automáticamente un mensaje con un link. fastchat ya lo hace para Instagram y Facebook con `ReglaComentario` (`whatsapp/models.py:3079`) y el motor en `whatsapp/funciones_comentarios.py` (`_keywords_coinciden` `:206`, `elegir_respuesta_publica` `:225`).

| Red | Respuesta privada a un comentario | Cuántos mensajes | Plazo | Permiso | Responder en público por API |
|---|---|---|---|---|---|
| Instagram | Sí ("private replies"), `POST .../messages` con el `comment_id` como destinatario | 1 por comentarista; más solo después de que la persona responda, dentro de 24 h de su respuesta. En transmisiones en vivo, solo durante la transmisión | 7 días desde el comentario | Facebook Login: `instagram_manage_comments` y `pages_messaging`; Instagram Login: `instagram_business_manage_messages` (**sin confirmar** cuál exige el endpoint en cada modo); requiere Advanced Access | Sí (ya implementado: `meta/instagram.py` responder/ocultar) |
| Facebook | Sí ("private replies") a comentarios de publicaciones, Reels y grupos | 1; luego rige la ventana de 24 h cuando la persona responde | 7 días | `pages_messaging` con token de Página de quien tenga la tarea MESSAGING | Sí (`POST /{comment_id}/comments`, ya implementado) |
| TikTok | Sí, pero es otra función: "direct reply" de Business Messaging para comentarios de alta intención (evento `im_receive_high_intent_comment`, ajuste `/business/message/direct_reply/update/`, parámetro `direct_reply` en `/business/message/send/`). El formato exacto de la petición: **sin confirmar** | **Sin confirmar** | **Sin confirmar** | Business API (beta de mensajería, aprobación aparte, solo cuentas Business fuera de EE. UU./EEE/Suiza/Reino Unido, ver `.ai/docs/tiktok_integracion.md:11-17`) | Sí, `/business/comment/reply/create/` con permiso "Manage Account Comment" (texto hasta 1200 caracteres desde ago-2026, acepta imagen) |
| LinkedIn | **No hay vía oficial**: no apareció ninguna API de mensajes directos ni de respuesta privada | No aplica | No aplica | No aplica | Sí, Comments API: `POST` en `socialActions/.../comments` con actor = organización y `parentComment` para respuestas anidadas; permiso de escritura de organización (`w_organization_social`; la página de Comments API lista `w_organization_social_feed`: **conflicto de nombre**, verificar en el panel) |
| Threads | **No hay respuesta privada**: la API cubre publicar y responder en el hilo; mensajes directos no existen en la API de Threads (no apareció ninguno en los resultados) | No aplica | No aplica | `threads_manage_replies` para responder en público | Sí, hasta 1.000 respuestas por 24 h; las respuestas son de texto (**confirmado solo para anuncios**) |

Fuentes: [Instagram private replies](https://developers.facebook.com/documentation/instagram-platform/private-replies), [Instagram Messaging private replies](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/private-replies), [Messenger private replies](https://developers.facebook.com/documentation/business-messaging/messenger-platform/discovery/private-replies), [TikTok Reply to a comment](https://business-api.tiktok.com/portal/docs/reply-to-a-comment/v1.3), [TikTok permission scope](https://business-api.tiktok.com/portal/docs/permission-scope/v1.3), [LinkedIn Comments API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/comments-api), [Threads overview](https://developers.facebook.com/documentation/threads/overview). Consulta 2026-11-26.

Consecuencias para el producto: (1) el mensaje del link a quien comenta solo es automático y oficial en **Instagram, Facebook y (con aprobación beta) TikTok**; en LinkedIn y Threads la alternativa es solo la respuesta pública con el link, sin DM. (2) Un solo mensaje por comentarista y 7 días: la regla debe enviarse una vez, el mensaje debe llevar el link ya, y se debe esperar la respuesta de la persona para seguir (ya modelado en `ReglaComentario`: `mensaje_apertura`, `boton_apertura`, `.ai/docs/instagram_comentarios.md:183`). (3) Una publicación nueva generada por IA debe poder crear la `ReglaComentario` asociada (con `media_id` de la publicación recién creada) en el mismo flujo: hoy la regla se limita a una publicación por `media_id`, así que el paso "publicar" debe devolver ese id.

### 2.8 YouTube (videos y Shorts)

Consulta 2026-11-26, búsqueda restringida a developers.google.com y support.google.com (resúmenes de páginas oficiales). Las fuentes oficiales se contradicen en varios puntos de cuota; `[verificar]` en el panel de Google Cloud.
- Publicación: `videos.insert` de la YouTube Data API, archivos hasta 256 GB. Shorts: no hay un endpoint aparte; YouTube clasifica como Short un video cuadrado o vertical de hasta 3 minutos subido desde el 15-oct-2024 en canales normales (el 8-dic-2025 solo aplica a canales oficiales de artista; regla de la ayuda de YouTube, no de la API). [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert), [Shorts de 3 minutos](https://support.google.com/youtube/answer/15424877?hl=en).
- Cuota: valor por defecto de **100 llamadas diarias a `videos.insert`** en su propio cupo (desde el 1-jun-2026), más 10.000 unidades diarias para el resto de métodos; la referencia de `videos.insert` lista costo de 1 unidad en ese cupo. **Conflicto:** el historial de revisiones dice que el costo bajó de ~1.600 a ~100 unidades en dic-2025, y la calculadora de cuota aún dice 1.600. Para cuota mayor hay que pasar la auditoría de cumplimiento. [Resumen](https://developers.google.com/youtube/v3/getting-started?hl=en), [Quota and Compliance Audits](https://developers.google.com/youtube/data/guides/quota_and_compliance_audits), [Calculadora](https://developers.google.com/youtube/data/determine_quota_cost).
- Videos de proyectos de API sin verificar: **desde el 2-nov-2026 ya no quedan en privado** (el historial de revisiones revierte la política de julio de 2020), y la página de auditoría dice que no hace falta auditoría para subir videos públicos o no listados dentro de la cuota por defecto. Hay copias en caché de otras páginas que aún dicen lo contrario. Muy reciente: confirmar con una subida de prueba antes de prometerlo. [Revision History](https://developers.google.com/youtube/data/revision_history).
- OAuth: el alcance `youtube.upload` se describe como "Manage your YouTube videos". Una app sin verificar muestra la pantalla de advertencia y queda limitada a **100 usuarios nuevos de por vida del proyecto**; en modo de prueba, 100 usuarios de prueba. Alcances sensibles: revisión de unos 10 días; restringidos: semanas y evaluación de seguridad anual (CASA). Si `youtube.upload` y `youtube.force-ssl` son sensibles o restringidos: **sin confirmar** (la FAQ de Google cita la YouTube Data API entre los ejemplos de alcances sensibles). [Unverified apps](https://support.google.com/cloud/answer/7454865?hl=en), [Verification FAQ](https://support.google.com/cloud/answer/9110914?hl=en-GB).
- Comentarios: leer con `commentThreads.list` (1 unidad); publicar comentario nuevo con `commentThreads.insert` (50 unidades); responder con `comments.insert` (50 unidades). Moderación (ocultar/eliminar): sin confirmar. [commentThreads](https://developers.google.com/youtube/v3/docs/commentThreads/list), [comments.insert](https://developers.google.com/youtube/v3/docs/comments/insert).
- Métricas: la YouTube Analytics API (alcance `yt-analytics.readonly`) existe; qué métricas ofrece y su cuota: **sin confirmar** en esta búsqueda. Estadísticas públicas básicas vienen en `videos.list`.
- Mensajería privada: no existe en la API (no apareció ninguna). Comentario a mensaje privado: no aplica.
- Programación nativa: `status.publishAt` en `videos.insert` (video privado que se publica a la hora indicada) es lo que recuerdo del uso habitual de la API, pero **no se confirmó en esta búsqueda**; si no, el programador es de fastchat.
- Hoy en fastchat: nada de YouTube.

### 2.9 LinkedIn cuenta personal (vía rápida)

- El producto **"Share on LinkedIn"** se activa por autoservicio en la pestaña Productos de la app del portal de desarrolladores, sin la revisión de Community Management; concede `w_member_social` (publicar en nombre del miembro autenticado). Se complementa con "Sign In with LinkedIn using OpenID Connect" para obtener el URN de la persona (autor de la publicación). Los tokens duran 60 días; si cambian los alcances, el usuario debe reautenticarse. [Share on LinkedIn](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin), [Getting Access](https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access). La documentación de Marketing dice que publicar en páginas de empresa sí requiere aprobación; la de miembros, no.
- Cautelas: la página de "Share on LinkedIn" es antigua (de hace unos 660 días según la búsqueda) y sus formatos soportados (solo texto y enlace o también imagen y video), el límite diario y si se puede usar la Posts API con autor persona: **sin confirmar**. Los permisos de comentarios de miembro (`w_member_social_feed`) siguen con nombres inconsistentes entre páginas.
- Consecuencia: **Community Management debe ser el único producto de su app** (ver §2.5), así que la vía personal exige una app distinta de la de páginas. Sirve para empezar a publicar en perfiles de personas con la revisión de páginas aún en trámite.
- Para una empresa hay valor comercial: muchos comunicadores quieren publicar en su perfil personal. El permiso se concede por persona, no por organización.

### 2.10 Nota sobre X (solo referencia)

- Sí permite publicar por API. Modelo de pago por uso con créditos comprados por adelantado (sin suscripción ni mínimo): crear una publicación cuesta 0,015 USD por solicitud y 0,20 USD si incluye un enlace (vigente desde el 20-abr-2026); lecturas propias 0,001 USD por recurso. Hay límite de gasto configurable. Un nivel gratuito de escritura: no confirmado. Las respuestas programáticas solo se permiten si el autor original "invocó" a quien responde (mencionándolo o citándolo), lo que limita comentar automáticamente. Seguir, "me gusta" y citas se retiraron de los niveles de autoservicio. Los precios pueden cambiar. [Pricing](https://docs.x.com/x-api/getting-started/pricing), [Changelog](https://docs.x.com/changelog).
- No se evaluó el esfuerzo ni la aprobación; el dueño no lo pidió.

### 2.11 "Primer comentario" (comentar la propia publicación con el enlace)

Idea de producto tomada del formulario de Odoo: tras publicar, el sistema deja un primer comentario con el enlace (útil porque Instagram no admite enlaces en el pie de foto y muchas redes penalizan los enlaces en el texto).

| Red | ¿Se puede comentar la publicación propia por API? | Fuente y permiso |
|---|---|---|
| Instagram | Sí: `POST /{ig-media-id}/comments?message=...` (no en transmisiones en vivo) | `instagram_business_manage_comments` (login IG) o `instagram_manage_comments` (login FB). [IG Media Comments](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-media/comments/). Hoy fastchat ya responde comentarios (`meta/instagram.py:203`) pero no crea el primero |
| Facebook | Muy probable (`/{post-id}/comments` con token de Página, como ya hace `responder_comentario` con `/{comment_id}/comments`), **sin confirmar** en la documentación para comentario de nivel superior | `pages_manage_engagement` (ya usado) |
| TikTok | **Sin confirmar**: lo hallado es solo responder comentarios con permiso "Manage Account Comment" (Business API) | [Reply to a comment](https://business-api.tiktok.com/portal/docs/reply-to-a-comment/v1.3) |
| LinkedIn páginas | Sí: Comments API con actor = organización sobre la propia publicación | [Comments API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/comments-api). Permiso de escritura `_feed`: verificar nombre |
| LinkedIn personal | **Sin confirmar** (depende de `w_member_social` o `w_member_social_feed`) | |
| Threads | Sí: responder a la propia publicación con `threads_manage_replies` (hasta 1.000 respuestas por 24 h) | [Threads](https://developers.facebook.com/documentation/threads/overview) |
| YouTube | Sí: `commentThreads.insert`, 50 unidades de cuota | [commentThreads](https://developers.google.com/youtube/v3/docs/commentThreads/list) |
| X | Limitado: las respuestas programáticas solo si el autor original invocó a quien responde; un hilo propio: **sin confirmar** | [Pricing](https://docs.x.com/x-api/getting-started/pricing) |

## 3. Matriz por red

La columna "comentario → mensaje privado automático" por red está en §2.7 (tabla propia, mismas redes más Threads).

| Red | Qué se puede publicar por API | Qué existe hoy | Qué falta | Permiso / aprobación | Plazo |
|---|---|---|---|---|---|
| Facebook Página | texto, link, foto(s), video, Reels, historias; programación nativa | texto, link, foto única, listar, comentarios | video, Reels, historias, varias fotos, programación (`scheduled_publish_time`), medios con URL pública | `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`; App Review + Business Verification si la app sirve a terceros | revisión ~1 semana; verificación de negocio: sin plazo oficial |
| Instagram | imagen, carrusel (hasta 10), Reels, historias; sin programación nativa | imagen única, listar, comentarios | carrusel, Reels, historias, programador propio, control de cuota (100 o 50 por 24 h) | `instagram_business_content_publish` (login IG) o `instagram_content_publish` + Página (login FB); App Review, Advanced Access, Business Verification, Access Verification | ~1 semana revisión; ~5 días Access Verification |
| WhatsApp | no hay Canales ni Estados por API; plantillas de marketing con imagen/video/PDF a contactos con opt-in | campañas, plantillas con encabezado media, tope por nivel | alinear tope al modelo por portafolio, "publicación" = campaña con plantilla, costeo por mensaje, plantilla generada por IA con medio | cuenta WhatsApp Business ya conectada; verificación de negocio sube el nivel a 2.000 | sin plazo oficial confirmado |
| TikTok | video y fotos; directo o a borradores | solo DMs y comentarios (esqueleto, a la espera de beta) | todo: app Content Posting nueva, OAuth, subida, verificación de dominio, pantalla de publicación conforme a las guías, auditoría | scopes `video.publish` / `video.upload`; auditoría para publicar en público | revisión de app: días a 2 semanas; auditoría: sin confirmar |
| LinkedIn | texto, imagen, 2–20 imágenes, video, documento | nada | todo: app, OAuth, Posts API, subida de medios, programador propio, caducidad 48 h de datos de miembros | Community Management API (Development → Standard) | hasta 30 días hábiles (reportes de más) |
| Threads (opcional) | texto, imagen, video, carrusel (2–20); 250 por 24 h | nada | todo; probar si comparte la app de Meta | `threads_basic`, `threads_content_publish`, `threads_manage_replies` | sin confirmar |
| YouTube | video y Shorts (`videos.insert`); programación posible con `publishAt` (sin confirmar) | nada | todo: OAuth de Google, subida resumible, control de cuota (100 subidas diarias por proyecto), comentarios | alcance `youtube.upload`; verificación de la pantalla de consentimiento (sin verificar: 100 usuarios de por vida); auditoría solo para más cuota | verificación: ~10 días si el alcance es sensible (sin confirmar); sin auditoría para empezar |
| LinkedIn personal | publicar en el perfil de una persona con `w_member_social` (formatos: sin confirmar) | nada | app separada de la de páginas | producto "Share on LinkedIn" por autoservicio, sin revisión | inmediato (autoservicio) |
| X (referencia) | publicar con créditos de pago por uso | nada | no evaluado | clave y créditos de la cuenta | sin confirmar |

---

## Conectar cuentas y números de clientes con la app de la plataforma

Pregunta del dueño: "siendo partner de Meta, ¿puedo conectar cualquier cuenta aunque no pertenezca a mi cuenta de Facebook, si me dan acceso? ¿Y lo mismo con los números de WhatsApp?". Respuesta corta: sí, pero el acceso lo da cada cliente con su propia autorización, y para que funcione con negocios ajenos la app de la plataforma necesita acceso avanzado (revisión de app y verificación del negocio). Consulta 2026-11-26, mediante búsqueda restringida a developers.facebook.com y facebook.com/business (resúmenes de páginas oficiales, no lectura completa); lo no hallado se marca **sin confirmar**.

### 1. Acceso estándar y acceso avanzado

- Acceso estándar: es el predeterminado; el permiso solo se puede pedir a personas con un rol en la app (administrador, desarrollador, probador). Sirve para tus propias cuentas o las que administras tú. Acceso avanzado: abre el permiso a cualquier usuario o negocio que autorice la app. [Access Levels](https://developers.facebook.com/docs/graph-api/overview/access-levels), [Permissions Reference](https://developers.facebook.com/docs/permissions).
- Qué exige el avanzado: revisión de la app (verificación de la app y revisión del permiso, con screencast y caso de uso) y que la app esté conectada a un negocio con **Business Verification** completa; las apps que dan acceso a datos de otros negocios deben estar vinculadas a un negocio verificado. Los que tienen avanzado deben completar cada año el "Data Use Checkup" (su detalle: **sin confirmar**, no apareció en la búsqueda). [Business Verification](https://developers.facebook.com/documentation/development/release/business-verification), [Aviso de 2023](https://developers.facebook.com/blog/post/2023/02/01/developer-platform-requiring-business-verification-for-advanced-access/), [App Review submission](https://developers.facebook.com/docs/resp-plat-initiatives/individual-processes/app-review/submission-guide).
- Para Instagram, además, la "Access Verification" de Tech Provider (ver §2.2 de este documento). Un solo punto: con acceso estándar y la cuenta de un cliente que no tiene rol en la app, la llamada falla; por eso un cliente real exige el avanzado.

### 2. Cómo otorga acceso el cliente a Páginas e Instagram

- Vía A, inicio de sesión de Facebook para empresas: la app define "configuraciones" (activos, permisos y tipo de token) y el cliente las aprueba en un diálogo. El cliente elige qué Páginas y cuentas de Instagram profesionales concede; la app solo accede a los activos designados. Un Tech Provider puede pedir un token de **usuario de sistema de integración de negocio**. [Facebook Login for Business](https://developers.facebook.com/documentation/facebook-login/facebook-login-for-business).
- Vía B, Instagram con inicio de sesión de Instagram (Business Login for Instagram): el titular de la cuenta profesional autoriza con su propia cuenta de Instagram, sin Página de Facebook; permisos `instagram_business_*`. [Business Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login).
- Rol de quien autoriza: debe tener un rol sobre la Página (el token de Página sale de un usuario con rol en ella; las tareas exactas MANAGE o CREATE_CONTENT necesarias para publicar: **sin confirmar** en esta búsqueda). Para activos propiedad de un negocio, "cualquier administrador del grupo de administradores del cliente" puede conceder el token de usuario de sistema. [Install apps and generate tokens](https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens). La cuenta de Instagram profesional debe estar vinculada a esa Página si se usa la vía A.

### 3. WhatsApp: registro integrado (Embedded Signup)

- Es el flujo con el que el cliente crea o conecta su cuenta de WhatsApp Business y su número dentro de tu app. Vigente la versión 4: la versión 2 se deprecó el **15-oct-2026**. [Embedded Signup](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview).
- **Tech Provider frente a Solution Partner:** el Tech Provider no tiene línea de crédito: el cliente pone su propio medio de pago en su cuenta de WhatsApp Business y **Meta factura al cliente directamente** por el uso de la API; el proveedor cobra aparte sus servicios. El Solution Partner tiene línea de crédito compartible con sus clientes y puede facturar el uso directamente; exige ya contar con la línea de crédito y es un proceso largo (Meta sugiere ser Tech Provider si no necesitas crédito ni facturar la API). Un Tech Provider puede asociarse con un Solution Partner (solución multi-partner) para que el crédito de este cubra a los clientes de la solución conjunta. [Tech Provider](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers), [Solution Partner](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-solution-partners/), [Multi-Partner](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/multi-partner-solutions).
- **A nombre de quién queda:** el cliente es dueño de sus activos de WhatsApp (cuenta, número, portafolio) y tiene acceso completo a WhatsApp Manager, que el proveedor no puede restringir. El cliente puede llevarse el número si se va. [Embedded Signup overview](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview).
- **Coexistencia con la app WhatsApp Business del teléfono:** sí. Si el número ya se usa en la app, el flujo la inicia automáticamente: Meta convierte la cuenta existente en una cuenta de mensajería con el mismo identificador y el cliente sigue usando la app. Condiciones: app WhatsApp Business versión 2.24.17 o superior; el integrador debe ser Tech Provider o Solution Partner con webhook operativo y Embedded Signup con registro de sesión; hay 24 horas para sincronizar historial y contactos tras el alta (si no, se repite el flujo); el rendimiento con ambos usos queda fijo en 20 mensajes por segundo; los dispositivos vinculados se desvinculan al alta; los mensajes enviados desde la app siguen gratis y los de la API cobran por la tarifa de Cloud API. Requisito de 6 meses de historial: no apareció. Países habilitados: **sin confirmar** (se ha ido ampliando). [Onboard WhatsApp Business app users](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users/).
- Un Tech Provider debe completar App Review con permisos avanzados y configurar webhooks; los Tech Providers usan tokens de negocio. [Tech Provider](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers).

### 4. Vía alternativa de agencia

- El cliente agrega a tu negocio como socio en su portafolio comercial (Configuración del negocio, Socios, ID del portafolio del socio) y le comparte activos con acceso total o parcial por tareas (crear contenido, gestionar anuncios, responder mensajes). Solo quien tiene control total del portafolio del cliente puede hacerlo, y un socio con control total no puede volver a compartir el activo con un tercero. Una Página o cuenta de Instagram solo la puede reclamar un portafolio, pero admite varios socios. Para Instagram, se concede acceso sobre la Página o el negocio vinculado. [Dar acceso a un socio](https://www.facebook.com/business/help/1717412048538897), [Agregar socios](https://www.facebook.com/business/help/708679622611131).
- Es acceso a la cuenta, no una autorización de la app: tu app seguirá necesitando un token (por ejemplo el de un usuario de sistema con los activos asignados) y, para negocios ajenos, acceso avanzado. Cuánto simplifica este camino frente al diálogo de la app: **sin confirmar**.

### 5. Tokens, duración y revocación

- Token de usuario de corta duración: 1 a 2 horas; de larga duración: unos 60 días (Meta avisa que estas cifras pueden cambiar). Token de Página obtenido con un token de usuario de larga duración: sin fecha de caducidad, pero se invalida si el usuario cambia la contraseña, revoca permisos o pierde el rol; hay reportes de caducidad antes de lo esperado. Con token de usuario de corta duración, el de Página dura una hora. [Access tokens](https://developers.facebook.com/documentation/facebook-login/guides/access-tokens), [Long-lived](https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived/).
- Usuario de sistema de integración (solo Tech Providers, flujo con código de autorización): por defecto sin caducidad; Meta recomienda el token con caducidad de 60 días (`set_token_expires_in_60_days`), que hay que renovar dentro de esos 60 días o se pierde. Revocar un token surte efecto de inmediato. [System user tokens](https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens).
- Si el cliente revoca: puede quitar tu app desde Configuración del negocio (aplicaciones conectadas) y el token queda inválido. Para cuentas gestionadas, revisar el campo `user_access_expire_time` de cada activo y pedir reautorización si aparece. [Managed accounts](https://developers.facebook.com/documentation/facebook-login/managed-accounts). La app debe manejar el estado "token inválido" sin romper las colas y avisar al cliente; fastchat ya tiene `probar_conexion` (`instagram/funciones_cuentas.py:178`, `facebook/funciones_cuentas.py:169`).

### 6. Obligaciones

- Eliminación de datos: los Términos de la Plataforma exigen borrar los datos de plataforma cuando un usuario lo pide y que la política de privacidad explique cómo solicitarlo (no basta con decir que se puede). El callback de eliminación no es obligatorio, pero si existe, debe borrar los datos al borrar el usuario su cuenta, usar HTTPS, y responder con una URL de estado y un código de confirmación; incumplirlo puede quitar el callback o deshabilitar la app. Facebook Login for Business pide además una URL de desautorización. [Data Deletion Callback](https://developers.facebook.com/documentation/development/create-an-app/app-dashboard/data-deletion-callback), [FAQ de términos](https://developers.facebook.com/documentation/development/terms-and-policies/faqs.md).
- Data Use Checkup anual para apps con acceso avanzado (detalle: sin confirmar). En el código no se halló un callback de eliminación ni de desautorización de Meta (búsqueda por `deauth` y `data_deletion` en `whatsapp/`, `meta/` y `fastchatdj/` sin resultados): **hay que construirlo**.

### 7. Cómo conecta hoy fastchat (código de la copia de trabajo)

| Canal | Mecanismo actual | ¿Corresponde al modelo de app de plataforma? |
|---|---|---|
| WhatsApp, vía OAuth | `whatsapp/meta_oauth_view.py`: abre Embedded Signup con `config_id`, `featureType='whatsapp_business_app_onboarding'` (que es la coexistencia) y versión `v4` (`:105-112`); canjea el código, lo cambia por un token de usuario de larga duración con `fb_exchange_token` (`:184`), saca el WABA con `debug_token` (`:204-214`), guarda `access_token` en la configuración y suscribe la cuenta con `subscribed_apps` (`:225-285`). Las credenciales de app (App ID, secret, config id) salen de Configuración (`whatsapp/common_meta.py`). | **Sí**, ya es el modelo de app de plataforma (una app, muchos clientes). Falta: el token es de usuario de ~60 días y no se vio renovación ni aviso de caducidad; no se usa usuario de sistema; depende de que la app tenga acceso avanzado y sea Tech Provider |
| WhatsApp, alta manual | `whatsapp/meta_manual_view.py`: se pegan WABA ID, ID del número y access token; se valida con Graph y se suscribe (`:62-170`, `:227`) | **No**: depende de tokens pegados a mano; sirve como respaldo, no como producto |
| Instagram | `instagram/funciones_cuentas.py`: se pega un token y `autodetectar_desde_token` lista páginas e `instagram_business_account` vía `/me/accounts` (`:19-78`) | **No**: sin inicio de sesión de Facebook ni de Instagram en la app; todo es token pegado |
| Facebook | `facebook/funciones_cuentas.py`: mismo patrón (`:19-72`) | **No**: token pegado a mano |

Conclusión: WhatsApp ya tiene el flujo de plataforma (Embedded Signup); Instagram y Facebook necesitan un flujo de inicio de sesión de Facebook para empresas (o de Instagram) que sustituya el token pegado, almacenamiento de la caducidad del token y un callback de eliminación y desautorización.

## 4. Qué solicitar ya, ordenado por plazo de aprobación

Pendiente de resolver antes de tramitar: la decisión "cada empresa registra UNA credencial por proveedor" necesita aclarar **de quién es la app**. Si cada empresa crea su propia app (Meta, TikTok, LinkedIn), cada una carga con su propia revisión: TikTok (auditoría por app, y una app sin auditar solo publica en privado a 5 usuarios), LinkedIn (una app por empresa, Community Management como único producto, revisión de hasta 30 días hábiles) y Meta (Advanced Access solo hace falta cuando la app sirve a personas sin rol en ella). Si la app es de la plataforma y las empresas solo autorizan, hay UNA revisión por proveedor, hecha por el dueño de la plataforma. Esto cambia por completo el trabajo de los siguientes pasos. **Pregunta abierta para el dueño.**

Orden por plazo (de más largo a más corto, para empezar primero lo que más tarda):

1. LinkedIn: crear la app (producto Community Management como único producto), verificar la app con la Página de la organización, pedir nivel Development y luego Standard con video de demostración. Plazo hasta 30 días hábiles o más. **Lo tramita el dueño**: necesita un administrador de la Página de LinkedIn, correo y dominio verificados de la organización legal.
2. Meta Business Verification (portafolio comercial de la empresa): documentos legales de la empresa (nombre, dirección, teléfono). Sin plazo oficial; reportes de semanas. **Lo tramita el dueño** con los documentos de su empresa. Es la base de Instagram, Facebook y del nivel 2.000 de WhatsApp.
3. TikTok: crear la app en developers.tiktok.com, pedir `video.publish` y `video.upload`, verificar dominio o prefijo de URL de medios, y luego solicitar la auditoría para público. Revisión: días a 2 semanas; auditoría: sin plazo confirmado. **Lo tramita el dueño** (cuenta de desarrollador) y se necesita una cuenta de TikTok de prueba. Se puede empezar a construir antes con apps sin auditar en modo privado.
4. Meta Access Verification (Tech Provider) y App Review de los permisos de publicación: `instagram_business_content_publish` o `instagram_content_publish`, `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`. Decisión de ~5 días y ~1 semana. **El dueño** de la app de Meta firma el envío; fastchat prepara el screencast (login completo + publicación real de ejemplo).
5. YouTube: crear el proyecto en Google Cloud, configurar la pantalla de consentimiento y solicitar la verificación del alcance `youtube.upload` antes de superar 100 usuarios (revisión de ~10 días si es sensible; si resultara restringido, semanas y evaluación de seguridad anual). **Lo tramita el dueño** (cuenta de Google de la empresa, dominio, política de privacidad). Para publicar a escala, solicitar más cuota con la auditoría de cumplimiento. Empezar ya es posible: un proyecto sin verificar publica (desde el 2-nov-2026, sin pasar a privado).
6. LinkedIn cuenta personal: activar "Share on LinkedIn" en una app propia aparte de la de páginas; sin espera de revisión. Permite arrancar con LinkedIn mientras se tramita el punto 1.
7. Sin solicitud nueva, pero verificar: cuentas Instagram en modo profesional (business), vinculación con Página de Facebook si se elige login con Facebook, y el nivel de mensajería de WhatsApp (revisar `TIER` en el panel de cada número).

---

## 5. Video para TikTok, Reels y Shorts

Principio: el cuello de botella de TikTok no es la API, es que hay que tener el **video**. Se proponen tres niveles que se pueden combinar.

### Nivel 1 — La persona sube su video y el sistema hace el resto

Esfuerzo: bajo a medio. Costo marginal: casi cero (CPU propia y tokens de IA).
- Subtítulos automáticos: Whisper ya está en el proyecto (`whatsapp/transcribe_whatsapp_audio.py:47-55`, modelo "base" por defecto; MIT para código y pesos, requiere ffmpeg en el sistema). Subtítulos grabados con ffmpeg.
- Recorte a vertical 9:16, portada (fotograma + título), guion/gancho y descripción con hashtags por IA, y programación.
- Ruta de publicación: Reels e historias de Instagram y Facebook por API; TikTok por borrador (`MEDIA_UPLOAD`) o directo tras auditoría.
- Cuidado con tamaños: WhatsApp pide ≤16 MB, Instagram Reels ≤300 MB, TikTok ≤4 GB; hace falta una etapa de transcodificación por destino.
- Es el nivel con menos riesgo legal y el que responde a la preocupación del dueño: "los videos" los trae la persona.

### Nivel 2 — Video por plantilla armado en el servidor

Esfuerzo: medio-alto. Costo marginal: CPU del servidor; sin cobro por video.
Ingredientes: imágenes generadas, texto animado, voz con Piper, subtítulos, música con licencia, salida 9:16.

La comparación de repositorios de código abierto de edición y generación de video la hace otro agente: ver `.ai/docs/repos_video_contenido.md`. Aquí solo quedan las condiciones que afectan a un SaaS de pago:
- ffmpeg directo ya está instalado; licencia LGPL 2.1+ por defecto; si se usan partes GPL (por ejemplo `libx264`) la GPL aplica a todo; el caso de un SaaS que solo ejecuta ffmpeg en su servidor no lo trata la página (**sin confirmar**); al ejecutarse en el servidor sin distribuir el binario no aplican las obligaciones de distribución (patentes de H.264 aparte). [ffmpeg.org/legal](https://www.ffmpeg.org/legal.html)
- MoviePy 2.x: MIT; última versión vista en PyPI 2.2.1 (21-may-2025). Si el paquete exige ffmpeg del sistema: sin confirmar. [PyPI](https://pypi.org/project/moviepy/)
- **Remotion (confirmado en sus términos v5.0 y FAQ):** gratis solo para individuos, ONG y empresas con hasta 3 personas (cuentan contratistas y personal a tiempo parcial; se suman las personas de empresas que colaboran). A partir de 4 personas se exige licencia de empresa. Un SaaS que genera videos para clientes cuenta como automatización y necesita "Remotion for Automators": 0,01 USD por render con mínimo de 100 USD al mes, con clave de licencia en la configuración de render. "Creators" (25 USD por asiento) es para uso interno de bajo volumen y no sirve para un SaaS. Permitido: que el cliente personalice una plantilla propia; prohibido: que el cliente suba su propio proyecto Remotion para renderizarlo. Los clientes no necesitan licencia. Páginas antiguas hablan de asientos de desarrollador y de render (otro modelo, previo a v5.0). [Términos v5.0](https://www.remotion.dev/docs/terms), [FAQ de licencia](https://www.remotion.dev/docs/license/faq), [Precios](https://www.remotion.dev/docs/license/pricing), [LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md). Además consume mucha CPU (Chromium por render, no medido). Mi lectura: con cuatro personas o más, no empezar por Remotion.
- Carga de CPU: 4 CPU y 6 GB libres en el host medido; cualquier composición de video debe ir a una cola con concurrencia limitada.

- Voz (lectura completa): el repositorio original `rhasspy/piper` (licencia MIT) está archivado desde el 6-oct-2025; el activo es `OHF-Voice/piper1-gpl`, motor **GPL-3.0-or-later**, y el proyecto no concede licencia sobre las voces. Voces según `COMMERCIAL_USE.md`: `es_ES-davefx-medium` CC0; `es_ES-sharvard-medium` CC BY 3.0 (exige atribución); `es_ES-carlfm-x_low` dominio público; `es_MX-claude-high` permisiva pero con base no documentada (no confirmada para uso comercial); **`es_MX-ald-medium`, la más referenciada en el código del proyecto, tiene un dataset "Unlicense" dudoso y no se recomienda para uso comercial**; el resto de voces `es_MX`: sin confirmar. Muchas voces derivadas de `lessac` no sirven para uso comercial. La licencia "MIT" que muestra HuggingFace es del repositorio, no de cada voz. Recomendación: cambiar la voz por defecto de los videos a `es_ES-davefx-medium` (CC0) o una voz comercial con licencia clara. [LICENSING](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md), [COMMERCIAL_USE](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md).
- Música (lectura completa): YouTube Audio Library es "libre de reclamos" y monetizable en YouTube, las pistas CC exigen atribución, y su uso fuera de YouTube está **sin confirmar**. Pixabay: uso gratis sin atribución, pero no se puede revender ni distribuir el contenido de forma independiente ni usarlo con marcas comerciales. Freesound: licencia por sonido (CC0, CC BY o CC BY-NC); CC BY-NC no permite lucro y CC BY exige citar al autor. La biblioteca musical de Meta y la comercial de TikTok: **sin confirmar** (sin URL oficial hallada). Música comercial de las apps solo sirve al publicar desde la app, no por API. Imágenes generadas: licencia y marca de agua dependen del proveedor elegido (no investigado).
- Imágenes generadas: licencia y marca de agua dependen del proveedor de imágenes elegido (no investigado aquí).

### Nivel 3 — Clips generados por IA con proveedor externo

Esfuerzo: medio (integración de API, cola, reintentos). Costo variable por clip. Todos los precios son del momento de la consulta, 2026-11-26, y cambian a menudo.

**Aviso (lectura completa): Veo 3.1 Preview se apagó en la Gemini API el 22-oct-2026**; Google recomienda migrar a Gemini Omni Flash. El precio de Veo en Vertex AI: **sin confirmar**. Las cifras de Veo de mi primera pasada quedan descartadas.

| Proveedor / modelo | Precio (USD) | Duración | 9:16 | Uso comercial | Marca de agua |
|---|---|---|---|---|---|
| Google Gemini Omni 1.2 Flash (sucesor de Veo en la Gemini API) | Según el resumen automático de la página (no literal, **verificar**): 12 USD por millón de tokens de salida de video, ~0,07 USD/s a 720p. [Precios](https://aistudio.google.com/docs/pricing) | 3 a 15 s, 10 s por defecto; admite 360p, 720p, 1080p y 4K. [Omni](https://aistudio.google.com/docs/omni) | Sí (`aspect_ratio` "9:16") | Sin confirmar | SynthID en todos los videos (según resumen, **verificar**) |
| Runway (API, 1 crédito = 0,01 USD) | Gen-4 Turbo 5 créd/s = 0,05 USD/s; Gen-4.5 12 créd/s = 0,12; Veo 3.1 Fast 0,10 sin audio / 0,15 con audio; Veo 3.1 0,20 / 0,40. [Precios API](https://docs.dev.runwayml.com/guides/pricing/) | Sin confirmar en la lectura completa (mi búsqueda dio 2–10 s para Gen-4 Turbo) | Sin confirmar | Sin confirmar | Sin confirmar |
| Luma Ray 3.2 | Solo en créditos, por bloques de 5 s: 720p 100, 1080p 400 (10 s: 300 y 1.200); valor del crédito en USD: sin confirmar (una FAQ sugiere 0,003 USD por crédito, no confirmado). [Luma API](https://lumalabs.ai/api) | Sin confirmar para generación; ejemplos de 5 y 10 s | Sí (9:16 entre seis proporciones) | Sin confirmar | Sin confirmar |
| Kling | **Sin confirmar**: la página oficial redirige a `kling.ai/dev/pricing` y devuelve solo un esqueleto sin precios. (Mi búsqueda mostró cifras que no pude contrastar con la página; no usarlas.) | Sin confirmar | Sin confirmar | Sin confirmar | Sin confirmar |
| MiniMax H3 (Hailuo figura como legacy) | Por segundo de salida: H3 2K 0,13; H3 768P 0,08; H3-Highspeed 768P 0,06 y 480P 0,04; H3-Lite 768P 0,04 y 480P 0,025. Hailuo-2.3 768P 6 s = 0,28 USD por clip. [Precios](https://platform.minimax.io/docs/pricing/overview) | Sin confirmar en la lectura completa (mi búsqueda: H3 de 4 a 15 s) | Sin confirmar | Sin confirmar | Sin confirmar |

Rango de precio por segundo leído: de 0,025 (MiniMax H3-Lite 480P) a 0,40 USD (Veo 3.1 con audio vía Runway). Un clip de 8 s cuesta entonces de unos 0,20 a 3,20 USD.

Observaciones: ningún proveedor ofrece audio con voz en español de forma confiable sin verificarlo; los clips duran 3 a 15 s, así que se componen varios (con el nivel 2) en un video de 20–40 s. Un video de 30 s armado con clips baratos cuesta del orden de 1 a 3 USD solo en clips (cálculo propio: 30 s × 0,03 a 0,10 USD/s), antes de reintentos. Un error de IA o un reintento duplica el costo. Se necesita tope de gasto por empresa (el proyecto ya tiene `ConsumoTokenIA` y `AlertaConsumoIA`, `.ai/docs/funcionalidades.md:184`).

### Recomendación de por dónde empezar

1. **Primero Instagram y Facebook completos** (carrusel, Reels, historias, programación propia): el código existe en parte (`meta/instagram.py`), la tramitación es la de mayor plazo común y ya hay screencast y comentarios.
2. **Nivel 1 de video** (el usuario sube; subtítulos, portada, vertical, descripción, hashtags): usa Whisper y ffmpeg ya instalados, costo casi cero, y entrega a TikTok por borrador sin esperar la auditoría.
3. **TikTok en modo borrador/privado** mientras se tramita la auditoría; la publicación directa pública solo después.
4. **Nivel 2 con ffmpeg directo** para carruseles animados y videos de texto sobre imágenes, antes de gastar en clips de IA.
5. **Nivel 3 al final**, como extra de pago por clip, con tope de gasto y un solo proveedor tras leer sus términos comerciales.
6. **LinkedIn** en paralelo solo para tramitar la aprobación (por su plazo), construir al final.

---

## 6. Riesgos y datos sin confirmar

Riesgos:
- **Quién es dueño de la app (Meta/TikTok/LinkedIn)**: define si hay una revisión o una por empresa (ver §4).
- **TikTok sin auditoría**: solo privado y 5 usuarios por 24 h; la reserva de esa auditoría es el principal riesgo de calendario del producto. Y la auditoría exige pantalla de publicación con las reglas de §2.4: no se puede publicar "en automático" sin elección humana de privacidad.
- **Plazos de Meta**: App Review depende de Business Verification; si falla, no se puede publicar a clientes de terceros.
- **Cuota de Instagram**: 100 o 50 por 24 horas (conflicto); la programación masiva de muchas empresas bajo una misma app no comparte el tope (es por cuenta), pero sí hay límites de llamadas por app.
- **Medios con URL pública**: Instagram y TikTok (`PULL_FROM_URL`) descargan desde una URL; hay que servir archivos temporales públicos, con firma y caducidad, y para TikTok desde un dominio verificado. Sin esto no se publica nada.
- **LinkedIn**: datos de miembros máx. 48 h; el producto de "seguir respuestas" es limitado.
- **Licencias de voz y música**: voces Piper con corpus de solo investigación; música sin licencia comercial puede dar reclamos de derechos y bloqueos.
- **Etiquetado de IA**: TikTok y Meta piden señalar contenido generado por IA en ciertos casos; **no se verificó** en esta investigación y debe confirmarse antes de lanzar.
- **WhatsApp, marketing en Cloud API se retira**: nuevas cuentas desde 13-abr-2027 y todas el 13-oct-2027; hay que migrar a la Marketing Messages API (§2.3). Además, sin API de Canales/Estados; no prometerlo en el producto. Costo por plantilla de marketing real por mensaje (orden de 0,07–0,09 USD en Ecuador según terceros), no incluido en un plan fijo sin tope.
- **Servidor compartido**: 4 CPU y 6 GB libres, y el host es producción; la composición de video debe ir a una cola con límite de concurrencia, preferiblemente en otro servidor.

Sin confirmar (resumen):
- Tarifa oficial de WhatsApp para Ecuador (marketing/utilidad) y cambios de 2026 por región.
- Plazo y condiciones de la auditoría de TikTok (la página de solicitud devolvió 401); si una sola app puede tener Content Posting y Business Messaging; si se permite programar publicaciones por la API.
- Plazo oficial de Business Verification de Meta.
- Programación nativa de LinkedIn.
- Límite de tamaño de video de LinkedIn (500 MB frente a 5 GB), límite diario real de Instagram (100 o 50), y ventana de programación de feed de Facebook (30 o 75 días).
- Precio de Veo en Vertex AI y todo lo de Kling; marca de agua y uso comercial por API de Gemini Omni, Runway, Luma y MiniMax; vertical 9:16 en Runway, Kling y MiniMax; precio en USD del crédito de Luma; precio de Gemini Omni (viene de un resumen automático).
- Texto de retención de datos de miembros de LinkedIn (lectura directa falló) y mensajería directa de LinkedIn.
- Resto de voces Piper `es_MX`; uso de YouTube Audio Library fuera de YouTube; bibliotecas musicales de Meta y TikTok.
- Reglas de etiquetado de contenido generado por IA en cada red.
- YouTube: si `youtube.upload` es alcance sensible o restringido; métricas de la Analytics API; programación con `publishAt`; conflicto 1 o 1.600 unidades por subida; que la subida pública sin auditoría siga vigente (cambio del 2-nov-2026). LinkedIn personal: formatos y límites de "Share on LinkedIn". X: nivel gratuito de escritura. Comentario propio en Facebook, TikTok y LinkedIn personal.
- Conexión de clientes (sección "Conectar cuentas y números"): tareas exactas de la Página para publicar, detalle del Data Use Checkup, países de coexistencia de WhatsApp, y cuánto simplifica la vía de socio de agencia.
- Threads: si comparte app de Meta con Instagram/Facebook, especificaciones de medios y plazos de revisión.
- TikTok "direct reply" (comentario a mensaje): formato de petición, cantidad de mensajes y plazo. Permiso exacto de Instagram para respuestas privadas según el modo de login. Nombre del permiso de escritura de comentarios de LinkedIn.

---

## 8. Acciones sobre publicaciones ya publicadas (lote `publicaciones_acciones`, 2026-12-07)

Qué permite cada red, con fuentes: `.ai/docs/redes_capacidades.md` § 3e.

- **Dónde**: `/publicaciones/` → menú "Más opciones" de la fila: Gestionar publicación, Editar texto, Ocultar o Mostrar
  (YouTube: Hacer privado o Hacer público), Eliminar y Campañas que la usan. Lo no permitido sale deshabilitado con su razón.
  La ventana "Publicación y comentarios" tiene el botón "Gestionar publicación" cuando se abrió desde una fila.
- **Ruta**: `/publicaciones/acciones/` (`whatsapp/view_acciones_publicacion.py`). GET `?cuenta=&publicacion=&panel=` dibuja
  la ventana (`publicaciones/_acciones.html`); `action=campanas` dibuja el bloque de campañas
  (`_acciones_campanas.html`); POST con CSRF y `action` = `editar` (`texto`; en YouTube además `titulo`), `ocultar`,
  `mostrar` o `eliminar` responde JSON `{error, message, publicacion}`.
- **Permisos**: la cuenta con el alcance de la pantalla (`cifras_publicacion.cuenta_visible`) y la guardia de la pantalla
  por red de su red; actuar exige `cuentas_oauth.puede_administrar` (dueño, supervisor o superusuario). La publicación debe
  estar entre las de esa cuenta (en vivo o en el historial guardado): si no, 404 sin detalle.
- **Editar**: ventana amplia con el texto actual y contador (límites en `LARGO`); al responder bien la red se actualiza el
  historial (`PublicacionImportada.texto`), la pieza del Planificador si era su único destino (`DestinoPublicacion.id_externo`)
  y la caché de la pantalla.
- **Eliminar**: panel "Esto es lo que pasará" (se borra de la red, se pierden comentarios y cifras en la red, en el CRM
  queda marcada con fecha y usuario). El botón espera a que se revisen las campañas; si alguna activa la usa, la nombra.
  Nunca se borra el registro local: `PublicacionImportada.eliminada_en` y `eliminada_por` (la fila se crea si no estaba) y la
  fila de la lista muestra "Eliminada".
- **Ocultar / mostrar**: sin confirmación; queda en `PublicacionImportada.oculta`.
- **Campañas que la usan** (`whatsapp/campanas_publicacion.py`): anuncios de las cuentas publicitarias del dueño de la
  cuenta (su token `ads_read`), caché de 10 minutos por cuenta publicitaria, gasto de `MetricaAnuncioDia` y enlace a
  Resultados de pauta.
- **Rastro**: cada intento queda en el registro de acciones (`core.funciones.log` → LogEntry): usuario, acción, id, red,
  cuenta y respuesta de la red (código y frase), sin tokens.
- **Editar sin pisar nada**: el editor se llena con el texto que la publicación tiene ahora en la red (`texto_fresco`:
  YouTube `videos.list`, Facebook `GET /{id}?fields=message,message_tags`, LinkedIn `GET /rest/posts/{urn}`), nunca con
  una copia guardada; si la lectura falla, "Editar" no se ofrece (razón y "Volver a intentar"). El formulario lleva la
  huella del texto mostrado: en YouTube, si la descripción no se tocó, se reenvía la recién leída; en Facebook y LinkedIn se
  vuelve a leer antes de escribir y, si cambió en la red, 409. Menciones de Facebook (`message_tags`) o con formato de
  LinkedIn: no se edita. YouTube valida `<`, `>` y 5.000 bytes de descripción antes de gastar cuota.
- **Una acción a la vez** por publicación (candado `publicaciones_acciones:candado:<cuenta>:<id>` en `estado_compartido`,
  120 s, con un valor propio por petición: solo lo borra quien lo puso; 409 si hay otra en curso). En Facebook, una
  publicación cuyo id no empieza por `<page_id>_` de la página conectada ahora (cuenta reapuntada a otra página) no se
  toca: 409 «es de otra página», sin llamar a la red. El rastro se registra apenas responde la red; si después falla el CRM, la respuesta es de
  éxito con `aviso`.
- **Ya no existe**: eliminar sobre algo que la red ya no tiene (404 de YouTube o LinkedIn; Graph 100/33 confirmado con un
  `GET` con el mismo 100/33) marca la fila como eliminada con la nota «ya no estaba en la red». El registro (LogEntry)
  apunta a la fila del CRM.
- **YouTube**: "Hacer privado" guarda la privacidad anterior (`privacidad_anterior`) y "Hacer público" / "Volver a no
  listado" la restaura (y la limpia). Si el video ya es privado no se escribe ni se gasta la actualización; un video
  programado (privado con `publishAt`) no ofrece ocultar ni mostrar. Editar compara también título y descripción
  recién leídos con los del editor (409 si cambiaron en YouTube). Topes diarios en `youtube/cuota.py`: por canal
  (`YOUTUBE_CAMBIOS_POR_CUENTA` 20, `YOUTUBE_BORRADOS_POR_CUENTA` 10) y por dueño, sumando sus canales
  (`reservar_dueno`: `YOUTUBE_CAMBIOS_POR_DUENO` 20, `YOUTUBE_BORRADOS_POR_DUENO` 10, `YOUTUBE_LECTURAS_POR_DUENO` 150; se devuelven si la llamada falla o no escribe).
- **Campañas incompletas**: más de `MAX_PAGINAS` páginas de anuncios o un fallo a la mitad dejan el resultado como
  incompleto (caché de 60 s) y la ventana avisa antes de eliminar.
- **Migración**: `whatsapp/0090_publicacion_acciones` (escrita a mano; cinco `AddField` en `PublicacionImportada`:
  `oculta`, `eliminada_en`, `eliminada_por`, `eliminada_nota`, `privacidad_anterior`). Va después del lote «todas las
  redes» (seguridad 0013); el script se detiene si no está aplicada (`showmigrations`) y, si falla `migrate whatsapp 0090`,
  deshace el parche y no reinicia.
- **YouTube**: `youtube/cuota.py` cuenta `videos.update` y `videos.delete` (50 unidades cada una); abrir la ventana de un
  video lee su título y descripción (1 unidad).

## 7. Fuentes (consultadas 2026-11-26)

Meta / Instagram / Facebook / WhatsApp:
- https://developers.facebook.com/documentation/instagram-platform/content-publishing
- https://developers.facebook.com/documentation/instagram-platform/overview
- https://developers.facebook.com/documentation/instagram-platform/app-review
- https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit
- https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media/
- https://developers.facebook.com/documentation/development/release/access-verification
- https://developers.facebook.com/documentation/resp-plat-initiatives/individual-processes/app-review/submission-guide
- https://developers.facebook.com/docs/permissions
- https://developers.facebook.com/documentation/pages-api/posts
- https://developers.facebook.com/docs/graph-api/reference/page/feed/
- https://developers.facebook.com/docs/graph-api/reference/page/videos/
- https://developers.facebook.com/documentation/video-api/guides/reels-publishing.md
- https://developers.facebook.com/docs/video-api/guides/publishing/
- https://developers.facebook.com/documentation/video-api/page-stories-api
- https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits
- https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media
- https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/pricing/
- https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform
- https://developers.facebook.com/docs/content-library-and-api/content-library-api/guides/wa-channel-update
- Terceros (solo orden de magnitud, no oficial): https://www.infobip.com/whatsapp-business/pricing

TikTok:
- https://developers.tiktok.com/docs/en/content-posting-api-get-started
- https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post
- https://developers.tiktok.com/docs/en/content-posting-api-reference-upload-video
- https://developers.tiktok.com/docs/en/content-posting-api-reference-photo-post
- https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide
- https://developers.tiktok.com/docs/en/content-posting-api-reference-query-creator-info
- https://developers.tiktok.com/docs/en/content-sharing-guidelines
- https://developers.tiktok.com/docs/en/getting-started-faq

LinkedIn:
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/multiimage-post-api
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review
- https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access
- https://learn.microsoft.com/en-us/linkedin/shared/linkedin-api-partner-support-guide
- https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/rate-limits
- https://learn.microsoft.com/en-us/linkedin/marketing/data-storage-requirements
- https://learn.microsoft.com/en-us/linkedin/marketing/restricted-use-cases
- https://www.linkedin.com/legal/l/api-terms-of-use

Comentarios, Threads y marketing de WhatsApp:
- https://developers.facebook.com/documentation/instagram-platform/private-replies
- https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/private-replies
- https://developers.facebook.com/documentation/business-messaging/messenger-platform/discovery/private-replies
- https://developers.facebook.com/documentation/threads/overview
- https://developers.facebook.com/docs/threads/posts/
- https://developers.facebook.com/documentation/business-messaging/whatsapp/marketing-messages/overview
- https://business-api.tiktok.com/portal/docs/reply-to-a-comment/v1.3
- https://business-api.tiktok.com/portal/docs/permission-scope/v1.3
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/comments-api
- https://www.remotion.dev/docs/terms
- https://www.remotion.dev/docs/license/faq

YouTube, LinkedIn personal y X:
- https://developers.google.com/youtube/v3/docs/videos/insert
- https://developers.google.com/youtube/data/revision_history
- https://developers.google.com/youtube/data/guides/quota_and_compliance_audits
- https://developers.google.com/youtube/v3/docs/commentThreads/list
- https://developers.google.com/youtube/v3/docs/comments/insert
- https://support.google.com/cloud/answer/7454865
- https://support.google.com/cloud/answer/9110914
- https://support.google.com/youtube/answer/15424877
- https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin
- https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access
- https://docs.x.com/x-api/getting-started/pricing
- https://docs.x.com/changelog
- https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-media/comments/

Video e IA:
- https://aistudio.google.com/docs/pricing
- https://aistudio.google.com/docs/omni
- https://aistudio.google.com/docs/video
- https://platform.minimax.io/docs/pricing/overview
- https://kling.ai/dev/pricing
- https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md
- https://github.com/openai/whisper
- https://pixabay.com/service/license-summary/
- https://freesound.org/help/faq/
- https://support.google.com/youtube/answer/3376882
- https://developers.tiktok.com/doc/content-posting-api-get-started
- https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/documents-api
- https://docs.dev.runwayml.com/guides/pricing/
- https://lumalabs.ai/api
- https://klingai.com/global/dev/pricing
- https://platform.minimax.io/docs/guides/pricing-video
- https://www.remotion.dev/docs/license/pricing
- https://github.com/remotion-dev/remotion/blob/main/LICENSE.md
- https://pypi.org/project/moviepy/
- https://www.ffmpeg.org/legal.html
- https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md

Código y documentos locales: ver rutas con línea en §1. Documento paralelo del mismo equipo: `.ai/docs/repos_video_contenido.md`.
