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
| `static/js/public/registro.js` | Solo registro: select2 de ciudad, prefijo telefónico y solo dígitos. Ya no consulta si el correo está registrado (2026-12-07). |

No usa este shell `templates/public/seguridad/login.html` (sin vista). `static/css/autenticacion/reset_confirmar.css` quedó sin uso.

## Bloques de `base_auth.html`

`title`, `meta` (por defecto `noindex`; login y registro incluyen `_meta.html`), `auth_head` (CSS de terceros, antes de `auth.css`), `au_ancho` (` acceso-tarjeta-ancha` para el registro), `au_title` (h1; la palabra clave va en `<em>` y sale en `--fc-accion`, como el "a la venta." de la portada), `au_sub`, `auth_body` (el formulario), `au_links` (navegación al pie de la tarjeta), `auth_js`.

## Contrato que no cambió

| Pantalla | Formulario | Campos (name / id) | Envío | Éxito |
|---|---|---|---|---|
| Login | `#frm-logear`, POST `/login/` | `usuario`/`username`, `password`/`userpassword`, `next` (oculto, solo si llega `?next=`), CSRF | AJAX con `FormData` + `navegador`, `sistema_operativo`, `tipo_dispositivo`, `ip_cliente_js`, `tamano_pantalla` | `resp` true: con `redirect` limpia `localStorage`, guarda `sessionid`, va a `redirect` y avisa `login_successful` por `sysend`; sin `redirect` va a `/` |
| Registro | `#frmRegistro`, POST `/register/` | Desde el 2026-12-09 (registro simple): `email`/`id_email`, `first_name`/`id_nombres` («Nombres»), `last_name`/`id_apellidos` («Apellidos», separados desde el 2026-12-09 por pedido del dueño), `prefijo`/`id_prefijo`, `telefono`/`id_telefono`, `password1`/`id_password1`, `terminoscondiciones` (oculto, `aceptados`), `marca_tiempo`, `sitio_web` (trampa), `next`, CSRF | AJAX, respuesta JSON en `text/html` | `respuesta` true: va a `to` (`/panel/` o el `next` local), ya con sesión; con `campo` y `visible`, `auth.js` marca ese campo con el `mensaje` |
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

**Variante 1 (2026-12-05, aprobada con el landing v3).** Panel izquierdo navy `#1b2a41` (42 % del ancho) con el logo, «Todas tus redes en *una sola bandeja.*» (énfasis en `#5bc8d4`), una línea de apoyo, las seis redes en iconos monocromos con su nombre (`_redes_acceso.html`), la marca de agua del logo y «Código Base · Ecuador». Formulario a la derecha sobre blanco, sin tarjeta (el registro conserva su tarjeta ancha): botón «Iniciar sesión» navy en píldora, «Crear cuenta» verde con texto navy (`acceso-boton-cta`), enlaces en `#137a86`. Se quitaron el fondo `acceso_fondo_redes.svg`, la bandeja decorativa del login y el selector de idioma. En menos de 992 px el panel pasa a banda superior con las redes en 3×2 y el formulario debajo. Fuente Poppins 400-700 en toda la pantalla. Campos y botones conservan 40 px en escritorio y 44 px en celular. `auth.css?v1.6`.

Antes (v2): Sobre la landing v2: Manrope en 800 para el título y 400 para el texto, fondo `--fc-superficie-alterna`, tarjeta blanca con borde de 1 px y radio de 16 px, botón y énfasis del título en `--fc-accion`, anillo de foco de 2 px con halo suave en campos y de 3 px en lo demás. Sin vidrio, auras, eyebrows ni degradados. Contraste medido: texto suave 7,27:1, error 5,74:1, botón 4,89:1, borde de campo 3,27:1, alertas ≥ 10:1.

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

## Registro seguro (2026-12-07)

