# Seguridad — Sistema de IA / RAG de FastChat DJ

> Documento de seguridad del sistema: **medidas ya tomadas / recomendadas** y **riesgos pendientes** con su mitigación.
> Se entrega con honestidad: incluye los riesgos abiertos detectados en el servidor de staging para que el cliente pueda cerrarlos antes de producción.
> Ningún secreto real aparece aquí; se usan **placeholders**.

---

## 1. Medidas de seguridad tomadas / recomendadas

### 1.1. Weaviate solo en localhost con API key

- El contenedor de Weaviate publica sus puertos **únicamente en `127.0.0.1`** (`127.0.0.1:8080` REST y `127.0.0.1:50051` gRPC). **No** queda expuesto a internet ni a la red pública.
- **Autenticación por API key** habilitada (`AUTHENTICATION_APIKEY_ENABLED=true`) y **acceso anónimo deshabilitado** (`AUTHENTICATION_ANONYMOUS_ACCESS_ENABLED=false`). Solo el usuario admin `fastchatdj@local` con la API key puede operar.
- La app se conecta con la key vía `weaviate.connect_to_local(...)` (`agents_ai/weaviate_rag.py`).
- **Recomendación:** rotar `WEAVIATE_API_KEY` periódicamente y mantener el binding en `127.0.0.1` (nunca `0.0.0.0`). No abrir 8080/50051 en el firewall.

### 1.2. Embeddings externos (sin exponer infraestructura)

- Los embeddings del RAG se generan con **Google Gemini** (`models/gemini-embedding-001`) a través de la API oficial. No se corren modelos de embeddings locales, evitando superficie de ataque y consumo de recursos.
- Weaviate usa **vectores externos** (`vectorizer=none`): no hay módulos de vectorización dentro de Weaviate que puedan requerir salidas de red adicionales.

### 1.3. Credenciales en variables de entorno, no en código

- Los secretos de infraestructura del cotizador y del RAG viven en **`/etc/fastchatdj.env`** (`EnvironmentFile` del servicio systemd): `WEAVIATE_API_KEY`, `WEAVIATE_HOST/PORT`, `VIDANUEVA_USER/PASS`. No están hardcodeados en el código.
- La configuración de la app (Postgres, SECRET_KEY, email, etc.) vive en **`credenciales.json`** (fuera de git; `credenciales_template.json` documenta las claves sin valores).
- Las **API Keys de los LLM** (Gemini/OpenAI/Claude/Ollama) se guardan en base de datos por perfil (`ApiKeyIA`) y se administran desde el panel — no en código ni en el repositorio.
- **Recomendación:** `chmod 600` y dueño restringido para `/etc/fastchatdj.env` y `credenciales.json`; nunca commitear estos archivos ni imprimir sus valores en logs.

### 1.4. Soft-delete (borrado lógico)

- Todos los modelos heredan de `ModeloBase` y usan borrado lógico (`status=False`), nunca `.delete()` físico. Esto evita pérdida accidental de datos y deja rastro de auditoría.
- El indexador del RAG (`indexador_conocimiento.reindexar_agente`) además **limpia los vectores huérfanos** de las fuentes marcadas como borradas (`status=False`), para que un documento "eliminado" en el panel no siga siendo recuperable por el chat.

### 1.5. Validación de archivos subidos

- La acción `subir_documento` (pestaña Conocimiento) valida:
  - **Extensión**: solo `pdf`, `csv`, `xlsx`, `xls`, `json`, `txt`, `docx`. Cualquier otra se rechaza.
  - **Tamaño**: máximo **20 MB**.
- **Recomendación:** el proyecto exige además `FileExtensionValidator` + validador de tamaño de `core/validadores.py` en todo `FileField`; mantener esa política en cualquier nuevo campo de archivo.

### 1.6. CSRF en las acciones del panel

- Las acciones administrativas del panel (subir documento, reindexar, listar modelos, guardar modelo, procesar agente) pasan por el flujo autenticado de Django con **protección CSRF** activa. Son operaciones que requieren sesión de administrador del perfil.
- **Nota:** los endpoints **públicos** del cotizador (`api_cotizar`, `api_cliente_cedula`) están marcados con `csrf_exempt` por diseño (formulario público sin sesión). Esto es aceptable porque solo **leen/consultan** (cotización y datos por cédula) y no realizan operaciones destructivas; aun así conviene protegerlos con rate-limiting (ver 2.7).

### 1.7. Aislamiento de conocimiento por tenant / agente

- El RAG es **multi-tenant con un tenant por agente** (`agente_<id>`). El conocimiento de un agente está **físicamente aislado** en su tenant de Weaviate; una consulta de un agente solo puede recuperar de su propio tenant (`buscar(agente_id, ...)`).
- Esto previene fuga de información entre empresas/agentes distintos en la misma instalación multi-tenant.
- **Recomendación:** al dar de baja un agente, borrar/vaciar su tenant para no dejar conocimiento residual.

---

## 2. Riesgos pendientes (detectados) y mitigación

> Estos riesgos provienen del servidor de staging (`2.24.107.52`). **Deben cerrarse antes de un despliegue de producción.** Se listan con honestidad y con su mitigación recomendada.

### 2.1. 🔴 Token de GitHub expuesto en la URL del remote git

- **Riesgo:** el remote git tiene un token (`ghp_...`) en texto plano dentro de la URL (`git remote -v` lo muestra). Cualquiera con acceso al repo/servidor puede leerlo y usarlo.
- **Severidad:** Alta.
- **Mitigación:**
  1. **Revocar el token inmediatamente** en GitHub (Settings → Developer settings → Personal access tokens).
  2. Reconfigurar el remote sin token: usar **deploy key SSH** o un *credential helper*.
     ```bash
     git remote set-url origin git@github.com:<org>/<repo>.git   # SSH
     # o credential helper:
     git config --global credential.helper store   # y usar un PAT de un solo uso, no en la URL
     ```
  3. Rotar cualquier otro secreto que haya podido quedar en el historial.

### 2.2. 🔴 Acceso SSH como root con contraseña

- **Riesgo:** SSH permite login como `root` con contraseña (sin clave pública). Vulnerable a fuerza bruta; ya se observaron *lockouts* de sshd por exceso de conexiones.
- **Severidad:** Alta.
- **Mitigación:**
  1. Crear un usuario sudo sin privilegios y usar **claves SSH** (deshabilitar password).
  2. En `/etc/ssh/sshd_config`: `PermitRootLogin no`, `PasswordAuthentication no`.
  3. Considerar `fail2ban` y cambiar el puerto por defecto.
  ```
  PermitRootLogin no
  PasswordAuthentication no
  PubkeyAuthentication yes
  ```

### 2.3. 🟠 `ALLOWED_HOSTS = ["*"]`

- **Riesgo:** Django acepta cualquier `Host` header → facilita ataques de *Host header injection* / cache poisoning.
- **Severidad:** Media.
- **Mitigación:** restringir a los hosts reales:
  ```python
  ALLOWED_HOSTS = ["<dominio_real>", "<ip_real>"]
  ```

### 2.4. 🔴 Sin HTTPS (tráfico en claro por HTTP :80)

- **Riesgo:** todo el tráfico (sesiones, credenciales, webhooks de WhatsApp, datos personales de cédula) viaja **sin cifrar**. Interceptable en la red.
- **Severidad:** Alta.
- **Mitigación:**
  1. Emitir certificado **Let's Encrypt** (`certbot --nginx`).
  2. Redirigir HTTP → HTTPS, activar HSTS.
  3. En Django (producción): `SECURE_SSL_REDIRECT=True`, `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, `SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')`.

### 2.5. 🟠 Daphne corre como root

