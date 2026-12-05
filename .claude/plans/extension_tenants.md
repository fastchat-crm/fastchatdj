# Extensión a varios inquilinos: una dirección por empresa

> Fecha: 2026-11-26. Estado: plan, sin código. Decisión vigente del dueño: "por el momento una sola
> dirección hasta ver cómo va trabajando esto". Este plan describe cómo crecer cuando se decida, sin
> rehacer lo anterior. Base obligatoria: [`fase_empresa.md`](../../.ai/docs/fase_empresa.md). Método:
> skill `arquitecto-software` (descubrimiento, diseño, riesgos, pasos verificables, documentación).

## 1. Resumen para el dueño

**Qué es.** Hoy todos entran por `mensajeria.broktech.com.ec`. Odoo da a cada cliente `cliente.odoo.com`.
Aquí se llega a eso por etapas: un identificador corto por empresa (`acme`), luego `acme.<dominio>`,
después el dominio del propio cliente (`crm.acme.com`) y, solo si un contrato lo exige, servidor propio.

**Qué se gana con la dirección por empresa (Etapa 2):**
- Marca: pantalla de acceso y app del celular con nombre, logo y colores de cada empresa. Es la base para vender con marca propia a agencias (lo que GoHighLevel llama "SaaS mode").
- Dos empresas a la vez: cada dirección tiene su propia sesión. Mientras la empresa activa viva en la sesión (etapas 0 y 1), cambiarla en una pestaña la cambia en todas, y lo que el usuario cree en la otra pestaña puede quedar en la empresa equivocada.
- Orden: cada enlace (correo, notificación, ticket de soporte) dice de qué empresa es.

**Qué no da.** La dirección no aísla datos; eso lo hace `fase_empresa.md` (columna `empresa` + django-scopes).
En Odoo cada `x.odoo.com` es además una base de datos aparte: esa parte equivale a la Etapa 4, no a la 2.

**Qué cuesta** (estimación gruesa, una persona que conoce el código, sin contar fase_empresa 2a–2d):

| Etapa | Trabajo | Servidor | Molestia para clientes |
| --- | --- | --- | --- |
| 1. `/e/acme/` | ~1 semana | nada | ninguna |
| 2. `acme.<dominio>` | 3 a 5 semanas + 2 de piloto | casi nada (certificado gratis); requiere DNS con API | iniciar sesión y reinstalar la app una vez |
| 3. `crm.cliente.com` | 2 a 3 semanas + operación continua | bajo | el cliente configura su DNS |
| 4. Servidor propio | 1 a 2 semanas la primera vez, 1 a 2 días por cliente | un servidor por cliente: aquí no cabe (fastchat ya ocupa ~6 de 15 GB en un equipo compartido con ~10 apps) | migración de datos |

**Cuándo conviene.** Nunca antes de terminar fase_empresa 2a–2d: sin aislamiento por empresa, un
subdominio solo aparenta separación. La Etapa 1 conviene hacerla junto con fase_empresa 2b: es barata y
corrige dependencias del código que ya hoy son un riesgo (§2, §4). La Etapa 2, cuando aparezca una señal:
1. Un cliente o agencia pide su propia dirección o marca blanca como condición de compra.
2. Hay usuarios que atienden varias empresas a diario, o aparece el primer "respondí desde la empresa equivocada".
3. Se superan ~20–30 empresas activas y soporte necesita reconocer la empresa por la dirección.

La Etapa 3 solo como plan de pago (marca blanca). La Etapa 4 solo si un contrato exige aislamiento
(regulación, auditoría, residencia de datos).

**Recomendación:** seguir con una sola dirección, como se decidió; hacer la Etapa 1 junto con
fase_empresa 2b; y decidir desde ya el dominio base y el DNS (§6), que condicionan la Etapa 2 y no cuestan
nada hasta usarlos.

## 2. Punto de partida

`fase_empresa.md` ya resuelve: `Empresa` + `Membresia` (§2.1), qué modelos llevan `empresa` (§2.4),
empresa activa por sesión validada contra la membresía en `EmpresaActivaMiddleware` (§3), webhooks por id
del activo, consumers y crons por empresa (§3, 2c), traspaso con `poblar_empresas` (§4) y django-scopes
(2d). Este plan no lo repite; agrega:
- La dirección como fuente de la empresa (host → empresa), con la membresía como control.
- Sesiones y cookies por dirección, y el traspaso de sesión entre direcciones.
- Qué URLs absolutas dependen hoy del host y cuáles deben quedar fijas (§4).
- `state` de OAuth guardado en el servidor; app instalable y push por dirección.
- Dominio propio del cliente y aislamiento fuerte.

**Efecto de la decisión de hoy (una sola app de la plataforma por red social).** Las URLs de retorno de
OAuth y los webhooks quedan fijos en el dominio principal. La credencial por empresa y la URL de webhook
por empresa (`/whatsapp/meta_webhook/<empresa_slug>/`) de fase_empresa §2.3 y 2c no hacen falta en las
etapas 0 a 3; vuelven solo en la Etapa 4 si una instancia dedicada usa su propia app. Falta actualizar
§2.3 de ese documento (aquí no se tocó: este plan es el único archivo modificado).

**Hallazgos del código que condicionan el plan:**
- `/api/enviar-mensaje/` no tiene autenticación (`fastchatdj/urls.py:157` → `seguridad/api_mensajeria.py:13-15`, y `:54` toma cualquier `SesionWhatsApp` por id): cualquiera puede enviar desde el número de cualquier empresa. Cerrar antes de cualquier etapa.
- Cualquier dueño de una sesión Meta puede reescribir el webhook de la app de plataforma con la URL tomada del host (`whatsapp/meta_diagnostico_view.py:623-686`, solo `@login_required` + `sesion_propia`). Con subdominios o dominios propios eso desvía los webhooks de todas las empresas.
- 15 lugares arman URLs con `request.build_absolute_uri` o el `Host` (§4), entre ellos el `redirect_uri` de OAuth y la URL que Node guarda por sesión.
- El login guarda `session['empresa_selected']` = la última `Empresa` creada en todo el sistema, sin relación con el usuario (`public/view_login.py:40-41`, `autenticacion/view_login.py:29-30`). Nadie la lee; no debe confundirse con la empresa activa. El `next` del login no se valida (`public/view_login.py:46-47`).
- nginx carga dos veces el sitio: `sites-enabled/fastchatdj.conf` y el enlace `sites-enabled/fastchatdj.conf.old` → `/home/fastchat/fastchatdj/fastchatdj.conf` (`/etc/nginx/nginx.conf:60` incluye `sites-enabled/*`). Gana el primero; editar el otro no tiene efecto.