Antes: la contraseña era el número de documento, la cuenta nacía activa y con sesión, el correo de registro mandaba
usuario y contraseña en claro (`{{ instancia.documento }}`), no había límites, `/register/` decía si un correo o
documento ya existía (y `/ajaxrequest/duplicado-mail` también) y un error devolvía el texto de la excepción.

- **Contraseña propia.** `password1`/`password2` en el formulario. `public/registro_seguro.error_de_clave` valida
  con validadores explícitos (no dependen de `AUTH_PASSWORD_VALIDATORS`): 8 caracteres o más, no parecida al
  usuario, nombre, apellido, correo ni documento, no común ni solo números, y además sin el documento dentro ni igual
  al correo. Lo usa también `/changepass/`, que ahora pide repetirla (`passNew2`).
- **Correo confirmado.** Campo `Usuario.correo_pendiente` (migración `autenticacion/0003`, a mano). La cuenta nace con
  `is_active=False` y `correo_pendiente=True`, sin sesión. El correo `email/registro_usuario.html` lleva el usuario y
  un enlace `/register/verificar/<uid>/<token>/` (`TokenVerificacion`: vence a las 48 h, un solo uso porque su firma
  incluye `is_active` y `correo_pendiente`; sal propia). El GET solo muestra «Activar mi cuenta» (los antivirus de
  correo que abren enlaces no lo gastan); el POST activa y lleva a `/login/` con el usuario en el aviso. Una cuenta
  desactivada por el administrador (`correo_pendiente=False`) no se reactiva con un enlace.
- **«Revisa tu correo»** (`/register/revisa-tu-correo/`): correo de la sesión y «Reenviar el enlace» (mensaje
  neutro; 3 por correo y 10 por IP cada hora). El login de una cuenta pendiente con la clave correcta responde
  `pendiente` y `auth.js` lleva ahí; con clave mala, el mismo «Usuario o clave incorrectos» de siempre.
- **Anti-abuso** (`whatsapp.estado_compartido`): 5 envíos válidos por IP y día; campo trampa `sitio_web` (oculto)
  y `marca_tiempo` firmada: lleno o en menos de 3 s, responde éxito sin crear nada; sin marca, alterada o de más de
  un día, pide recargar.
- **Mensajes neutros.** Correo o documento con cuenta: la misma respuesta que un alta nueva; si la cuenta está
  pendiente se reenvía su enlace y si no, `email/registro_cuenta_existente.html` avisa a su dueño (con su usuario y
  el enlace de recuperar). `duplicado-mail` exige sesión (`core/ajax.py`).
- **Errores.** Validación en servidor de todos los campos (correo, documento 5-20 dígitos, nombre, apellidos, ciudad
  existente, WhatsApp 6-15 dígitos, términos). Un error interno responde un texto fijo y registra solo el tipo de
  excepción y la línea (nunca datos, claves ni tokens).
- **Interruptor.** Configuración del sitio → pestaña Acceso → «Registro público abierto», con «esto es lo que
  pasará» abierto y cerrado. Fila `registro_publico_abierto` de `ParametroSistema` (`editable=False`); sin fila,
  abierto. Cerrado, `/register/` explica cómo pedir una cuenta (correo de la pestaña Contacto) y el POST no crea.
- **Clave igual al documento.** Al entrar con una clave igual a su documento (registro anterior o alta desde el
  perfil Administrador, que sigue poniendo el documento), `login_tienda` marca `cambio_clave` de esa cuenta y
  `RequestMiddleware` la lleva a `/changepass/` con el aviso. `/changepass/` fallaba siempre (`set_password_moodle`
  no existe): se quitó esa línea. Conteo de cuentas afectadas, solo lectura: `/home/fastchat/staging_diseno/contar_claves_documento.py`.
- Pruebas: `public.test_registro_seguro`.


## Registro seguro, segunda parte (2026-12-07)