- **Riesgo:** el proceso de la aplicación corre con privilegios de `root`; una vulnerabilidad en la app se convierte en compromiso total del servidor.
- **Severidad:** Media-Alta.
- **Mitigación:** ejecutar el servicio con un **usuario sin privilegios** (`User=<usuario_del_servicio>` en el unit systemd), dueño de `/home/fastchatdj` y de los archivos de config. Ver el unit de ejemplo en `GUIA_INSTALACION_NODO.md` (sección A.6).

### 2.6. 🟠 Permisos de `credenciales.json`

- **Riesgo:** `credenciales.json` con permisos `-rwxrwxr-x` (775) → legible por grupo/otros. Contiene `SECRET_KEY`, password de Postgres, credenciales de email.
- **Severidad:** Media-Alta.
- **Mitigación:**
  ```bash
  chmod 600 /home/fastchatdj/credenciales.json
  chown <usuario_del_servicio>:<usuario_del_servicio> /home/fastchatdj/credenciales.json
  ```
  Aplicar lo mismo a `/etc/fastchatdj.env`.

### 2.7. 🟡 Endpoints públicos del cotizador sin rate-limit

- **Riesgo:** `api_cotizar` y `api_cliente_cedula` (`csrf_exempt`, públicos) pueden ser abusados: la consulta por cédula devuelve **datos personales** (edad, sexo, nombres) y podría usarse para enumeración/scraping.
- **Severidad:** Media (privacidad).
- **Mitigación:**
  1. Aplicar **rate-limiting** por IP (nginx `limit_req` o middleware).
  2. Evaluar exigir un token/captcha en el cotizador público.
  3. Minimizar los datos devueltos por la API de cédula a lo estrictamente necesario para cotizar.

### 2.8. 🟡 XSS potencial en el template del cotizador

- **Riesgo:** el template del cotizador usa `innerHTML` con datos propios de BD (riesgo XSS bajo, porque el contenido es propio y no de usuario, pero presente).
- **Severidad:** Baja.
- **Mitigación:** sanitizar / usar `textContent` antes de exponer el cotizador a público general.

### 2.9. 🟡 Fragilidad del pool de keys Gemini (embeddings)

- **Riesgo:** el motor resuelve la key Gemini **activa más nueva** del perfil. Si se agregan keys inválidas más nuevas, el RAG puede quedarse sin embeddings (incidente real de esta fase: 7 de 9 keys estaban muertas y tumbaron el RAG del bot).
- **Severidad:** Media (disponibilidad, no confidencialidad).
- **Mitigación operativa inmediata:** mantener **una sola** key Gemini válida y activa por perfil; deshabilitar (no borrar) las inválidas.
- **Mitigación de código (pendiente):** implementar **failover** de key de embeddings en `agente_consultor` e `indexador_conocimiento` (probar keys hasta encontrar una que funcione).

### 2.10. 🔴 Contraseña inicial = número de documento (cuentas tomables)

- **Riesgo (verificado 2026-11-26):** el alta desde el panel (`autenticacion/view_usuario.py:77`), la carga masiva (`:302`) y el registro público (`public/view_registro.py:34`) ponen el documento como contraseña, sin cambio obligatorio (`Usuario.cambio_clave` nace en `False`). El username es predecible (`core/funciones.py:codnombre`: inicial del nombre + primer apellido) y el login público (`public/view_login.py`) acepta cualquier cuenta activa. Además, `/ajaxrequest/` entregaba la cédula de cualquier usuario a cualquier sesión (ver 2.11): con eso se podía entrar como cualquier cuenta que no hubiera cambiado su clave inicial.
- **Mitigación aplicada:**
  - El cambio de clave obligatorio ahora se aplica en el servidor (`core/custom_middleware.py`, `RequestMiddleware` → `_respuesta_cambio_clave_obligatorio`): GET → redirección a `/changepass/`; POST o AJAX → 403 JSON. Rutas libres: `/changepass/`, logout, estáticos y PWA. La sesión de soporte (suplantación, `user_anterior`) queda exenta. Antes solo existía un `window.location` en `templates/base.html:38`, que se salta sin JavaScript.
  - Las cuentas cuya contraseña sigue siendo su documento se marcan con `cambio_clave=True` (script de una sola vez; compara hashes sin reescribirlos y guarda los ids marcados).
- **Pendiente (decidir):** clave inicial aleatoria con cambio obligatorio en las tres altas; cerrar o rehacer el registro público en la fase Empresa.

### 2.11. 🔴 Enumeración de usuarios por `/ajaxrequest/`

- **Riesgo (verificado 2026-11-26):** `ConsultasAjax` solo exige sesión iniciada. `buscarusuarios` devolvía `documento + nombre` de todos los usuarios activos (`Usuario.__str__` incluye el documento), y `consultarusername` / `consultarcedula` devolvían el username o el documento del usuario cuyo `pk` se pasara.
- **Mitigación aplicada (`core/ajax.py`):** `buscarusuarios` solo para superusuario (ninguna pantalla lo usa); `consultarusername` y `consultarcedula` siguen respondiendo si el dato existe, pero solo devuelven `val` al superusuario o al propio usuario (`_puede_ver_dato_de`).

### 2.12. 🔴 Borrado de carpetas como root desde internet (webhook Baileys → Node)

- **Riesgo (verificado 2026-11-26):** `/whatsapp/webhook_handler/` es público (`csrf_exempt`, sin clave). Con un `sessionId` inexistente, Django llamaba `close_session(session_id)` y armaba `DELETE {WHATSAPP_API_URL}/session/{session_id}` sin codificar (`whatsapp/services.py`). Express decodifica `%2F` en `:sessionId` y el servicio Node (`fastchatnj`, corre como root) hacía `fs.rmSync(path.join(SESSION_DIR, sessionId), {recursive, force})`. Un `sessionId` como `..%2F..%2F..%2F..` borraba cualquier carpeta del servidor.
- **Mitigación aplicada y desplegada en Node** (`fastchatnj`, reiniciado 2026-11-26 14:05): `router.param('sessionId')` rechaza todo id fuera de `[A-Za-z0-9_-]{1,100}` con 400 (`src/routes/sessionRoutes.js`), y `whatsappService.js` valida el id y que la carpeta resuelta quede dentro de `sessions/` antes de crear o borrar (`dirDeSesion`). Verificado con un señuelo: el `DELETE /api/session/..%2F...` que envió Django recibió `400 Bad Request` y la carpeta señuelo quedó intacta.
- **Defensa en Django (desplegada 2026-11-26 14:23, verificada: un id inválido ya no genera ningún DELETE hacia Node):** el webhook solo pide cerrar ids con forma válida (`_SESSION_ID_SEGURO`) y `close_session` codifica el id con `quote(..., safe='')` y usa timeout.

### 2.13. 🔴 Webhook Baileys sin autenticación (eventos falsificados)

- **Riesgo (del estudio del gateway, 2026-11-26):** Node no envía cabecera de autenticación al webhook y Django no la exige. Quien conozca el UUID de una sesión puede enviar un `qr_code` falso (si el cliente lo escanea, el atacante vincula su cuenta de WhatsApp) o un `message` falso (el bot responde a números arbitrarios).
- **Estado: desplegada y verificada de punta a punta el 2026-11-26 15:16** (sin clave o con clave falsa → 401; el aviso real de Node llega autenticado).
- **Mitigación:** Node envía `x-api-key: <SECRET_KEY>` en cada POST de webhook y Django la exige con `whatsapp/auth_node.py::exigir_clave_node`: compara contra `settings.NODE_SECRET_KEY` con `hmac.compare_digest`, falla cerrada si la clave no está configurada y responde 401 `{"error": "unauthorized"}` dejando en el log solo la IP del cliente (ni cuerpo ni clave). Se aplica al inicio de `webhook_baileys_view.webhook_handler` (antes de leer el cuerpo), en `webhook_batch_view.webhook_handler_batch` (cada evento del lote se reenvía con el META del pedido ya validado) y en `heartbeat_view.heartbeat_receiver`.
- **Sigue pendiente:** escuchar Node solo en 127.0.0.1, correrlo con un usuario sin privilegios y dejar `sessions/` y `.env` en 700/600; evaluar HMAC del cuerpo por nodo en lugar de clave compartida.