## 3. Etapas

### Etapa 0 — hoy: una dirección, empresa por el usuario que inicia sesión
- **Cliente:** todos entran por `mensajeria.broktech.com.ec`; con fase_empresa 2b cambia de empresa con el selector "Empresa ▾".
- **Técnico:** fase_empresa 2a–2d. La empresa activa es `request.session['empresa_id']`; todas las pestañas comparten esa sesión.
- **Datos:** `poblar_empresas` (fase_empresa §4).
- **Riesgo:** un usuario cambia de empresa en una pestaña y lo que crea en otra cae en la nueva, porque `ModeloBase.save` toma la empresa del request (`core/custom_models.py:125-127`, fase_empresa 2a).
- **Reversión:** no aplica (estado base).
- **Pasar a Etapa 1:** 2a y 2b en producción (middleware, selector, helpers de alcance por empresa).

### Etapa 1 — identificador corto (slug) y prefijo opcional, sin subdominios
- **Cliente:** elige su identificador al registrarse. Los enlaces de correos y notificaciones son `https://mensajeria.broktech.com.ec/e/acme/whatsapp/conversaciones/?conv=…` y abren la empresa correcta aunque la activa fuera otra. Si cambió de empresa en otra pestaña, la acción se rechaza con "Cambiaste de empresa en otra pestaña; recarga la página" en lugar de guardar en la empresa equivocada.
- **Modelo:** `Empresa.slug` (ya previsto en fase_empresa §2.1) validado desde el primer día como etiqueta DNS, para no renombrar en la Etapa 2: `^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$`, sin `--` en las posiciones 3–4 (excluye `xn--`), único sin distinguir mayúsculas y fuera de la lista de reservados. Tabla nueva `EmpresaSlugHistorico(empresa, slug, reemplazado_en)`: los nombres viejos redirigen y nunca se reasignan. Ambos necesitan aprobación.
- **Rutas:** `/e/<slug>/` y `/e/<slug>/<resto>` en `fastchatdj/urls.py`. La vista exige sesión y membresía activa (slug inexistente o sin membresía: el mismo 404), fija `session['empresa_id']` y redirige a `/<resto>` con su query; `resto` solo puede ser una ruta interna (`url_has_allowed_host_and_scheme` con el host actual), si no, `/panel/`.
- **Prefijo de entrada, no permanente:** hay más de 500 `href`/`action` absolutos en plantillas y cientos de rutas escritas en JS (convención del repo). Mantener el prefijo en cada enlace obligaría a reescribirlos; el subdominio logra lo mismo sin tocarlos.
- **Guardia de pestañas:** un `<meta>` con la empresa en `templates/base.html` y `templates/base_chat.html`, y el `beforeSend` global de jQuery (`templates/base.html:968-971`, `templates/base_chat.html:244-246`) envía `X-Empresa-Id`; `EmpresaActivaMiddleware` responde 409 a los POST cuyo encabezado no coincida con la sesión. Cubre jQuery; `fetch` y formularios clásicos quedan sin guardia (mejora parcial que el subdominio completa).
- **Direcciones absolutas:** módulo nuevo `core/direcciones.py` con `url_plataforma(ruta)` (siempre `settings.URL_GENERAL`) y `url_empresa(empresa, ruta)` según `settings.MODO_DIRECCION_EMPRESA`: `sesion` → `URL_GENERAL`; `ruta` → `URL_GENERAL/e/<slug>`; `subdominio` → `https://<slug>.<DOMINIO_BASE>`; con dominio propio verificado, ese dominio. Se reemplazan los 15 usos del host (§4) y los enlaces de notificaciones (§7).
- **OAuth:** el `state` pasa de la sesión a Redis (`whatsapp/estado_compartido.py`) con usuario, empresa y origen (§4). Con una sola dirección funciona igual y deja lista la Etapa 2.
- **Login y registro:** quitar `empresa_selected`, validar `next`; `public/view_registro.py` sugiere el slug desde el nombre y permite editarlo (el registro se rehace en fase_empresa 2b, `docs/SEGURIDAD.md` §2.10).
- **Datos:** slugs de las empresas existentes con una opción `--slugs` de `poblar_empresas` (`--dry-run` por defecto; el reporte lista colisiones y reservados).
- **Riesgo:** bajo. Cuidar la redirección abierta por `resto` y que las respuestas no revelen qué slugs existen.
- **Reversión:** quitar la ruta `/e/` y volver `MODO_DIRECCION_EMPRESA` a `sesion`. El slug queda sin uso.
- **Pasar a Etapa 2:** fase_empresa 2c y 2d en producción (scopes activos); pruebas de §5.3 en verde; ninguna URL de plataforma armada con el host; `/api/enviar-mensaje/` cerrado; dominio base y DNS decididos (§6); al menos una señal del resumen.

### Etapa 2 — subdominio por empresa (`acme.<base>`)
- **Cliente:** entra por `acme.<base>` con su logo, instala la app con su nombre e ícono, puede tener dos empresas abiertas en pestañas distintas y elige su dirección al registrarse. Una vez: vuelve a iniciar sesión (cambia el nombre de la cookie) y reinstala la app que instaló desde el dominio principal.

```text
<base>          zona de plataforma: landing, login central, registro, webhooks, OAuth, /r/, widget, APIs, /admin/, /plataforma/
acme.<base>     zona de empresa: /panel/, /whatsapp/, /crm/, /ws/ ...   empresa = host, control = Membresia
crm.acme.com    (Etapa 3) zona de empresa, mismo código
```