- **Alta desde el perfil Administrador sin clave = documento.** `autenticacion/view_persona.py` y `view_usuario.py`
  (alta y carga masiva `uploadUsers`) y `public/forms.RegistroPersonaForm` crean la cuenta con clave inutilizable y
  mandan `email/clave_inicial.html` con el enlace de un solo uso de «Recuperar clave» (`registro_seguro.enviar_clave_inicial`;
  en la carga masiva, al confirmar la transacción). El aviso dice «Se envió el enlace para crear la contraseña a <correo>».
  En los listados, «Enlace para crear contraseña» (`static/js/autenticacion/enlace_clave.js`, acción `enlace_clave`)
  lo reenvía y, al superusuario, se lo muestra con «Copiar enlace»; solo para cuentas sin clave.
- **`/changepass/` pide la clave actual** (`passActual`), salvo en el cambio obligatorio recién autenticado: el login
  marca `cambio_clave_sin_actual` en la sesión cuando la cuenta tiene `cambio_clave`. `reset_confirmar` valida con
  `error_de_clave` (no acepta el documento).
- **Registro con un correo existente:** tope de 3 correos por destinatario y hora aunque cambie la IP, y un
  `make_password` de relleno para que el tiempo de respuesta no delate la cuenta.
- **Conteo:** `contar_claves_documento.py --solo-sin-ingreso` cuenta las cuentas con clave = documento que nunca
  iniciaron sesión; compara con `hashers.check_password` (sin volver a guardar el hash).
- Pruebas: `public.test_registro_seguro_2`.

## Registro seguro, tercera parte (2026-12-07)

- La clave que fija el Administrador (`change_password` en Personas y Usuarios, y `change_password_masivo`) pasa por
  `error_de_clave` y deja `cambio_clave=True`: la persona la cambia en su primer ingreso.
- `/changepass/` con la clave actual: 5 intentos cada 15 min por IP y por cuenta (`supera_intentos_clave_actual`).
- Cuentas que ya tenían clave = documento: `/home/fastchat/staging_diseno/neutralizar_claves_documento.py` (vista previa
  de solo lectura por defecto; `--aplicar` las deja sin clave y manda el enlace de `enviar_clave_inicial`, por tandas, con
  tope por hora, reanudable, sin superusuarios ni cuentas sin correo válido). Pruebas: `public.test_registro_seguro_3`.


## Registro simple (2026-12-09)

Pedido del dueño: «solo correo, nombres y número, sin verificación por correo»; luego «que ese correo sea su username» y
«un simple perfil normal». Eligió «4 campos y entra ya».

- **Formulario** (`registrarse.html`, `static/css/public/registro.css?v1.0`, `registro.js?v1.2`): correo, «Nombre y
  apellido», número de WhatsApp con selector de código de país (países activos con `codigotelefono`; Ecuador +593 por
  defecto) y contraseña con «Mostrar». Sin documento, apellidos, ciudad ni repetir contraseña; ya no carga jQuery ni
  select2. Campos de 40 px en escritorio y 44 px en celular, como la variante 1.
- **Términos:** en lugar de la casilla, el texto «Al crear tu cuenta aceptas los términos y condiciones y la política de
  privacidad» junto al botón (enlaces a `/terminosycondiciones/` y `/privacidad/`). Pulsar «Crear cuenta» es el acto
  de aceptación (clickwrap): es lo más simple y sigue siendo una aceptación expresa, porque el aviso está pegado al
  botón y el formulario solo lo envía desde esta versión (campo oculto `terminoscondiciones=aceptados`, que el
  servidor sigue exigiendo).
