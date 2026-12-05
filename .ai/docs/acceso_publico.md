# Acceso público (inicio de sesión, registro, recuperación y cambio de clave)

Tema del 2026-11-26. Todas las pantallas de acceso comparten un shell y una tarjeta: el mismo producto que la landing (`.ai/docs/landing_publico.md`), con carga liviana y formularios accesibles en 390, 768 y 1440 px.

## Archivos

| Archivo | Qué hace |
|---|---|
| `templates/public/seguridad/base_auth.html` | Extiende `public/landing/baselanding.html` (cabecera, pie, Manrope, `bootstrap-grid`, `core/tokens.css`). Agrega lo que daba el layout viejo y estas pantallas usan: `pwa/meta_tags.html` (manifest y registro del service worker), `service_worker_unregister.html`, `pwa/install_bar.html` + su CSS, `meta islogged` y `user_id`, la redirección a `/changepass/` si `activar_cambio_clave`, y los mensajes de Django dentro de la tarjeta. |
| `templates/public/seguridad/_iconos_acceso.html` | Sprite SVG con 7 íconos de Font Awesome Free 6.1.1 (ojo, ojo tachado, error, éxito, info, aviso, enlace externo). |
| `templates/public/seguridad/sigin.html` | Login real (`public/view_login.py`). |
| `templates/public/seguridad/registrarse.html` | Registro (`public/view_registro.py`). |
| `templates/public/seguridad/recover_username.html` | `/restoreusername/` (`public/view_recordarusername.py`). |
| `templates/public/seguridad/cambiarclave.html` | `/changepass/` (`public/view_changepass.py`, con sesión). |
| `templates/autenticacion/recuperar.html` | `/autenticacion/recuperar/` (`autenticacion/recuperar_clave.py:recuperar`): pide usuario y correo y envía el enlace de un solo uso. Destino de "¿Olvidaste tu contraseña?" y de `/restorepass/`. |
| `templates/autenticacion/reset_confirmar.html` | `/autenticacion/recuperar/reset/<uid>/<token>/` (`reset_confirmar`): nueva clave dos veces, o "Pide un enlace nuevo" si el enlace no sirve. |
| `templates/public/seguridad/recover_pass.html`, `restaurar.html`, `recuperar_username.html` | Fuera del lote: quedan idénticas al repositorio oficial. Ninguna vista las renderiza y prometen un código temporal que el flujo actual ya no envía: candidatas a borrar. |
| `static/css/public/auth.css` | Todo el estilo de la tarjeta. Solo `var(--fc-*)`; no depende de las clases de `landing*.css` (botón, íconos, sprite y texto oculto son propios, con prefijo `acceso-`). |
| `static/js/public/auth.js` | Validación, envío AJAX, errores, estado de carga y mostrar/ocultar clave. Común a todas. |
| `static/js/public/registro.js` | Solo registro: select2 de ciudad, prefijo telefónico, solo dígitos y aviso de correo duplicado. |

No usa este shell `templates/public/seguridad/login.html` (sin vista). `static/css/autenticacion/reset_confirmar.css` quedó sin uso.

## Bloques de `base_auth.html`

`title`, `meta` (por defecto `noindex`; login y registro incluyen `_meta.html`), `auth_head` (CSS de terceros, antes de `auth.css`), `au_ancho` (` acceso-tarjeta-ancha` para el registro), `au_title` (h1; la palabra clave va en `<em>` y sale en `--fc-accion`, como el "a la venta." de la portada), `au_sub`, `auth_body` (el formulario), `au_links` (navegación al pie de la tarjeta), `auth_js`.

## Contrato que no cambió