### 2.14. 🔴 Acceso cruzado entre tenants en vistas por sesión y robo de cuenta al reconectar

- **Riesgo (verificado, 2026-11-26):** (1) vistas Meta por sesión resolvían `SesionWhatsApp.objects.filter(id=sesion_id, proveedor='meta')` solo con `@login_required`: cualquier usuario autenticado podía registrar/verificar el número de otro tenant, enviar mensajes de prueba desde él, leer su diagnóstico y su log de webhooks o reconfigurarlo. Lo mismo en horarios de atención, sincronizar contactos, actualizar perfil y quitar usuarios de una sesión. (2) Al reconectar Instagram/Facebook/TikTok, una sesión borrada (soft-delete) con el mismo id externo se reactivaba con `usuario=request.user`: los contactos y conversaciones del dueño anterior pasaban a quien reconectaba.
- **Mitigación aplicada en el código (desplegada y verificada el 2026-11-26 ~16:00):** helper único `whatsapp/permisos_sesion.py::sesion_propia(request, sesion_id, proveedor=None, obligatoria=False)` (superusuario → cualquier sesión; si no, solo `usuario=request.user`, la regla del tablero). Devuelve None (o `DoesNotExist` con `obligatoria`), así cada vista responde igual que con un id inexistente. Aplicado en `meta_manual_view.py` (registrar, pedir código, verificar código, mensaje de prueba), `meta_diagnostico_view.py` (validar, diagnóstico, cambiar nombre, corregir WABA, suscribir WABA, configurar webhook), `meta_webhook_log_view.py` (log, poll, detalle), `view_horarios.py` (8 acciones POST), `sync_contacts.py`, `update_profile_view.py` y `view_sesiones._accion_eliminar_usuario`. En `instagram/`, `facebook/` y `tiktok/` `funciones_cuentas.guardar_cuenta` solo reactiva la sesión borrada si era del mismo usuario (o es superusuario); si no, la rechaza con "Esta cuenta estuvo conectada antes por otro usuario. Pide al administrador de la plataforma que la libere." y lo deja en el log de auditoría (`log()`).
- **Revisado sin cambios:** `view_sesiones` (acciones con `usuario=request.user`), `view_cuentas` de instagram/facebook/tiktok (superusuario o dueño), `consumers.py` (`_puede_ver_sesion`), `api_rest.py` (clave de plataforma `NODE_SECRET_KEY`: alcance global por diseño), comando `sync_whatsapp_sessions` (CLI).

### 2.15. 🔴 Webhooks de redes y voz: XSS, reprocesado de eventos sin firma y sockets sin login

- **Riesgo (auditoría 2026-11-26, explotable sin login):** (1) XSS almacenado: el primer `X-Forwarded-For` se guardaba como `ip` en `MetaWebhookHit` y el visor lo pintaba con `innerHTML`. (2) XSS reflejado en el popup OAuth de Meta (`json.dumps` dentro de `<script>`, `error` reflejado) y `postMessage` a `'*'`. (3) `reprocesar_eventos_meta` reprocesaba por defecto eventos rechazados por firma HMAC inválida. (4) La portada pública de `/whatsapp/meta_webhook/` mostraba métricas, si hay App Secret y los últimos eventos con error; el poll de hits solo pedía login. (5) `/voz/demo/` listaba agentes y empresas sin login y `ws/voz/web/` aceptaba sockets anónimos con cualquier `agente_id` (gasto de la API key de otro tenant); webhook y socket de Twilio sin validar firma. (6) `META_WEBHOOK_FAIL_CLOSED` por defecto abierto en Meta.
- **Mitigación aplicada en el código (desplegada y verificada el 2026-11-26 ~16:00):** (1) `meta_webhook_view.py` guarda solo una IP válida normalizada (`ipaddress`, '' si no); `webhook_hits.html` escapa todo lo que pinta (el visor de log de webhooks, el de monitoreo y el de diagnóstico ya escapaban). (2) `meta_oauth_view._popup_html` escapa `<`, `>`, `&`, U+2028/2029, el `error` reflejado se limita a `[A-Za-z0-9_ .-]{0,60}` y el mensaje va a `window.location.origin`; `sesiones.js` descarta mensajes de otro origen. (3) El comando nunca reprocesa eventos con `firma_valida=False` o `firma_hmac_invalida`, ni con `--evento-id`. (4) Portada neutra para anónimos (detalles solo superusuario); el poll de hits lleva `@secure_module` como la página. (5) `/voz/demo/` exige login y lista solo agentes del `PerfilNegocioIA` del usuario (superusuario: todos); `ws/voz/web/` exige usuario autenticado y agente propio; webhook y socket Twilio validan `X-Twilio-Signature` si hay `TWILIO_AUTH_TOKEN` (si no, avisan una vez en el log). (6) `meta/webhook.py` usa default `True`.
- **Sigue abierto:** sin `TWILIO_AUTH_TOKEN` en settings el webhook y el socket de Twilio siguen sin autenticar; la firma del socket se calcula sobre `wss://<VOZ_PUBLIC_HOST o host>/ws/voz/twilio/` (verificar al configurar el token).
- **Prueba actualizada (2026-11-26):** `whatsapp.tests.FirmaHmacTest` esperaba el modo permisivo sin App Secret; ahora comprueba el rechazo por defecto y el modo permisivo solo con `META_WEBHOOK_FAIL_CLOSED=False`.

### 2.16. 🔴 Recuperación de clave y de usuario: bloqueo de cuentas ajenas y enumeración de cuentas

- **Riesgo (verificado en producción el 2026-11-26, explotable sin login):** (1) `/restorepass/` (`public/view_restaurar.py`, el "¿Olvidaste tu contraseña?" del login) recibía un `email`, ponía una clave aleatoria al dueño (`set_password` + `save`) y enviaba `email/recuperar.html`, que ya no muestra la clave (usa `{{ reset_url }}`, que aquí llegaba vacío): la cuenta quedaba bloqueada y cualquiera que supiera el correo podía bloquearla. La respuesta, además, cambiaba según existiera el correo. (2) `/restoreusername/` respondía "No existe usuarios asociados a este correo …" o "Usuario esta deshabilitado". (3) El login (`public/view_login.py`, también en `/autenticacion/login/`) distinguía "Usuario no existe" de "Credenciales Incorrectas" y, como consultaba antes si el usuario existía, solo calculaba el hash de la clave para usuarios reales: el tiempo de respuesta también lo delataba.
- **Primera entrega (en producción desde el 2026-11-26):** `/restorepass/` y `/restoreusername/` copiados a las 18:47 (servicio reiniciado y verificado por el coordinador); login, pruebas y esta sección, a las 18:56.
  - `/restorepass/` no cambia claves ni consulta el correo. GET → 302 a `/autenticacion/recuperar/` (enlace de un solo uso, `autenticacion/recuperar_clave.py`). POST (páginas viejas abiertas) → siempre `{"resp": false, "url": "/autenticacion/recuperar/", "error": <texto neutro con enlace al formulario nuevo>}`; el JS viejo lo muestra con SweetAlert, que interpreta el enlace. No reutiliza el envío del flujo seguro: ese flujo pide usuario y correo, y el formulario viejo solo manda el correo (buscar por correo sería volver a consultar si existe). Se eliminaron `generarclave` y el resto del código muerto.
  - `/restoreusername/` responde siempre `{"resp": true, "url": "/", "mensaje": "Si el correo está registrado, te enviamos tu usuario."}` con el mismo `messages.success`: exista o no el correo, esté inactiva la cuenta, falle algo (queda en el log) o se supere el límite. Solo envía el correo si hay una cuenta activa con ese correo. Límite: 5 intentos cada 15 min por IP y por correo, como el flujo seguro, pero contados con `whatsapp/estado_compartido.incr` (Redis, atómico entre procesos; si Redis falla vuelve a la caché del proceso) y con la IP de `get_client_ip` (último valor de `X-Forwarded-For`, el que agrega nginx; el primero lo puede inventar el cliente).
  - Login: un solo mensaje, "Usuario o clave incorrectos", para usuario inexistente, clave errónea, cuenta inactiva (ModelBackend ya la rechaza) y error interno. Sin la consulta previa de existencia, `authenticate` calcula el hash también para usuarios inexistentes. Sin cambios en `next`, redirecciones, bloqueo de inactivos ni cambio de clave obligatorio (middleware). "Este usuario a sido desvinculado del sistema" solo aparecería con la clave correcta y otro backend de autenticación: no revela cuentas.
  - Pruebas sin base de datos: `public/test_recuperacion_cuenta.py` (15 pruebas, comando en su encabezado). Contra las vistas anteriores, las 9 de restaurar y recordar dan error ya en el `setUp` (`AttributeError`: no tenían `reverse` ni `estado_compartido`) y las 5 del login fallan por los mensajes distintos.