| Componente | Cambio (`<base>` se decide en §6; ejemplo `mensajeria.broktech.com.ec`) |
| --- | --- |
| DNS | Comodín `*.<base>` (A/AAAA a la IP del servidor) además de `<base>`. |
| Certificado | Let's Encrypt emite comodines solo por DNS-01. El certificado actual usa `standalone` (`/etc/letsencrypt/renewal/mensajeria.broktech.com.ec.conf`) con `pre_hook = systemctl stop nginx`: cada renovación corta unos segundos todas las apps del servidor. Hace falta el plugin del proveedor DNS o delegar `_acme-challenge.<base>` por CNAME a un servicio tipo acme-dns. Nombres: `<base>` y `*.<base>` (el comodín no cubre el dominio base ni dos niveles). Renovación por el timer de certbot con `--deploy-hook "systemctl reload nginx"`. |
| nginx (`/etc/nginx/sites-enabled/fastchatdj.conf`) | `server_name <base> *.<base>;` en líneas 4 y 12 (o una regex que acepte una sola etiqueta `[a-z0-9-]{3,32}`); redirección 80→443 con `$host` (línea 7); `X-Forwarded-Host $host` en lugar de `$server_name` (líneas 56 y 64: con varios nombres `$server_name` es siempre el primero, y con `USE_X_FORWARDED_HOST` Django vería siempre el dominio principal); HSTS con `includeSubDomains` (línea 43); `X-Robots-Tag: noindex` en subdominios; servidor 443 `default_server` con `ssl_reject_handshake on;` (nginx 1.24 lo soporta) para que un nombre desconocido no caiga en otra app (hoy el primer 443 cargado es `conf.d/10-backcalendar.conf`; afecta a todo el servidor); quitar el duplicado `.old`. `/media/`: §5.2. |
| Settings (supuestos: no se leyó `settings.py`) | `ALLOWED_HOSTS = ['<base>', '.<base>']` (el punto acepta cualquier profundidad; el middleware exige una sola etiqueta). `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` (nginx ya envía la cabecera, línea 67) para que Django acepte el mismo origen sin listas. `CSRF_TRUSTED_ORIGINS` **sin** `https://*.<base>`. `SESSION_COOKIE_DOMAIN = None` y `CSRF_COOKIE_DOMAIN = None`. `SESSION_COOKIE_NAME = '__Host-sessionid'` con `SESSION_COOKIE_SECURE = True`. La cookie CSRF sigue como `csrftoken`: 16 archivos la leen por nombre (p. ej. `templates/base.html:970`, `static/stylenew/sesiones.js:17`); pasarla a `__Host-csrftoken` cuando esa lectura se centralice. Nuevos: `DOMINIO_BASE`, `MODO_DIRECCION_EMPRESA`. `URL_GENERAL` sigue siendo la dirección de plataforma. |
| Middleware (`core/custom_middleware.py`) | `EmpresaActivaMiddleware` (fase_empresa §3) resuelve por host. (1) `<base>`: sirve la zona de plataforma; una ruta de la app redirige (GET) al subdominio de la empresa activa si esa empresa ya está en el piloto, y si no se sirve como hoy. (2) `<slug>.<base>`: `Empresa(slug, activa=True)` con caché en Redis; slug del historial → 301 solo en GET; inexistente → 404 neutro. (3) Usuario sin membresía activa en esa empresa → 403 con enlace a "mis empresas", sin datos. (4) `session['empresa_id']` distinto de la empresa del host → `flush()` y al login. (5) django-scopes con la empresa del host. (6) `RUTAS_SOLO_PLATAFORMA` (mismo estilo que `RUTAS_LIBRES_CAMBIO_CLAVE`, `:29-32`) → 404 en subdominios; se arma con §4 y clasificando las 18 vistas `@csrf_exempt` (17 módulos), que no son todas de plataforma (`whatsapp/sync_contacts.py` y `whatsapp/update_profile_view.py` las usa la app). Va después de `AuthenticationMiddleware` y antes de `RequestMiddleware` (`:58-68`), para que `get_current_request()` y `ModeloBase.save` vean `request.empresa`. Activación por empresa con una lista piloto en `ParametroSistema` (`seguridad/models.py:606`): sin migración ni reinicio. |
| Login y cambio de empresa | Login en el subdominio (mismo origen) que además exige membresía en esa empresa. Login central en `<base>` con la lista de empresas del usuario. Traspaso entre direcciones con token de un solo uso (Redis, 60 s, ligado a usuario y empresa destino): `https://<slug>.<base>/sso/aceptar/?t=…` lo consume, llama `login()` (rota la clave de sesión), fija `empresa_id`, responde con `Referrer-Policy: no-referrer` y redirige a un `next` interno. El selector "Empresa ▾" crea el token desde el subdominio actual (`/sso/ir/<slug>/`, POST con CSRF). La suplantación (`seguridad/cambiar_sesion_view.py:12-32`) arranca en la consola de plataforma y aterriza por el mismo traspaso con `user_anterior`; validar `path` en `:52`. |
| WebSockets | `AllowedHostsOriginValidator` (`fastchatdj/asgi.py:18`) usa `ALLOWED_HOSTS`: aceptará el Origin de cualquier subdominio. Middleware de Channels nuevo que exige `Origin` == `Host` y pone `scope['empresa']`; los consumers comparan la empresa del objeto con la del host (`whatsapp/consumers.py:37-47`, `:164-171`, `:222-229`, `voz/consumers.py:185-216`). Los grupos (`chat_<id>`, `whatsapp_session_<id>`) usan ids globales: el prefijo `empresa_<id>_` de fase_empresa §3 es opcional; lo que aísla es el chequeo en `connect()`. El JS ya arma la URL con `window.location.host` (p. ej. `whatsapp/templates/whatsapp/conversaciones/listado_expirado.html:404`): sin cambios. |
| App instalable | Se sirve `pwa/templates/pwa/service_worker.js` por `pwa/views.py:101-104`; el `serviceworker.js` de la raíz no se sirve. Cada subdominio tiene su propio registro, caché e instalación. Manifest por empresa en `pwa/views.py:77-98` (hoy nombre e íconos salen de `Configuracion` global, `:80`); `start_url` y `scope` relativos sirven igual; `Cache-Control: public` vale porque la respuesta varía por host. Favicon por vista (hoy se fija al importar, `fastchatdj/urls.py:41-43`). Íconos de push en caché de módulo (`pwa/notificaciones.py:7`) → por empresa. |
| Push | La suscripción es por origen pero se guarda solo por usuario (`pwa/templates/pwa/push_optin.html:78-90`) y `enviar_push_usuario` (`pwa/notificaciones.py:83-100`) envía a todas las del usuario: un aviso de A llegaría a la app de B. Tabla nueva `SuscripcionPushEmpresa(push_information, empresa)` escrita por una vista autenticada del subdominio; enviar solo a las de la empresa con `webpush.utils.send_to_subscription`. No usar grupos de django-webpush para esto: un anónimo puede suscribirse a cualquier grupo (`venv/lib/python3.10/site-packages/webpush/views.py:33` y `forms.py:20-21`). |
| Correos y notificaciones | `url_empresa()` en `crm/helpers_asignacion.py:56-61` y `crm/helpers_correo_flujo.py:65-71` (el mismo `_link_conversacion` duplicado), `agenda/notificaciones.py:13-14`, `core/notificacion_config.py:25` y `public/view_registro.py:56`. Los crons pasan la empresa explícita. Los enlaces `/e/<slug>/…` de la Etapa 1 siguen sirviendo: `<base>` los redirige al subdominio. |
| Nombres reservados | En `core/direcciones.py`: `www app api admin plataforma panel login registro sso auth oauth webhook webhooks hooks static media ws cdn mail smtp imap pop ftp mx ns1 ns2 autodiscover autoconfig status ayuda soporte help docs blog billing pagos dev staging test demo beta meta facebook instagram whatsapp tiktok linkedin google mensajeria fastchat broktech`, más todo lo que empiece con `xn--`. Marcas conocidas y palabras ofensivas: revisión manual (§6). |
| Cambio de nombre | Configuración de la empresa → Dirección. El slug viejo pasa a `EmpresaSlugHistorico`; `viejo.<base>` responde 301 a `nuevo.<base>` solo en GET durante 12 meses; POST y WebSocket a un nombre viejo → 404 (una redirección 301/302 convierte el POST en GET). El nombre viejo nunca se reasigna: otra empresa recibiría enlaces, marcadores y apps instaladas. Propuesta: un cambio cada 30 días. Las sesiones y apps instaladas con el nombre viejo se pierden: avisarlo en la pantalla. |
| Registro | En `<base>` (`public/view_registro.py`): nombre de la empresa → slug sugerido editable, con verificación de disponibilidad (endpoint con `rate_limit`); al crear empresa y membresía, traspaso al subdominio. |

