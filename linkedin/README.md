# App `linkedin/` — páginas de empresa de LinkedIn conectadas por OAuth

App sin modelos ni plantillas propias (no está en `INSTALLED_APPS`): los datos viven en `whatsapp/`
(`SesionWhatsApp` con `proveedor='linkedin'` y `ConfigOAuthRed`, `cuenta_id` = `urn:li:organization:<id>`) y las
plantillas en `templates/linkedin/` y `whatsapp/templates/whatsapp/cuentas_oauth/`. Diseño, seguridad y
activación: `.ai/docs/linkedin_youtube.md`.

## Archivos

| Archivo | Para qué es |
|---|---|
| `urls.py` | Tupla `linkedin_urls` (`sesiones/`, `publicaciones/`, `comentarios/`) + `oauth/inicio/`, `oauth/callback/` y `oauth/pagina/`. Montada en `/linkedin/`. Desde el 2026-12-09 `sesiones/` ya no está en la tupla: `cuentasView` vive en `/whatsapp/sesiones/linkedin/` (permiso del módulo único `/whatsapp/sesiones/`) y `/linkedin/sesiones/` redirige; `RUTA_PERMISO` de `views.py` es la ruta nueva. Su pestaña de la Guía de redes es `view_centro.py` (`/whatsapp/centro/linkedin/`). |
| `oauth.py` | OAuth 2.0 de tres patas (`www.linkedin.com/oauth/v2/...`): permisos `rw_organization_admin`, `r_organization_social`, `w_organization_social` y, con el interruptor de Conexiones › LinkedIn encendido (`permisos_pedidos`), `r_organization_social_feed` y `w_organization_social_feed` (comentarios, reacciones y cifras; una página conectada sin ellos pide reconectar: `faltan_permisos_comentarios`); canje y renovación (solo si LinkedIn entregó token de renovación: socios de Marketing Developer Platform). Sin PKCE ni revocación, que LinkedIn no documenta: `revocar` no llama a nada y el acceso dura 60 días. |
| `servicio.py` | `ServicioLinkedIn` (alias `Servicio`) sobre la API REST versionada (`api.linkedin.com/rest`, `LinkedIn-Version` = `settings.LINKEDIN_API_VERSION` o `202611`): páginas que administra el usuario, publicaciones de la página (con métricas de `socialMetadata` si llegan), publicar texto/imagen/video, comentarios y respuesta como la página, y para "Gestionar publicación" `texto_actual` (GET del `commentary`), `editar_publicacion` (PARTIAL_UPDATE de `commentary`, escapado) y `eliminar_publicacion` (DELETE). `conectar()` y `pendiente()` manejan la elección de página. No escribe en la base. |
| `views.py` | Envoltorios de `whatsapp/view_cuentas_oauth.py` (`comentariosView` ya sin ruta: `/linkedin/comentarios/` redirige a `/comentarios/linkedin/`), `oauthPaginaView` (elegir página), `nuevaPublicacionView` (publicar, `/publicaciones/linkedin/nueva/`, con la llave `/publicaciones/linkedin/`) y `publicacionesView` (`/linkedin/publicaciones/`, solo redirige al formulario). |
| `tests.py` | Pruebas sin red ni base. |

## Publicar (`/publicaciones/linkedin/nueva/`; antes `/linkedin/publicaciones/`, que redirige aquí)

Texto de hasta 3.000 caracteres (se escapan los caracteres reservados del formato de texto de LinkedIn para que
salga tal cual; con un **enlace de captación** opcional al final, `comentario_final`), con imagen opcional (Images API: `initializeUpload` + PUT) o video MP4 (Videos API: partes según
`uploadInstructions`, `finalizeUpload` con los ETag y espera breve a `AVAILABLE`). Visibilidad pública, en el feed
de la página. Las direcciones de subida solo se aceptan en https bajo `linkedin.com`.

## Lo que LinkedIn no permite

Leer o enviar mensajes privados de una página: la API pública no lo ofrece (Messages API es solo entre miembros y
para socios aprobados). Reels e historias no existen en LinkedIn. Los nombres de quienes comentan no llegan sin
permisos de perfil: se muestran como "Miembro de LinkedIn" (los de la propia página, con su nombre).