- **Segunda entrega (`lote_seguridad_3.patch`), recomendaciones de la revisión de seguridad:**
  - `/restoreusername/`: `@require_http_methods(['GET', 'POST'])`, así HEAD, OPTIONS y los demás métodos reciben 405 (antes llegaban al final de la vista sin `return` y daban 500). Cuenta primero la IP y, si ya pasó el límite, no toca el contador del correo: una IP bloqueada no agota el cupo de cuentas ajenas. El contador del correo usa el SHA-256 del correo en minúsculas (no quedan correos en claro en Redis). Envía como máximo un correo por cuenta cada 15 min (`estado_compartido.add`, SET NX EX); la respuesta no cambia.
  - Flujo seguro (`autenticacion/recuperar_clave.py`): el límite (5 intentos cada 15 min por IP y por usuario) pasa a `estado_compartido.incr` (antes la caché por proceso: con N procesos el límite real era 5×N) con la IP de `get_client_ip` (antes el primer `X-Forwarded-For`, que el cliente falsifica para saltarse el límite). La IP se cuenta primero y el usuario va como SHA-256. El enlace del correo se arma con `BASE_URL_PRODUCCION` en vez de `request.build_absolute_uri`: con `ALLOWED_HOSTS = ["*"]` (2.3), un `Host` falso dejaba el enlace, con el token, apuntando al dominio del atacante.
  - Pruebas: `public/test_recuperacion_cuenta.py` pasa a 23 (405, IP contada primero, hash, un correo por cuenta y 5 del flujo seguro: enlace con la dirección base aunque llegue otro `Host`, IP real, hash del usuario, no cambia la clave, misma respuesta). Con el código actual de producción fallan las nuevas de `/restoreusername/` y del flujo seguro.
- **Verificado en la instancia de prueba (2026-11-26):** GET `/restorepass/` → 302 a `/autenticacion/recuperar/`; POST a `/restorepass/` y `/restoreusername/` con correos inventados → respuesta genérica; login con el usuario de prueba y clave errónea y con un usuario inexistente → la misma respuesta (0,28 s y 0,26 s).
- **Sigue abierto:** plantillas del flujo de acceso: el "¿Olvidaste tu contraseña?" de `templates/public/seguridad/sigin.html` y `login.html` debería ir directo a `/autenticacion/recuperar/`; `recover_pass.html` y `restaurar.html` ya no se muestran; `static/js/public/auth.js` no conoce "Usuario o clave incorrectos".

### 2.17. 🔴 Trazas IA: lectura de trazas y teléfonos de otros equipos

- **Riesgo (comprobado en el código el 2026-11-26, a partir de una revisión de seguridad independiente):** en `whatsapp/view_trazas.py`, `action=resumen_vivo` recorría todas las sesiones activas de la plataforma (`SesionWhatsApp.objects.filter(status=True, activo=True)`) y devolvía nombre, número, eventos, errores, tokens y costo de cada una. `action=ver_timeline` filtraba solo por `mensaje_id`, `conversacion_id` o `numero__icontains` (basta un fragmento del número) y devolvía hasta 500 trazas con `detalle` (payload o error) y teléfonos. Cualquier usuario con acceso a Trazas (en producción, `secure_module`: staff con el módulo en su grupo) veía datos de otros equipos. Además, un error en `ver_timeline` devolvía las últimas líneas del traceback.
- **Decisión (dueño, 2026-11-26):** las trazas son diagnóstico del perfil administrativo y no le sirven al cliente. Mientras ese perfil no esté publicado, el listado, el resumen en vivo y la línea de tiempo los ve solo el superusuario, o el dueño o supervisor de la sesión (incluidas sus sesiones pausadas); un asesor no.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** un solo alcance para las tres partes del archivo. `_sesiones_alcance(usuario)`: el superusuario, todas las sesiones; los demás, las de `permisos_sesion.sesiones_del_usuario` (dueño o miembro activo, incluidas las pausadas) donde `permisos_sesion.es_vista_completa` da dueño o supervisor. No se usó `sesiones_vista_completa` porque deja fuera las pausadas, ni se tocó `permisos_sesion.py`. `_filtro_alcance(usuario)`: trazas de esas sesiones más las del webservice de sus API keys; el superusuario, sin filtro. `resumen_vivo` recorre solo `_sesiones_alcance(...).filter(activo=True)`; `ver_timeline` aplica `_filtro_alcance` además del criterio (un id ajeno da un timeline vacío, igual que uno inexistente); el listado y su selector de sesiones usan el mismo alcance. Los errores de `resumen_vivo` y `ver_timeline` quedan en el log y la respuesta es un mensaje genérico. En `whatsapp/templates/whatsapp/trazas/listado.html:277`, `t.numero` pasa por `|escapejs` dentro del `onclick` (antes solo tenía escape HTML, que el navegador decodifica antes de ejecutar el JS).
- **Cambio en el listado:** antes mostraba las sesiones de las que el usuario es dueño (también al superusuario); ahora suma las que supervisa, y el superusuario ve todas.
- **Pruebas:** `whatsapp/test_view_trazas.py` (13, sin base de datos: consultas en memoria con las funciones reales de `permisos_sesion` y `SesionWhatsApp.rol_de_usuario`). Contra la vista y la plantilla de producción fallan 10: `resumen_vivo` incluye la sesión de otro equipo, `ver_timeline` devuelve sus trazas por conversación, mensaje, número y API key ajena, y el `onclick` deja pasar una comilla. Contra un alcance de equipo completo (dueño o cualquier miembro) fallan las 5 del asesor.
- **Sigue abierto:** al publicar el perfil administrativo, decidir si dueños y supervisores de un cliente deben seguir viendo trazas.

### 2.18. 🔴 API de envío sin autenticación (`/api/enviar-mensaje/`)