- **Datos:** `SuscripcionPushEmpresa` (nueva) y la lista piloto. Las sesiones Baileys ya registradas apuntan al dominio principal (hoy hay un solo host) y no se tocan si `whatsapp/view_sesiones.py:115` usa `url_plataforma` antes del corte. Renombrar la cookie cierra todas las sesiones una vez (hacerlo en horario de poco uso). Las suscripciones push del dominio principal quedan para avisos de plataforma o se borran.
- **Riesgo:** alto en acceso (cookies, CSRF, traspaso) y medio en OAuth y app instalable. Se mitiga con piloto de una empresa durante 2 semanas, las pruebas de §5.3 y el dominio principal sirviendo la app completa a las empresas fuera del piloto.
- **Reversión:** sacar la empresa de la lista piloto (o `MODO_DIRECCION_EMPRESA='ruta'` para todas): sus subdominios responden 302 a `URL_GENERAL/e/<slug>/<ruta>` y vuelve la resolución por sesión. Webhooks, OAuth, pasarela y crons no cambian porque nunca dependieron del subdominio. DNS y certificado pueden quedar.
- **Pasar a Etapa 3:** Etapa 2 estable 2 meses sin incidentes de aislamiento; un cliente que pague por dominio propio; Daphne y Node sin root (`docs/SEGURIDAD.md` §2.5 y §2.13, pendientes), porque la Etapa 3 agrega un proceso que escribe configuración de nginx.

### Etapa 3 — dominio propio del cliente (`crm.cliente.com`)
- **Cliente:** marca blanca. Crea un CNAME a `clientes.<base>` (o un A a la IP) y un TXT de verificación; ve el estado: pendiente, verificado, certificado emitido, error.
- **Modelo:** nuevo `DominioEmpresa(empresa, dominio único, token, verificado_en, estado, certificado_vence, principal)` (aprobación).
- **Propiedad:** TXT `_mensajeria.<dominio>` = token aleatorio por empresa y dominio, más el CNAME/A hacia el servidor. Cron diario que re-verifica; si desaparecen, aviso y baja tras una gracia, para no servir un dominio que el cliente ya no controla. Dependencia nueva `dnspython` (aprobación).
- **Certificados:** HTTP-01 por dominio (ya apunta aquí). Con menos de ~20 dominios: un job de root con timer de systemd, nunca el proceso web, que lee los dominios verificados, corre `certbot certonly --webroot`, genera un bloque `server` explícito por dominio desde una plantilla en `/etc/nginx/conf.d/fastchat-clientes/`, valida con `nginx -t`, recarga y revierte el archivo si falla. El dominio se valida con regex estricta antes de escribir (inyección en la configuración). Si crecen: Caddy con TLS bajo demanda y su consulta `ask` a Django, o un servicio externo de "custom hostnames" (ambos agregan un componente).
- **Django:** `ALLOWED_HOSTS` no admite una lista dinámica: `['*']` solo con nginx de portero (hay bloque solo para dominios verificados y el `default_server` rechaza el resto), y el middleware responde 400 a todo host que no sea `<base>`, un subdominio válido o un `DominioEmpresa` verificado. CSRF por mismo origen y cookies sin dominio, como en la Etapa 2; traspaso de sesión desde `<base>`; la página final del popup OAuth se sirve en el dominio del cliente; `url_empresa()` usa su dominio principal.
- **Datos:** ninguno masivo.
- **Riesgo:** medio-alto y operativo: certificados que fallan, DNS del cliente mal configurado, un proceso root que escribe configuración. Antes debe estar corregido `whatsapp/meta_diagnostico_view.py:659`: con un dominio propio, un cliente podría apuntar el webhook de la app de plataforma a su dominio y después mover ese DNS a su propio servidor.
- **Reversión:** por dominio: estado "inactivo" → su bloque responde 301 al subdominio durante la gracia y después se elimina.
- **Pasar a Etapa 4:** un contrato que exija aislamiento y presupuesto para servidor dedicado.

