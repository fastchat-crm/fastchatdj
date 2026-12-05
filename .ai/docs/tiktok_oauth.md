# TikTok por OAuth (Login Kit), programado como LinkedIn y YouTube

Decisión del dueño: dejar TikTok "programado" para que funcione en cuanto TikTok apruebe la app. Sin migraciones ni modelos
nuevos: reusa `ConfigOAuthRed` y `SesionWhatsApp(proveedor='tiktok')`. Mismo patrón de `.ai/docs/linkedin_youtube.md`.

## Piezas

- `whatsapp/cuentas_oauth.py`: `tiktok` entra en `REDES`, `NOMBRE_RED` e `ICONO_RED`; `credenciales('tiktok')` traduce la
  `client_key` de Conexiones al `client_id` que usa el resto. `state` de un solo uso, `code` de un solo uso, token con
  renovación y desconexión con revocación son los de siempre.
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
  `/tiktok/oauth/callback/`, con el permiso de `/tiktok/sesiones/`. La pantalla manual de sesiones de Business no lista las
  cuentas OAuth y gana el botón "Conectar con TikTok".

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

## Pendiente de nuestro lado

Los videos de TikTok en Publicaciones (otro agente trabaja esa pantalla), la bandeja de comentarios por OAuth y la pantalla
de publicar. `ConfigOAuthRed.red` guarda `tiktok` sin ampliar sus `choices` (`REDES_OAUTH` en `whatsapp/models.py`): ampliar
las opciones solo pide una migración de estado (sin cambio en la base) y se hará con el resto.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py tiktok.test_oauth