| Pantalla | Formulario | Campos (name / id) | Envío | Éxito |
|---|---|---|---|---|
| Login | `#frm-logear`, POST `/login/` | `usuario`/`username`, `password`/`userpassword`, `next` (oculto, solo si llega `?next=`), CSRF | AJAX con `FormData` + `navegador`, `sistema_operativo`, `tipo_dispositivo`, `ip_cliente_js`, `tamano_pantalla` | `resp` true: con `redirect` limpia `localStorage`, guarda `sessionid`, va a `redirect` y avisa `login_successful` por `sysend`; sin `redirect` va a `/` |
| Registro | `#frmRegistro`, POST `/register/` | `email`/`id_email`, `documento`/`id_documento`, `first_name`/`id_nombres`, `last_name`/`id_apellidos`, `ciudad`/`id_ciudad`, `telefono`/`id_telefono`, `terminoscondiciones`, `next`, CSRF | AJAX, respuesta JSON en `text/html` | `respuesta` true: va a `to` |
| Recuperar usuario | `#frm-restaurar`, POST `request.path` | `email`/`recoverEmail`, CSRF | AJAX | `resp` true: muestra el aviso del servidor 3 s y va a `/` |
| Cambiar clave | `#frm-restaurar`, POST `request.path` | `passNew`/`passNew`, CSRF | AJAX | `resp` true: va a `/login/` |
| Recuperar clave (token) | `#frm-login`, POST `{% url 'auth_recuperar' %}` | `usuario`/`id_usuario`, `email`/`id_email`, CSRF, botón `#btnlogin` | Formulario normal (`data-acceso="nativo"`) | La vista redirige a `LOGIN_URL` con el aviso genérico, que el login muestra en la tarjeta |
| Nueva clave (token) | `#frm-reset`, POST `request.path` | `password1`/`id_password1`, `password2`/`id_password2` (`minlength="8"`), CSRF, botón `#btnreset` | Formulario normal | Éxito: redirige al login con mensaje. Error: la vista vuelve a pintar la página con el mensaje |

- 403 recarga la página (token CSRF vencido), como antes. Cualquier otro fallo de red o respuesta no JSON muestra "No pudimos conectar con el servidor…".
- El `action` de `recover_username.html` decía `/restorepassword/` (404); el JS siempre envió a `request.path`. Ahora `action` dice lo mismo que el JS.
- Verificaciones conservadas: campos obligatorios y formato de correo (ahora con mensaje junto al campo), solo dígitos en documento y teléfono (`.valnum`), consulta de correo duplicado (`/ajaxrequest/duplicado-mail`, ahora al salir del campo y sin bloquear la pantalla), select2 con `/consultas?action=buscarlocalidad` y prefijo `(+NNN)` en `#prefijotel`. La consulta de documento duplicado del JS viejo nunca corría (`mail` no definido); no se activó.
- Mensajes de Django (`messages`): antes en SweetAlert al cargar; ahora dentro de la tarjeta (`role="status"` o `role="alert"` según el nivel).

## Cambios de comportamiento a propósito