### Etapa 4 — aislamiento fuerte (solo si un cliente lo exige)

| | Esquema por empresa (django-tenants) | Base por empresa | Instancia dedicada |
| --- | --- | --- | --- |
| Qué aísla | Tablas (`search_path`) | La base completa | Todo: procesos, base, Redis, archivos, dominio |
| Cambio en fastchat | Grande: cada webhook, consumer y cron fija el esquema antes de tocar datos; los webhooks llegan al esquema público y necesitan una tabla activo → esquema; Channels no tiene soporte nativo. Es lo que fase_empresa §1 descartó | Grande: router de base por petición, conexiones por base, consola y facturación consultan N bases | Ninguno en el código: es operación |
| Migraciones | Por esquema: ~140 modelos × N; las migraciones no se versionan (`.gitignore:2`), riesgo de esquemas desiguales | Por base, mismo riesgo | Por instancia (`actualizar.sh`) |
| Costo en este servidor | Poca RAM; mucho tiempo de migración y riesgo | Más conexiones a PostgreSQL | No cabe: 4 vCPU y 15 GiB (7,3 libres) compartidos con ~10 apps; según `ps`, fastchat ocupa ~5 GB en gunicorn (8 procesos de ~650 MB, parte compartida), ~1,2 GB en Daphne y ~140 MB en Node. Una instancia mínima (2 procesos + Daphne + Node) ronda 2 GB. Para clientes reales: un VPS de 4–8 GB por cliente |
| Esfuerzo | Meses | Meses | 1–2 semanas la primera vez, 1–2 días por cliente |

- **Recomendación:** instancia dedicada, como ya se decidió ("instancia propia solo como plan Enterprise").
- **Webhooks con una sola app:** cada app de Meta, TikTok o LinkedIn tiene una URL de webhook por tipo de objeto. `<base>` reenvía a la instancia los eventos de sus activos (tabla activo → instancia, reenvío firmado con HMAC), o la instancia usa una app propia y vuelve la `CredencialIntegracion` de fase_empresa §2.3. WhatsApp Cloud permite sobrescribir la URL por WABA o por número (verificar en la documentación de Meta antes de usarlo).
- **Datos:** exportación por empresa (raíces de fase_empresa §2.4 + hijas heredadas), archivos de `/media/`, colecciones de Weaviate `agente_<id>`, carpetas de sesión Baileys en `/home/fastchat/fastchatnj/sessions/`.
- **Riesgo y reversión:** alto y por cliente; es de un solo sentido (volver a la plataforma compartida exige reimportar).

## 4. Lo que no puede depender del subdominio

Una sola app de la plataforma por red ⇒ las URLs registradas en Meta, TikTok, LinkedIn y Google son
exactas y sin comodines (Meta, con modo estricto, exige el `redirect_uri` idéntico) ⇒ viven en el dominio
principal, se arman con `url_plataforma()` y nunca con el host de la petición. La empresa sale de:
- **OAuth:** el `state`, guardado en el servidor.
- **Webhooks:** el id del activo → canal → `sesion.empresa` (fase_empresa §3): `phone_number_id`/`waba_id` en `whatsapp/meta_webhook_view.py:228-238`, `ig_user_id`/`page_id` por cada entry en `whatsapp/meta_social_webhook_view.py:165-187`, `business_id`/`open_id` en `tiktok/webhook_view.py:71-91`. LinkedIn (organización) y Google (cuenta o ubicación) siguen la misma regla cuando se integren; hoy no tienen código. El id externo es único en toda la plataforma (fase_empresa §2.3).

**OAuth con `state` en el servidor.** Hoy `meta_oauth_start` guarda `state` y usuario en la sesión
(`whatsapp/meta_oauth_view.py:98-100`) y el callback los compara (`:145-150`). Con subdominios el callback
llega a `<base>`, que tiene otra sesión, y el `state` no aparecería. Nuevo flujo: el inicio corre en el
subdominio y guarda en Redis `oauth:<state>` = {usuario, empresa, origen, proveedor} por 10 minutos; el
callback, en `<base>`, lo consume una sola vez, crea el canal en esa empresa y redirige el popup a
`https://<origen>/whatsapp/meta/oauth/fin/?r=<id>`, con `origen` leído de Redis y nunca de la URL. Esa
página, del mismo origen que la ventana que abrió el popup, hace el `postMessage` a
`window.location.origin` como hoy (`:76`), así `static/stylenew/sesiones.js` no cambia.