- **Riesgo (comprobado en el código el 2026-11-26, explotable sin login):** `seguridad/api_mensajeria.py::enviar_mensaje_view` solo tenía `csrf_exempt` y `rate_limit` (30/min por `REMOTE_ADDR`). Con `idSesion`, `numero` y `mensaje` hacía `SesionWhatsApp.objects.get(pk=idSesion, status=True)` y enviaba por Baileys o Meta: cualquiera en internet podía mandar WhatsApp desde el número de cualquier cliente a sus contactos, y las respuestas distintas ("Sesión no encontrada o inactiva.", "No existe un contacto activo con …") decían qué sesiones existen y qué números son contactos de cada una. En los logs de nginx disponibles (octubre y noviembre de 2026) no hay ninguna llamada a la ruta.
- **Decisión: deshabilitar con 410 en vez de reutilizar la clave de la API v1.** La API v1 (`/whatsapp/api/v1/`, `whatsapp/api_rest.py`) autentica con `X-API-Key` = `NODE_SECRET_KEY`, la clave de plataforma compartida con Node (§2.14): no tiene dueño, así que no permite comprobar que `idSesion` sea de quien llama.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** la vista responde siempre 410 `{"status": "error", "message": "Este endpoint ya no está disponible. Para enviar mensajes usa la API v1: POST /whatsapp/api/v1/mensajes/enviar/ con la cabecera X-API-Key.", "api_v1": "/whatsapp/api/v1/mensajes/enviar/"}`: con cualquier método, con o sin clave, sin leer el cuerpo ni consultar la base, así que no revela si una sesión o un contacto existen. Se quitó `rate_limit` (ya no hay trabajo que limitar y su contador por IP es compartido con otras rutas) y se mantiene `csrf_exempt` para que el cliente reciba el 410 y no un 403 de CSRF. La ruta sigue en `fastchatdj/urls.py`.
- **Clave global de la API v1:** `api_rest._autorizar` comparaba `X-API-Key` con `!=`; ahora usa `hmac.compare_digest` sin cambiar nada más (mismo 401 `{"error": "unauthorized"}`, siempre 401 si `NODE_SECRET_KEY` no está configurada, mismo límite de 120/min por clave).
- **Pruebas:** `seguridad/test_api_mensajeria.py` (6, sin base de datos ni red; comando en su encabezado): contra la vista de producción fallan 4, porque busca la sesión en la base y responde distinto según exista. `whatsapp/test_api_rest_seguridad.py` (10, ningún mensaje sale): token del webhook de conversación, archivos y clave global.
- **Verificado en la instancia de prueba (2026-11-26):** POST sin credenciales con `idSesion` 99999999 (JSON), formulario con una clave inventada y GET → 410 con el mensaje de arriba.
- **Webhook de conversación (`POST /whatsapp/api/v1/conversaciones/<id>/enviar/`, `api_rest.conversacion_enviar`), corregido en el mismo lote:** no pedía nada ("endpoint público intencionalmente") y el chat lo ofrecía con ejemplos `curl` sin clave, así que con ids secuenciales cualquiera enviaba texto y archivos a cualquier conversación. Ahora exige `?token=`: HMAC-SHA256 del id con `SECRET_KEY` y una sal propia (`salted_hmac`, 64 caracteres hex), comparado en tiempo constante. Sin token, con uno inválido o si no se puede calcular → 401 `{"success": false, "error": "unauthorized", ...}` antes de buscar la conversación (misma respuesta exista o no). El archivo se valida antes de enviar nada: hasta 20 MB y las extensiones de `EXTENSIONES_ARCHIVO_WEBHOOK` (imagen, video, audio y documentos; fuera `.html` y `.svg`, que se servirían desde `/media/` del mismo dominio). El token solo lo entrega la vista del chat (`view_conversaciones`, GET `action=webhook_conversacion`, con `puede_ver_conversacion`); el diálogo del chat (`abrirWebhookConv`, `listado.html`) lo pide al abrirse y muestra la URL y los ejemplos con el token. Las URL copiadas antes dejan de funcionar: hay que copiar la nueva desde el chat.
- **Lote cotizador:** el token también se acepta en la cabecera `X-Webhook-Token`. La acción `webhook_conversacion` solo responde al dueño, a un supervisor de la sesión o al superusuario (`api_rest.ruta_webhook_para` con `es_vista_completa`; los asesores no) y da la misma respuesta para un id inexistente o ajeno.
- **Sigue abierto:** (a) el token no se revoca por conversación: depende de `SECRET_KEY` y de la sal (cambiar `SAL_TOKEN_CONVERSACION` invalida todos), y viaja en la URL, así que queda en el log de acceso de nginx. (b) Corregido en el lote: la documentación interna (`templates/docs/index.html`) ya no anuncia `/api/enviar-mensaje/` como activa y remite a la API v1.

### 2.19. 🔴 Webhook de la app de Meta de la plataforma reescribible por cualquier dueño de sesión

- **Riesgo (comprobado en el código el 2026-11-26):** `whatsapp/meta_diagnostico_view.py::meta_configurar_webhook_action` (`POST /whatsapp/sesiones/<id>/configurar-webhook/`) solo exigía login y `sesion_propia`. Con eso, cualquier dueño de una sesión Meta hacía `POST /{app_id}/subscriptions` con el token de la app de la plataforma (`app_id|app_secret`), un `callback_url` armado con el encabezado Host de su petición (`request.build_absolute_uri`) y su propio `verify_token`. El webhook es de la app: por él llegan los mensajes de todos los clientes, y con un Host aceptado (con `ALLOWED_HOSTS = ["*"]`, §2.3, cualquiera) se podía desviar a otro servidor.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** la acción exige superusuario antes de buscar la sesión (403 `{"ok": false, "error": "Solo un superusuario puede configurar el webhook de la app de Meta: …"}`; el JS del diagnóstico muestra ese texto). `callback_url` sale de `_url_webhook_plataforma()`: `settings.URL_GENERAL` + `reverse('whatsapp_meta_webhook')`, hoy `https://mensajeria.broktech.com.ec/whatsapp/meta_webhook/`, la misma que muestra el tablero de sesiones (`view_sesiones.py`). Si `URL_GENERAL` falta, no es https o trae usuario, responde un error y no llama a Meta.
- **Revisadas sin cambios las demás acciones del archivo** (ninguna usa el token de la app; todas actúan sobre recursos de la sesión con el token de la sesión): validar conexión y diagnóstico (solo lectura), cambiar el nombre visible (`POST /{phone_number_id}`), corregir WABA (guarda `ConfigMeta.waba_id` y suscribe esa WABA) y suscribir WABA (`POST /{waba_id}/subscribed_apps`).
- **Pruebas:** `whatsapp/test_meta_diagnostico_webhook.py` (6, sin base de datos ni llamadas a Meta). Contra la vista de producción no pasan 4: el dueño no superusuario llega a Meta, `callback_url` lleva el Host de la petición y sin `URL_GENERAL` válida igual se llama a Meta.
- **Plantilla:** `diagnostico.html` ya no muestra el botón "Configurar webhook en Meta" a quien no es superusuario; en su lugar dice que lo configura la administración.
- **Sigue abierto:** el `webhook_url` que muestra la página del diagnóstico sigue saliendo del Host, pero solo lo ve quien hace la petición.

### 2.21. 🔴 Auditoría del 17-dic-2026: memoria del chat web, herramientas sin aceptación y horarios ajenos

- **Memoria del chat web y de la API pública:** `crm/api_ia._procesar_texto` usaba el `session_id` que manda quien llama como clave de la memoria (`MessageStore`), la misma que usan las conversaciones de WhatsApp con su id numérico. Con la `embed_key` pública de un widget, `session_id="1234"` leía y escribía la memoria de la conversación 1234 de otra empresa. Ahora la clave sale de `clave_de_memoria`: `web:<agente>:<id>` en el chat web y `api:<clave>:<id>` en la API. Las conversaciones del chat web que estaban abiertas empiezan con la memoria vacía una vez.
- **Herramientas de antes sin aceptación:** en `agents_ai/herramientas/builder.py` solo las acciones (`accion:`) se simulaban en «Probar» o quedaban como propuesta en «Sugerir»; las HTTP con POST y las funciones internas se ejecutaban siempre. Ahora pasan por `crm/acciones_asistente.frenar_herramienta_antigua`; las consultas con GET siguen corriendo.
- **Horarios ajenos:** `whatsapp/view_horarios.py` (`delete_horario`, `delete_excepcion`) borraba por id sin `sesion_propia`, con borrado físico y sin `log()`. Ahora solo en las cuentas propias, con `status=False` y `log()`.
- **Pruebas:** `crm/test_auditoria_criticos.py` (9).