- **Alta** (`public/view_registro.py`): `username` = correo en minúsculas (hasta 150 caracteres, el largo de
  `username`; solo letras, números y `@ . + - _`, el validador de Django); `first_name` = el campo «Nombres» y
  `last_name` = «Apellidos», los dos obligatorios y de hasta 150 caracteres (antes era un solo campo partido por la
  mitad); `documento` y `ciudad` nulos;
  `prefijo_telefono` nuevo (`autenticacion/0004`, `CharField` nulo) y `telefono` nacional. La cuenta nace
  `is_active=True`, `is_staff=True` (lo que exige `secure_module` para el panel; el admin de Django sigue solo para
  superusuarios), `correo_pendiente=True`, en el rol **Cliente** buscado por nombre (`registro_seguro.grupo_registro`:
  `settings.GRUPO_REGISTRO_PUBLICO` o «Cliente»; nunca «Administrador»). Sin ese grupo no crea nada y lo registra en
  el log. Inicia sesión enseguida (`login` + `empresa_selected`, como el login) y responde `to` = `/panel/`, que lleva a
  la bienvenida.
- **Correo ya registrado:** con sesión inmediata no hay respuesta neutra posible (la nueva entra al panel; la
  repetida no). Se eligió decirlo: «Ya hay una cuenta con ese correo. Inicia sesión con él o recupera tu contraseña…»
  junto al campo, sin sesión, y se avisa al dueño (o se reenvía el enlace a una cuenta pendiente del flujo anterior)
  con el tope de 3 correos por destinatario y hora. Revela que el correo existe; lo frenan los 5 envíos válidos por IP
  y día, que cuentan también los repetidos. La alternativa (responder como alta sin crear sesión y avisar por correo)
  rompía el «entra ya». También es «ya existe» un correo que otra cuenta, aunque esté dada de baja, usa como
  `username` (es único).
- **Defensas que siguen:** trampa `sitio_web` y envío en menos de 3 s (fingen éxito con `to: /panel/`, sin crear ni
  sesión), `marca_tiempo` firmada, 5 altas por IP y día, validación de todo en el servidor, `error_de_clave`, CSRF,
  error interno con texto fijo, interruptor «Registro público abierto».
- **Login:** con el correo como usuario funciona igual; si se escribe con mayúsculas o espacios se intenta además
  en minúsculas. Las cuentas viejas conservan su `username`. Propuesta no hecha: aceptar el correo también para las
  cuentas viejas (hoy hay 0 correos repetidos entre 24 cuentas, pero `email` no es único).
- **Confirmar el correo después:** aviso amarillo no bloqueante en el panel (`templates/seguridad/_aviso_confirmar_correo.html`,
  `static/css/seguridad/aviso_correo.css?v1.0`, en `base.html` y en la bienvenida) con «Reenviar enlace»
  (`POST /register/reenviar-confirmacion/`: con sesión, CSRF, mismo tope que «Revisa tu correo», vuelve a la página
  local de la que vino). El enlace confirma con o sin sesión (con sesión vuelve a `/panel/`).
  `TokenVerificacion` ya no firma la hora del último ingreso (cada ingreso gastaba el enlace); para una cuenta que
  nunca entró la firma es la de antes, así que los enlaces ya enviados siguen sirviendo.
- **Lo que espera la confirmación** (`registro_seguro.correo_sin_confirmar`; el superusuario nunca): conectar redes
  (`seguridad/conexiones.aviso_red_no_habilitada`, que ya piden todos los inicios de conexión: QR, Meta OAuth y manual,
  Facebook/Instagram por OAuth o token, TikTok, LinkedIn, YouTube) e invitar al equipo (paso «Tu equipo» de la
  bienvenida). Pagos y planes: no hay ningún flujo de cobro para clientes en el código. No se frena «Sesiones ›
  Equipo › agregar usuarios existentes» (`guardar_usuarios`): exige tener una sesión, y sin confirmar no se conecta
  ninguna.