| Archivo:línea | Qué arma hoy con el host | Debe usar |
| --- | --- | --- |
| `whatsapp/meta_oauth_view.py:102`, `:158` | `redirect_uri` de Meta | `url_plataforma` |
| `whatsapp/meta_diagnostico_view.py:659` | `callback_url` de la app de plataforma; lo ejecuta cualquier dueño de sesión Meta (`:623-643`) | solo superusuario, `url_plataforma` y verify token de plataforma |
| `whatsapp/view_sesiones.py:115` | URL de webhook que Node guarda por sesión | `url_plataforma` (como `cron_jobs/reconectar_sesiones.py:52`) |
| `whatsapp/meta_diagnostico_view.py:420`, `whatsapp/meta_webhook_view.py:207`, `whatsapp/meta_social_webhook_view.py:92`, `facebook/view_cuentas.py:48`, `instagram/view_cuentas.py:48`, `tiktok/view_cuentas.py:49` | URL de webhook que se muestra para copiar | `url_plataforma` (como ya hace `whatsapp/view_sesiones.py:1463`) |
| `autenticacion/recuperar_clave.py:85` | enlace de recuperación de clave | `url_plataforma`: la cuenta es global y así no se envenena con un `Host` falso |
| `crm/chat_widget.py:217` | endpoint del widget embebido | `url_plataforma`: el código pegado en sitios de terceros no debe cambiar si la empresa cambia de nombre |
| `voz/views.py:40`, `voz/consumers.py:34` | host del stream de Twilio | `VOZ_PUBLIC_HOST` fijo |
| `core/funciones.py:567` → `public/view_registro.py:56` | enlace del correo de registro | `url_plataforma` o `url_empresa` |

Ya correctos: `/r/<codigo>/` con `URL_GENERAL` (`whatsapp/funciones_comentarios.py:251`) y la firma de
Twilio, que debe calcularse sobre la URL recibida (`voz/views.py:48`).

**Pasarela Node.** Django → Node usa `settings.WHATSAPP_API_URL` (`whatsapp/services.py:27`), sin host.
Node → Django: la URL de webhook viaja en `create_session` (`whatsapp/services.py:68-102`), Node la
persiste por sesión (`/home/fastchat/fastchatnj/src/models/sessionModel.js:15`) y la copia en cada evento
pendiente del outbox (`/home/fastchat/fastchatnj/src/services/webhookOutbox.js:94`). Con un subdominio
ahí, un cambio de nombre o una reversión dejaría eventos apuntando a un host viejo, y la redirección
convertiría el POST en GET: el evento se pierde. Siempre `url_plataforma`, autenticada con `x-api-key`
(`whatsapp/auth_node.py`); la empresa sale de `session_id → sesion.empresa`.

**Crons.** Corren sin request ni host (`cron_jobs/`): nunca deciden la empresa con
`get_current_request()`, recorren empresas (fase_empresa 2c) y arman enlaces con `url_empresa(empresa,
ruta)`. Los webhooks que registran usan `URL_GENERAL` (`cron_jobs/reconectar_sesiones.py:52`, correcto).

**APIs y páginas públicas.** `/whatsapp/api/v1/` (clave de plataforma, `whatsapp/api_rest.py:51-52`),
`/api/ia/consultar/` (`webservice_token`), `/api/enviar-mensaje/`, el widget (`fastchatdj/urls.py:159-161`)
y `/r/` quedan en `<base>`; la empresa sale de la credencial o del activo, nunca del host.

## 5. Seguridad

### 5.1 Que un usuario de A no entre por el subdominio de B
- La empresa sale del host y se contrasta con `Membresia` en cada petición, no solo al iniciar sesión.
- La sesión queda ligada a una empresa: `session['empresa_id']` se fija en el login o el traspaso y debe coincidir con la del host; si no, `flush()`.
- django-scopes se activa con la empresa del host; nunca con un parámetro, un encabezado o la sesión.
- Las ramas de superusuario de los helpers devuelven todo el sistema (`whatsapp/permisos_sesion.py:20-21`, `:123-124`, `:131-132`, `:139-140`, `:154-155`, `:180-181`): en un subdominio se limitan a `request.empresa`. El superusuario entra a una empresa ajena solo por suplantación auditada.
- Un id de otra empresa responde igual que uno inexistente (patrón de `sesion_propia`, `whatsapp/permisos_sesion.py:163-185`).
- WebSockets: `Origin` == `Host` y empresa del objeto == empresa del host. Push: solo a suscripciones de esa empresa.

### 5.2 Fijación de sesión y alcance de cookies
- `com.ec` es sufijo público, así que el "sitio" es `broktech.com.ec`: todos los `*.broktech.com.ec`, incluidas otras webs de Broktech, son mismo sitio. `SameSite` no separa empresas y cualquiera de esos hosts puede plantar cookies con `Domain=.broktech.com.ec`.
- `__Host-sessionid`: el navegador rechaza esa cookie si trae `Domain` o si la pone otro host. Un subdominio con XSS no puede fijar la sesión de otro.
- Nunca `SESSION_COOKIE_DOMAIN` ni `CSRF_COOKIE_DOMAIN` (con `CSRF_COOKIE_DOMAIN`, el chequeo de `Referer` acepta cualquier subdominio).
- Nunca `https://*.<base>` en `CSRF_TRUSTED_ORIGINS`: el chequeo de `Origin` es lo que impide que una página de A haga POST al host de B con la cookie de B, que viaja porque es el mismo sitio.
- Por la misma razón, las vistas con sesión marcadas `@csrf_exempt` (`whatsapp/sync_contacts.py:14-15`, `whatsapp/update_profile_view.py:10-11`) deben volver a exigir CSRF antes de la Etapa 2: entre subdominios, y ya hoy desde cualquier `*.broktech.com.ec`, `SameSite` no las protege.
- Token de traspaso: aleatorio, un solo uso con borrado atómico, 60 s, ligado a la empresa destino, fuera de los logs; `login()` rota la clave de sesión.
- Sin CORS con credenciales para subdominios (el widget usa CORS sin credenciales, `docs/SEGURIDAD.md` §4). El contenido creado por clientes (landings, HTML) nunca se sirve bajo el dominio de la app.
- `/media/` lo sirve nginx en cualquier host (`/etc/nginx/sites-enabled/fastchatdj.conf:75-78`) y `Empresa.logo` acepta SVG (`seguridad/models.py:466`): un SVG subido por A abierto como `https://b.<base>/media/...` ejecuta script en el origen de B. En la Etapa 2: `/media/` solo en `<base>` o en un host de archivos sin cookies, con `X-Content-Type-Options: nosniff` y `Content-Security-Policy: sandbox`, o dejar de aceptar SVG.
- `ALLOWED_HOSTS` acotado. `docs/SEGURIDAD.md` §2.3 reporta `["*"]` en staging; si producción sigue así, el enlace de recuperación (`autenticacion/recuperar_clave.py:85`) ya hoy se puede envenenar con un `Host` falso.