### 2.20. 🔴 Conversiones de una empresa reportadas al píxel de otra (Meta CAPI)

- **Riesgo (comprobado en el código el 2026-11-26):** `meta/capi.py::_resolver_pixel` usaba el píxel elegido en la sesión y, si no había o estaba apagado, el primer `PixelMeta` activo de toda la plataforma. Los Lead (conversaciones CTWA, `whatsapp/procesar_mensaje.py`) y los Purchase (tarjeta movida a una etapa "ganado", `whatsapp/view_pipeline.py`) de toda empresa sin píxel propio se enviaban al píxel de otra, con el teléfono y el nombre hasheados de sus clientes, el `ctwa_clid` y el valor de la venta, usando el token de esa otra empresa. Además ignoraba los píxeles ligados con `PixelMeta.sesion`, el campo que ofrece el admin.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** solo se usa un píxel activo y no borrado que sea (1) el elegido en la sesión, (2) uno ligado a la sesión (`PixelMeta.sesion`) o (3) uno ligado a otra sesión del mismo dueño (`SesionWhatsApp.usuario`) o elegido en ella, salvo que el dueño sea superusuario (la cuenta de la plataforma puede tener sesiones de varias empresas). Si no hay, `enviar_evento` no crea `EventoCAPI` ni llama a Meta, devuelve `{'success': False, 'error': 'no_pixel_configurado'}` (lo mismo que antes cuando no existía ningún píxel) y deja en el log `CAPI <evento> conv=<id> sesion=<id>: sin píxel propio de la sesión ni de su dueño; no se reporta.` (WARNING).
- **Llamadores revisados:** marcar como ganado (`view_pipeline.py`, acción `mover_card`) sigue moviendo la tarjeta, guardando el historial y disparando la automatización `EVENTO_OPORTUNIDAD_GANADA`: `reportar_purchase` devuelve el dict sin marcar `capi_purchase_enviado`, y la llamada ya estaba dentro de `try/except`. El Lead de `procesar_mensaje.py` y `api_rest.capi_evento` reciben el mismo dict.
- **Pruebas:** `meta/test_capi_pixel.py` (11, sin base de datos ni llamadas a Meta; incluye una que valida contra el ORM real las rutas de las consultas sin ejecutarlas). Contra el código de producción fallan 9: reporta al píxel de otra empresa, comparte el de un superusuario entre sus sesiones e ignora el píxel ligado a la sesión.
- **Decisión del dueño:** el paso (3) toma la cuenta dueña como frontera, igual que el resto del sistema mientras no exista `Empresa` (`.ai/docs/fase_empresa.md`). Si una agencia maneja varias marcas desde una sola cuenta, una sesión sin píxel propio reportará al píxel de otra sesión de esa cuenta; para evitarlo, asignar el píxel en cada sesión o quitar el paso (3).

### 2.21. 🔴 Traza de consumo IA del cotizador abierta sin login

- **Riesgo (comprobado en el código el 2026-11-26, explotable sin login):** en `cotizador/views.py`, `traza_view` (`/cotizador/traza/`), `api_traza` (`/cotizador/api/traza/`: últimos consumos de IA de toda la plataforma con agente, modelo, vista previa del prompt, tokens y costo) y `api_traza_detalle` (`/cotizador/api/traza/<id>/`: mensaje del usuario, prompt ensamblado y respuesta del modelo de cualquier equipo) no tenían ningún decorador.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** las tres exigen sesión y superusuario (`_solo_superusuario` en el mismo archivo, antes de `secure_module`, que se mantiene por el bloqueo por perfil). Página: `login_required` (sin sesión → login) y quien no es superusuario → `/panel/` con aviso. APIs: JSON 401 sin sesión y 403 sin superusuario, sin redirecciones.
- **Revisadas las demás vistas de `cotizador/` (públicas a propósito, sin cambios):** `cotizador_view` (`/cotizador/`, la página pública), `documentacion_view` (página estática), `api_cotizar` y `api_cliente_cedula` (las usa la página pública; §2.7). Quedan para decisión del dueño: (1) `/cotizador/?agente_id=N` firma una clave del widget de chat para cualquier agente activo de cualquier equipo, sin restricción de dominio: cualquiera puede chatear con ese agente y gastar su API key, lo que anula la protección del embed key (§4). Estado: (1) corregido en el lote cotizador (opción A, sin esquema): `?agente_id=` solo se acepta si el agente es de la empresa del cotizador (con planes activos) y tiene activa una herramienta `cotizar*`; si es ajeno, no existe o no la tiene, se usa el agente por defecto y la página es la misma; una empresa sin planes no tiene agente; la clave se firma con origen = `URL_GENERAL`, así que copiada en otro sitio la rechazan el widget y la consulta por cédula. (2) `api_cliente_cedula`: corregido, ver el punto siguiente.
- **Pruebas:** `cotizador/test_traza_acceso.py` (sin base de datos; sin sesión, usuario normal y staff → rechazo; superusuario → 200).
- **Verificado en la instancia de prueba (2026-11-26), solo códigos de estado y sin cookies:** `/cotizador/traza/` → 302 al login, `/cotizador/api/traza/` → 401, `/cotizador/api/traza/1/` → 401.
- **Consulta por cédula (`/cotizador/api/cliente/<cedula>/`), corregida en el lote cotizador:** sin sesión ni límite devolvía nombres, apellidos, fecha de nacimiento, correo y teléfono de cualquier persona, consultados con las credenciales de la plataforma ante el proveedor. Ahora exige la clave firmada del widget que entrega la página (`X-Embed-Key`; si la clave trae orígenes, también Origin/Referer) → 403; solo acepta 10 o 13 dígitos; limita a 10 consultas cada 10 min por IP (`get_client_ip`) y 5 por hora por cédula (se guarda su huella SHA-256, no la cédula) con `estado_compartido.incr` en Redis → 429; devuelve solo `{"ok": true, "data": {"edad", "sexo"}}`. Cédula inexistente, proveedor caído y formato inválido dan la misma respuesta 404 genérica. El formulario ya no muestra el nombre que traía la consulta: el visitante lo escribe en el campo nuevo "Nombre (opcional)", que es el que llega al lead del chat. Pruebas: `cotizador/test_api_cliente_cedula.py`.

### 2.22. 🔴 Clientes del CRM visibles entre organizaciones