- **Cuentas del flujo anterior:** no se tocan datos. Las inactivas esperando confirmación (0 en producción el
  2026-12-09) se activan con su enlace como antes y su login sigue llevando a «Revisa tu correo». Una cuenta que ya
  entró y luego desactivó el administrador no se reactiva con un enlace. Hay 1 cuenta activa con
  `correo_pendiente=True` (creada el 2026-12-09 y activada a mano): verá el aviso y no podrá conectar redes hasta pulsar
  «Reenviar enlace» y abrirlo (su enlace viejo ya no sirve porque se firmó cuando estaba inactiva).
- **Campos que quedan vacíos:** `Usuario.__str__` ya no escribe «None» sin documento; `telefono_formateado` usa
  `prefijo_telefono` si no hay ciudad. Listados, perfil, «Entrar como» y la regla «clave = documento» ya toleraban
  documento y ciudad vacíos (`documento` no es único).
- Pruebas: `public.test_registro_simple`; `public.test_registro_seguro` y `_2` cambiaron donde el contrato cambió
  (alta activa con sesión, trampa a `/panel/`, correo repetido con mensaje, y las cuentas pendientes del flujo
  anterior se crean a mano).


## Registro simple, correcciones de seguridad (2026-12-09, v2)

Cambios pedidos por la revisión de seguridad del registro simple. El dueño eligió «confirmación + confirmar a mano»
mientras el correo de la plataforma no funciona.

- **Confirmar solo con la sesión de esa cuenta** (`verificar_correo`): para una cuenta activa, el enlace confirma
  únicamente si quien lo abre tiene la sesión iniciada en esa misma cuenta. Sin sesión pide iniciar sesión (y vuelve al
  enlace); con la sesión de otra cuenta lo dice y no confirma. Así, si alguien registra el correo de otra persona y ella
  abre el enlace, no confirma la cuenta del intruso. La página lleva «No fui yo», que lleva a recuperar el acceso. Las
  cuentas inactivas del flujo anterior se siguen activando con su enlace sin sesión.
- **Correo que no sale**: `registro_seguro.correo_disponible()` mira `core.email_config._configuracion_incompleta()`.
  Si falta la configuración, el alta no intenta enviar, «Reenviar enlace» no envía ni dice «te enviamos», el aviso
  amarillo (`templates/seguridad/_aviso_confirmar_correo.html`, etiqueta `{% aviso_sin_correo %}` de
  `seguridad/templatetags/aviso_correo.py`) dice a quién escribir (correo de Contacto de Configuración del sitio) y los
  bloqueos de conectar, invitar y Constructor usan el mismo texto (`aviso_confirmar(para)`).
- **Confirmar a mano**: `scripts/confirmar_correo.py --id N` (o `--correo`) muestra la cuenta; con `--aplicar` guarda
  un respaldo en `/home/fastchat/respaldos/correo/` y pone `correo_pendiente=False`; `--revertir RESPALDO` lo deshace.
  Solo cuentas activas con el correo pendiente; nunca toca clave, roles, acceso ni correo. El botón en las listas de
  usuarios queda para el lote de esas listas.
- **Límites**: el límite de altas y de reenvíos por IP agrupa IPv6 por su red /64 (`ip_agrupada`); tope global de
  cuentas nuevas por día (`settings.REGISTRO_ALTAS_POR_DIA`, 100 por defecto), contado justo antes de crear.
- **Constructor con IA** (`crm/view_constructor.py`): `preparar`, `regenerar` y `aplicar` piden el correo confirmado,
  para que una cuenta recién creada no gaste el cupo de IA de prueba.
- **Prefijo** validado siempre con `^\d{1,5}$`, haya o no países con código.
- **Recuperar la clave sin mayúsculas** (`autenticacion/recuperar_clave.py`): busca el usuario con `iexact` en una sola
  consulta; si hay uno exacto lo usa, si hay una sola coincidencia la usa, y si hay varias que solo cambian mayúsculas no
  envía a ninguna. El correo se compara sin mayúsculas.
- Pendiente para otro lote: tope de invitaciones para cuentas nuevas y captcha (Turnstile) antes de anunciar el registro.