### 5.3 Pruebas mínimas de aislamiento
Hoy solo hay pruebas en `whatsapp/tests.py` (10) y `crm/tests.py` (22), ninguna de aislamiento. Archivo
nuevo `seguridad/tests_aislamiento.py` con empresas A y B, `ua` en A, `ub` en B y `um` en ambas. Las corre
el desarrollador; ninguna etapa se activa con una prueba fallando.

| Antes de | Pruebas |
| --- | --- |
| Etapa 1 | `ua` no ve sesiones, contactos, conversaciones ni pipelines de B (listado y por id → 404). `sesion_propia` con id de B → None. `ModeloBase.save` asigna la empresa activa. Un webhook Meta con `phone_number_id` de B crea el mensaje en B sin sesión web. `/e/<slug-B>/` con `ua` → el mismo 404 que un slug inexistente; `/e/<slug>/https://otro.com` no sale del sitio. POST con `X-Empresa-Id` distinto al de la sesión → 409. |
| Etapa 2 | `ua` en `b.<base>` → 403 sin datos; anónimo en `b.<base>/panel/` → login. Sesión iniciada en `a.<base>` usada en `b.<base>` → `flush` (el cliente de pruebas manda la cookie a cualquier host: prueba la liga sesión-empresa). POST a `b.<base>` con `HTTP_ORIGIN=https://a.<base>` → 403 CSRF. Token de traspaso reutilizado, vencido, de otra empresa o sin membresía → rechazado. `WebsocketCommunicator` a `ws/chat/<conv de B>/` con Host de B y usuario de A → cerrado; Origin distinto del Host → cerrado. Rutas de plataforma en `a.<base>` → 404; en `<base>` → funcionan. `url_plataforma` devuelve `<base>` aunque la petición venga de un subdominio (callback OAuth, webhook de Node). Slug viejo: GET → 301, POST → 404; reservado o `xn--` → rechazado. Un push de A no llega a una suscripción de `b.<base>`. Settings: `SESSION_COOKIE_DOMAIN is None`, nombre con `__Host-`, sin comodín en `CSRF_TRUSTED_ORIGINS`. |
| Etapa 3 | Host no verificado → 400. Dominio sin TXT tras la gracia → no se sirve. El token de una empresa no verifica el dominio de otra. |
| Etapa 4 | Exportación de A: conteo por modelo igual al de origen y ninguna fila de B. |

## 6. Decisiones abiertas y supuestos

Decisiones para el dueño (las tres primeras definen la Etapa 2):
1. **Dominio base:** `*.mensajeria.broktech.com.ec` (sin comprar nada; direcciones largas; comparte sitio y cookies con todo `broktech.com.ec`) o un dominio propio del producto (corto, separa cookies y reputación, necesario para vender MensajerIA con su marca). Recomendación: dominio propio si se piensa en reventa o marca blanca.
2. **DNS:** quién lo administra y si tiene API. Sin API no hay certificado comodín automático.
3. **Sesión:** una por dirección con traspaso (recomendado) o una cookie común a todos los subdominios (un solo login, más superficie de ataque y cierre de sesión global).
4. Cambio de subdominio: ¿se permite, cada cuánto, cuánto dura la redirección? Propuesta: uno cada 30 días, 12 meses de redirección, el nombre viejo nunca se reasigna.
5. Superusuario en subdominios: solo suplantación auditada (cierra la pregunta 2 de fase_empresa §6).
6. Revisión manual de slugs con marcas conocidas o palabras ofensivas.
7. Dominio propio (Etapa 3) e instancia dedicada (Etapa 4) como planes de pago.
8. Confirmar que fase_empresa §2.3 se reduce a la app de plataforma y actualizar ese documento.

Supuestos (no verificados):
- `settings.URL_GENERAL` es `https://mensajeria.broktech.com.ec` (se usa en `cron_jobs/reconectar_sesiones.py:52`; no se leyó `settings.py`).
- Se desconocen los valores actuales de `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SESSION_COOKIE_*`, `SECURE_PROXY_SSL_HEADER` y `USE_X_FORWARDED_HOST`; lo recomendado en §3 no depende de ellos.
- El sitio vivo es `/etc/nginx/sites-enabled/fastchatdj.conf`, no la copia del repo.
- HTTP lo atiende gunicorn (`/run/sockets/fastchatdj.sock`) y WebSocket Daphne (`/run/sockets/daphne.sock`): la resolución por host se escribe una vez y la usan el middleware WSGI y el de Channels.
- fase_empresa 2a–2d se implementa antes de la Etapa 2.
- Recursos medidos hoy: 4 vCPU, 15 GiB de RAM (7,3 disponibles), 129 GB libres en disco.
- Las estimaciones son gruesas, para una persona que conoce el código.

## 7. Lista de verificación por etapa

Reglas comunes: campos, modelos y dependencias nuevas con aprobación previa; `pycheck` en cada `.py`
tocado; el desarrollador corre `manage.py check` y `seguridad/tests_aislamiento.py`; ningún agente reinicia
servicios ni toca nginx, DNS o certbot (lo hace el dueño o el operador); regla doc-sync de `CLAUDE.md`
(`.ai/docs/fase_empresa.md`, `docs/SEGURIDAD.md` y el README del módulo tocado).

**Antes de cualquier etapa**
- [ ] `seguridad/api_mensajeria.py`: autenticar `/api/enviar-mensaje/` con una credencial de la empresa dueña de la sesión.
- [ ] `whatsapp/meta_diagnostico_view.py:623-686`: solo superusuario, `url_plataforma`, verify token de plataforma.
- [ ] `whatsapp/sync_contacts.py:15` y `whatsapp/update_profile_view.py:11`: quitar `@csrf_exempt` y enviar el token desde su JS.