- "¿Olvidaste tu contraseña?" apunta a `/autenticacion/recuperar/` (antes `/restorepass/`), con visto bueno del coordinador.
- Enter antes de que cargue `auth.js`: un script en línea de `base_auth.html` retiene el envío (`data-pendiente`) y `auth.js` lo procesa al cargar. Si `auth.js` no llega en 6 s, la tarjeta muestra "No se pudo cargar la página por completo. Recarga para continuar." y no envía nada (un envío normal mostraría el JSON de la vista). Los formularios `nativo` no se retienen.
- Modo `nativo` (flujo con token): valida en el navegador con los mismos mensajes, pone el botón en carga y deja que el navegador envíe. Comprueba también `minlength` y que las dos claves coincidan (`data-igual-a`), como hace el servidor.
- Éxito con aviso (recuperar usuario, cambiar clave): el aviso se ve 3 s y luego se navega al mismo destino de siempre.
- `?next=` llega al servidor solo si empieza por una sola `/` (la plantilla no pinta el campo con `//`, `/\`, `javascript:` ni URL absolutas). Además `auth.js` solo navega a destinos locales (`rutaLocal`: empieza por una sola `/`, sin espacios, tabuladores, saltos de línea ni `\`); cualquier otro `redirect` del login o `to` del registro termina en `/`. Así no hay redirección abierta ni `javascript:` aunque la vista oficial devuelva `next` sin validar.
- Ya no se consulta `api.ipify.org` al iniciar sesión: ninguna vista lee esos cinco campos, la IP real la toma el servidor (`get_client_ip`) y la llamada retrasaba el envío. `ip_cliente_js` va vacío, como cuando ipify fallaba; los otros cuatro se calculan igual que en `static/js/infoClient.js`.
- Ya no se cargan jQuery, SweetAlert, blockUI, DataTables, pdfmake, jszip, html2canvas, select2 (salvo en registro), lightgallery, swiper ni el tema Rizz. jQuery y select2 solo en el registro.
- Los errores del servidor se traducen a copy con "tú" y sin delatar cuentas (`RESPUESTAS` y `SIN_CORREO` en `auth.js`): "Usuario no existe", "Credenciales Incorrectas" y "Usuario o clave incorrectos" → "Usuario o contraseña incorrectos. Revísalos e inténtalo de nuevo."; "no esta asociado", "No existe usuarios asociados…" y "Usuario esta deshabilitado" → "No pudimos enviar … a ese correo. Revisa que esté bien escrito o pide ayuda al administrador de tu equipo." Los mensajes desconocidos se muestran como texto (nunca como HTML) en el login, y como el mensaje genérico de la pantalla en las demás.
- Los errores internos no se muestran: si la vista responde con el texto de una excepción ("Intente nuevamente. …" del registro, `str(ex)` del cambio de clave), la tarjeta muestra el mensaje genérico de la pantalla.
- El envío AJAX tiene un límite de 20 s (`AbortController`): pasado ese tiempo el botón se libera y aparece "El servidor tardó demasiado en responder. Inténtalo de nuevo; si sigue igual, revisa tu conexión."
- Al terminar bien una recuperación, si el servidor manda `mensaje` (aviso genérico) se muestra antes de navegar.

## Formularios

- Etiquetas visibles; sin placeholders como etiqueta. `autocomplete`: `username`, `current-password`, `new-password`, `email`, `given-name`, `family-name`, `tel-national` (el código de país se muestra aparte, por eso no `tel`). `autocapitalize="none"` y `spellcheck="false"` en usuario y correos (iOS ponía mayúscula al usuario y el login fallaba). `inputmode="numeric"` en documento.
- Campos de 48 px de alto y texto de 16 px; botón principal de 52 px; ojo, enlaces y casilla con 44 px o más.
- Mostrar/ocultar clave: `<button aria-pressed>` con etiqueta fija "Mostrar contraseña"; antes de enviar se vuelve a ocultar para que el gestor de contraseñas la reconozca. En cambio de clave hay un campo oculto `autocomplete="username"` sin `name`.
- Validación: `novalidate` lo pone el JS (sin JS queda la del navegador). Errores debajo del campo (`aria-invalid` + `aria-describedby`), resumen arriba en `#acceso-resumen` (`aria-live="assertive"`) con enlaces a cada campo; el foco va al primer campo con error. Tras "clave equivocada" el foco vuelve a la contraseña con el texto seleccionado.
- Envío: el botón queda `aria-disabled` con giro y texto ("Iniciando sesión…"); se bloquean dobles envíos; se libera al volver con el botón Atrás (`pageshow`).
- Foco inicial: usuario (login), correo (recuperaciones), nueva clave (cambio). El registro no enfoca nada al cargar.

## Dirección visual

Sobre la landing v2: Manrope en 800 para el título y 400 para el texto, fondo `--fc-superficie-alterna`, tarjeta blanca con borde de 1 px y radio de 16 px, botón y énfasis del título en `--fc-accion`, anillo de foco de 2 px con halo suave en campos y de 3 px en lo demás. Sin vidrio, auras, eyebrows ni degradados. Contraste medido: texto suave 7,27:1, error 5,74:1, botón 4,89:1, borde de campo 3,27:1, alertas ≥ 10:1.

`pwa/install_bar.css` necesita la regla `[hidden]{display:none!important}` del reboot de Bootstrap, que el shell público no carga: sin ella las hojas de instrucciones (`.pwa-ios-sheet`) quedaban invisibles pero tapando toda la página. `auth.css` repone `.pwa-bar[hidden], .pwa-ios-sheet[hidden] { display: none; }`.

## Peso del login (bytes sin comprimir, medidos con Playwright en 390 px)

| | Antes (`base_riz.html`) | Después |
|---|---|---|
| CSS local | 4.176.520 (18 archivos; `icons.css` 2,99 MB) | 128.513 (5) |
| JS local | 889.702 (29) | 26.959 (3) |
| Peticiones externas | 19 en 5 dominios (DataTables, jsDelivr, cdnjs, Google Fonts) + ipify al enviar | 2 (Google Fonts del shell) |
| Referencias externas en el HTML | 14 | 3 (2 `preconnect` + 1 hoja) |

Registro: CSS 809.061 → 147.587 B, JS 1.128.093 → 223.925 B (jQuery 90 KB y select2 109 KB), externas 17 → 2. Recuperar usuario: CSS 128.513 B, JS 19.369 B. Datos en `/home/fastchat/staging_diseno/capturas/flujo_c/peso_antes.json` y `peso_despues.json`.

## Verificación (2026-11-26, instancia 8444 con la base de producción)

Capturas en `/home/fastchat/staging_diseno/capturas/flujo_c/` (antes en `antes/`; `autenticacion_recuperar_*.png` es la pantalla vieja a la que hoy redirige `/restorepass/`). Chrome con `--ignore-certificate-errors` para que el service worker registre con el certificado propio; sin esa bandera la consola muestra el error del certificado, igual que antes del cambio.

- 15 inicios de sesión seguidos con la tecla Enter (5 por ancho), un solo POST cada uno, de 0,9 a 8,3 s; el de 8,3 s fue justo después de un reinicio de la instancia, que es lo que hizo fallar la prueba rápida del coordinador (esperaba 900 ms). Enter, Enter y clic seguidos envían un solo POST. Con la red cortada sale "No pudimos conectar…" y el reintento entra. Enter con `auth.js` retenido queda en espera y entra al liberarlo. Sin JavaScript el POST normal inicia sesión y muestra el JSON, igual que la versión anterior.
- Recuperar clave y nueva clave: validación local, POST normal con `csrfmiddlewaretoken`, `usuario` y `email` (interceptado, sin llegar al servidor), "Las contraseñas no coinciden." y "Usa al menos 8 caracteres.".
- Login correcto en 390, 768 y 1440, cerrar sesión y volver a entrar; `?next=/notificaciones/` termina en `/notificaciones/`; clave equivocada (2 intentos en total) muestra el mensaje y devuelve el foco. Consola sin errores.
- Sin enviar nada al servidor (POST interceptados por Playwright): validación local en todas, error de correo duplicado junto al campo, error genérico de recuperación y de cambio de clave. Select2 busca "Quito" (GET) y pone `(+593)`.
- Sin desborde horizontal de 320 a 1920 px; orden de tabulación usuario → contraseña → ojo → botón → enlaces.

- Revisión de seguridad (20:30): `?next=javascript:alert(1)`, `//ejemplo.invalid` y `/\ejemplo.invalid` no pintan el campo oculto y el login termina en el panel sin ejecutar nada; `?next=/panel/` termina en `/panel/`. Con respuestas simuladas del servidor (`redirect`/`to` con `javascript:`, `//`, `/\` y tabulador) `auth.js` navega a `/`. Servidor que no responde: aviso a los 20 s y botón libre. `auth.js` caído: aviso para recargar y ningún envío. Excepción del registro: solo el mensaje genérico.

## Pendientes y decisiones del dueño

- `service_worker_unregister.html` (heredado) recarga la página una vez por navegador cuando el service worker queda listo; si en ese instante se envía el login, la recarga lo corta y hay que volver a entrar. Ya pasaba con el layout viejo.
- Borrar si el dueño confirma: `recover_pass.html`, `restaurar.html`, `recuperar_username.html` (sin vista; idénticas al oficial) y `static/css/autenticacion/reset_confirmar.css`.
- La landing no muestra mensajes de Django: tras recuperar el usuario se vuelve a `/` y el aviso aparece recién al abrir `/login/`.
- El registro confirma si un correo ya existe (consulta previa y respuesta del servidor): es parte del flujo actual. Cerrarlo exige cambiar la vista.
- `.valnum` impide escribir letras en el documento: un pasaporte con letras no se puede registrar.
- `pwa/install_bar.html` usa voseo ("Tocá", "Elegí", "Confirmá") y su CSS usa vidrio y degradados.
- `templates/public/base.html` solo lo extienden `templates/offline.html`, `templates/public/quienessomos.html` y `public/seguridad/login.html`, ninguno con vista. `templates/public/base_riz.html` ya no lo usa nadie.