- **Riesgo (comprobado en el código el 2026-11-26; un usuario "Asesores" sin sesiones vio 83 clientes de otras organizaciones):** `crm/view_cliente.py` listaba `Cliente.objects.filter(status=True)` sin alcance y abría, editaba y borraba cualquier `pk`. Su formulario (`ClienteForm`) ofrecía como opciones de origen TODOS los contactos, conversaciones, sesiones y departamentos de la plataforma y aceptaba cualquiera. Además, la ficha de la conversación (`whatsapp/view_conversaciones.py::_clientes_de_conversacion`, también usada en finalizadas y pipeline) mostraba los orígenes de otros equipos, y la agenda (`agenda/view_citas.py`) cruzaba clientes de toda la plataforma por cédula (sin contactos en la página, leía todos).
- **Criterio del dueño:** el cliente pertenece a su fuente de origen; se acepta la misma persona repetida en dos empresas.
- **Mitigación aplicada en el código (copia de trabajo, pendiente de despliegue):** `crm/permisos_cliente.py`. `clientes_visibles(usuario)`: superusuario, todos; los demás, los clientes con algún origen (`sesion_origen` u `origenes__sesion` activo) en una sesión de su equipo (`permisos_sesion.sesiones_del_usuario`) o, sin sesión de origen, creados por alguien de su equipo que no sea superusuario (`usuario_creacion`; la cuenta de la plataforma es dueña de sesiones de varias empresas). Los orígenes van en subconsulta (sin OR con LEFT JOIN) y el equipo se calcula una vez por petición. Todas las acciones de la vista pasan por ese alcance: un id ajeno responde igual que uno inexistente (`ver` → 404; `change` y `delete` → el mismo error). El filtro de canales sale solo de lo visible. De un cliente con orígenes en varios equipos, cada equipo ve la ficha pero solo sus orígenes (`prefetch_origenes`) y el origen principal solo si es suyo (`ocultar_origen_ajeno`, en memoria). El formulario limita las opciones de origen al equipo y, si el origen guardado es de otro equipo, saca el campo (no se muestra y se conserva al guardar). Borrar un cliente que otro equipo también ve se rechaza con un mensaje que no nombra a la otra organización (el borrado lógico es global). La ficha de la conversación y la agenda usan el mismo alcance.
- **Registro con una cédula de otra organización (`crm/funciones_cliente.py::cliente_upsert`, chatbot y alta manual desde la conversación):** si la ficha existente no es de la organización de la sesión de la conversación (`permisos_cliente.ficha_de_la_sesion`: origen activo en esa sesión o en otra del mismo dueño no superusuario, o sin sesión y creada por su equipo), no se actualizan ni se devuelven sus datos. El origen de la conversación se guarda INACTIVO (`status=False`): no da acceso a la ficha y deja constancia para conciliar cuando haya fichas por empresa. La respuesta es la de un alta nueva (`cliente_creado=True`, "Cliente registrado correctamente.", el nombre que se escribió) y el alta manual ya no devuelve `cliente_id`. Efecto residual: ese equipo no ve la ficha en su CRM ni en la conversación, y sus datos no se guardan (solo quedan en la conversación).
- **Pruebas:** `crm/test_permisos_cliente.py` (13, sin base de datos: incluye un usuario con sesiones en dos organizaciones y los dos caminos de `cliente_upsert`). Contra las vistas de producción fallan 6; contra la versión anterior de este parche fallan las 2 nuevas de seguridad.
- **Sigue abierto (requiere decisión de datos):** `Cliente.cedula` es `unique=True` global. En el alta del CRM, una cédula que ya existe en otra organización da "Cliente con este Cédula / Identificación ya existe.": revela que existe y bloquea el alta. Editar una ficha compartida cambia los datos para ambos equipos. Opciones: fichas por empresa (`UniqueConstraint(empresa, cedula)` cuando exista `Empresa`, `.ai/docs/fase_empresa.md`), que es lo que acepta el dueño, o ficha compartida con datos por equipo (más esquema y más riesgo de fuga).

### 2.23. 🔴 Búsqueda de usuarios sin login ni alcance (`/consultas/?action=buscarusuario`)

- **Riesgo (2026-11-26):** `core/consultas.py` (sin decoradores) devolvía a cualquiera, sin sesión, nombre, cédula y foto de cualquier usuario que coincidiera con `q`, también por un fragmento de cédula. Además, sin `action`, con una acción desconocida, con POST o ante un error en `buscarlocalidad` o `buscarusuario` la vista no devolvía respuesta (500), y el error general incluía el texto de la excepción.
- **Contención (publicada por el coordinador, `lote_consultas_urgente.patch`):** 401 para anónimos.
- **Mitigación aplicada en el código (`lote_consultas.patch`):** `core/funciones_api.py::filtro_persona_select`: el superusuario sigue viendo a cualquiera; los demás, solo a su equipo (`permisos_sesion.companeros_de_equipo`, que lo incluye a él), buscan solo por nombre y reciben el documento enmascarado (`•••` y los últimos 4 dígitos), que basta para distinguir homónimos en el selector de responsables (`agenda/.../grupo_form.html` y `seguridad/empresa/form.html`, vía `buscarUsuario` en `ajaxformmodal.html`, que lo muestra). Se corrigió el `idsexcluidas=[]` mutable, que se compartía entre peticiones. `core/consultas.py`: sin `action` o con una acción desconocida, 400 con JSON genérico; otro método, 405 con `Allow: GET`; los errores van al log y la respuesta ya no lleva el texto de la excepción; `buscarlocalidad` devuelve el error genérico en vez de caer en 500.
- **Revisado sin cambios:** `paises`, `provincias`, `cantones`, `parroquias` y `buscarlocalidad` siguen públicas (las usa el registro) y solo devuelven ids y nombres geográficos y el prefijo telefónico del país.
- **Pruebas:** `core/test_consultas.py` (6, sin base de datos). Con el código anterior (oficial más la contención) fallan 4.
- **Sigue abierto:** `core/funciones_api.py::traerApiPersona` tiene escrita en el código la URL con la clave de un servicio externo de consulta de cédulas. La función no se llama en ningún lugar (este parche quita su único import). Se puede borrar o pasar la URL y la clave a `credenciales.json`, como `BASE_URL_PRODUCCION`, sin cambiar el esquema. La clave ya está en el historial de git: hay que rotarla con el proveedor en cualquier caso.

### 2.24. 🔴 Perfil de empresa con IDOR, automatizaciones entre clientes y hallazgos medios de perfiles y URLs (2026-12-05)

- **Perfil de empresa (`crm/view_perfilempresa.py`):** nueve búsquedas de `ProductoIA`, `ServicioIA` y `RespuestaEntrenadaIA` por `pk` solamente (editar, borrar y abrir el formulario) dejaban leer, cambiar o borrar filas de otro cliente, y esas filas son lo que su bot ofrece. Ahora pasan por `_del_perfil(modelo, perfil, pk)`: solo filas activas del perfil del usuario; otra o inexistente → «Registro no encontrado.» por el camino de error normal de la vista (sin 500). Industrias y actividades: el cliente sigue pudiendo agregar al catálogo global (lo usa el selector del perfil); esta pantalla no edita ni borra filas del catálogo. Pruebas: `crm/test_perfil_empresa_idor.py`.
- **Automatizaciones (`automatizacion/`):** `disparar` sin `usuario` corría las automatizaciones de todos los clientes con los contactos de otro, y ninguna llamada lo pasaba. Ahora cada emisor pasa el dueño de los datos (`sesion.usuario` del contacto; dueño de la organización de quien creó el objeto personalizado) y, sin dueño, no corre ninguna. Las acciones se acotan al dueño de la automatización y su equipo (contacto, conversación, etiqueta, destinatario de «notificar», objeto). «Asignar asesor» usa `auto_asignar_agente` (antes guardaba una tupla y fallaba siempre) y `disparar` abre un punto de guardado. Detalle en `automatizacion/README.md` § Dueño. Pruebas: `automatizacion/test_dueno.py`.
- **Auditoría de perfiles y URLs (`staging_diseno/propuestas/auditoria_perfiles_urls_2026-12-05.md`, Medio y B1):**
  - M1: en `respuesta_por_perfil`, POST y AJAX a una ruta administrativa desde el perfil Normal se atienden si el usuario tiene el perfil administrativo (sin cambiar la sesión, queda en el log); quien solo tiene el cliente sigue con 403.
  - B1: el cambio automático a Administrador exige `Sec-Fetch-Site` `same-origin` o `none`; desde otro sitio sale la pantalla de cambio de perfil.
  - M2: `GroupModulo.status=True` en `secure_module`, el menú (`addData`), `whatsapp/bandeja.rutas_del_usuario` y `seguridad/redes.urls_permitidas`: un rol dado de baja ya no da acceso ni sale en el menú.
  - M3: `meta_manual_validar` y `meta_manual_conectar` pasan por `bandeja.con_guardia(request, '/whatsapp/sesiones/', …)`, la guardia del tablero de cuentas.
  - M4: `admin.site.has_permission` solo deja entrar a superusuarios activos (`fastchatdj/urls.py`). Quien no es superusuario ya no ve el enlace al admin del formulario de nodos (`_form_opcion.html`, `es_superusuario`) y, sin `Configuracion`, Configuración del sitio y Términos le muestran un aviso en `/panel/` en vez de mandarlo al admin (`view_configuracion.sin_configuracion`).
  - M5: `/ajaxrequest/`: `consultarcedulaadmin`, `duplicado` y `duplicado-documento` salen de las acciones públicas y quedan solo para superusuarios (`ACCIONES_SOLO_SUPERUSUARIO`; los clientes del panel son staff y ninguna plantilla ni JS las usa); `duplicado-mail` (registro) sigue pública con límite por IP de 20 por minuto (`whatsapp.estado_compartido.incr`), con 429 y mensaje genérico.
  - Pruebas: `seguridad/test_auditoria_medio.py`.
