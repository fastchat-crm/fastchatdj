# Origen de campaña único por contacto (fase 1 implementada)

Pedido del dueño (2026-11-27): un "origen de campaña" por contacto que sirva para todas las redes. La fase 1 (con su
migración) quedó autorizada e implementada el mismo día (§9); las demás siguen siendo diseño. Parte de `redes_capacidades.md` §3b (qué entrega cada red) y de `linkedin_youtube.md` §6 bis (pauta en LinkedIn y
YouTube). Este documento no trae código ni migraciones: describe lo que habría que autorizar y construir.

## 1. Situación de hoy

- **Meta (WhatsApp Cloud, Instagram, Messenger)**: el primer `referral` de un anuncio queda en `Contacto.referral_meta`
  (`whatsapp/procesar_mensaje.py`, solo el primero y solo de Meta). Cada conversación guarda `ad_id`, `ctwa_clid`,
  `referral_source_url`, `referral_headline`, `referral_body`, `referral_medium`, `referral_source_type`, `origen_canal` y
  `referral_payload_json`. `adset_id` y `campaign_id` se completan con el modal "Anuncios de Meta"
  (`MetaAdsService.info_anuncio`, caché `AnuncioMetaCache` con nombres de anuncio, conjunto y campaña). La API de
  conversiones recibe Lead y Purchase con `ctwa_clid` (`meta/capi.py`, `EventoCAPI`).
- **Enlaces propios**: `EnlaceCrecimiento` (wa.me con "(ref: código)") cuenta el primer uso por contacto en
  `UsoEnlaceCrecimiento`; `EnlaceRastreado` cuenta clics de los botones de las reglas de comentarios
  (`ClicEnlaceRastreado`, ligado al comentario). Desde el lote de LinkedIn y YouTube se pueden pegar enlaces de captación
  al publicar en esas dos redes.
- **Campañas propias**: `ConversacionWhatsApp.campana_origen` (difusión de WhatsApp que abrió la conversación).
- **TikTok, LinkedIn, Google y YouTube**: no se guarda nada del anuncio.
- Problema: el dato está repartido (contacto, conversación, enlace), es solo de Meta y no hay último toque ni historial.

## 2. Modelo propuesto: `ToqueCampana` (tabla nueva en `whatsapp`)

Un toque = una vez que un contacto llega o vuelve por algo medible. Primer toque = el más antiguo del contacto; último =
el más reciente. Se calculan con una consulta por índice (`contacto`, `fecha`): no hace falta tocar `Contacto`.

| Campo | Qué guarda |
|---|---|
| `contacto` (FK, borrado en cascada), `sesion` (FK a la cuenta, `SET_NULL`), `conversacion` (FK, `SET_NULL`) | A quién y por qué cuenta y conversación llegó. |
| `red` | whatsapp, instagram, facebook, tiktok, linkedin, youtube, google, web u otro. |
| `tipo` | anuncio, formulario (lead form), enlace_captacion, enlace_rastreado, publicacion (comentario→DM), campana_propia u orgánico. |
| `campana_id`, `campana_nombre`, `conjunto_id`, `conjunto_nombre`, `anuncio_id`, `anuncio_nombre` | Ids y nombres de la red (nombres cuando lleguen por su API). |
| `publicacion_id` | Post, reel o video donde se originó (comentario o enlace pegado en una publicación). |
| `enlace_captacion` (FK `EnlaceCrecimiento`, `SET_NULL`), `enlace_rastreado` (FK, `SET_NULL`), `campana_propia` (FK `Campana`, `SET_NULL`) | Origen propio de MensajerIA. |
| `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term` | UTM de los enlaces propios. |
| `id_clic`, `tipo_clic` | `ctwa_clid`, `gclid`, `gbraid`, `wbraid`, `fbclid`, `ttclid` o `li_fat_id`: identificador seudónimo del clic. |
| `url`, `titular` | URL de origen y titular del anuncio, recortados. |
| `fecha` | Momento del toque (no el del registro). |
| `datos` (JSON) | Solo los campos útiles del payload de la red, ya filtrados (nunca el crudo completo ni tokens). |

Hereda de `ModeloBase` (`status` para borrado lógico). Deduplicación: el mismo contacto, red, tipo y anuncio/enlace/
publicación dentro de 24 horas no crea otro toque.

## 3. De dónde sale cada dato

