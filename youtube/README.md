# App `youtube/` — canales de YouTube conectados por OAuth

App sin modelos ni plantillas propias (no está en `INSTALLED_APPS`): los datos viven en `whatsapp/`
(`SesionWhatsApp` con `proveedor='youtube'` y `ConfigOAuthRed`) y las plantillas en `templates/youtube/` y
`whatsapp/templates/whatsapp/cuentas_oauth/`. Diseño completo, seguridad y activación:
`.ai/docs/linkedin_youtube.md`. Estudio de la red: `.ai/docs/estudio_youtube_automatizacion.md`.

## Archivos

| Archivo | Para qué es |
|---|---|
| `urls.py` | Tupla `youtube_urls` (`sesiones/`, `publicaciones/`, `comentarios/`) + `oauth/inicio/` y `oauth/callback/`. Montada en `/youtube/`. Desde el 2026-12-09 `sesiones/` ya no está en la tupla: `cuentasView` vive en `/whatsapp/sesiones/youtube/` (permiso del módulo único `/whatsapp/sesiones/`) y `/youtube/sesiones/` redirige; `RUTA_PERMISO` de `views.py` es la ruta nueva. Su pestaña de la Guía de redes es `view_centro.py` (`/whatsapp/centro/youtube/`). |
| `oauth.py` | Google OAuth 2.0 de servidor web con PKCE (`usar_pkce()`, se apaga con `settings.YOUTUBE_OAUTH_PKCE = False`): URL de autorización (`youtube.force-ssl`, `access_type=offline`, `prompt=consent`), canje, renovación y revocación (`oauth2.googleapis.com`). |
| `servicio.py` | `ServicioYouTube` (alias `Servicio`): canal propio, videos de la lista de subidas, clasificación de Shorts (`es_short`), formato de publicación unificada, comentarios en texto plano con el título de su video (`titulos`) y filtro de retenidos para revisión, respuesta, subida reanudable en partes de 8 MB, y para "Gestionar publicación" `video_propio`, `editar_video` (reenvía categoría, etiquetas e idiomas; sin descripción nueva, reenvía la que el video tiene ahora), `cambiar_privacidad` (devuelve la privacidad anterior; no escribe si ya la tiene y no toca videos programados) y `eliminar_video` (50 unidades cada cambio). `conectar()` termina la vuelta de OAuth. No escribe en la base. |
| `cuota.py` | Guarda de la cuota diaria compartida en Redis: reservar antes de llamar, tope del 95 %, topes por cuenta, cierre del cubo ante `quotaExceeded`, día del Pacífico. Costos: listas 1 unidad; `comments.insert`, `videos.update` y `videos.delete` 50. Topes por cuenta y día: subidas, respuestas, cambios de videos (`YOUTUBE_CAMBIOS_POR_CUENTA`, 20) y borrados (`YOUTUBE_BORRADOS_POR_CUENTA`, 10). Por dueño, sumando sus canales (`reservar_dueno`): cambios 20, borrados 10 y lecturas de "Gestionar publicación" 150 (constantes al inicio de `cuota.py`; `devolver_dueno` devuelve la reserva si la llamada falla). |
| `retencion.py` | Plazo de 30 días de lo guardado de YouTube (`DIAS_DATOS`, Developer Policies III.E.4): lo no estadístico se refresca cada semana o se borra; las cifras se conservan mientras el canal siga autorizado (comprobado cada 7 días, `ultima_sincronizacion`). Borrado nocturno (`borrar_vencidos`, desde `colector_metricas.retencion`, que comprueba el canal esa noche antes de borrarlo entero) y al momento al desconectar en la app (`borrar_de_cuenta`), con conteos en la auditoría; `invalid_grant` solo pide reconectar; la primera noche no borra nada de un canal conectado. `BORRAR_CIFRAS_ANTIGUAS` (apagada) borra además las cifras de más de 30 días y enciende el aviso de Resultados. |
| `views.py` | `cuentasView`, `oauthInicioView`, `oauthCallbackView`, `comentariosView` (envoltorios de `whatsapp/view_cuentas_oauth.py`; `comentariosView` ya sin ruta: `/youtube/comentarios/` redirige a `/comentarios/youtube/`), `nuevaPublicacionView` (subir video, `/publicaciones/youtube/nueva/`, con la llave `/publicaciones/youtube/`) y `publicacionesView` (`/youtube/publicaciones/`, solo redirige al formulario). |
| `tests.py` | Pruebas sin red ni base (clasificación, cuota, subida, comentarios, OAuth, formulario). |

## Subir un video (`/publicaciones/youtube/nueva/`; antes `/youtube/publicaciones/`, que redirige aquí)

Obligatorios y sin valor por defecto: privacidad (privado, no listado o público), "hecho para niños",
contenido alterado o sintético y promoción pagada. Se envían siempre (`status.privacyStatus`,
`status.selfDeclaredMadeForKids`, `status.containsSyntheticMedia`,
`paidProductPlacementDetails.hasPaidProductPlacement`). Aviso a suscriptores opcional (`notifySubscribers`).
Pantalla con el aviso legal (Términos de YouTube, Política de Privacidad de Google y dónde revocar el acceso) y la
cuenta autora. Archivo hasta 100 MB (límite de nginx), formatos de video comunes. Al terminar, vuelve a
`/publicaciones/youtube/videos/` y borra la caché de esa cuenta. Opcional: un **enlace de captación** de WhatsApp
al final de la descripción, para saber qué leads trajo el video (ver "Si se pauta" en
`.ai/docs/linkedin_youtube.md`). Si la sesión de subida de YouTube vence (404), se avisa para volver a subir.

## Shorts

YouTube no tiene parámetro de API: es Short todo video cuadrado o vertical de hasta 3 minutos (60 s si se subió
antes del 15-oct-2024). `es_short` aplica esa regla con la duración (`contentDetails.duration`) y la orientación
(`fileDetails`, solo del dueño; si falta, `player.embedWidth/embedHeight` con `maxWidth`). Sin orientación, va a
Videos. En la vista unificada, Shorts = Reels.

## Lo que YouTube no permite

Mensajes privados (no existen en la API) y aviso automático de comentarios (se leen al abrir la pantalla).
Publicaciones de comunidad: recurso `posts` solo en piloto para socios.