**Etapa 1**
- [ ] `seguridad/models.py:463`: `Empresa.slug` con validador; modelo `EmpresaSlugHistorico`.
- [ ] `core/direcciones.py` (nuevo): `url_plataforma`, `url_empresa`, `validar_slug`, `SLUGS_RESERVADOS`.
- [ ] `seguridad/management/commands/poblar_empresas.py` (de fase_empresa §4): opción `--slugs`.
- [ ] `fastchatdj/urls.py` + `seguridad/view_entrar_empresa.py` (nuevo): `/e/<slug>/<resto>`.
- [ ] `core/custom_middleware.py`: guardia `X-Empresa-Id`; `templates/base.html:968-971` y `templates/base_chat.html:244-246`: encabezado y `<meta>` de empresa.
- [ ] `url_plataforma` en los 15 usos de §4: `whatsapp/meta_oauth_view.py`, `whatsapp/meta_diagnostico_view.py`, `whatsapp/view_sesiones.py`, `whatsapp/meta_webhook_view.py`, `whatsapp/meta_social_webhook_view.py`, `facebook/view_cuentas.py`, `instagram/view_cuentas.py`, `tiktok/view_cuentas.py`, `autenticacion/recuperar_clave.py`, `crm/chat_widget.py`, `voz/views.py`, `voz/consumers.py`, `public/view_registro.py`.
- [ ] `url_empresa` en `crm/helpers_asignacion.py:56-61`, `crm/helpers_correo_flujo.py:65-71`, `agenda/notificaciones.py:13-14`, `core/notificacion_config.py:25`.
- [ ] `whatsapp/meta_oauth_view.py:98-150`: `state` en `whatsapp/estado_compartido.py`.
- [ ] `public/view_login.py:40-41,46-47` y `autenticacion/view_login.py:29-30`: quitar `empresa_selected`, validar `next`.
- [ ] `public/view_registro.py`: slug sugerido y editable.
- [ ] `seguridad/tests_aislamiento.py` (nuevo): pruebas "Etapa 1" de §5.3.

**Etapa 2**
- [ ] Operador: DNS comodín; certificado `<base>` + `*.<base>` por DNS-01; `/etc/nginx/sites-enabled/fastchatdj.conf` líneas 4, 7, 12, 43, 56, 64 y `location /media/` (§5.2); `default_server` 443 con `ssl_reject_handshake on`; quitar `/etc/nginx/sites-enabled/fastchatdj.conf.old` y sincronizar `fastchatdj.conf` del repo; `nginx -t` antes de recargar.
- [ ] Desarrollador: settings de la tabla de la Etapa 2.
- [ ] `core/custom_middleware.py`: resolución por host, `RUTAS_SOLO_PLATAFORMA`, sesión ligada a la empresa, scopes, lista piloto en `ParametroSistema`.
- [ ] `seguridad/view_sso.py` (nuevo) y rutas `/sso/ir/<slug>/` y `/sso/aceptar/` en `fastchatdj/urls.py`.
- [ ] `public/view_login.py` y `autenticacion/view_login.py`: login por host con membresía; lista de empresas en `<base>`.
- [ ] `seguridad/cambiar_sesion_view.py`: suplantación por traspaso; validar `path` (`:52`).
- [ ] `core/ws_empresa.py` (nuevo) en `fastchatdj/asgi.py:16-26`; chequeo de empresa en `whatsapp/consumers.py:37-47,164-171,222-229` y `voz/consumers.py:185-216`.
- [ ] `whatsapp/meta_oauth_view.py`: callback que consume el `state` y página `oauth/fin/` en el origen de la empresa (ruta junto a `whatsapp/urls.py:155-156`).
- [ ] `pwa/views.py:77-98` (manifest por empresa), `fastchatdj/urls.py:41-43` (favicon por vista), `pwa/notificaciones.py:7,83-100` (íconos y envío por empresa), `pwa/templates/pwa/push_optin.html:78-90` + modelo `SuscripcionPushEmpresa`.
- [ ] Pantalla de cambio de dirección + `EmpresaSlugHistorico`; `public/view_registro.py` con elección de subdominio, disponibilidad con `rate_limit` y traspaso.
- [ ] `VOZ_PUBLIC_HOST` fijo; revisar PDFs desde un subdominio (`core/funcionesweasyprint.py:28` toma `base_url` del host).
- [ ] Pruebas "Etapa 2" de §5.3; piloto de 2 semanas con una empresa, revisando en los logs los 403 por membresía.

**Etapa 3**
- [ ] `seguridad/models.py`: `DominioEmpresa`; `seguridad/management/commands/verificar_dominios.py` (nuevo, cron, `dnspython`).
- [ ] Job de root fuera del proceso web (p. ej. `/usr/local/sbin/fastchat-dominios` + timer de systemd): certbot webroot, plantilla en `/etc/nginx/conf.d/fastchat-clientes/`, `nginx -t`, recarga, reversión.
- [ ] `core/custom_middleware.py` y `core/direcciones.py`: hosts verificados, 400 al resto, `url_empresa` con dominio propio; pantalla Configuración → Dominio.
- [ ] Pruebas "Etapa 3" de §5.3.

**Etapa 4 (instancia dedicada)**
- [ ] `seguridad/management/commands/exportar_empresa.py` (nuevo): filas, `/media/`, Weaviate `agente_<id>`, `/home/fastchat/fastchatnj/sessions/`.
- [ ] Receta por instancia a partir de `fastchatdj.service`, `fastchatdjdaphne.service`, `/home/fastchat/fastchatnj/fastchatnj.service`, `actualizar.sh` y `reiniciar_servicios.sh`.
- [ ] Reenvío firmado de webhooks desde `whatsapp/meta_webhook_view.py`, `whatsapp/meta_social_webhook_view.py` y `tiktok/webhook_view.py`, con tabla activo → instancia.
- [ ] Respaldo y monitoreo por instancia; prueba "Etapa 4" de §5.3.