| Red | Dato de origen | Fuente oficial |
|---|---|---|
| WhatsApp Cloud | `referral`: `source_id` (anuncio), `source_url`, `source_type`, `headline`, `body`, medio y `ctwa_clid`; conjunto y campaña por Marketing API (`ads_read`) con el id del anuncio | developers.facebook.com/docs/whatsapp/cloud-api/webhooks/payload-examples |
| Messenger e Instagram | `referral` y `messaging_referrals` (`source` ADS o SHORTLINK, `ad_id`, `ref`); `ref` de enlaces m.me / ig.me propios | developers.facebook.com/docs/messenger-platform/reference/webhook-events/messaging_referrals |
| Formularios de Meta | Webhook `leadgen` con formulario, anuncio, conjunto y campaña; exige `leads_retrieval` y revisión de la app | developers.facebook.com/docs/marketing-api/guides/lead-ads/ |
| WhatsApp QR | Nada de la red: solo enlaces de captación ("ref: código") | — |
| TikTok | Lead Generation de TikTok API for Business (campaña, grupo y anuncio): por confirmar; mensajes de anuncios: beta | business-api.tiktok.com/portal/docs |
| LinkedIn | Lead Sync API (`r_marketing_leadgen_automation`, programa aparte): `leadType`, `owner`, `versionedLeadGenFormUrn`, `associatedEntity` y `leadMetadata.sponsoredLeadMetadata.campaign`; la Posts API solo marca patrocinados (`adContext.dscAdAccount`) | learn.microsoft.com/en-us/linkedin/marketing/lead-sync/leadsync |
| Google Ads y YouTube | `gclid` (o `gbraid`/`wbraid`) en la URL de destino por etiquetado automático; webhook de formularios de Google Ads con campaña y grupo (por confirmar); YouTube Analytics solo agregado | support.google.com/google-ads/answer/9744275, developers.google.com/google-ads/webhook/docs/overview |
| Enlaces propios | Código del enlace de captación, UTM y id de clic que traiga la URL | `whatsapp/funciones_growth.py`, `whatsapp/view_enlaces_rastreados.py` |

## 4. Cómo se llena con lo que ya existe

1. **Referral de Meta**: en `procesar_mensaje.py`, donde hoy se guarda `referral_meta` y los campos de la conversación,
   crear además el toque (red según el proveedor de la sesión, tipo anuncio). Los nombres de anuncio, conjunto y campaña
   se completan después desde `AnuncioMetaCache` (cron o al abrir el modal), sin frenar el webhook.
2. **Enlaces de captación**: en `funciones_growth.procesar_growth_link`, cuando registra el `UsoEnlaceCrecimiento`,
   crear el toque con el enlace (su nombre hace de campaña) y, si se pegó en una publicación de LinkedIn o YouTube, su id.
3. **Comentario → mensaje** (`ReglaComentario`): al crear la conversación desde un comentario, toque tipo publicación
   con `publicacion_id` = `media_id` del comentario; si hubo clic en un `EnlaceRastreado`, se enlaza.
4. **Campañas propias**: cuando una difusión abre una conversación (`campana_origen`), toque tipo campana_propia.
5. **Enlaces con UTM o gclid** (nuevo): una redirección propia corta (`/r/<código>`) que guarda UTM e id de clic junto
   al código y lleva a wa.me con "(ref: código)"; al llegar el mensaje, el código une el clic con el contacto.
6. **Carga inicial**: un script con vista previa, `--aplicar` y `--revertir` (como los del menú) que crea toques desde
   `referral_meta`, los campos de las conversaciones, `UsoEnlaceCrecimiento` y `campana_origen` ya guardados.
7. **Fases con aprobación**: `leadgen` de Meta, Lead Sync de LinkedIn, webhook de formularios de Google Ads y Lead
   Generation de TikTok crean el contacto (si no existe, con su consentimiento del formulario) y su toque tipo formulario.

## 5. Migración que hay que autorizar

Una migración en `whatsapp`: `CreateModel` de `ToqueCampana` con los campos del §2, sus FK (`Contacto` en cascada; sesión,
conversación, enlaces y campaña propia con `SET_NULL`) e índices por (`contacto`, `fecha`), (`red`, `campana_id`),
(`enlace_captacion`) y (`id_clic`). No modifica tablas ni datos existentes: `Contacto.referral_meta` y los campos de la
conversación siguen igual (compatibilidad con CAPI, el modal y los reportes de hoy). SQL estimado: un `CREATE TABLE`,
sus FK y unos 8 índices. La carga inicial va aparte, con su script y respaldo previo de la base.

## 6. Dónde se ve

- **Ficha del contacto** (panel de la conversación y `/whatsapp/contacto/`): bloque "Origen de campaña" con primer y
  último toque (red con su insignia, tipo, campaña / anuncio / enlace o publicación, fecha) e historial desplegable.
- **Bandeja** (`/conversaciones/`): filtros por red de origen, tipo y campaña o enlace; insignia de origen en la tarjeta.
- **Reportes** (`/whatsapp/analytics/`): leads, conversaciones y ventas del pipeline por campaña, anuncio, enlace o
  publicación, eligiendo primer o último toque; exportación. YouTube va siempre aparte: su política prohíbe métricas
  derivadas que lo sumen con otras redes.
- **Pipeline**: el origen en la tarjeta de cada oportunidad. **Conversiones**: CAPI sigue usando `ctwa_clid`; el `gclid`
  queda listo para las conversiones offline de Google (fase 4).

## 7. Privacidad (LOPDP, Ecuador)