- **Invitados y cuentas conectadas (revisado sin cambios de código):** desconectar y eliminar en el tablero «Redes conectadas» (`whatsapp/view_sesiones.py`: `_accion_disconnect`, `_accion_delete`, `_accion_delete_bulk`, WhatsApp Baileys y API) y eliminar en las pantallas de cuentas de Instagram, Facebook y TikTok ya filtran por `usuario=request.user` (el dueño de la sesión; en las tres redes también el superusuario): un supervisor o asesor invitado recibe «Cuenta no encontrada.» y nada cambia. El tablero solo lista las cuentas propias, así que el invitado no ve esos botones. Pruebas: `whatsapp/test_invitados_no_desconectan.py`. Diferencia a decidir: LinkedIn y YouTube (`cuentas_oauth.puede_administrar`) sí dejan desconectar al supervisor.

### 2.25. 🔴 Archivos internos de /media/ públicos y acceso sin límite de intentos (2026-12-18)

- **Qué pasaba:** nginx servía todo `/media/` sin sesión. Respondían 200 la base de conocimiento de los agentes
  (`/media/vectorstores/…/index.faiss` e `index.pkl`), la memoria de conversaciones (`/media/memorias/*.json`) y un
  certificado `.p12` recibido en `whatsapp_media`. El acceso, el registro y recuperar clave no tenían límite de intentos.
- **Arreglo (solo nginx, `/etc/nginx/sites-enabled/fastchatdj.conf`; copia previa en `/root/nginx_respaldos/`):**
  - `location ^~ /media/vectorstores/` y `location ^~ /media/memorias/` → 404. La app los lee desde el disco
    (`settings.MEDIA_ROOT`), nunca por URL.
  - `location ~* ^/media/.*\.(pkl|faiss|p12|pfx|pem|key)$` → 404 en cualquier carpeta.
  - `limit_req_zone` `fastchat_acceso` (solo cuentan los POST, por IP: 10 por minuto, ráfaga de 10, luego 429) en
    `/login/`, `/register/`, `/restorepass/`, `/restoreusername/`, `/autenticacion/login/` y `/autenticacion/recuperar/`.
    Abrir la página (GET) no cuenta.
- Comprobado en la web real: esos archivos dan 404, el resto de `/media/` y `/static/` sigue en 200.
- **Pendiente:** nginx corre fuera de systemd (`nginx.service` en «failed» desde el 18-dic 09:18 por el puerto ocupado)
  y `sites-enabled/fastchatdj.conf.old` sigue cargado (avisos de `server_name` duplicado). El dueño aprobó pasarlo a
  systemd a una hora tranquila (corte de 2–3 s).

---

## 3. Resumen de acciones prioritarias

Despliegue: `actualizar.sh` (respaldo de BD, migraciones con freno ante cambios destructivos, verificación) y `reiniciar_servicios.sh` (reinicia web, WebSockets y Node; verifica Redis, Weaviate y nginx), en la raíz del repo.

| Prioridad | Acción | Referencia |
|---|---|---|
| ✅ Hecho (2026-11-26 15:16) | Webhook Baileys autenticado con `X-API-Key` (desplegado y verificado). Pendiente: Node solo en 127.0.0.1 y sin root | 2.13 |
| 🔴 Inmediata | Desplegar el aislamiento por dueño de las vistas por sesión y el bloqueo del robo de cuenta al reconectar | 2.14 |
| 🔴 Inmediata | Desplegar el cierre de `/api/enviar-mensaje/` (410), el token del webhook de conversación, el webhook de la app Meta solo para superusuario, CAPI sin píxel de otra empresa y la traza del cotizador solo para superusuario | 2.18, 2.19, 2.20, 2.21 |
| ✅ Hecho 2026-11-26 | Cambio de clave obligatorio en servidor, cierre de `/ajaxrequest/`, 5 cuentas marcadas, defensa del webhook en Django y Node (desplegado) | 2.10, 2.11, 2.12 |
| 🔴 Alta | Clave inicial aleatoria en altas del panel, carga masiva y registro público | 2.10 |
| 🔴 Inmediata | Revocar el token de GitHub del remote y reconfigurar con SSH | 2.1 |
| 🔴 Inmediata | Habilitar **HTTPS** (Let's Encrypt) y cookies seguras | 2.4 |
| 🔴 Alta | Deshabilitar SSH root/password, usar claves | 2.2 |
| 🟠 Alta | `credenciales.json` y `/etc/fastchatdj.env` a `600` | 2.6 |
| 🟠 Alta | Daphne con usuario no-root | 2.5 |
| 🟠 Media | Restringir `ALLOWED_HOSTS` | 2.3 |
| 🟡 Media | Rate-limit en endpoints públicos del cotizador | 2.7 |
| 🟡 Media | Failover de key de embeddings Gemini | 2.9 |
| 🟡 Baja | Sanitizar `innerHTML` del cotizador | 2.8 |

> Las medidas ya implementadas (sección 1) cubren el **aislamiento del RAG**, la **protección de Weaviate**, el **manejo de secretos por entorno**, la **validación de archivos** y el **borrado lógico**. Los pendientes de la sección 2 son mayormente de **hardening de infraestructura** (SSH, HTTPS, permisos, usuario del servicio) y deben resolverse antes de exponer el sistema a producción.

---

## 4. Seguridad del widget de chat embebible

El chatbot embebible (ver `WIDGET_CHAT.md`) se diseñó para exponerse en páginas
públicas de terceros sin filtrar credenciales:

| Control | Implementación |
|---|---|
| **Sin credenciales en el navegador** | El widget solo maneja un **embed key** público. El `webservice_token` y la API key del proveedor LLM **nunca** salen del servidor. |
| **Embed key a prueba de manipulación** | Token firmado con `django.core.signing` (HMAC vía `SECRET_KEY`). Alterarlo para apuntar a otro agente invalida la firma → **403**. Verificado. |
| **Restricción por dominio (opcional)** | Se hornean dominios permitidos dentro del embed key; el proxy valida `Origin`/`Referer`. Recomendado en producción para cada cliente. |
| **Rate limiting** | `@rate_limit(limit=40, seconds=60)` por IP en el proxy de mensajes. |
| **CORS controlado** | El proxy responde `Access-Control-Allow-Origin` y maneja `OPTIONS`; el JS se sirve con CORS `*` (solo lectura, sin secretos). |
| **XSS en el render** | El widget escapa el texto (`textContent`) antes de aplicar el markdown mínimo (negritas/listas/enlaces), evitando inyección de HTML desde las respuestas. |
| **Captura de lead sin exponer datos** | El lead se registra server-side (proxy) en el CRM; el navegador nunca recibe datos de otros contactos. La "sesión web" del CRM usa `proveedor='meta'`/`estado='conectado'` para no ser tocada por crons de reconexión, y expiración lejana para no disparar envíos de WhatsApp. |

**Recomendaciones de hardening del widget para producción:**
- Generar el embed key de cada cliente **con `--origins`** (restringido a su dominio).
- Servir todo bajo **HTTPS** (el widget hereda el esquema del servidor).
- Vigilar el consumo por agente con las **alertas de consumo** ya existentes.