- **Finalidad y base**: atribuir leads y medir campañas del propio cliente (responsable del tratamiento; MensajerIA es
  encargado). La política de privacidad del sitio (`/privacidad/`) y la del cliente deben decir que se guarda de qué
  anuncio, enlace o publicación llegó cada contacto.
- **Minimización**: ids, nombres de campaña, UTM, id de clic, URL y titular; nunca IP, dispositivo, ubicación ni el
  payload crudo completo. Los ids de clic son datos personales seudónimos: mismo cuidado que el teléfono.
- **Alcance**: solo el equipo dueño de la cuenta (`permisos_sesion.sesiones_del_usuario`); sin agregados entre empresas.
- **Conservación y derechos**: los toques se borran con el contacto y ante una solicitud de eliminación u oposición; plazo
  propuesto de 24 meses desde el último toque, configurable. Acceso y portabilidad: el historial sale en la exportación
  de la ficha del contacto.
- **Plataformas**: los datos de anuncios de Meta, LinkedIn y Google solo se usan para el anunciante que los generó; no se
  arman audiencias ni se cruzan entre clientes (políticas de plataforma y "uso limitado" de Google).

## 8. Plan por fases

| Fase | Qué incluye | Requiere |
|---|---|---|
| 1 | Modelo y migración; toques desde el referral de Meta, enlaces de captación, comentario→mensaje y campañas propias; carga inicial; bloque en la ficha del contacto | Autorizar la migración |
| 2 | Filtros en la bandeja, reportes por campaña / anuncio / enlace con primer y último toque, nombres desde `AnuncioMetaCache`, redirección `/r/<código>` con UTM y `gclid` | Nada externo |
| 3 | Formularios: `leadgen` de Meta, Lead Sync de LinkedIn, webhook de formularios de Google Ads, Lead Generation de TikTok | Aprobaciones de cada red |
| 4 | Conversiones de vuelta a las redes: CAPI (ya existe) más Google Ads con Data Manager API (`gclid`) y LinkedIn | Acceso de desarrollador de Google Ads y producto de conversiones de LinkedIn |

Por confirmar antes de la fase 3: campos exactos de `leadgen`, del webhook de formularios de Google Ads y de Lead Generation
de TikTok; si Lead Sync puede ir en la misma app que Community Management API.

## 9. Fase 1 implementada (2026-11-27)

- Modelo `ToqueCampana` al final de `whatsapp/models.py`; migración `whatsapp/migrations/0073_toquecampana.py` (un
  `CreateModel`, depende de `0072_linkedin_youtube`). Índices `whatsapp_toque_contacto_fecha`,
  `whatsapp_toque_red_campana` y `whatsapp_toque_id_clic`, más los de cada FK.
- Lógica en `whatsapp/origen_campana.py`: `registrar_toque` (nunca lanza; no repite el mismo toque en ±24 h),
  `desde_referral` (WhatsApp: `source_id` con `source_type` ad es el anuncio; Instagram y Messenger: `ad_id`;
  `ctwa_clid` como id de clic), `desde_enlace_captacion`, `desde_comentario`, `desde_campana_propia`, nombres y padres
  desde `AnuncioMetaCache` si ya están, `toques_visibles(usuario)` (alcance de `contactos_visibles`) y `resumen`.
- Ganchos de una línea: `procesar_mensaje.py` (referral de una conversación nueva), `funciones_growth.procesar_growth_link`
  (primer uso del enlace) y `funciones_comentarios` (comentario que pasa a conversación). `campana_origen` hoy no lo llena
  nadie: la carga inicial lo toma si está y `desde_campana_propia` queda lista.
- Ficha del contacto (`/whatsapp/contacto/`, acciones `ver` y `change`): bloque "Origen de campaña" con primer y último
  toque e historial (`whatsapp/templates/whatsapp/contacto/_origen_campana.html`, componentes de la plantilla). El id de
  clic no se muestra, solo "con identificador de clic".
- Carga inicial: `scripts/cargar_origen_campana.py` (vista previa por defecto, `--aplicar` con respaldo en
  `/home/fastchat/respaldos/origen_campana/`, `--revertir RESPALDO` da de baja lo creado). Idempotente.
- Pruebas: `DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python
  /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_origen_campana`.
- Nota: la conversación guarda `campaign_id = source_id` del referral de WhatsApp, pero ese `source_id` es el id del
  anuncio; el toque lo guarda como anuncio. No se cambió la conversación (fuera de esta fase).
- Carga inicial (ajustes del revisor, 2026-11-27): procesa por lotes de `LOTE` filas con commit en cada uno; el respaldo guarda solo los ids que la carga creó (`registrar_toque` marca `creado_ahora`), no los de los ganchos en vivo, y se reescribe dentro de cada lote, así `--revertir` sirve aunque el proceso muera. La fuente 2 (conversación) salta el anuncio que el contacto ya tiene (sin ventana de tiempo). `_texto` quita `\x00` (PostgreSQL falla con NUL) y `--revertir` sin ruta muestra el uso.
